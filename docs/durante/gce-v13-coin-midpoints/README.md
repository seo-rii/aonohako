# Closer public judge deadlines for two empirical timing intervals

The original interval issued **17 incorrect accepts across 18 intermediate deadline cells**. All 54 native executions in those cells timed out. Expanding only the upper endpoint from 1.2502 to 1.6141 deferred all 18 cells. At a looser deadline the expanded interval still issued an accept where native outcomes varied. It failed the registered two-guest qualification.

| Guest and interval | Correct AC | Incorrect AC | Issued AC on native-mixed | Deferred | Issued / cells |
|---|---:|---:|---:|---:|---:|
| Primary, original | 5 | 8 | 1 | 1 | 14 / 15 |
| Primary, expanded | 5 | 0 | 1 | 9 | 6 / 15 |
| Repeat, original | 6 | 9 | 0 | 0 | 15 / 15 |
| Repeat, expanded | 6 | 0 | 0 | 9 | 6 / 15 |

Each cell groups three public requests for one input, limit and guest. The original interval issued the eight primary errors at two base-17 cutoffs and all three intermediate cutoffs on each held-out family. Its nine repeat errors covered all three intermediate limits on all three families. Neither interval issued TLE on this panel.

| Input subset across two guests | Factor | Cells | Original issued | Expanded issued | Native verdicts in those cells |
|---|---|---:|---:|---:|---|
| Repeated base 17 | 2.25×, 2.5×, 2.75× | 6 | 5 | 0 | 6 TLE |
| Held-out bases 5 and 11 | 2.25×, 2.5×, 2.75× | 12 | 12 | 0 | 12 TLE |
| Repeated base 17 | 3×, 4× | 4 | 4 | 4 | 4 AC |
| Held-out bases 5 and 11 | 3×, 4× | 8 | 8 | 8 | 7 AC, 1 mixed |

The mixed cell occurred on the primary guest, with base 11 at 3× and a submitted CPU limit of 37 ms. The native judge returned one CPU TLE (37.513 ms) and two accepts (36.896, 36.961 ms). Both empirical intervals predicted AC on all three requests. On the repeat guest this family's initial reference median rose from 12.191 ms to 13.202 ms, moving its 3× limit to 40 ms. All three repeat native runs completed.

## Experiment

The [registration](https://github.com/seo-rii/aonohako/commit/12d251fe5081318d3e49ce3e0acf49f53ef3a8b6) fixed both candidate intervals before either new guest ran. The original endpoints come from 16 ample maximum-subarray and independent-set residuals. The expanded upper endpoint additionally uses the four ample residuals with base-2 and base-17 denominations in [the preceding coin study](../gce-v13-coin-interval/). The three new families respectively use the first six nonnegative powers of 17, 5 and 11. The target 2,097,169 and both static C++ solver hashes are fixed. Only base 17 repeats a training input.

Each of two independent private AMD Milan guests ran the unchanged v13 controller, worker and paired-reference collector on CPU 1 with one thread per core. Each guest submitted 78 public HTTP requests. Five initial coin-first reference completions per input determine both the native deadline and the reference-to-shadow scale. The three ample amount-first requests per input are separate from every bounded request. The diagnostic issues AC when its upper estimate is within the inclusive limit, TLE when its lower estimate exceeds the limit and otherwise defers to native. Both clocks are diagnostic, and all reported native outcomes come from the outer judge. The [evidence](evidence/infrastructure.json) records removal of both VMs, disks and guest-specific keys.

On the six new ample solver comparisons, the expanded upper endpoint covered both base-17 measurements and one base-11 measurement. Native-to-scaled ratios exceeded it on both base-5 guests (1.6704 and 1.6894) and on the primary base-11 guest (1.7242). These inputs test the cutoff policy on the registered solvers and Milan platform. They do not measure the frequency of errors in a contest population.

## Replay

Run from this directory with Python 3.11 or later:

```sh
python3 -B -m unittest -v test_replay
python3 -B replay.py --verify
```

Replay reconstructs the original training bounds and both interval policies from archived HTTP receipts, including CPU placement, native outcome and diagnostic engine identity. [results.json](results.json) contains each deadline, three native outcomes, raw v13 call, scaled point and both interval calls. To also reconstruct all 156 submitted request hashes from their ELF bytes, rebuild the compact overlay from the coin-reference artifact:

```sh
python3 -B ../gce-v13-coin-interval/prepare.py /path/to/coin-reference-overlay.tar.gz /tmp/midpoints-overlay.tar.gz --study .
python3 -B replay.py --verify --payload /tmp/midpoints-overlay.tar.gz
```
