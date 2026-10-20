<?php

declare(strict_types=1);

namespace Fencepost;

use Fencepost\Store\Store;

/**
 * Behaviour 6: GET /v1/license on first use and every 6 h.
 *
 * PHP has no background thread, so the work is split by when it can run:
 *
 * - On first use with no stored license the request fetches it inline,
 *   bounded by readyTimeout (500 ms, like the Go SDK's boot wait). A failure
 *   passes the request and is retried after 1 min, then 2 and 4, at most
 *   5 min apart (±20 %), so a down API costs an inline wait that rarely.
 * - A due refresh (6 h, or 5 min after a failed one) never runs inline: it
 *   is scheduled for the end of the request (after fastcgi_finish_request
 *   when available), and only one worker at a time does it (store lock).
 *
 * The record (jwt, raw tables, policy, expiry, schedule) is kept in the
 * Store: APCu when available, else a file, so a PHP-FPM pool fetches once,
 * not once per request. 402 turns the SDK into a no-op (warned at most once
 * per hour); an unreachable API keeps the cached jwt + tables until the jwt
 * expires, then no-op.
 */
final class License
{
    public const REFRESH_DEFAULT = 21600;
    public const JWT_FALLBACK_TTL = 86400;
    public const WARN_INTERVAL = 3600;
    public const FETCH_TIMEOUT = 10.0;
    public const RETRY_AFTER_FAILURE = 300;
    public const RETRY_WITHOUT_LICENSE = 60;
    public const RETRY_WITHOUT_LICENSE_MAX = 300;
    public const MAX_TABLES_BYTES = 16777216;

    /** @var array<string, mixed>|null */
    private ?array $record = null;
    private bool $loaded = false;
    /** @var array<string, mixed>|null */
    private ?array $compiled = null;
    private ?string $compiledFor = null;
    /** The inline first fetch failed: retry once at the end of this request, with the full budget. */
    private bool $retryAtShutdown = false;
    /** @var callable(): float */
    private $clock;
    /** @var callable(string): void */
    private $log;

    public function __construct(
        private string $key,
        private string $apiUrl,
        private Transport $transport,
        private Store $store,
        callable $clock,
        callable $log,
        private int $refresh = self::REFRESH_DEFAULT,
        private float $readyTimeout = 0.5,
    ) {
        $this->clock = $clock;
        $this->log = $log;
        if ($this->refresh <= 0) {
            $this->refresh = self::REFRESH_DEFAULT;
        }
    }

    private function now(): float
    {
        return ($this->clock)();
    }

    /**
     * Makes sure a license is loaded for this request: from the store, or
     * fetched inline (bounded) when there is none at all.
     */
    public function ensureLoaded(): void
    {
        try {
            if (!$this->loaded) {
                $this->record = $this->store->load();
                $this->loaded = true;
            }
            $r = $this->record;
            $hasJwt = is_array($r) && is_string($r['jwt'] ?? null) && $r['jwt'] !== '';
            $pay = is_array($r) && ($r['paymentRequired'] ?? false) === true;
            $next = is_array($r) ? (float) ($r['nextRefreshAt'] ?? 0) : 0.0;
            if (!$hasJwt && !$pay && $this->now() >= $next) {
                $this->retryAtShutdown = !$this->refreshNow($this->readyTimeout);
            }
        } catch (\Throwable) {
            // fail open: no license means no-op
        }
    }

    /** Whether a refresh should run at the end of this request. */
    public function refreshDue(): bool
    {
        if ($this->retryAtShutdown) {
            return true;
        }
        $r = $this->record;
        if (!is_array($r)) {
            return false; // the inline attempt already ran (or is backing off)
        }
        return $this->now() >= (float) ($r['nextRefreshAt'] ?? 0);
    }

    /** Runs a due refresh (end of request). One worker at a time. */
    public function refreshIfDue(): void
    {
        try {
            if (!$this->refreshDue() || !$this->store->lock(30)) {
                return;
            }
            try {
                // Another worker may have refreshed while we waited.
                $fresh = $this->store->load();
                if (is_array($fresh)) {
                    $this->record = $fresh;
                }
                if ($this->refreshDue()) {
                    $this->retryAtShutdown = false;
                    $this->refreshNow(self::FETCH_TIMEOUT);
                }
            } finally {
                $this->store->unlock();
            }
        } catch (\Throwable) {
        }
    }

    /** One fetch with a total budget of $timeout seconds. True on success (a 402 included). */
    public function refreshNow(float $timeout): bool
    {
        try {
            $err = $this->fetch($timeout);
        } catch (\Throwable $e) {
            $err = get_class($e);
        }
        if ($err !== null) {
            $this->log("[fencepost] license refresh failed: {$err} (keeping cached license)");
            $r = is_array($this->record) ? $this->record : [];
            $hasJwt = is_string($r['jwt'] ?? null) && $r['jwt'] !== '';
            $failures = (int) ($r['failures'] ?? 0);
            $r['failures'] = $failures + 1;
            $r['nextRefreshAt'] = $this->now() + ($hasJwt ? self::RETRY_AFTER_FAILURE : self::retryDelay($failures));
            $this->save($r);
            return false;
        }
        return true;
    }

    /** Wait before inline retry number $failures (0-based) without a license: capped doubling, ±20 %. */
    public static function retryDelay(int $failures): float
    {
        $delay = min(self::RETRY_WITHOUT_LICENSE * 2 ** min($failures, 10), self::RETRY_WITHOUT_LICENSE_MAX);
        return $delay * (0.8 + mt_rand() / mt_getrandmax() * 0.4);
    }

