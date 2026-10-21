<?php

declare(strict_types=1);

namespace Fencepost;

use Fencepost\Store\ApcuStore;
use Fencepost\Store\FileStore;
use Fencepost\Store\MemoryStore;
use Fencepost\Store\Store;
use Psr\Http\Message\ServerRequestInterface;

/**
 * A configured Fencepost SDK instance.
 *
 * The one absolute rule: nothing here throws on your request path. Every
 * internal failure resolves to an allow decision (fail-open).
 *
 * Config keys (only "key" is required; without it the SDK warns once and
 * passes everything):
 *
 *   key              Fencepost secret key (fp_live_... / fp_test_...)
 *   apiUrl           default $FENCEPOST_API_URL, else https://api.fencepost.dev
 *   site             site identifier sent with decide and event calls
 *   mode             "monitor" (default) | "enforce": the default for decisions
 *                    that carry no mode of their own; a mode from the decision
 *                    API always wins. "off" is the kill switch.
 *   routes           path patterns; requests matching none bypass the SDK
 *                    (case-insensitive, against the normalised path)
 *   onError          "allow" (default) | "allow-flagged"
 *   tarpitMs         tarpit delay (default 2000, capped at 5000)
 *   trustedProxies   proxies whose X-Forwarded-For entries are believed: CIDRs,
 *                    addresses, "loopback", "private", or a platform
 *                    ("cloudflare", "vercel", "fly", "netlify"; counted only
 *                    without a socket peer, from its published ranges or
 *                    through a trusted proxy); unset: the socket peer only,
 *                    no header is read (warned once), [] trusts nothing
 *   trustProxy       legacy, ignored with trustedProxies: shorthand for
 *                    ['loopback', 'private'] (no longer the leftmost
 *                    X-Forwarded-For)
 *   maxCacheEntries  verdict LRU bound (default 10000)
 *   readyTimeoutMs   budget of the inline first license fetch (default 500)
 *   flushIntervalMs  event batch interval for long-lived workers (default 5000)
 *   licenseRefreshMs license refresh interval (default 6 h)
 *   store            "auto" (APCu, else file) | "apcu" | "file" | "memory" | a Store
 *   cacheDir         directory of the file store (default sys temp dir/fencepost)
 *   transport        a Transport (default CurlTransport, else StreamTransport)
 *   logger           callable(string) or an object with warning() (PSR-3 style)
 *   autoFlush        send events / refresh the license at the end of the request (default true)
 *   finishRequest    call fastcgi_finish_request() first when there is work (default true)
 */
final class Client
{
    public const VERSION = '0.1.0';
    public const DECIDE_TIMEOUT = 0.025;
    public const KEEPALIVE_TIMEOUT = 5.0;
    public const MAX_TARPIT = 5.0;
    public const DEFAULT_TARPIT = 2.0;
    public const DEFAULT_API_URL = 'https://api.fencepost.dev';

    public const HEADER_REQUEST_ID = 'X-Fencepost-Request-Id';
    public const HEADER_CACHE_HINT = 'X-Fencepost-Cache-Hint';
    public const HEADER_FLAGGED = 'X-Fencepost-Flagged';

    public const MODE_MONITOR = 'monitor';
    public const MODE_ENFORCE = 'enforce';
    public const MODE_OFF = 'off';
    public const ON_ERROR_ALLOW = 'allow';
    public const ON_ERROR_ALLOW_FLAGGED = 'allow-flagged';

    private const CROCKFORD = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

    private string $apiUrl = self::DEFAULT_API_URL;
    private string $site = '';
    private string $mode = self::MODE_MONITOR;
    private bool $off = false;
    private string $onError = self::ON_ERROR_ALLOW;
    /** @var list<string> */
    private array $routes = [];
    private float $tarpit = self::DEFAULT_TARPIT;
    private ?ClientIp $trust = null;
    private bool $warnedForwardedFor = false;
    private bool $closed = false;
    private bool $warnedNoKey = false;
    private bool $autoFlush = true;
    private bool $finishRequest = true;
    private bool $shutdownRegistered = false;
    /** @var callable(): float */
    private $clock;
    /** @var callable(string): void */
    private $log;
    /** @var (callable(string): void)|null */
    private $hook = null;

