# Wrong answers and live edit-distance timeouts

On each of two CPU-pinned Milan guests, the v13 clock directly issued 6 accepts, 30 wrong answers and 24 timeouts. All 60 agreed with a separately executed native judge on the same input and deadline. A further 36 trials per guest needed a fresh native run to determine the verdict. Those fallbacks agreed with the independent native run 35/36 times on the first guest and 36/36 on the second. [Per-cell results](results.json) · [Frozen protocol](https://github.com/seo-rii/aonohako/commit/43bf3aab82802c77504855f4b3efe985e2a045d3)

| Submission | Direct AC | Direct WA | Direct TLE | Native fallback |
| --- | ---: | ---: | ---: | ---: |
| Antidiagonal DP | 6 | 0 | 6 | 12 |
| Compute the distance in both directions and check equality | 0 | 0 | 12 | 12 |
| Compute the distance, then print one too many | 0 | 6 | 6 | 12 |
| Immediately print −1 | 0 | 24 | 0 | 0 |

These are counts per guest. Each entry covers three runs at each of four deadlines for each of two inputs. All 24 direct timeouts per guest stopped an ongoing execution. The ordinary stdout checker recorded its output comparison on all 72 completed clock runs. For example, the program that printed one too many received a WA at both widest limits and a TLE before producing output at both shortest limits. In both guests, six completed ACs and two completed WAs per guest became TLEs when checked by a fresh native run. Directly issuing the completed clock verdict in these eight cases would have changed the result of the fallback. [Routing code](verdict.py) · [Primary receipts](evidence/primary.tar.gz) · [Repeat receipts](evidence/repeat.tar.gz)

## Admission and cost

The single disagreement was on the 2,400 × 3,552 input with a 15 ms limit. The solver that printed one too many reached 15.202 ms of native CPU in the comparison and timed out. Its separate fallback completed at 14.948 ms and returned WA. On the second guest, the three independent native comparisons for this cell produced two timeouts and one wrong answer. All trials in this cell took the native fallback on both guests. [Raw triplicates and native comparisons](results.json)

| Metric | Primary guest | Repeat guest |
| --- | ---: | ---: |
| Directly decided solver/input/deadline cells | 20/32 | 20/32 |
| Direct decisions agreeing with the native comparison | 60/60 | 60/60 |
| Final decisions agreeing with the native comparison | 95/96 | 96/96 |
| Measured CPU for the clock and its fallbacks | 7,444.165 ms | 7,375.467 ms |
| Measured CPU for all independent native comparisons | 1,872.627 ms | 1,864.507 ms |
| Ratio of the CPU sums | 3.98× | 3.96× |

The clock met the registered direct-decision criterion on both boots. The experiment still needed native execution in 37.5% of trials, and measuring the clock plus those fallbacks used about four times the scheduled target CPU of the ordinary calls. The trial covers one edit-distance problem, two inputs, a C++20 runtime and simple expected-output judging. Its caller-side policy ran on the temporary guests. [Guest implementation](guest.py) · [Registration and deletion records](evidence/infrastructure.json)

## Calibration and execution

The study carried forward the two work prices computed from 34 historical completed judgments, the runtime and both inputs from the earlier live-clock experiment. W is the number of instructions plus requested MOVS and STOS bytes. The lower price was 4,305,125 / 62,461,918 ns per W, and the upper price was 3,964,625 / 15,537,239 ns per W. The 2,400 × 3,552 input used 9, 15, 24 and 48 ms. The 3,600 × 5,800 input used 22, 37, 58 and 116 ms. The outer CPU and wall limits were 120 and 170 seconds. The antidiagonal binary participated in the historical calibration. The three other binaries were compiled and registered before either new guest ran. The checked-both binary has separate calls to the row algorithm. A local breakpoint on its registered machine code observed both argument orders on both inputs and verified answers 2442 and 4198. [Earlier study](../gce-v13-edit-live/README.md) · [Exact plan and ELF hashes](plan.json) · [New solver source](solvers.cpp)

The public judging request enforces the lower price inside Durante. After a natural exit, the caller returns the stdout checker's AC or WA when upper-price W fits the nominal limit, including equality. Other completed executions get a separately issued ordinary native request at that limit. A separate control runs for each trial even when fallback is needed. The two guests issued 456 HTTP requests altogether. The replay checks each target's CPU 1 trace and process identity, every timing and output receipt, the fallback routing and the distinct comparison executions. [Shared receipt verification](../gce-v13-edit-live/receipt_checks.py)

## Replay

Run these commands here using Python 3.11 or newer.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

The registered [edit-memory overlay](../gce-v13-edit-memory/README.md) supplies the antidiagonal executable. Rebuild the verdict-study overlay using the registered GCC version and a fresh destination, then verify every observed HTTP request against its complete serialized body, including its ELF bytes.

```sh
python3 -B prepare.py /path/to/edit-memory-overlay.tar.gz /tmp/edit-verdicts.tar.gz
python3 -B replay.py --verify --payload /tmp/edit-verdicts.tar.gz
```
