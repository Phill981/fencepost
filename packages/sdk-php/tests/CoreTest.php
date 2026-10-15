<?php

declare(strict_types=1);

namespace Fencepost\Tests;

use Fencepost\Challenge;
use Fencepost\Client;
use Fencepost\Guard;
use Fencepost\License;
use Fencepost\Middleware;
use Fencepost\Store\FileStore;
use Fencepost\Store\MemoryStore;
use Nyholm\Psr7\Factory\Psr17Factory;
use Nyholm\Psr7\Response;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use Psr\Http\Server\RequestHandlerInterface;

final class CoreTest extends TestCase
{
    private const RID = '/^[0-9A-Z]{26}$/';
    private const HTML = 'text/html,application/xhtml+xml';

    private function fastPathSetup(): void
    {
        $this->api->tablesInline = $this->tables();
        $this->api->policy = ['families' => ['openai:gptbot' => 'block', 'microsoft:bingbot-ai' => 'block'], 'raw_tools' => 'limit'];
    }

    // --- fast path -------------------------------------------------------

    public function testVerifiedFamilyDecidedLocally(): void
    {
        $this->fastPathSetup();
        $c = $this->client(['mode' => 'enforce']);
        [$res, $reached] = $this->serve($c, $this->req('GET', '/blog/x', self::GPTBOT_UA, remote: '20.171.206.9'));
        self::assertSame(403, $res->getStatusCode());
        self::assertFalse($reached);
        self::assertMatchesRegularExpression('/^Access denied\. \(fencepost request [0-9A-Z]{26}\)\n$/', (string) $res->getBody());
        self::assertMatchesRegularExpression(self::RID, $res->getHeaderLine('X-Fencepost-Request-Id'));
        self::assertSame(0, $this->api->counts['decide'], 'a fast-path verdict makes no network call');
        $d = $c->decide($this->req('GET', '/blog/x', self::GPTBOT_UA, remote: '2a01:4f8::9'));
        self::assertSame('fastpath', $d->source);
        self::assertTrue($d->verified);
        self::assertSame('openai:gptbot', $d->family);
    }

    public function testImpersonatorDefersToApi(): void
    {
        $this->fastPathSetup();
        $d = $this->client(['mode' => 'enforce'])->decide($this->req('GET', '/blog/x', self::GPTBOT_UA, remote: '198.51.100.1'));
        self::assertSame('api', $d->source);
        self::assertSame(1, $this->api->counts['decide']);
    }

    public function testSearchEngineTieDefers(): void
    {
        $this->fastPathSetup();
        $d = $this->client(['mode' => 'enforce'])->decide($this->req('GET', '/', 'Mozilla/5.0 (compatible; bingbot/2.0)', remote: '157.55.39.1'));
        self::assertSame('api', $d->source, 'a UA naming a search engine always goes to the API');
    }

    public function testRawToolIsNeverVerified(): void
    {
        $this->fastPathSetup();
        $d = $this->client(['mode' => 'enforce'])->decide($this->req('GET', '/', 'curl/8.4.0'));
        self::assertSame('fastpath', $d->source);
        self::assertSame('limit', $d->verdict);
        self::assertSame('raw-tool', $d->family);
        self::assertFalse($d->verified);
        self::assertSame(429, $d->plan->status);
    }

    public function testNoPolicyEntryDefers(): void
    {
        $this->fastPathSetup();
        $this->api->policy = [];
        $c = $this->client(['mode' => 'enforce']);
        self::assertSame('api', $c->decide($this->req('GET', '/', self::GPTBOT_UA, remote: '20.171.206.9'))->source);
        self::assertSame('api', $c->decide($this->req('GET', '/', 'curl/8'))->source);
    }

    public function testTablesByVersionAreFetched(): void
    {
        $this->api->tablesVersion = 'v-test';
        $this->api->tablesServed = $this->tables();
        $this->api->policy = ['families' => ['openai:gptbot' => 'block']];
        $d = $this->client(['mode' => 'enforce'])->decide($this->req('GET', '/', self::GPTBOT_UA, remote: '20.171.206.9'));
        self::assertSame('fastpath', $d->source);
        self::assertSame(1, $this->api->counts['tables']);
    }

