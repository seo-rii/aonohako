# A common startup-adjusted clock on 100 new contest inputs

**100/100** preregistered inputs were within ±30% of the median of seven ordinary CPU1-pinned Milan executions. The median absolute error was **8.28%**. The largest error was **+29.57%** on Rust convolution-1, whose GCE median was 1.325 ms. All 1,500 ordinary Cloud Run executions and all 700 pinned GCE executions returned the expected stdout. [Per-input estimates, signed errors and all seven reference samples](results.json) · [Commitment before enrollment](https://github.com/seo-rii/aonohako/commit/62d7928c3aeff30a8baf00062472f68526f6678a)

| Runtime | Within ±30% | Median absolute error | Maximum absolute error |
|---|---:|---:|---:|
| C++ | 25/25 | 4.27% | 18.06% |
| Rust | 15/15 | 10.42% | 29.57% |
| Java 21 | 15/15 | 10.33% | 14.25% |
| Erlang | 15/15 | 18.71% | 20.89% |
| PyPy | 15/15 | 7.90% | 13.48% |
| Node.js | 15/15 | 6.25% | 17.05% |

On the same receipts, the second-smallest raw Cloud CPU median passed 62/100 with maximum absolute error 53.77%. The previous component-target-v2 SDK price passed 81/100 with maximum absolute error 51.23%. The startup price had a 95th percentile absolute error of 19.97%.

Each estimate uses 15 ordinary Cloud Run launches across five fresh workers. The same price and coefficients apply to all 20 programs. The worker's two short generic benchmark timings and their ordinary reference times measure the startup contribution for a managed runtime. Native executables use the shared CPU and observed memory terms. The evaluator uses the submission language to select its startup probes. The paired target's GCE timings are read only during evaluation. [Registered formula](protocol.md) · [Exact pricing implementation](price.py)

The fourth seed supplied 100 unseen inputs to the same 20 algorithms, including seven IOI or ICPC World Finals problems. All 400 input hashes across the four studies are distinct and the 20 program artifacts are identical. There are 319 earlier fit comparisons, 100 separate third-fleet comparisons that informed the startup investigation, and 100 prospective fourth-fleet comparisons. The startup price was in band on all 519. The third and fourth fleet maxima were 26.84% and 29.57%, respectively. [Earlier cohort replay and independent third comparison](calibration.json) · [Original corpus and artifacts](../component-corpus100/)

The fourth GCE medians spanned **1.156–345.630 ms**. Its 40 native C++ and Rust medians spanned **1.156–17.759 ms**. The registered reference is each case's median. In a separate sensitivity check, 98/100 estimates were within ±30% of **every** individual GCE repetition. These measurements cover completed ordinary CPU times and the six listed runtime profiles. Durante v13's instrumented execution and overhead are measured [separately](../instrumentation-hundred/).

Both providers independently confirmed the deletion of all five new services and revisions, the reference VM and its boot disk. The journals are stored with lossless XZ compression. Hashes of the uncompressed records and the collector's original gzip streams are provided. [Cloud Run receipts](evidence/cloud/) · [GCE receipts](evidence/gce/) · [Encoding digests](evidence/journal-encodings.json)

## Reproduction

Run from this directory in a full checkout with Python 3.10 or newer. The optional refit uses SciPy and NumPy.

    python3 -B -m unittest test_price
    python3 -B score.py | diff - results.json
    python3 -B calibration.py | diff - calibration.json
    python3 -B calibration.py --refit

Use the [Durante generator](https://github.com/seo-rii/durante/commit/b8892c64caaf84a918211cf0ba713e6fad6b2a2b) to regenerate the wire requests.

    python3 /path/to/durante/experiments/contest_hundred/corpus.py --seed-namespace durante-global-clock-hundred-startup-v4 --export /tmp/corpus100-v4
    python3 ../component-corpus100/packet.py /tmp/corpus100-v4 ../component-corpus100/artifacts.tar.gz /tmp/requests-v4
    cmp request-manifest.json /tmp/requests-v4/manifest.json