    private ?Transport $transport = null;
    private ?License $license = null;
    private ?Events $events = null;
    private Cache $cache;

    /** @param array<string, mixed> $config */
    public function __construct(array $config = [])
    {
        $this->clock = static fn (): float => microtime(true);
        $this->log = static function (string $msg): void {
            error_log($msg);
        };
        $this->cache = new Cache();
        try {
            $this->configure($config);
        } catch (\Throwable) {
            // A bad config degrades to a pass-through no-op.
            $this->license = null;
            $this->events = null;
            $this->closed = true;
        }
    }

    /** @param array<string, mixed> $c */
    private function configure(array $c): void
    {
        if (isset($c['clock']) && is_callable($c['clock'])) {
            $this->clock = $c['clock'];
        }
        if (isset($c['hook']) && is_callable($c['hook'])) {
            $this->hook = $c['hook'];
        }
        $logger = $c['logger'] ?? null;
        if (is_callable($logger)) {
            $this->log = static function (string $msg) use ($logger): void {
                $logger($msg);
            };
        } elseif (is_object($logger) && method_exists($logger, 'warning')) {
            $this->log = static function (string $msg) use ($logger): void {
                $logger->warning($msg);
            };
        }

        $url = is_string($c['apiUrl'] ?? null) ? $c['apiUrl'] : '';
        if ($url === '') {
            $env = getenv('FENCEPOST_API_URL');
            $url = is_string($env) ? $env : '';
        }
        $this->apiUrl = rtrim($url === '' ? self::DEFAULT_API_URL : $url, '/');
        $this->site = is_string($c['site'] ?? null) ? $c['site'] : '';
        $this->routes = array_values(array_map('strval', is_array($c['routes'] ?? null) ? $c['routes'] : []));
        $this->onError = ($c['onError'] ?? null) === self::ON_ERROR_ALLOW_FLAGGED ? self::ON_ERROR_ALLOW_FLAGGED : self::ON_ERROR_ALLOW;
        if (isset($c['tarpitMs']) && is_numeric($c['tarpitMs'])) {
            $this->tarpit = (float) $c['tarpitMs'] / 1000;
        }
        $this->tarpit = min(max($this->tarpit, 0.0), self::MAX_TARPIT);
        if (($c['trustProxy'] ?? false) === true) {
            // Legacy shorthand for trustedProxies ['loopback', 'private'].
            $this->trust = ClientIp::compile(['loopback', 'private']);
        }
        if (is_array($c['trustedProxies'] ?? null)) {
            $this->trust = ClientIp::compile($c['trustedProxies']);
            if ($this->trust->invalid !== []) {
                $this->log('[fencepost] trustedProxies ignores '
                    . implode(', ', array_map(static fn (string $e): string => json_encode($e) ?: '?', $this->trust->invalid))
                    . ' (not a preset, address or CIDR)');
            }
        }
        $this->autoFlush = ($c['autoFlush'] ?? true) !== false;
        $this->finishRequest = ($c['finishRequest'] ?? true) !== false;

        $apcu = ApcuStore::available();
        $storeOpt = $c['store'] ?? 'auto';
        $maxEntries = isset($c['maxCacheEntries']) && is_int($c['maxCacheEntries']) ? $c['maxCacheEntries'] : null;
        $this->cache = new Cache($maxEntries, $this->clock, $apcu && $storeOpt !== 'memory' && !($storeOpt instanceof Store));

        $mode = strtolower(trim(is_string($c['mode'] ?? null) ? $c['mode'] : ''));
        if ($mode === self::MODE_ENFORCE) {
            $this->mode = self::MODE_ENFORCE;
        } elseif ($mode === self::MODE_OFF) {
            $this->off = true; // Kill switch: no license, no events, nothing.
            return;
        }

        $key = is_string($c['key'] ?? null) ? $c['key'] : '';
        if ($key === '') {
            return;
        }
        $transport = $c['transport'] ?? null;
        $this->transport = $transport instanceof Transport
            ? $transport
            : (CurlTransport::available() ? new CurlTransport() : new StreamTransport());

        $id = substr(hash('sha256', $key . '|' . $this->apiUrl), 0, 32);
        if ($storeOpt instanceof Store) {
            $store = $storeOpt;
        } elseif ($storeOpt === 'memory') {
            $store = new MemoryStore();
        } elseif ($storeOpt === 'file' || ($storeOpt !== 'apcu' && !$apcu)) {
            $store = new FileStore($id, is_string($c['cacheDir'] ?? null) ? $c['cacheDir'] : null);
        } else {
            $store = new ApcuStore($id);
        }

        $ms = static fn (string $k, float $def) => isset($c[$k]) && is_numeric($c[$k]) && $c[$k] > 0 ? (float) $c[$k] : $def;
        $this->license = new License(
            $key, $this->apiUrl, $this->transport, $store, $this->clock, $this->log,
            (int) ($ms('licenseRefreshMs', License::REFRESH_DEFAULT * 1000) / 1000),
            $ms('readyTimeoutMs', 500) / 1000,
        );
        $sampler = isset($c['sampler']) && is_callable($c['sampler']) ? $c['sampler'] : null;
        $this->events = new Events(
            $this->apiUrl, $this->transport,
            fn (): ?string => $this->license?->jwt(),
            $this->clock, $ms('flushIntervalMs', 5000) / 1000, $sampler, $apcu,
        );
    }

