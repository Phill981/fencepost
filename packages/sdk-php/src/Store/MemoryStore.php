<?php

declare(strict_types=1);

namespace Fencepost\Store;

/** In-process store: tests, and long-lived runtimes (RoadRunner, Swoole, FrankenPHP workers). */
final class MemoryStore implements Store
{
    /** @var array<string, mixed>|null */
    private ?array $record = null;
    private bool $locked = false;

    public function load(): ?array
    {
        return $this->record;
    }

    public function save(array $record): void
    {
        $this->record = $record;
    }

    public function lock(int $ttl): bool
    {
        if ($this->locked) {
            return false;
        }
        $this->locked = true;
        return true;
    }

    public function unlock(): void
    {
        $this->locked = false;
    }
}
