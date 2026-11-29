# Transferring narrow store feedback to public edit-distance timing

A clock with prices for narrow store feedback and peak shadow memory matched **106 of 112** real bounded verdicts on each public guest. With the same two-row reference, instruction/REP work alone matched 92 and 90. The combined score still issued six wrong verdicts on each guest. [Frozen transfer protocol](https://github.com/seo-rii/aonohako/commit/c914950e86ba911d5cf2521ddc50047f242cae5b) · [Full estimates and verdicts](results.json)

| Diagnostic | Median absolute time error, primary / repeat | Within ±20% on each guest | Incorrect AC, primary / repeat | Incorrect TLE, primary / repeat |
| --- | ---: | ---: | ---: | ---: |
| Raw v13 | 111.00% / 112.13% | 2/16 | 0 / 0 | 32 / 34 |
| Calibrated work (W) | 32.17% / 31.81% | 4/16 | 18 / 21 | 2 / 1 |
| W + feedback (H) | 29.75% / 30.22% | 4/16 | 14 / 16 | 2 / 1 |
| W + candidate word loops (U) | 29.75% / 30.22% | 4/16 | 12 / 13 | 4 / 3 |
| W + peak memory (M) | 8.63% / 8.13% | 12/16 | 8 / 9 | 2 / 1 |
| W + H + M | 8.63% / 8.13% | 12/16 | 4 / 5 | 2 / 1 |

Adding H to the memory-priced clock corrected four false accepts on each guest. The narrow solver using a 32-bit arithmetic intermediate and the narrow register-carry solver stayed 21–30% underestimated across both sizes and both guests. At the 1.25× limit on each size, the register-carry program received a predicted AC while all three native requests timed out. Against the W baseline, the combined score introduced zero new incorrect request-level decisions. Charging every candidate word loop produced six new incorrect requests per guest. All native outcomes and all model outcomes were unanimous within their respective bounded triplicates. The all-16 time and verdict qualification failed on both boots. [Public workload, input and ELF identities](../gce-v13-edit-envelope/) · [Compiler-controlled feedback study](https://github.com/seo-rii/durante/pull/150)

## Where each value came from

The 832 public HTTP receipts came from the preceding envelope study. This transfer reuses all of them: each public guest handled 416 native-authoritative requests with completed v13 shadow measurements. Only the initial five two-row native times and shadow scores per input set the scale. The eight alternative solvers ran three ample requests and three at each of seven actual deadlines on each of two inputs. Ample runs supply the native time errors. Bounded requests supply the observed native AC or CPU timeout, including censored timeouts. [Primary HTTP receipts](../gce-v13-edit-envelope/evidence/primary.tar.gz) · [Repeat HTTP receipts](../gce-v13-edit-envelope/evidence/repeat.tar.gz)

Two fresh Milan guests measured the external diagnostic on the ten original ELF files and the exact two public input byte streams. Each guest ran all 20 pairs once with the ordinary meter and twice with the additional probe, for **120 new standalone executions and zero new HTTP requests**. Every run used CPU 1, one thread per core and the original answer hash. Both diagnostic modes agreed on all eight ordinary instruction/REP counters within each case. The H and U counts agreed within and across guests. External counts apply only to these recorded ELF/input pairs. The public worker supplied the unrounded instruction/REP work and its own peak shadow memory on each request. The transfer combines measurements collected in different executions. [Primary probe data](evidence/primary.tar.gz) · [Repeat probe data](evidence/repeat.tar.gz) · [Guest identities and resource cleanup](evidence/cloud.json)

H is the count of visits to recognized 16-bit loops whose load addresses the preceding iteration's store and has a static data path to the value stored. U counts all candidate narrow loops. Both counts were 7,739,200 on the smaller input and 19,722,752 on the larger input for the original 16-bit table and its 32-bit arithmetic variant. The explicit register-carry solver had the same U and H of zero. A previous Durante calibration supplied a fixed price of 111848771233/4471864320 work units per visit. M is the completed public shadow's peak memory in KiB. Its independent price of 1175226461307/637514648 came from the earlier public full-table/two-row calibration. For each anchored model, the prediction is the current request score times the median initial two-row native time, divided by the median of the five initial two-row scores on the same input and boot. Both coefficients and all six comparisons were registered before the two new counter guests. The public outcomes had already been recorded. [Feedback price and rules](https://github.com/seo-rii/durante/blob/ebc512c6f714fdfd38d07030a56d299c9319e73b/experiments/capacity_misses/narrow_feedback/README.md) · [Memory price](../gce-v13-edit-memory/README.md)

## Reproduce

From this directory use Python 3.11 or newer.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

With both original archives, rebuild the registered diagnostic input package and recompute every HTTP request digest including the submitted binary.

```sh
python3 -B prepare.py /path/to/narrow-feedback.tar.gz /path/to/edit-envelope.tar.gz /tmp/new-feedback-transfer.tar.gz
python3 -B replay.py --verify --probe-payload /tmp/new-feedback-transfer.tar.gz --public-payload /path/to/edit-envelope.tar.gz
```
