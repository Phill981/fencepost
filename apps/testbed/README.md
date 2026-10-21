# Fencepost install testbed

A small Next.js (App Router) site with `@fencepost/node/next` installed as its
middleware, built to troubleshoot an installation end to end: is the SDK
licensed, does it reach the decision API and the control plane, what does each
request get as a verdict and why, do events arrive in the dashboard, does a
monitor → enforce flip propagate, how do honeypots, the challenge and
pay-per-crawl behave — and when something is off, which step is broken.

It uses two SDK features made for this: `onDecision(decision, context)` feeds
every decision into a 50-entry ring buffer, and `status()` is what the live
panel shows. The middleware itself is the documented install
(`middleware.ts`, Node.js runtime).

## Pages

| Path | What it is for |
| --- | --- |
| `/` | the console: live status, the last 50 decisions, the simulated-visitor buttons |
| `/troubleshoot` | the checklist: each check with pass/fail and the fix |
| `/blog`, `/blog/{hello-world,second-post,third-post}` | the enforced route of the seeded Demo Site policy (`/blog/*`) |
| `/docs`, `/docs/quickstart`, `/docs/api`, `/docs/api/errors` | a second tree for `/docs/*` rules |
| `/pricing` | a page the site default applies to |
| `/catalog?page=n`, `/products/{1..48}` | paginated pages for the burst and crawl buttons |
| `/assets/site.css`, `/assets/logo.svg`, `/assets/app.js` | real assets a browser fetches (the asset-ratio heuristic) |
| `/wp-login.php` | the honeypot: on the decision API's embedded default list; rewritten to `/honeypot`, which explains |
| `/rss.xml`, `/robots.txt`, `/llms.txt` | pass-through text routes the middleware sees like any other |
| `/api/products` | an `/api/*` JSON route (never challenged) |
| `/api/testbed/*` | the console's own routes, excluded from the middleware matcher |

## Run it

Against the sim lab (from `sim/`, `make up` starts it as
the `testbed` service on http://localhost:8090 with the Demo Site key and the
seeded management token; nothing to configure).

Against any deployment, locally:

```sh
pnpm install
pnpm --filter @fencepost/node build
FENCEPOST_KEY=fp_test_… \
FENCEPOST_API=https://api.example.com \
FENCEPOST_CONTROL_URL=https://control.example.com \
FENCEPOST_MGMT_TOKEN=fpm_… \
pnpm --filter testbed dev        # http://localhost:8090
```