    /** The current license jwt, or null when the SDK must no-op. */
    public function jwt(): ?string
    {
        $r = $this->record;
        if (!is_array($r)) {
            return null;
        }
        if (($r['paymentRequired'] ?? false) === true) {
            $this->warn('license is 402 (payment required); requests pass through unfiltered');
            return null;
        }
        $jwt = $r['jwt'] ?? null;
        if (!is_string($jwt) || $jwt === '') {
            return null;
        }
        if ($this->now() >= (float) ($r['expiresAt'] ?? 0)) {
            $this->warn('cached license jwt expired and the API is unreachable; requests pass through unfiltered');
            return null;
        }
        return $jwt;
    }

    /**
     * [compiled tables, policy] of the current license. Tables are compiled
     * once per process and license version.
     *
     * @return array{0: array<string, mixed>|null, 1: array<string, mixed>|null}
     */
    public function snapshot(): array
    {
        $r = $this->record;
        if (!is_array($r)) {
            return [null, null];
        }
        $tag = (string) ($r['fetchedAt'] ?? '') . '|' . (string) ($r['jwt'] ?? '');
        if ($this->compiledFor !== $tag) {
            $this->compiled = FastPath::compile($r['tables'] ?? null);
            $this->compiledFor = $tag;
        }
        $policy = is_array($r['policy'] ?? null) ? $r['policy'] : null;
        return [$this->compiled, $policy];
    }

    public static function decodeJwtExpiry(string $jwt): ?int
    {
        $parts = explode('.', $jwt);
        if (count($parts) < 2) {
            return null;
        }
        $raw = base64_decode(strtr(rtrim($parts[1], '='), '-_', '+/'), true);
        if ($raw === false) {
            return null;
        }
        $claims = json_decode($raw, true);
        if (!is_array($claims) || !(is_int($claims['exp'] ?? null) || is_float($claims['exp'] ?? null))) {
            return null;
        }
        return (int) $claims['exp'];
    }

    /** Returns null on success (including a 402), an error string otherwise. */
    private function fetch(float $timeout): ?string
    {
        $deadline = $this->now() + $timeout;
        $res = $this->transport->request('GET', $this->apiUrl . '/v1/license',
            ['Authorization' => 'Bearer ' . $this->key], null, $timeout, self::MAX_TABLES_BYTES);
        if ($res === null) {
            return 'unreachable';
        }
        [$status, $raw] = $res;
        $r = is_array($this->record) ? $this->record : [];
        if ($status === 402) {
            $r['paymentRequired'] = true;
            $r['failures'] = 0;
            $r['fetchedAt'] = $this->now();
            $r['nextRefreshAt'] = $this->now() + $this->refresh;
            $this->save($r);
            $this->warn('license check returned 402 (payment required); SDK is now a no-op (fail-open)');
            return null;
        }
        if ($status < 200 || $status > 299) {
            return "HTTP {$status}";
        }
        $body = json_decode($raw, true);
        if (!is_array($body)) {
            return 'malformed license response';
        }
        $jwt = $body['jwt'] ?? null;
        if (!is_string($jwt) || $jwt === '') {
            return 'license response missing jwt';
        }
        $tables = null;
        $t = $body['tables'] ?? null;
        if (is_string($t) && $t !== '') {
            $tables = $this->fetchTables($t, $jwt, max(0.001, $deadline - $this->now()));
        } elseif (is_array($t)) {
            $tables = $t;
        }
        if ($tables === null && isset($r['tables']) && is_array($r['tables'])) {
            $tables = $r['tables']; // keep the previous tables
        }
        $exp = self::decodeJwtExpiry($jwt) ?? (int) ($this->now() + self::JWT_FALLBACK_TTL);
        $r['jwt'] = $jwt;
        $r['tables'] = $tables;
        $r['policy'] = is_array($body['policy'] ?? null) ? $body['policy'] : null;
        $r['expiresAt'] = $exp;
        $r['paymentRequired'] = false;
        $r['failures'] = 0;
        $r['fetchedAt'] = $this->now();
        $r['nextRefreshAt'] = $this->now() + $this->refresh;
        $this->save($r);
        return null;
    }

    /** @return array<string, mixed>|null */
    private function fetchTables(string $version, string $jwt, float $timeout): ?array
    {
        $res = $this->transport->request('GET', $this->apiUrl . '/v1/tables/' . rawurlencode($version),
            ['Authorization' => 'Bearer ' . $jwt], null, $timeout, self::MAX_TABLES_BYTES);
        if ($res === null || $res[0] !== 200) {
            return null;
        }
        $doc = json_decode($res[1], true);
        return is_array($doc) ? $doc : null;
    }

    /** @param array<string, mixed> $r */
    private function save(array $r): void
    {
        $this->record = $r;
        try {
            $this->store->save($r);
        } catch (\Throwable) {
        }
    }

    /** At most once per hour across the pool (the time is kept in the record). */
    private function warn(string $msg): void
    {
        $r = is_array($this->record) ? $this->record : [];
        $last = $r['lastWarnAt'] ?? null;
        $now = $this->now();
        if (is_numeric($last) && $now - (float) $last < self::WARN_INTERVAL) {
            return;
        }
        $r['lastWarnAt'] = $now;
        $this->save($r);
        $this->log("[fencepost] {$msg}");
    }

    private function log(string $msg): void
    {
        try {
            ($this->log)($msg);
        } catch (\Throwable) {
        }
    }
}
