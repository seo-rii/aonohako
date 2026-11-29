# Transferring work prices to unseen programs and inputs

On 318 archived bounded public v13 requests, a fixed interval from edit distance issued 33 time predictions, all correct. Replacing it with a price interval measured on a reference implementation of each problem issued 297 predictions and got 103 wrong. Including other training implementations issued 273 predictions and got 100 wrong. All predictions used completed shadow work and were checked against the original native verdict. [Frozen split and rules](protocol.json) · [Counts, prices and source row indices](results.json)

| Frozen work-price interval | Correct AC | Correct TLE | False AC | False TLE | Deferred |
| --- | ---: | ---: | ---: | ---: | ---: |
| Edit-distance prices | 9 | 24 | 0 | 0 | 285 |
| Problem's trusted reference | 122 | 72 | 76 | 27 | 21 |
| Other available implementations of the problem | 101 | 72 | 76 | 24 | 45 |

## Held-out measurements

The five source studies contain 780 HTTP receipts from ten CPU-pinned Milan boots. Each training row pairs the CPU of an unsampled, ample native AC with a completed, output-checked shadow of that submission. Its work is the instruction count plus requested MOVS and STOS bytes. The lower and upper prices are the smallest and largest observed native nanoseconds per work unit. The study applied the frozen edit-distance prices as a separate baseline. [Edit clock](../gce-v13-edit-live/plan.json) · [Split commit](https://github.com/seo-rii/aonohako/commit/868b72f143db44bb198a141c67a5aeae7f073340)

- For maximum subarray and weighted path independent set, calibration used the 2,097,152-element input on the primary guest. The held-out runs used the 16,777,216-element input on the repeat guest. The trusted references were Kadane and rolling DP. Each alternate was scored after removing its ELF from calibration. Adding the other alternate removed one false timeout for maximum subarray and deferred one correct path verdict. [Source trials](../gce-v13-paired-reference/)
- For minimum coins, calibration used the primary guest of the original powers-of-three study. Later bounded runs used different literal input bytes, a different boot and an ELF absent from the selected calibration. The original amount-first solver's earlier ample runs were excluded when scoring that solver. The accumulator was new to these calibration archives. Its calibration could use both coin-first and amount-first. Independently collected later panels can share a held-out input. [Calibration archive](../gce-v13-coin-reference/) · [Input and deadline panels](../gce-v13-coin-interval/) · [Midpoints](../gce-v13-coin-midpoints/) · [Accumulator](../gce-v13-coin-reuse/)

The 318 requests make 106 input/solver/deadline cells counted per guest and study, with three repetitions in every cell. The baseline issued 11 unanimous correct calls and deferred 95 cells. Reference-only prices issued 64 unanimous correct and 34 unanimous wrong calls, plus a decision on one mixed-native cell. Including other implementations issued 57 unanimous correct and 33 unanimous wrong calls, plus a decision on the mixed cell.

Two examples show why widening the historical coin interval with additional implementations has limited effect. On the dense powers-of-two input, amount-first had 211,924,809 work units and its reference-trained upper price gave 26.457 ms. All three native runs timed out at 30 ms. At 16 ms on those same input bytes, the accumulator had 193,050,401 work units and its lower price gave 20.611 ms. It completed in 14.516, 14.534 and 14.716 ms natively. Adding amount-first to the available training solvers did not change the earlier coin-first lower endpoint. [False-AC receipts](../gce-v13-coin-interval/evidence/primary.tar.gz) · [False-TLE receipts](../gce-v13-coin-reuse/evidence/primary.tar.gz)

## How many correct decisions could one price interval make?

After computing the registered predictions, we used the held-out verdicts themselves to calculate an optimistic ceiling. On minimum coins, **41 of 98 cells** are the maximum that one shared lower and upper work price can decide here with zero erroneous requests and full deferral on mixed-native cells. These 41 comprise 29 ACs and 12 timeouts. The remaining 57 cells require a fallback under this rule even with perfect knowledge of these outcomes. Both four-cell non-coin panels are fully separable in hindsight. These ceilings describe the observed cases only.

For each observation define Q as its nominal deadline in nanoseconds divided by completed work. A timeout requires lower > Q and an accept requires upper ≤ Q. Avoiding false timeouts requires lower ≤ every native AC's Q. Avoiding false accepts requires upper > every native TLE's Q. Each repetition of a mixed-native cell imposes both constraints. For coins the highest permissible lower is 0.076715 ns/work (rounded) and the upper must exceed 0.175911 ns/work (rounded). Taking the limiting lower and the next observed Q strictly above the upper boundary achieves the ceiling. When all native timeout ratios fall below all acceptance ratios, a single price between them separates the observations. [Exact bounds and limiting receipts](results.json) · [Boundary tests](test_replay.py)

Run `python3 -B -m unittest` and `python3 -B replay.py --verify` in this directory. The replay first runs all five original verifiers, then checks archive hashes and the frozen split. This is a retrospective calculation. The studied responses used native judging, and the simulated timeouts were computed from complete shadow counters.
