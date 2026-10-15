<?php

declare(strict_types=1);

namespace Fencepost\Store;

/** APCu store, shared by every worker of a PHP-FPM pool. */
final class ApcuStore implements Store
{
    private string $key;

    public function __construct(string $id)
    {
        $this->key = 'fencepost:v1:license:' . $id;
    }

    public static function available(): bool
    {
        return function_exists('apcu_enabled') && @apcu_enabled();
    }

    public function load(): ?array
    {
        $ok = false;
        $v = @apcu_fetch($this->key, $ok);
        return $ok && is_array($v) ? $v : null;
    }

    public function save(array $record): void
    {
        @apcu_store($this->key, $record);
    }

    public function lock(int $ttl): bool
    {
        return (bool) @apcu_add($this->key . ':lock', 1, $ttl);
    }

    public function unlock(): void
    {
        @apcu_delete($this->key . ':lock');
    }
}
