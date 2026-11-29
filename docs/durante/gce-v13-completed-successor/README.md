# Confirming completed measurements above nominal CPU on successor graphs

At 96 ms, Durante's weighted instruction/REP clock originally gave a direct AC to six permuted pointer walks whose native controls all timed out. The revised public controller can require a fresh native run when an otherwise complete measured AC or WA used more scheduled target CPU than the nominal limit. The separate 120 s raw execution envelope still allows a reliable terminal receipt. This study sets the option on three successor entries in the controller. It keeps the previous seven entries and the private sealed v13 worker. [Original failing trials](../gce-v13-functional-successor/README.md) · [Public controller build](controller.json) · [Release conditions](protocol.json)

The two discovery inputs retain their exact graph, queries and submitted binaries. An independent holdout contains five components, fresh labels and fresh queries. It adds a fifth C++20 implementation, rolling binary jumps. Every eligible case has its own native control, a baseline with the guard off, and the candidate with it on. All three arms use the same controller executable, worker, price, nominal limits and submitted bytes. The 1,000 ms native-only pointer controls measure completion time independently of the 96 ms verdict. [Holdout generator and oracle](fixtures.py) · [Rolling submission](rolling.cpp) · [Input and answer identities](cases.json)

**All ten cases qualified with this controller and worker.** Across two fresh boots, the unchanged 96 ms policy issued twelve direct ACs for pointer walks whose native controls timed out. Six were on the original permuted input and six on the held-out graph. The corrected controller confirmed all twelve with fresh native TLEs. It matched the independently timed native controls on all 108 successor trials, including correct and wrong outputs. The seven older cases reproduced their registered routes and verdicts. [Per-case qualification and costs](results.json) · [Primary responses and exec traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz)

The corrected successor cases received 72 direct verdicts (54 AC and 18 WA) and 36 native confirmations, all for completed measurements. Twenty-four confirmations returned AC and twelve returned TLE. The new rolling solver accepted on all 18 trials across the three inputs. For the 54 successor requests on each boot, corrected target CPU increased 15.27% and 15.46% versus the baseline, counting the first measured run and the final native retry. Caller elapsed time increased 18.41% and 19.27%. Relative to standalone native execution, the corrected endpoint used 4.80× and 4.85× target CPU and 1.96× caller elapsed time on both boots. The worker used the original read-only v13 image from the seven-case pilot. [Per-arm and per-input resource totals](results.json) · [Instance and disk deletion records](evidence/infrastructure.json)

## Pointer walk at a 1,000 ms native limit

The independent native arm returned complete output for every ample-limit trial. The modeled time below comes from complete baseline measurements at 96 ms. The two discovery graphs have identical logical walks. The holdout uses another topology, so its ratio to the ordered input is descriptive.

| Input | Native CPU median, primary / repeat | Native CPU relative to ordered | Modeled time, primary / repeat |
| --- | ---: | ---: | ---: |
| Ordered discovery | 31.881 / 31.574 ms | 1.00× / 1.00× | 51.563 / 51.563 ms |
| Permuted discovery | 103.963 / 105.896 ms | 3.26× / 3.35× | 51.562 / 51.562 ms |
| Holdout | 101.925 / 105.201 ms | 3.20× / 3.33× | 51.303 / 51.303 ms |

All original permuted runs executed fewer counted instructions than any ordered run on the same boot. Both had zero MOVS bytes and 1,984 STOS bytes throughout. Thus any nonnegative weighting of these three counters, even including a common nonnegative intercept, predicts a permuted time at most equal to the ordered prediction. Using the fastest observed permuted and slowest observed ordered times gives native ratios of 101.227/32.148 = 3.149 and 100.955/31.581 = 3.197. For a ratio *R* with these ordered predictions, relative errors within *e* would require (1−*e*)*R* ≤ 1+*e*. At least one error is therefore ≥51.79% on the primary boot and ≥52.34% on the repeat. The holdout's six independent ample runs ranged from 94.560 to 107.744 ms. Its three repeat-boot ample trials included one completion below 96 ms, while all six separately timed 96 ms controls timed out. [Per-boot counters, uncensored samples and lower bound](results.json)

## Operator settings

Run these commands in this directory. Apply the controller object to the public service built from the registered source and the worker object to the private sealed v13 service. Both exports reproduce the exact installed role files. The new flag applies only to the three registered 96 ms entries. Ordinary 24 ms, 48 ms and 1,000 ms successor requests go directly to native judging. [Build identity](controller.json) · [Operator guidance](../../durante-judging.md)

```sh
python3 -B replay_completed.py --controller-env > controller-env.json
python3 -B replay_completed.py --worker-env > worker-env.json
```

## Reproduction

Each of two independently booted SMT-disabled AMD Milan guests ran all 54 request bodies in the three arms three times, with all target executions pinned to CPU 1. The repeat boot reverses cell and arm order. Replay verifies full ordinary request bodies when given the registered payload. Both forms verify the full fixtures and role hashes, HTTP results and stdout, per-request kernel exec traces, runtime fingerprints, CPU accounting and VM/disk cleanup. [Registration](https://github.com/seo-rii/aonohako/commit/96028da8e0b8a8acebedcf672b353519885c6569) · [Frozen file and request digests](registration.json)

```sh
python3 -B -m unittest
python3 -B replay_completed.py --verify
python3 -B prepare_completed.py /path/to/successor.tar.gz /path/to/registered/controller /tmp/completed.tar.gz
python3 -B replay_completed.py --verify --payload /tmp/completed.tar.gz
```
