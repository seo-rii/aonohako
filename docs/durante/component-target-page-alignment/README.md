# Target-only page-fault credit on the common Cloud Run clock

Charging the page-fault credit only for faults incurred after the helper baseline placed **118 of 119** completed observations within ±30% of their pinned ordinary GCE CPU median. The existing v2 calculation placed 117 within range. Rust Rice Hub moved inside the limit. C++ Rice Hub still fell 31.90% short. Both calculations use the same ten Cloud Run fleets, the same 1,785 launches and the same global prices. [Per-observation results](results.json) · [Native contest study](../component-named-native/)

| Metric | v2 | Target-only faults |
|---|---:|---:|
| Observations within ±30% | 117/119 | 118/119 |
| Median absolute error | 7.46% | 6.54% |
| Largest absolute error | 34.93% | 31.90% |

| Named submission | GCE CPU median (ms) | v2 (ms) | Candidate (ms) | v2 error | Candidate error |
|---|---:|---:|---:|---:|---:|
| C++ Rice Hub | 5.241 | 3.410 | 3.569 | −34.93% | −31.90% |
| Rust Rice Hub | 3.264 | 2.209 | 2.881 | −32.33% | −11.75% |
| C++ Money for Nothing | 6.982 | 6.403 | 6.635 | −8.29% | −4.97% |
| Rust Money for Nothing | 4.709 | 3.536 | 3.957 | −24.91% | −15.98% |

## Scope of the credit

The common clock subtracts the helper's baseline user and system CPU before pricing the target. Its page credit uses the total minor faults reported by Linux at exit. Under the standard worker profile, the judge also reads the process and reaped-child minor faults from `/proc/<pid>/stat` while the helper is ready and blocked before target execution. After waiting for the process, it exports the target fault delta when the baseline is available and the final count covers it. The baseline ranged from 470 to 506 faults in these receipts, with a median of 478. Every reported target delta equaled the total minus the baseline. [Baseline capture](../../../internal/execute/sandbox_exec.go) · [Field definitions and subtraction](../../../internal/execute/page_accounting.go)

For each launch, the candidate replaces `wait_minor_faults` with `wait_target_minor_faults` in the credit calculation.

    pages = min(faults, wait_max_rss_kb / 4)
    credit = min(calibrated_target_system_ns, pages * 13_852_773 / 9_344)
    launch_ns = calibrated_target_user_ns + calibrated_target_system_ns - credit

The median of three launches on each of five workers, the second-smallest worker median, the 24 boot controls and the global v2 factor all follow the original clock. The proposed change raised 1,521 launch estimates and 103 final estimates. It preserved every previous passing comparison. [Replay and fixed evidence hashes](analyze.py)

| Where the credit stopped increasing | v2 launches | Candidate launches |
|---|---:|---:|
| Fault count exceeded peak RSS in 4 KiB pages | 206 | 204 |
| Calculated page credit exceeded calibrated target system CPU | 74 | 60 |

The RSS limit applied to 144 Erlang, 30 Node.js and 30 PyPy candidate launches. On C++ Rice Hub it applied to none. On six of its 15 launches the candidate still consumed the full calibrated system CPU as credit. The two limits describe separate steps and can both apply to a launch. [Per-case and per-language cap counts](results.json)

## Selection and sensitivity

The two Rice Hub misses prompted this retrospective comparison. It includes repeated programs on different fleets and observations used to choose the earlier prices. Each named input has seven GCE references from one boot and one five-worker Cloud fleet. A prospective test on different observations would be needed to establish generalization. The replay includes only completed durations. It excludes the censored watchdog decision, for which only a lower bound is available. [Named programs and limitations](../component-named-native/) · [Watchdog evidence](../component-target-cutoff/)

A separate sensitivity calculation intersects the additive time offsets that would put each observed estimate inside its ±30% band. The intervals are approximately +0.258 to +2.035 ms for v2 and +0.100 to +1.363 ms for the candidate. C++ Rice Hub sets the lower bound and Rust Rice Hub sets the upper bound in both cases. Both intervals use the entire observed dataset after measurement. All pass counts and errors above use zero offset. [Exact bounds and both determining observations](results.json)

Run the replay and tests from this directory using Python 3.10 or later in a full Aonohako checkout.

    python3 analyze.py | diff - results.json
    python3 -m unittest test_analyze
