<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * Fallback transport over PHP's http:// stream wrapper, for hosts without
 * ext-curl. Its timeout is a socket timeout (connect and each read), not a
 * hard total deadline; prefer CurlTransport.
 */
final class StreamTransport implements Transport
{
    public function request(string $method, string $url, array $headers, ?string $body, float $timeout, int $limit = 1048576): ?array
    {
        try {
            $lines = ['Connection: close'];
            foreach ($headers as $k => $v) {
                $lines[] = $k . ': ' . $v;
            }
            if (function_exists('gzdecode')) {
                $lines[] = 'Accept-Encoding: gzip';
            }
            $ctx = stream_context_create([
                'http' => [
                    'method' => $method,
                    'header' => implode("\r\n", $lines),
                    'content' => $body ?? '',
                    'timeout' => max(0.001, $timeout),
                    'ignore_errors' => true,
                    'follow_location' => 0,
                    'protocol_version' => 1.1,
                ],
            ]);
            $fp = @fopen($url, 'rb', false, $ctx);
            if ($fp === false) {
                return null;
            }
            $deadline = microtime(true) + $timeout;
            $meta = stream_get_meta_data($fp);
            $buf = '';
            while (!feof($fp)) {
                if (microtime(true) > $deadline) {
                    fclose($fp);
                    return null;
                }
                $chunk = fread($fp, 8192);
                if ($chunk === false) {
                    break;
                }
                $buf .= $chunk;
                if (strlen($buf) > $limit) {
                    fclose($fp);
                    return null;
                }
            }
            fclose($fp);
            $status = 0;
            $gzip = false;
            foreach ($meta['wrapper_data'] ?? [] as $line) {
                if (!is_string($line)) {
                    continue;
                }
                if (preg_match('#^HTTP/\S+\s+(\d{3})#', $line, $m) === 1) {
                    $status = (int) $m[1];
                    $gzip = false; // a later status line starts a new header block
                } elseif (preg_match('/^content-encoding:\s*gzip/i', $line) === 1) {
                    $gzip = true;
                }
            }
            if ($gzip) {
                $inflated = @gzdecode($buf);
                if ($inflated === false) {
                    return null;
                }
                $buf = $inflated;
            }
            return $status > 0 ? [$status, $buf] : null;
        } catch (\Throwable) {
            return null;
        }
    }
}
