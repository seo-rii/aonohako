# One calibration for six Cloud Run runtimes

Using the first five enrolled Cloud Run workers and a fresh Milan boot for calibration, the common clock estimated **46 of 48** held-out CPU times within ±30%. Its median absolute error was 11.21%. The medium CPython minimum spanning tree took 121.627 ms on the reference and was estimated at 159.039 ms (+30.76%). The long OpenJDK union-find case took 113.423 ms and was estimated at 147.507 ms (+30.05%). All 3,096 executions returned their registered answers. [Protocol frozen before enrollment](protocol.md) · [Times, errors and exact prices](results.json)

Reusing the preceding study's **fixed Milan probe times** for all five workers was a prespecified alternative. It placed 48/48 inside ±30% on this independent collection, with a maximum error of +29.67%. On the preceding collection, the same probe times and first-five policy placed 36/36 inside the bound. Taken together, the fixed-reference rule reached **84/84**, with a median absolute error of **10.66%**. Both collections have their own CPU-pinned GCE ground truth for evaluating the held-out submissions. The first collection motivated the choice of the first five workers. There have been two worker enrollments and one follow-up on six runtimes. [Preceding study](../cloud-run-global-probes/) · [Replay across both studies](fleet_score.py)

| Worker selection and calibration | Within ±30% on the 48 new cases | Median absolute error | Worst signed error |
| --- | ---: | ---: | ---: |
| First five, fresh reference (primary) | 46/48 | 11.21% | +30.76% |
| First five, fixed preceding reference | 48/48 | 10.85% | +29.67% |
| Five ranked by individual probe fit, fresh | 47/48 | 9.23% | +34.96% |
| Five minimizing worst fleet probe error, fresh | 47/48 | 11.13% | +30.05% |
| All twelve, fresh | 48/48 | 9.65% | +29.95% |
| First five, separate user and system CPU prices, fresh | 46/48 | 11.90% | +33.88% |

The first five were chosen by registration order. Four happened to report AMD EPYC 9B14. The same five overestimated the CPython case individually, at 145.54–168.36 ms after calibration. The seven fresh GCE measurements ranged from 116.84 to 131.73 ms. Across the 24 probes, the fresh GCE medians differed from the fixed medians by −3.94% to +2.56%. That change in calibration was enough to move two estimates across the ±30% boundary. The separately specified user/system prices moved both medium and long CPython minimum spanning trees outside the bound. [Probe journals](evidence/) · [User/system protocol](cpu_components.md) · [Component results](cpu-component-results.json)

## Accuracy when one worker is replaced

