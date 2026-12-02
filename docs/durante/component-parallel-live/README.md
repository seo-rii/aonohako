# Parallel worker timing through Cloud Run

Compare the opt-in parallel execution path with the validated serial SDK on the same five temporary worker processes. Each configuration executes every submission three times on each worker and computes the same two component scales and second-of-five aggregate. Both configurations bind the same original compiled bytes and outputs used by the 32-case product study. [SDK path](https://github.com/seo-rii/aonohako/pull/292) · [Original pinned and Cloud receipts](https://github.com/seo-rii/aonohako/pull/291)

Two registered workloads run in each of JVM, Erlang/OTP, PyPy and Node. The order is fixed before provisioning, with one serial-first and one parallel-first pair per runtime. Boot profiles are cached before the timer starts. Record elapsed SDK wall time for each complete decision, including worker discovery and native HTTP requests. Preserve each exact CPU estimate and compare both modes with the original seven pinned ordinary medians for those artifacts. The ±30% threshold applies to all eight cases in each mode.

Use five new enrolled private Cloud Run services. Each service runs one process at a time. Parallel SDK operation overlaps independent services while preserving the order of three runs on each one. The objective is to measure request latency under that configuration and retain complete CPU and output evidence. After collection independently verify deletion of the five services and five revisions.

## Results

The eight pairs comprise 240 actual worker executions and 430 HTTP records.
Every execution produced the expected output and all sixteen SDK decisions were
Accepted at the registered 6-second CPU limit. No worker was replaced.

| Measure | Serial | Parallel |
| --- | ---: | ---: |
| Warm SDK wall time, median | 9.90 s | 3.14 s |
| Warm SDK wall time, all eight | 118.08 s | 33.33 s |
| Cases within ±30% of pinned ordinary CPU | 8/8 | 7/8 |
| Largest absolute error | 28.04% | 31.46% |

The median of the eight paired wall-time ratios was 3.17×, with a range of
2.81–4.06×. The only miss was JVM IOI Dreaming with many trees. Its original
seven-run pinned GCE median was 166.246 ms. The paired Cloud Run estimates were
212.866 ms (+28.04%) in serial mode and 218.554 ms (+31.46%) in parallel mode.
The 32-case serial study independently measured +29.10% on this case. The
parallel accuracy result does not meet the registered acceptance criterion.
The SDK mode remains opt-in.

The seven pinned repeats span 163.755–177.311 ms. Against the registered
median the parallel estimate is 2.434 ms over the upper tolerance bound.
The worker contributing the second-smallest median changed between modes.
One worker's calibrated median rose by 43.717 ms, mainly in user CPU, while
the parallel-selected worker's median fell by 18.675 ms. This pair estimates
the effect of the execution-mode change on wall time. It cannot identify its
contribution to the CPU difference from per-run or per-worker variation.

Both clocks used the same 24 calibration controls and page-touch price. The
setup warms the serial mode first, so its 46.71-second warm-up includes creating
the worker-side calibration cache and the parallel mode's 1.15-second warm-up
reads the cached results. Warm-up values do not measure relative cold-start
performance. This batch covers one warmed group of five workers, eight cases
and one complete SDK decision per case and mode. It directly tests request
latency and the registered accuracy threshold for that cohort.

## Evidence replay

Run from this directory with Python 3.10 or newer. The sibling
`component-live-clock` directory comes from the preceding study. No service
credentials are needed. The two replay paths independently compute the
reported estimate and accuracy for each decision. `replay.py` also verifies
the raw probe observations, scorer, ordinary reference, output digests, exact
rational CPU estimates and independent HTTP 404 cleanup for all five services
and all five revisions.

```sh
python3 -B -m unittest discover
python3 -B replay.py | diff - evidence/paired-results.json
python3 -B compare.py --native ../component-live-clock/evidence/gce/audit.json \
  evidence/paired-decisions.json | diff - results.json
```

The exact registration was published before commissioning at
[`d6fbaab`](https://github.com/seo-rii/aonohako/commit/d6fbaabcc6249d1af3b32a4fb6cca9dd69a287c0).
