# Fixed calibration on actual ordinary submissions

The pooled scale from the [fixed control study](../component-control-transfer)
transferred better on held-out boot probes. This retrospective comparison tests
whether that advantage extends to unchanged, compiled submissions measured
against ordinary CPU on pinned Compute Engine.

The original [product cohort](../component-live-clock) contributes 32 cases.
The two [repeat-count cohorts](../component-repeat-live) contribute 12 each.
JVM, Erlang, PyPy and Node appear in every cohort. All 56 decisions use the
same seven ordinary GCE runs per distinct artifact. Each candidate scores the
first three observations on each worker and takes the second-lowest worker
median. The separate serial/parallel comparison mixes execution modes and is
excluded from these cohorts.

Each candidate uses only boot probes to determine its per-worker scale. Split
CPU prices user and kernel CPU separately. Pooled CPU applies one scale to
both, and the equal blend averages their respective scale pairs. Each
candidate caps the same fixed first-touch deduction at its scaled kernel CPU.
The reference and all case outcomes predate this analysis.

| Common clock | Product | Repeat A | Repeat B | Within ±30% total | Median absolute error | Worst absolute error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Split CPU | 32/32 | 12/12 | 10/12 | 54/56 | 13.84% | 39.16% |
| Pooled CPU | 30/32 | 12/12 | 10/12 | 52/56 | 14.98% | 42.02% |
| Equal blend | 30/32 | 12/12 | 10/12 | 52/56 | 14.22% | 40.59% |

Both alternatives made the repeat cohort B's two JVM misses worse. JVM KMP
measured +39.16%, +42.02%, and +40.59%. JVM IOI Dreaming measured +33.70%,
+37.37%, and +35.54%, respectively. Boot-probe transfer therefore ranks the
three formulas differently from ordinary submitted-program transfer in these
recorded data. Preserve split CPU for experimental use and require future
comparisons on ordinary submitted artifacts when evaluating common-clock
qualification.

Run offline from this directory. The replay verifies the registration,
boot receipts, matched output digests, CPU accounting and pinned GCE results,
then scores all three candidates with exact fractional arithmetic.

```sh
python3 -B replay.py | diff - results.json
```
