# Cloud Run repeat count and clock accuracy

The previous paired trial found a 3.17× median SDK speedup with parallel
workers. Parallel execution matched ordinary CPU within ±30% for seven of
eight cases. JVM IOI Dreaming with many trees exceeded the bound by 2.434 ms.
Its selected worker changed between execution modes. This study tests whether
additional timing observations improve the frozen common-clock rule across
fresh parallel fleets.

## Registered comparison

Each of two fresh cohorts uses five separate private, single-instance Cloud Run
services. Each worker starts a fresh target process for every launch. Each case
is a compiled artifact from the preceding product study, and its exact bytes,
inputs and expected output stay fixed. The four runtimes each run Fenwick,
KMP and IOI Dreaming with many trees. Each case's reference is the same median
of seven pinned ordinary sandbox executions on Compute Engine.

Warm the exact parallel SDK and keep its calibration profile fixed. Record three
consecutive stock SDK decisions per case in the registered order. Each block
contains three executions on each worker. The first 3, 5 and 7 observations per
worker form nested candidates. Each candidate takes the per-worker median and
then the second-smallest of the five. Reference controls, the user and system
scales formula, the memory debit, and the CPU and wall watchdogs stay fixed.
Measure output parity and bind all blocks to the same five worker processes.
No worker is replaced within a cohort.

A candidate qualifies if all 24 cases across the two cohorts are within ±30%
of the original ordinary CPU reference. Choose the smallest qualifying count.
The final two repetitions per worker are captured as a check and excluded from
qualification. The 3/5/7 candidates use 15/25/35 target launches. The measured
stock block elapsed times describe current SDK cost. Candidates of 5 and 7
require implementation and direct end-to-end timing before any default changes.
If no count qualifies, preserve the current opt-in policy and report all misses.
Finish each cohort with independent deletion verification for every service and
revision before starting the next one.

## Results

Both cohorts completed 36 stock SDK decisions each, for 1,080 target
executions and 1,830 HTTP receipts. The verifier confirmed every output and
recomputed all 72 exact stock estimates. Independent queries received HTTP 404
for all ten temporary services and their ten revisions.

| Observations per worker | Cohort A | Cohort B | Median absolute error | Worst absolute error |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 12/12 | 10/12 | 14.55% | 39.16% |
| 5 | 12/12 | 10/12 | 14.89% | 39.50% |
| 7 | 12/12 | 10/12 | 14.77% | 35.20% |

No repeat count met the registered 24/24 requirement. Both misses occurred
in cohort B at all three counts. JVM KMP measured +39.16%, +36.81%, and
+35.20%. JVM IOI Dreaming measured +33.70%, +39.50%, and +33.70%. The case
set, rules and native medians were common to both cohorts. Cohort B enrolled
five Intel workers. Cohort A enrolled three AMD and two Intel workers. These
two worker pools alone cannot isolate an effect of CPU family, host placement
or scheduling. The experiment shows that increasing executions with the
existing calibration didn't resolve the observed cross-cohort errors.

The stock three-repeat blocks had a median warm elapsed time of 2.92 s across
both cohorts (range 1.72–8.62 s). The two profile warm-ups took 47.98 and
47.80 s. The nested estimates establish observed error at the five- and
seven-repeat prefixes, while their actual end-to-end SDK latency is unmeasured.
The trial made no change to the judging configuration.

## Reproduce the analysis

First derive `targets.tar.gz` using the preceding
[product study](../component-live-clock/README.md). Run these commands from
this directory with Python 3.10 or newer. Replay verifies the native reference,
worker enrollments, cleanup, probe measurements, output digests and source
identities, then independently checks every exact stock SDK estimate before
scoring the three fixed candidates.

```sh
python3 -B -m unittest discover
python3 -B replay.py --registration registration.json \
  --parent ../component-live-clock \
  --compiled ../component-live-clock/evidence/cloud/artifacts.json \
  --control-reference ../component-live-clock/evidence/cloud/component_reference.json \
  --native-trials ../component-live-clock/evidence/gce/trials.jsonl.gz \
  --native-audit ../component-live-clock/evidence/gce/audit.json \
  --cohort-a evidence/a --cohort-b evidence/b | diff - results.json
```

The exact [registration commit](https://github.com/seo-rii/aonohako/commit/313d2461cb5d1235ade6592bae93b9c170f2b206)
was public before either enrollment. Both cohorts reference it in the captured
receipts. No Cloud or GCE credentials are needed for replay.
