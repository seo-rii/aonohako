# Expanded 240-case measurement and native calibration

The complete Cloud Run retry measured **220 of 240** registered timing cases. The released startup clock passed **209/240** and the ordinary first-slot execution passed **144/240** under the inclusive absolute **10 ms** or relative **30%** gate. Each reference is the median of seven accepted CPU1-pinned AMD Milan runs. The journal contains five HTTP 429 receipts per unavailable case, for **100 rate-limited attempts on 20 cases**. All 20 stay in the denominator.

| Runtime | Available | Released startup | Ordinary first slot |
| --- | ---: | ---: | ---: |
| C++ | 32/40 | 27/40 | 27/40 |
| Rust | 38/40 | 32/40 | 23/40 |
| Java | 35/40 | 35/40 | 17/40 |
| Erlang | 39/40 | 39/40 | 38/40 |
| PyPy | 39/40 | 39/40 | 14/40 |
| JavaScript | 37/40 | 37/40 | 25/40 |
| **All** | **220/240** | **209/240** | **144/240** |

Four Runtime Error cases and four Memory Limit Exceeded cases each reproduced the registered verdict on five Cloud Run workers and one ordinary GCE target, **48/48 verdict observations**. Six historical diagnosis cases supplied 36 supplemental timings and stay outside the 240-case denominator. The completed run failed the registered accuracy gate. The original study README records the pre-acquisition plan. [Study registration](../README.md)

## Eleven measured startup misses

Five misses came from C++ coin DP and six from Rust grid BFS. The startup estimates were **49.68–55.04% low** for the five coin misses and **30.82–103.04% high** for the six grid misses. The second-smallest raw worker median recovered the five coin misses and missed all six grid cases. Applying that raw rule to every submission yields **140/240** and drops 74 cases the startup clock passed.

| Case | Pinned Milan median, ms | Startup signed error |
| --- | ---: | ---: |
| Coins 2 | 135.245 | −49.68% |
| Coins 3 | 646.049 | −51.90% |
| Coins 4 | 1648.297 | −54.55% |
| Coins 6 | 223.991 | −53.44% |
| Coins 7 | 866.918 | −55.04% |
| Grid 2 | 49.363 | +30.82% |
| Grid 3 | 152.010 | +78.97% |
| Grid 4 | 201.517 | +103.04% |
| Grid 6 | 48.184 | +34.65% |
| Grid 7 | 147.568 | +81.15% |
| Grid 8 | 203.775 | +86.92% |

The five coin misses had median target system CPU shares of **1.31–3.84%** and 558–2,350 target minor faults. The six grid misses had shares of **20.64–28.33%** and 12,231–54,814 minor faults. Removing page credit alone passes zero of the eleven. Under the exact gate a common multiplier on the startup estimate would need to be at least **1.5569** for Coins 7 and at most **0.6403** for Grid 4. The same CPU model experiment also found persistent Rust Grid overestimation on its distinct wires. [Accounting projections](analysis-inputs.json) · [Same-model Intel comparison](../../component-sapphire-clock/README.md)

## Native shadow and solver-source holdouts

The exact pass-rate fits used **92 earlier native inputs across 11 whole solver-source groups**. The fit excluded the expanded cohort's labels and shared no stdin or request digest with it. Candidate design was informed by the already visible failure families. Leave-source-out folds removed every occurrence of the same solver source across earlier archives.

| Clock | Earlier fit / 92 | Earlier leave-source-out / 92 | Complete retry native / 80 | Complete retry all / 240 |
| --- | ---: | ---: | ---: | ---: |
| Released startup | 69 | 69 | 59 | 209 |
| Uniform fitted multiplier | 71 | 58 | 59 | 209 |
| Single RSS gate | 77 | 68 | 63 | 213 |
| Two-region fitted rule | 79 | 68 | 63 | 213 |
| Source-guarded two-region rule | 69 | 69 | 59 | 209 |

The single RSS gate multiplies the released native estimate by **21/40** when the median of five per-worker median peak RSS measurements is strictly above **123,900 KiB**. Offline replay of the complete retry recovered four Rust Grid cases and changed no pass to fail. All eight improvements in the earlier in-fit score belonged to one Grid solver source. The 68/92 held-out score trails the released clock's 69/92. The source-guarded fit selects the unchanged clock, as does the separate source-blocked nearest-neighbor trial. Earlier CPU-signal and system-share candidates also underperformed the released clock at **198/240** and **203/240** respectively. The RSS calibration remains a shadow candidate.

## Earlier fleet replay

The separately restored original-fleet prefix contained complete timings for all 20 unavailable cases. Both clocks passed **19/20** from that earlier fleet. Filling only those cases retrospectively yields **228/240** with released startup and **232/240** with the RSS shadow. These totals combine two fleets and carry no qualification. The paced follow-up target requires 240 available cases from a fresh single fleet, at least 230 in band, and all 48 negative verdict observations. [Paced collection](../followup/README.md)

## Portable replay

From the study directory, run `python3 -B results/replay.py`. It uses the checked-in registration, manifests and exact scorer to rebuild the released totals, RSS shadow and separate cross-fleet diagnostic. The public projections retain case and request bindings, exact rational estimates, seven reference samples, negative status by logical slot and the peak RSS readings needed to apply the candidate.

The input file digests link the projections to independently audited acquisitions. Replay starts from those numerical projections. Raw HTTP or SSE receipts, service identities, keys and host paths are absent. Candidate fit and source-group holdout totals are archived summaries. The replay reproduces scores for the frozen RSS rule without fitting the earlier source folds.

## Qualification with audited observations

Apply the sealed 240/240 timing gate and all **48** verdict requirements with the six-target scorer.

```sh
python3 -B results/qualify.py /path/to/audited-timing.json /path/to/audited-verdict-matrix.json
```

Both files use a top-level `cases` array. Timing rows follow the [study observation schema](../README.md#acquisition-and-scoring). Supply one audited verdict row per registered case and target with `case_id`, `request_sha256`, `status` and `target`. Use `cloud-standard-v1-slot-0` through `cloud-standard-v1-slot-4` and `gce-ordinary`. A transport failure can carry `transport_error`. An omitted target, failed transport, wrong status or mismatched request digest fails qualification. The original frozen `score.py` applies the negative verdict primitive to one target per invocation. The six-target scorer validates the two manifests against the original registration and aggregates all targets before deciding qualification.
