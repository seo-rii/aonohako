# Six live SDK decisions on a new Cloud Run fleet

The public Python SDK returned Accepted and a completed CPU time within ±30% of the ordinary CPU1-pinned Milan median on **6/6** contest submissions. All 90 target launches returned the registered stdout. Absolute error ranged from 5.21% to 19.47%. Every exact rational CPU time returned by the live SDK was independently reconstructed from the raw HTTPS responses. [SDK implementation](https://github.com/seo-rii/aonohako/pull/316) · [Per-case results](results.json) · [Public pre-enrollment commitment](https://github.com/seo-rii/aonohako/commit/80ee5835799579ad8a7957aef77110e8e341b898)

| Submission | SDK CPU | Pinned GCE CPU | Signed error | Caller elapsed |
|---|---:|---:|---:|---:|
| C++ Wall | 5.713 ms | 6.140 ms | −6.96% | 56.44 s |
| Node.js LCS | 41.000 ms | 45.811 ms | −10.50% | 9.16 s |
| Rust convolution | 3.089 ms | 3.259 ms | −5.21% | 11.79 s |
| PyPy MST | 94.705 ms | 104.044 ms | −8.98% | 7.56 s |
| Erlang sieve | 174.663 ms | 216.902 ms | −19.47% | 9.15 s |
| Java deep DFS | 123.934 ms | 139.196 ms | −10.96% | 6.37 s |

The first call (Wall) includes SDK calibration of five distinct workers, each running the 24 fixed controls. The other five calls reused those calibrated processes. The median caller elapsed time across the five warm decisions was 9.15 s. A decision executes the same artifact three times on each worker and waits for their output and accounting. Each case's elapsed and single HTTP request median appear in the results.

The cases were selected mechanically as the first variant-3 input per runtime in the fourth study's committed order. They reuse those six inputs and seven-run GCE references. This experiment tests the real opt-in component-startup-v1 SDK on fresh Cloud Run processes. The independent 100-input trial, including learning and reference details, is [reported separately](../component-corpus100-startup/).

The verifier checks both the raw per-launch SSE and the frozen SDK's final decision, including the enrolled worker identities and independent deletion receipts. All five temporary services and revisions returned HTTP 404. [HTTP evidence](evidence/) · [Registered protocol](protocol.md)

Run from this directory in a full Aonohako checkout with Python 3.10 or newer.

    python3 -B replay.py | diff - results.json
