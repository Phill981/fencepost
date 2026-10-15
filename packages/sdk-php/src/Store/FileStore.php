<?php

declare(strict_types=1);

namespace Fencepost\Store;

/**
 * File store (the fallback without APCu): one JSON file per key + API URL,
 * written atomically (temp file + rename) with mode 0600. The secret key is
 * never part of the file name or content; the file holds the license JWT,
 * the tables and the policy snapshot.
 */
final class FileStore implements Store
{
    private string $file;
    /** @var resource|null */
    private $lockHandle = null;

    public function __construct(string $id, ?string $dir = null)
    {
        $dir = $dir ?? (rtrim(sys_get_temp_dir(), DIRECTORY_SEPARATOR) . DIRECTORY_SEPARATOR . 'fencepost');
        $this->file = rtrim($dir, DIRECTORY_SEPARATOR) . DIRECTORY_SEPARATOR . 'license-' . $id . '.json';
    }

    public function path(): string
    {
        return $this->file;
    }

    public function load(): ?array
    {
        $raw = @file_get_contents($this->file);
        if ($raw === false || $raw === '') {
            return null;
        }
        $v = json_decode($raw, true);
        return is_array($v) ? $v : null;
    }

    public function save(array $record): void
    {
        $dir = dirname($this->file);
        if (!is_dir($dir) && !@mkdir($dir, 0700, true) && !is_dir($dir)) {
            return;
        }
        $json = json_encode($record, JSON_UNESCAPED_SLASHES | JSON_INVALID_UTF8_SUBSTITUTE);
        if ($json === false) {
            return;
        }
        $tmp = $this->file . '.' . bin2hex(random_bytes(6)) . '.tmp';
        if (@file_put_contents($tmp, $json) === false) {
            return;
        }
        @chmod($tmp, 0600);
        if (!@rename($tmp, $this->file)) {
            @unlink($tmp);
        }
    }

    public function lock(int $ttl): bool
    {
        $dir = dirname($this->file);
        if (!is_dir($dir) && !@mkdir($dir, 0700, true) && !is_dir($dir)) {
            return true; // cannot lock: let this worker refresh
        }
        $h = @fopen($this->file . '.lock', 'c');
        if ($h === false) {
            return true;
        }
        if (!@flock($h, LOCK_EX | LOCK_NB)) {
            fclose($h);
            return false;
        }
        $this->lockHandle = $h;
        return true;
    }

    public function unlock(): void
    {
        if ($this->lockHandle !== null) {
            @flock($this->lockHandle, LOCK_UN);
            @fclose($this->lockHandle);
            $this->lockHandle = null;
        }
    }
}
