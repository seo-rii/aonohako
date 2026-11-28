# Calibrating the public v13 clock with a reference on the same contest input

Scaling v13 by the native time of a reference solution reduced the median absolute time error on both CPU-pinned Milan guests. The repeat guest exposed a new false accept at a 12 ms deadline. The candidate failed the predeclared requirement for judging. All 184 HTTP responses returned the native verdict to the caller. [Frozen protocol](protocol.json) · [Exact results](results.json)

| Independent guest | Median absolute time error over 8 alternatives, raw → scaled | Correct bounded cells, raw → scaled | False timeouts, raw → scaled | False accepts, raw → scaled | Mixed native cells |
| --- | ---: | ---: | ---: | ---: | ---: |
| Primary | 85.03% → 18.95% | 7 → 13 of 15 | 8 → 2 | 0 → 0 | 1 |
| Repeat | 81.81% → 16.78% | 7 → 13 of 16 | 9 → 2 | 0 → 1 | 0 |

The clearest regression was the table-based maximum-weight independent set solver on a path of 2,097,152 vertices. All three native runs timed out at 12 ms on the repeat guest. The raw estimate was 18.284 ms, and applying the rolling solver's scale of 0.6358 gave 11.625 ms. The table solver's separate ample-limit native median was 13.525 ms. On the primary guest the deadline rounded up to 11 ms, and both clocks timed out the same solver. Conversely, divide-and-conquer maximum subarray still had a **66–96%** time overestimate after scaling while producing correct bounded timeouts throughout. Timing accuracy and verdict agreement answer different questions. [Per-solver errors and deadlines](results.json) · [Repeat HTTP data](evidence/repeat.tar.gz)

| Guest | Input size | Median absolute error, raw → scaled | Maximum subarray native reference, before / after (ms) | Weighted path native reference, before / after (ms) |
| --- | ---: | ---: | ---: | ---: |
| Primary | 2,097,152 | 66.40% → 21.69% | 12.542 / 12.283 | 10.955 / 11.195 |
| Primary | 16,777,216 | 100.53% → 16.22% | 81.029 / 80.744 | 72.746 / 73.638 |
| Repeat | 2,097,152 | 65.73% → 15.53% | 12.232 / 12.381 | 11.345 / 11.112 |
| Repeat | 16,777,216 | 98.86% → 17.78% | 82.460 / 81.176 | 72.414 / 72.434 |

## How a cell was measured

The panel uses six registered C++20 executables. Maximum subarray compares prefix minima and divide-and-conquer with Kadane's algorithm. Maximum-weight independent set on a path compares a difference recurrence and a full table with a rolling recurrence. Each family uses the same generated input and independently computed expected output for all three solvers at each size. Runs include process startup, input generation, the algorithm and output. [Input and ELF identities](plan.json) · [Maximum subarray solvers](https://github.com/seo-rii/durante/tree/7716848a5dc3e6f81c100aa71d39b23ce14e6dc6/experiments/capacity_misses/maxsub_floor) · [Weighted path solvers](https://github.com/seo-rii/durante/tree/514c32af204575cd1206017fae4df548c896839e/experiments/capacity_misses/path_mwis)

On each guest, three ample reference requests set the scale to the median native CPU time divided by the median completed v13 estimate for that problem and size. Each alternative ran three times at a 3 s limit and three times at each of 1× and 1.5× the median native reference time, rounded up to whole milliseconds. Two final reference requests measured drift. Absolute errors compare the three ample native times and estimates by their medians. Bounded cells use the actual native and shadow response from each bounded request. Agreement counts exclude cells whose three native verdicts disagree. The ample runs give an independent measurement even when every bounded native request times out. The test covers two problem families on one CPU platform. [Schedule and deadlines](guest.py) · [Qualification rule fixed before collection](https://github.com/seo-rii/aonohako/commit/e35a61a75a259c6f0da5f4c619808613dd5bd64c)

Each guest ran the public controller and sealed v13 worker over loopback with an empty case registry. The systemd cpuset and process affinity both selected CPU 1, with one thread per core. The kernel trace recorded the native and instrumented execs on CPU 1 for every request. CPU 1 accumulated zero reported steal ticks over both panels. The first primary VM exited successfully, but the transferred archive failed its SHA-256 check. Its observations are excluded. A fresh primary guest ran the same registration. All three VMs and boot disks were confirmed deleted and the temporary keys removed. [Guest configuration and cleanup](evidence/infrastructure.json) · [Excluded attempt](evidence/incomplete-transfer.json)

## Replay

With Python 3.11 or newer, run these commands from this directory.

```sh
python3 -B -m unittest test_replay
python3 -B replay.py --verify
```

The replay checks both raw archives, their kernel traces, the registered schedule, rounded deadlines, sealed counter weights and diagnostics, completed native output, and each verdict. With the registered payload available, it also reconstructs the exact serialized HTTP request, including the executable, for all 184 hashes.

```sh
python3 -B replay.py --verify --payload /path/to/registered.tar.gz
```

To reconstruct that optional payload, run `prepare.py --help` for the required input and output paths. Supply the pilot bootstrap, controller, worker image, operator configuration and upstream solver archives matching the registered hashes. Select fresh output paths for the archive, plan and registration. [Payload manifest](registration.json) · [Pinned worker manifest](../gce-v13-judge-transfer/registration.json) · [Prior solver registrations](../local-v13-contest-shadows/evidence.tar.gz)
