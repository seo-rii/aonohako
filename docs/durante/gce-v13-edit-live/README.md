# A live edit-distance clock with a native fallback

On each of two CPU-pinned Milan guests, the v13 work clock directly decided 93 of 168 trials. All 57 accepts and 36 timeouts agreed with independent native executions. Every one of those timeouts stopped an ongoing instrumented execution. The other 75 trials made a separate, ordinary native HTTP request to decide the result. The combined path agreed with the native comparison in 167/168 and 168/168 trials. [Frozen protocol](https://github.com/seo-rii/aonohako/commit/b130979a5a598dca08a6d90755ba22079624fb78) · [Per-cell results](results.json)

| Outcome | Primary | Repeat |
| --- | ---: | ---: |
| Incorrect accepts from the lower clock used alone | 42 | 42 |
| Direct meter decisions agreeing with native | 93/93 | 93/93 |
| Actual native fallbacks agreeing with the independent native comparison | 74/75 | 75/75 |
| Directly decided input/solver/deadline cells | 31/56 | 31/56 |
| Sum of instrumented and fallback CPU / sum of comparison CPU | 3.48× | 3.51× |
| Median of that CPU ratio across trials | 4.17× | 4.15× |

The only disagreement was on the larger input at 37 ms. The ordinary native comparison of the original full-table solver took 37.822 ms and timed out. Its separately executed native fallback completed at 36.983 ms and returned AC. No fallback reused the comparison response. The CPU cost above counts the optional second execution and excludes the independent comparison. It measures scheduled target CPU. [Primary request and process evidence](evidence/primary.tar.gz) · [Repeat request and process evidence](evidence/repeat.tar.gz)

## Decisions on real executions

From 34 earlier, output-checked completions on the primary guest in the public edit-memory study, registration froze the least and greatest observed native nanoseconds per unit of W. W is instructions plus requested MOVS and STOS bytes. The limits were 9, 15, 24 and 48 ms on the fresh 2,400 × 3,552 input, and 22, 37, 58 and 116 ms on the fresh 3,600 × 5,800 input. They came from historical two-row CPU per cell, using the registered factors and rounding up to whole milliseconds. Neither new host contributed to calibration. [Earlier calibration receipts](../gce-v13-edit-memory/evidence/primary.tar.gz) · [Prices, inputs and executable hashes](plan.json)

1. The isolated public controller and worker register the exact two inputs, limits and lower clock. An explicit judging request enforces the lower price inside the measured execution. A verified crossing returns a Durante TLE. The outer CPU and wall limits are 120 and 170 seconds.
2. On an output-checked AC the caller multiplies the completed W by the upper price. It issues the AC if that product fits the submitted deadline, including equality.
3. For any remaining completion the caller sends a fresh ordinary native request with the original limits and returns its verdict. An additional native request for each trial supplies an independent comparison. The controller uses explicit selection so both ordinary requests run natively. [Guest implementation](guest.py) · [Exact arithmetic and request settings](panel.py)

The panel used two-row and full-table edit distance, 16-bit and 32-bit matched compiler controls, and a bit-vector solution. Each solver ran three times at every input and deadline. The six scalar DP solvers had the same route counts on each guest. Each supplied six direct timeouts, six direct accepts and twelve fallbacks. The bit-vector solver supplied 21 direct accepts and three fallbacks. Its outputs were also compared with scalar dynamic programming on 1,451 local executions including byte-valued strings, empty inputs and lengths around machine-word boundaries. [Bit-vector implementation](bit-vector.cpp) · [Matched solver registration](https://github.com/seo-rii/durante/commit/7ac5f13625c2fd5cdaefcf2d0790cf61cc288387)

Across 822 public HTTP requests, the kernel trace identifies every worker target on CPU 1, including a distinct target PID for each conditional fallback. The test passed its direct-issuance criterion on this panel of correct C++20 implementations. The policy combines a real deciding clock and a caller-side fallback on two private test guests. Other submissions and verdict types require separate evidence. Production controller exports continue to use their existing native routing. [Registration and guest cleanup](evidence/infrastructure.json)

## Replay

Run the following commands in this directory with Python 3.11 or newer. The verifier checks both public archives, recomputes the historical prices and deadlines, and reconciles every clock stop, output, native fallback and CPU receipt.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

The exact overlay also enables verification of the serialized request bodies and executable bytes. Rebuild it from the registered matched-width archive with the compiler specified in the plan and a fresh output path.

```sh
python3 -B prepare.py /path/to/durante-edit-width.tar.gz /tmp/edit-live-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/edit-live-overlay.tar.gz
```
