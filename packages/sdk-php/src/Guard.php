<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * The plain-PHP helper: classic scripts and front controllers with no
 * PSR-7 stack.
 *
 *   $fp = new Fencepost\Client(['key' => getenv('FENCEPOST_KEY')]);
 *   if (Fencepost\Guard::protect($fp)) {
 *       exit; // Fencepost already sent the response (403/429/402/challenge)
 *   }
 *
 * Call it before any output. It decides from $_SERVER / $_COOKIE, sends an
 * enforced response itself (status, headers, body) and returns true, or
 * waits out a tarpit, adds the pass headers with header() and returns
 * false. It never throws.
 */
final class Guard
{
    /**
     * @param array<string, mixed>|null $server defaults to $_SERVER
     * @param array<string, mixed>|null $cookies defaults to $_COOKIE
     */
    public static function protect(Client $client, ?array $server = null, ?array $cookies = null): bool
    {
        if ($client->isOff()) {
            return false;
        }
        try {
            $server ??= $_SERVER;
            $d = $client->decideServer($server, $cookies);
            $plan = $d->plan;
            if ($plan->kind === Plan::KIND_RESPOND) {
                if (headers_sent()) {
                    return false; // too late to respond: fail open
                }
                http_response_code($plan->status > 0 ? $plan->status : 403);
                foreach ($plan->headers as $k => $v) {
                    header($k . ': ' . $v, true);
                }
                header('Content-Length: ' . strlen($plan->body), true);
                if (strtoupper((string) ($server['REQUEST_METHOD'] ?? 'GET')) !== 'HEAD') {
                    echo $plan->body;
                }
                return true;
            }
            if ($plan->delay > 0) {
                usleep((int) (min($plan->delay, Client::MAX_TARPIT) * 1e6));
            }
            if (!headers_sent()) {
                foreach ($plan->headers as $k => $v) {
                    header($k . ': ' . $v, true);
                }
            }
        } catch (\Throwable) {
        }
        return false;
    }
}
