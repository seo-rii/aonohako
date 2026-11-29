# Timing edit distance with fast and slow reference submissions

A two-reference timing interval issued **92 correct verdicts in 224 bounded cells** on two fresh CPU-pinned Milan guests. It deferred the other 132. All three observed native verdicts agreed in every cell, and the interval issued zero incorrect verdicts on all 672 bounded requests. The single-reference point prediction produced 42 incorrect cells. Five of the eight held-out programs were previously unseen matched-source implementations. [Preregistered protocol](https://github.com/seo-rii/aonohako/commit/d3ec17fe28035c964e43fc25d54bf6ea41608369) · [Raw results](results.json)

| Timing rule | Primary correct AC / TLE | Primary false AC / TLE | Primary deferred | Repeat correct AC / TLE | Repeat false AC / TLE | Repeat deferred |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fast reference point | 64 / 28 | 18 / 2 | 0 | 65 / 25 | 21 / 1 | 0 |
| Fast reference interval | 64 / 21 | 18 / 1 | 8 | 65 / 21 | 19 / 1 | 6 |
| Fast and slow interval | 28 / 21 | 0 / 1 | 62 | 32 / 21 | 0 / 1 | 58 |
| Fast and slow, historical expansion | 28 / 16 | 0 / 0 | 68 | 32 / 16 | 0 / 0 | 64 |

Each cell comprises three actual public native judgments for one input, solver and submitted deadline. On the five unseen solver roles alone, the expanded rule decided 26/70 cells on primary and 30/70 on repeat, with both AC and TLE and zero errors on either boot. Both the five-solver and eight-solver panels passed their registered selective-verdict criteria. The rule estimates an interval and can withhold a decision. All decisive time measurements in the underlying HTTP responses came from the native judge. [Primary receipts](evidence/primary.tar.gz) · [Repeat receipts](evidence/repeat.tar.gz)

## Where the interval issued decisions

The denominator at each factor is sixteen cells per guest. Every issued TLE occurred at 0.75× the fast reference time, and every issued AC occurred at 3.5× or 4×. The expanded rule deferred all four intermediate factors, including 1.25× where the point clock previously made mistakes. Coverage on this panel was 39.3% and 42.9%, respectively.

| Nominal factor | Expanded decisions, primary | Expanded decisions, repeat |
| --- | ---: | ---: |
| 0.75× | 16 TLE | 16 TLE |
| 1×, 1.25×, 2×, 3× | All deferred | All deferred |
| 3.5× | 12 AC, 4 deferred | 16 AC |
| 4× | 16 AC | 16 AC |

A post hoc comparison used the same native reference runs and historical expansion procedure with the virtual estimate set to a constant. This gives every held-out solver the same absolute CPU interval for its input and boot. That rule issued 40/112 and 48/112 correct cells, with zero errors. The work-based interval added four correct primary cells at 3.5× and made the same repeat decisions. Most issuance came from the native reference times and deadline selection on these inputs. [All request and cell counts](results.json)

## Reference selection and validation

Both roles ran five times before any alternative on each input. The fast role was the earlier two-row solver and the slow role was the earlier 16-bit full table. For each reference request, divide its completed native CPU nanoseconds by its shadow's basic v13 estimate. The minimum and maximum of these ten ratios form an interval. The point comparison uses native and raw estimate medians from the five fast controls. The fast-only interval uses the five individual ratios from that group. Three final repetitions of each reference measure drift. [Historical solvers](../gce-v13-edit-memory/) · [Input plan and executable identities](plan.json)

The expansion uses 68 older ample requests from the four boot/input groups of the historical study. In each group, the five initial fast controls and three slow ample alternatives establish the range. The three ample repetitions for each of the three other solvers determine their extreme ratios relative to the endpoints. The resulting lower multiplier is 31534771763/33481620526 (about 0.942). The upper multiplier is 1. These multipliers were frozen before either new VM was created. The expanded rule issues AC when the request's virtual time multiplied by the upper endpoint is at most the submitted deadline. It issues TLE when virtual time times the lower endpoint strictly exceeds the deadline. [Frozen inputs and rules](protocol.json)

The new strings had dimensions 2,240 × 3,456 and 3,584 × 5,504. The bit-vector oracle produced distances 2,373 and 3,982. The five new binaries vary the DP cell type, intermediate arithmetic or loop carry. A sixth matched-source role had the same ELF digest as the slow reference and was excluded before timing. The three other alternatives were the one-row, full 32-bit table and antidiagonal implementations from the historical panel. Each alternative received three ample and 21 bounded requests per input. The repeat guest reversed order. Both VMs ran on CPU 1 with one thread per core, and the CPU execution trace covers every request. [Controlled solver registration](https://github.com/seo-rii/durante/commit/7ac5f13625c2fd5cdaefcf2d0790cf61cc288387) · [GCE identities and cleanup](evidence/infrastructure.json)

## Replay

Run in this directory with Python 3.11 or later. The verifier checks native/shadow receipts, CPU placement, historical expansion, deadlines, and both request- and cell-level results.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

With the original registered Aonohako solver overlay and the independently registered Durante width-control payload, rebuild the transfer archive and check every serialized HTTP request including ELF bytes.

```sh
python3 -B prepare.py /path/to/edit-memory-overlay.tar.gz /path/to/durante-edit-width.tar.gz /tmp/edit-envelope-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/edit-envelope-overlay.tar.gz
```
