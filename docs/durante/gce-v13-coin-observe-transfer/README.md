# Two optional counters on ordinary public coin submissions

All 144 ordinary `/execute` requests returned a native AC and the registered answer. On the observation arm, all 72 secondary executions returned complete v1 latency-bound and memory-operand-byte reports from the sealed v13 worker. A model frozen on 34 earlier native measurements estimated 10 of 12 input/solver pairs within ±20% on the first boot and 9 of 12 on the second. Applying the existing public prices to the same complete reports landed within ±20% on 0 of 12 on each boot. [Preregistration](https://github.com/seo-rii/aonohako/commit/2db5177c7d6ac80f1ed469dcaabcfbd356c87623) · [Full per-case results](results.json)

| Model | First boot within ±20% | Second boot within ±20% | Median absolute error | Worst absolute error |
| --- | ---: | ---: | --- | --- |
| Frozen cycles and bytes | 10/12 | 9/12 | 11.57%, 14.51% | 37.18%, 36.93% |
| Public instruction and REP prices | 0/12 | 0/12 | 178.46%, 175.95% | 513.83%, 513.02% |

Each cell contributes one ratio of medians. Its reference is the three native-only HTTP requests on a separate public service. Three further native executions supplied primary verdicts in the observation arm of that cell. Each was followed by a measured replay, and the controller verified the replayed output against the native output. Both native reference series are archived. The two boots repeat the same inputs, solvers and model. [Request, runtime and executable hashes](registration.json) · [Native reference and observation samples](results.json)

The hardest case for the frozen model was binary-bundle knapsack on the modular inventory. It predicted **25.242 ms** against native medians of **40.179 and 40.024 ms**. On the mixed inventory it predicted **55.047 ms** against **44.563 and 44.622 ms**. Both inputs have the same target and six denominations. For the breadth-first solver, whose executable was absent from the 34 training cells, all four inputs were within ±20% on both guests. Its largest absolute errors were 13.16% and 16.00%. The residue solver landed within tolerance on four and three inputs. On the second boot its modular forecast was 1.357 ms against 1.129 ms native, a 20.20% error. [Per-solver results](results.json) · [Sealed solvers and reference inputs](https://github.com/seo-rii/durante/tree/be413393052d9f3f3210ce106e7647c68789ce01/experiments/contest_coin_transfer)

The candidate equation in nanoseconds is `1312572.9702073713 + 0.11420801453290937 × (cycles_x16 / 16) + 0.058124731279891394 × bytes`. It was fitted before these public requests. As a post-measurement comparison, the public forecasts differed from the standalone execution's corresponding frozen forecast by at most 0.122% across both boots. The public native CPU medians spanned 0.838× to 1.070× the respective standalone references. Public CPU here comes from aonohako's native accounting. The standalone references cover the launched process from start to exit. [Standalone data](https://github.com/seo-rii/durante/blob/3cc6c520615cdc65e7f8f0653f3d30663e3d17c5/experiments/contest_coin_transfer/results.json) · [Frozen coefficients and pricing policy](protocol.json)

## Estimate from a single response

Save the JSON body returned by an ordinary `/execute` request with a complete v1 observation. From this directory, supply a file or pipe the same bytes on stdin.

```sh
python3 -B replay_observe.py --estimate-response response.json
python3 -B replay_observe.py --estimate-response - < response.json
```

The command prints `authority: "diagnostic_only"`, the frozen model’s Durante reference commit and two estimates in `forecast_ns`. The `shared` value applies the 34-cell cycles-and-bytes model including its intercept. The integer `public_prices` value rounds the public instruction-and-REP price up to the next whole nanosecond. The native CPU and verdict remain authoritative.

The response must carry matching output evidence, the registered C/C++ v13 installation and x86-64-v2 profile, an uninterrupted single-process report and both optional counters. The command also accepts native wrong answers and CPU timeouts with verified replay output. A CPU-timeout forecast covers the completed secondary execution. A missing observation or incompatible report produces an error and no estimate. No registered input, executable or historical timing sample is required. The ±20% results above apply to the twelve measured coin input/solver pairs on AMD Milan. Accuracy for a different program or host requires independent native measurements. The counters are application-mutable.

### Restrict a forecast to the shared calibration range

Use the optional switch to price a receipt only when its counter pair is inside or on the boundary of the shared model's training range. The command accepts a file or stdin.

```sh
python3 -B replay_observe.py --estimate-response response.json --require-shared-interpolation
```

The range is the convex hull of the 34 training medians in two dimensions, latency-bound cycles × 16 and nominal operand bytes. The check uses exact integer arithmetic. When a pair lies outside, the command exits with status 2, prints both counters to stderr, and produces no JSON. The default command still prices all compatible complete receipts. This filter concerns the shared fit. The public instruction-and-REP prices use a different calibration.

Across the two public panels, the filter identifies the modular bundle forecasts that underestimated native CPU by 32–38%. It also identifies some accurate BFS estimates. An inside result describes the counter values represented in training. Accuracy on a particular submission still needs an independent native reference. On the first panel, the shared estimate was within ±20% on 9/10 and 8/10 inside cells across the two boots. On the second panel the counts were 13/14 and 13/14. [Second public panel](../gce-v13-coin-loop-observe/README.md)

Verify the polygon from the original [Durante training datasets](https://github.com/seo-rii/durante/tree/be413393052d9f3f3210ce106e7647c68789ce01/experiments) with a local checkout. Both result files must match the training SHA-256 digests in `protocol.json`.

```sh
python3 -B calibration_support.py /path/to/durante
```

## Cost and scope

| 36 requests per arm per boot | Native-only caller time | Native plus observed replay | Ratio |
| --- | ---: | ---: | ---: |
| First boot | 4.210 s | 52.352 s | 12.43× |
| Second boot | 4.161 s | 52.257 s | 12.56× |

The ratio includes the secondary execution and its measurement overhead. Both services used the same corrected public controller SHA-256 `83ee9092c24a29ac73dc3b934e6bffd52e79a82a5e1153f833505ed6b7569437` and worker image `sha256:5ebf65c242036f85ea8873926aa9e8721fa22cd8d0d3394dd32309e09354a3d2`. Automatic judging was off on both services. Diagnostic observation and both optional counters were enabled on the observation service and its private worker. The 1,000 ms nominal CPU deadline, 60 s nominal wall deadline and output comparisons applied to the native primary. The separate replay had a 120 s CPU and 170 s wall limit. Its report identified the counters as application-mutable, with diagnostic authority and `trusted_verdict_eligible=false`. These results measure estimation error on the registered executions. Ordinary deployments default to native judging. [Operator guide](../../durante-judging.md) · [Configured requests and roles](observe_panel.py)

The guest rotated arm order across repetitions and reversed the schedule on the second boot. Both private Compute Engine guests used CPU 1 on AMD Milan with SMT disabled. Replay checks each request digest, native verdict and output, the matching secondary report and installation identity, and the native/secondary launch order in the CPU trace. Each instance and its auto-deleted boot disk returned 404 after deletion. Both temporary SSH keys were removed. [First boot HTTP responses and traces](evidence/primary.tar.gz) · [Second boot](evidence/repeat.tar.gz) · [Cloud receipts](evidence/infrastructure.json)

## Reproduce

Run the following from this directory. The optional payload check also reconstructs each serialized request body from its static executable. Use a fresh output path for the rebuild.

```sh
python3 -B -m unittest test_observe
python3 -B replay_observe.py --verify
python3 -B prepare_observe.py /path/to/registered-paths39.tar.gz /tmp/registered-coin-observations.tar.gz
python3 -B replay_observe.py --verify --payload /tmp/registered-coin-observations.tar.gz
python3 -B replay_observe.py --standalone-results /path/to/contest_coin_transfer/results.json
```