    public function isOff(): bool
    {
        return $this->off;
    }

    /**
     * Classifies one PSR-7 request without touching the response. Never
     * throws and never blocks on reporting; it may wait up to 25 ms for the
     * API (and, the very first time, up to readyTimeoutMs for the license).
     * A tarpit verdict is returned as $plan->delay, not slept.
     */
    public function decide(ServerRequestInterface $request): Decision
    {
        return $this->run(
            static fn (): string => Path::normalize($request->getUri()->getPath()),
            fn (): Features => Extract::fromPsr($request, $this->trust),
            static fn (): bool => $request->hasHeader('X-Forwarded-For'),
        );
    }

    /**
     * The same from a $_SERVER-shaped array (plain PHP; Laravel and Symfony:
     * $request->server->all() and $request->cookies->all()).
     *
     * @param array<string, mixed>|null $server defaults to $_SERVER
     * @param array<string, mixed>|null $cookies defaults to $_COOKIE
     */
    public function decideServer(?array $server = null, ?array $cookies = null): Decision
    {
        $server ??= $_SERVER;
        $cookies ??= $_COOKIE;
        return $this->run(
            fn (): string => Extract::fromServer($server, [])->path,
            fn (): Features => Extract::fromServer($server, $cookies, $this->trust),
            static fn (): bool => isset($server['HTTP_X_FORWARDED_FOR']),
        );
    }

    /**
     * Sends queued events now. Without $force only when a batch is due (50
     * queued or 5 s since the last send): call it after each response in a
     * long-lived worker. Never throws.
     */
    public function flush(bool $force = false): void
    {
        try {
            $this->events?->flush($force);
        } catch (\Throwable) {
        }
    }

    /**
     * Idle keep-alive for cron or a scheduler: PHP has no background timer, so
     * a site without traffic makes no call and shows "stale" in the
     * dashboard. Call this every 5 minutes (cron, Laravel's scheduler,
     * Symfony Scheduler); it loads the license (fetching it if there is none
     * or a refresh is due), sends POST /v1/heartbeat and returns whether
     * decide accepted it. Never throws; false without a key, in mode "off",
     * without a license or when the API is unreachable.
     */
    public function keepAlive(float $timeout = self::KEEPALIVE_TIMEOUT): bool
    {
        try {
            if ($this->closed || $this->license === null || $this->transport === null) {
                return false;
            }
            $this->license->ensureLoaded();
            $this->license->refreshIfDue();
            $jwt = $this->license->jwt();
            if ($jwt === null) {
                return false;
            }
            $res = $this->transport->request('POST', $this->apiUrl . '/v1/heartbeat',
                ['Authorization' => 'Bearer ' . $jwt], null, $timeout > 0 ? $timeout : self::KEEPALIVE_TIMEOUT, 4096);
            return $res !== null && $res[0] >= 200 && $res[0] <= 299;
        } catch (\Throwable) {
            return false;
        }
    }