    // --- decide ------------------------------------------------------------

    public function testDecideRequestBodyShape(): void
    {
        $this->client(['site' => 'site_x'])->decide($this->req('POST', '/blog/x?secret=1', 'UA/1', ['accept' => '*/*', 'cookie' => '_fencepost=t1']));
        $req = $this->api->lastDecide();
        self::assertSame(['site', 'rid', 'ip', 'method', 'path', 'ua', 'hdr', 'ja4', 'tok'], array_keys($req));
        self::assertSame('site_x', $req['site']);
        self::assertSame('/blog/x', $req['path'], 'unsigned: bare path');
        self::assertSame([['accept', '*/*']], $req['hdr']);
        self::assertNull($req['ja4']);
        self::assertSame('t1', $req['tok']);
        self::assertSame([Client::DECIDE_TIMEOUT], array_slice($this->api->timeouts, -1), 'decide gets the 25 ms budget');

        $this->client()->decide($this->req('GET', '/a?q=1', 'UA', ['signature-input' => 'x'], host: 'h.example'));
        $req = $this->api->lastDecide();
        self::assertNull($req['site']);
        self::assertSame('h.example', $req['authority']);
        self::assertSame('/a?q=1', $req['path']);
        self::assertNull($req['tok']);
    }

    public function testTimeoutFailsOpenAndFlags(): void
    {
        $this->api->decideFn = static fn (array $r): array => [200, null]; // the transport gave up
        $c = $this->client(['mode' => 'enforce', 'onError' => 'allow-flagged']);
        [$res, $reached] = $this->serve($c, $this->req('GET', '/', 'UA'));
        self::assertSame(200, $res->getStatusCode());
        self::assertTrue($reached);
        self::assertSame('1', $res->getHeaderLine('X-Fencepost-Flagged'));
        $d = $c->decide($this->req('GET', '/', 'UA2'));
        self::assertSame('error', $d->source);
        self::assertTrue($d->flagged);

        [$res] = $this->serve($this->client(['mode' => 'enforce']), $this->req('GET', '/', 'UA3'));
        self::assertFalse($res->hasHeader('X-Fencepost-Flagged'));
    }

    public function testServerErrorsAndBadBodiesFailOpen(): void
    {
        $c = $this->client(['mode' => 'enforce']);
        $bad = [[500, ['verdict' => 'block']], [200, ['verdict' => 'charge']], [200, 'not json'],
            [200, ['verdict' => 'block', 'score' => 'high']], [200, ['verdict' => 'block', 'charged' => 'yes']],
            [200, ['verdict' => 'block', 'score' => 90.5]]];
        foreach ($bad as $i => [$status, $doc]) {
            $this->api->decideFn = static fn (array $r): array => [$status, $doc];
            $d = $c->decide($this->req('GET', '/', "UA{$i}"));
            self::assertSame('allow', $d->verdict, json_encode($doc));
            self::assertSame('error', $d->source);
        }
    }

    public function testNoKeyIsAWarnedNoop(): void
    {
        $c = $this->client(['key' => '']);
        self::assertSame('noop', $c->decide($this->req('GET', '/', 'UA'))->source);
        self::assertSame('noop', $c->decide($this->req('GET', '/', 'UA'))->source);
        self::assertSame(1, $this->logCount('no key configured'));
        self::assertSame(0, $this->api->calls());
    }

    // --- license -----------------------------------------------------------

    public function testPaymentRequiredIsANoopWarnedHourly(): void
    {
        $this->api->licenseStatus = 402;
        $this->api->verdict(['verdict' => 'block']);
        $store = new MemoryStore();
        $c = $this->client(['mode' => 'enforce', 'store' => $store]);
        for ($i = 0; $i < 3; $i++) {
            [$res, $reached] = $this->serve($c, $this->req('GET', '/', 'UA'));
            self::assertSame(200, $res->getStatusCode());
            self::assertTrue($reached);
        }
        self::assertSame(0, $this->api->counts['decide']);
        self::assertSame(1, $this->api->counts['license'], 'the 402 is remembered, not re-fetched per request');
        self::assertSame(1, $this->logCount('402'));
        // A new process (FPM request) sharing the store stays a no-op without refetching.
        $c2 = $this->client(['mode' => 'enforce', 'store' => $store]);
        self::assertSame('noop', $c2->decide($this->req('GET', '/', 'UA'))->source);
        self::assertSame(1, $this->api->counts['license']);
        self::assertSame(1, $this->logCount('402'), 'warned at most once per hour across the pool');
        $this->now += 3601;
        $c2->decide($this->req('GET', '/', 'UA'));
        self::assertSame(2, $this->logCount('402'));
    }

