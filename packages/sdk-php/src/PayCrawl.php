<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * Pay-per-crawl (beta) on the SDK side.
 *
 * The decision API answers a charge decision with additive fields: a
 * `headers` map to set on the response (crawler-price on a 402,
 * crawler-charged on a charged allow, crawler-error for a wrong exact
 * price), a plain-text `body` for the 402 and `charged: true` on a charged
 * allow. Those fields come from the network, so they are never applied
 * blindly:
 *
 * - header names must match DECIDE_HEADER_NAME_PATTERN (crawler-*, the only
 *   names the decision API documents); Set-Cookie, Location, Content-Type,
 *   anything with CR/LF or other punctuation is dropped;
 * - values must be at most MAX_DECIDE_HEADER_VALUE characters of printable
 *   ASCII (space and tab allowed, no CR, LF or NUL);
 * - at most MAX_DECIDE_HEADERS headers are kept (names taken sorted);
 * - the body must be at most MAX_DECIDE_BODY_BYTES bytes without NUL,
 *   otherwise the SDK's default text is used.
 */
final class PayCrawl
{
    public const DECIDE_HEADER_NAME_PATTERN = '/^crawler-[a-z0-9-]{1,48}$/D';
    public const MAX_DECIDE_HEADERS = 8;
    public const MAX_DECIDE_HEADER_VALUE = 256;
    public const MAX_DECIDE_BODY_BYTES = 2048;
    public const PRICE_REQUEST_HEADERS = ['crawler-max-price', 'crawler-exact-price'];

    public static function safeHeaderValue(string $v): bool
    {
        return preg_match('/^[\x20-\x7e\t]*$/D', $v) === 1;
    }

    /**
     * The decide `headers` map reduced to the allowlist (lower-case names).
     *
     * @return array<string, string>
     */
    public static function safeHeaders(mixed $raw): array
    {
        if (!is_array($raw)) {
            return [];
        }
        $names = array_values(array_filter(array_keys($raw), 'is_string'));
        sort($names, SORT_STRING);
        $out = [];
        foreach ($names as $name) {
            if (count($out) >= self::MAX_DECIDE_HEADERS) {
                break;
            }
            $v = $raw[$name];
            if (!is_string($v)) {
                continue;
            }
            $key = strtolower($name);
            if (preg_match(self::DECIDE_HEADER_NAME_PATTERN, $key) !== 1) {
                continue;
            }
            $v = trim($v);
            if ($v === '' || strlen($v) > self::MAX_DECIDE_HEADER_VALUE || !self::safeHeaderValue($v)) {
                continue;
            }
            $out[$key] = $v;
        }
        return $out;
    }

    /** Decide's body, or "" when it is too long or unsafe. */
    public static function safeBody(mixed $body): string
    {
        if (!is_string($body) || $body === '' || strlen($body) > self::MAX_DECIDE_BODY_BYTES || str_contains($body, "\0")) {
            return '';
        }
        return $body;
    }

    /**
     * A pay-per-crawl decision: never cached whatever its ttl says (decide
     * sends ttl 0 anyway): every request is priced and ledgered.
     *
     * @param array<string, mixed> $dr
     * @param array<string, string> $headers
     */
    public static function isChargeResponse(array $dr, array $headers): bool
    {
        return (array_key_exists('charge', $dr) && $dr['charge'] !== null)
            || (array_key_exists('charged', $dr) && $dr['charged'] !== null)
            || ($dr['status'] ?? null) === 402
            || $headers !== [];
    }
}
