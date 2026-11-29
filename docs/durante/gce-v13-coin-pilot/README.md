# Opt-in minimum-coins pilot

The public v13 controller directly accepted 18 of 72 correct-solver requests across two previously unseen inputs. Every direct verdict agreed with an independent native control. For the other 54 requests the upper clock crossed and the controller ran the submission natively at its original deadline. Across those 54 pairs, two native executions of the accumulator on the 14 ms input differed once. The six native controls for that submission gave five ACs and one TLE. All six confirmations returned AC. [Results per solver](results.json) · [Primary public receipts and kernel traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz)

| Target and nominal CPU | Direct AC | Confirmed native AC | Confirmed native TLE | Agreements / independent pairs | Candidate / native target CPU | Candidate / native request latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2,130,071 at 14 ms | 6 | 12 | 18 | 35 / 36 | 5.95× | 2.15× |
| 3,610,093 at 48 ms | 12 | 12 | 12 | 36 / 36 | 5.36× | 2.41× |

The two cost columns divide the summed candidate costs by the summed controls for the 36 correct-solver pairs at each exact deadline. Candidate target CPU includes the first measured execution and the final native execution when applicable. Request latency includes the complete HTTP request through the receipt.

## Deadlines and held-out implementations

Before running either VM, the [registration](https://github.com/seo-rii/aonohako/commit/87f7814129e02b24284499c97a7d3ae244d6ca48) fixed the historical minimum-coins upper price at 37,370,000 / 211,922,521 virtual ns per instruction or REP MOVS/STOS byte. The 14 ms and 48 ms deadlines came from the earlier coin-first native CPU rate scaled by target size, with multipliers of one and two. An independent oracle produced answers 6,441 and 1,207. Four historical binaries used coin-first DP, amount-first DP, an accumulator or a breadth-first frontier. Two newly compiled submissions used a residue-graph Dijkstra solver and binary grouping with descending knapsack updates. The residue solver issued a direct accept on both inputs and the grouped solver consistently required a confirmed timeout. The six executables have distinct immutable hashes. Both new programs passed 77 independent correctness fixtures each. [Plan and ELF identities](plan.json) · [Solver tests](test_solvers.py)

Five extra accumulator deadlines test the neighbourhood of the historical 17 ms boundary after scaling it by target size. At 12 and 13 ms on the smaller target every native control timed out. On the larger target the 21 ms controls gave two ACs and four TLEs, the 22 ms controls gave five ACs and one TLE, and all six 23 ms controls accepted. The controller deferred on **all 30 probe requests**. Three native confirmations differed from their native controls, all at 21 or 22 ms. The 14 ms nominee and those two probe deadlines illustrate the variation of native repetitions near the cutoff. Only the two nominated deadlines can enter the exported registry. [Frozen protocol](protocol.json) · [Boundary outcomes](results.json)

Each boot also tested direct wrong answers by giving the correct residue solver a deliberately wrong expected output, a 1 ms timeout requiring native confirmation, and an unregistered problem ID. Each nominee must issue a direct WA on each boot to enter the exported registry. All 12 wrong-output requests returned direct WA, all six 1 ms controls returned confirmed native TLE, and all six unregistered requests ran natively and accepted. The full paired panel used 252 ordinary HTTP requests and 342 target executions on CPU 1 of two SMT-disabled AMD Milan guests. The candidate/control target CPU ratios over this entire panel were 5.47× and 5.45×. [CPU placement and cleanup](evidence/infrastructure.json)

## Final configuration on a third guest

A third SMT-disabled Milan guest loaded the two final JSON environment maps from the exporter and received 24 ordinary requests. The traces verified eight direct verdicts (four AC and four WA), eight native confirmations (four AC and four TLE), and eight standalone native executions. Both removed probe deadlines, 13 ms and 23 ms, ran natively, as did the experimental 1 ms deadline and the unregistered problem. The 24 requests produced 32 target executions. [Registered final configuration](https://github.com/seo-rii/aonohako/commit/014566ab578a535ce15dcf87bb2463c6f497fd6c) · [Third-boot responses and traces](evidence/export-smoke.tar.gz) · [Smoke verdicts](smoke/results.json)

## Operator configuration

From this directory generate the public controller and private sealed worker configurations separately.

```sh
python3 -B replay_coins.py --controller-env > controller-env.json
python3 -B replay_coins.py --worker-env > worker-env.json
```

Supply each JSON object's environment variables to its corresponding process. The public controller uses schema 2, automatic admission and native timeout confirmation. The sealed worker uses its existing schema-1 contract behind that controller. The problem ID is `minimum-coins-pilot`. Each matching ordinary request needs a static x86-64 CPP20 executable, exact stdin including both newlines, expected stdout, a 60,000 ms wall limit, 768 MiB of memory and an 8 MiB output limit. The first clock has a separate raw watchdog of 120 s CPU and 170 s wall time with 1,024 MiB memory. [Runtime fingerprint and full input bytes](plan.json) · [Judging configuration](../../durante-judging.md)

| Target line | Denomination line | Nominal CPU |
| --- | --- | ---: |
| `2130071 6` | `1 7 29 67 113 331` | 14 ms |
| `3610093 6` | `1 13 73 181 907 3019` | 48 ms |

A matching static CPP20 submission can receive a direct verdict. The observations cover these inputs, six particular submissions and the registered model on Milan. The general deployment uses native judging by default.

## Reproduction

From this directory replay the archived requests and repeat the correctness and gate tests.

```sh
python3 -B -m unittest -v
python3 -B replay_coins.py --verify
python3 -B coin_smoke.py replay --verify
```

To rebuild the exact pilot overlay, use the [registered graph pilot overlay](../gce-v13-paths-pilot/README.md), the four original ELFs named `coin-first`, `amount-first`, `accumulator` and `frontier` from the [registered coin study](../gce-v13-coin-early/README.md), and Debian g++ 12.2.0. Pass the directory containing the four files as the second argument. The builder recompiles both new solvers, verifies all six ELF digests, and uses the historical guest harness and controller.

```sh
python3 -B prepare_coins.py /path/to/paths-pilot.tar.gz /path/to/coin-early/bin /tmp/coins-pilot.tar.gz
python3 -B replay_coins.py --verify --payload /tmp/coins-pilot.tar.gz
```

To rebuild the final configuration check, feed the pilot overlay into the smoke builder and pass a fresh destination and plan directory.

```sh
python3 -B coin_smoke.py build /tmp/coins-pilot.tar.gz /tmp/coins-export.tar.gz --folder /tmp/coins-smoke-plan
python3 -B coin_smoke.py replay --verify --payload /tmp/coins-export.tar.gz
```
