<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * The verdict cache: a bounded LRU with per-entry TTL, keyed ip+ua.
 *
 * The LRU lives in the process. Under classic PHP-FPM a process forgets
 * everything between requests, so when APCu is available (and enabled) the
 * cache also writes through to it, where entries are shared by every worker
 * and expire with the same TTL (APCu's own memory limit bounds that tier).
 */
final class Cache
{
    public const DEFAULT_MAX = 10000;
    private const APCU_PREFIX = 'fencepost:v1:verdict:';

    /** @var array<string, array{0: mixed, 1: float}> oldest first */
    private array $items = [];
    private int $max;
    /** @var callable(): float */
    private $clock;

    public function __construct(?int $max = null, ?callable $clock = null, private bool $apcu = false)
    {
        $this->max = $max !== null && $max > 0 ? $max : self::DEFAULT_MAX;
        $this->clock = $clock ?? static fn (): float => microtime(true);
    }

    /**
     * decide's answer depends on the path (route rules and their mode,
     * honeypots, challenge and charge routes) but not on the query, so a
     * verdict for "/" is never reused for "/blog/x" while repeat requests
     * for one page stay cached.
     */
    public static function key(string $ip, string $ua, string $method, string $path): string
    {
        return $ip . "\0" . $ua . "\0" . $method . "\0" . $path;
    }

    public function get(string $key): mixed
    {
        $now = ($this->clock)();
        if (isset($this->items[$key])) {
            $entry = $this->items[$key];
            unset($this->items[$key]);
            if ($now < $entry[1]) {
                $this->items[$key] = $entry; // most recent
                return $entry[0];
            }
        }
        if ($this->apcu) {
            $ok = false;
            $entry = @apcu_fetch(self::APCU_PREFIX . hash('sha256', $key), $ok);
            if ($ok && is_array($entry) && isset($entry[1]) && $now < $entry[1]) {
                $this->put($key, $entry);
                return $entry[0];
            }
        }
        return null;
    }

    /** Stores $value for $ttl seconds. A ttl of 0 (or less) is never cached. */
    public function set(string $key, mixed $value, int $ttl): void
    {
        if ($ttl <= 0) {
            return;
        }
        $entry = [$value, ($this->clock)() + $ttl];
        $this->put($key, $entry);
        if ($this->apcu) {
            @apcu_store(self::APCU_PREFIX . hash('sha256', $key), $entry, $ttl);
        }
    }

    /** @param array{0: mixed, 1: float} $entry */
    private function put(string $key, array $entry): void
    {
        unset($this->items[$key]);
        while (count($this->items) >= $this->max) {
            unset($this->items[array_key_first($this->items)]);
        }
        $this->items[$key] = $entry;
    }

    public function size(): int
    {
        return count($this->items);
    }
}