    public function testUnreachableKeepsCachedJwtUntilExpiry(): void
    {
        $this->api->jwtExp = (int) $this->now + 100;
        $store = new MemoryStore();
        $c = $this->client(['store' => $store, 'licenseRefreshMs' => 10000]);
        self::assertSame('api', $c->decide($this->req('GET', '/', 'UA'))->source);
        $this->api->down = true;
        $this->now += 20; // refresh due
        $c2 = $this->client(['store' => $store]);
        $c2->decide($this->req('GET', '/', 'UA2'));
        $c2->onShutdown(); // the end-of-request refresh fails
        $this->api->down = false;
        self::assertSame('api', $this->client(['store' => $store])->decide($this->req('GET', '/', 'UA3'))->source, 'a failed refresh keeps the cached license');
        $this->now += 100;
        self::assertSame('noop', $this->client(['store' => $store])->decide($this->req('GET', '/', 'UA4'))->source);
    }

    public function testRefreshNeverRunsInlineAndRunsAtShutdown(): void
    {
        $store = new MemoryStore();
        $c = $this->client(['store' => $store]);
        $c->decide($this->req('GET', '/', 'UA'));
        self::assertSame(1, $this->api->counts['license'], 'first use fetches inline');
        $this->now += License::REFRESH_DEFAULT + 1;
        $c2 = $this->client(['store' => $store]);
        $c2->decide($this->req('GET', '/', 'UA'));
        self::assertSame(1, $this->api->counts['license'], 'a due refresh never runs on the request path');
        $c2->onShutdown();
        self::assertSame(2, $this->api->counts['license']);
    }

    public function testFailedFirstFetchBacksOffInlineAndRetriesAtShutdown(): void
    {
        $store = new MemoryStore();
        $this->api->down = true;
        $c = $this->client(['store' => $store]);
        self::assertSame('noop', $c->decide($this->req('GET', '/', 'UA'))->source);
        self::assertSame(1, $this->api->counts['license']);
        self::assertSame([0.5], $this->api->timeouts, 'the inline fetch is bounded by readyTimeoutMs');
        self::assertSame('noop', $this->client(['store' => $store])->decide($this->req('GET', '/', 'UA'))->source);
        self::assertSame(1, $this->api->counts['license'], 'other requests back off instead of retrying inline');
        $this->api->down = false;
        $c->onShutdown();
        self::assertSame(2, $this->api->counts['license'], 'retried after the response, with the full budget');
        self::assertSame(License::FETCH_TIMEOUT, $this->api->timeouts[1]);
        self::assertSame('api', $this->client(['store' => $store])->decide($this->req('GET', '/', 'UA'))->source);
    }

    public function testFileStoreSharesTheLicense(): void
    {
        $dir = sys_get_temp_dir() . '/fencepost-test-' . bin2hex(random_bytes(4));
        $this->client(['store' => 'file', 'cacheDir' => $dir])->decide($this->req('GET', '/', 'UA'));
        $this->client(['store' => 'file', 'cacheDir' => $dir])->decide($this->req('GET', '/', 'UA'));
        self::assertSame(1, $this->api->counts['license']);
        $files = glob($dir . '/license-*.json') ?: [];
        self::assertCount(1, $files);
        self::assertSame('0600', substr(sprintf('%o', fileperms($files[0])), -4));
        self::assertStringNotContainsString('fp_test_dev', (string) file_get_contents($files[0]), 'the secret key is never stored');
        array_map('unlink', $files);
        @rmdir($dir);
    }

    public function testJwtExpiryDecoding(): void
    {
        self::assertSame(1900000000, License::decodeJwtExpiry(FakeApi::fakeJwt(1900000000)));
        self::assertNull(License::decodeJwtExpiry('garbage'));
    }

