# Common CPU timing on 100 mixed contest inputs

The registered sustained CPU estimate met ±30% of ordinary CPU1-pinned Milan time on **85/100** inputs. The released startup clock met the same target on **87/100**, and the raw second-ranked worker time on **79/100**. The candidate’s median absolute error was 14.87%, its nearest-rank p95 was 81.57%, and its maximum was 133.24%.

Each C++ and Rust program ran at multiple sizes. Java, Erlang, PyPy and Node.js used twelve managed solutions. The panel contains 18 solution families and 100 unique inputs, disjoint from the 412 earlier registered inputs. The held-out data come from a fresh five-worker Cloud Run fleet and a separate ordinary GCE boot. Fingerprints, instance identities, stdout, timing, and cleanup receipts are verified by the replay. [Preregistered methods](protocol.md) · [Case-level results and all reference trials](results.json)

| Runtime | Inputs | Raw within ±30% | Startup within ±30% | Sustained within ±30% | Sustained median / worst absolute error | GCE CPU range (ms) |
|---|---:|---:|---:|---:|---:|---:|
| C++ | 20 | 9 | 13 | 13 | 15.68% / 50.36% | 295.67–2527.79 |
| Rust | 20 | 10 | 14 | 14 | 17.86% / 133.24% | 202.48–1344.04 |
| Java | 15 | 15 | 15 | 15 | 10.56% / 20.39% | 124.10–321.68 |
| Erlang | 15 | 15 | 15 | 13 | 27.20% / 31.58% | 187.66–348.44 |
| PyPy | 15 | 15 | 15 | 15 | 12.40% / 21.62% | 65.40–225.75 |
| JavaScript | 15 | 15 | 15 | 15 | 14.38% / 17.78% | 33.65–100.65 |

28/40 native medians reached 500 ms. On this subset, 21 passed the sustained clock and 21 passed the startup clock.

## Cases outside the registered bound

| Case | GCE median (ms) | Sustained estimate (ms) | Signed error | Startup signed error |
|---|---:|---:|---:|---:|
| native-grid-4 | 274.90 | 641.19 | +133.24% | +150.83% |
| native-grid-1 | 202.48 | 464.41 | +129.36% | +141.36% |
| native-grid-2 | 276.22 | 619.88 | +124.41% | +169.24% |
| native-grid-5 | 213.70 | 446.85 | +109.10% | +113.97% |
| native-grid-3 | 211.74 | 411.59 | +94.39% | +99.39% |
| native-grid-6 | 280.80 | 509.84 | +81.57% | +94.76% |
| native-coins-5 | 1314.33 | 652.44 | -50.36% | -56.56% |
| native-coins-7 | 1722.87 | 887.56 | -48.48% | -55.68% |
| native-coins-4 | 2527.79 | 1303.01 | -48.45% | -55.90% |
| native-coins-6 | 2491.62 | 1294.55 | -48.04% | -55.84% |
| native-coins-2 | 2460.32 | 1279.45 | -48.00% | -55.63% |
| native-coins-3 | 1207.81 | 629.21 | -47.91% | -55.10% |
| native-coins-1 | 1114.62 | 615.66 | -44.77% | -52.09% |
| bfs-grid-4 | 269.78 | 184.58 | -31.58% | -25.67% |
| bfs-grid-1 | 188.91 | 131.31 | -30.49% | -26.38% |

## Wall time

The first SDK decision took 84.58 s including boot calibration. Among the 99 cached inputs, median caller time was 9.75 s and the median ordinary HTTP exchange per input was 1.66 s. The median of paired whole-SDK/ordinary-exchange ratios was 7.95× (p95 14.03×). Requests used three executions on each of five workers. These are ordinary worker measurements. [Latency receipts](latency.json)

## Frozen SDK and reference checks

All 1,500 ordinary Cloud executions and all 700 CPU1-pinned GCE executions produced the registered output. The new SDK, replayed over the original HTTP bodies at commit `50fe6be518af86d84526f3a52a8538d0c712e306`, reproduced every independent fractional estimate. It returned 299 Accepted and 246 Time Limit Exceeded verdicts at 545 distinct case/limit pairs. Each price comparison used the unchanged external watchdog. The 99 cached calls in the wall-time figures were the original live startup SDK calls. [Public SDK receipt replay](sdk_results.json) · [Second fleet using the actual new SDK online](https://github.com/seo-rii/aonohako/pull/322)

Fourteen of the candidate's fifteen median misses stayed outside ±30% over the entire fastest-to-slowest interval of the seven pinned runs. All thirteen startup-clock misses also stayed outside that interval. For 82 sustained-clock cases the estimate was in range of every one of the seven references. [Per-input reference sensitivity](reference_range.json)

The candidate passed 531/531 on the development data. On the fresh cohort, using only the first two executions per worker would have passed 84/100 with 1,000 of the 1,500 actual receipts; using only the first would have passed 84/100 with 500. The three-execution result was 85/100. The reduced schedules were offline projections, so these counts measure executions and accuracy only. [Development data backfill](development.json) · [Launch count comparisons](reduced_results.json)

## What can be estimated from these workers

The fresh fleet had four Intel workers reporting 3.10 GHz and one Intel Xeon Platinum 8481C. The long-native pilot also contained two AMD hosts. On these 40 mixed native inputs, even an optimally chosen nonnegative linear combination of the five ordinary worker CPU times has maximum error at least **47.50%**. Separating user and system CPU and allowing up to ten independent coefficients still gives a two-input lower bound of **35.84%**. These bounds allow the coefficients to be chosen after seeing all the labels. [Rational certificates and worker identities](bound_results.json)

The coin DP case `native-coins-1` took 1,114.616 ms on Milan; `native-grid-4` took 274.904 ms. On Cloud Run, the coin case had a smaller value in every one of the nine measured coordinates: input and output bytes, second-ranked calibrated user and system time, minor faults, maximum RSS, sampled anonymous RSS, raw CPU and the startup estimate. A price nondecreasing in all nine must put the coin case at or below the grid case. The ordinary time ratio therefore forces at least **60.43%** error on one of them. This claim is limited to those coordinates and the specified monotonicity. It motivates measuring execution characteristics such as instruction and memory-operand counts. [Exact comparison](dominance_results.json)

## Reproduction

The input archive and both formulas were registered at commit `dbd5b8f0e1257abb9001997b9ba07680fbe50d49`. Run the following in this directory with standard Python assertions enabled.

    python3 -B replay.py | cmp - results.json

To reproduce the supplemental checks run the following in the same directory. The SDK replay uses a checkout of candidate commit `50fe6be518af86d84526f3a52a8538d0c712e306`. Rebuild the original ordinary requests with `packet.py` using the [Durante generator](https://github.com/seo-rii/durante/tree/e2ac7af9ace09ed693d98161fd81e8ae98dadd4b/experiments/contest_long_native) and the included artifact archive.

    python3 -B development.py | cmp - development.json
    python3 -B reference_range.py | cmp - reference_range.json
    python3 -B reduced_runs.py | cmp - reduced_results.json
    python3 -B bound.py | cmp - bound_results.json
    python3 -B dominance.py /path/to/requests | cmp - dominance_results.json
    python3 -B sdk_replay.py . /path/to/requests --sdk-root /path/to/candidate --pinned-results results.json | cmp - sdk_results.json
