# fencepost-cli

**Who is crawling me?** Point it at an access log and it tells you which AI crawlers,
search engines and scraping tools hit your site, which paths they wanted, how many bytes
they took, and which of them are **impersonators**: a user agent that says "GPTBot" or
"Googlebot" sent from an IP the operator does not publish.

- Works offline. No account, no API key, no network calls, no telemetry.
- Zero dependencies beyond the Python 3.12+ standard library.
- Reads nginx/Apache combined logs, JSON lines (Vercel log drains, Cloudflare Logpush, GCP,
  most CDNs) and Caddy JSON. `.gz` files and stdin work too.
- Ships the [Fencepost crawler table](../bots/bots.json): 33 AI crawler families, 6 search
  engines and their published IP ranges (2,000+ CIDRs).

## Install

```sh
uvx fencepost-cli access.log         # run once, nothing to install
pipx install fencepost-cli           # or keep the `fencepost` command around
pip install fencepost-cli
```

## Usage

```sh
# nginx / Apache (combined or common log format), rotated and gzipped logs too
fencepost /var/log/nginx/access.log /var/log/nginx/access.log.1 /var/log/nginx/access.log.*.gz

# Vercel log drain (NDJSON) or any JSON-lines log
fencepost vercel-drain.ndjson

# Caddy JSON access log
fencepost /var/log/caddy/access.log

# stdin, e.g. straight out of a container
docker logs nginx 2>&1 | fencepost
docker logs -t nginx 2>&1 | fencepost -     # timestamps prefixed by docker are fine
zcat old/*.gz | fencepost

# machine-readable, for scripts and dashboards
fencepost access.log --json | jq '.impersonators'
```

Options:

| flag | meaning |
| --- | --- |
| `--format auto\|combined\|json\|caddy` | log format; `auto` (default) sniffs the first lines of each file |
| `--json` | the same report as JSON (schema `fencepost-cli/report@1`) |
| `--top N` | rows per section (text default 10; JSON lists everything unless set) |
| `--color auto\|always\|never` | ANSI colors; `auto` only on a terminal and honours `NO_COLOR` |
| `--quiet-footer` | drop the one-line Fencepost pointer at the end |

Text from the log (paths, addresses, names) never reaches the terminal raw:
control and bidi characters are shown as `\xNN` / `\uNNNN`, so a crafted
request line cannot clear, retitle or recolour your terminal.

Malformed lines are counted and skipped, never fatal. Exit code is 0 when at least one
request was read, 1 when none could be parsed, 2 on a usage or file error.

### JSON fields it understands

For JSON lines the parser looks, case-insensitively, at the top level and inside `proxy`,
`request`, `http`, `httpRequest` and `req` objects (plus their `headers`):

| field | keys |
| --- | --- |
| IP | `ip`, `remote_addr`, `client_ip`, `clientIp`, `remote_ip`, `remoteIp`, `ClientIP`, `c-ip`, `x_forwarded_for`, ... |
| user agent | `ua`, `user_agent`, `http_user_agent`, `userAgent`, `ClientRequestUserAgent`, `User-Agent` header, ... |
| path | `path`, `request_uri`, `uri`, `url`, `requestUrl`, `ClientRequestURI`, or the path in `request: "GET /x HTTP/1.1"` |
| status | `status`, `status_code`, `statusCode`, `EdgeResponseStatus`, ... |
| bytes | `bytes`, `body_bytes_sent`, `bytes_sent`, `size`, `responseSize`, `EdgeResponseBytes`, ... |
| time | `ts`, `time`, `timestamp`, `time_local`, ... |

## Sample output

```text
$ fencepost access.log
fencepost · who is crawling me
  access.log (combined) · 41 lines · 2 malformed skipped
  bots table v2026.10.15.2

  Requests                 39
  Automated                29   74.4%
    AI crawlers            18   46.2%
    Search engines          6   15.4%
    Unverified automation   5   12.8%
  Human or unknown         10   25.6%

  AI crawlers transferred 90.2 kB (46.9% of all bytes)

 5 IMPERSONATOR REQUESTS FROM 2 IPS
  The user agent claims a known crawler, but the IP is outside the ranges
  that crawler's operator publishes. Somebody is wearing a costume.

  CLAIMS TO BE  FROM IP          REQS  PATHS
  GPTBot        203.0.113.7         3  /wp-login.php, /.env
  Googlebot     198.51.100.23       2  /admin, /xmlrpc.php

WHO IS CRAWLING YOU
  FAMILY                      PURPOSE                REQS   SHARE  VERIFIED  IMPERSONATOR
  GPTBot (OpenAI)             AI training               8   20.5%         5  3
    /blog/a (3)  ·  /wp-login.php (2)  ·  /blog/b (1)
  Googlebot (Google)          search engine             5   12.8%         3  2
    / (1)  ·  /pricing (1)  ·  /blog/a (1)
  ClaudeBot (Anthropic)       AI training               4   10.3%         -  -
    /blog/a (2)  ·  /blog/b (1)  ·  /blog/c (1)
  Bytespider (ByteDance)      AI training               2    5.1%         -  -
    /blog/a (1)  ·  /blog/c (1)
  ChatGPT-User (OpenAI)       AI agent                  2    5.1%         2  0
    /docs/install (1)  ·  /docs/api (1)
  curl                        unverified automation     2    5.1%
    /api/health (2)
  ...

  Verified = IP inside the operator's published ranges. No reverse DNS lookups were made
  (this tool never uses the network), so crawlers that only verify by rDNS show as
  unverifiable. A '-' under VERIFIED/IMPERSONATOR means the operator publishes no IP
  ranges, so its user agent cannot be checked offline.

Want to act on this per route? Fencepost does it from one middleware: https://fencepost.dev
```

## How classification works

1. The user agent is matched against every UA token in the table, case-insensitively;
   the longest matching token wins (`Applebot-Extended` beats `Applebot`).
2. If the matched family or search engine publishes IP ranges, the request IP is checked
   against them: inside is **verified**, outside is an **impersonator**.
3. If the operator publishes no ranges (ClaudeBot, Bytespider, YandexBot, ...) the request
   is **unverifiable** offline. Fencepost itself also verifies by reverse DNS and Web Bot
   Auth signatures; this CLI deliberately does neither, so it never touches the network.
4. Raw HTTP tooling (curl, python-requests, Go-http-client, Scrapy, ...) is
   **unverified automation**. Everything else is **human or unknown**.

The bytes line only appears when the log carries a response size (combined format does,
Vercel drains do not). No cost estimates: bytes are what the log says, nothing more.

## Development

```sh
uv sync
uv run ruff check .
uv run pytest
uv run python scripts/sync_bots.py          # refresh the embedded table from packages/bots
uv run python scripts/sync_bots.py --check  # CI: fail when the copy drifted
```

`src/fencepost_cli/data/bots.json` is a copy of `packages/bots/bots.json`; a test fails
when the two differ.
