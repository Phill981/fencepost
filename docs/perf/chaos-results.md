| SDK | failure mode | requests | passed (fail-open) | p50 ms | max ms | budget | SDK source | result | note |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| node | healthy PoP | 10 | 10 | 1.6 | 3.0 | 75 ms | api | ok |  |
| node | slow | 10 | 10 | 27.7 | 36.0 | 75 ms | error | ok | back on decide 2 ms after the PoP recovered |
| node | hang | 10 | 10 | 27.3 | 28.1 | 75 ms | error | ok | back on decide 2 ms after the PoP recovered |
| node | stall | 10 | 10 | 28.2 | 29.6 | 75 ms | error | ok | back on decide 3 ms after the PoP recovered |
| node | garbage | 10 | 10 | 1.1 | 1.9 | 75 ms | error | ok | back on decide 5 ms after the PoP recovered |
| node | badjson | 10 | 10 | 1.4 | 2.1 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | http500 | 10 | 10 | 0.6 | 0.7 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | reset | 10 | 10 | 0.9 | 1.8 | 75 ms | error | ok | back on decide 2 ms after the PoP recovered |
| node | kill mid-request, then refused | 10 | 10 | 0.6 | 4.9 | 75 ms | error | ok | back on decide 6 ms after the restart |
| node | keep-alive: idle site | 10 | 10 | 1.6 | 3.7 | 75 ms | api | ok | 5 heartbeats in 1200 ms idle |
| node | keep-alive: heartbeat hangs | 10 | 10 | 1.2 | 9.3 | 75 ms | api | ok | 10 of 10 requests decided by the PoP meanwhile |
| node | keep-alive: a heartbeat kills the PoP | 10 | 10 | 0.6 | 0.9 | 75 ms | error | ok | back on decide 3 ms after the restart, then 6 heartbeats |
| node | boot: PoP down | 3 | 3 | 0.3 | 0.8 | 600 ms | noop | ok | total wait 1 ms over 3 requests |
| node | boot: license hangs | 5 | 5 | 0.1 | 245.6 | 600 ms | noop | ok | total wait 246 ms over 5 requests |
| node | boot: license 503 for 1 s, then recovers | 34 | 34 | 0.0 | 20.7 | 600 ms | api,noop | ok | on decide 797 ms after the license API recovered; first 5 requests waited 11 ms in total, the later ones at most 20.7 ms |
| node | boot: license hangs for 1 s, then recovers | 26 | 26 | 0.1 | 221.3 | 600 ms | api,noop | ok | on decide 656 ms after the license API recovered; first 5 requests waited 241 ms in total, the later ones at most 18.1 ms |
| python | healthy PoP | 10 | 10 | 3.1 | 67.2 | 75 ms |  | ok |  |
| python | slow | 10 | 10 | 28.1 | 38.0 | 75 ms |  | ok | back on decide 5 ms after the PoP recovered |
| python | hang | 10 | 10 | 28.2 | 29.1 | 75 ms |  | ok | back on decide 6 ms after the PoP recovered |
| python | stall | 10 | 10 | 28.0 | 30.0 | 75 ms |  | ok | back on decide 4 ms after the PoP recovered |
| python | garbage | 10 | 10 | 1.7 | 2.8 | 75 ms |  | ok | back on decide 2 ms after the PoP recovered |
| python | badjson | 10 | 10 | 1.9 | 2.1 | 75 ms |  | ok | back on decide 3 ms after the PoP recovered |
| python | http500 | 10 | 10 | 2.3 | 3.2 | 75 ms |  | ok | back on decide 2 ms after the PoP recovered |
| python | reset | 10 | 10 | 2.7 | 5.3 | 75 ms |  | ok | back on decide 3 ms after the PoP recovered |
| python | kill mid-request, then refused | 10 | 10 | 1.4 | 2.3 | 75 ms |  | ok | back on decide 6 ms after the restart |
| python | keep-alive: idle site | 10 | 10 | 2.8 | 6.3 | 75 ms |  | ok | 5 heartbeats in 1200 ms idle |
| python | keep-alive: heartbeat hangs | 10 | 10 | 2.9 | 4.3 | 75 ms |  | ok | 10 of 10 requests decided by the PoP meanwhile |
| python | keep-alive: a heartbeat kills the PoP | 10 | 10 | 1.5 | 2.0 | 75 ms |  | ok | back on decide 7 ms after the restart, then 5 heartbeats |
| python | boot: PoP down | 3 | 3 | 0.0 | 30.0 | 600 ms |  | ok | total wait 30 ms over 3 requests |
| python | boot: license hangs | 5 | 5 | 0.0 | 303.6 | 600 ms |  | ok | total wait 304 ms over 5 requests |
| python | boot: license 503 for 1 s, then recovers | 32 | 32 | 0.1 | 34.6 | 600 ms |  | ok | on decide 642 ms after the license API recovered; first 5 requests waited 35 ms in total, the later ones at most 3.4 ms |
| python | boot: license hangs for 1 s, then recovers | 27 | 27 | 0.1 | 305.6 | 600 ms |  | ok | on decide 722 ms after the license API recovered; first 5 requests waited 306 ms in total, the later ones at most 16.3 ms |
| go | healthy PoP | 10 | 10 | 0.2 | 0.6 | 75 ms |  | ok |  |
| go | slow | 10 | 10 | 27.1 | 31.1 | 75 ms |  | ok | back on decide 7 ms after the PoP recovered |
| go | hang | 10 | 10 | 26.9 | 28.8 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | stall | 10 | 10 | 26.9 | 29.0 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | garbage | 10 | 10 | 0.2 | 0.3 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | badjson | 10 | 10 | 0.2 | 1.6 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | http500 | 10 | 10 | 0.2 | 0.2 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | reset | 10 | 10 | 0.3 | 1.2 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | kill mid-request, then refused | 10 | 10 | 0.2 | 0.7 | 75 ms |  | ok | back on decide 2 ms after the restart |
| go | keep-alive: idle site | 10 | 10 | 0.2 | 0.5 | 75 ms |  | ok | 5 heartbeats in 1200 ms idle |
| go | keep-alive: heartbeat hangs | 10 | 10 | 0.2 | 0.6 | 75 ms |  | ok | 10 of 10 requests decided by the PoP meanwhile |
| go | keep-alive: a heartbeat kills the PoP | 10 | 10 | 0.2 | 0.4 | 75 ms |  | ok | back on decide 2 ms after the restart, then 6 heartbeats |
| go | boot: PoP down | 3 | 3 | 0.0 | 0.2 | 600 ms |  | ok | total wait 0 ms over 3 requests |
| go | boot: license hangs | 5 | 5 | 0.0 | 502.8 | 600 ms |  | ok | total wait 503 ms over 5 requests |
| go | boot: license 503 for 1 s, then recovers | 28 | 28 | 0.0 | 0.6 | 600 ms |  | ok | on decide 384 ms after the license API recovered; first 5 requests waited 0 ms in total, the later ones at most 0.6 ms |
| go | boot: license hangs for 1 s, then recovers | 181 | 181 | 0.0 | 500.1 | 600 ms |  | ok | on decide 9094 ms after the license API recovered; first 5 requests waited 500 ms in total, the later ones at most 3.5 ms |
| ruby | healthy PoP | 10 | 10 | 0.3 | 0.4 | 75 ms | api | ok |  |
| ruby | slow | 10 | 10 | 30.3 | 32.9 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | hang | 10 | 10 | 30.8 | 40.0 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | stall | 10 | 10 | 27.7 | 34.3 | 75 ms | error | ok | back on decide 2 ms after the PoP recovered |
| ruby | garbage | 10 | 10 | 0.4 | 0.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | badjson | 10 | 10 | 0.3 | 2.5 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | http500 | 10 | 10 | 0.3 | 0.4 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | reset | 10 | 10 | 1.6 | 2.1 | 75 ms | error | ok | back on decide 3 ms after the PoP recovered |
| ruby | kill mid-request, then refused | 10 | 10 | 0.3 | 2.3 | 75 ms | error | ok | back on decide 2 ms after the restart |
| ruby | keep-alive: idle site | 10 | 10 | 0.3 | 0.5 | 75 ms | api | ok | 5 heartbeats in 1200 ms idle |
| ruby | keep-alive: heartbeat hangs | 10 | 10 | 0.4 | 0.5 | 75 ms | api | ok | 10 of 10 requests decided by the PoP meanwhile |
| ruby | keep-alive: a heartbeat kills the PoP | 10 | 10 | 0.1 | 0.4 | 75 ms | error | ok | back on decide 3 ms after the restart, then 5 heartbeats |
| ruby | boot: PoP down | 3 | 3 | 0.0 | 0.5 | 600 ms | noop | ok | total wait 1 ms over 3 requests |
| ruby | boot: license hangs | 5 | 5 | 0.0 | 508.0 | 600 ms | noop | ok | total wait 508 ms over 5 requests |
| ruby | boot: license 503 for 1 s, then recovers | 28 | 28 | 0.1 | 0.9 | 600 ms | api,noop | ok | on decide 361 ms after the license API recovered; first 5 requests waited 1 ms in total, the later ones at most 0.6 ms |
| ruby | boot: license hangs for 1 s, then recovers | 183 | 183 | 0.1 | 510.3 | 600 ms | api,noop | ok | on decide 9027 ms after the license API recovered; first 5 requests waited 511 ms in total, the later ones at most 0.8 ms |
| php | healthy PoP | 10 | 10 | 0.2 | 0.5 | 75 ms | api | ok |  |
| php | slow | 10 | 10 | 27.4 | 27.5 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | hang | 10 | 10 | 27.4 | 27.4 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | stall | 10 | 10 | 27.5 | 27.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | garbage | 10 | 10 | 0.2 | 0.2 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | badjson | 10 | 10 | 0.2 | 0.2 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| php | http500 | 10 | 10 | 0.2 | 0.2 | 75 ms | error | ok | back on decide 0 ms after the PoP recovered |
| php | reset | 10 | 10 | 0.3 | 0.5 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | kill mid-request, then refused | 10 | 10 | 0.1 | 0.7 | 75 ms | error | ok | back on decide 1 ms after the restart |
| php | keep-alive: idle site | 10 | 10 | 0.4 | 2.8 | 75 ms | api | ok | 6 heartbeats in 1200 ms idle (6 keepAlive() calls, as from cron) |
| php | keep-alive: heartbeat hangs | 10 | 10 | 0.2 | 0.7 | 75 ms | api | ok | 10 of 10 requests decided by the PoP meanwhile |
| php | keep-alive: a heartbeat kills the PoP | 10 | 10 | 0.2 | 0.3 | 75 ms | error | ok | back on decide 3 ms after the restart, then 6 heartbeats |
| php | boot: PoP down | 3 | 3 | 0.0 | 1.7 | 600 ms | noop | ok | total wait 2 ms over 3 requests |
| php | boot: license hangs | 5 | 5 | 0.0 | 504.8 | 600 ms | noop | ok | total wait 505 ms over 5 requests |
