<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * ext-curl transport: millisecond timeouts (CURLOPT_TIMEOUT_MS covers DNS,
 * connect, TLS and the response), gzip inflated by curl. One handle is
 * reused for the life of the object, so a long-lived worker keeps its
 * connection alive; with PHP 8.5+ a persistent share handle keeps DNS and
 * connections across PHP-FPM requests too.
 */
final class CurlTransport implements Transport
{
    /** @var \CurlHandle|null */
    private $handle = null;
    /** @var mixed */
    private $share = null;

    public static function available(): bool
    {
        return function_exists('curl_init');
    }

    public function request(string $method, string $url, array $headers, ?string $body, float $timeout, int $limit = 1048576): ?array
    {
        try {
            $h = $this->handle();
            if ($h === null) {
                return null;
            }
            $buf = '';
            $tooLarge = false;
            $lines = [];
            foreach ($headers as $k => $v) {
                $lines[] = $k . ': ' . $v;
            }
            $lines[] = 'Expect:';
            $ms = max(1, (int) ceil($timeout * 1000));
            curl_reset($h);
            $opts = [
                CURLOPT_URL => $url,
                CURLOPT_CUSTOMREQUEST => $method,
                CURLOPT_HTTPHEADER => $lines,
                CURLOPT_TIMEOUT_MS => $ms,
                CURLOPT_CONNECTTIMEOUT_MS => $ms,
                CURLOPT_NOSIGNAL => true, // required for sub-second timeouts
                CURLOPT_FOLLOWLOCATION => false,
                CURLOPT_ENCODING => '',
                CURLOPT_RETURNTRANSFER => false,
                CURLOPT_HEADER => false,
                CURLOPT_WRITEFUNCTION => static function ($ch, string $chunk) use (&$buf, &$tooLarge, $limit): int {
                    $buf .= $chunk;
                    if (strlen($buf) > $limit) {
                        $tooLarge = true;
                        return 0; // aborts the transfer
                    }
                    return strlen($chunk);
                },
            ];
            if ($body !== null) {
                $opts[CURLOPT_POSTFIELDS] = $body;
            } elseif ($method === 'GET') {
                $opts[CURLOPT_HTTPGET] = true;
            }
            if ($this->share !== null) {
                $opts[CURLOPT_SHARE] = $this->share;
            }
            if (!curl_setopt_array($h, $opts)) {
                return null;
            }
            $ok = curl_exec($h);
            if ($ok === false || $tooLarge) {
                return null;
            }
            $status = (int) curl_getinfo($h, CURLINFO_RESPONSE_CODE);
            return $status > 0 ? [$status, $buf] : null;
        } catch (\Throwable) {
            return null;
        }
    }

    private function handle(): ?\CurlHandle
    {
        if ($this->handle === null) {
            $h = curl_init();
            if ($h === false) {
                return null;
            }
            $this->handle = $h;
            if (function_exists('curl_share_init_persistent')) {
                try {
                    $this->share = curl_share_init_persistent([CURL_LOCK_DATA_DNS, CURL_LOCK_DATA_CONNECT]);
                } catch (\Throwable) {
                    $this->share = null;
                }
            }
        }
        return $this->handle;
    }
}
