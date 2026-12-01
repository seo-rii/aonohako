# A common CPU clock calibrated by fixed worker probes

A fleet clock used exactly the same calculation for all 36 previously unseen submissions. Its estimate was within 30% of a pinned AMD Milan CPU on **35 of 36** cases. The median absolute error was **10.36%**. It missed the registered maximum-error criterion on the long PyPy union-find submission, at 99.168 ms versus 74.359 ms on GCE (**+33.36%**). All seven GCE controls were between 72.232 and 74.626 ms. Each of the twelve calibrated Cloud Run workers overestimated that case. [Prespecified policy](protocol.md) · [All estimates](results.json)

Each of twelve arbitrary one-vCPU Cloud Run workers ran 24 fixed sorting and dynamic-programming probes. Each CPU-pinned worker received one scale, the median of the ratios between GCE and Cloud Run probe times. The primary rule selected the five workers with the lowest typical multiplicative probe error. A target's time was the median of the five scaled worker medians, three fresh launches per worker. Its calculation requires no problem ID, CPU model or language. This costs 864 one-time probe launches across the twelve enrolled workers and 15 launches per reported submission. Replacing a worker requires new calibration. [Reusable calculator and numeric CLI](clock_model.py)

| Prespecified method | Within ±30% | Median absolute error | Worst signed error |
| --- | ---: | ---: | ---: |
| Five best individual probe fits | 35/36 | 10.36% | +33.36% |
| First five enrolled, independently scaled | 36/36 | 10.10% | +28.80% |
| Best three individual fits | 35/36 | 11.33% | +36.83% |
| All twelve workers | 35/36 | 10.96% | +31.08% |
| Older common multiplier on the selected five | 34/36 | 9.91% | +33.53% |

The first-five comparator passed these 36 inputs. Its transfer to another pool still needs confirmation. The holdouts cover longest increasing subsequence, connected pairs by union-find and weighted shortest paths on a DAG. Each has three sizes and implementations in OpenJDK, Erlang, PyPy and Node. All 2,160 Cloud Run and 420 GCE launches produced their expected answers. The GCE reference used a separate VM, the same binaries and runtime bytes, one pinned logical CPU and local hostname resolution. All twelve services, the reference VM and its boot disk were deleted. [Raw journals and platform receipts](evidence)

Reusing the earlier GCE boot's probe reference also reached 35/36. Its largest error was +35.01% for the same submission. With example limits 5% below and 5% above the fresh GCE time, the primary policy produced 12 and 13 different threshold decisions respectively. These are comparisons on completed CPU timings. [Reference transfer and cutoff sensitivity](transfer-results.json)

Run the following from this directory. The panel builder takes the original managed study's sealed workload and runtime archives plus an OTP 25 launch command. It builds the three new solvers' four implementations and regenerates the registration. The target oracle uses a Fenwick tree, graph traversal and Dijkstra respectively. Local small-case checks also compare the oracle with exhaustive subsequences, transitive reachability and Floyd–Warshall.

```sh
python3 -B -m unittest test_holdout test_clock_model
python3 -B evaluate.py
python3 -B transfer.py
```

## Stopping after a threshold decision

An exact threshold comparison needs between **6 and 15 launches**. At each selected worker, stop once two launches agree on whether the time is within the limit. Stop the fleet when three workers agree. For an odd sample count, a median is within the limit exactly when a majority of observations are within it. Applying this identity twice preserves the full clock's equality convention and every comparison for the same potential observations. It yields a timing decision only. Reporting a numerical time still requires all 15 launches. [Sequential calculator](threshold_vote.py)

An adapter can call `decide(profile, limit_ns, launch)` with the profile returned by `calibrate`. Each `launch(request)` must execute a fresh copy of the same submission and input on the enrolled instance at `request.slot`. Send `request.raw_limit_ms` as the native worker's `limits.time_ms` and set a generous independent wall guard. Validate the worker identity, CPU affinity, ordinary execution settings and response to this exact request before returning `BoundResult(request, result)`. The callback owns this binding, since the worker result body alone does not record the requested CPU budget or instance. Enroll a replacement instance before using it.

The numeric and threshold APIs both take the optional keyword `selection="enrolled"` to use the first five slots in enrollment order with their independent calibrated scales. A five-worker deployment can collect the 24 probes three times on slots 0 through 4, for 360 enrollment launches, using the same pinned reference. `calibrate(reference, workers, selection="enrolled")` accepts either those five slots alone or the original twelve. The default `selection="ranked"` needs all twelve to select five by probe fit. The CLI exposes the same choice at calibration and inference, for example `python3 clock_model.py calibrate probes.json --selection enrolled > profile.json` followed by `python3 clock_model.py estimate profile.json samples.json --selection enrolled`. Use the same frozen profile and selection when comparing a threshold decision with a numerical estimate.

The native CPU guard is the least integer number of milliseconds at least as large as the nominal nanosecond limit divided by the worker's scale. A native CPU timeout casts an over-limit vote only with final `wait_rusage` strictly above that guard and the worker's CPU cutoff reason and source. A normally exited AC or WA compares the exact scaled nanoseconds with the nominal limit, including the gap left by rounding the guard up. WA retains its checker meaning. An ambiguous result raises `TimingUnavailable`, which carries the original response. An infrastructure failure, wall timeout or runtime error cannot vote. The results of a vote concern timing alone.

The replay below uses the fresh study's completed three-run samples in their registered order. Where a sample exceeds the raw guard, the replay supplies the smallest possible strict crossing to exercise the cutoff branch. Actual stop times, CPU saved within an interrupted run, fleet latency and billable cost require a live experiment. Separately, both workers in the earlier native-cutoff experiment produced 126 usable AC/WA/CPU-timeout responses. All 126 initialization failures from that study's first attempt were ineligible. [Threshold replay](quorum-results.json) · [Native worker receipts](../cloud-run-native-cutoffs)

| Example limit relative to pinned GCE median | Launches used / full | Different timing decisions vs all 15 | Different timing decisions vs GCE |
| --- | ---: | ---: | ---: |
| 70% | 217 / 540 | 0 | 0 / 36 |
| 95% | 268 / 540 | 0 | 12 / 36 |
| 105% | 270 / 540 | 0 | 13 / 36 |
| 130% | 237 / 540 | 0 | 1 / 36 |

Across these 144 comparisons the replay needed 992 of 2,160 launches, a 54.1% reduction. The fleet clock's discrepancy on long PyPy union-find remains visible even at the 130% limit. The unit tests also check the calculator against all 32,768 possible arrangements of fifteen binary observations and the earlier native worker's real JSON receipts.

```sh
python3 -B -m unittest test_threshold_vote
python3 -B replay_threshold.py
```
