# Fixed AMD EPYC 9B14 clock on two managed algorithms

**The registered 24/24 gate failed.** One fresh 9B14 worker produced 21/24 estimates within ±30% of the previously recorded, CPU-pinned GCE reference. All 72 fresh executions returned the exact registered output. All estimates were below their GCE medians. The median absolute error was 15.75%. [Per-case signed errors and exact medians](results.json) · [Cloud Run timing and admission records](evidence/)

| Runtime | Within ±30% | Lowest error | Highest error |
| --- | ---: | ---: | ---: |
| JVM | 6/6 | −17.68% | −4.11% |
| Erlang/OTP | 3/6 | −32.08% | −23.96% |
| PyPy | 6/6 | −9.06% | −0.77% |
| Node.js | 6/6 | −23.60% | −5.79% |

The three OTP misses were short Euler trails (−32.0759%), medium Euler trails (−30.0235%), and short subset sum (−30.4189%). The shortest Euler input used 157.042 ms raw Cloud Run CPU against 178.672 ms on GCE. The registered scale estimated 121.36 ms. The worker fails the prospective maximum error target for general judging. No runtime or input received a separate factor.

The first three placements reported Intel Xeon @ 2.20 GHz. The second batch reported the same Intel label, AMD EPYC 9B14, and Intel Xeon Platinum 8481C. Slot 4 was the first and only match. Separate API reads confirmed deletion of all six services and revisions. The earlier GCE journal supplied all 168 reference observations. The trial allocated no new GCE instance. [Deletion checks](evidence/independent-deletion.json) · [Freeze published before enrollment](https://github.com/seo-rii/aonohako/commit/ad41b0a60fd30c0eac6ca596e5b0131ed9fa483e)

Run `python3 -B score.py` to reproduce the outcome, reference, actual stdout, and enrollment and deletion checks. Run `python3 -B -m unittest test_score` for admission boundary cases.

## Registration before a new placement

Use one scale of **7360513367 / 9524527494** (0.7727956449) for every problem and runtime on a worker reporting exactly `AMD EPYC 9B14`. The factor uses the original set of 20 C++, CPython and PyPy inputs and their pinned GCE measurements. For each input take the median of the two three-run batch medians from each of the three historical 9B14 workers combined as six observations. Divide its seven-run GCE median by that value. The median of the 20 exact ratios is the factor. Both batch starts, the per-case vote and the median follow the earlier common-clock study. [Calibration method](../cloud-run-managed-clock/transfer.md) · [Historical CPU observations](../cloud-run-balanced-clock/evidence/)

On later historical workers this scale placed 348/348 registered holdout measurements (120 distinct cases, eight workers) within ±30%. Including all 24 reusable probes gives 539/540 comparisons across 144 distinct cases. On one service the short BEAM walk ran in 155.862 ms against 173.928 ms on GCE, yielding −30.75% after scaling. Cohorts are screened retrospectively. The candidate failed the historical all-case gate. The new placement tests it without changing the factor. [Historical replay](history.py) · [All historical misses](history.json)

| Earlier cohort | Workers | Registered holdouts within ±30% | All cases within ±30% |
| --- | ---: | ---: | ---: |
| Affinity clock | 2 | 72/72 | 119/120 |
| Global probes | 1 | 36/36 | 60/60 |
| Probe fleets | 4 | 192/192 | 288/288 |
| Fresh order (repeated inputs) | 1 | 48/48 | 72/72 |

Enroll new private one-vCPU Gen2 Cloud Run services in Seoul in consecutive batches of three, capped at twelve. Use the first instance in slot order matching the exact CPU label. Stop after its batch. If no slot matches, report an unavailable worker and zero observations. Run each of the 24 targets three times on that one worker pinned to its lowest available logical CPU. The previously measured GCE CPU 1 with SMT disabled supplies its archived seven-run reference. Both use the identical guest, OCI image, VM runtimes, submission payload, input, oracle output, and deterministic per-environment schedule. The payload and the GCE journal are fixed by hash. Remove all created services and revisions and independently verify each deletion. [Registration](registration.json) · [Immutable guest, panel and reference](https://github.com/seo-rii/aonohako/tree/2d95e28344a60a6d1463e92135cda09a73c97f05/docs/durante/new-algorithm-milan)

For subset sum and Euler trails, score all three sizes on JVM, Erlang/OTP, PyPy and Node.js. Multiply the median of three child CPU times by the exact scale and compare with the pinned GCE median. This panel passes only if all 24 targets have exact stdout in every run and all absolute relative errors are at most 30%, inclusive. Report signed error, both medians, every miss, and per-runtime coverage. The inputs and reference were previously used for a different hardware cohort. Only this worker and its measurements are fresh. The registration makes no change to judge eligibility or default timing.

From this directory, `python3 -B history.py` replays the first three historical cohorts. For the fourth, run `python3 -B history.py --fresh ../cloud-run-fresh-order` and compare the result with `history.json`. The fresh-order journal is also available at its study PR. [Fresh-order evidence](https://github.com/seo-rii/aonohako/pull/260)
