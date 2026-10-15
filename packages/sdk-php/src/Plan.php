<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * The enforcement plan for one request. KIND_PASS forwards the request,
 * adding $headers to the response after waiting $delay seconds (tarpit);
 * KIND_RESPOND terminates it with $status, $headers and $body.
 */
final class Plan
{
    public const KIND_PASS = 'pass';
    public const KIND_RESPOND = 'respond';

    /**
     * @param array<string, string> $headers
     */
    public function __construct(
        public string $kind = self::KIND_PASS,
        public array $headers = [],
        public int $status = 0,
        public string $body = '',
        public float $delay = 0.0,
    ) {
    }
}
