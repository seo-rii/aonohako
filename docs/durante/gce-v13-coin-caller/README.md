# Caller latency of live minimum-coins judging

On both fresh AMD Milan guests, the adaptive coin clock reduced the caller's total wait by **5.7–5.8%** versus the corrected lower clock. Charged target CPU fell **12.3–12.8%**. The adaptive path still took **2.32–2.35×** the caller time of ordinary native judging. These are single-client loopback results for four immutable solvers and two held-out inputs.

| Guest | Arm | Caller total, 96 trials | Caller median / p95 | Charged target CPU | Sum of target wall receipts |
| --- | --- | ---: | ---: | ---: | ---: |
| Primary | Native | 12.54 s | 127.9 / 160.2 ms | 1.86 s | 1.95 s |
| Primary | Lower | 31.19 s | 319.9 / 531.1 ms | 12.74 s | 13.50 s |
| Primary | Adaptive | 29.41 s | 310.4 / 414.4 ms | 11.17 s | 11.85 s |
| Repeat | Native | 12.64 s | 128.7 / 157.1 ms | 1.86 s | 1.95 s |
| Repeat | Lower | 31.17 s | 320.8 / 527.8 ms | 12.74 s | 13.50 s |
| Repeat | Adaptive | 29.36 s | 307.3 / 414.9 ms | 11.11 s | 11.76 s |

On each guest both policies returned 30 direct accepts and 18 direct timeouts and deferred 48 cases. All direct results matched the independent ordinary native run. Across the two guests one of 32 distinct grid cells had both native AC and TLE, and both policies deferred every trial of that cell. Each policy had two disagreements between its native fallback and the independent native control across 96 pooled fallbacks. Both guests met the preregistered grid criterion.

Adaptive native fallbacks accounted for 6.30 s on the primary and 6.23 s on the repeat. Base64 encoding the binary once per arm took 0.25–0.27 s per 96 trials, under 1% of the adaptive total. The resulting 2,336,928-byte string still travels in every JSON request, including retries. Streamed target stdout ranged from zero to five bytes. This experiment identifies total public request and conditional retry costs. Isolating JSON encoding, worker setup, or transport within the request would require additional timestamps.

At the historical 17 ms cutoff both policies deferred all 14 trials. The adaptive caller total fell from 2.70 to 2.30 s on the primary and from 2.71 to 2.30 s on the repeat. Three of 14 adaptive native fallbacks and six of 14 lower-arm native fallbacks disagreed with their independently rerun native controls. The variability at this cutoff limits verdict agreement even when native executes both sides.

## Measurement

Each boot ran 96 prospective trials on two new inputs. Each trial compared three arms with the same static C++ executable, input, expected stdout and nominal deadline. The native arm used ordinary public judging. The baseline arm used the corrected lower Durante price. The adaptive arm used the upper price for the registered 4/3 and 2 deadline factors, with a native fallback on any upper-price timeout. Both arms started a separate ordinary native execution whenever their published routing rule deferred. Arm order rotated across trials and reversed on the repeat boot. Each boot also ran seven trials of the historical 17 ms accumulator boundary, reported separately.

The caller preloaded the raw 1,752,696-byte executable. For each arm its monotonic clock started before base64 encoding, included all JSON serialization, loopback HTTP, public controller and worker execution, reading the full streamed response, parsing stdout, and deciding the route. A fallback immediately reused the encoded artifact and submitted its own JSON to the public endpoint inside the same interval. The clock stopped after the arm returned its final result. Hashing and trace recording took place between arms. The measured interval excludes compilation, disk loading, server startup, remote client transport and queuing from concurrent users. The caller, controllers, workers and target executions shared CPU 1 of a single-thread-per-core N2D Milan guest. This measures a warm, single-concurrent-request judge.

The native controls and fallback processes were independent. Per-request receipts and kernel exec traces verify their PIDs and CPU placement. Charged target CPU sums the receipt's target CPU for the first clock and any fallback. Caller time uses the complete contiguous interval and includes work beyond the target. “HTTP” in the results includes JSON serialization and streamed receipt decoding. Base64 has its own timestamps. Setup and routing use the residual within the measured interval. Median and p95 use the nearest-rank definition. Cost ratios divide sums over matched trials, weighting each trial once.

For target 1,930,067 the optimal solution uses 7,343 coins, with deadlines of 7, 17, 26 and 51 ms. For target 3,310,033 the optimum is 647, with deadlines of 11, 29, 44 and 87 ms. An independent integer dynamic program reproduced both optima and the historical case. All four immutable solver binaries and both work prices came from the preceding coin study. Registration `d6b733ee20cf8bd9d106f74e252be308c95833d0` preceded collection.

## Replay

From this directory run the focused test and replay against the checked-in receipts.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

For submission-body verification, pass the guest overlay produced from the preceding study's exact registered archive.

```sh
python3 -B prepare.py /path/to/gce-v13-coin-early.tar.gz /tmp/coin-caller.tar.gz
python3 -B replay.py --verify --payload /tmp/coin-caller.tar.gz
```