    // --- verdict cache -----------------------------------------------------

    public function testCacheTtlIsHonoured(): void
    {
        $this->api->verdict(['verdict' => 'allow', 'ttl' => 30]);
        $c = $this->client();
        $r = $this->req('GET', '/', 'UA');
        self::assertSame('api', $c->decide($r)->source);
        self::assertSame('cache', $c->decide($r)->source);
        self::assertSame(1, $this->api->counts['decide']);
        $this->now += 31;
        self::assertSame('api', $c->decide($r)->source);
    }

    public function testChallengeChargeAndTtl0AreNeverCached(): void
    {
        $c = $this->client();
        $docs = [
            ['verdict' => 'allow', 'ttl' => 0],
            ['verdict' => 'allow', 'ttl' => 60, 'challenge_required' => true, 'challenge' => 't'],
            ['verdict' => 'allow', 'ttl' => 60, 'charged' => true, 'headers' => ['crawler-charged' => 'USD 0.01']],
            ['verdict' => 'block', 'ttl' => 60, 'status' => 402],
        ];
        foreach ($docs as $i => $doc) {
            $this->api->verdict($doc);
            $r = $this->req('GET', '/', "UA{$i}");
            $c->decide($r);
            self::assertSame('api', $c->decide($r)->source, (string) json_encode($doc));
        }
    }

    // --- enforcement -------------------------------------------------------

    /**
     * @param array<string, mixed> $doc
     * @param array<string, mixed> $cfg
     * @return array{0: ResponseInterface, 1: bool}
     */
    private function enforce(array $doc, array $cfg = [], string $method = 'GET'): array
    {
        $this->api->verdict($doc);
        return $this->serve($this->client($cfg + ['mode' => 'enforce']), $this->req($method, '/blog/x', self::GPTBOT_UA));
    }

    public function testLimit(): void
    {
        [$res, $reached] = $this->enforce(['verdict' => 'limit', 'ttl' => 0]);
        self::assertSame(429, $res->getStatusCode());
        self::assertFalse($reached);
        self::assertSame('60', $res->getHeaderLine('Retry-After'));
        self::assertMatchesRegularExpression('/^Too many requests\. \(fencepost request [0-9A-Z]{26}\)\n$/', (string) $res->getBody());
        self::assertSame((string) strlen((string) $res->getBody()), $res->getHeaderLine('Content-Length'));
        [$res] = $this->enforce(['verdict' => 'limit', 'ttl' => 7]);
        self::assertSame('7', $res->getHeaderLine('Retry-After'));
    }

    public function testBlockStatusFromServerThenPolicy(): void
    {
        [$res] = $this->enforce(['verdict' => 'block', 'status' => 451]);
        self::assertSame(451, $res->getStatusCode());
        $this->api->policy = ['block_status' => 410];
        [$res] = $this->enforce(['verdict' => 'block', 'status' => 200]);
        self::assertSame(410, $res->getStatusCode());
        $this->api->policy = null;
        [$res] = $this->enforce(['verdict' => 'block']);
        self::assertSame(403, $res->getStatusCode());
        self::assertSame('text/plain; charset=utf-8', $res->getHeaderLine('Content-Type'));
    }

    public function testCacheHintPasses(): void
    {
        [$res, $reached] = $this->enforce(['verdict' => 'cache', 'ttl' => 120]);
        self::assertSame(200, $res->getStatusCode());
        self::assertTrue($reached);
        self::assertSame('120', $res->getHeaderLine('X-Fencepost-Cache-Hint'));
    }

    public function testTarpitWaitsThenPasses(): void
    {
        $t0 = microtime(true);
        [$res, $reached] = $this->enforce(['verdict' => 'tarpit'], ['tarpitMs' => 200]);
        self::assertGreaterThanOrEqual(0.19, microtime(true) - $t0);
        self::assertSame(200, $res->getStatusCode());
        self::assertTrue($reached);
        $this->api->verdict(['verdict' => 'tarpit']);
        $d = $this->client(['mode' => 'enforce', 'tarpitMs' => 60000])->decide($this->req('GET', '/', 'UA'));
        self::assertSame(5.0, $d->plan->delay, 'capped at 5 s');
    }

