<?php

declare(strict_types=1);

namespace Fencepost\Tests;

use Fencepost\Cache;
use Fencepost\Challenge;
use Fencepost\Cidr;
use Fencepost\Client;
use Fencepost\ClientIp;
use Fencepost\Extract;
use Fencepost\PayCrawl;
use Fencepost\Routes;

final class UnitTest extends TestCase
{
    public function testCidrIpv4(): void
    {
        self::assertTrue(Cidr::contains('20.171.206.0/24', '20.171.206.9'));
        self::assertFalse(Cidr::contains('20.171.206.0/24', '20.171.207.9'));
        self::assertTrue(Cidr::contains('20.15.240.77/20', '20.15.255.1'), 'host bits are ignored');
        self::assertTrue(Cidr::contains('192.0.2.1', '192.0.2.1'), 'a bare IP is a /32');
        self::assertFalse(Cidr::contains('192.0.2.1', '192.0.2.2'));
        self::assertTrue(Cidr::contains('0.0.0.0/0', '8.8.8.8'));
    }

    public function testCidrIpv6AndMapped(): void
    {
        self::assertTrue(Cidr::contains('2a01:4f8::/32', '2a01:4f8:c17:1::5'));
        self::assertFalse(Cidr::contains('2a01:4f8::/32', '2a01:4f9::1'));
        self::assertTrue(Cidr::contains('20.171.206.0/24', '::ffff:20.171.206.9'), 'IPv4-mapped IPv6 matches IPv4 ranges');
        self::assertTrue(Cidr::contains('::ffff:1.2.3.0/120', '1.2.3.4'));
        self::assertTrue(Cidr::contains('fe80::/10', 'fe80::1%eth0'), 'zones are dropped');
        self::assertFalse(Cidr::contains('2a01:4f8::/32', '20.171.206.9'), 'families never cross');
    }

    public function testCidrInvalidInputNeverThrows(): void
    {
        self::assertFalse(Cidr::contains('not-a-cidr', '1.2.3.4'));
        self::assertFalse(Cidr::contains('1.2.3.0/33', '1.2.3.4'));
        self::assertFalse(Cidr::contains('1.2.3.0/24', ''));
        self::assertFalse(Cidr::contains('1.2.3.0/24', '1.2.3.4/24'));
        self::assertFalse(Cidr::contains(null, 42));
        self::assertCount(1, Cidr::compile(['1.2.3.0/24', 'junk', 42]));
    }

    public function testRoutePatterns(): void
    {
        $cases = [
            ['/blog', '/blog', true], ['/blog', '/blog/x', false],
            ['/blog/:slug', '/blog/x', true], ['/blog/:slug', '/blog/x/y', false], ['/blog/:slug', '/blog', false],
            ['/blog/:path*', '/blog', true], ['/blog/:path*', '/blog/a/b/c', true], ['/blog/:path*', '/blog2', false],
            ['/docs/:rest+', '/docs', false], ['/docs/:rest+', '/docs/a/b', true],
            ['/docs/*', '/docs', false], ['/docs/*', '/docs/a/b', true],
            ['/api/*/items', '/api/v1/items', true], ['/api/*/items', '/api/v1/x/items', false],
        ];
        foreach ($cases as [$pattern, $path, $want]) {
            self::assertSame($want, Routes::matches($path, [$pattern]), "{$pattern} vs {$path}");
        }
        self::assertTrue(Routes::matches('/anything', []), 'no routes means every path');
    }

    public function testExtractSelectedHeadersInOrder(): void
    {
        $f = Extract::fromPsr($this->req('get', '/x', 'UA', [
            'sec-fetch-mode' => 'navigate', 'accept' => 'text/html', 'x-other' => 'drop',
            'accept-language' => 'en', 'crawler-max-price' => 'USD 0.01', 'sec-fetch-dest' => 'document',
        ]));
        self::assertSame([['accept', 'text/html'], ['accept-language', 'en'], ['sec-fetch-dest', 'document'],
            ['sec-fetch-mode', 'navigate'], ['crawler-max-price', 'USD 0.01']], $f->hdr);
        self::assertSame('GET', $f->method);
        self::assertSame('203.0.113.7', $f->ip);
    }

