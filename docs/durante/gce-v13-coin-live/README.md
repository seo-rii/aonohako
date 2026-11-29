# A live work clock for minimum coins

On each of two fresh CPU-pinned Milan VMs, the public v13 judging path directly decided 54 of 96 bounded trials. All 30 accepts and all 24 in-flight timeouts agreed with independent native executions. The other 42 trials sent a fresh ordinary native request and obtained 42 agreements. Running the work clock and its conditional native fallback used **6.72× and 6.79× native target CPU**. This experiment covered two fixed coin systems, two target values and four correct C++20 solvers. [Frozen protocol](https://github.com/seo-rii/aonohako/commit/1f2a6b9bc5869f071f38532323ea28f357eebb11) · [Complete results](results.json)

| Bounded results, on each guest | Direct AC | In-flight TLE | Native fallback |
| --- | ---: | ---: | ---: |
| Coin-first dynamic programming | 12 | 6 | 6 |
| Amount-first dynamic programming | 6 | 6 | 12 |
| Amount-first with an accumulator | 6 | 6 | 12 |
| Breadth-first frontier search | 6 | 6 | 12 |

The panel submitted eight bounded input/deadline combinations per solver and repeated each three times. For its 32 input/solver/deadline cells, the clock issued 10 unanimous accepts and eight unanimous timeouts. All 14 remaining cells deferred every time. Using just the lower clock would have falsely accepted 18 requests per guest. Each boot also ran 24 independent ample-limit trials for comparison, bringing the count to 120 trials and 282 actual HTTP requests on each boot. CPU ratios above exclude these ample trials and charge the fallback only when issued. [Primary receipts](evidence/primary.tar.gz) · [Repeat receipts](evidence/repeat.tar.gz)

## Inputs, clock and comparison

At target 1,350,041 the six denominations were 1, 7, 18, 29, 43 and 97, the exact answer was 13,922, and the bounded deadlines were 5, 12, 18 and 36 ms. At target 2,750,059 the denominations were 1, 17, 59, 120, 829 and 4,093, the answer was 684, and the deadlines were 9, 24, 36 and 72 ms. Both denomination sets are new to calibration. The comparison includes three existing static binaries and a new unweighted breadth-first search over reachable amounts. The BFS works with arbitrary positive denominations. It was separately checked on 165 seeded coin systems, including unreachable targets. The input oracle derives the smallest count by replacing largest coins and checking the minimum number of replacements needed for each deficit. [Input, executable and policy hashes](plan.json) · [BFS](frontier.cpp) · [Independent oracle](prepare.py)

The earlier coin-reuse primary boot supplies 33 ample native/shadow pairs from coin-first, amount-first and accumulator on three geometric coin systems at target 2,097,169. The prices are the minimum and maximum native nanoseconds per W across those 33 completions, where W is the instruction count plus requested REP bytes. The bounds are 12642000/182493679 and 37370000/211922521 ns/W. A confirmed crossing of the lower clock decides TLE. A complete, correct output under the upper price decides AC. An ambiguous completion triggers an ordinary native execution. The outer CPU and wall limits are 120 and 170 seconds. The trace verifier checks a distinct worker PID for every actual request of a trial, including each fallback. [Training receipts](../gce-v13-coin-reuse/evidence/primary.tar.gz) · [Public caller and schedule](../gce-v13-edit-live/panel.py) · [Coin-scoped requests](coin_panel.py)

On these same bounded requests, using the separate ample counts retrospectively, the edit-distance interval would decide 16 of 32 cells per guest (eight AC, eight TLE). The coin-specific interval decides 18 (ten AC, eight TLE). Both retrospective rules were correct whenever they issued. The coin-price simulation reproduced the routing of every actual bounded request in this experiment. The comparison uses the two separate 3,000 ms completions for each repetition, one native and one measured. [Edit-price source](../gce-v13-edit-live/plan.json) · [Per-guest comparison](results.json)

## Limit between scheduled cutoffs

The frozen prices are empirical. For the large accumulator on the repeat guest, the three ample native runs took 16.672, 16.650 and 16.073 ms, while the lower price times measured work exceeds 17 ms on all three. Scanning every positive whole-ms cutoff for false direct predictions unanimous across each ample triplicate yields this single arithmetic witness on repeat and none on primary. A real bounded request at 17 ms was outside this panel's registered schedule. The result qualifies its specific issued decisions and exposes a candidate false timeout between two scheduled limits. Production exports continue to use their existing native routing. [Ample triplicates and exact work](results.json)

## Replay

Run in this directory with Python 3.11 or newer.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

For byte-exact guest and request-body verification, rebuild the preceding coin-reuse study's overlay, use the registered compiler, and choose a fresh destination.

```sh
python3 -B prepare.py /path/to/coin-reuse-overlay.tar.gz /tmp/coin-live-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/coin-live-overlay.tar.gz
```

The primary and repeat archives include the public receipts and kernel execution traces. Cleanup recorded HTTP 404 for each temporary guest and disk and removal of each temporary SSH key. [Guest identities and deletion receipts](evidence/infrastructure.json)
