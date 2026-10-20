<?php

declare(strict_types=1);

namespace Fencepost\Tests;

use Fencepost\Transport;

/** An in-process stand-in for services/decide, plugged in as the Transport. */
final class FakeApi implements Transport
{
    public int $licenseStatus = 200;
    public int $jwtExp;
    /** @var array<string, mixed>|null */
    public ?array $tablesInline = null;
    public ?string $tablesVersion = null;
    /** @var array<string, mixed>|null */
    public ?array $tablesServed = null;
    /** @var array<string, mixed>|null */
    public ?array $policy = null;
    /** @var (\Closure(array<string, mixed>): array{0: int, 1: mixed})|null */
    public ?\Closure $decideFn = null;
    public bool $down = false;
    public bool $throws = false;
    /** @var list<array<string, mixed>> */
    public array $decideBodies = [];
    /** @var list<list<array<string, mixed>>> */
    public array $eventBatches = [];
    /** @var array<string, int> */
    public array $counts = ['license' => 0, 'tables' => 0, 'decide' => 0, 'events' => 0];
    /** @var list<float> */
    public array $timeouts = [];

    public function __construct()
    {
        $this->jwtExp = time() + 86400;
    }

    public static function fakeJwt(int $exp): string
    {
        $enc = static fn (string $s): string => rtrim(strtr(base64_encode($s), '+/', '-_'), '=');
        return $enc('{"alg":"HS256"}') . '.' . $enc('{"exp":' . $exp . ',"site":"site_test"}') . '.sig';
    }

    /** @param array<string, mixed> $body */
    public function verdict(array $body): void
    {
        $this->decideFn = static fn (array $req): array => [200, $body];
    }

    public function calls(): int
    {
        return array_sum($this->counts);
    }

    /** @return array<string, mixed> */
    public function lastDecide(): array
    {
        return $this->decideBodies[count($this->decideBodies) - 1];
    }

    /** @return list<array<string, mixed>> */
    public function events(): array
    {
        return array_merge([], ...$this->eventBatches);
    }

    public function request(string $method, string $url, array $headers, ?string $body, float $timeout, int $limit = 1048576): ?array
    {
        if ($this->throws) {
            throw new \RuntimeException('transport exploded');
        }
        $this->timeouts[] = $timeout;
        $path = (string) parse_url($url, PHP_URL_PATH);
        if ($method === 'GET' && $path === '/v1/license') {
            $this->counts['license']++;
            if ($this->down) {
                return null;
            }
            if (($headers['Authorization'] ?? '') !== 'Bearer fp_test_dev') {
                return [401, ''];
            }
            if ($this->licenseStatus !== 200) {
                return [$this->licenseStatus, '{"error":"x"}'];
            }
            $doc = ['jwt' => self::fakeJwt($this->jwtExp)];
            if ($this->tablesInline !== null) {
                $doc['tables'] = $this->tablesInline;
            } elseif ($this->tablesVersion !== null) {
                $doc['tables'] = $this->tablesVersion;
            }
            if ($this->policy !== null) {
                $doc['policy'] = $this->policy;
            }
            return [200, (string) json_encode($doc)];
        }
        if ($method === 'GET' && str_starts_with($path, '/v1/tables/')) {
            $this->counts['tables']++;
            return [200, (string) json_encode($this->tablesServed)];
        }
        if ($method === 'POST' && $path === '/v1/decide') {
            $this->counts['decide']++;
            $req = json_decode((string) $body, true);
            $this->decideBodies[] = $req;
            if ($this->down) {
                return null;
            }
            [$status, $doc] = $this->decideFn !== null ? ($this->decideFn)($req) : [200, ['verdict' => 'allow', 'ttl' => 0]];
            if ($doc === null) {
                return null; // simulated timeout
            }
            return [$status, is_string($doc) ? $doc : (string) json_encode($doc)];
        }
        if ($method === 'POST' && $path === '/v1/heartbeat') {
            if ($this->down) {
                return null;
            }
            if (str_starts_with($headers['Authorization'] ?? '', 'Bearer ey')) {
                $this->counts['heartbeat'] = ($this->counts['heartbeat'] ?? 0) + 1;
            }
            return [204, ''];
        }
        if ($method === 'POST' && $path === '/v1/events') {
            $this->counts['events']++;
            $this->eventBatches[] = json_decode((string) $body, true)['events'];
            return [202, ''];
        }
        return [404, ''];
    }
}