    public function testRepeatedHeaderLinesAreJoined(): void
    {
        $r = $this->req('GET', '/', 'UA')->withAddedHeader('Signature', 'a=:x:')->withAddedHeader('Signature', 'b=:y:');
        self::assertSame([['signature', 'a=:x:, b=:y:']], Extract::fromPsr($r)->hdr);
    }

    public function testWebBotAuthSignedOnlyAuthorityAndQuery(): void
    {
        $signed = Extract::fromPsr($this->req('GET', '/a?q=1', 'UA', [
            'signature' => 'sig1=:abc:', 'signature-input' => 'sig1=("@authority");tag="web-bot-auth"',
            'signature-agent' => '"https://chatgpt.com"',
        ], host: 'shop.example'));
        self::assertSame(['signature', 'signature-input', 'signature-agent'], array_column($signed->hdr, 0));
        self::assertSame('shop.example', $signed->authority);
        self::assertSame('q=1', $signed->query);

        $plain = Extract::fromPsr($this->req('GET', '/a?q=1', 'UA'));
        self::assertSame('', $plain->authority);
        self::assertSame('', $plain->query, 'unsigned traffic never sends the query');
    }

    public function testExtractFromServerArray(): void
    {
        $f = Extract::fromServer([
            'REQUEST_METHOD' => 'post', 'REQUEST_URI' => '/blog/x?secret=1', 'QUERY_STRING' => 'secret=1',
            'REMOTE_ADDR' => '198.51.100.4', 'HTTP_HOST' => 'example.com', 'HTTP_USER_AGENT' => 'UA',
            'HTTP_ACCEPT' => '*/*', 'HTTP_X_FORWARDED_FOR' => '20.171.206.9', 'HTTP_SIGNATURE_INPUT' => 'x',
        ], ['_fencepost' => 'tok.1']);
        self::assertSame('/blog/x', $f->path);
        self::assertSame('POST', $f->method);
        self::assertSame('198.51.100.4', $f->ip);
        self::assertSame('tok.1', $f->tok);
        self::assertSame('secret=1', $f->query);
        self::assertSame('example.com', $f->authority);
        self::assertSame([['accept', '*/*'], ['signature-input', 'x']], $f->hdr);
    }

    public function testTokenFromHeaderAndCookie(): void
    {
        self::assertSame('tok.x.42', Extract::fromPsr($this->req('GET', '/', 'UA', ['cookie' => 'a=1; _fencepost=tok%2Ex.42']))->tok);
        self::assertSame('hdr', Extract::fromPsr($this->req('GET', '/', 'UA', ['x-fencepost-token' => 'hdr', 'cookie' => '_fencepost=c']))->tok);
    }

    public function testTrustProxy(): void
    {
        $r = $this->req('GET', '/', 'UA', ['x-forwarded-for' => '192.0.2.66, 20.171.206.9 , 10.0.0.1']);
        self::assertSame('203.0.113.7', Extract::fromPsr($r)->ip, 'XFF is ignored by default');
        // trustProxy is loopback + private walked from the right: never the
        // spoofable leftmost entry, and a public peer is the client itself.
        $trust = (new \ReflectionProperty(Client::class, 'trust'))->getValue(new Client(['trustProxy' => true]));
        self::assertInstanceOf(ClientIp::class, $trust);
        self::assertSame('203.0.113.7', Extract::fromPsr($r, $trust)->ip);
        $private = $this->req('GET', '/', 'UA', ['x-forwarded-for' => '192.0.2.66, 20.171.206.9 , 10.0.0.1'], remote: '10.0.0.2');
        self::assertSame('20.171.206.9', Extract::fromPsr($private, $trust)->ip);
    }

