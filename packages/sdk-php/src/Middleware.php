<?php

declare(strict_types=1);

namespace Fencepost;

use Psr\Http\Message\ResponseFactoryInterface;
use Psr\Http\Message\ResponseInterface;
use Psr\Http\Message\ServerRequestInterface;
use Psr\Http\Message\StreamFactoryInterface;
use Psr\Http\Server\MiddlewareInterface;
use Psr\Http\Server\RequestHandlerInterface;

/**
 * PSR-15 middleware: Slim, Mezzio, Laminas, Symfony (via the PSR bridge) and
 * any PSR-15 pipeline. Enforced verdicts terminate the request; everything
 * else (including every SDK failure) reaches the handler, with the decision
 * in the "fencepost.decision" request attribute. Exceptions thrown by the
 * handler itself are never swallowed.
 */
final class Middleware implements MiddlewareInterface
{
    public const ATTRIBUTE = 'fencepost.decision';

    public function __construct(
        private Client $client,
        private ResponseFactoryInterface $responses,
        private ?StreamFactoryInterface $streams = null,
    ) {
    }

    public function process(ServerRequestInterface $request, RequestHandlerInterface $handler): ResponseInterface
    {
        if ($this->client->isOff()) {
            return $handler->handle($request); // Mode "off": out of the path entirely.
        }
        $decision = null;
        try {
            $decision = $this->client->decide($request);
            if ($decision->isRespond()) {
                $response = $this->respond($request, $decision);
                if ($response !== null) {
                    return $response;
                }
            } elseif ($decision->plan->delay > 0) {
                usleep((int) (min($decision->plan->delay, Client::MAX_TARPIT) * 1e6));
            }
            $request = $request->withAttribute(self::ATTRIBUTE, $decision);
        } catch (\Throwable) {
            // fail open
        }

        $response = $handler->handle($request);

        if ($decision !== null && $decision->plan->headers !== []) {
            try {
                foreach ($decision->plan->headers as $k => $v) {
                    $response = $response->withHeader($k, $v);
                }
            } catch (\Throwable) {
                // keep the handler's response as it was
            }
        }
        return $response;
    }

    private function respond(ServerRequestInterface $request, Decision $d): ?ResponseInterface
    {
        try {
            $plan = $d->plan;
            $status = $plan->status > 0 ? $plan->status : 403;
            $response = $this->responses->createResponse($status);
            foreach ($plan->headers as $k => $v) {
                $response = $response->withHeader($k, $v);
            }
            $response = $response->withHeader('Content-Length', (string) strlen($plan->body));
            if (strtoupper($request->getMethod()) !== 'HEAD') {
                if ($this->streams !== null) {
                    $response = $response->withBody($this->streams->createStream($plan->body));
                } else {
                    $response->getBody()->write($plan->body);
                }
            }
            return $response;
        } catch (\Throwable) {
            return null;
        }
    }
}