    public function testHeadGetsNoBody(): void
    {
        [$res] = $this->enforce(['verdict' => 'block'], [], 'HEAD');
        self::assertSame(403, $res->getStatusCode());
        self::assertSame('', (string) $res->getBody());
        self::assertNotSame('0', $res->getHeaderLine('Content-Length'));
    }

    public function testPaymentRequired402WithAllowlistedHeadersAndBody(): void
    {
        [$res, $reached] = $this->enforce([
            'verdict' => 'block', 'status' => 402, 'ttl' => 0, 'mode' => 'enforce',
            'headers' => ['crawler-price' => 'USD 0.002', 'Set-Cookie' => 'pwn=1', 'crawler-x' => "a\r\nLocation: https://evil"],
            'body' => 'Payment required.', 'charge' => ['outcome' => 'payment_required'],
        ]);
        self::assertSame(402, $res->getStatusCode());
        self::assertFalse($reached);
        self::assertSame('USD 0.002', $res->getHeaderLine('crawler-price'));
        self::assertFalse($res->hasHeader('Set-Cookie'), 'Set-Cookie is never applied');
        self::assertFalse($res->hasHeader('crawler-x'), 'CRLF values are dropped');
        self::assertFalse($res->hasHeader('Location'));
        self::assertMatchesRegularExpression('/^Payment required\.\n\(fencepost request [0-9A-Z]{26}\)\n$/', (string) $res->getBody());
        [$res] = $this->enforce(['verdict' => 'block', 'status' => 402, 'body' => str_repeat('x', 3000)]);
        self::assertStringStartsWith('Access denied.', (string) $res->getBody(), 'oversized body falls back');
    }

    public function testChargedAllowPassesWithHeader(): void
    {
        $this->api->verdict(['verdict' => 'allow', 'status' => 200, 'charged' => true, 'ttl' => 0,
            'headers' => ['crawler-charged' => 'USD 0.002']]);
        $c = $this->client(['mode' => 'enforce']);
        [$res, $reached] = $this->serve($c, $this->req('GET', '/blog/x', self::GPTBOT_UA, ['crawler-max-price' => 'USD 0.01']));
        self::assertSame(200, $res->getStatusCode());
        self::assertTrue($reached);
        self::assertSame('origin', (string) $res->getBody());
        self::assertSame('USD 0.002', $res->getHeaderLine('crawler-charged'));
        self::assertSame([['crawler-max-price', 'USD 0.01']], $this->api->lastDecide()['hdr']);
        self::assertTrue($c->decide($this->req('GET', '/blog/x', self::GPTBOT_UA))->charged);
    }

    public function testMonitorNeverEnforcesOrAddsPayHeaders(): void
    {
        [$res, $reached] = $this->enforce(['verdict' => 'block', 'status' => 200, 'mode' => 'monitor',
            'headers' => ['crawler-price' => 'USD 0.002']]);
        self::assertSame(200, $res->getStatusCode());
        self::assertTrue($reached);
        self::assertFalse($res->hasHeader('crawler-price'));
        self::assertTrue($res->hasHeader('X-Fencepost-Request-Id'));
    }

    // --- mode --------------------------------------------------------------

    public function testServerEnforceWinsOverLocalMonitor(): void
    {
        $this->api->verdict(['verdict' => 'block', 'mode' => 'enforce']);
        [$res, $reached] = $this->serve($this->client(['mode' => 'monitor']), $this->req('GET', '/', 'UA'));
        self::assertSame(403, $res->getStatusCode());
        self::assertFalse($reached);
    }

    public function testServerMonitorWinsOverLocalEnforce(): void
    {
        $this->api->verdict(['verdict' => 'block', 'mode' => 'monitor']);
        $c = $this->client(['mode' => 'enforce']);
        [$res] = $this->serve($c, $this->req('GET', '/', 'UA'));
        self::assertSame(200, $res->getStatusCode());
        $d = $c->decide($this->req('GET', '/', 'UA2'));
        self::assertSame('monitor', $d->mode);
        self::assertFalse($d->enforced);
    }

