# Decision API: load test and chaos test

Two TODO items from the build plan: a load test of `POST /v1/decide` against
the latency target, and the chaos test ("kill the PoP mid-request, the SDK
must fail open"). This page is the method, the machine and the numbers;
the raw output of the last run is in [results/](results/) and
[chaos-results.md](chaos-results.md).

**Read the load numbers as a laptop measurement, not as PoP capacity.** The
target is p99 < 10 ms inside decide and p99 < 15 ms added latency including
the network (build plan §6/§8, Appendix "Added latency"). What the runs here
show reliably is the shape (p50, what a frozen Redis costs, that nothing
fails closed); the tails are dominated by the machine, see below.

## The machine (honestly)

| | |
| --- | --- |
| Host | Apple M2 laptop, 8 cores (4 performance + 4 efficiency), 8 GB RAM, macOS 15.0 |
| Go | go1.27.2 darwin/arm64, `GOMAXPROCS` 8 |
| Redis | `redis:7-alpine` in Docker Desktop 27.3.1 (Linux VM: 8 vCPU, 4 GB), reached from macOS through Docker Desktop's userland port forwarder (`127.0.0.1:6390`); `PING` round trip p50 0.21-0.28 ms, p99 1.3-1.7 ms when the machine was calm, p50 1.1 ms / p99 18.8 ms in one busy moment |
| Load generator | the same laptop, same process as decide (in-process mode: real router, real HTTP over loopback, keep-alive pool) |
| Background load | **load average 11-16** during the final run: other build agents (Node, Python test suites, Playwright, a VM) were running on the same machine. Every result file starts and ends with the load average |

Consequences: client, server, Redis and unrelated work share 8 cores, so the
p99/p99.9 columns mostly measure CPU contention and macOS scheduling. A PoP
run (Linux, decide and Redis on one host network, the load generator on a
second machine) is still open in TODO.md.

## Method

`services/decide/cmd/loadtest` (run by [`scripts/load/run.sh`](../../scripts/load/run.sh)):

- **Open loop.** Requests are scheduled at a fixed rate and latency is
  measured from the *scheduled* send time, so a stalled server or client
  shows up as latency instead of quietly lowering the rate (no coordinated
  omission). Requests beyond 4,096 in flight are dropped and counted as
  errors; none were.
- **Mix** (`-mix human=60,bot=20,unknown=15,signed=5`): browsers from a pool
  of 20,000 returning visitors (IPv4 and IPv6, real UA strings, JA4 and h2
  fingerprints, navigation headers); declared bots for every family and
  search engine in `packages/bots/bots.json`, two in three from the
  operator's published ranges (verified) and the rest from datacenter ranges
  (spoofed or unverifiable); raw tools (curl, python-requests, Scrapy,
  HeadlessChrome, empty UA) from cloud ranges, a tenth hitting a honeypot
  path; and ChatGPT agent requests signed with Web Bot Auth (RFC 9421,
  Ed25519) against a local key directory, verified end to end. The SDKs'
  fast path settles confident bots locally, so this mix is heavier on
  inconclusive traffic than what a real decide sees.
- **Targets.** In-process decide built from the production packages
  (`internal/api`, the `cmd/decide` server timeouts and Redis client options,
  including the new breaker), with (a) in-memory stores, the deployment
  without `REDIS_URL`, and (b) every Redis-backed store (rate counter,
  behaviour, JA4/h2, metering, reputation) on the Docker Redis. `-url`
  targets a running decide instead.
- **Steps** of 15 s after a 3 s warm-up at 500, 1,000, 2,000, 4,000 and
  8,000 requests/s; the pause runs hold 2,000/s for 30 s and `docker pause`
  Redis from second 8 to 18.
- **Errors** = non-200, transport errors, client timeout (1 s). "decide
  fail-open" = decide answered `reason: error:*`. "> 25 ms" = share of
  requests an SDK would have given up on (its hard budget) and answered
  from its own fail-open default.

## Results (final run, load average 11-16)

In-memory stores:

| target rps | achieved | p50 ms | p95 ms | p99 ms | p99.9 ms | > 25 ms | errors |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 500 | 0.77 | 7.49 | 22.57 | 53.37 | 0.84 % | 0 |
| 1,000 | 1,000 | 0.83 | 12.34 | 33.73 | 72.21 | 1.75 % | 0 |
| 2,000 | 2,000 | 0.42 | 9.51 | 63.18 | 187.07 | 2.21 % | 0 |
| 4,000 | 4,000 | 0.39 | 21.98 | 67.68 | 109.87 | 4.45 % | 0 |
| 8,000 | 8,000 | 1.47 | 153.76 | 261.95 | 330.89 | 23.1 % | 0.014 % (resets) |

Real Redis (Docker, through the port forwarder):

| target rps | achieved | p50 ms | p95 ms | p99 ms | p99.9 ms | > 25 ms | errors | breaker trips |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 500 | 500 | 2.86 | 35.95 | 99.47 | 152.93 | 8.0 % | 0 | 5 |
| 1,000 | 1,000 | 2.32 | 44.34 | 112.12 | 190.23 | 10.0 % | 0 | 14 |
| 2,000 | 2,000 | 1.55 | 19.86 | 62.28 | 131.94 | 3.8 % | 0 | 9 |
| 4,000 | 4,000 | 1.72 | 10.19 | 13.09 | 30.94 | 0.27 % | 0 | 1 |
| 8,000 | 7,871 | 0.32 | 515.99 | 765.25 | 977.68 | 18.9 % | 2.2 % (resets) | 17 |

No step had a decide fail-open (`error:*` reason) and no request returned
anything but a decision. p99 by request class was within a few percent
across humans, bots, raw tools and signed agents in every step (the class
does not matter; contention does).

A short calmer trial earlier in the session (4 s steps, load not recorded)
gives an idea of the floor on this hardware: in-memory p99 0.53 ms at 8,000/s
and 0.45 ms at 16,000/s (p99.9 1.2 ms); Redis p50 0.67 / p99 2.74 ms at
2,000/s, then saturation at 8,000/s (p50 10.6 ms, p99 65 ms), where every
inconclusive decision's ~6 Redis calls go through Docker Desktop's forwarder.

**Against the target:** p50 is 0.3-3 ms in every configuration. The
p99 < 10 ms target was met in the calm trial (memory up to 16k/s, Redis at
2k/s) and in the busy final run only by the 4k/s Redis step (13.1 ms, close);
everywhere else on the busy laptop it was missed by a wide margin. That says
the measurement needs real hardware, not that decide is slow: the handler
itself costs ~20-30 µs in memory and two Redis round trips with Redis
(`go test -bench Decide ./internal/api/`). The 8k/s Redis step also hit
client-side connection resets on macOS (listen backlog 128) once latency
built up.

## Redis paused mid-step (2,000 rps, `docker pause` at 8 s, `unpause` at 18 s)

Per-second p50 / p99 in ms:

| second | 0-7 (healthy) | 8 (pause) | 9-17 (paused) | 18 (unpause) | 19-25 | connections Redis accepted |
| --- | --- | --- | --- | --- | --- | ---: |
| with the breaker (as shipped) | 0.76 / 2.2-5.4 | 0.22 / 11.2 | **0.21 / 10.2** | 0.65 / 10.5 | 0.72 / 2.3-3.5 | 1,204 |
| `REDIS_BREAKER_FAILURES=0` (before this change) | 0.6 / 1.9-17 | 10.4 / 30.6 | **10.3-10.4 / 11-21**, second 13: 311 / 705 with 1,460 client resets | 10.4 / 29.4 | **10.25 / 11-18, never recovered** | 10,424 |

What this shows:

1. **Fail-open holds.** Not one decision failed while Redis was frozen;
   decide answered from layers 1-3 plus whatever had answered.
2. **The latency bound holds** at `REDIS_HOT_PATH_TIMEOUT` (10 ms): without
   the breaker every inconclusive decision waited exactly the budget
   (p50 10.3 ms), still well inside the SDKs' 25 ms.
3. **The breaker removes the cost.** After 50 failures with no success for
   100 ms it fails fast for 1 s: p50 0.21 ms during the outage; the p99 of
   ~10 ms is the one probe window per second. It recovered within a second
   of the unpause. It also stopped the reconnect storm (every timed-out call
   used to close its connection and dial a new one: 10,424 vs 1,204
   connections).
4. Without the breaker, Redis was reachable again after the unpause but
   decisions stayed at the 10 ms budget for 12+ s: Docker Desktop's port
   forwarder was wedged (a fresh `redis-cli`-style `PING` through the
   forwarded port got no answer while Redis itself was idle; reproduced in
   3 of 6 earlier runs, never with the breaker). That part is a Docker
   Desktop artefact, but the storm that triggers it would hit a real Redis's
   accept queue the same way. The 1,460 resets at second 13 were client →
   decide connections on loopback during that storm.

Breaker trips also appeared with a healthy Redis on the busy laptop (1-17
per 15 s step) when CPU starvation pushed Redis calls past the 10 ms budget
for more than 100 ms. That is the intended trade: while Redis cannot answer
within the budget, decisions skip layers 4-5 for a second instead of
waiting for nothing.

## Chaos test

[`tests/chaos`](../../tests/chaos/README.md), run with
[`scripts/chaos/run.sh`](../../scripts/chaos/run.sh) and in CI (job
`chaos`). Each SDK (Node, Python, Go, Ruby, PHP) runs through its real
entry point against a fake decide process that is SIGKILLed with a decision
in flight, hangs, answers after 200 ms, stalls mid-body, sends binary junk,
JSON of the wrong shape, a 500 page, or a TCP reset; plus boot without a
PoP and boot with a hanging license endpoint. Pass = every request reaches
the app, none takes longer than 25 ms + 50 ms slack (boot: the 500 ms ready
timeout + slack, **in total** over the first requests), and the SDK uses
decide again once the PoP is back. Since 2026-10-20 it also covers the idle
keep-alive (`POST /v1/heartbeat` while idle, a heartbeat that hangs, a
heartbeat that SIGKILLs the PoP) and a boot license API that answers 503 or
hangs for 1 s and then recovers (the SDK must back off, retry and reach
decide; Node, Python, Go and Ruby — PHP retries inline after 1 min).

Latest runs on this machine (two full runs in a row, load average ~12-15
on 8 cores; plus two Ruby + Python runs with eight extra busy loops, load
17-31): **78 of 78 rows pass** every time. Timeout modes end at 27-40 ms,
the error modes at 0.2-5 ms, every SDK is back on decide within 25 ms after
the PoP recovers or restarts, an idle SDK sends 5-6 heartbeats in 1.2 s at
the test's 200 ms interval, a hanging or PoP-killing heartbeat costs requests
nothing (max 9.3 ms, fail open as usual) and the keep-alive resumes against
the restarted PoP. After a failed boot license fetch every SDK reaches
decide 0.4-0.8 s after the license API recovers (with the test's 100 ms
first retry); a hanging license fetch ends after its own budget (Node,
Python: 300 ms in the test; Go, Ruby: their built-in 10 s, hence ~9 s). The
first 5 requests wait at most the ready timeout in total, every later one
at most 21 ms. Full table:
[chaos-results.md](chaos-results.md).

Bugs it found, all fixed on this branch (timeout and fail-open code only):

| SDK | bug | fix |
| --- | --- | --- |
| Node, Go, Ruby | While the boot license fetch hung, **every** request waited the full 500 ms ready timeout (Node without an end: its license fetch has no timeout; Go for 10 s) | the boot wait ends for good one ready timeout after the fetch started (`packages/sdk-node/src/core.ts`, `packages/sdk-go/fencepost.go`, `packages/sdk-ruby/lib/fencepost/client.rb`) |
| Python | the first requests ran the license fetch inline: **5.1 s** with a hanging license API (up to 10 s with the tables fetch) | startup fetch runs in the background, requests wait at most 500 ms in total (`packages/sdk-python/src/fencepost/core.py`) |
| Ruby | a decide timeout on a kept-alive connection took **50-230 ms** (until the slow API answered) when `Timeout.timeout` and Net::HTTP's read timeout expired together | socket timeouts end the call; `Timeout` is a backstop 100 ms later (`packages/sdk-ruby/lib/fencepost/http.rb`) |

Second round (keep-alive branch):

| SDK | bug | fix |
| --- | --- | --- |
| Node | the license fetch had no timeout: a hung fetch kept the SDK a no-op until the connection died | one budget of 10 s for license + tables (`packages/sdk-node/src/license.ts`) |
| Python, Go, Ruby | a failed boot license fetch was retried only at the 6 h refresh (Node: every 30 s) | capped backoff in every long-lived SDK: 5 s, doubling, at most 5 min, ±20 % (PHP: inline 1, 2, 4, then every 5 min); Python also reloads the tables after each successful refresh |
| Ruby | the first failing decide call after the PoP died between requests took **36-92 ms**: Net::HTTP's rescue list names `OpenSSL::SSL::SSLError`, which autoloads openssl on the spot | `require "openssl"` with the SDK (`packages/sdk-ruby/lib/fencepost/http.rb`) |
| Ruby | when the boot license fetch failed, the decide connection was never warmed: the first decide call after the late license paid the TCP connect on the request path (up to 240 ms seen on a loaded machine) | warm it when the first license arrives, at boot or after a retry (`packages/sdk-ruby/lib/fencepost/license.rb`) |

Two checks of the harness were stricter than the contract and failed on a
loaded machine (load ~14 on 8 cores) without an SDK fault: "license hangs,
then recovers" summed the wait of ~170 requests over 10 s against the 500 ms
ready timeout (it now sums the first 5, as "boot: license hangs" does, and
holds every later request to the decide budget), and "heartbeat hangs"
required all 10 requests to reach decide; one in 10-20 misses its 25 ms
there with a healthy heartbeat too (same rate measured with `hb=ok`, and
16 of 400 with plain httpx on an event loop lagging up to 72 ms), so it now
requires at least half (a heartbeat blocking a shared connection or lock
would block all of them).

Left open: Go and Ruby keep their fixed 10 s license fetch budget (no
option to shorten it); PHP's keep-alive needs a cron or scheduler call
(`Client::keepAlive()`), and serverless/edge installs cannot send one at all.

## Reproduce

```sh
scripts/load/run.sh                       # memory, redis, paused, paused-nobreaker (needs Docker for the last three)
RATES=1000,2000 DURATION=5s scripts/load/run.sh memory
cd services/decide && go run ./cmd/loadtest -url http://127.0.0.1:8080 -key fp_test_dev   # a running decide
scripts/chaos/run.sh                      # every SDK whose runtime is installed
```
