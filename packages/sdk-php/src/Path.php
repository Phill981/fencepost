<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * Request-path normalisation, the same in every Fencepost SDK and pinned by
 * packages/testdata/paths.json. The normalised path is what the decision API
 * sees, what `routes` matches, what the verdict cache is keyed by and what
 * events report: "/%62log/x", "//blog//x" and "/a/../blog/x" are all
 * "/blog/x", so an encoding trick cannot dodge a route rule.
 */
final class Path
{
    /** Escapes that stay encoded: they would change the path's structure. */
    private const KEEP_ENCODED = [0x25 => true, 0x2F => true, 0x3F => true, 0x23 => true];

    private static function pct(int $b): string
    {
        return sprintf('%%%02X', $b);
    }

    private static function isControl(int $b): bool
    {
        return $b < 0x20 || $b === 0x7F;
    }

    /**
     * Length of the valid UTF-8 sequence starting at $i, or 0.
     *
     * @param list<int> $data
     */
    private static function utf8Length(array $data, int $i): int
    {
        $b0 = $data[$i];
        $lo = 0x80;
        $hi = 0xBF;
        if ($b0 >= 0xC2 && $b0 <= 0xDF) {
            $n = 2;
        } elseif ($b0 >= 0xE0 && $b0 <= 0xEF) {
            $n = 3;
            if ($b0 === 0xE0) {
                $lo = 0xA0;
            }
            if ($b0 === 0xED) {
                $hi = 0x9F;
            }
        } elseif ($b0 >= 0xF0 && $b0 <= 0xF4) {
            $n = 4;
            if ($b0 === 0xF0) {
                $lo = 0x90;
            }
            if ($b0 === 0xF4) {
                $hi = 0x8F;
            }
        } else {
            return 0;
        }
        if ($i + $n > count($data)) {
            return 0;
        }
        for ($k = 1; $k < $n; $k++) {
            $b = $data[$i + $k];
            if ($b < ($k === 1 ? $lo : 0x80) || $b > ($k === 1 ? $hi : 0xBF)) {
                return 0;
            }
        }
        return $n;
    }

    private static function decode(string $raw): string
    {
        $data = [];
        $escaped = [];
        $len = strlen($raw);
        for ($i = 0; $i < $len; $i++) {
            if ($raw[$i] === '%' && $i + 2 < $len && ctype_xdigit(substr($raw, $i + 1, 2))) {
                $data[] = (int) hexdec(substr($raw, $i + 1, 2));
                $escaped[] = true;
                $i += 2;
                continue;
            }
            $data[] = ord($raw[$i]);
            $escaped[] = false;
        }
        $out = '';
        $n = count($data);
        for ($i = 0; $i < $n;) {
            $b = $data[$i];
            if ($b < 0x80) {
                $keep = self::isControl($b) || ($escaped[$i] && isset(self::KEEP_ENCODED[$b]));
                $out .= $keep ? self::pct($b) : chr($b);
                $i++;
                continue;
            }
            $l = self::utf8Length($data, $i);
            if ($l === 0) {
                $out .= self::pct($b);
                $i++;
                continue;
            }
            for ($k = 0; $k < $l; $k++) {
                $out .= chr($data[$i + $k]);
            }
            $i += $l;
        }
        return $out;
    }

    private static function resolveDots(string $path): string
    {
        $segs = explode('/', $path);
        $stack = [];
        $trailing = false;
        $n = count($segs);
        for ($i = 1; $i < $n; $i++) {
            $seg = $segs[$i];
            $last = $i === $n - 1;
            if ($seg === '' || $seg === '.' || $seg === '..') {
                if ($seg === '..') {
                    array_pop($stack);
                }
                if ($last) {
                    $trailing = true;
                }
                continue;
            }
            $stack[] = $seg;
        }
        if ($stack === []) {
            return '/';
        }
        return '/' . implode('/', $stack) . ($trailing ? '/' : '');
    }

    /** The normalised form of a request path (no query). Never throws. */
    public static function normalize(string $raw): string
    {
        try {
            if ($raw === '') {
                return '/';
            }
            $d = self::decode($raw);
            return self::resolveDots(str_starts_with($d, '/') ? $d : '/' . $d);
        } catch (\Throwable) {
            return '/';
        }
    }

    /**
     * The challenge page's return address: a same-origin path, else "/". A
     * leading "//" or "/\" is another host to the browser, and browsers drop
     * tabs and newlines before parsing ("/\t/evil.com" is "//evil.com").
     */
    public static function safeReturnTo(string $target): string
    {
        if (!str_starts_with($target, '/')) {
            return '/';
        }
        if (strlen($target) > 1 && ($target[1] === '/' || $target[1] === '\\')) {
            return '/';
        }
        if (preg_match('/[\x00-\x1f\x7f]/', $target) === 1) {
            return '/';
        }
        return $target;
    }
}
