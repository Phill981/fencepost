<?php

// Router for `php -S`: a minimal services/decide over real HTTP, used by the
// transport tests (25 ms timeout, gzip tables, events). Behaviour comes from
// the JSON file in $FP_STATE; event batches are appended to $FP_LOG.

declare(strict_types=1);

$state = json_decode((string) @file_get_contents((string) getenv('FP_STATE')), true) ?: [];
$path = (string) parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
$method = $_SERVER['REQUEST_METHOD'];
$body = (string) file_get_contents('php://input');

$enc = static fn (string $s): string => rtrim(strtr(base64_encode($s), '+/', '-_'), '=');

if ($method === 'GET' && $path === '/v1/license') {
    header('Content-Type: application/json');
    echo json_encode(['jwt' => $enc('{"alg":"HS256"}') . '.' . $enc('{"exp":' . (time() + 3600) . '}') . '.sig', 'tables' => 'v-test']);
    return true;
}
if ($method === 'GET' && str_starts_with($path, '/v1/tables/')) {
    header('Content-Type: application/json');
    header('Content-Encoding: gzip');
    echo gzencode((string) json_encode($state['tables'] ?? ['version' => 'v-test']));
    return true;
}
if ($method === 'POST' && $path === '/v1/decide') {
    usleep((int) (($state['decideDelayMs'] ?? 0) * 1000));
    header('Content-Type: application/json');
    echo json_encode($state['decide'] ?? ['verdict' => 'allow', 'ttl' => 0]);
    return true;
}
if ($method === 'POST' && $path === '/v1/events') {
    file_put_contents((string) getenv('FP_LOG'), $body . "\n", FILE_APPEND | LOCK_EX);
    http_response_code(202);
    return true;
}
http_response_code(404);
return true;
