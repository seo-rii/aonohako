# Comparing the same page policy on Cloud Run and a pinned GCE CPU

The [local paired experiment](../local-page-policy/) found that disabling transparent huge pages more than doubled Erlang subset-sum CPU time while changing Node subset-sum by less than 1%. The earlier cloud trial recorded the CPU time discrepancy but did not record transparent huge page settings or faults. This experiment tests the Linux memory setting directly with the same programs, inputs and runtime binaries.

## Measured accuracy

All 1,408 processes produced the registered answers. Applying the same disabled page policy on both platforms brought the long Erlang subset-sum error to −12.26% but placed only seven of eight estimates within ±30%. The PyPy subset-sum estimate was 442.58 ms against a disabled-policy GCE median of 255.71 ms (+73.08%). Comparing those same eight estimates to ordinary GCE medians instead gives four within tolerance. These results do not qualify the clock for general grading. [Full-precision estimates and per-host measurements](results.json)

| Target | Ordinary GCE ms | Disabled GCE ms | Shared disabled estimate ms | Disabled vs disabled | Disabled vs ordinary | Default vs ordinary, fresh probes | Default vs ordinary, historical probes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Erlang Euler trail | 1601.25 | 1885.13 | 2110.90 | +11.98% | +31.83% | +28.71% | +27.98% |
| Erlang subset sum | 321.16 | 726.71 | 637.60 | -12.26% | +98.53% | +95.16% | +94.68% |
| Node Euler trail | 542.20 | 581.71 | 641.62 | +10.30% | +18.34% | +18.24% | +17.95% |
| Node subset sum | 541.64 | 538.02 | 407.72 | -24.22% | -24.72% | -28.98% | -29.45% |
| OpenJDK Euler trail | 430.52 | 476.73 | 509.76 | +6.93% | +18.41% | +14.08% | +13.80% |
| OpenJDK subset sum | 516.74 | 557.58 | 604.32 | +8.38% | +16.95% | +9.21% | +8.50% |
| PyPy Euler trail | 469.16 | 557.75 | 614.20 | +10.12% | +30.91% | +28.88% | +29.27% |
| PyPy subset sum | 252.69 | 255.71 | 442.58 | +73.08% | +75.15% | +69.47% | +68.58% |

The pinned AMD Milan CPU exposed the kernel policy `always`. Its median minor faults on Erlang subset sum rose from 8,169 to 237,365 when huge pages were disabled, and median CPU rose from 321.16 to 726.71 ms. All five Cloud Run workers exposed `madvise`. Their default-policy fault medians were already between 233,565 and 236,620 on this case. Disabling huge pages changed each Cloud Run median CPU time by less than 2%. The contrast occurred on this new cohort. The earlier cohort omitted page settings and faults.

On PyPy subset sum the disabled GCE CPU ranged from 254.03 to 260.23 ms across seven launches. The GCE median peak RSS was 94,128 KiB. Across the five Cloud Run workers, median peak RSS ranged from 166,996 to 976,536 KiB and median minor faults ranged from 32,922 to 235,307. Even the fastest scaled worker estimate exceeded the GCE median by more than 46%. The differing allocation footprints were observed. The trial did not measure individual garbage collections or the configured nursery size.

The GCE VM and boot disk, five Cloud Run services and their five revisions each returned HTTP 404 on independent deletion checks. [Reference audit](evidence/gce/audit.json) · [Cloud Run audit](evidence/independent-deletion.json)

### Reproduce the registered results

Run `python3 -B replay.py` and `python3 -B -m unittest test_replay` in this directory. The replay checks identities, schedules, exact outputs, page state, content hashes, VM and service configurations, and deletion receipts before evaluating the eight submissions. To rebuild the payload, run `python3 -B prepare.py PREVIOUS_PANEL.tar.gz NEW_PANEL.tar.gz NEW_REGISTRATION.json` with the sealed long-clock payload. The new registration must match the checked-in file byte for byte. [Source frozen before remote collection](https://github.com/seo-rii/aonohako/tree/d2fb64e5903a7e90583f0d34a48927c52969d17f/docs/durante/cloud-run-page-clock)

## Registered design

Use one fresh pinned n2d-standard-4 EPYC 7B13 VM, SMT disabled, logical CPU 1, and the first five new private Gen2 Cloud Run workers in enrollment order. Each worker uses one vCPU, concurrency one, 2 GiB, boost off and its first allowed logical CPU. No host substitution or model selection. The payload retains all 24 fixed boot probes and all eight long JVM, Erlang, PyPy and Node cases from the preceding trial.

Each process receives either its inherited transparent huge page policy or the process-level Linux setting that disables transparent huge pages. Check the inherited setting and the ability to apply and restore the disabled setting before measurement. Record the effective bit before every child launch, visible global kernel policy, defragmentation policy, user/kernel CPU, total CPU, minor and major page faults, peak RSS, exact output digest and program identity. An unsupported policy or missing output makes the hardware comparison incomplete. The host-wide setting remains the provider's setting.

For each repetition, run both policies for each case. Fix case order by a hash of phase, repetition and case, and alternate the within-pair order by repetition and case position. Complete all boot probes before any held-out target. Each Cloud Run worker runs 192 processes (32 cases × 2 policies × 3 repetitions); the reference runs 448 (32 × 2 × 7).

The primary alternative uses one clock for all cases with transparent huge pages disabled on both platforms. Per worker, fit the existing median-of-ratios scale on the 24 **disabled** pinned GCE probe medians only. Price each held-out submission with the second-smallest of five scaled worker medians. Compare to that submission's disabled pinned GCE median. Every one of the eight errors must fall within ±30%, inclusive. Report all cases and the observed range of reference times.

Report three comparisons alongside the primary result. First, price default-policy targets using the original immutable #247 default-policy probe medians and compare to the fresh default GCE reference. Second, use same-boot default-policy GCE probe medians with default targets to separate reference renewal from page policy. Third, compare the primary disabled-policy estimates with the **ordinary default-policy GCE** medians. A result against the disabled reference alone does not qualify a clock against the original reference. No coefficient uses the target name, runtime, native target time or page-fault count. The trial makes no changes to the deployed execution environment or grading defaults.