    /** Flushes everything; the client then passes every request. Idempotent. */
    public function close(): void
    {
        if ($this->closed) {
            return;
        }
        $this->flush(true);
        $this->closed = true;
    }

    /** End-of-request work: a due license refresh and the queued events. */
    public function onShutdown(): void
    {
        try {
            if ($this->license === null || $this->events === null) {
                return;
            }
            if ($this->events->pending() === 0 && !$this->license->refreshDue()) {
                return;
            }
            if ($this->finishRequest) {
                // Send the response to the client before doing network work.
                if (function_exists('fastcgi_finish_request')) {
                    @fastcgi_finish_request();
                } elseif (function_exists('litespeed_finish_request')) {
                    @litespeed_finish_request();
                }
            }
            $this->license->refreshIfDue();
            $this->events->flush(true);
        } catch (\Throwable) {
        }
    }

    /** ulid-like: 10 chars Crockford base32 time + 16 random. */
    public static function requestId(?float $now = null): string
    {
        $t = max(0, (int) floor(($now ?? microtime(true)) * 1000));
        $out = '';
        for ($i = 0; $i < 10; $i++) {
            $out = self::CROCKFORD[$t % 32] . $out;
            $t = intdiv($t, 32);
        }
        try {
            $rand = random_bytes(16);
        } catch (\Throwable) {
            $rand = str_repeat("\0", 16);
        }
        for ($i = 0; $i < 16; $i++) {
            $out .= self::CROCKFORD[ord($rand[$i]) & 31];
        }
        return $out;
    }

    /**
     * A verdict info array with every field defaulted.
     *
     * @param array<string, mixed> $kw
     * @return array<string, mixed>
     */
    public static function info(array $kw = []): array
    {
        return $kw + [
            'verdict' => 'allow', 'challengeRequired' => false, 'challenge' => '',
            'challengeDifficulty' => 0, 'score' => 0, 'family' => '', 'verified' => false,
            'ttl' => 0, 'reason' => '', 'status' => 0, 'mode' => '', 'headers' => [],
            'body' => '', 'charged' => null, 'charge' => false,
        ];
    }

    /**
     * @param callable(): string $path
     * @param callable(): Features $extract
     */
    /** @param callable(): bool $hasForwardedFor */
    private function run(callable $path, callable $extract, callable $hasForwardedFor): Decision
    {
        $rid = self::requestId(($this->clock)());
        try {
            return $this->decideInner($path, $extract, $hasForwardedFor, $rid);
        } catch (\Throwable) {
            return $this->passDecision($rid, Decision::SOURCE_ERROR);
        }
    }

    private function stage(string $name): void
    {
        if ($this->hook !== null) {
            ($this->hook)($name);
        }
    }

    private function log(string $msg): void
    {
        try {
            ($this->log)($msg);
        } catch (\Throwable) {
        }
    }

