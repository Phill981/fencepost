| SDK | failure mode | requests | passed (fail-open) | p50 ms | max ms | budget | SDK source | result | note |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| node | healthy PoP | 10 | 10 | 1.8 | 2.2 | 75 ms | api | ok |  |
| node | slow | 10 | 10 | 27.9 | 36.8 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| node | hang | 10 | 10 | 27.5 | 28.4 | 75 ms | error | ok | back on decide 8 ms after the PoP recovered |
| node | stall | 10 | 10 | 27.9 | 29.1 | 75 ms | error | ok | back on decide 2 ms after the PoP recovered |
| node | garbage | 10 | 10 | 1.0 | 1.6 | 75 ms | error | ok | back on decide 2 ms after the PoP recovered |
| node | badjson | 10 | 10 | 0.7 | 1.1 | 75 ms | error | ok | back on decide 3 ms after the PoP recovered |
| node | http500 | 10 | 10 | 1.3 | 3.7 | 75 ms | error | ok | back on decide 2 ms after the PoP recovered |
| node | reset | 10 | 10 | 2.6 | 4.9 | 75 ms | error | ok | back on decide 13 ms after the PoP recovered |
| node | kill mid-request, then refused | 10 | 10 | 2.6 | 8.8 | 75 ms | error | ok | back on decide 4 ms after the restart |
| node | boot: PoP down | 3 | 3 | 0.0 | 0.6 | 600 ms | noop | ok | total wait 1 ms over 3 requests |
| node | boot: license hangs | 5 | 5 | 0.0 | 415.7 | 600 ms | noop | ok | total wait 416 ms over 5 requests |
| python | healthy PoP | 10 | 10 | 3.7 | 4.9 | 75 ms |  | ok |  |
| python | slow | 10 | 10 | 29.5 | 38.3 | 75 ms |  | ok | back on decide 5 ms after the PoP recovered |
| python | hang | 10 | 10 | 28.9 | 40.5 | 75 ms |  | ok | back on decide 11 ms after the PoP recovered |
| python | stall | 10 | 10 | 27.7 | 28.8 | 75 ms |  | ok | back on decide 4 ms after the PoP recovered |
| python | garbage | 10 | 10 | 1.1 | 2.1 | 75 ms |  | ok | back on decide 2 ms after the PoP recovered |
| python | badjson | 10 | 10 | 1.1 | 3.0 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| python | http500 | 10 | 10 | 0.9 | 1.4 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| python | reset | 10 | 10 | 1.2 | 1.6 | 75 ms |  | ok | back on decide 3 ms after the PoP recovered |
| python | kill mid-request, then refused | 10 | 10 | 0.8 | 1.3 | 75 ms |  | ok | back on decide 7 ms after the restart |
| python | boot: PoP down | 3 | 3 | 0.1 | 21.3 | 600 ms |  | ok | total wait 21 ms over 3 requests |
| python | boot: license hangs | 5 | 5 | 0.2 | 504.2 | 600 ms |  | ok | total wait 505 ms over 5 requests |
| go | healthy PoP | 10 | 10 | 0.5 | 3.8 | 75 ms |  | ok |  |
| go | slow | 10 | 10 | 27.3 | 28.1 | 75 ms |  | ok | back on decide 3 ms after the PoP recovered |
| go | hang | 10 | 10 | 27.1 | 31.4 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | stall | 10 | 10 | 27.1 | 27.3 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | garbage | 10 | 10 | 0.1 | 0.2 | 75 ms |  | ok | back on decide 0 ms after the PoP recovered |
| go | badjson | 10 | 10 | 0.1 | 0.1 | 75 ms |  | ok | back on decide 0 ms after the PoP recovered |
| go | http500 | 10 | 10 | 0.1 | 0.2 | 75 ms |  | ok | back on decide 0 ms after the PoP recovered |
| go | reset | 10 | 10 | 0.4 | 1.0 | 75 ms |  | ok | back on decide 1 ms after the PoP recovered |
| go | kill mid-request, then refused | 10 | 10 | 0.1 | 0.8 | 75 ms |  | ok | back on decide 1 ms after the restart |
| go | boot: PoP down | 3 | 3 | 0.0 | 0.3 | 600 ms |  | ok | total wait 0 ms over 3 requests |
| go | boot: license hangs | 5 | 5 | 0.0 | 502.7 | 600 ms |  | ok | total wait 503 ms over 5 requests |
| ruby | healthy PoP | 10 | 10 | 0.3 | 0.6 | 75 ms | api | ok |  |
| ruby | slow | 10 | 10 | 32.7 | 40.5 | 75 ms | error | ok | back on decide 8 ms after the PoP recovered |
| ruby | hang | 10 | 10 | 32.1 | 34.4 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | stall | 10 | 10 | 33.4 | 35.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | garbage | 10 | 10 | 0.4 | 0.7 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | badjson | 10 | 10 | 0.4 | 0.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | http500 | 10 | 10 | 0.4 | 0.6 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | reset | 10 | 10 | 0.4 | 2.0 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| ruby | kill mid-request, then refused | 10 | 10 | 0.2 | 0.8 | 75 ms | error | ok | back on decide 1 ms after the restart |
| ruby | boot: PoP down | 3 | 3 | 0.0 | 0.6 | 600 ms | noop | ok | total wait 1 ms over 3 requests |
| ruby | boot: license hangs | 5 | 5 | 0.0 | 506.7 | 600 ms | noop | ok | total wait 507 ms over 5 requests |
| php | healthy PoP | 10 | 10 | 0.3 | 0.5 | 75 ms | api | ok |  |
| php | slow | 10 | 10 | 27.2 | 27.7 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | hang | 10 | 10 | 27.7 | 31.1 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | stall | 10 | 10 | 27.1 | 28.2 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | garbage | 10 | 10 | 0.2 | 0.7 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | badjson | 10 | 10 | 0.3 | 4.7 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | http500 | 10 | 10 | 0.3 | 0.9 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | reset | 10 | 10 | 0.6 | 0.9 | 75 ms | error | ok | back on decide 1 ms after the PoP recovered |
| php | kill mid-request, then refused | 10 | 10 | 0.4 | 1.2 | 75 ms | error | ok | back on decide 2 ms after the restart |
| php | boot: PoP down | 3 | 3 | 0.1 | 4.0 | 600 ms | noop | ok | total wait 4 ms over 3 requests |
| php | boot: license hangs | 5 | 5 | 0.0 | 504.7 | 600 ms | noop | ok | total wait 505 ms over 5 requests |
