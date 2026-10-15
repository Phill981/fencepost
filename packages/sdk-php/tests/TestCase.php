<?php

declare(strict_types=1);

namespace Fencepost\Tests;

use Fencepost\Client;
use Fencepost\Middleware;
use Fencepost\Store\MemoryStore;
use Nyholm\Psr7\Factory\Psr17Factory;
use Nyholm\Psr7\Response;
use Nyholm\Psr7\ServerRequest;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use Psr\Http\Server\RequestHandlerInterface;

abstract class TestCase extends \PHPUnit\Framework\TestCase
{
    public const GPTBOT_UA = 'Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.1; +https://openai.com/gptbot)';
    public const BROWSER_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 Safari/605.1.15';

    protected FakeApi $api;
    /** @var list<string> */
    protected array $logs = [];
    protected float $now;

    protected function setUp(): void
    {
        $this->api = new FakeApi();
        $this->logs = [];
        $this->now = microtime(true);
    }

    /** @param array<string, mixed> $cfg */
    protected function client(array $cfg = []): Client
    {
        return new Client($cfg + [
            'key' => 'fp_test_dev',
            'apiUrl' => 'http://fake.test',
            'transport' => $this->api,
            'store' => new MemoryStore(),
            'autoFlush' => false,
            'logger' => function (string $m): void {
                $this->logs[] = $m;
            },
            'clock' => fn (): float => $this->now,
            'sampler' => $this->deterministicSampler(),
        ]);
    }

    /** The Go SDK's rule: keep the 1st, 11th, 21st ... allow. */
    protected function deterministicSampler(): \Closure
    {
        $n = 0;
        return static function () use (&$n): bool {
            return ++$n % 10 === 1;
        };
    }

    protected function logCount(string $needle): int
    {
        return count(array_filter($this->logs, static fn (string $l): bool => str_contains($l, $needle)));
    }

    /** @param array<string, string> $headers */
    protected function req(string $method, string $target, ?string $ua = null, array $headers = [], string $remote = '203.0.113.7', string $host = 'example.com'): ServerRequestInterface
    {
        $r = new ServerRequest($method, 'http://' . $host . $target, [], null, '1.1', ['REMOTE_ADDR' => $remote]);
        $r = $r->withHeader('Host', $host);
        if ($ua !== null) {
            $r = $r->withHeader('User-Agent', $ua);
        }
        foreach ($headers as $k => $v) {
            $r = $r->withAddedHeader($k, $v);
        }
        return $r;
    }

    /** @return array{0: ResponseInterface, 1: bool} [response, handler reached] */
    protected function serve(Client $client, ServerRequestInterface $request): array
    {
        $handler = new class () implements RequestHandlerInterface {
            public bool $reached = false;

            public function handle(ServerRequestInterface $request): ResponseInterface
            {
                $this->reached = true;
                return new Response(200, ['Content-Type' => 'text/plain'], 'origin');
            }
        };
        $f = new Psr17Factory();
        $response = (new Middleware($client, $f, $f))->process($request, $handler);
        return [$response, $handler->reached];
    }

    /** @return array<string, mixed> */
    protected function tables(): array
    {
        return [
            'version' => 'v-test',
            'families' => [
                ['id' => 'openai:gptbot', 'ua_tokens' => ['GPTBot'], 'purpose' => 'training',
                    'verify' => ['ip', 'wba'], 'ip_ranges' => ['20.171.206.0/24', '2a01:4f8::/32']],
                ['id' => 'microsoft:bingbot-ai', 'ua_tokens' => ['bingbot'], 'purpose' => 'search',
                    'verify' => ['ip'], 'ip_ranges' => ['157.55.39.0/24']],
            ],
            'search_engines' => [
                ['id' => 'microsoft:bingbot', 'ua_tokens' => ['bingbot'], 'rdns_suffixes' => ['.search.msn.com']],
            ],
        ];
    }
}