    /**
     * @param callable(): string $pathFn
     * @param callable(): Features $extractFn
     * @param callable(): bool $hasForwardedFor
     */
    private function decideInner(callable $pathFn, callable $extractFn, callable $hasForwardedFor, string $rid): Decision
    {
        if ($this->off) {
            return new Decision('allow', $rid, self::MODE_OFF, false, Decision::SOURCE_OFF, new Plan());
        }
        $this->stage('routes');
        if (!Routes::matches($pathFn(), $this->routes)) {
            return new Decision('allow', $rid, $this->mode, false, Decision::SOURCE_BYPASS, new Plan());
        }
        if ($this->trust === null && !$this->warnedForwardedFor && $hasForwardedFor()) {
            $this->warnedForwardedFor = true;
            $this->log('[fencepost] requests carry X-Forwarded-For but trustedProxies is not set: the client IP '
                . 'is the socket peer only and X-Forwarded-For is ignored. Behind a proxy, set '
                . 'trustedProxies (README "Client IP and proxies").');
        }
        if ($this->license === null || $this->closed) {
            if ($this->license === null && !$this->warnedNoKey) {
                $this->warnedNoKey = true;
                $this->log('[fencepost] no key configured; SDK is a no-op (requests pass through)');
            }
            return $this->passDecision($rid, Decision::SOURCE_NOOP);
        }

        $this->registerShutdown();
        $this->license->ensureLoaded();
        $jwt = $this->license->jwt();
        if ($jwt === null) {
            return $this->passDecision($rid, Decision::SOURCE_NOOP); // 402, expired or not loaded
        }

        $this->stage('extract');
        $f = $extractFn();
        [$tables, $policy] = $this->license->snapshot();

        $flagged = false;
        $this->stage('fastpath');
        $info = FastPath::decide($f, $tables, $policy);
        if ($info !== null) {
            $source = Decision::SOURCE_FASTPATH;
        } else {
            $key = Cache::key($f->ip, $f->ua, $f->method, $f->path);
            $cached = $this->cache->get($key);
            if (is_array($cached)) {
                $info = $cached;
                $source = Decision::SOURCE_CACHE;
            } else {
                $this->stage('decide');
                $api = $this->callDecide($f, $rid, $jwt);
                if ($api !== null) {
                    $info = $api;
                    $source = Decision::SOURCE_API;
                    // A challenge is per navigation: never cache a challenged
                    // verdict. A pay-per-crawl decision is never cached either:
                    // every request is priced and ledgered (decide sends ttl 0).
                    if ($api['ttl'] > 0 && !$api['challengeRequired'] && !$api['charge']) {
                        $this->cache->set($key, $api, $api['ttl']);
                    }
                } else {
                    $info = self::info(['reason' => 'decide-unavailable']);
                    $source = Decision::SOURCE_ERROR;
                    $flagged = $this->onError === self::ON_ERROR_ALLOW_FLAGGED;
                }
            }
        }

        $mode = $this->effectiveMode($info['mode']);

        $this->stage('enforce');
        if ($info['challengeRequired'] && $info['challenge'] !== '' && $mode === self::MODE_ENFORCE
            && Challenge::canChallenge($f->path, $f->rawQuery, Extract::headerValue($f->hdr, 'accept'))) {
            $d = $this->challengeDecision($info, $f->path, $f->rawQuery, $rid, $mode);
            if ($d !== null) {
                $this->report($f, $d);
                return $d;
            }
        }

        $d = $this->buildDecision($info, $source, $mode, $rid, $flagged, $policy);
        $this->report($f, $d);
        return $d;
    }

    private function registerShutdown(): void
    {
        if ($this->shutdownRegistered || !$this->autoFlush) {
            return;
        }
        $this->shutdownRegistered = true;
        // Registered from inside a shutdown function, so it runs after the
        // application's own shutdown functions (which may still write output).
        register_shutdown_function(function (): void {
            register_shutdown_function([$this, 'onShutdown']);
        });
    }

    /**
     * The decision API's mode wins: it is the matched route rule's mode (or
     * the site default) set in the dashboard, so flipping a route to enforce
     * there takes effect with no redeploy. The configured mode is only the
     * default for decisions that carry none (fast-path, fail-open).
     */
    private function effectiveMode(mixed $server): string
    {
        return $server === self::MODE_MONITOR || $server === self::MODE_ENFORCE ? $server : $this->mode;
    }