    public function testModelessDecisionUsesLocalDefault(): void
    {
        $this->api->verdict(['verdict' => 'block']);
        self::assertSame(403, $this->serve($this->client(['mode' => 'enforce']), $this->req('GET', '/', 'UA'))[0]->getStatusCode());
        self::assertSame(200, $this->serve($this->client(), $this->req('GET', '/', 'UA'))[0]->getStatusCode(), 'default is monitor');
        self::assertSame(200, $this->serve($this->client(['mode' => 'bogus']), $this->req('GET', '/', 'UA'))[0]->getStatusCode());
    }

    public function testOffIsAKillSwitch(): void
    {
        $this->api->verdict(['verdict' => 'block', 'mode' => 'enforce']);
        $c = $this->client(['mode' => 'off']);
        [$res, $reached] = $this->serve($c, $this->req('GET', '/', 'UA'));
        self::assertSame(200, $res->getStatusCode());
        self::assertTrue($reached);
        self::assertSame(['Content-Type' => ['text/plain']], $res->getHeaders(), 'no headers at all');
        self::assertSame('off', $c->decide($this->req('GET', '/', 'UA'))->source);
        self::assertFalse(Guard::protect($c, ['REQUEST_METHOD' => 'GET', 'REQUEST_URI' => '/'], []));
        $c->onShutdown();
        $c->close();
        self::assertSame(0, $this->api->calls(), 'zero network calls');
    }

    public function testRoutesBypass(): void
    {
        $this->api->verdict(['verdict' => 'block']);
        $c = $this->client(['routes' => ['/blog/:path*'], 'mode' => 'enforce']);
        [$res, $reached] = $this->serve($c, $this->req('GET', '/shop', 'UA'));
        self::assertSame(200, $res->getStatusCode());
        self::assertTrue($reached);
        self::assertFalse($res->hasHeader('X-Fencepost-Request-Id'));
        self::assertSame(0, $this->api->calls());
        self::assertSame(403, $this->serve($c, $this->req('GET', '/blog/a', 'UA'))[0]->getStatusCode());
    }

    // --- challenge ---------------------------------------------------------

    private function challengeVerdict(string $mode = 'enforce'): void
    {
        $this->api->verdict(['verdict' => 'allow', 'ttl' => 60, 'mode' => $mode, 'challenge_required' => true,
            'challenge' => 'eyJhIjoiYiJ9.c2ln', 'challenge_difficulty' => 18]);
    }

    public function testHtmlNavigationGetsThePageWithQueryKept(): void
    {
        $this->challengeVerdict();
        [$res, $reached] = $this->serve($this->client(), $this->req('GET', '/blog/x?a=1', self::BROWSER_UA, ['accept' => self::HTML]));
        self::assertSame(200, $res->getStatusCode());
        self::assertFalse($reached);
        self::assertSame('text/html; charset=utf-8', $res->getHeaderLine('Content-Type'));
        self::assertSame('no-store', $res->getHeaderLine('Cache-Control'));
        self::assertSame(Challenge::page('eyJhIjoiYiJ9.c2ln', 18, '/blog/x?a=1'), (string) $res->getBody());
        self::assertStringContainsString('"returnTo":"/blog/x?a=1"', (string) $res->getBody());
    }

    public function testNeverApiCallsAssetsOrTheMarkerReload(): void
    {
        $this->challengeVerdict();
        $c = $this->client();
        foreach ([
            $this->req('GET', '/api/x', self::BROWSER_UA, ['accept' => 'application/json']),
            $this->req('GET', '/app.css', self::BROWSER_UA, ['accept' => self::HTML]),
            $this->req('GET', '/blog/x?a=1&__fp_c=1', self::BROWSER_UA, ['accept' => self::HTML]),
        ] as $r) {
            [$res, $reached] = $this->serve($c, $r);
            self::assertTrue($reached, (string) $r->getUri());
            self::assertSame('origin', (string) $res->getBody());
        }
    }

    public function testMonitorNeverChallenges(): void
    {
        $this->challengeVerdict('monitor');
        [, $reached] = $this->serve($this->client(['mode' => 'enforce']), $this->req('GET', '/', self::BROWSER_UA, ['accept' => self::HTML]));
        self::assertTrue($reached);
    }

