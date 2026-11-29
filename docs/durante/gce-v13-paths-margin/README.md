# Corrected live shortest-path clock bounds

The corrected clock deferred **all 12 trials** at the two deadlines where the earlier clock issued consistently wrong direct verdicts. On a new graph both fresh Milan guests directly judged **57/120 bounded runs** with zero incorrect direct decisions. Each guest had 27 direct accepts and 30 in-flight direct timeouts. The conditional path consumed **6.43–6.44× ordinary native target CPU**. The study met its registered criterion. [Results and per-deadline probes](results.json)

| Panel on each guest | Direct / bounded | Direct errors, primary / repeat | Fallback vs independent native disagreements, primary / repeat | Total charged CPU / native, primary / repeat |
| --- | ---: | ---: | ---: | ---: |
| New graph, all four solvers | 57/120 | 0 / 0 | 7 / 3 | 6.44× / 6.43× |
| Two earlier graphs, all four solvers | 30/72 | 0 / 0 | 6 / 3 | 6.75× / 6.74× |
| Same earlier graphs, only the two solvers in the targeted follow-up | 9/36 | 0 / 0 | 6 / 3 | 6.26× / 6.22× |

The last row is a subset of the preceding row. In the earlier study on the same 36 trials per boot, each guest issued 30 direct decisions, of which 11 and 9 disagreed with native. Its conditional paths consumed 5.25× and 5.20× native target CPU. Widening the interval reduced direct coverage on this boundary-heavy set from 83.3% to 25.0% and increased conditional execution cost. The trials across studies used separate fresh guests.

The smaller graph's block2048 submission deferred at 25 ms in all six executions. The independent native controls gave five accepts and one timeout, and two of the six native fallbacks disagreed with their paired controls. The larger graph's ordered-set submission deferred at 39 ms six times. Every control and fallback there reported TLE. Across the 64 distinct bounded cells, seven had both native results in their six repetitions, and all 42 of those executions deferred. The 240 prospective bounded trials come from one new graph and four previously known solver binaries.

## Frozen experiment

The earlier public graph panel used 0.0966972 ns/work for in-flight timeouts and 0.333187 ns/work for direct acceptance. Its 25 ms small-graph block2048 timeout and 39 ms large-graph ordered-set acceptance each disagreed with native in all six executions of the targeted follow-up. A cutoff between the minimum and maximum native CPU for the same program and data can also change the native outcome between repetitions. [Earlier panel](../gce-v13-paths-live/README.md) · [Targeted follow-up](../gce-v13-paths-cutoffs/README.md)

The corrected prices derive from the earlier prices and only the two earlier panel boots' ample executions. For each of the eight graph/solver pairs there are six complete native CPU observations and six complete work counts. We combined every same-pair native CPU and work count to extend the price extrema, divided the resulting lower price by the largest within-pair native time ratio, and multiplied the upper price by the same ratio. The worst observed spread was 7440/6391 (1.1641×). After rounding outward the lower price was **0.075383 ns/work** and the upper price **0.444139 ns/work**. This single empirical margin applies to all four solvers and every deadline.

The lower price runs inside Durante and can issue a timeout. On completion the caller directly accepts a correct eligible output only if the complete work multiplied by the upper price fits the deadline. Otherwise it starts a separate ordinary native execution. The public control is always another independent native submission. Measured CPU includes the instrumented target and every required fallback. This study reports target CPU costs. Complete caller latency was measured separately for minimum coins. [Coin caller measurements](../gce-v13-coin-caller/README.md)

Registration `5b0b98b8f8684e766dd0be028accbd723260f476` fixed two historical graphs at the two suspect deadlines and their immediate neighbors. It also fixed a new graph of 24,223 vertices, 218,021 extra edges in addition to the directed cycle (242,244 edges total), maximum edge weight 63 and seed 868487. Its reference output is 1,432,546. All four immutable solver binaries agreed with the independent graph oracle for all three inputs. The new graph had ten bounded deadlines of 13, 28, 29, 30, 31, 35, 36, 37, 61 and 121 ms. Four limits use the original per-vertex reference, and the remaining six surround the interpolation of the earlier ample CPU medians for the two affected solvers.

On each new SMT-disabled Milan boot the actual public `/execute` ran 120 new-graph bounded trials, 72 old-graph bounded trials and 36 ample controls on CPU 1. The registered criterion required both earlier errors to defer, zero incorrect direct decisions, zero direct decisions on native-mixed cells even when the boots were pooled, and at least 25% direct coverage with both a direct acceptance and a genuine in-flight timeout on the new graph. [Protocol](protocol.json) · [Frozen plan](plan.json)

## Reproduction

Use the preceding graph study's registered guest archive for exact HTTP body validation. The replay can also verify the published receipts and model bindings directly from the repository.

```sh
python3 -B -m unittest
python3 -B verify_margin.py --verify
python3 -B margin.py /path/to/paths-live-overlay.tar.gz /tmp/paths-margin.tar.gz
python3 -B verify_margin.py --verify --payload /tmp/paths-margin.tar.gz
```
