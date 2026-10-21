<?php

declare(strict_types=1);

namespace Fencepost\Tests;

use Fencepost\Challenge;
use Fencepost\Path;
use Fencepost\Routes;
use PHPUnit\Framework\Attributes\DataProvider;

/** Shared path vectors (packages/testdata/paths.json) and what they protect. */
final class PathTest extends TestCase
{
    private const HTML = 'text/html,application/xhtml+xml';

    /** @return array<string, mixed> */
    private static function vectors(): array
    {
        $raw = file_get_contents(__DIR__ . '/../../testdata/paths.json');
        return json_decode((string) $raw, true, 512, JSON_THROW_ON_ERROR);
    }

    /** @return iterable<string, array{0: array<string, mixed>}> */
    public static function normalizeCases(): iterable
    {
        foreach (self::vectors()['normalize'] as $c) {
            yield $c['name'] => [$c];
        }
    }

    /** @return iterable<string, array{0: array<string, mixed>}> */
    public static function returnToCases(): iterable
    {
        foreach (self::vectors()['returnTo'] as $c) {
            yield $c['name'] => [$c];
        }
    }

    /** @return iterable<string, array{0: array<string, mixed>}> */
    public static function routeCases(): iterable
    {
        foreach (self::vectors()['routes'] as $c) {
            yield implode(',', $c['patterns']) . ' ' . $c['path'] => [$c];
        }
    }

    /** @param array<string, mixed> $c */
    #[DataProvider('normalizeCases')]
    public function testNormalize(array $c): void
    {
        self::assertSame($c['want'], Path::normalize($c['in']));
        self::assertSame($c['want'], Path::normalize(Path::normalize($c['in'])));
    }

    /** @param array<string, mixed> $c */
    #[DataProvider('returnToCases')]
    public function testReturnTo(array $c): void
    {
        self::assertSame($c['want'], Path::safeReturnTo($c['in']));
    }

    /** @param array<string, mixed> $c */
    #[DataProvider('routeCases')]
    public function testRoutes(array $c): void
    {
        self::assertSame($c['want'], Routes::matches(Path::normalize($c['path']), $c['patterns']));
    }

    public function testHostileReturnToStaysInTheScript(): void
    {
        $hostile = self::vectors()['hostileReturnTo'];
        $page = Challenge::page('t.x', 1, $hostile);
        self::assertSame(1, substr_count($page, '</script>'));
        self::assertSame(1, substr_count($page, '<script>'));
        self::assertSame(1, preg_match('/var c = (\{.*?\});\n/', $page, $m));
        self::assertSame(0, preg_match('/[<>&\x{2028}\x{2029}]/u', $m[1]));
        self::assertSame($hostile, json_decode($m[1], true)['returnTo']);
    }

    private static function returnTo(string $body): string
    {
        preg_match('/var c = (\{.*?\});\n/', $body, $m);
        return (string) (json_decode($m[1] ?? '{}', true)['returnTo'] ?? '');
    }

    public function testChallengeNeverReturnsOffSite(): void
    {
        $this->api->verdict(['verdict' => 'allow', 'mode' => 'enforce', 'challenge_required' => true,
            'challenge' => 'eyJhIjoiYiJ9.c2ln', 'challenge_difficulty' => 18]);
        $c = $this->client();
        foreach (['//evil.com', '//evil.com/x?y=1', '/%2F%2Fevil.com', '/%5C%5Cevil.com'] as $target) {
            [$res, $reached] = $this->serve($c, $this->req('GET', $target, self::BROWSER_UA, ['accept' => self::HTML]));
            self::assertFalse($reached, $target);
            $rt = self::returnTo((string) $res->getBody());
            self::assertStringStartsNotWith('//', $rt, $target);
            self::assertStringStartsNotWith('/\\', $rt, $target);
        }
        // decideServer (REQUEST_URI) too.
        $d = $c->decideServer(['REQUEST_METHOD' => 'GET', 'REQUEST_URI' => '//evil.com', 'REMOTE_ADDR' => '203.0.113.7',
            'HTTP_USER_AGENT' => self::BROWSER_UA, 'HTTP_ACCEPT' => self::HTML], []);
        self::assertStringStartsNotWith('//', self::returnTo((string) $d->plan->body));
    }

    public function testDecideGetsTheNormalisedPathAndRoutesMatchIt(): void
    {
        $this->api->verdict(['verdict' => 'allow', 'ttl' => 0]);
        $c = $this->client(['routes' => ['/blog/*']]);
        foreach (['/%62log/x', '/BLOG/x', '//blog//x', '/a/../blog/x'] as $target) {
            $c->decide($this->req('GET', $target, self::BROWSER_UA));
            self::assertSame('/blog/x', strtolower((string) $this->api->lastDecide()['path']), $target);
        }
        $before = count($this->api->decideBodies);
        $c->decide($this->req('GET', '/blog%2Fx', self::BROWSER_UA));
        self::assertCount($before, $this->api->decideBodies, '/blog%2Fx is not under /blog/*');
    }

    public function testSignedRequestSendsTheExactPath(): void
    {
        $this->api->verdict(['verdict' => 'allow', 'ttl' => 0]);
        $this->client()->decide($this->req('GET', '/caf%C3%A9//x?q=1', 'Bot/1.0',
            ['signature-input' => 'sig1=("@authority");created=1', 'signature' => 'sig1=:AAAA:']));
        self::assertSame('/caf%C3%A9//x?q=1', $this->api->lastDecide()['path']);
    }

    public function testVerdictsAreCachedPerRoute(): void
    {
        $this->api->decideFn = static fn (array $req): array => [200, [
            'verdict' => str_starts_with((string) $req['path'], '/blog') ? 'block' : 'allow', 'ttl' => 60, 'mode' => 'enforce',
        ]];
        $c = $this->client(['mode' => 'enforce']);
        self::assertSame('allow', $c->decide($this->req('GET', '/', self::BROWSER_UA))->verdict);
        self::assertSame('block', $c->decide($this->req('GET', '/blog/x', self::BROWSER_UA))->verdict);
        $c->decide($this->req('POST', '/blog/x', self::BROWSER_UA));
        self::assertSame('cache', $c->decide($this->req('GET', '/blog/x?page=2', self::BROWSER_UA))->source);
        self::assertSame('cache', $c->decide($this->req('GET', '/%62log/x', self::BROWSER_UA))->source);
        self::assertCount(3, $this->api->decideBodies);
    }
}
