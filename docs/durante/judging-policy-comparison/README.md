# Choosing a timing policy for actual verdicts

On 180 matched public requests, one native run per submission produced the same verdict as an independent native control and the confirmed Durante policy every time. The native endpoint used 27.610 seconds of caller time in total. The confirmed policy used 53.205 seconds (1.927×). Returning the first Durante decision without confirmation would have given 36 false timeouts. These data support keeping a homogeneous, CPU-pinned native pool as the decision reference while evaluating time estimators independently on previously unseen programs. [Aggregate and per-boot data](results.json)

| Enrolled problem and deadline | Paired trials on two boots | First measured decision disagreed with native | Guarded disagreed with native | Guarded / native caller time, primary and repeat |
| --- | ---: | ---: | ---: | --- |
| Minimum coins, three sizes at 120 ms | 72 | 6 | 0 | 1.808×, 1.769× |
| Modular coin inventory, 27 ms and 48 ms | 48 | 6 | 0 | 1.971×, 1.942× |
| Inversions, original 203 ms | 60 | 24 | 0 | 2.009×, 2.004× |

For each newly enrolled input, submission and cutoff in the three studies, pair the rotated native-only, previous-scope and candidate endpoints by boot, repetition and registered request hash. The previous-scope endpoint launched each selected executable natively. This yields 540 public calls, 30 distinct cells and six distinct CPU-1, SMT-disabled Milan boots. Exclude retained and off-limit controls so an earlier binding is never counted twice. Each of the 30 cells had the same native verdict in every repetition on both boots. The native endpoint returned 120 AC, 42 WA and 18 TLE across the 180 triples. [120 ms study](../gce-v13-coins-size120/README.md) · [27 and 48 ms study](../gce-v13-coin-loop-boundary/README.md) · [203 ms study](../gce-v13-inversions-203/README.md)

The candidate returned 102 direct decisions. Another 24 instrumented programs finished and recorded their first verdict before native confirmation. The remaining 54 programs stopped when their Durante work clocks reached the limit. Of these, 36 passed and 18 timed out under native execution. Their first decisions can be classified as timeouts from the stop receipts. Their hypothetical completed virtual times are unknown. All 36 disagreements came from these stopped runs.

## A native-first repeat rule

As a retrospective cost calculation, run natively once and repeat every native timeout or completed run consuming at least 90% of the CPU limit. If the two native decisions differ, leave the result for adjudication. The replay makes the repeat decision using only the first native response. It uses the paired, independently timed previous-scope native call to estimate repeat cost and check for disagreements.

This rule would request 18 repeats, all for TLE, with zero splits and a projected total of 32.313 seconds (1.170× native). No completion in this dataset triggered the 90% condition. The replay therefore gives no evidence for choosing that threshold or for resolving genuinely unstable near-limit decisions. Its cost is the sum of observed caller durations for the selected arms. A live sequential rerun could see different scheduling or warm-cache effects.

These were selected qualification panels with two problems and homogeneous machines. Zero disagreement here cannot establish the correctness of a generic timing policy on heterogeneous workers, at untested cutoffs or for other algorithms and languages. A prospective comparison should include native runs on both sides of the same limit and previously unmeasured submissions. DOMjudge recommends dedicated, uniform judgehosts and uses CPU time as its primary cutoff with a looser wall limit. [DOMjudge host guidance](https://www.domjudge.org/docs/manual/main/overview.html#requirements-and-contest-planning) · [Time-limit enforcement](https://www.domjudge.org/docs/manual/8.3/judging.html#enforcement-of-time-limits)

## Reproduce

The replay reads the six published raw archives, checks archive and registered request hashes, CPU placement and target launches, then reconstructs the verdict comparisons. Runtime and worker configuration are unchanged.

```sh
cd docs/durante/judging-policy-comparison
python3 -B replay.py --verify
python3 -B -m unittest test_replay
```
