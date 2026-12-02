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
