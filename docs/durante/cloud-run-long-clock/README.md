# A common Cloud Run clock on longer managed submissions

The second-smallest calibrated worker time was within ±30% of the pinned GCE median on **7 of 8** longer submissions. For Erlang subset-sum it charged **658.217 ms against 348.799 ms (+88.71%)**. This rules out using the tested five-worker clock as a general deciding clock at the requested tolerance. All 480 Cloud Run and 56 GCE processes produced their expected output. [Complete results](results.json)

| Runtime | Subset-sum GCE / clock | Error | Euler trail GCE / clock | Error |
| --- | ---: | ---: | ---: | ---: |
| OpenJDK | 544.557 / 695.192 ms | +27.66% | 471.799 / 539.115 ms | +14.27% |
| Erlang/OTP | 348.799 / 658.217 ms | +88.71% | 1,683.681 / 2,089.603 ms | +24.11% |
| PyPy | 259.954 / 252.336 ms | −2.93% | 485.219 / 614.936 ms | +26.73% |
| Node | 574.933 / 456.564 ms | −20.59% | 553.147 / 666.561 ms | +20.50% |

The third-smallest estimate passed 5/8 and reached +93.04% on Erlang subset-sum. None of the five placements was a 7B13, so this trial supplies no matched-worker estimate. The fleet contained two Intel Xeon 2.20 GHz workers, one Xeon Platinum 8481C and two EPYC 9B14 workers. [Placement identities and journals](evidence/)

### What changed between the machines

On the missed Erlang submission, the five independently scaled worker medians ranged from 586.435 to 691.226 ms. Even the fastest was 68.13% above the pinned median. The GCE runs took 330.001–736.743 ms. Only one of seven GCE observations was within ±30% of the reported 658.217 ms. The first run used 521 ms of kernel CPU. Across all seven runs the median kernel CPU was 153.821 ms. The five Cloud Run workers' median kernel CPU times were 390.058–499.056 ms. The timing journals do not identify the kernel operations responsible. [GCE observations](evidence/gce/trials.jsonl.gz)

Two checks after inspecting the results test the limits of a universal correction. Rescaling all eight reported times by any single positive multiplier has a best possible worst error of 40.76%. For the smallest and largest estimate-to-reference ratios $a$ and $b$, the optimal multiplier is $2/(a+b)$ and the remaining error is $(b-a)/(b+a)$. Replaying the earlier two-price method for user and kernel CPU, fitted on the same 24 common boot probes, passed 5/8 and estimated Erlang subset-sum 72.60% high. No target times were used to fit those two prices. [Original component model](../cloud-run-probe-fleets/cpu_components.md)

## Registered comparison

Use the eight extended subset-sum and Euler-trail targets already sealed for OpenJDK, Erlang/OTP, PyPy and Node. Compare with seven completed runs per target on CPU 1 of a fresh AMD Milan (EPYC 7B13) Compute Engine VM with SMT disabled. Both platforms use the same OCI image, runtime bundle, submission artifacts, stdin and expected stdout. The eight targets' local pilot medians spanned 0.43–2.79 seconds. [Target registry](../long-managed-algorithms/registration.json)

Enroll the first five fresh one-vCPU private Cloud Run placements, each pinned to its first allowed logical CPU, with concurrency one, 2 GiB and startup boost disabled. Each worker runs the same frozen 24 probes three times before the eight targets. Each target gets three fresh process launches per worker. One scale per worker is the median of the 24 ratios between #247's immutable GCE probe medians and that worker's probe medians. Use the **second-smallest** scaled worker median for every target. Record the third-smallest as a comparator and, if a worker identifies as EPYC 7B13, the first such worker's median times 183855269/261566250. The latter uses the previously frozen coefficient.

The primary criterion is that all eight estimates fall within ±30% of their pinned GCE medians, inclusive. Verify the input, output, program and runtime identities in every receipt. Missing or failed launches make the trial incomplete. Preserve every target and miss. Do not substitute workers after observing a target, refit any coefficient on target times, or use CPU model admission for the primary estimate. Each worker runs 96 fresh processes (72 probes and 24 targets). GCE runs 56 target processes. These are completed CPU times, including VM startup. No deadline verdict is inferred from the study.

The reference evaluator only receives the eight targets after the manifest is frozen. Each worker's process identity and CPU affinity must stay fixed throughout its measurements. Check deletion of all five temporary services and their revisions, and the reference VM and boot disk.


## Reproduction

Run `python3 -B replay.py` and `python3 -B test_score.py` in this directory. To regenerate the sealed input archive, pass the verified #249 workload archive to `python3 -B prepare.py path/to/panel-249.tar.gz panel.tar.gz regenerated-registration.json`. The registered archive SHA-256 is in [registration.json](registration.json). All five private services and revisions, the reference VM and its boot disk were independently confirmed deleted. [Cloud Run deletion](evidence/independent-deletion.json) · [Compute Engine verification](evidence/gce/audit.json)
