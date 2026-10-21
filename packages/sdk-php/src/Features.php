<?php

declare(strict_types=1);

namespace Fencepost;

/**
 * The extracted features of one request. $path is normalised (Path).
 * $query, $authority and $rawPath (the path exactly as received) are set
 * only for Web Bot Auth signed requests; $rawQuery is the request's query,
 * used only locally (the challenge marker and return address), never sent.
 */
final class Features
{
    public string $ip = '';
    public string $ua = '';
    /** @var list<array{0: string, 1: string}> */
    public array $hdr = [];
    public string $path = '/';
    public string $method = 'GET';
    public string $tok = '';
    public string $authority = '';
    public string $query = '';
    public string $refererHost = '';
    public string $rawQuery = '';
    public string $rawPath = '';
}
