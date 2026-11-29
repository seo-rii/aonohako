# Dynamic connectivity at 64 ms

The guarded public judge matched the independent native verdict on all **168** dynamic-connectivity requests. It issued 72 direct accepted verdicts (AC) and 24 direct wrong answers (WA). The remaining 72 requests went to a fresh native execution, which returned 48 ACs and 24 time limit exceeded verdicts (TLE). The enrolled clock price was 444,139/1,000,000 ns per instruction or REP byte. [Judging protocol](protocol.json) · [Per-input verdicts and costs](results.json)

Two newly booted private GCE Milan guests ran with SMT disabled and target processes pinned to CPU 1. Each guest sent 99 registered cells to two endpoints three times. The 1,188 HTTP responses cover native and guarded 64 ms judgments, the ten retained cases, genuine wrong submissions, routing controls and 4,000 ms research runs. The research endpoint collected a complete clock reading for each of the 24 solver/input combinations. Each reading has a separately executed, same-boot native control. [Frozen guest registration](https://github.com/seo-rii/aonohako/commit/76f08020863c50a09e3728915db7c3b656a3445d) · [Primary responses](evidence/primary.tar.gz) · [Repeat responses](evidence/repeat.tar.gz)

Both temporary VMs and boot disks returned HTTP 404 after removal, and the temporary keys were deleted. [Guest identities, exits and cleanup receipts](evidence/infrastructure.json)

## Judgments and cost

The three discovery graphs exercise ordered, relabelled and braided connections. The new graph has 1,719 vertices in 191 connected clusters, each linked to its parent by two or three edges. Its queries span nested cuts and cuts on separate branches. Removing the last link to a child disconnects its subtree, giving an oracle independent of the six C++20 algorithms. The two new submissions maintain component labels across updates or recompute all labels by DFS on each query. Full-graph traversal independently checked all 17,837 expected answer lines across the four inputs. [Holdout generator](fixtures_holdout.py) · [New submissions](solvers) · [Correctness tests](test_holdout.py)

| Four enrolled 64 ms inputs | Primary boot | Repeat boot |
| --- | ---: | ---: |
| Judgments agreeing with native | 84/84 | 84/84 |
| Direct AC / WA | 36 / 12 | 36 / 12 |
| Native confirmations after a virtual-clock crossing | 33 | 33 |
| Native confirmations after completing above nominal CPU | 3 | 3 |
| Target CPU relative to ordinary native | 4.83× | 4.83× |
| Caller elapsed relative to ordinary native | 2.02× | 1.97× |

Each timing ratio sums the 84 new requests on that boot. Target CPU includes both attempts on a confirmed request. The component-scan submission obtained a confirmed TLE on all four inputs in all six runs. At the existing 96 ms successor deadline, all 18 measured WAs from the intentionally incorrect submission received a fresh native decision. The six ordered trials ended in WA and the twelve relabelled or held-out trials in TLE, each matching its independent native control. [Nominal routes, per-boot costs and previous-case controls](results.json)

## Timing accuracy of two prices

The earlier 64 ms trial supplied seven fully observed solver/input pairs per boot, with three complete virtual estimates and three independent 1,000 ms native completions in each. Five other combinations per boot were censored by the virtual deadline. The frozen fit uses only the fourteen complete boot medians. It balances the extreme relative errors with a common scale of 0.401409284 and rounds the revised numerator to **178,282** on the existing denominator of 1,000,000. Even on the training pairs, the largest absolute relative error at that price was 24.24%. [Calibration rows and exact fraction](calibration.json) · [Earlier timing and censoring](../gce-v13-dynamic-connectivity/README.md)

Both prices were evaluated offline against the same complete 4,000 ms work counters on the fresh guests. Each point compares the median of three integer-nanosecond predictions with the median target CPU of three independent native runs. All 24 pairs completed on both boots. Twelve pairs were held out from calibration by using the new graph or either new solver. The new-graph and new-solver rows overlap on two pairs. The twelve known pairs include the earlier five combinations whose 64 ms readings were censored. [Exact predictions and source counters](results.json) · [Frozen comparison](reprice.py)

| Pairs within ±20% of native CPU | Original, primary / repeat | Revised, primary / repeat |
| --- | ---: | ---: |
| Known graphs and solvers (12) | 0 / 0 | 5 / 5 |
| Held out, union (12) | 0 / 0 | 7 / 6 |
| New graph (6) | 0 / 0 | 4 / 4 |
| New solvers (8) | 0 / 0 | 5 / 4 |

On the twelve held-out pairs, median absolute relative error fell from **178.21% to 17.53%** on the primary boot and from **183.16% to 17.37%** on the repeat. Worst error fell from 354.87% to 82.59% and from 354.31% to 82.36%. Both boots met the required increase in the count within ±20% and decrease in median absolute relative error. [Per-boot accuracy gate](results.json)

At the 64 ms cutoff, all six native verdicts for each solver/input pair were unanimous. The full clock with its original price would predict seven false timeouts per boot, including two on held-out pairs. The revised price would predict four per boot, including one held-out pair. Neither price predicted a false pass. These counts refer to solver/input pairs per boot and compare the raw clock with the native verdict. The measured public judge used the original price and its native confirmation rules. [Deadline comparisons](results.json)

The remaining held-out false timeout comes from rebuilding the DSU on each query on the branching graph. It completed all six native 64 ms runs, and its independent ample-run native medians were 61.23 and 61.31 ms. The original and revised predictions were 278.51 and 111.80 ms. The graph-search solver on the same input moved from 64.39 to 25.85 ms, against native medians of 26.51 and 27.82 ms. Component scanning had ample native times from 160.34 to 186.05 ms, with medians of 176.99 and 174.24 ms. Its clock moved from 446.34 to 179.16 ms. [Per-repetition references and full-clock observations](results.json)

A post-hoc comparison isolates a limitation of the three counters. Every full run of tree/rebuild counted **627,085,104 instructions, 0 MOVS bytes and 1,984 STOS bytes**. Every full run of braided/component-scan counted **611,919,259 instructions, 0 MOVS bytes and 1,984 STOS bytes**. The first passed all six native 64 ms controls. The second timed out on all six, with ample native medians of 92.20 and 90.38 ms. Across all six ample runs the two medians were 61.267 and 90.907 ms, respectively. With any shared nonnegative coefficient for each of these three counters, tree/rebuild must receive a time at least as large as braided/component-scan. A common intercept preserves that order. This ordering prevents the clock from directly giving both observed verdicts at the shared 64 ms threshold. [Counter-order replay](clock_order.py) · [Primary counter receipts](evidence/primary.tar.gz) · [Repeat counter receipts](evidence/repeat.tar.gz)

## Qualified operator settings

The 64 ms qualification passed. Both role exports contain fourteen exact case registrations across five problems, covering the previous ten plus the four 64 ms connectivity inputs. The public controller enables completed-CPU confirmation on all four new entries. The two research services used a separate four-entry registry to collect the 4,000 ms clocks. The release-service controls exercised 32 ms and 4,000 ms as native-only requests for the new problem. The previous combined 32/64 ms study failed its own release gate. [Earlier qualification](../gce-v13-dynamic-connectivity/README.md) · [Input digests and limits](cases.json) · [Role identities](registration.json)

Apply the controller export to the registered public controller (`8d3700e15144e1e0aafa67c8342498f9535a69ce964babd0233a98b043e9aacf`) and the worker export to the sealed v13 worker. Both exports retain the operational price of 444,139/1,000,000. Automatic judging requires explicit enrollment. [Integrated controller and worker identity](../gce-v13-integrated-successor/README.md) · [Operator guide](../../durante-judging.md)

```sh
python3 -B replay_64.py --controller-env > controller-env.json
python3 -B replay_64.py --worker-env > worker-env.json
```

## Reproduction

Run these commands in this directory. The payload form rebuilds the registered public request bytes. It requires the prepared discovery archive and the compiler flags recorded in that study.

```sh
python3 -B -m unittest
python3 -B replay_64.py --verify
python3 -B clock_order.py
python3 -B prepare_64.py /path/to/dynamic-connectivity.tar.gz /tmp/connectivity-64ms.tar.gz
python3 -B replay_64.py --verify --payload /tmp/connectivity-64ms.tar.gz
```