    // --- events ------------------------------------------------------------

    public function testEventsAreSentAtTheEndOfTheRequestNeverInline(): void
    {
        $this->api->verdict(['verdict' => 'block']);
        $c = $this->client();
        for ($i = 0; $i < 120; $i++) {
            $c->decide($this->req('GET', '/', "UA{$i}"));
        }
        self::assertSame(0, $this->api->counts['events'], 'record never sends');
        $c->onShutdown();
        self::assertSame([50, 50, 20], array_map('count', $this->api->eventBatches), 'batches of at most 50');
    }

    public function testFlushForLongLivedWorkers(): void
    {
        $this->api->verdict(['verdict' => 'block']);
        $c = $this->client();
        $c->decide($this->req('GET', '/', 'UA'));
        $c->flush();
        self::assertSame(0, $this->api->counts['events'], 'not due: 1 event, 0 s');
        $this->now += 5;
        $c->flush();
        self::assertSame(1, $this->api->counts['events'], 'due after the 5 s interval');
        for ($i = 0; $i < 50; $i++) {
            $c->decide($this->req('GET', '/', "UA{$i}"));
        }
        $c->flush();
        self::assertSame(2, $this->api->counts['events'], 'due at 50');
    }

    public function testSamplingAndFields(): void
    {
        $c = $this->client(['site' => 'site_x']);
        for ($i = 0; $i < 20; $i++) {
            $c->decide($this->req('GET', '/p?q=secret', "UA{$i}", ['referer' => 'https://www.news.example/x?y']));
        }
        $this->api->verdict(['verdict' => 'block', 'family' => 'openai:gptbot', 'verified' => true, 'score' => 90]);
        $c->decide($this->req('GET', '/blog', self::GPTBOT_UA));
        $this->api->verdict(['verdict' => 'allow', 'charged' => true, 'headers' => ['crawler-charged' => 'USD 0.01']]);
        $c->decide($this->req('GET', '/blog', self::GPTBOT_UA));
        $c->close();
        $ev = $this->api->events();
        $allows = array_values(array_filter($ev, static fn (array $e): bool => $e['verdict'] === 'allow' && !array_key_exists('charged', $e)));
        self::assertCount(2, $allows, '1 allow in 10');
        foreach ($allows as $a) {
            self::assertSame(10, $a['sample_rate']);
        }
        self::assertSame(['rid', 'ts', 'site', 'ip', 'ua', 'path', 'method', 'verdict', 'source', 'mode', 'verified', 'referer_host', 'sample_rate'], array_keys($allows[0]));
        self::assertSame('/p', $allows[0]['path']);
        self::assertSame('news.example', $allows[0]['referer_host']);
        self::assertFalse($allows[0]['verified']);
        $block = array_values(array_filter($ev, static fn (array $e): bool => $e['verdict'] === 'block'))[0];
        self::assertSame(1, $block['sample_rate']);
        self::assertTrue($block['verified']);
        self::assertSame(90, $block['score']);
        self::assertSame('openai:gptbot', $block['family']);
        $charged = array_values(array_filter($ev, static fn (array $e): bool => ($e['charged'] ?? null) === true));
        self::assertCount(1, $charged, 'a charged allow is never sampled away');
        self::assertSame(1, $charged[0]['sample_rate']);
        self::assertGreaterThan(1600000000000, $charged[0]['ts'], 'epoch milliseconds');
    }

    public function testRandomSamplingWithoutApcuIsUnbiased(): void
    {
        $c = new Client(['key' => 'fp_test_dev', 'apiUrl' => 'http://fake.test', 'transport' => $this->api,
            'store' => new MemoryStore(), 'autoFlush' => false, 'logger' => static function (string $m): void {
            }]);
        for ($i = 0; $i < 2000; $i++) {
            $c->decide($this->req('GET', '/', "UA{$i}"));
        }
        $c->close();
        $weighted = array_sum(array_column($this->api->events(), 'sample_rate'));
        self::assertGreaterThan(1400, $weighted);
        self::assertLessThan(2600, $weighted);
    }

