# Transfer of fixed Cloud Run clock controls

Four product cohorts supply 480 groups of three waited-child observations on
20 distinct Cloud Run workers. The same 24 fixed probes, six each for the JVM,
Erlang, PyPy and Node, use a fixed pinned GCE reference. This diagnostic uses
only the registered boot receipts from the [product](../component-live-clock),
[parallel](../component-parallel-live) and [repeat](../component-repeat-live)
studies.

The comparison evaluates three common formulas. Split CPU calibrates user and
kernel time separately with the median of the fixed ratios. Pooled CPU uses
one median ratio on their combined time. The equal blend averages the two
per-observation estimates before aggregating. For each formula take each
worker's median and then the second-smallest of five. The scored quantities
are the standardized boot CPU observations. The formulas apply uniformly to
every worker's controls, with no page debit in this analysis.

## Results

The holdout test fits on the other 18 controls and predicts all six controls
of the omitted runtime. Repeat for each runtime in each cohort. The 96 final
rank-two comparisons share controls and hosts within cohorts.

| Common formula | All controls fitted, misses beyond ±30% | Entire runtime held out, misses beyond ±30% | Holdout median absolute error | Holdout worst error |
| --- | ---: | ---: | ---: | ---: |
| Split CPU | 1/96 | 6/96 | 10.53% | 35.79% |
| Pooled CPU | 0/96 | 1/96 | 6.30% | 30.15% |
| Equal blend | 0/96 | 4/96 | 7.75% | 32.80% |

In the second repeat cohort, the median signed JVM holdout residual was
+16.54% for split CPU, +5.08% for pooled CPU, and +11.72% for the equal blend.
The first repeat cohort measured +5.21%, −4.87%, and −0.05%, respectively.
Kernel CPU spread within each boot triplet was 60.40% at the median in the
second cohort and 51.81% in the first. JVM-specific spread was similar across
the two. The control transfer results favor pooling for a prospective
comparison on native submissions. Ordinary CPU qualification remains open
and needs the separate product-path data and predeclared page treatment.

The replay runs offline against the captured boot receipts. It emits the exact
per-probe observations and aggregate residuals. The pinned total medians come
from the SDK export identified in the script. `--standard-reference` also
checks that export directly when it is available locally.

```sh
python3 -B replay.py | diff - <(gzip -dc results.json.gz)
```
