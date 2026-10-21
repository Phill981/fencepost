<?php

declare(strict_types=1);

namespace Fencepost\Tests;

use Fencepost\Client;
use Fencepost\ClientIp;
use Fencepost\Extract;
use Nyholm\Psr7\ServerRequest;
use PHPUnit\Framework\Attributes\DataProvider;

/** Shared client-IP vectors (packages/testdata/client-ip.json). */
final class ClientIpTest extends TestCase
{
    /** @return array<string, mixed> */
    private static function vectors(): array
    {
        $raw = file_get_contents(__DIR__ . '/../../testdata/client-ip.json');
        return json_decode((string) $raw, true, 512, JSON_THROW_ON_ERROR);
    }

    /** @return iterable<string, array{0: array<string, mixed>}> */
    public static function configured(): iterable
    {
        foreach (self::vectors()['cases'] as $c) {
            if ($c['trustedProxies'] !== null) {
                yield $c['name'] => [$c];
            }
        }
    }

    /** @return iterable<string, array{0: array<string, mixed>}> */
    public static function unconfigured(): iterable
    {
        foreach (self::vectors()['cases'] as $c) {
            if ($c['trustedProxies'] === null) {
                yield $c['name'] => [$c];
            }
        }
    }

    /**
     * @param array<string, mixed> $c
     * @return array<string, string>
     */
    private static function server(array $c): array
    {
        // PHP SAPIs join repeated headers with ", ".
        $server = ['REQUEST_METHOD' => 'GET', 'REQUEST_URI' => '/', 'REMOTE_ADDR' => $c['peer']];
        foreach ($c['headers'] as [$name, $value]) {
            $key = 'HTTP_' . strtoupper(str_replace('-', '_', $name));
            $server[$key] = isset($server[$key]) ? $server[$key] . ', ' . $value : $value;
        }
        return $server;
    }

    public function testPresetsMatchTheSharedTable(): void
    {
        $v = self::vectors();
        self::assertSame($v['presets'], ClientIp::PRESETS);
        self::assertSame($v['platforms'], ClientIp::PLATFORM_HEADERS);
    }

    public function testPlatformRangesMatchTheSharedTable(): void
    {
        $raw = file_get_contents(__DIR__ . '/../../testdata/platform-ranges.json');
        $shared = json_decode((string) $raw, true, 512, JSON_THROW_ON_ERROR)['platforms'];
        self::assertSame(array_map(static fn (array $p): array => $p['ranges'], $shared), ClientIp::PLATFORM_RANGES);
        self::assertSame(array_map(static fn (array $p): string => $p['header'], $shared), ClientIp::PLATFORM_HEADERS);
        foreach (ClientIp::PLATFORM_RANGES as $ranges) {
            self::assertSame([], ClientIp::compile($ranges)->invalid);
        }
    }

    /** @param array<string, mixed> $c */
    #[DataProvider('unconfigured')]
    public function testUnconfiguredIsThePeerOnly(array $c): void
    {
        self::assertSame($c['want'], Extract::fromServer(self::server($c), [])->ip, 'server');
        $r = new ServerRequest('GET', 'http://example.test/', [], null, '1.1', ['REMOTE_ADDR' => $c['peer']]);
        foreach ($c['headers'] as [$name, $value]) {
            $r = $r->withAddedHeader($name, $value);
        }
        self::assertSame($c['want'], Extract::fromPsr($r)->ip, 'psr');
    }

    /** @param array<string, mixed> $c */
    #[DataProvider('configured')]
    public function testVector(array $c): void
    {
        $trust = ClientIp::compile($c['trustedProxies']);
        self::assertSame($c['want'], Extract::fromServer(self::server($c), [], $trust)->ip, 'server');

        $r = new ServerRequest('GET', 'http://example.test/', [], null, '1.1', ['REMOTE_ADDR' => $c['peer']]);
        foreach ($c['headers'] as [$name, $value]) {
            $r = $r->withAddedHeader($name, $value);
        }
        self::assertSame($c['want'], Extract::fromPsr($r, $trust)->ip, 'psr');
    }

    /** @param array<string, mixed> $c */
    #[DataProvider('unconfigured')]
    public function testUnconfiguredWarnsOnce(array $c): void
    {
        $client = new Client(['logger' => function (string $m): void {
            $this->logs[] = $m;
        }]);
        $client->decideServer(self::server($c), []);
        $client->decideServer(self::server($c), []);
        self::assertSame($c['warns'] ? 1 : 0, $this->logCount('X-Forwarded-For'));
    }

    public function testConfiguredTrustIsSilentAndReportsInvalidEntriesOnce(): void
    {
        $client = new Client(['trustedProxies' => ['loopback', 'nope'], 'logger' => function (string $m): void {
            $this->logs[] = $m;
        }]);
        $client->decideServer(['REQUEST_URI' => '/', 'REMOTE_ADDR' => '127.0.0.1', 'HTTP_X_FORWARDED_FOR' => '203.0.113.7'], []);
        self::assertSame(0, $this->logCount('X-Forwarded-For'));
        self::assertSame(1, $this->logCount('"nope"'));
    }
}
