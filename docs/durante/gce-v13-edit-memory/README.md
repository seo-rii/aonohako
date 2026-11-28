# Can peak shadow memory improve edit-distance clock accuracy?

Adding a frozen price per KiB of shadow memory cut the median timing error from **17.04% to 7.49%** on one guest and from **17.70% to 7.03%** on the other. At a 1.25× deadline it corrected the verdict for the existing 32-bit full-table solver on both new inputs. The held-out 16-bit solver still received false accepts at 1.25× on all four input/guest combinations. The candidate failed the preregistered all-eight accuracy requirement. Production judging continues to use its existing authority settings. [Frozen protocol](https://github.com/seo-rii/aonohako/commit/0cc671ae20f2d018765abb2ec049bfed663ec6f9) · [Exact results](results.json)

| Clock | Median absolute relative error, primary / repeat | Ample pairs within ±20%, per guest | False accepts, per guest | False timeouts, per guest |
| --- | ---: | ---: | ---: | ---: |
| Sealed v13 estimate | 155.76% / 159.69% | 2/8 | 0 | 24 |
| Work scaled to the local two-row reference | 17.04% / 17.70% | 4/8 | 11 | 2 |
| Work + shadow memory, scaled to the same reference | 7.49% / 7.03% | 6/8 | 8 | 2 |

Each guest handled 184 ordinary public HTTP requests. The 48 bounded cells per guest cover two sizes, four alternatives and six deadlines. All three native outcomes and all three estimates agreed within each cell for their respective method. The candidate introduced zero new wrong cells against the work-only point. Three false accepts were corrected per guest, all involving the original full-table implementation. At 1.25× the actual limits were 13 / 12 ms on the smaller input and 44 / 44 ms on the larger one. Native timeout CPU is censored, so the percentage accuracy figures use only ample, output-checked native completions. [Primary receipts](evidence/primary.tar.gz) · [Repeat receipts](evidence/repeat.tar.gz)

## Calibration and independent inputs

The price uses ten earlier public HTTP responses. On the primary guest of the earlier study, the first five two-row and first five full-table runs on the 3,072-by-5,120 input yielded these separate medians. W counts instructions plus REP bytes from the completed v13 shadow and M is the shadow response's recorded `memory_kb` in KiB. [Original public receipts](../gce-v13-edit-distance/evidence/primary.tar.gz)

| Training solver | Native CPU ns | W | M, KiB |
| --- | ---: | ---: | ---: |
| Two rows | 21,608,000 | 284,456,146 | 5,552 |
| Full 32-bit table | 30,391,000 | 291,302,009 | 66,816 |

Matching the ratio of these two native medians yields an exact price of 1175226461307/637514648 work units/KiB, approximately 1,843.45. For each new input and boot, five initial two-row runs provide the native reference time and the W and M reference medians. Each alternate request's estimate is reference time multiplied by its (W + price × M) divided by the reference (W + price × M). The work-only point uses the same calculation with a zero price. The second guest reversed the schedule. Both independent Milan VMs ran with CPU affinity and cpuset fixed to CPU 1, one hardware thread per core, and zero reported steal ticks. All VM and boot disk deletions returned 404 and both temporary keys were removed. [Registration](registration.json) · [Infrastructure receipts](evidence/infrastructure.json)

The new inputs had lengths 2,048 × 3,136 and 4,096 × 6,400 and used separate seeded generators. Four existing executable hashes matched the earlier study. The fifth implementation stores bounded distances in a 16-bit table on both new inputs. It uses a wider fallback above 65,535 and also differs from the original signed-int solver in index and intermediate arithmetic. All solvers used the same edit-distance answers from an independent bit-vector recurrence. [Registered input and executable identities](plan.json) · [Narrow-table source](narrow_table.cpp)

| Held-out solver | Candidate error, smaller input, primary / repeat | Candidate error, larger input, primary / repeat |
| --- | ---: | ---: |
| Full 32-bit table | −4.11% / +3.15% | +4.04% / +4.29% |
| Full 16-bit table | −62.19% / −61.68% | −63.26% / −63.60% |
| One row | +6.00% / +6.77% | +5.75% / +5.51% |
| Antidiagonal | −8.98% / −7.29% | −9.53% / −11.58% |

## What this measurement can distinguish

Across both guests, the larger input's 32-bit table yielded 107,912–108,212 KiB in its ample shadows. The 16-bit table yielded 56,572–56,712 KiB and took roughly 119 ms natively, compared with 47 ms for the original solver. The shadow metric is an OS-reported peak footprint of an instrumented execution. Identical input and ELF can produce different peak readings. The larger 32-bit case varied by 300 KiB across three ample primary repeats. These observations do not measure first-touch page counts, cache misses, or the CPU cost of page faults. Neither memory width nor peak footprint alone explains the runtime difference. [Per-cell work, memory and native CPU ranges](results.json)

A post hoc bound quantifies the remaining gap. Take all nine pairs of ample narrow/wide runs for each input and boot. The greatest possible narrow/wide score ratio with any nonnegative weights on W, M and a common constant is at most **1.042225**. This follows by bounding the ratio separately for each positive coordinate and taking the largest bound. Across all four panels, the smallest native ratio exceeds **2.2124**. Two estimates both within ±20% would require a score ratio at least 0.8/1.2 times the native ratio, which exceeds **1.4749**. No choice of those weights can meet both tolerance bands on these observations. The exact ratios in the replay are separate from the frozen qualification. [Exact bounds](results.json)

## Replay

Run in this directory with Python 3.11 or newer.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

A hash-matched archived overlay enables reconstruction of every serialized held-out HTTP request. To rebuild it, first generate the earlier overlay and then this study's overlay with a matching GNU C++ toolchain. Use fresh destination paths.

```sh
python3 -B ../gce-v13-edit-distance/prepare.py /tmp/edit-original.tar.gz
python3 -B prepare.py /tmp/edit-original.tar.gz /tmp/edit-memory.tar.gz
python3 -B replay.py --verify --payload /tmp/edit-memory.tar.gz
```
