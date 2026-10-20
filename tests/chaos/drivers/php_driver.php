<?php

// Chaos driver for the PHP SDK (Client::decideServer, a long-lived worker
// like RoadRunner/FrankenPHP/Swoole), see ../README.md.
//
//   php php_driver.php <packages/sdk-php/src> <api url>

declare(strict_types=1);

[$_, $src, $apiUrl] = $argv;
spl_autoload_register(static function (string $class) use ($src): void {
    if (str_starts_with($class, 'Fencepost\\')) {
        $file = $src . '/' . str_replace('\\', '/', substr($class, 10)) . '.php';
        if (is_file($file)) {
            require $file;
        }
    }
});

$fp = new Fencepost\Client([
    'key' => 'fp_test_chaos',
    'apiUrl' => $apiUrl,
    'mode' => 'enforce',
    'onError' => 'allow',
    'store' => 'memory',
    'autoFlush' => false,
    'finishRequest' => false,
    'logger' => static function (string $m): void {},
]);
fwrite(STDOUT, json_encode(['ready' => true]) . "\n");

while (($line = fgets(STDIN)) !== false) {
    $req = json_decode($line, true);
    if (($req['keepalive'] ?? false) === true) {
        // PHP has no timer: the harness plays the cron job that calls keepAlive().
        $t = hrtime(true);
        try {
            $res = ['passed' => $fp->keepAlive(0.2)];
        } catch (Throwable $e) {
            $res = ['passed' => false, 'err' => get_class($e) . ': ' . $e->getMessage()];
        }
        $res['ms'] = (hrtime(true) - $t) / 1e6;
        $res['id'] = $req['id'];
        fwrite(STDOUT, json_encode($res) . "\n");
        continue;
    }
    $server = [
        'REQUEST_METHOD' => 'GET', 'REQUEST_URI' => '/blog/post', 'HTTPS' => 'on',
        'HTTP_HOST' => 'shop.example', 'REMOTE_ADDR' => $req['ip'],
        'HTTP_USER_AGENT' => $req['ua'], 'HTTP_ACCEPT' => 'text/html',
    ];
    $t = hrtime(true);
    try {
        $d = $fp->decideServer($server, []);
        $res = ['passed' => $d->plan->kind === 'pass', 'source' => $d->source, 'verdict' => $d->verdict];
    } catch (Throwable $e) {
        $res = ['passed' => false, 'err' => get_class($e) . ': ' . $e->getMessage()];
    }
    $res['ms'] = (hrtime(true) - $t) / 1e6;
    $res['id'] = $req['id'];
    fwrite(STDOUT, json_encode($res) . "\n");
    $fp->flush();
}
