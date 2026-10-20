| SDK | failure mode | requests | passed (fail-open) | p50 ms | max ms | budget | SDK source | result | note |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| node | healthy PoP | 10 | 10 | 1.2 | 1.6 | 75 ms | api | ok |  |
| node | slow | 10 | 10 | 27.6 | 55.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | hang | 10 | 10 | 27.6 | 28.3 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | stall | 10 | 10 | 27.3 | 28.0 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | garbage | 10 | 10 | 0.5 | 0.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | badjson | 10 | 10 | 0.3 | 0.5 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | http500 | 10 | 10 | 0.3 | 0.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | reset | 10 | 10 | 0.5 | 1.2 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | kill mid-request, then refused | 10 | 10 | 0.3 | 1.5 | 75 ms | error | ok | back on decide 2 ms after the restart |
| node | keep-alive: idle site | 10 | 10 | 0.4 | 1.0 | 75 ms | api | ok | 5 heartbeats in 1200 ms idle |
| node | keep-alive: heartbeat hangs | 10 | 10 | 0.5 | 1.2 | 75 ms | api | ok | 10 of 10 requests decided by the PoP meanwhile |
| node | keep-alive: a heartbeat kills the PoP | 10 | 10 | 2.0 | 7.5 | 75 ms | error | ok | back on decide 5 ms after the restart, then 5 heartbeats |
| node | boot: PoP down | 3 | 3 | 0.0 | 0.4 | 600 ms | noop | ok | total wait 0 ms over 3 requests |
| node | boot: license hangs | 5 | 5 | 0.1 | 292.6 | 600 ms | noop | ok | total wait 293 ms over 5 requests |
| node | boot: license 503 for 1 s, then recovers | 30 | 30 | 0.0 | 8.1 | 600 ms | api,noop | ok | on decide 466 ms after the license API recovered; total wait 13 ms over 30 requests |
| node | boot: license hangs for 1 s, then recovers | 27 | 27 | 0.0 | 289.3 | 600 ms | api,noop | ok | on decide 639 ms after the license API recovered; total wait 304 ms over 27 requests |
| python | healthy PoP | 10 | 10 | 0.6 | 0.8 | 75 ms |  | ok |  |
| python | slow | 10 | 10 | 26.5 | 26.6 | 75 ms |  | ok | back on decide 2 ms after the PoP recovered |
| python | hang | 10 | 10 | 26.4 | 26.6 | 75 ms |  | ok | back on decide 2 ms after the PoP recovered |
| python | stall | 10 | 10 | 26.6 | 28.7 | 75 ms |  | ok | back on decide 2 ms after the PoP recovered |
| python | garbage | 10 | 10 | 0.6 | 3.0 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| python | badjson | 10 | 10 | 0.9 | 1.9 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| python | http500 | 10 | 10 | 0.8 | 1.2 | 75 ms |  | ok | back on decide 2 ms after the PoP recovered |
| python | reset | 10 | 10 | 1.4 | 3.2 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| python | kill mid-request, then refused | 10 | 10 | 0.5 | 1.3 | 75 ms |  | ok | back on decide 3 ms after the restart |
| python | keep-alive: idle site | 10 | 10 | 1.7 | 3.4 | 75 ms |  | ok | 5 heartbeats in 1200 ms idle |
| python | keep-alive: heartbeat hangs | 10 | 10 | 0.9 | 2.5 | 75 ms |  | ok | 10 of 10 requests decided by the PoP meanwhile |
| python | keep-alive: a heartbeat kills the PoP | 10 | 10 | 0.5 | 2.5 | 75 ms |  | ok | back on decide 6 ms after the restart, then 5 heartbeats |
| python | boot: PoP down | 3 | 3 | 0.1 | 19.2 | 600 ms |  | ok | total wait 19 ms over 3 requests |
| python | boot: license hangs | 5 | 5 | 0.0 | 301.7 | 600 ms |  | ok | total wait 302 ms over 5 requests |
| python | boot: license 503 for 1 s, then recovers | 29 | 29 | 0.0 | 13.8 | 600 ms |  | ok | on decide 417 ms after the license API recovered; total wait 16 ms over 29 requests |
| python | boot: license hangs for 1 s, then recovers | 28 | 28 | 0.1 | 303.1 | 600 ms |  | ok | on decide 680 ms after the license API recovered; total wait 306 ms over 28 requests |
| go | healthy PoP | 10 | 10 | 0.1 | 0.1 | 75 ms |  | ok |  |
| go | slow | 10 | 10 | 26.2 | 26.2 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | hang | 10 | 10 | 26.1 | 26.1 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | stall | 10 | 10 | 26.1 | 26.1 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | garbage | 10 | 10 | 0.1 | 0.1 | 75 ms |  | ok | back on decide 0 ms after the PoP recovered |
| go | badjson | 10 | 10 | 0.1 | 0.1 | 75 ms |  | ok | back on decide 0 ms after the PoP recovered |
| go | http500 | 10 | 10 | 0.1 | 0.1 | 75 ms |  | ok | back on decide 0 ms after the PoP recovered |
| go | reset | 10 | 10 | 0.2 | 0.5 | 75 ms |  | ok | back on decide 0 ms after the PoP recovered |
| go | kill mid-request, then refused | 10 | 10 | 0.1 | 0.4 | 75 ms |  | ok | back on decide 1 ms after the restart |
| go | keep-alive: idle site | 10 | 10 | 0.1 | 0.2 | 75 ms |  | ok | 5 heartbeats in 1200 ms idle |
| go | keep-alive: heartbeat hangs | 10 | 10 | 0.1 | 0.3 | 75 ms |  | ok | 10 of 10 requests decided by the PoP meanwhile |
| go | keep-alive: a heartbeat kills the PoP | 10 | 10 | 0.1 | 0.2 | 75 ms |  | ok | back on decide 1 ms after the restart, then 5 heartbeats |
| go | boot: PoP down | 3 | 3 | 0.0 | 0.1 | 600 ms |  | ok | total wait 0 ms over 3 requests |
| go | boot: license hangs | 5 | 5 | 0.0 | 500.9 | 600 ms |  | ok | total wait 501 ms over 5 requests |
| go | boot: license 503 for 1 s, then recovers | 29 | 29 | 0.0 | 0.4 | 600 ms |  | ok | on decide 410 ms after the license API recovered; total wait 1 ms over 29 requests |
| go | boot: license hangs for 1 s, then recovers | 189 | 189 | 0.0 | 500.8 | 600 ms |  | ok | on decide 9128 ms after the license API recovered; total wait 503 ms over 189 requests |
| ruby | healthy PoP | 10 | 10 | 0.1 | 0.2 | 75 ms | api | ok |  |
| ruby | slow | 10 | 10 | 30.1 | 30.2 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | hang | 10 | 10 | 30.1 | 31.6 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| ruby | stall | 10 | 10 | 30.3 | 30.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | garbage | 10 | 10 | 0.1 | 0.2 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| ruby | badjson | 10 | 10 | 0.1 | 1.4 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| ruby | http500 | 10 | 10 | 0.1 | 0.2 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| ruby | reset | 10 | 10 | 0.3 | 0.5 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| ruby | kill mid-request, then refused | 10 | 10 | 0.2 | 0.8 | 75 ms | error | ok | back on decide 1 ms after the restart |
| ruby | keep-alive: idle site | 10 | 10 | 0.4 | 0.7 | 75 ms | api | ok | 5 heartbeats in 1200 ms idle |
| ruby | keep-alive: heartbeat hangs | 10 | 10 | 0.3 | 0.5 | 75 ms | api | ok | 10 of 10 requests decided by the PoP meanwhile |
| ruby | keep-alive: a heartbeat kills the PoP | 10 | 10 | 0.1 | 0.5 | 75 ms | error | ok | back on decide 2 ms after the restart, then 4 heartbeats |
| ruby | boot: PoP down | 3 | 3 | 0.0 | 0.4 | 600 ms | noop | ok | total wait 0 ms over 3 requests |
| ruby | boot: license hangs | 5 | 5 | 0.2 | 508.8 | 600 ms | noop | ok | total wait 511 ms over 5 requests |
| ruby | boot: license 503 for 1 s, then recovers | 30 | 30 | 0.1 | 1.2 | 600 ms | api,noop | ok | on decide 462 ms after the license API recovered; total wait 3 ms over 30 requests |
| ruby | boot: license hangs for 1 s, then recovers | 187 | 187 | 0.0 | 501.2 | 600 ms | api,noop | ok | on decide 9025 ms after the license API recovered; total wait 511 ms over 187 requests |
| php | healthy PoP | 10 | 10 | 0.1 | 0.1 | 75 ms | api | ok |  |
| php | slow | 10 | 10 | 26.2 | 26.3 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | hang | 10 | 10 | 26.3 | 26.5 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| php | stall | 10 | 10 | 26.3 | 26.3 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | garbage | 10 | 10 | 0.1 | 0.1 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| php | badjson | 10 | 10 | 0.1 | 0.1 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| php | http500 | 10 | 10 | 0.1 | 0.1 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| php | reset | 10 | 10 | 0.1 | 0.2 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| php | kill mid-request, then refused | 10 | 10 | 0.1 | 0.5 | 75 ms | error | ok | back on decide 1 ms after the restart |
| php | keep-alive: idle site | 10 | 10 | 0.1 | 0.2 | 75 ms | api | ok | 6 heartbeats in 1200 ms idle (6 keepAlive() calls, as from cron) |
| php | keep-alive: heartbeat hangs | 10 | 10 | 0.1 | 0.4 | 75 ms | api | ok | 10 of 10 requests decided by the PoP meanwhile |
| php | keep-alive: a heartbeat kills the PoP | 10 | 10 | 0.1 | 0.1 | 75 ms | error | ok | back on decide 1 ms after the restart, then 6 heartbeats |
| php | boot: PoP down | 3 | 3 | 0.0 | 2.2 | 600 ms | noop | ok | total wait 2 ms over 3 requests |
| php | boot: license hangs | 5 | 5 | 0.0 | 502.0 | 600 ms | noop | ok | total wait 502 ms over 5 requests |
