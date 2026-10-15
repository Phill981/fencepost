<?php

declare(strict_types=1);

namespace Fencepost\Store;

/**
 * Where the license record lives between requests. Under classic PHP-FPM
 * nothing survives a request in memory, so the record goes to APCu (shared
 * by the pool) or a file; long-lived runtimes may use MemoryStore.
 */
interface Store
{
    /** @return array<string, mixed>|null */
    public function load(): ?array;

    /** @param array<string, mixed> $record */
    public function save(array $record): void;

    /**
     * Takes a short exclusive lock (so one worker refreshes, not the whole
     * pool). Returns false when someone else holds it.
     */
    public function lock(int $ttl): bool;

    public function unlock(): void;
}
