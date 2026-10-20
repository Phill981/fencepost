<?php

declare(strict_types=1);

namespace Fencepost;

use Psr\Http\Message\ServerRequestInterface;

/**
 * Behaviour 1: the compact feature set of a request, from a PSR-7
 * ServerRequestInterface or from $_SERVER (plain PHP, Laravel, Symfony).
 */
final class Extract
{
    /** Forwarded to the decision API in this fixed order. */
    public const SELECTED_HEADERS = [
        'accept',
        'accept-language',
        'accept-encoding',
        'referer',
        'sec-fetch-dest',
        'sec-fetch-mode',
        'sec-fetch-site',
        'sec-fetch-user',
        // Web Bot Auth (RFC 9421): forwarded verbatim so the decision API can
        // verify a signed crawler. Absent on ordinary traffic.
        'signature',
        'signature-input',
        'signature-agent',
        // Pay-per-crawl (beta): the price a crawler declares it will pay.
        'crawler-max-price',
        'crawler-exact-price',
    ];

    public const TOKEN_HEADER = 'x-fencepost-token';
    public const TOKEN_COOKIE = '_fencepost';

    /**
     * From a PSR-7 server request.
     */
    public static function fromPsr(ServerRequestInterface $r, bool $trustProxy, ?ClientIp $trust = null): Features
    {
        $headers = [];
        foreach ($r->getHeaders() as $name => $values) {
            $headers[strtolower((string) $name)] = implode(', ', array_map('strval', $values));
        }
        $server = $r->getServerParams();
        $uri = $r->getUri();
        $path = $uri->getPath();
        $cookies = $r->getCookieParams();
        return self::build(
            headers: $headers,
            remoteAddr: (string) ($server['REMOTE_ADDR'] ?? ''),
            method: $r->getMethod(),
            path: $path === '' ? '/' : $path,
            query: $uri->getQuery(),
            cookieToken: is_string($cookies[self::TOKEN_COOKIE] ?? null) ? $cookies[self::TOKEN_COOKIE] : null,
            trustProxy: $trustProxy,
            trust: $trust,
        );
    }

    /**
     * From a $_SERVER-shaped array (plain PHP, or $request->server->all() in
     * Laravel / Symfony) and the decoded cookies ($_COOKIE).
     *
     * @param array<string, mixed> $server
     * @param array<string, mixed> $cookies
     */
    public static function fromServer(array $server, array $cookies, bool $trustProxy, ?ClientIp $trust = null): Features
    {
        $headers = [];
        foreach ($server as $k => $v) {
            if (!is_string($k) || !is_scalar($v)) {
                continue;
            }
            if (str_starts_with($k, 'HTTP_')) {
                $headers[strtolower(str_replace('_', '-', substr($k, 5)))] = (string) $v;
            }
        }
        $uri = (string) ($server['REQUEST_URI'] ?? '/');
        if (preg_match('~^[a-z][a-z0-9+.-]*://[^/?#]*~i', $uri, $m) === 1) {
            $uri = substr($uri, strlen($m[0])); // absolute-form request target
        }
        $q = strpos($uri, '?');
        $path = $q === false ? $uri : substr($uri, 0, $q);
        $hash = strpos($path, '#');
        if ($hash !== false) {
            $path = substr($path, 0, $hash);
        }
        $query = isset($server['QUERY_STRING']) && is_string($server['QUERY_STRING'])
            ? $server['QUERY_STRING']
            : ($q === false ? '' : substr($uri, $q + 1));
        return self::build(
            headers: $headers,
            remoteAddr: (string) ($server['REMOTE_ADDR'] ?? ''),
            method: (string) ($server['REQUEST_METHOD'] ?? 'GET'),
            path: $path === '' ? '/' : $path,
            query: $query,
            cookieToken: is_string($cookies[self::TOKEN_COOKIE] ?? null) ? $cookies[self::TOKEN_COOKIE] : null,
            trustProxy: $trustProxy,
            trust: $trust,
        );
    }

