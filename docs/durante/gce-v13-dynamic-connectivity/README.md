# Dynamic connectivity at 32 and 64 ms

The automatic judge matched all 180 independently timed native results on three new dynamic-connectivity inputs. At 32 ms all 90 requests required a fresh native run. Each new case had to produce direct AC and direct WA on both boots, so the sixteen-entry registry failed qualification. The exporter withholds both role files. The earlier ten-case registry remains available. [Original protocol](protocol.json) · [Qualified ten-case configuration](../gce-v13-integrated-successor/README.md)

The problem supports undirected edge insertion and removal and asks whether pairs of vertices are connected. The four C++20 programs implement a segment tree with rollback DSU, blockwise contraction, graph search and DSU rebuilding per query. The ordered and relabelled ring inputs have identical answers. The independent braided input changes the graph structure and update/query sequence. Tests exercise small arbitrary graphs against a traversal oracle, plus all three complete answer streams. [Fixtures](fixtures.py) · [Submissions](solvers) · [Tests](test_solvers.py)

Two new private SMT-off Milan guests each ran 83 precommitted ordinary HTTP bodies three times through native and candidate judging, pinned to CPU 1. The 996 responses include both correct and deliberately incorrect expectations, all ten earlier registered cases, excluded routes and independent 1000 ms native completion references for every new solver/input pair. Raw target CPU covers the first measured attempt and the final execution. Caller elapsed includes the public request. [Primary archive](evidence/primary.tar.gz) · [Repeat archive](evidence/repeat.tar.gz) · [Guest and cleanup receipts](evidence/infrastructure.json)

| New limit | Agreements with native | Direct calls | Fresh native confirmations | Direct AC / WA |
| --- | ---: | ---: | ---: | ---: |
| 32 ms | 90/90 | 0 | 90 | 0 / 0 |
| 64 ms | 90/90 | 54 | 36 | 36 / 18 |

The 32 ms calls included twelve native TLEs from the rebuilding algorithm on the relabelled and braided inputs. Across both bands the candidate consumed 5.97× and 5.96× standalone native target CPU on the primary and repeat boots. Caller elapsed was 2.13× and 2.08× standalone native. [All nominal results and costs](results.json)

None of the twelve compiled solver/input pairs met ±20% of independent same-boot native completion time on either boot. At the highest registered band seven pairs supplied full point estimates on each guest, with signed errors of +92.0% to +209.5% on the first boot and +88.7% to +209.1% on the second. The other five pairs crossed the strict 64 ms virtual deadline; even the 64 ms lower bound exceeded 120% of their ample native medians. The two bands share the same registered model. The reported pair counts use each highest-band pair once. [Per-repetition terminal times, native references and bounds](results.json)

## Wrong submissions at the existing successor deadline

A fifth test submission follows the same pointer walk but emits zero-based vertices. The HTTP body retains the correct one-based expected answer. All eighteen 96 ms measured completions initially yielded WA and exceeded the nominal scheduled CPU. Each produced a verified version-2 receipt and a fresh native run. The six ordered inputs ended in WA and the twelve relabelled/holdout inputs ended in TLE. On each of the latter two inputs the separate native control produced five TLEs and one WA. Both differences arose between independently scheduled native runs. All eighteen 1000 ms pairs on these same inputs gave native WA with the exact incorrect answer stream. [Submission](solvers/pointer_off_by_one.cpp) · [Correct and incorrect output verification](test_pointer_wrong.py) · [Per-request WA/TLE results](results.json)

## Reproduction

Run in this directory. The full payload replay reconstructs each ordinary request from the submitted binary and verified source fixtures. An earlier qualification overlay is needed to reproduce the new guest payload.

```sh
python3 -B -m unittest
python3 -B replay_dc.py --verify
python3 -B prepare_dc.py /path/to/integrated-successor.tar.gz /tmp/dynamic-connectivity.tar.gz
python3 -B replay_dc.py --verify --payload /tmp/dynamic-connectivity.tar.gz
```

The public controller SHA-256 is `8d3700e15144e1e0aafa67c8342498f9535a69ce964babd0233a98b043e9aacf`. The sealed v13 worker, existing case limits and model match the ten-case qualification. [Frozen source](https://github.com/seo-rii/aonohako/commit/755fcc453b77ff6e12042b6582c41c3b6ad165e1) · [Serialized role and request identities](registration.json)
