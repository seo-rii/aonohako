# Disjoint 100-input validation of a common rank-based clock

**97 of 100** previously unseen inputs met the ±30% gate on a fresh five-worker Cloud Run fleet and a new CPU-pinned ordinary Milan VM. All three misses were Erlang submissions. They lie outside the inclusive boundary using exact fractions. All 1,500 Cloud launches and all 700 GCE launches returned the expected stdout. [Exact per-case results](results.json) · [Frozen protocol](protocol.md)

| Input | Signed error |
|---|---:|
| Prime sieve, size 1 | −30.36675% |
| Grid BFS, size 1 | −30.05500% |
| KMP, size 1 | −30.01011% |

The same 20 executables and 20 problem families recur with five fresh generated inputs each. All 200 stdin digests across the first and second suites are different. No solver executable changed. The unmodified live SDK v2 passed 85/100, the raw Cloud CPU statistic passed 55/100, and the target-only page credit at zero offset passed 92/100. The registered predictor uses raw target CPU and two worker order statistics of adjusted CPU. All programs use its single set of coefficients. [Source corpus](https://github.com/seo-rii/durante/commit/b8892c64caaf84a918211cf0ba713e6fad6b2a2b) · [Pre-enrollment commitment](https://github.com/seo-rii/aonohako/commit/b86c76190b6fc66d32502e7d8ea21b9a97bd7091)

The rounded rule achieved 219/219 on its calibration data, with a worst absolute error of 29.65054%. This count includes the first 100-input study and 119 earlier observations. The 97/100 figure is its separate prospective result. Five temporary services, five revisions, the GCE VM and its boot disk returned HTTP 404 after collection. [Calibration replay](calibration.json) · [Cloud receipts](evidence/cloud/) · [GCE receipts](evidence/gce/)

Run from this directory in a full checkout with Python 3.10 or newer.

    python3 -B -m unittest test_price
    python3 -B score.py | diff - results.json
    python3 -B calibration.py | diff - calibration.json

Adding `--refit` to the last command invokes the original nonnegative minimax fit and requires NumPy and SciPy. To reproduce the wire payloads, use the previous study's packet builder and artifact archive with the new export.

    python3 /path/to/durante/experiments/contest_hundred/corpus.py --seed-namespace durante-global-clock-hundred-validation-v2 --export /tmp/corpus100-v2
    python3 ../component-corpus100/packet.py /tmp/corpus100-v2 ../component-corpus100/artifacts.tar.gz /tmp/requests-v2
    cmp request-manifest.json /tmp/requests-v2/manifest.json
