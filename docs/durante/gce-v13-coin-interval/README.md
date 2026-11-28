# When can a calibrated v13 estimate issue a verdict on a new coin input?

On each of two independent, CPU-pinned Milan guests the interval rule issued four correct accepts and deferred six of ten input/deadline combinations to native judging. A single reference-calibrated estimate falsely accepted both inputs at the 2× deadline on each guest. The interval deferred all four of those errors. Both guests met the preregistered verdict criterion. Every issued verdict was an accept at 3× or 4× the reference time. [Prospective registration](https://github.com/seo-rii/aonohako/commit/20660d2e2e6bd9dba1a79f8a4d70fbcdd735b233) · [Per-request results](results.json)

| Guest | Raw v13, correct / all | Scaled point, correct / all | Interval correct AC | Interval correct TLE | Incorrect issued | Deferred |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Primary | 7/10 | 8/10 | 4 | 0 | 0 | 6 |
| Repeat | 8/10 | 8/10 | 4 | 0 | 0 | 6 |

A cell represents three actual bounded HTTP requests on one input. All three native verdicts and all three interval actions agreed within every cell. The native judge timed out the amount-first submission on both test inputs at 1×, 1.5× and 2×, and accepted them at 3× and 4×. Each guest received 52 requests, including ample controls. The public API returned the native verdict for every request. [Primary receipts](evidence/primary.tar.gz) · [Repeat receipts](evidence/repeat.tar.gz)

## Where the interval missed the CPU time

| Guest | Denominations | Ample native CPU, ms | Scaled point, ms | Native / scaled point | Actual 2× limit, ms |
| --- | --- | ---: | ---: | ---: | ---: |
| Primary | Powers of 2 | 36.456 | 25.310 | 1.440 | 30 |
| Primary | Powers of 17 | 33.930 | 21.021 | 1.614 | 23 |
| Repeat | Powers of 2 | 37.170 | 25.700 | 1.446 | 30 |
| Repeat | Powers of 17 | 34.478 | 23.150 | 1.489 | 26 |

All four ample native medians exceeded the interval's upper endpoint. The verdict rule succeeded here because the chosen deadlines still separated the six deferrals from the four looser accepts. These results support the reported 40% decision coverage on these two inputs. They provide no evidence that the interval contains the absolute CPU time of a new submission or that this configuration can issue timeouts reliably. [Original training panel](../gce-v13-paired-reference/README.md) · [Prior work on relative-time intervals](https://github.com/seo-rii/durante/tree/3c1d770/experiments/capacity_misses/relative_intervals)

## Frozen rule and workload

For an alternative submission let the scaled point be its complete v13 estimate times the reference's median native CPU time divided by the reference's median v13 estimate. Only the five initial native/shadow reference pairs from the same input and guest enter that scale. To learn the lower and upper multipliers, we took the smallest and largest ratio of native CPU to scaled point across 16 ample problem/solver/size/boot observations from maximum subarray and weighted path. The exact multipliers were frozen before either held-out guest was created.

* An upper endpoint at or below the integer deadline issues AC.
* A lower endpoint strictly above the deadline issues TLE.
* A deadline inside the interval, including equality with the lower endpoint, defers to the native judge when the upper endpoint exceeds it.

The two exact coin-change executables run their nested loops in opposite orders. Prior work used the six powers of three. The test holds the target at 2,097,169 and substitutes six powers of two or six powers of seventeen. In either denomination system, replacing a full base's worth of a smaller coin by the next coin reduces the count, yielding an independent greedy oracle. The guest measured one coin-first reference and one amount-first alternative on each input. Three reference controls after each panel check end-of-run behavior. [Frozen schedule and release criterion](protocol.json) · [Registered binaries and inputs](plan.json) · [Coin-change solvers](https://github.com/seo-rii/durante/pull/142)

Both guests used the sealed v13 runtime and the same public controller with an empty case registry. Every native and instrumented exec was traced on CPU 1, with one thread per core. Both VMs and boot disks were removed and the temporary keys deleted. [Platform and cleanup receipts](evidence/infrastructure.json)

## Replay

Run these commands in this directory with Python 3.11 or newer. The verifier recomputes the 16 training ratios from archived HTTP responses, checks the input/ELF identities and schedules, then evaluates every request on both new guests.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

To check the 104 serialized HTTP request hashes as well, prepare the small registered workload overlay from the original coin overlay and pass it to the verifier. The build also regenerates the deterministic plan and registration. [Original overlay registration](https://github.com/seo-rii/aonohako/commit/1c1ec83409d5d725510e1685985ef2e9e9d6e6d5) · [New registration](registration.json)

```sh
python3 -B prepare.py /path/to/registered-coin-overlay.tar.gz /tmp/new-coin-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/new-coin-overlay.tar.gz
```
