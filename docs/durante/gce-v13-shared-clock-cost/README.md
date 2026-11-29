# Target CPU and caller latency at a higher shared work price

Multiplying the upper work price by 4/3 saved **4.82% and 5.19% of target CPU** on two independent CPU-pinned Milan guests. The release criterion required at least 10% savings on each guest. The experiment retains the existing five-case configuration. The alternative configuration is withheld. [Registered criteria](protocol.json) · [Existing operator settings](../gce-v13-shared-graph-edit/README.md)

Both clocks agreed with the independent native verdict on all 210 eligible request pairs across the two guests. Each clock produced a direct correct answer and a direct wrong answer at every registered deadline on each guest. All six native controls for each solver, input, deadline and expected output agreed across these two boots. The twelve swapped-problem-ID trials used native execution in every arm and all passed. [Cases, comparisons and release decision](results.json)

| Eligible trial set per boot | Baseline direct retained | Baseline → candidate target CPU, primary | Baseline → candidate target CPU, repeat | Change in caller elapsed, primary / repeat |
| --- | ---: | ---: | ---: | ---: |
| Shortest paths, 42 requests | 30/30 | 4,153 → 3,925 ms | 4,021 → 3,770 ms | −2.27% / −2.57% |
| Edit distance, 63 requests | 24/27 | 3,343 → 3,211 ms | 3,310 → 3,180 ms | +1.23% / −0.42% |
| Both problems, 105 requests | 54/57 | 7,497 → 7,135 ms | 7,331 → 6,951 ms | −0.28% / −1.34% |

The independent native controls used 1,747 and 1,694 ms of target CPU. Candidate CPU therefore came to 4.08–4.10× native. End-to-end elapsed time across the 105 requests fell from 24.427 to 24.359 s on the primary and from 24.395 to 24.069 s on the repeat. Caller elapsed includes every retry and the HTTP response. Target CPU includes the scheduled target CPU of the first measured execution and the native execution whenever a confirmation occurred. [Primary public responses and CPU 1 exec traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz)

## Where the time went

- On each boot, 54 trials finished directly under both prices. Their aggregate target CPU was 3,194 → 3,193 ms on the primary and 3,102 → 3,099 ms on the repeat. These targets still ran to completion.
- Another 48 trials required native confirmation under both prices. Their measured first attempts fell from 2,959 to 2,603 ms and from 2,909 to 2,546 ms. The respective reductions were 12.0% and 12.5%. Each of those trials still paid for its separate native judgment.
- The remaining three trials per boot were the bit-vector edit-distance solver at 21 ms. The candidate triggered a native confirmation for all three. Its first attempt plus confirmation cost 170 ms against 179 ms of baseline CPU on the primary, and 168 ms against 178 ms on the repeat. This was the only loss of direct coverage. The frozen forecast obtained from the prior two boots predicted exactly these three transitions on each boot. [Forecast in the registered plan](plan.json)

## Protocol and replay

The baseline charged 444139/1000000 nominal nanoseconds for each instruction or REP byte. The candidate charged 444139/750000 on the same counters. The binding covers the changed model identity, coefficients and the sealed runtime options. Each arm used its own public controller and sealed worker on the same pinned CPU. The candidate worker and controller loaded the frozen five-case registry with its new binding. All arms received the same ordinary request body, input, static contestant, expected output and nominal limits. The measured attempts retained the outer watchdogs of 120 s scheduled CPU and 170 s wall time. [Pre-execution registration](https://github.com/seo-rii/aonohako/commit/01ceea525fc6a475908c9182cad5d535632deec1)

The two fresh SMT-disabled AMD Milan VMs ran 37 request cells, three repetitions and three arms on CPU 1. The three arms rotated within repetitions, and the repeat guest reversed the cell and arm sequences. The resulting 666 public requests include deliberate wrong outputs and swapped-ID controls. Each price's public receipt and trace are verified against its own binding. The gate counts retained direct verdicts only in positions where the baseline itself was direct. Both instances, boot disks and temporary SSH keys were deleted after collection. [Registrations and cleanup](evidence/infrastructure.json)

From this directory, run the unit tests and replay the raw HTTP receipts and kernel traces. To reconstruct the submitted binaries and every public request digest, supply the registered shared graph/edit overlay to the builder and use a fresh destination path.

```sh
python3 -B -m unittest
python3 -B replay_cost.py --verify
python3 -B prepare_cost.py /path/to/shared-graph-edit.tar.gz /tmp/shared-clock-cost.tar.gz
python3 -B replay_cost.py --verify --payload /tmp/shared-clock-cost.tar.gz
```