The testbed is a local tool and **refuses to run** (it exits at startup)
when `FENCEPOST_KEY` is a live key (`fp_live_…`) or when the server listens
on anything but loopback: it believes every `X-Forwarded-For`, its console
API (`/api/testbed/*`) shows raw IPs and user agents, and anyone who reaches
it can fire simulated traffic under its key. `dev` and `start` bind
`127.0.0.1`. `TESTBED_ALLOW_PUBLIC=1` makes the exposure deliberate (the sim
lab sets it, because the container must listen on `0.0.0.0`, and maps the
port to the host's loopback only).

`pnpm --filter testbed build && pnpm --filter testbed start` for the
production build (`output: standalone`; `sim/testbed.Dockerfile` is the
container recipe).

### Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `FENCEPOST_KEY` | — | the site's secret key (`fp_live_…` / `fp_test_…`). Missing ⇒ the SDK is a no-op and the License light is red |
| `FENCEPOST_API` | `http://localhost:8100` | decision API base URL (`FENCEPOST_API_URL`, the SDK's own variable, is honoured too) |
| `FENCEPOST_CONTROL_URL` | `http://localhost:8000` | control plane base URL (health, CORS, policy, traffic API) |
| `FENCEPOST_MGMT_TOKEN` | — | management token (dashboard → Settings → Management tokens) for the policy and event round-trip checks; without it those are skipped |
| `FENCEPOST_SITE_ID` | — | `?site=` for the control API when the token's org has several sites |
| `FENCEPOST_MODE` | `monitor` | the SDK's configured default mode (`monitor`, `enforce`, `off`); the decision API's per-route mode wins per decision |
| `FENCEPOST_ROUTES` | all | comma-separated route patterns for the SDK (`/blog/:path*,/docs/*`) |
| `FENCEPOST_ON_ERROR` | `allow` | `allow` or `allow-flagged` |
| `FENCEPOST_TRUSTED_PROXIES` | `0.0.0.0/0,::/0` | the SDK's `trustedProxies`; the default trusts every hop so the simulated visitors' spoofed `X-Forwarded-For` wins (see "What is real and what is not") |
| `FENCEPOST_DASHBOARD_ORIGIN` | `http://localhost:8080` | the origin the CORS check asks the control plane about |
| `TESTBED_SELF_URL` | `http://127.0.0.1:$PORT` | where the server reaches itself for the simulated visitors |
| `PORT` | `8090` | listen port |
| `TESTBED_ALLOW_PUBLIC` | — | `1` lets the testbed run with a live key or on a non-loopback address (see above) |

In the lab: `FENCEPOST_API=http://decide:8080`, `FENCEPOST_CONTROL_URL=http://control:8000`
(the Docker service names), key `fp_test_dev`, and the management token the
control plane seeds from `FENCEPOST_SEED_MGMT_TOKEN` (`SIM_MGMT_TOKEN` in the
compose file; dev/test environments only). Against production, use the
browser-facing URLs and a token created in the dashboard.

## What each light means

| Light | Green | Amber | Red (and what to do) |
| --- | --- | --- | --- |
| SDK | package version, configured mode, site | mode `off` (kill switch) | middleware not loaded: open any page, check the server log |
| License | `ok` with site, plan, region and fetch time | `loading` (boot fetch in flight); `ok` but the last refresh failed (cached license still valid) | `no-key` → set `FENCEPOST_KEY`; `payment-required` (402) → Billing in the dashboard; `rejected` (401) → wrong key or wrong `FENCEPOST_API`; `unreachable` → network path to the decision API; `expired` → unreachable for > 24 h |
| Tables | the operator tables version in use | license ok but no tables (fast path off) | — |
| Decision API | calls, errors, timeouts, last latency | last latency > 20 ms (close to the 25 ms budget); no call yet (grey) | last call failed: HTTP error or `timed out after 25 ms` (fail-open allow meanwhile) |
| Control plane | `/healthz` ok with latency | not probed yet | unreachable → `FENCEPOST_CONTROL_URL`; the SDK does not need it, the dashboard does |
| Events | queued / recorded / sent / batches / failed / dropped | rows dropped (no license at flush) or an old failure | batches refused → decision API event sink (`EVENTS_SINK`, Kafka/ClickHouse) |
| Policy | version, default mode and route modes from the control plane | — | cannot read: token wrong/expired (401) or `FENCEPOST_SITE_ID` not in the token's org; grey without a token |
| Last error | none | something failed in the last minute | — |

The panel polls `/api/testbed/status` every 2 s; the control plane is probed
at most every 10 s, the policy every 15 s.

## The simulated visitors

Each button makes the server send that visitor's requests to itself
(`TESTBED_SELF_URL`) with the client's real header set. The decisions appear
in the table tagged with the profile.

| Button | Sends | Expect |
| --- | --- | --- |
| Human browser | `/blog/hello-world` + stylesheet, logo, script with Chrome headers | allow, low score, four decisions |
| GPTBot (declared) | GPTBot UA from the lab's OpenAI fixture range | `openai:gptbot`, verified in the lab; blocked on `/blog/*` (403 in enforce, recorded in monitor) |
| ClaudeBot, Googlebot | the crawler UAs from their fixture ranges | verified in the lab; Googlebot always allowed |
| Spoofed GPTBot | GPTBot UA from a hosting address | `spoofed:openai:gptbot`, score 95+ (real everywhere) |
| python-requests, Scrapy | raw-tool UAs | raw-tool evidence (+50); fast path when the license carries a raw-tool policy |
| Headless-ish client | Chrome UA, bare headers, Go's HTTP/2 fingerprint via `x-h2-fingerprint` | header-shape and h2 evidence; the challenge page when enabled on the route and in enforce |
| Burst of 50 | 50 catalog pages from one address | the rate layer (+10 from 30/min, +20 from 120/min) |
| Honeypot hit | `/wp-login.php`, then a normal page from the same address | +40, then +20 for an hour |
| Asset-starved crawl | 12 product pages, no assets | +15 after ten HTML requests without assets |
| GPTBot paying | verified GPTBot with `crawler-max-price: USD 0.01`, then without | pay-per-crawl (beta) when the policy charges: charged allow, then a 402 |

**What is real and what is not.** The header sets are what those clients
send, so declared identity, impersonation, raw tools, header shape, the rate
and behaviour layers, the challenge and pay-per-crawl are exercised for
real. The source address is not: every request comes from this server, and
each profile sets `X-Forwarded-For`, and the decision API verifies the
address it is told. The spoof is deliberate configuration: the testbed passes
`trustedProxies: ["0.0.0.0/0", "::/0"]` to the SDK (trust every hop, so the
leftmost `X-Forwarded-For` entry wins; never do this on a real site), and
`FENCEPOST_TRUSTED_PROXIES` (comma-separated, e.g. `loopback`) replaces it to
try a real setting. That is why the spoof works, and why the lab's TEST-NET
fixture ranges
(`sim/fixtures/bots-with-ranges.json`: OpenAI 203.0.113.0/26, Anthropic
203.0.113.64/26, Googlebot 198.51.100.0/25) make "verified GPTBot"
reproducible in the lab. Against a production decision API the real
operator ranges apply and these addresses are simply unverified. TLS
fingerprints (JA4) never reach the SDK; the HTTP/2 fingerprint only via the
proxy header one profile sets. None of this tests whether the proxy chain in
front of your real site forwards the right client address.

## The checklist (`/troubleshoot`)

| Check | Pass means | Fails when |
| --- | --- | --- |
| Configuration | key and token set | no key (red), no token (amber: policy and round trip skipped) |
| License | `GET /v1/license` 200 with site, plan, region, tables | unreachable, 401 (wrong key / wrong API), 402 (subscription inactive), 503 (decide cannot reach its control plane) |
| Decision API health and clock | `/healthz` ok, clock skew vs its `Date` header < 30 s, round trip ≤ 20 ms | skew > 5 min (JWTs are time-bound), slow round trip (the 25 ms budget) |
| A decision through the SDK | a self request produced a decision with source `api`/`cache`/`fastpath` | `noop` (no license), `error` (decide failed/timed out), `bypass` (outside `FENCEPOST_ROUTES`, amber) |
| Control plane health | `/healthz` ok | unreachable / unhealthy |
| CORS for the dashboard origin | `Access-Control-Allow-Origin` echoes `FENCEPOST_DASHBOARD_ORIGIN` | missing → add the origin to `FENCEPOST_CORS_ORIGINS` on the control plane |
| Policy from the control plane | version, default mode, route modes, challenge on/off | 401 (token), 404/no site (`FENCEPOST_SITE_ID`) |
| Event round trip | 20 marked requests to `/blog/roundtrip-<nonce>` show up in `GET /api/v1/traffic?route=…` within 75 s; reports how long it took and what the SDK sent | names the broken link: no batch left the SDK, the API refused it, or the API accepted it and the control plane cannot see it (decide → Kafka → scorer → ClickHouse of the site's region → control) |

The round trip sends 20 requests because plain allows are sampled 1-in-10 by
the SDK; two of them are always kept.

**The verdict cache.** The SDK caches each verdict per ip+ua for the
decision API's `ttl` (60 s), so a client that keeps one User-Agent reaches
the decision API once a minute (`source: cache` in the table) and the rate
and behaviour layers accumulate across minutes. The burst, honeypot and
asset-starved profiles therefore vary a build number in the UA per request
so that every request is decided; a real scraper rotating UAs is treated
the same way.

## Development

```sh
pnpm --filter testbed lint        # eslint
pnpm --filter testbed test        # vitest: ring buffer, config, visitor header sets, records, lights
pnpm --filter testbed build       # next build (type-checks)
```

The workspace's `pnpm -r lint|test|build` (the CI Node job) covers it.
