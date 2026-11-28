# Two reference solutions for edit-distance timing

On two independent CPU-pinned Milan guests, calibrating v13 to the two-row edit-distance reference reduced false timeouts from 14 to two out of 20 bounded cells on each guest. Adding a full-matrix reference widened the prediction interval, deferred four previously correct accepts per guest, and kept both false timeouts. All four clocks failed the preregistered two-sided qualification criterion. The public API returned the native verdict in all 208 requests. [Prospective registration](https://github.com/seo-rii/aonohako/commit/ecc2b106147f097d9f92b11e3c50a6cf16c41a0d) · [Per-guest data and results](results.json)

| Diagnostic clock | Correct AC | Correct TLE | False TLE | Deferred |
| --- | ---: | ---: | ---: | ---: |
| Basic v13 | 0 | 6 | 14 | 0 |
| Two-row point calibration | 12 | 6 | 2 | 0 |
| Interval from five two-row controls | 12 | 6 | 2 | 0 |
| Interval from ten two-row and full-matrix controls | 8 | 6 | 2 | 4 |

Each row is for one guest. The repeat guest produced the same counts. All three actual native verdicts agreed within every bounded cell. The full-matrix reference raised the interval's upper endpoint. That helped the interval contain the ample native median for antidiagonal traversal in both orientations. The one-row solver was faster per unit of counted work than either reference, so its ample time still fell below the lower endpoint. Both remaining false timeouts occurred on that solver at 1×. [Primary archive](evidence/primary.tar.gz) · [Repeat archive](evidence/repeat.tar.gz)

## Workload and schedule

Four standard C++20 submissions compute Levenshtein distance with unit edit costs. The two references store two rows or the entire matrix. The held-out implementations update one row in place or process antidiagonals. Each visits all 15,728,640 interior cells. The two inputs swap strings of lengths 3,072 and 5,120. A separate bit-vector implementation returned 3,677 in both directions. Swapping the inputs changes the working set while preserving the mathematical answer. [Source](edit.cpp) · [Inputs and ELF hashes](plan.json)

All four roles used the same sealed runtime, controller and empty case registry. The existing HTTP collector uses one reference per problem label. A second label identifies the full-matrix control. On each orientation both labels received identical stdin and expected output. Five ample requests per reference preceded any held-out run. All candidate intervals use the observed *paired* native CPU time divided by shadow time in each reference request. The point control uses the ratio of the two-row medians. Three final requests per reference measure drift. No held-out run contributed to the calibration.

The alternatives each ran three times with an ample limit and three times at each of 0.75×, 1×, 1.25×, 1.5× and 2× the two-row native reference median, rounded up to whole milliseconds. Each guest used CPU 1 with one thread per core. The recorded kernel exec traces locate the native and shadow children there. Both VMs and boot disks returned 404 after the run, and the temporary keys were removed. [Protocol](protocol.json) · [Platform and cleanup](evidence/infrastructure.json)

## Replay

Run in this directory with Python 3.11 or newer.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

To rebuild the binaries and verify every serialized request hash, supply the registered GCC 12.2.0 static link environment and a fresh output path. Preparing the overlay also regenerates the plan and registration. [Registration](registration.json)

```sh
python3 -B prepare.py /tmp/edit-distance-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/edit-distance-overlay.tar.gz
```
