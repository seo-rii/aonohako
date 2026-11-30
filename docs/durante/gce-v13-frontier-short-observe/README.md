# Public CPU time of a size-scaled breadth-first search

Increasing the visited array changed public CPU time even when the executable performed exactly the same number of coin checks. The four-input historical size price also overestimated the extra work on this panel. For a direct solution with six checks, increasing the array from 262,140 to 8,388,449 bytes raised the two native medians from **1.426 to 3.069 ms** and **1.257 to 2.963 ms**. Historical visits alone predicted 2.401 ms at both sizes. Adding array length predicted 1.551 ms at the smallest size and 8.941 ms at the largest. [Preregistration](https://github.com/seo-rii/aonohako/commit/ea73f836cc11ffba8fab954934c4b4b3902dbc9e) · [Full measurements](results.json)

| Frozen diagnostic estimate | Within ±20%, first / repeat | Median absolute error | Worst absolute error |
|---|---:|---:|---:|
| Shared cycles and bytes | 6/12 / 5/12 | 26.18% / 27.84% | 43.02% / 46.56% |
| Public instruction and REP prices | 2/12 / 2/12 | 89.16% / 89.03% | 192.86% / 189.87% |
| Previously fitted branch visits | 6/12 / 8/12 | 19.69% / 17.41% | 81.94% / 90.98% |
| Previous shared intercept, branch visits and array length | 6/12 / 4/12 | 26.42% / 31.50% | 191.34% / 208.67% |

## Same search, different visited-array sizes

All 144 ordinary public requests returned the registered answer and native AC. Each cell combines three native-only and three native-authoritative observation requests on each guest. Each family preserves the queue traversal, optimal answer and measured site count at all three sizes. For every scale, the target and every denomination increase by the same integer factor. The static C++ submission allocates one visited byte per amount from zero through the target. Each time in the table is a median of three independent native-only requests. [Twelve inputs and original prices](protocol.json) · [Native and secondary launch traces](evidence/primary.tar.gz)

| Inventory | Backward-branch visits | Scale 1, first / repeat (ms) | Scale 8 (ms) | Scale 32 (ms) |
|---|---:|---:|---:|---:|
| direct | 6 | 1.426 / 1.257 | 2.322 / 2.209 | 3.069 / 2.963 |
| sparse | 11,466 | 1.329 / 1.336 | 2.405 / 2.329 | 3.161 / 2.903 |
| mixed | 687,738 | 3.271 / 3.564 | 4.608 / 4.694 | 5.771 / 6.154 |
| dense | 1,572,282 | 4.071 / 4.113 | 5.128 / 5.108 | 5.800 / 5.847 |

The fixed-size price was 0.9094 ns per array byte, fitted before these public runs on four earlier standalone inputs. Arrays in this panel grow by 8,126,309 bytes between the smallest and largest sizes. That term alone contributes 7.390 ms to the forecast difference for each family. The observed public differences ranged from 1.567 to 2.590 ms across the eight family/boot pairs. A calibration covering the intended sizes and traversal patterns is needed to estimate that cost. The public worker reports cycles and nominal bytes. The loop forecasts use counts from the standalone ELF, joined by registered input, output and executable identity. [Standalone study](https://github.com/seo-rii/durante/pull/167) · [Original primary site records](evidence/standalone-primary.tar.gz)

## Interpolation and cost

All 72 secondary observations completed. On each boot, the optional shared-calibration filter accepted 21 of 36 receipts, covering all three receipts in 7 of 12 cells. The shared forecast was within ±20% in 5/7 and 4/7 of those cells and its worst accepted error was 43.02% and 46.56%. All three direct inputs and the two larger sparse inputs fell outside the training polygon. Being inside describes the observed counter pair. Operators still need native comparisons for the target executable. [Operator CLI](../gce-v13-coin-observe-transfer/README.md#restrict-a-forecast-to-the-shared-calibration-range)

Native plus observed replay cost 3.13× and 3.16× the native-only caller time. The public controller, sealed v13 worker and x86-64-v2 profile are identical to the earlier public observation study. Each private GCE Milan guest used CPU 1 with SMT disabled. Two independent downloads matched each guest archive. Both VMs and boot disks returned 404 after deletion, and both temporary SSH keys were removed. [Infrastructure receipts](evidence/infrastructure.json) · [Second public archive](evidence/repeat.tar.gz)

## Replay

From this directory, replay the two public captures, both repeated standalone profiles for every holdout, and the strict CLI checks. The optional source verification also binds the original Durante registration, results, historic coefficients, features and raw profile archive.

```sh
python3 -B -m unittest -v test_short
python3 -B replay.py --verify
python3 -B replay.py --verify --durante /path/to/durante/experiments/frontier_short_clock
```

The package builder accepts the frozen controller and static frontier ELF and requires both hashes to match before it writes the overlay. Use a fresh destination and compare every serialized request with its registered digest.

```sh
python3 -B prepare.py /path/to/corrected-controller /path/to/frontier /tmp/short-frontier-public.tar.gz
python3 -B replay.py --verify --payload /tmp/short-frontier-public.tar.gz
```