The original five workers passed all **84/84** cases across the two collections. Replacing one worker moved **4 distinct cases outside ±30%**, all overestimates. Only **49 of 70** replacement fleets passed every case in their collection. The worst estimate was **104.289 ms** for the long PyPy union-find submission whose pinned Milan time was **74.359 ms** (+40.25%, collection #247, slot 0 replaced by slot 6). [Per-fleet scores, missed case IDs and exact worst estimates](replacement-results.json)

| Collection | Aggregation | Original fleet within ±30% | Replacement fleets passing every case | Replacement case estimates within ±30% | Signed range after replacement |
| --- | --- | ---: | ---: | ---: | ---: |
| #247 | Median of 5 | 36/36 | 23/35 | 1,245/1,260 | −24.87% to +40.25% |
| #249 | Median of 5 | 48/48 | 26/35 | 1,671/1,680 | −24.38% to +33.07% |
| #247 | Median of 7 | 36/36 | 23/35 | 1,248/1,260 | −24.87% to +39.58% |
| #249 | Median of 7 | 48/48 | 30/35 | 1,672/1,680 | −24.81% to +33.07% |
| #247 | Trimmed mean of 5 | 35/36 | 15/35 | 1,231/1,260 | −24.11% to +38.21% |
| #249 | Trimmed mean of 5 | 48/48 | 19/35 | 1,664/1,680 | −24.47% to +35.66% |

For five workers, #247 exceeded the bound on long PyPy union-find in 12 fleets and long PyPy LIS in 3. In #249, long JVM union-find exceeded the bound in 6 fleets and medium CPython minimum spanning tree in 3. A seven-worker median passed every case in **53 of 70** replacement fleets. It still overestimated long PyPy union-find in 12 fleets. It also overestimated long JVM union-find in 4 fleets and long C++ KMP in 4. Charging 21 target launches for seven workers, compared with 15 for five, therefore still leaves cases outside the requested tolerance.

To test whether averaging reduces the jump between adjacent worker times, we also dropped the lowest and highest of the five scaled times and averaged the middle three. We chose this single trim level before computing its scores, after seeing the median results. It passed all cases on **34 of 70** replacement fleets and **83/84** original cases. All 45 replacement misses were overestimates. In #247 they occurred on long PyPy union-find (19) and long PyPy LIS (10). In #249 they occurred on long JVM union-find (12) and medium CPython minimum spanning tree (4). The trimmed mean requires numeric worker results. A majority of five binary cutoff votes can establish which side of a cutoff contains the median, but cannot recover the mean of the middle three.

The replay uses the first five or first seven enrollment slots as the baseline. It replaces each member once with each remaining slot of its own twelve-worker collection, giving 5 × 7 or 7 × 5 replacements. Each incoming worker keeps its own scale computed from the same 24 public probes and original Milan reference. The three-run median for each target is multiplied by that worker’s scale before the fleet aggregation. Each collection uses its own seven-run pinned median for target truth. Both the selection and calibration are independent of target timings. These retrospective comparisons reuse the same target measurements across overlapping fleets. The passing fractions describe these two measured pools. Estimating how often independent replacements succeed requires fresh enrollments. [Replay implementation](replacements.py)

## Historical check on three additional algorithms

We applied the fixed Milan probe times and first-five rule to an older pool of twelve workers whose scheduler ran both ordinary and pinned trials. On the first five workers, keeping only the pinned runs and omitting all 24 calibration probes from scoring, **36/36** held-out times were within ±30%. The median absolute error was **9.09%**, and the largest was **+28.61%** for a long Node.js weighted-interval submission (103.294 ms estimated versus 80.318 ms on GCE). JVM, Erlang, PyPy and Node each passed 9/9 cases across graph traversal, pair counting and weighted intervals. The old study used its separately collected, pinned GCE CPU reference for scoring. The runtime and probe artifact hashes matched. [Historical replay and per-case estimates](historical-results.json)

This older study interleaved controls and targets, and each runtime used one executable for all five of its algorithms. Its data had already informed the exploratory work. The 36 cases therefore add evidence on different inputs, algorithm families and a third worker pool, with lower independence than the six-runtime follow-up. Reproduce them with `python3 -B historical.py`. [Original enrollment](../cloud-run-affinity-clock/)

## Second versus third fastest of five workers

Each worker supplies its median of three native CPU times multiplied by its fixed Milan probe scale. We compared returning the second-smallest of the five worker values with the current third-smallest (the median). The same rule applies to every submission. This retrospective analysis reuses the three measured twelve-worker cohorts and enumerates all 792 five-worker subsets of each. The original fleet and its 35 distinct single-slot replacements are subsets of those 792. [Results, extreme cases and signed errors](rank-transfer-results.json)

| Pool | Rank | Original inputs within ±30% | Single replacements passing every input | All five-worker subsets passing every input | Signed error across all subsets |
| --- | ---: | ---: | ---: | ---: | ---: |
| #246, historical | 2 | 36/36 | 31/35 | 658/792 | −33.60% to +33.17% |
| #246, historical | 3 | 36/36 | 26/35 | 546/792 | −28.80% to +37.40% |
| #247 | 2 | 36/36 | 35/35 | 696/792 | −27.77% to +39.58% |
| #247 | 3 | 36/36 | 23/35 | 396/792 | −27.22% to +40.25% |
| #249 | 2 | 48/48 | 35/35 | 687/792 | −28.98% to +35.97% |
| #249 | 3 | 48/48 | 26/35 | 315/792 | −24.81% to +43.92% |

On #247 and #249 the second rank placed all 2,940 single-replacement input comparisons within ±30%. Across the full 1,584 subsets it passed 66,312 of 66,528 comparisons. PyPy long union-find on #247 reached +39.58%. On historical #246 four single-slot replacements underestimated the two short Erlang BFS and pair-counting inputs; the lowest estimate was −33.60% for BFS. The historical study shares executable hashes between probes and held-out inputs. The many subsets reuse both machines and programs and describe the observed placements only.

Applying the same rank retrospectively to the separate two-submission live trial gives 84.325 ms for radix (errors +7.35%/+7.04% on the two GCE boots) and 89.209 ms for radix-ties (+9.91%/+9.98%). Both estimates use the native receipts already collected for rank 3. Determining whether the change is suitable for general judging requires testing fresh workers and programs. [Live CPU times and receipts](https://github.com/seo-rii/aonohako/pull/259)

Run `python3 -B rank_transfer.py` in this directory to reproduce the three archived cohorts.

## What the clock measures

Each worker runs 24 fixed sorting and walk probes, three times per probe. Each gets a single scale, the median of the 24 reference-to-worker CPU ratios. For each submission, multiply its median of three child CPU times by the worker's scale, then take the median across five workers. Calibrating those five costs 360 launches once per enrollment. Reporting a numeric time costs 15 launches. The implementation needs no workload labels or CPU model for pricing. The study collected all twelve workers to allow the competing policies to be evaluated on the same pool.

New inputs cover LIS, union-find and DAG shortest paths in OpenJDK, Erlang/OTP, PyPy and Node, plus KMP and minimum spanning tree in static C++ and CPython. Input sizes and seeds differ from the first study. The reference CPU times range from 2.216 to 689.943 ms, including fresh process or VM startup. The independent answers for the two new problems use direct substring checks and Prim's algorithm. The fresh-reference first-five policy reached 9/9 in OTP, PyPy and Node, 8/9 in OpenJDK, 6/6 in C++ and 5/6 in CPython.

The twelve private one-vCPU Cloud Run services supplied 2,592 executions. A separate SMT-disabled AMD Milan GCE VM supplied 504 executions pinned to logical CPU 1. All used the same enrolled programs, inputs and runtime versions. All twelve services, the VM and its boot disk were verified deleted. The measurements cover ordinary completed submissions. Provisioning and retaining calibrated worker identities, cutoff behavior in a live fleet and end-to-end judging latency require separate verification. [Raw evidence and deployment receipts](evidence/)

## Reproduce

From this directory, replay the raw deployment receipts, registered run order, hashes, exact numeric estimates and both scoring rules.

```sh
python3 -B -m unittest test_new_cases test_fleet test_components test_reference test_replacements
python3 -B fleet_score.py
python3 -B replacements.py
python3 -B cpu_components.py
python3 -B export_reference.py > reference.json
```

The last command exports the 24 pinned reference probes in registration order together with their original digests. To combine them with new probes, use `--workers workers.json`. The worker file is an enrollment-order array of five or twelve objects, each mapping the 24 registered probe IDs to three positive child CPU times in nanoseconds. See the [numeric calculator](../cloud-run-global-probes/clock_model.py) for calibration and inference. A reference or worker replacement can change an estimate near a limit.

Rebuild the registered payload using the sealed archive from the preceding study and the same static C++ toolchain. The replay above requires only Python and a C++ compiler for the source/oracle tests. Measuring the payload also requires the sealed runtime bundle.

```sh
python3 -B assemble.py previous-panel.tar.gz rebuilt.tar.gz rebuilt-registration.json
cmp registration.json rebuilt-registration.json
```

The most overestimated replacement case exceeds even the slowest pinned GCE run by 39.75%. Across all replacements, no common multiplier brings the five-worker median within ±30% on every input. [Scale bound, native CPU spread and spare selection](replacement-bounds.md)