    public function testFlaggedAllowsAreKept(): void
    {
        $this->api->decideFn = static fn (array $r): array => [500, []];
        $c = $this->client(['onError' => 'allow-flagged']);
        for ($i = 0; $i < 3; $i++) {
            $c->decide($this->req('GET', '/', "UA{$i}"));
        }
        $c->close();
        self::assertCount(3, $this->api->events());
        foreach ($this->api->events() as $e) {
            self::assertTrue($e['flagged']);
            self::assertSame(1, $e['sample_rate']);
        }
    }

    // --- fail open ---------------------------------------------------------

    public function testInternalsThrowingAtEveryStageFailOpen(): void
    {
        foreach (['routes', 'extract', 'fastpath', 'decide', 'enforce'] as $stage) {
            $this->api->verdict(['verdict' => 'block', 'mode' => 'enforce']);
            $c = $this->client(['mode' => 'enforce', 'hook' => static function (string $s) use ($stage): void {
                if ($s === $stage) {
                    throw new \RuntimeException("boom at {$s}");
                }
            }]);
            [$res, $reached] = $this->serve($c, $this->req('GET', '/', 'UA'));
            self::assertSame(200, $res->getStatusCode(), $stage);
            self::assertTrue($reached, $stage);
            self::assertSame('origin', (string) $res->getBody());
            self::assertTrue($res->hasHeader('X-Fencepost-Request-Id'));
            self::assertSame('error', $c->decide($this->req('GET', '/', 'UA'))->source);
        }
    }

    public function testThrowingTransportAndStoreNeverThrow(): void
    {
        $this->api->throws = true;
        $c = $this->client(['mode' => 'enforce']);
        [$res, $reached] = $this->serve($c, $this->req('GET', '/', 'UA'));
        self::assertSame(200, $res->getStatusCode());
        self::assertTrue($reached);
        $c->onShutdown();
        $c->flush(true);

        $broken = new class () implements \Fencepost\Store\Store {
            public function load(): ?array
            {
                throw new \LogicException('disk on fire');
            }

            public function save(array $record): void
            {
                throw new \LogicException('disk on fire');
            }

            public function lock(int $ttl): bool
            {
                throw new \LogicException('disk on fire');
            }

            public function unlock(): void
            {
            }
        };
        $this->api->throws = false;
        $c = $this->client(['mode' => 'enforce', 'store' => $broken]);
        self::assertSame('allow', $c->decide($this->req('GET', '/', 'UA'))->verdict);
        $c->onShutdown();
    }

    public function testHandlerExceptionsAreNotSwallowed(): void
    {
        $handler = new class () implements RequestHandlerInterface {
            public function handle(ServerRequestInterface $request): ResponseInterface
            {
                throw new \DomainException('app bug');
            }
        };
        $f = new Psr17Factory();
        $this->expectException(\DomainException::class);
        (new Middleware($this->client(), $f, $f))->process($this->req('GET', '/', 'UA'), $handler);
    }

    public function testBadConfigNeverThrows(): void
    {
        $c = new Client(['key' => 'k', 'apiUrl' => 'http://[bad', 'routes' => 'not-an-array', 'mode' => 42,
            'transport' => $this->api, 'store' => new MemoryStore(), 'autoFlush' => false, 'logger' => static function (string $m): void {
            }]);
        self::assertSame('allow', $c->decide($this->req('GET', '/', 'UA'))->verdict);
    }

    public function testCloseIsIdempotentAndPasses(): void
    {
        $c = $this->client(['mode' => 'enforce']);
        $c->close();
        $c->close();
        $this->api->verdict(['verdict' => 'block']);
        self::assertSame('noop', $c->decide($this->req('GET', '/', 'UA'))->source);
    }

    public function testDecisionAttributeReachesTheHandler(): void
    {
        $handler = new class () implements RequestHandlerInterface {
            public mixed $seen = null;

            public function handle(ServerRequestInterface $request): ResponseInterface
            {
                $this->seen = $request->getAttribute(Middleware::ATTRIBUTE);
                return new Response(200);
            }
        };
        $f = new Psr17Factory();
        (new Middleware($this->client(), $f))->process($this->req('GET', '/', 'UA'), $handler);
        self::assertInstanceOf(\Fencepost\Decision::class, $handler->seen);
    }
}