    /**
     * @param array<string, string> $headers lower-cased name => joined value
     */
    public static function build(
        array $headers,
        string $remoteAddr,
        string $method,
        string $path,
        string $query,
        ?string $cookieToken,
        bool $trustProxy,
        ?ClientIp $trust = null,
    ): Features {
        $f = new Features();
        foreach (self::SELECTED_HEADERS as $name) {
            if (array_key_exists($name, $headers)) {
                $f->hdr[] = [$name, $headers[$name]];
            }
        }
        $f->ip = $trust !== null
            ? $trust->resolve($headers, $remoteAddr)
            : self::clientIp($headers, $remoteAddr, $trustProxy);
        $f->ua = $headers['user-agent'] ?? '';
        $f->path = $path;
        $m = strtoupper($method);
        $f->method = $m === '' ? 'GET' : $m;
        $f->tok = self::token($headers, $cookieToken);
        $f->rawQuery = $query;

        $requestHost = $headers['x-forwarded-host'] ?? '';
        if ($requestHost === '') {
            $requestHost = $headers['host'] ?? '';
        }
        $f->refererHost = self::refererHost($headers['referer'] ?? '', $requestHost);

        // Only a signed request needs the host and query: the signature base
        // covers them. Everything else keeps sending the bare path (data
        // minimisation: query strings can carry personal parameters).
        if (array_key_exists('signature-input', $headers)) {
            $authority = $headers['host'] ?? '';
            if ($authority === '') {
                $authority = $headers['x-forwarded-host'] ?? '';
            }
            $f->authority = $authority;
            $f->query = $query;
        }
        return $f;
    }

    /**
     * Legacy client IP (no trustedProxies): the socket peer, or the leftmost
     * X-Forwarded-For entry when trustProxy is set. X-Forwarded-For is
     * client-controlled: trusting its leftmost entry lets anyone pick the IP
     * the fast path verifies against a crawler's published ranges.
     *
     * @param array<string, string> $headers
     */
    public static function clientIp(array $headers, string $remoteAddr, bool $trustProxy): string
    {
        if ($trustProxy) {
            $xff = $headers['x-forwarded-for'] ?? '';
            if ($xff !== '') {
                $left = trim(explode(',', $xff, 2)[0]);
                if ($left !== '') {
                    return $left;
                }
            }
        }
        $remote = trim($remoteAddr);
        if (preg_match('/^\[([^\]]+)\](?::\d+)?$/', $remote, $m) === 1) {
            return $m[1];
        }
        if (preg_match('/^(\d{1,3}(?:\.\d{1,3}){3}):\d+$/', $remote, $m) === 1) {
            return $m[1];
        }
        return $remote;
    }

    /** @param array<string, string> $headers */
    private static function token(array $headers, ?string $cookieToken): string
    {
        $t = $headers[self::TOKEN_HEADER] ?? '';
        if ($t !== '') {
            return $t;
        }
        if ($cookieToken !== null) {
            return $cookieToken; // PHP already percent-decoded it
        }
        $cookie = $headers['cookie'] ?? '';
        foreach (preg_split('/;\s*/', $cookie) ?: [] as $pair) {
            $kv = explode('=', $pair, 2);
            if (trim($kv[0]) === self::TOKEN_COOKIE) {
                return rawurldecode(trim($kv[1] ?? '', " \t\""));
            }
        }
        return '';
    }

    /** @param list<array{0: string, 1: string}> $hdr */
    public static function headerValue(array $hdr, string $name): string
    {
        foreach ($hdr as [$n, $v]) {
            if ($n === $name) {
                return $v;
            }
        }
        return '';
    }

    /**
     * Lowercases a host and drops a port, a trailing dot and a leading
     * "www.". IPv6 literals keep their brackets.
     */
    public static function normalizeHost(string $h): string
    {
        $h = strtolower(trim($h));
        if (str_starts_with($h, '[')) {
            $end = strpos($h, ']');
            if ($end === false) {
                return '';
            }
            $h = substr($h, 0, $end + 1);
        } else {
            $i = strpos($h, ':');
            if ($i !== false) {
                $h = substr($h, 0, $i);
            }
        }
        if (str_ends_with($h, '.')) {
            $h = substr($h, 0, -1);
        }
        return str_starts_with($h, 'www.') ? substr($h, 4) : $h;
    }

    /**
     * The data-minimised Referer: only the HOST of a cross-site referer. ""
     * when absent, unparsable, not http(s), or pointing at the request's own
     * host. Path, query, fragment, userinfo, scheme and port are never kept:
     * the same rule as the Node, Python and Go SDKs.
     */
    public static function refererHost(string $referer, string $requestHost): string
    {
        $referer = trim($referer);
        if ($referer === '' || strlen($referer) > 4096) {
            return '';
        }
        if (preg_match('#^(https?)://([^/?\#]*)#i', $referer, $m) !== 1) {
            return '';
        }
        $authority = $m[2];
        $at = strrpos($authority, '@');
        if ($at !== false) {
            $authority = substr($authority, $at + 1);
        }
        $host = self::normalizeHost($authority);
        if ($host === '' || preg_match('#[@/ \\\\<>"{}|^`\t\r\n]#', $host) === 1) {
            return '';
        }
        // X-Forwarded-Host may carry a proxy chain: the first entry is the client's.
        $first = explode(',', $requestHost, 2)[0];
        if ($requestHost !== '' && self::normalizeHost($first) === $host) {
            return '';
        }
        return $host;
    }
}
