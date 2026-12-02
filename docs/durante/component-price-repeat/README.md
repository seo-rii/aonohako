# A common 39/40 price on a fresh Cloud Run fleet

The experimental SDK clock and its preregistered 39/40 adjustment both placed all eight measurements within ±30% of pinned GCE CPU time. Raw Cloud Run CPU met that threshold on one case. Applying 39/40 moved the JVM KMP error from +8.89% to +6.16% and the Erlang KMP error from −20.75% to −22.73%.

Five fresh private Cloud Run workers each executed every case three times. All 120 outputs matched the archived expected bytes. The workers ran the unchanged SDK’s `component-target-v1` entry point with a 6,000 ms submission limit and a 12,000 ms raw CPU watchdog. The adjusted estimate multiplies its exact duration by 39/40 after the decision returns. The raw comparison uses the second-smallest of five worker medians, each taken over three ordinary CPU measurements. These are three readings of the same 120 executions. [Frozen protocol and eight references](https://github.com/seo-rii/aonohako/commit/5864a12b3c2ace258be0aa6dbced6b2b3fdebd83) · [SDK implementation](https://github.com/seo-rii/aonohako/tree/4280003d35f93d26e79de3004afc741cbc3a4e08/python/aonohako)

| Clock | Within ±30% | Median absolute error | Largest absolute error |
| --- | ---: | ---: | --- |
| Raw CPU | 1/8 | 35.16% | +55.72%, PyPy Dreaming |
| SDK v1 | 8/8 | 8.73% | +23.67%, JVM Dreaming |
| SDK v1 × 39/40 | 8/8 | 8.51% | −22.73%, Erlang KMP |

| Runtime | Algorithm | GCE median (ms) | Raw error | v1 error | v1 × 39/40 error |
| --- | --- | ---: | ---: | ---: | ---: |
| JVM | KMP | 161.281 | +33.98% | +8.89% | +6.16% |
| JVM | Dreaming | 166.246 | +45.76% | +23.67% | +20.58% |
| Erlang/OTP | KMP | 313.509 | +5.30% | -20.75% | -22.73% |
| Erlang/OTP | Dreaming | 710.080 | +35.03% | +6.21% | +3.56% |
| PyPy | KMP | 87.903 | +34.13% | -8.58% | -10.87% |
| PyPy | Dreaming | 203.147 | +55.72% | +3.01% | +0.43% |
| Node.js | KMP | 68.218 | +35.28% | -2.28% | -4.72% |
| Node.js | Dreaming | 302.683 | +45.87% | +17.85% | +14.90% |

The eight programs, inputs, compiled bytes and seven-run GCE reference medians had already been measured. IOI 2013 Dreaming uses its many-trees input in all four runtimes. KMP includes the JVM input that previously missed the target and the Erlang input with a negative error. This repeat tests new Cloud Run placements on familiar workloads. [Original ordinary GCE trial](../component-live-clock/README.md)

The earlier 102 comparisons informed the choice of 39/40. Retrospectively, it places 102/102 within ±30%, with a largest absolute error of 28.33%. On those observations, the current SDK price places 101/102 within range, including the +30.101% JVM KMP miss. Both prices then passed eight out of eight on the new fleet. The repeat supports the adjustment on these placements, while leaving its advantage on unseen problems and future placements open. [Prior feasibility analysis](../component-native-holdout/README.md)

Run `python3 -B score.py | cmp - results.json` from this directory. Replay checks the original compiler artifact and wire digests, all 56 archived GCE reference launches, the five workers’ 24 calibration controls, all 120 measured outputs and the exact SDK fractions. The independent deletion receipts confirm HTTP 404 for every study service and revision. [Receipts](evidence/sha256.json)
