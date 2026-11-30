# Real judging time and visited-array locality in a breadth-first search

The queue-and-miss estimate was within ±20% of independent public native CPU for **17/18** inputs on the first pinned Milan boot and **17/18** on the second. The previous queue-and-fill estimate reached 13/18 and 11/18. All six models were frozen before public collection. [Preregistered comparison](protocol.md) · [Individual samples and pair differences](results.json)

| Forecast | Priced, first / repeat | Within ±20%, first / repeat | Median absolute error | Worst absolute error |
|---|---:|---:|---:|---:|
| Queue visits and simulated visited-array misses | 18 / 18 | 17 / 17 | 5.74% / 7.66% | 26.72% / 23.70% |
| Queue visits, fitted on the same 28 cases | 18 / 18 | 14 / 16 | 14.17% / 12.73% | 26.37% / 22.25% |
| Queue visits and rejected neighbors | 18 / 18 | 18 / 18 | 6.60% / 6.98% | 16.34% / 15.11% |
| Historical queue and fill baseline | 18 / 18 | 13 / 11 | 16.16% / 14.17% | 28.75% / 25.61% |
| Public shared cycles and bytes | 18 / 18 | 7 / 4 | 28.91% / 31.61% | 45.40% / 43.42% |
| Public instruction and REP prices | 18 / 18 | 7 / 8 | 27.30% / 25.62% | 130.52% / 117.66% |

Charging rejected neighbors reached **18/18** on both boots using counts already present in the original branch histogram. The simulated-miss estimate missed the same narrow-forward input at scale 41 both times. Its 4.421 ms forecast exceeded the native medians of 3.489 and 3.574 ms. The six native-only times, in request order, were 4.244, 3.489 and 3.343 ms on the first boot, then 3.457, 3.574 and 5.226 ms on the second. Each boot had samples on both sides of a 4 ms illustrative boundary applied retrospectively. All requests used the registered 1,000 ms CPU limit. The equivalent standalone study placed 18/18 cases within ±20% for simulated misses and 17/18 for rejected neighbors on both boots. [Standalone estimates and protocol](https://github.com/seo-rii/durante/pull/170)

## Reversing the same denominations

Forward and reverse inputs at the same width and scale have identical queue visits, eligible visited-byte reads, fill counts and unreachable answers. Reversing the coin list changes the traversal order while holding these counts fixed. Differences below subtract the forward value from the reverse value. Native values are medians of three independent native-only requests on each boot. The simulated-miss prediction is identical across boots. [Frozen per-input counts, prices and forecasts](protocol.json)

| Inventory | Scale | Shadow misses, forward / reverse | Predicted difference | Native difference, first / repeat | Native ranges disjoint, first / repeat |
|---|---:|---:|---:|---:|---:|
| narrow | 2 | 5,627 / 5,627 | +0.000 ms | +0.209 / +0.264 ms | no / yes |
| narrow | 11 | 78,333 / 94,292 | +0.036 ms | +0.069 / +0.009 ms | no / no |
| narrow | 41 | 245,572 / 206,344 | -0.090 ms | +1.293 / +0.944 ms | no / no |
| wide | 2 | 292,026 / 214,634 | -0.177 ms | -0.095 / -0.126 ms | no / no |
| wide | 11 | 282,626 / 279,904 | -0.006 ms | +0.686 / -0.172 ms | no / yes |
| wide | 41 | 293,075 / 253,262 | -0.091 ms | +0.354 / +0.554 ms | no / no |

The simulated-miss estimate matched the sign of the native difference in 2/6 pairs and 3/6 pairs. Native ranges were disjoint in 0/6 pairs and 2/6 pairs. A predicted tie counts as agreement only when the native medians tie. Under the standalone counting convention, which excludes predicted ties, agreement was 2/5 and 3/5. The standalone criterion for a gain over the queue-only refit requires both more cases within ±20% and lower median error. The public results met that criterion across both boots.

## What was measured

Each of the 18 inputs received three native-only requests and three native-authoritative observation requests per boot. All 216 public requests returned native AC with the registered answer. All 108 public secondary measurements completed. The public worker supplied instructions, REP traffic, bound cycles and nominal operand bytes. Diagnostic replay took 3.43× and 3.27× the native-only caller time. [Primary public capture](evidence/primary.tar.gz) · [Repeat public capture](evidence/repeat.tar.gz)

The optional shared-calibration hull admitted 54/54 and 54/54 receipts. All three receipts were inside in 18/18 and 18/18 cells. The shared price was within ±20% for 7 and 4 of those cells.

The four executable-specific forecasts use measurements made separately on the matching static ELF, stdin and expected output. The locality observer watches the single visited-byte read and models an initially empty 512-slot direct-mapped cache with 64-byte array-relative lines. Its frozen prices are 1.76021 ns per queue visit and 2.28268 ns per simulated miss, in addition to the historical fill-based startup. Each input's two raw histograms and two locality receipts must match its preregistered counts. The estimate applies to this executable. Native CPU determines the verdict. [Standalone registration](evidence/standalone-registration.json) · [Repeated source profiles](evidence/standalone-primary.tar.gz)

Both independent private GCE instances used CPU 1 on AMD Milan with SMT disabled. The runtime and controller hashes match the earlier public panel. Two downloads of each raw archive matched the remote digest. The VM and its boot disk returned 404 after deletion on both boots. Both temporary SSH keys were removed. [Infrastructure and cleanup evidence](evidence/infrastructure.json)

## Replay

From this directory, reproduce both public captures, the 72 standalone profiles, each frozen per-input forecast and the six matched contrasts on each boot. Optional source verification compares both standalone result sets to the public preregistration. Rebuilding the public overlay requires the exact static solver and corrected controller.

```sh
python3 -B -m unittest -v test_locality
python3 -B replay_locality.py --verify
python3 -B replay_locality.py --verify --durante /path/to/durante/experiments/frontier_locality_clock
python3 -B prepare_locality.py /path/to/corrected-controller /path/to/frontier /tmp/frontier-locality-public.tar.gz
python3 -B replay_locality.py --verify --payload /tmp/frontier-locality-public.tar.gz
```
