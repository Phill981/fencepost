<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * Route patterns (the same grammar as @fencepost/node and the Go SDK):
 *
 *   literal   matches that exact segment
 *   :name     exactly one segment
 *   :name*    zero or more remaining segments (must be last)
 *   :name+    one or more remaining segments (must be last)
 *   *         as last segment: one or more remaining; mid-pattern: exactly one
 *
 * No configured routes means every path matches.
 */
final class Routes
{
    /** @return list<string> */
    public static function segments(string $path): array
    {
        return array_values(array_filter(explode('/', $path), static fn (string $s): bool => $s !== ''));
    }

    /**
     * @param list<string> $pattern
     * @param list<string> $path
     */
    public static function matchOne(array $pattern, array $path): bool
    {
        $n = count($pattern);
        foreach ($pattern as $i => $seg) {
            $last = $i === $n - 1;
            if ($seg === '*') {
                if ($last) {
                    return count($path) >= $i + 1;
                }
                if ($i >= count($path)) {
                    return false;
                }
                continue;
            }
            if (str_starts_with($seg, ':')) {
                if (str_ends_with($seg, '*')) {
                    return true;
                }
                if (str_ends_with($seg, '+')) {
                    return count($path) >= $i + 1;
                }
                if ($i >= count($path)) {
                    return false;
                }
                continue;
            }
            if ($i >= count($path) || $path[$i] !== $seg) {
                return false;
            }
        }
        return count($path) === $n;
    }

    /**
     * Whether $path matches any pattern (or none are configured). Fails
     * open: when in doubt, the request is processed.
     *
     * @param list<string> $patterns
     */
    public static function matches(string $path, array $patterns): bool
    {
        try {
            if ($patterns === []) {
                return true;
            }
            // Case-insensitive, against the normalised path (Path).
            $segs = self::segments(strtolower($path));
            foreach ($patterns as $p) {
                if (self::matchOne(self::segments(strtolower((string) $p)), $segs)) {
                    return true;
                }
            }
            return false;
        } catch (\Throwable) {
            return true;
        }
    }
}
