<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * The HTTP seam. An implementation must never throw and must honour
 * $timeout (seconds) as a hard deadline for the whole call.
 */
interface Transport
{
    /**
     * @param array<string, string> $headers
     * @return array{0: int, 1: string}|null [status, decoded body], or null on any failure
     */
    public function request(string $method, string $url, array $headers, ?string $body, float $timeout, int $limit = 1048576): ?array;
}
