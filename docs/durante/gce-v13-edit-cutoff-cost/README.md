# End expensive work-clock measurements early at ambiguous deadlines

On two independent CPU-pinned Milan guests, selecting a second clock price before execution reduced total scheduled target CPU by **12.49% and 12.54%** compared with always using the lower price. The adaptive policy issued **99 of 168** verdicts directly on each guest, compared with 105 for the baseline. All 99 agreed with independent native executions, including 30 in-flight timeouts and 30 wrong answers. The remaining 69 trials issued a separate native request. Both guests passed the preregistered cost, coverage and verdict criteria. [Protocol and frozen package](https://github.com/seo-rii/aonohako/commit/40211d8b98d593944226d6e8c4928b09faf16506) · [Per-guest totals](results.json)

| Per-guest metric | Lower price, primary / repeat | Adaptive price, primary / repeat |
| --- | ---: | ---: |
| Target CPU for the meter and actual fallbacks | 13.828 / 13.845 s | 12.101 / 12.109 s |
| Cost relative to independent native target CPU | 3.94× / 3.93× | 3.45× / 3.44× |
| Direct AC / WA / TLE on each guest | 39 / 30 / 36 | 39 / 30 / 30 |
| Fresh native confirmations on each guest | 63 | 69 |
| Final verdicts matching independent native | 168 / 168 | 168 / 168 |

## How an upper-price stop saves CPU

The lower price can prove a timeout under the registered clock. At the upper price the clock can cross while the submission would still complete within its native deadline. The caller sends a fresh native request after every upper-price crossing. A normal, output-checked completion can issue AC or WA at either price when the upper-priced work fits the nominal limit. Both configurations used the real deciding v13 worker and the same original limits. The outer CPU and wall safeguards were 120 and 170 seconds. [Rules](cutoff.py) · [Request and service configuration](guest.py)

We selected two of the four nominal deadline factors using only the first guest in the earlier edit-distance study. At 1.25× and 2× the reference time, the original seven implementations produced native fallbacks and zero direct clock timeouts. These factors use the upper price. The shortest and longest factors keep the lower price. This selection uses the input and time limit before executing a submission. The historical minimum and maximum prices, reference CPU per cell, worker image and solver binaries are fixed. [Historical trials](../gce-v13-edit-live/evidence/primary.tar.gz) · [Prices, executables and new inputs](plan.json)

Each guest made 636 actual public HTTP requests. Within each trial the independent native control, baseline and adaptive clocks ran separately in rotating order, followed by each arm's required native confirmations. Both clocks exposed the same nominal CPU, memory, wall, and output limits. Clock identity, requested binary, exact output, CPU placement and distinct target PIDs are verifiable from the receipts. The independent native control is excluded from the policy costs. CPU time covers scheduled targets and their confirmations. [Primary requests and traces](evidence/primary.tar.gz) · [Repeat requests and traces](evidence/repeat.tar.gz)

At 1.25× and 2×, adaptive total CPU was respectively 76.0% and 78.8% of baseline on primary, and 76.2% and 78.9% on repeat. Sixty in-flight upper-price crossings per guest triggered actual native confirmations. On six of those trials the lower-price baseline would have directly timed out the implementation that computes the distance twice. The adaptive caller recovered all six timeouts natively. At the other two factors both arms used the same clock and cost differed by less than 0.4%. No issued verdict fell on a mixed-native triplicate. This experiment covers seven known C++20 submissions on two previously unmeasured strings per input pair (2,048 × 3,968 and 3,456 × 6,144). The production router retains its native default. [Solver origins](../gce-v13-edit-live-verdicts/) · [Guest identity and cleanup](evidence/infrastructure.json)

## Reproduction

Run the unit tests and replay the committed native and metered receipts with Python 3.11 or later.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

Rebuild the registered binary overlay from the exact [correct-solver](../gce-v13-edit-live/) and [verdict](../gce-v13-edit-live-verdicts/) packages. Supplying the overlay checks the serialized body of every HTTP request.

```sh
python3 -B prepare.py /path/to/edit-live.tar.gz /path/to/edit-live-verdicts.tar.gz /tmp/edit-cutoff-cost.tar.gz
python3 -B replay.py --verify --payload /tmp/edit-cutoff-cost.tar.gz
```
