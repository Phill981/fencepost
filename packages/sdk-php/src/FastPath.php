<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * Behaviour 2: a confident local verdict from the license tables + policy.
 *
 * Compiled tables: ['version' => string, 'families' => list<family>,
 * 'engines' => list<list<string>>], a family being ['id', 'purpose',
 * 'tokens' (lower-cased), 'byIp' (bool), 'prefixes' (Cidr prefixes)].
 */
final class FastPath
{
    public const VERDICTS = ['allow', 'limit', 'cache', 'tarpit', 'block'];

    /** Automation tools that identify themselves honestly. */
    public const RAW_TOOL_RE = '/\b(python-requests|python-urllib|curl|libcurl|wget|go-http-client|scrapy|aiohttp|httpie)\b/i';

    public static function validVerdict(mixed $v): bool
    {
        return is_string($v) && in_array($v, self::VERDICTS, true);
    }

    /** @return list<string> */
    private static function lowerTokens(mixed $list): array
    {
        $out = [];
        foreach (is_array($list) ? $list : [] as $t) {
            if (is_string($t) && $t !== '') {
                $out[] = strtolower($t);
            }
        }
        return $out;
    }

    /**
     * Compiles the tables document (decoded JSON) once.
     *
     * @return array<string, mixed>|null
     */
    public static function compile(mixed $tables): ?array
    {
        if (!is_array($tables)) {
            return null;
        }
        try {
            $families = [];
            foreach (is_array($tables['families'] ?? null) ? $tables['families'] : [] as $f) {
                if (!is_array($f)) {
                    continue;
                }
                $verify = is_array($f['verify'] ?? null) ? $f['verify'] : [];
                $families[] = [
                    'id' => (string) (is_scalar($f['id'] ?? null) ? $f['id'] : ''),
                    'purpose' => (string) (is_scalar($f['purpose'] ?? null) ? $f['purpose'] : ''),
                    'tokens' => self::lowerTokens($f['ua_tokens'] ?? null),
                    'byIp' => $verify === [] || in_array('ip', $verify, true),
                    'prefixes' => Cidr::compile($f['ip_ranges'] ?? null),
                ];
            }
            $engines = [];
            foreach (is_array($tables['search_engines'] ?? null) ? $tables['search_engines'] : [] as $e) {
                if (is_array($e)) {
                    $engines[] = self::lowerTokens($e['ua_tokens'] ?? null);
                }
            }
            return [
                'version' => (string) (is_scalar($tables['version'] ?? null) ? $tables['version'] : ''),
                'families' => $families,
                'engines' => $engines,
            ];
        } catch (\Throwable) {
            return null;
        }
    }

    /** @param array<string, mixed>|null $policy */
    private static function familyVerdict(?array $policy, string $id, string $purpose): ?string
    {
        if ($policy === null) {
            return null;
        }
        $fams = $policy['families'] ?? null;
        if (is_array($fams) && self::validVerdict($fams[$id] ?? null)) {
            return $fams[$id];
        }
        $purposes = $policy['purposes'] ?? null;
        if ($purpose !== '' && is_array($purposes) && self::validVerdict($purposes[$purpose] ?? null)) {
            return $purposes[$purpose];
        }
        if (self::validVerdict($policy['default_family'] ?? null)) {
            return $policy['default_family'];
        }
        return null;
    }

    /**
     * @param list<string> $tokens
     */
    private static function containsAny(string $s, array $tokens): bool
    {
        foreach ($tokens as $t) {
            if (str_contains($s, $t)) {
                return true;
            }
        }
        return false;
    }

    /**
     * A confident local verdict (an info array, see Client), or null to
     * defer to the decide API. Confident means a UA token match with the
     * source IP inside the family's published ranges, or a raw-tool UA, and
     * a policy entry for it. A token match from outside the ranges is an
     * impersonator candidate and always defers. A UA naming a search engine
     * always defers: some operators are both an AI family and a search
     * engine (Bingbot, Applebot) and the API resolves that tie in the search
     * engine's favour.
     *
     * @param array<string, mixed>|null $tables compiled
     * @param array<string, mixed>|null $policy
     * @return array<string, mixed>|null
     */
    public static function decide(Features $f, ?array $tables, ?array $policy): ?array
    {
        try {
            if ($f->ua === '') {
                return null;
            }
            if (preg_match(self::RAW_TOOL_RE, $f->ua) === 1) {
                if ($policy !== null && self::validVerdict($policy['raw_tools'] ?? null)) {
                    // Self-identified, but no operator vouches for it: not verified.
                    return Client::info([
                        'verdict' => $policy['raw_tools'], 'family' => 'raw-tool',
                        'verified' => false, 'reason' => 'fastpath:raw-tool',
                    ]);
                }
                return null;
            }
            if ($tables === null) {
                return null;
            }
            $ua = strtolower($f->ua);
            foreach ($tables['engines'] as $engine) {
                if (self::containsAny($ua, $engine)) {
                    return null;
                }
            }
            foreach ($tables['families'] as $fam) {
                if ($fam['tokens'] === [] || !self::containsAny($ua, $fam['tokens'])) {
                    continue;
                }
                if ($fam['byIp'] && Cidr::inPrefixes($f->ip, $fam['prefixes'])) {
                    $v = self::familyVerdict($policy, $fam['id'], $fam['purpose']);
                    if ($v !== null) {
                        return Client::info([
                            'verdict' => $v, 'family' => $fam['id'], 'verified' => true,
                            'reason' => 'fastpath:' . $fam['id'],
                        ]);
                    }
                }
                // Token matched but not verified locally: impersonator
                // candidate, no ranges, or no policy entry. The API decides.
                return null;
            }
            return null;
        } catch (\Throwable) {
            return null;
        }
    }
}
