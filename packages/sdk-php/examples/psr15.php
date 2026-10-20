<?php

// A PSR-15 pipeline behind Fencepost\Middleware, served by `php -S`.
// Uses nyholm/psr7 (a dev dependency here; any PSR-7/PSR-17 implementation works).
//
//   FENCEPOST_KEY=fp_test_dev FENCEPOST_API_URL=http://localhost:8100 FENCEPOST_TRUSTED_PROXIES=loopback \
//     php -S 127.0.0.1:8082 examples/psr15.php

declare(strict_types=1);

require __DIR__ . '/../vendor/autoload.php';

use Nyholm\Psr7\Factory\Psr17Factory;
use Nyholm\Psr7\Response;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use Psr\Http\Server\RequestHandlerInterface;

$psr17 = new Psr17Factory();
$fp = new Fencepost\Client([
    'key' => getenv('FENCEPOST_KEY') ?: null,
    'mode' => getenv('FENCEPOST_MODE') ?: 'monitor',
    'routes' => ['/blog/:path*', '/docs/*'],
    // e.g. "loopback" or "private,cloudflare"; unset keeps the legacy rule.
    'trustedProxies' => getenv('FENCEPOST_TRUSTED_PROXIES') === false
        ? null
        : array_map('trim', explode(',', (string) getenv('FENCEPOST_TRUSTED_PROXIES'))),
]);
$middleware = new Fencepost\Middleware($fp, $psr17, $psr17);

$app = new class () implements RequestHandlerInterface {
    public function handle(ServerRequestInterface $request): ResponseInterface
    {
        return new Response(200, ['Content-Type' => 'text/plain'], "hello from the origin\n");
    }
};

// Build the PSR-7 request from the globals.
$uri = $psr17->createUri('http://' . ($_SERVER['HTTP_HOST'] ?? 'localhost') . ($_SERVER['REQUEST_URI'] ?? '/'));
$request = $psr17->createServerRequest($_SERVER['REQUEST_METHOD'] ?? 'GET', $uri, $_SERVER)->withCookieParams($_COOKIE);
foreach ($_SERVER as $k => $v) {
    if (is_string($k) && str_starts_with($k, 'HTTP_')) {
        $request = $request->withHeader(str_replace('_', '-', substr($k, 5)), (string) $v);
    }
}

$response = $middleware->process($request, $app);

// Emit.
http_response_code($response->getStatusCode());
foreach ($response->getHeaders() as $name => $values) {
    foreach ($values as $value) {
        header($name . ': ' . $value, false);
    }
}
echo $response->getBody();