    /**
     * Behaviour 3: POST /v1/decide with a hard 25 ms deadline.
     *
     * @return array<string, mixed>|null
     */
    private function callDecide(Features $f, string $rid, string $jwt): ?array
    {
        try {
            // A signed request sends the exact path its signature covers; the
            // decision API normalises it before matching routes.
            $path = $f->rawPath !== '' ? $f->rawPath : $f->path;
            if ($f->query !== '') {
                $path .= '?' . $f->query;
            }
            $body = [
                'site' => $this->site === '' ? null : $this->site,
                'rid' => $rid, 'ip' => $f->ip, 'method' => $f->method, 'path' => $path, 'ua' => $f->ua,
            ];
            if ($f->authority !== '') {
                $body['authority'] = $f->authority;
            }
            $body['hdr'] = $f->hdr;
            $body['ja4'] = null;
            $body['tok'] = $f->tok === '' ? null : $f->tok;
            $raw = json_encode($body, JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
            if ($raw === false || $this->transport === null) {
                return null;
            }
            $res = $this->transport->request('POST', $this->apiUrl . '/v1/decide', [
                'Authorization' => 'Bearer ' . $jwt,
                'Content-Type' => 'application/json',
            ], $raw, self::DECIDE_TIMEOUT);
            if ($res === null || $res[0] < 200 || $res[0] > 299) {
                return null;
            }
            return self::parseDecide(json_decode($res[1], true));
        } catch (\Throwable) {
            return null;
        }
    }

    /**
     * Validates a decide response the way the Go SDK's JSON decoding does: a
     * field of the wrong type makes the whole response invalid (fail open).
     *
     * @return array<string, mixed>|null
     */
    public static function parseDecide(mixed $dr): ?array
    {
        if (!is_array($dr) || !FastPath::validVerdict($dr['verdict'] ?? null)) {
            return null;
        }
        $typed = static function (string $k, string $type, mixed $def) use ($dr): mixed {
            $v = $dr[$k] ?? null;
            if ($v === null) {
                return $def;
            }
            $ok = match ($type) {
                'int' => is_int($v),
                'string' => is_string($v),
                'bool' => is_bool($v),
                default => false,
            };
            if (!$ok) {
                throw new \UnexpectedValueException($k);
            }
            return $v;
        };
        try {
            $info = self::info([
                'verdict' => $dr['verdict'],
                'challengeRequired' => $typed('challenge_required', 'bool', false),
                'challenge' => $typed('challenge', 'string', ''),
                'challengeDifficulty' => $typed('challenge_difficulty', 'int', 0),
                'score' => $typed('score', 'int', 0),
                'family' => $typed('family', 'string', ''),
                'verified' => $typed('verified', 'bool', false),
                'ttl' => $typed('ttl', 'int', 0),
                'reason' => $typed('reason', 'string', ''),
                'status' => $typed('status', 'int', 0),
                'mode' => $typed('mode', 'string', ''),
            ]);
            $body = $typed('body', 'string', '');
            $charged = $typed('charged', 'bool', null);
        } catch (\UnexpectedValueException) {
            return null;
        }
        $info['headers'] = PayCrawl::safeHeaders($dr['headers'] ?? null);
        $info['body'] = PayCrawl::safeBody($body);
        if (PayCrawl::isChargeResponse($dr, $info['headers'])) {
            $info['charge'] = true;
            $info['charged'] = $charged === true;
        }
        return $info;
    }

    /**
     * Serves the proof-of-work page; null passes the request instead: a
     * challenge is never worth failing a request.
     *
     * @param array<string, mixed> $info
     */
    private function challengeDecision(array $info, string $path, string $query, string $rid, string $mode): ?Decision
    {
        try {
            $returnTo = $query === '' ? $path : $path . '?' . $query;
            $html = Challenge::page($info['challenge'], $info['challengeDifficulty'], $returnTo);
            return new Decision(
                $info['verdict'], $rid, $mode, true, Decision::SOURCE_API,
                new Plan(Plan::KIND_RESPOND, [
                    'Content-Type' => 'text/html; charset=utf-8',
                    'Cache-Control' => 'no-store',
                    self::HEADER_REQUEST_ID => $rid,
                ], 200, $html),
                $info['score'], $info['family'], $info['verified'], 0, 'challenge',
            );
        } catch (\Throwable) {
            return null;
        }
    }

    /**
     * Behaviour 4: the enforcement plan. Monitor never enforces.
     *
     * @param array<string, mixed> $info
     * @param array<string, mixed>|null $policy
     */
    private function buildDecision(array $info, string $source, string $mode, string $rid, bool $flagged, ?array $policy): Decision
    {
        $headers = [self::HEADER_REQUEST_ID => $rid];
        if ($flagged) {
            $headers[self::HEADER_FLAGGED] = '1';
        }
        $plan = new Plan(Plan::KIND_PASS, $headers);
        $enforced = false;

        if ($mode === self::MODE_ENFORCE) {
            // Pay-per-crawl headers (crawler-price on a 402, crawler-charged on
            // a charged allow), allowlisted to crawler-* names. Never in monitor.
            foreach ($info['headers'] as $k => $v) {
                $headers[$k] = $v;
            }
            switch ($info['verdict']) {
                case 'cache':
                    // Serving snapshots is the platform's job in v1: pass with a hint.
                    $headers[self::HEADER_CACHE_HINT] = $info['ttl'] > 0 ? (string) $info['ttl'] : '1';
                    $plan = new Plan(Plan::KIND_PASS, $headers);
                    $enforced = true;
                    break;
                case 'limit':
                    $headers['Retry-After'] = (string) ($info['ttl'] > 0 ? $info['ttl'] : 60);
                    $headers['Content-Type'] = 'text/plain; charset=utf-8';
                    $plan = new Plan(Plan::KIND_RESPOND, $headers, 429, "Too many requests. (fencepost request {$rid})\n");
                    $enforced = true;
                    break;
                case 'tarpit':
                    $plan = new Plan(Plan::KIND_PASS, $headers, 0, '', $this->tarpit);
                    $enforced = true;
                    break;
                case 'block':
                    $status = 403;
                    $bs = $policy['block_status'] ?? null;
                    if ($info['status'] >= 400 && $info['status'] <= 599) {
                        $status = $info['status'];
                    } elseif (is_int($bs) && $bs >= 400 && $bs <= 599) {
                        $status = $bs;
                    }
                    $headers['Content-Type'] = 'text/plain; charset=utf-8';
                    $body = "Access denied. (fencepost request {$rid})\n";
                    if ($info['body'] !== '') {
                        // A pay-per-crawl 402: decide's explanation, then the request id.
                        $body = $info['body'];
                        if (!str_ends_with($body, "\n")) {
                            $body .= "\n";
                        }
                        $body .= "(fencepost request {$rid})\n";
                    }
                    $plan = new Plan(Plan::KIND_RESPOND, $headers, $status, $body);
                    $enforced = true;
                    break;
                default:
                    $plan = new Plan(Plan::KIND_PASS, $headers);
            }
        }

        return new Decision(
            $info['verdict'], $rid, $mode, $enforced, $source, $plan, $info['score'], $info['family'],
            $info['verified'], $info['ttl'], $info['reason'], $flagged, $info['charged'],
        );
    }

    private function passDecision(string $rid, string $source): Decision
    {
        return new Decision('allow', $rid, $this->mode, false, $source,
            new Plan(Plan::KIND_PASS, [self::HEADER_REQUEST_ID => $rid]));
    }

    /** Event fields exactly as the Go SDK sends them, in the same order. */
    private function report(Features $f, Decision $d): void
    {
        if ($this->events === null) {
            return;
        }
        try {
            $e = ['rid' => $d->requestId, 'ts' => (int) floor(($this->clock)() * 1000)];
            if ($this->site !== '') {
                $e['site'] = $this->site;
            }
            $e += [
                'ip' => $f->ip, 'ua' => $f->ua, 'path' => $f->path, 'method' => $f->method,
                'verdict' => $d->verdict, 'source' => $d->source, 'mode' => $d->mode,
            ];
            if ($d->family !== '') {
                $e['family'] = $d->family;
            }
            if ($d->score !== 0) {
                $e['score'] = $d->score;
            }
            if ($d->flagged) {
                $e['flagged'] = true;
            }
            if ($d->charged !== null) {
                $e['charged'] = $d->charged;
            }
            $e['verified'] = $d->verified;
            $e['referer_host'] = $f->refererHost;
            $this->events->record($e);
        } catch (\Throwable) {
        }
    }
}
