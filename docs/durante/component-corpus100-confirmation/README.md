# Memory-adjusted clock on the third independent panel

**97/100** new inputs were within ±30% of ordinary CPU time on a CPU1-pinned, SMT-disabled Milan VM. The largest miss was a 1.16 ms C++ submission. All 1,500 Cloud Run executions and 700 reference executions returned the expected output. Each estimate and each of the seven reference times are available in the [per-case results](results.json).

| Input | Language | Ordinary GCE median | Signed error |
|---|---|---:|---:|
| Posterizing, size 1 | C++ | 1.160 ms | +36.60% |
| Prime sieve, size 1 | Erlang | 193.152 ms | −32.05% |
| Grid BFS, size 1 | Erlang | 188.225 ms | −30.93% |

The [registered common formula](protocol.md) combined two ranks of adjusted target CPU time with a rank of measured anonymous memory share. It met the interval for 319/319 earlier calibration measurements, with worst absolute error 29.15%. The [pre-enrollment commitment](https://github.com/seo-rii/aonohako/commit/49503411012bfab38b414acccf69fdbe37c3b69c) fixed its coefficients, 20 original artifacts and 100 new input hashes. All 300 inputs across the three prospective panels are distinct. The three panels repeat the algorithms and sizes on new inputs and cloud processes.

On this fleet, the raw worker statistic also passed 97/100, the unmodified SDK v2 passed 88/100 and target-only page adjustment passed 94/100. The candidate failed the all-cases acceptance criterion. All five temporary Cloud Run services and revisions, the reference VM and its disk returned 404 after deletion. [Cloud Run receipts](evidence/cloud/) · [GCE receipts](evidence/gce/)

Run these commands from this directory in a full checkout. The scorer checks matching artifacts, stdin and output, all registered trials, and original server accounting from the HTTP responses. The optional fit uses NumPy and SciPy.

    python3 -B -m unittest test_price
    python3 -B score.py | diff - results.json
    python3 -B calibration.py | diff - calibration.json
    python3 -B calibration.py --refit

To reconstruct the 100 wire requests, use the [Durante input generator](https://github.com/seo-rii/durante/commit/b8892c64caaf84a918211cf0ba713e6fad6b2a2b) and the original archive.

    python3 /path/to/durante/experiments/contest_hundred/corpus.py --seed-namespace durante-global-clock-hundred-confirmation-v3 --export /tmp/corpus100-v3
    python3 ../component-corpus100/packet.py /tmp/corpus100-v3 ../component-corpus100/artifacts.tar.gz /tmp/requests-v3
    cmp request-manifest.json /tmp/requests-v3/manifest.json
