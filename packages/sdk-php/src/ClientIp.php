<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * Client IP behind proxies ("trustedProxies"). The same semantics in every
 * Fencepost SDK, pinned by packages/testdata/client-ip.json:
 *
 * 1. A configured platform preset whose header carries one valid address
 *    wins (first configured first).
 * 2. A known peer outside the trusted ranges is the client.
 * 3. Otherwise X-Forwarded-For is walked from the right; the first address
 *    outside the trusted ranges is the client. A malformed entry stops the
 *    walk at the nearest trusted hop; when every hop is trusted the leftmost
 *    entry wins. An unknown peer counts as trusted, so the walk starts at
 *    the rightmost entry.
 *
 * Compile once with ClientIp::compile(); the instance is immutable.
 */
final class ClientIp
{
    public const PRESETS = [
        'loopback' => ['127.0.0.0/8', '::1/128'],
        'private' => [
            '10.0.0.0/8',
            '172.16.0.0/12',
            '192.168.0.0/16',
            '100.64.0.0/10',
            '169.254.0.0/16',
            'fc00::/7',
            'fe80::/10',
        ],
    ];

    /** Platform presets: the header the platform sets and a client cannot. */
    public const PLATFORM_HEADERS = [
        'cloudflare' => 'cf-connecting-ip',
        'vercel' => 'x-vercel-forwarded-for',
        'fly' => 'fly-client-ip',
        'netlify' => 'x-nf-client-connection-ip',
    ];

    /**
     * @param list<array{0: string, 1: int}> $ranges compiled Cidr prefixes
     * @param list<string> $headers platform header names, in configured order
     * @param list<string> $invalid entries that were ignored
     */
    private function __construct(
        public readonly array $ranges,
        public readonly array $headers,
        public readonly array $invalid,
    ) {
    }

    public static function compile(mixed $entries): self
    {
        $ranges = [];
        $headers = [];
        $invalid = [];
        foreach (is_array($entries) ? $entries : [] as $raw) {
            $entry = is_string($raw) ? trim($raw) : '';
            if (isset(self::PRESETS[$entry])) {
                foreach (self::PRESETS[$entry] as $cidr) {
                    $ranges[] = self::parseRange($cidr);
                }
            } elseif (isset(self::PLATFORM_HEADERS[$entry])) {
                if (!in_array(self::PLATFORM_HEADERS[$entry], $headers, true)) {
                    $headers[] = self::PLATFORM_HEADERS[$entry];
                }
            } elseif ($entry !== '' && ($range = self::parseRange($entry)) !== null) {
                $ranges[] = $range;
            } else {
                $invalid[] = is_scalar($raw) ? (string) $raw : get_debug_type($raw);
            }
        }
        /** @var list<array{0: string, 1: int}> $ranges */
        return new self($ranges, $headers, $invalid);
    }

    /**
     * [text, packed bytes] or null.
     *
     * @return array{0: string, 1: string}|null
     */
    private static function parseStrict(string $host): ?array
    {
        if ($host === '' || strlen($host) > 64 || preg_match('~[\[\]/\s]~', $host) === 1) {
            return null;
        }
        if (str_contains($host, ':')) {
            $pct = strpos($host, '%');
            if ($pct !== false) {
                $host = substr($host, 0, $pct);
            }
        }
        $bin = Cidr::parseAddr($host);
        if ($bin === null) {
            return null;
        }
        $text = strtolower($host);
        if (preg_match('/^::ffff:(\d{1,3}(?:\.\d{1,3}){3})$/', $text, $m) === 1) {
            $text = $m[1];
        }
        return [$text, $bin];
    }

    /**
     * One address token: surrounding blanks, brackets and a port are dropped.
     *
     * @return array{0: string, 1: string}|null
     */
    public static function parseAddress(mixed $raw): ?array
    {
        if (!is_string($raw)) {
            return null;
        }
        $s = trim($raw);
        if (str_starts_with($s, '[')) {
            $close = strpos($s, ']');
            if ($close === false) {
                return null;
            }
            $rest = substr($s, $close + 1);
            if ($rest !== '' && preg_match('/^:\d{1,5}$/', $rest) !== 1) {
                return null;
            }
            $s = substr($s, 1, $close - 1);
        } elseif (substr_count($s, ':') === 1) {
            // "a.b.c.d:port" (one colon is never IPv6)
            [$host, $port] = explode(':', $s, 2);
            if (preg_match('/^\d{1,5}$/', $port) !== 1) {
                return null;
            }
            $s = $host;
        }
        return self::parseStrict($s);
    }

    /** @return array{0: string, 1: int}|null */
    private static function parseRange(string $entry): ?array
    {
        $parts = explode('/', $entry, 2);
        $parsed = self::parseStrict($parts[0]);
        if ($parsed === null) {
            return null;
        }
        $bin = $parsed[1];
        $width = strlen($bin) * 8;
        if (!isset($parts[1])) {
            return [$bin, $width];
        }
        if (preg_match('/^\d{1,3}$/', $parts[1]) !== 1) {
            return null;
        }
        $bits = (int) $parts[1];
        if ($width === 32 && str_contains($parts[0], ':')) {
            $bits -= 96; // "::ffff:1.2.3.0/120" -> "1.2.3.0/24"
        }
        if ($bits < 0 || $bits > $width) {
            return null;
        }
        return Cidr::parsePrefix(inet_ntop($bin) . '/' . $bits);
    }

    private function trusted(string $bin): bool
    {
        foreach ($this->ranges as $p) {
            if (Cidr::prefixContains($p, $bin)) {
                return true;
            }
        }
        return false;
    }

    /**
     * The client IP; "" when nothing usable is known.
     *
     * @param array<string, string> $headers lower-cased name => joined value
     */
    public function resolve(array $headers, string $peer): string
    {
        foreach ($this->headers as $name) {
            $parsed = self::parseAddress($headers[$name] ?? null);
            if ($parsed !== null) {
                return $parsed[0];
            }
        }
        $peerAddr = self::parseAddress($peer);
        if ($peerAddr !== null && !$this->trusted($peerAddr[1])) {
            return $peerAddr[0];
        }
        $candidate = $peerAddr === null ? '' : $peerAddr[0];
        $entries = $headers['x-forwarded-for'] ?? '';
        if (trim($entries) === '') {
            return $candidate;
        }
        foreach (array_reverse(explode(',', $entries)) as $hop) {
            $parsed = self::parseAddress($hop);
            if ($parsed === null) {
                return $candidate;
            }
            if (!$this->trusted($parsed[1])) {
                return $parsed[0];
            }
            $candidate = $parsed[0];
        }
        return $candidate;
    }
}
