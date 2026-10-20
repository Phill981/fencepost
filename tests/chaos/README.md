# tests/chaos — SDKs against a failing decision API

The build plan's chaos test (§11: "chaos test in CI that kills the PoP
mid-request"): every SDK runs against a fake decision API that dies, hangs,
stalls or answers nonsense, and must **fail open within its own timeout** —
the request reaches the app, nothing raises, and no request waits longer than
the SDK's 25 ms decide budget (or, at boot, its 500 ms ready timeout in total).

```sh
scripts/chaos/run.sh                      # every SDK whose runtime is installed
CHAOS_SDKS=node,python scripts/chaos/run.sh
CHAOS_VERBOSE=1 scripts/chaos/run.sh      # log every request
```

`run.sh` builds `@fencepost/node` (the driver imports `dist/`) and runs
`go test ./...` here; the per-SDK table goes to `$CHAOS_REPORT` (default
`docs/perf/chaos-results.md`). CI runs it as the `chaos` job with
`CHAOS_SLACK_MS=100`. No Docker, no network.

## How it works

- **The PoP** (`pop.go`) is a separate process: the test binary re-executes
  itself with `CHAOS_POP_ADDR` set, so "kill" is a real `SIGKILL` of the
  process holding the in-flight request. `GET /_chaos?mode=…` switches the
  behaviour of `/v1/decide` and `/v1/events`; `/v1/license` and
  `/v1/tables/*` stay healthy (or hang, for the boot case). Its decision is a
  monitor-mode `block` with `ttl` 0, so every request goes to decide and a
  request that reaches the app with source `api` proves the SDK used it.
- **The drivers** (`drivers/`) wrap each SDK's real entry point and speak one
  JSON line per request on stdin/stdout: Node `fp.handle()`, the Python ASGI
  middleware, the Go `net/http` middleware, the Ruby Rack middleware and PHP
  `Client::decideServer()` (a long-lived worker). The client IP is passed the
  way a server would (`ip`, ASGI `client`, `RemoteAddr`, `REMOTE_ADDR`), never
  through `X-Forwarded-For`.
- **The harness** (`chaos_test.go`) warms each SDK until it reaches decide,
  sends 10 requests per failure mode, switches the PoP back and measures how
  long the SDK takes to use decide again.

| mode | what the PoP does | the SDK must |
| --- | --- | --- |
| `slow` | answers correctly after 200 ms | give up at 25 ms |
| `hang` | reads the request, never answers | give up at 25 ms |
| `stall` | sends status, headers and half a body, then nothing | give up at 25 ms (the budget covers the body) |
| `garbage` | 200 `application/json` with binary junk | treat it as no answer |
| `badjson` | 200 with JSON of the wrong shape (`"verdict":"explode"`) | treat it as no answer |
| `http500` | 500 with an HTML page | treat it as no answer |
| `reset` | reads the request, closes with RST | fail open at once |
| `kill mid-request, then refused` | `SIGKILL`s itself with the request in flight; later calls hit a closed port; then a new PoP starts on the same port | fail open at once, then reconnect |
| `boot: PoP down` | nothing listens when the SDK starts | pass through (no-op) at once |
| `boot: license hangs` | `/v1/license` never answers | wait at most the ready timeout **in total** |

`CHAOS_SLACK_MS` (default 50) is added to every budget for scheduling noise.

## Results

The latest local run is in [docs/perf/chaos-results.md](../../docs/perf/chaos-results.md),
with the bugs it found (and the fixes) in [docs/perf/README.md](../../docs/perf/README.md#chaos-test).
