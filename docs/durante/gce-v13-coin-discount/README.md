# Correcting the live coin clock at 17 ms

The historical lower clock stopped the large accumulator in flight on all 14 trials at 17 ms. Eleven independent native controls accepted. A lower work price calibrated on earlier ample runs sent all 14 cases to an actual native fallback. The two native executions agreed in 9 of 14 trials. The candidate therefore removed the direct false timeouts by deferring the decision. On the ordinary 32-cell grid it still directly issued 30 accepts and 18 in-flight timeouts per guest, all correct. [Frozen plan](https://github.com/seo-rii/aonohako/commit/9e103c4b4aa3a2a313b3f2bb7e47166e5eb129b7) · [All decisions and disagreements](results.json)

| Ordinary grid, per guest | Historical | Corrected |
| --- | ---: | ---: |
| Direct AC / in-flight TLE | 30 / 24 | 30 / 18 |
| Incorrect direct decisions | 0 | 0 |
| Native fallbacks | 42 | 48 |
| CPU cost relative to independent native control, primary / repeat | 6.75× / 6.78× | 6.99× / 7.01× |

The corrected clock retained 48/54 direct decisions on each guest. It deferred the coin-first solver at the 5 ms small-input and 9 ms large-input deadlines, three repetitions each. Its grid CPU cost, counting the instrumented run and each separate native fallback, increased 3.57% and 3.40%. Each guest independently met the registered accuracy and bidirectional issuance criteria. The criteria apply to the two registered inputs and four C++20 executables. [Grid protocol](protocol.json) · [Public request code](../gce-v13-coin-live/coin_panel.py)

## Calibrating a lower price

The original interval charged at least 0.06927363 ns for each instruction or requested REP byte, using the minimum of 33 ample native/work pairs. The next live study provided 48 more ample pairs from four programs, two inputs and three repetitions per guest on two guests. We grouped those 48 by identical input and solver across both boots. The smallest observed min/max price ratio was 0.817289 for small-input coin-first. Multiplying the minimum across all 81 observations (0.06350896 ns/work) by this ratio allows one more observed proportional downward change before enforcing a timeout. Rounding down to a millionth produced **10381/200000 ns/work**. This empirical margin has no guaranteed coverage on future runs. [Original 33 observations](../gce-v13-coin-reuse/evidence/primary.tar.gz) · [Two earlier training guests](../gce-v13-coin-live/evidence/infrastructure.json) · [Exact computation](prepare.py)

The historical and corrected arms used the same upper work price, native fallback, public CPU/wall guards of 120/170 seconds, and immutable controller, worker and solver executables. Only the lower enforcement price changed. On the six earlier ample large-accumulator counts, the historical price implied 17.532 ms, the new minimum without the margin implied 16.073 ms, and the buffered price implied 13.136 ms. Merely updating the minimum would already put the 17 ms deadline above that work estimate. The extra margin also puts 16 ms above it. The bounded and focused verdicts supplied no prices. [Exact coefficients and binary hashes](plan.json)

## The boundary on fresh boots

Each cell in the table represents seven trials per independent guest. A clock cutoff produces a direct TLE, while a completed work count above the unchanged upper-price acceptance bound triggers another ordinary native run. Native controls and fallbacks have identical request bodies and distinct captured process IDs.

| Deadline | Native controls AC / TLE, primary · repeat | Historical direct TLEs | Corrected native reruns | Rerun vs. independent native disagreements |
| --- | --- | ---: | ---: | ---: |
| 16 ms | 1/6 · 0/7 | 14 | 14 | 3 |
| 17 ms | 6/1 · 5/2 | 14 | 14 | 5 |
| 18 ms | 7/0 · 7/0 | 0 | 14 | 0 |

At 17 ms the corrected arm's CPU cost increased 18.75% and 18.79% on the two guests. Across all 117 trials per guest, including the 21 deliberately focused trials, the CPU increase was 5.55% and 5.44%. The two arms were rotated within each trial and had independent fallbacks. Both new CPU-1-pinned Milan guests produced 469 public requests. The targets span two previously studied inputs, so this is a repair retest on fresh hardware instances. [Primary receipts and kernel traces](evidence/primary.tar.gz) · [Repeat receipts and kernel traces](evidence/repeat.tar.gz) · [Guest cleanup](evidence/infrastructure.json)

## Reproduce

Run in this directory with Python 3.11 or newer.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

The shared paired-receipt verifier also checks serialized request-body hashes when supplied the exact overlay. Rebuild it from the original four-solver coin overlay, preserving each source executable.

```sh
python3 -B prepare.py /path/to/coin-live-overlay.tar.gz /tmp/coin-discount-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/coin-discount-overlay.tar.gz
```
