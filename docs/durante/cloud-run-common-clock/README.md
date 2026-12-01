# One clock across eight Cloud Run instances

Each submission used the same Linux wait4 user-plus-system CPU clock. Across two quartets of fresh Seoul Cloud Run instances, a single run and three same-instance repetitions both exceeded the preregistered maximum absolute relative error of 30%. Replication on three independent placements improved typical error but also missed the maximum. No case or executable was fitted. The operating reference for this study is the typical CPU time on disjoint Cloud Run workers. It is used only in evaluation. [Frozen decision rules](protocol.md) · [Per-cell results](results.json)

| Method | Evaluation cohort | Within ±30% | Worst absolute error |
| --- | --- | ---: | ---: |
| One run | First four instances | 460/560 | 567.81% |
| One run | Second four instances | 271/560 | 453.62% |
| Three runs on one instance, median | First four instances | 135/160 | 147.86% |
| Three runs on one instance, median | Second four instances | 81/160 | 79.61% |
| One run on each of three instances, median | All 56 triples vs their other five hosts | 6,755/7,840 | 162.40% |

For the last row the median absolute error was 12.55%. The worst observation was 105.896 ms on historical PyPy sort against 40.356 ms on the disjoint controls. The names of the 20 inputs index the evidence and have no timing parameters. These are comparisons on the same 1,120 completed executions, so the 7,840 combinations overlap. In the dense shortest-path workload, seven-run host medians ranged from 26.265 to 64.153 ms. Three repetitions on one host consumed 2.90× and 2.92× the CPU of the corresponding first runs in the two waves.

## Exploratory hardware-balanced replication

The eight placements reported four CPU labels. Three labels had at least two distinct instances each (Intel 2.20 GHz, Intel Platinum 8481C and AMD EPYC 9B14); the fourth had only one and could not supply independent matched controls. After inspecting the main results we compared matched compositions. Select one instance from each of the three eligible CPU labels, take the median of three repetitions per instance, then the median across the three labels. Compare with a separate, disjoint instance of each label using seven repetitions each. This common clock costs nine launches and requires access to defined cohorts.

All 960 of the resulting comparisons met ±30%, with worst error 21.48%. With a single repetition per instance the worst error was 102.17%. Both calculations use all 20 cases; the restriction is on worker eligibility. This exploratory success was obtained on data used to choose the method; it calls for an independent panel of fresh inputs and placements. Cloud Run provides no contractual guarantee that the desired hardware mix will be available to a service. [Recompute matched compositions](balanced.py) · [Cloud Run CPU contract](https://docs.cloud.google.com/run/docs/container-contract#cpu)

## Measurement scope and reproduction

Eight private Gen2 services ran with the same image, guest and executable/input digests at one vCPU and concurrency one. Each service processed 140 requests, seven per cell. The guest timed each freshly launched executable through completion; interpreter startup and the registered multiprocess program's joined children were charged. The HTTP server and network time were outside that clock. The PyPy historical case reused the earlier input and source; this harness executes the source file directly. Full public judge verdicts, unjoined children, interactive submissions and managed runtimes beyond the two Python implementations are outside this benchmark. All eight temporary services were deleted. Ordinary deployments continue to use existing judging policy.

```sh
python3 -B -m unittest test_guest test_panel test_score
python3 -B replay.py
python3 -B balanced.py
```

Use the checked-in build script to assemble the sealed inputs and executables. The optional replay payload argument verifies the archive and registration from scratch. [Corpus builder](make_panel.py) · [Collection and cleanup](collection.md) · [Raw journals and identities](evidence)
