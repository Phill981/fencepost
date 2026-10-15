<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * CIDR matching for IPv4 and IPv6 (inet_pton, no extension needed). Nothing
 * here throws: unparseable input is simply "no match".
 *
 * A compiled prefix is [string $networkBytes, int $bits].
 */
final class Cidr
{
    /**
     * Parses an IPv4 or IPv6 address into packed bytes, dropping any zone
     * ("fe80::1%eth0") and unmapping IPv4-mapped IPv6 ("::ffff:192.0.2.1")
     * so it matches IPv4 ranges. Null when the input is not an address.
     */
    public static function parseAddr(mixed $raw): ?string
    {
        if (!is_string($raw)) {
            return null;
        }
        $s = trim($raw);
        if ($s === '' || strlen($s) > 64 || str_contains($s, '/')) {
            return null;
        }
        $pct = strpos($s, '%');
        if ($pct !== false) {
            $s = substr($s, 0, $pct);
        }
        if (str_starts_with($s, '[') && str_ends_with($s, ']')) {
            $s = substr($s, 1, -1);
        }
        // inet_pton accepts IPv4 with leading zeros on some platforms; reject them.
        if (preg_match('/(^|\.)0\d/', $s) === 1 && !str_contains($s, ':')) {
            return null;
        }
        $bin = @inet_pton($s);
        if ($bin === false) {
            return null;
        }
        if (strlen($bin) === 16 && str_starts_with($bin, str_repeat("\0", 10) . "\xff\xff")) {
            $bin = substr($bin, 12);
        }
        return $bin;
    }

    /**
     * Parses "20.15.240.0/20", "2a01:4f8::/32" or a bare IP (a single-host
     * prefix). Host bits are allowed and ignored.
     *
     * @return array{0: string, 1: int}|null
     */
    public static function parsePrefix(mixed $raw): ?array
    {
        if (!is_string($raw)) {
            return null;
        }
        $s = trim($raw);
        if (!str_contains($s, '/')) {
            $addr = self::parseAddr($s);
            return $addr === null ? null : [$addr, strlen($addr) * 8];
        }
        [$addrPart, $bitsPart] = explode('/', $s, 2);
        if (preg_match('/^\d{1,3}$/', $bitsPart) !== 1) {
            return null;
        }
        $bits = (int) $bitsPart;
        $pct = strpos($addrPart, '%');
        if ($pct !== false) {
            $addrPart = substr($addrPart, 0, $pct);
        }
        $bin = @inet_pton(trim($addrPart));
        if ($bin === false) {
            return null;
        }
        if ($bits > strlen($bin) * 8) {
            return null;
        }
        if (strlen($bin) === 16 && str_starts_with($bin, str_repeat("\0", 10) . "\xff\xff")) {
            // "::ffff:1.2.3.0/120" -> "1.2.3.0/24"
            $bits -= 96;
            if ($bits < 0) {
                return null;
            }
            $bin = substr($bin, 12);
        }
        return [self::mask($bin, $bits), $bits];
    }

    private static function mask(string $bin, int $bits): string
    {
        $out = '';
        $len = strlen($bin);
        for ($i = 0; $i < $len; $i++) {
            $keep = max(0, min(8, $bits - $i * 8));
            $m = $keep === 0 ? 0 : (0xff << (8 - $keep)) & 0xff;
            $out .= chr(ord($bin[$i]) & $m);
        }
        return $out;
    }

    /** @param array{0: string, 1: int} $prefix */
    public static function prefixContains(array $prefix, string $addr): bool
    {
        [$net, $bits] = $prefix;
        if (strlen($net) !== strlen($addr)) {
            return false; // families never cross
        }
        return self::mask($addr, $bits) === $net;
    }

    /** Whether $ip falls inside $cidr. */
    public static function contains(mixed $cidr, mixed $ip): bool
    {
        $prefix = self::parsePrefix($cidr);
        $addr = self::parseAddr($ip);
        if ($prefix === null || $addr === null) {
            return false;
        }
        return self::prefixContains($prefix, $addr);
    }

    /**
     * Parses ranges once; unparseable entries are skipped.
     *
     * @return list<array{0: string, 1: int}>
     */
    public static function compile(mixed $ranges): array
    {
        $out = [];
        foreach (is_array($ranges) ? $ranges : [] as $r) {
            $p = self::parsePrefix($r);
            if ($p !== null) {
                $out[] = $p;
            }
        }
        return $out;
    }

    /** @param list<array{0: string, 1: int}> $prefixes */
    public static function inPrefixes(string $ip, array $prefixes): bool
    {
        if ($prefixes === []) {
            return false;
        }
        $addr = self::parseAddr($ip);
        if ($addr === null) {
            return false;
        }
        foreach ($prefixes as $p) {
            if (self::prefixContains($p, $addr)) {
                return true;
            }
        }
        return false;
    }
}
