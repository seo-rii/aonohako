# Public CPU forecasts from two frontier loop counts

On a sealed Aonohako worker, the executable-specific queue and fill estimate was within ±20% of independent native CPU for **9/12 inputs on the first Milan boot and 7/12 on the second**. On two standalone Durante boots the same twelve estimates reached 10/12 each. All predictions used the previously fitted prices and the exact static BFS executable. All 144 public requests returned the registered answer with native AC. [Frozen public protocol](https://github.com/seo-rii/aonohako/commit/499afd183072929ac37462eca6482d17afd60d39) · [Standalone comparison](https://github.com/seo-rii/durante/pull/168) · [Public results and individual timings](results.json)

| Frozen forecast | Inputs priced per boot | Within ±20%, first / second | Median absolute error | Worst absolute error |
|---|---:|---:|---:|---:|
| Queue and measured fill visits, five-control interpolation | 12 | 9 / 7 | 13.86% / 14.84% | 33.08% / 27.91% |
| Queue visits and array length, eight-observation affine fit | 12 | 5 / 5 | 22.13% / 22.20% | 38.73% / 34.79% |
| Historical queue visits only | 12 | 7 / 5 | 18.08% / 25.65% | 57.14% / 53.74% |
| Public shared cycles and bytes | 12 | 4 / 3 | 33.45% / 33.40% | 48.33% / 50.31% |
| Public instruction and REP prices | 12 | 1 / 0 | 87.42% / 82.97% | 123.06% / 118.19% |

## What the worker and the standalone estimator measured

Each public boot served three ordinary native-only requests and three native-authoritative observation requests for each input. The reference is the median CPU time of the three native-only requests. The observation arm returned the counters needed to price both public clocks on every one of its 72 requests across both boots. Caller elapsed time for observation was 3.28× and 3.19× native-only. This ratio covers the public worker's existing v13 diagnostic replay. The service's default configuration and native verdict authority are unchanged. [Public worker and request registration](registration.json) · [First public capture](evidence/primary.tar.gz) · [Second public capture](evidence/repeat.tar.gz)

The two loop counts come from the separate standalone profiler. For every input we verified the exact ELF, stdin and accepted stdout SHA-256, both primary standalone histograms, and a fresh execution of Durante's single-input CLI. All twelve CLI receipts matched both site counts and the interpolated estimates exactly. The fill counts were 9,232, 46,095 and 119,821 at scales 3, 15 and 39, all inside the five controls. No public or standalone holdout time was used to fit a price. The CLI runs the registered BFS ELF and requires its matching runtime and profiler. [Twelve fresh CLI receipts](evidence/input-estimates.json) · [Original standalone registration](evidence/standalone-registration.json) · [Original primary histograms](evidence/standalone-primary.tar.gz) · [CLI source](https://github.com/seo-rii/durante/blob/bcc33cdeea0f8e4c2e687d34fc108b0123579531/experiments/frontier_fill_clock/estimate_input.py)

| Coin inventory | Queue visits at each size | Within ±20%, first / second | Forecast at scale 39 | Native median at scale 39, first / second |
|---|---:|---:|---:|---:|
| Two-coin | 156 | 3/3 / 3/3 | 2.942 ms | 2.671 / 2.726 ms |
| Lattice | 9,678 | 3/3 / 2/3 | 2.960 ms | 2.770 / 2.710 ms |
| Scattered | 1,125,438 | 0/3 / 0/3 | 5.100 ms | 7.621 / 6.566 ms |
| Compact | 1,177,320 | 3/3 / 2/3 | 5.199 ms | 6.422 / 5.960 ms |

The scattered case was underestimated at all sizes on both boots. At the largest size, scattered executed fewer queue-site visits than compact and had the same fill count, yet its public native median was higher on both boots. The two counts cannot capture this ordering with the frozen prices. The optional shared-calibration hull accepted 18/36 receipts on each boot, giving six cells with all three receipts inside. The public shared forecast met ±20% in 2/6 and 1/6 of those cells. Coverage inside either interpolation range still requires direct checking against native CPU. [Signed errors by input](results.json) · [Shared calibration bounds](../gce-v13-coin-observe-transfer/README.md#restrict-a-forecast-to-the-shared-calibration-range)

Both private GCE guests used CPU 1 of separate AMD Milan instances, with SMT disabled. Two independent downloads matched the remote archive on each boot. Both VMs and their boot disks returned 404 after deletion, and both temporary SSH keys were removed. [Infrastructure and cleanup receipts](evidence/infrastructure.json)

## Replay

Run from this directory. The default replay checks the twelve archived single-input receipts, 24 standalone histograms, and both public operator CLI modes on all 72 completed public diagnostic observations.

```sh
python3 -B -m unittest -v test_fill
python3 -B replay_fill.py --verify
```

For independent verification from the published Durante checkout, pass its study directory. Add the registered runtime files to execute the single-input CLI for all twelve cases and verify byte-equivalent decoded receipts. The runner hashes the estimator source, registration, results, and raw standalone archive before using them. Rebuilding the optional public overlay also checks serialized request hashes.

```sh
python3 -B replay_fill.py --verify \
  --durante /path/to/durante/experiments/frontier_fill_clock \
  --registered-files /path/to/registered-frontier-runtime
python3 -B prepare_fill.py /path/to/corrected-controller /path/to/frontier /tmp/frontier-fill-public.tar.gz
python3 -B replay_fill.py --verify --payload /tmp/frontier-fill-public.tar.gz
```
