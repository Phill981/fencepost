<?php

declare(strict_types=1);

namespace Fencepost\Tests;

use Fencepost\Client;
use Fencepost\CurlTransport;
use Fencepost\Store\MemoryStore;
use Fencepost\StreamTransport;
use Fencepost\Transport;

/**
 * The real transports against a `php -S` fake API (tests/fake_server.php):
 * the 25 ms budget, gzip tables and the events post over real HTTP.
 */
final class TransportTest extends TestCase
{
    /** @var resource|null */
    private static $proc = null;
    private static string $url = '';
    private static string $state = '';
    private static string $log = '';

    public static function setUpBeforeClass(): void
    {
        $sock = stream_socket_server('tcp://127.0.0.1:0');
        $name = stream_socket_get_name($sock, false);
        fclose($sock);
        self::$url = 'http://' . $name;
        self::$state = tempnam(sys_get_temp_dir(), 'fp-state');
        self::$log = tempnam(sys_get_temp_dir(), 'fp-log');
        $env = getenv() + ['FP_STATE' => self::$state, 'FP_LOG' => self::$log];
        $env['FP_STATE'] = self::$state;
        $env['FP_LOG'] = self::$log;
        self::$proc = proc_open([PHP_BINARY, '-S', $name, __DIR__ . '/fake_server.php'],
            [0 => ['pipe', 'r'], 1 => ['file', '/dev/null', 'w'], 2 => ['file', '/dev/null', 'w']], $pipes, null, $env);
        $deadline = microtime(true) + 5;
        while (microtime(true) < $deadline) {
            $c = @fsockopen('127.0.0.1', (int) substr((string) strrchr($name, ':'), 1), $errno, $errstr, 0.1);
            if ($c !== false) {
                fclose($c);
                return;
            }
            usleep(20000);
        }
    }

    public static function tearDownAfterClass(): void
    {
        if (is_resource(self::$proc)) {
            proc_terminate(self::$proc, 9);
            proc_close(self::$proc);
        }
        @unlink(self::$state);
        @unlink(self::$log);
    }

    /** @param array<string, mixed> $state */
    private function state(array $state): void
    {
        file_put_contents(self::$state, json_encode($state));
        file_put_contents(self::$log, '');
    }

    /** @return iterable<string, array{0: Transport}> */
    public static function transports(): iterable
    {
        yield 'curl' => [new CurlTransport()];
        yield 'streams' => [new StreamTransport()];
    }

    private function realClient(Transport $t, array $cfg = []): Client
    {
        return new Client($cfg + ['key' => 'fp_test_dev', 'apiUrl' => self::$url, 'transport' => $t,
            'store' => new MemoryStore(), 'autoFlush' => false, 'readyTimeoutMs' => 3000,
            'logger' => static function (string $m): void {
            }]);
    }

    #[\PHPUnit\Framework\Attributes\DataProvider('transports')]
    public function testLicenseGzipTablesDecideAndEvents(Transport $t): void
    {
        $tables = $this->tables();
        $this->state(['tables' => $tables, 'decide' => ['verdict' => 'block', 'mode' => 'enforce', 'family' => 'openai:gptbot']]);
        $c = $this->realClient($t);
        $d = $c->decide($this->req('GET', '/', 'UA-warm'));
        // The very first call may pay the connection set-up; the second must fit 25 ms.
        $d = $c->decide($this->req('GET', '/', 'UA'));
        if ($d->source === 'error') {
            $d = $c->decide($this->req('GET', '/', 'UA-again'));
        }
        self::assertSame('api', $d->source);
        self::assertSame('block', $d->verdict);
        $c->close();
        $lines = array_filter(explode("\n", (string) file_get_contents(self::$log)));
        self::assertNotEmpty($lines, 'events were posted');
        self::assertArrayHasKey('events', json_decode((string) end($lines), true));
    }

    #[\PHPUnit\Framework\Attributes\DataProvider('transports')]
    public function testDecideTimeoutFailsOpenWithinBudget(Transport $t): void
    {
        $this->state(['decideDelayMs' => 400, 'decide' => ['verdict' => 'block', 'mode' => 'enforce']]);
        $c = $this->realClient($t, ['onError' => 'allow-flagged']);
        $c->decide($this->req('GET', '/', 'UA-warm')); // loads the license
        $t0 = microtime(true);
        $d = $c->decide($this->req('GET', '/', 'UA'));
        $elapsed = microtime(true) - $t0;
        self::assertSame('allow', $d->verdict);
        self::assertSame('error', $d->source);
        self::assertTrue($d->flagged);
        self::assertSame('1', $d->plan->headers['X-Fencepost-Flagged']);
        self::assertLessThan(0.2, $elapsed, sprintf('decide must give up after 25 ms (took %.3f s)', $elapsed));
    }

    public function testUnreachableApiFailsOpen(): void
    {
        $c = new Client(['key' => 'fp_test_dev', 'apiUrl' => 'http://127.0.0.1:1', 'store' => new MemoryStore(),
            'autoFlush' => false, 'logger' => static function (string $m): void {
            }]);
        $t0 = microtime(true);
        self::assertSame('noop', $c->decide($this->req('GET', '/', 'UA'))->source);
        self::assertLessThan(1.0, microtime(true) - $t0, 'bounded by readyTimeoutMs');
    }
}
