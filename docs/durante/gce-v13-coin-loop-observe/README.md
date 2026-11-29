# Frozen loop and work forecasts on ordinary coin submissions

A frozen per-executable work-and-loop model estimated **17 of 18 public input/solver pairs within ±20% on each of two AMD Milan boots**. The single-response cycles-and-bytes model estimated 15/18 on both. All 216 ordinary requests returned the expected native AC, and all 108 diagnostic replays returned complete v13 reports. Native CPU times were measured on CPU 1 with SMT disabled. [Preregistration](https://github.com/seo-rii/aonohako/commit/79858854b81ddba2b5fcf1b963e654017fdd5c5b) · [Complete public results](results.json)

| Forecast | Within ±20%, first / repeat | Median absolute error, first / repeat | Worst absolute error, first / repeat |
| --- | ---: | ---: | ---: |
| Shared cycles and bytes, trained on 34 cells | 15/18 · 15/18 | 14.06% · 7.39% | 36.84% · 37.73% |
| Public instruction and REP prices | 1/18 · 1/18 | 155.55% · 147.22% | 514.31% · 507.05% |
| Per-executable hottest loop | 17/18 · 17/18 | 7.79% · 4.52% | 52.63% · 40.05% |
| Per-executable work and hottest loop | 17/18 · 17/18 | 8.53% · 4.52% | 52.61% · 40.03% |

| Forecast | Binary bundles | Residue shortest paths | Breadth-first frontier |
| --- | ---: | ---: | ---: |
| Shared cycles and bytes | 3/6 | 6/6 | 6/6 |
| Public instruction and REP prices | 0/6 | 0/6 | 1/6 |
| Hottest loop | 6/6 | 6/6 | 5/6 |
| Work and hottest loop | 6/6 | 6/6 | 5/6 |

These per-solver counts were identical on both boots. For binary bundles on the large modular inventory, the shared model predicted **21.584 ms**, against **34.173 and 34.662 ms** native. For the frontier solver on the small modular inventory, the work-and-loop model predicted **2.787 ms**, against **1.826 and 1.990 ms** native. This was also the only pair outside tolerance in both standalone work-and-loop comparisons. Across all eighteen pairs the public work-and-loop forecasts differed from the matching standalone forecasts by at most **0.129%**, while public native CPU medians ranged from **0.830× to 1.105×** their respective standalone values. Public CPU uses aonohako's native accounting. The standalone reference uses user and system CPU over the whole launched process. Those measurements qualify the transfer evidence for these three known executables. [Standalone data and models](https://github.com/seo-rii/durante/tree/f53e0c54e79b5946acf69e2262b805341efa7eea/experiments/contest_loop_clock) · [Public measurements](results.json)

The 54 observation calls per boot took **63.476 s and 63.327 s** in total. Native-only controls took **6.285 s and 6.224 s**. The corresponding caller-time ratios were **10.10× and 10.17×**. This includes the secondary public measurement. The cost of collecting the pre-existing offline loop histogram is additional. Both temporary instances and boot disks returned HTTP 404, and both temporary SSH keys were removed. [Cloud and download verification](evidence/infrastructure.json) · [First boot responses and traces](evidence/primary.tar.gz) · [Second boot](evidence/repeat.tar.gz)

## Inputs and clocks

Each cell combines one of six minimum-coin inventories with binary-bundle knapsack, residue shortest paths, or a breadth-first frontier solver. The two targets are 217,956 and 1,004,417. At each target, dense, modular, and clustered inventories share the same largest denomination. Each native-only reference is the median CPU time from three ordinary `/execute` calls. A separate set of three ordinary requests per cell returned their own native verdict and triggered measured replays. The median of their three forecasts is compared with the native-only reference. The second boot repeats all eighteen cells. [Registered inputs and per-binary prices](protocol.json) · [CPU samples and signed errors](results.json)

Public v13 reports supply latency-bound cycles, memory-operand bytes, instructions and REP bytes. The ordinary-response CLI supplies the shared 34-cell forecast and public instruction-and-REP price. The loop feature comes from the standalone executable's histogram, joined on exact executable, input and judged-output hashes. It counts visits to one backward conditional branch, including both outcomes. Site selection and fitting used historical native CPU from eleven prior cases each for bundles and residue and four for frontier. For the combined model, bundles use only the loop count. Residue and frontier use only live cycles and bytes. These per-binary results require previous measurements of that executable. [Preregistered models and comparison](protocol.md) · [Single-response CLI](../gce-v13-coin-observe-transfer/README.md#estimate-from-a-single-response)

## Reproduce

Run from this study directory. The optional payload check uses the deterministic overlay rebuilt from the original #232 archive. The Durante verification checks the source registration, original binary hashes, both repeated histograms' agreement as recorded by the standalone scorer, answers, site choices, visits and historical prices. The cross-study comparison reports native and forecast ratios for matching cells in corresponding boots.

```sh
python3 -B -m unittest test_replay
python3 -B replay.py --verify
python3 -B prepare.py /path/to/coin-observations-232.tar.gz /tmp/coin-loop-public.tar.gz
python3 -B replay.py --verify --payload /tmp/coin-loop-public.tar.gz
python3 -B prepare.py --verify-durante /path/to/durante/experiments/contest_loop_clock
python3 -B replay.py --standalone-results /path/to/durante/experiments/contest_loop_clock/results.json
```