    public function testRefererHostRule(): void
    {
        self::assertSame('news.ycombinator.com', Extract::refererHost('https://News.YCombinator.com:443/item?id=1#x', 'example.com'));
        self::assertSame('google.com', Extract::refererHost('https://www.google.com/search?q=secret', 'example.com'));
        self::assertSame('evil.com', Extract::refererHost('http://user:pw@evil.com/p', 'example.com'));
        self::assertSame('', Extract::refererHost('https://www.example.com/page', 'example.com:8080'), 'same site');
        self::assertSame('', Extract::refererHost('https://example.com/', 'example.com, proxy.internal'), 'first XFH entry');
        self::assertSame('', Extract::refererHost('ftp://files.example.org/', 'example.com'));
        self::assertSame('', Extract::refererHost('android-app://com.x', 'example.com'));
        self::assertSame('', Extract::refererHost('not a url', 'example.com'));
        self::assertSame('[2001:db8::1]', Extract::refererHost('http://[2001:DB8::1]:8080/x', 'example.com'));
        $f = Extract::fromPsr($this->req('GET', '/', 'UA', ['referer' => 'https://other.org/a?b', 'x-forwarded-host' => 'public.example'], host: 'internal:3000'));
        self::assertSame('other.org', $f->refererHost);
    }

    public function testPayCrawlHeaderAllowlist(): void
    {
        $out = PayCrawl::safeHeaders([
            'crawler-price' => 'USD 0.002', 'Crawler-Error' => 'InvalidCrawlerExactPrice',
            'set-cookie' => 'a=b', 'location' => 'https://evil', 'content-type' => 'x',
            'crawler-bad' => "a\r\nSet-Cookie: x=y", 'crawler-nul' => "a\0b",
            'crawler-long' => str_repeat('x', 257), 'crawler-num' => 5, 'crawler_bad' => 'x',
        ]);
        self::assertSame(['crawler-error' => 'InvalidCrawlerExactPrice', 'crawler-price' => 'USD 0.002'], $out);
        $many = [];
        for ($i = 1; $i <= 12; $i++) {
            $many[sprintf('crawler-h%02d', $i)] = 'v';
        }
        self::assertCount(8, PayCrawl::safeHeaders($many));
        self::assertSame([], PayCrawl::safeHeaders('nope'));
        self::assertSame('pay', PayCrawl::safeBody('pay'));
        self::assertSame('', PayCrawl::safeBody(str_repeat('x', 2049)));
        self::assertSame('', PayCrawl::safeBody("a\0b"));
    }

    public function testCacheTtlAndLru(): void
    {
        $now = 1000.0;
        $c = new Cache(2, static function () use (&$now): float {
            return $now;
        });
        $c->set('a', 1, 10);
        $c->set('z', 0, 0);
        self::assertNull($c->get('z'), 'ttl 0 is never cached');
        self::assertSame(1, $c->get('a'));
        $now += 10;
        self::assertNull($c->get('a'), 'expired at ttl');
        $c->set('a', 1, 10);
        $c->set('b', 2, 10);
        $c->get('a');
        $c->set('c', 3, 10);
        self::assertNull($c->get('b'), 'least recently used is evicted');
        self::assertSame(2, $c->size());
    }

    public function testChallengePageIsByteIdenticalToGo(): void
    {
        self::assertSame((string) file_get_contents(__DIR__ . '/fixtures/page1.html'),
            Challenge::page('eyJhIjoiYiJ9.c2ln', 18, "/blog/x?a=1&b=</script><b>\u{2028}é"));
        self::assertSame((string) file_get_contents(__DIR__ . '/fixtures/page2.html'), Challenge::page('tok.sig', 0, '/'));
    }

    public function testCanChallenge(): void
    {
        self::assertTrue(Challenge::canChallenge('/blog/x', '', 'text/html,application/xhtml+xml'));
        self::assertFalse(Challenge::canChallenge('/api/x', '', 'application/json'));
        self::assertFalse(Challenge::canChallenge('/app.js', '', 'text/html'));
        self::assertFalse(Challenge::canChallenge('/img/a.PNG', '', 'text/html'));
        self::assertTrue(Challenge::canChallenge('/v1.2/page', '', 'text/html'), 'a dot in a directory is not an extension');
        self::assertFalse(Challenge::canChallenge('/blog/x', 'a=1&__fp_c=1', 'text/html'));
    }
}
