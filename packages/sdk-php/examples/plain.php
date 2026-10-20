<?php

// Plain PHP behind Fencepost (no framework, no PSR-7).
//
//   FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 FENCEPOST_TRUSTED_PROXIES=loopback \
//     php -S 127.0.0.1:8081 examples/plain.php
//   curl -A 'GPTBot/1.1' -H 'X-Forwarded-For: 203.0.113.10' localhost:8081/blog/x

declare(strict_types=1);

require __DIR__ . '/../vendor/autoload.php';

$fp = new Fencepost\Client([
    'key' => getenv('FENCEPOST_KEY') ?: null,
    'mode' => getenv('FENCEPOST_MODE') ?: 'monitor',
    'routes' => ['/blog/:path*', '/docs/*'],
    // e.g. "loopback" or "private,cloudflare"; unset keeps the legacy rule.
    'trustedProxies' => getenv('FENCEPOST_TRUSTED_PROXIES') === false
        ? null
        : array_map('trim', explode(',', (string) getenv('FENCEPOST_TRUSTED_PROXIES'))),
]);

if (Fencepost\Guard::protect($fp)) {
    exit; // Fencepost already sent the response (403/429/402/challenge)
}

header('Content-Type: text/plain');
echo "hello from the origin\n";
