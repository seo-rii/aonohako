# Prospective common-clock test with a fixed runtime environment

Disabling transparent huge pages on both platforms improved the earlier Erlang holdout. PyPy subset sum still exceeded the ±30% bound by a wide margin, and its peak memory varied tenfold across workers. Changing one PyPy process's nursery size reproduced that memory and fault difference on one CPU. This trial tests a single distributed execution environment on actual CPU time and adds eight previously unmeasured submissions from IOI 2013 Dreaming. [Prior paired measurements](../cloud-run-page-clock/) · [Local PyPy experiment](https://github.com/seo-rii/aonohako/pull/278) · [IOI target sources](../managed-dreaming/)

## Results

The same execution environment and the same clock put **16 of 16** Cloud Run estimates within ±30% of the CPU-pinned standardized Milan reference on this enrollment. This included all eight previously unseen IOI submissions. Signed errors ranged from −24.52% to +22.01%. Using the very same estimates against the ordinary GCE medians put **14 of 16** within tolerance. Erlang subset sum was +89.42% and PyPy Euler trail was +30.45%. The ordinary-reference acceptance condition failed. [Every worker and reference median](results.json)

| Clock and pinned reference | Previous long cases | New IOI cases | Largest absolute error, signed |
| --- | ---: | ---: | ---: |
| Standardized on both platforms | 8/8 | 8/8 | -24.52% |
| Standardized clock against ordinary GCE | 6/8 | 8/8 | +89.42% |
| Ordinary on both, fresh probe prices | 6/8 | 8/8 | +80.70% |
| Ordinary on both, historical probe prices | 6/8 | 8/8 | +82.66% |

| Submission | Standardized estimate (ms) | Standardized GCE (ms) | Error | Ordinary GCE (ms) | Error against ordinary GCE |
| --- | ---: | ---: | ---: | ---: | ---: |
| OpenJDK subset sum | 656.43 | 560.14 | +17.19% | 513.54 | +27.82% |
| Erlang subset sum | 603.10 | 722.90 | -16.57% | 318.39 | +89.42% |
| PyPy subset sum | 306.46 | 254.46 | +20.44% | 252.89 | +21.18% |
| Node subset sum | 404.41 | 535.79 | -24.52% | 536.03 | -24.55% |
| OpenJDK Euler trail | 511.72 | 483.98 | +5.73% | 452.37 | +13.12% |
| Erlang Euler trail | 2048.98 | 1869.01 | +9.63% | 1604.09 | +27.74% |
| PyPy Euler trail | 612.04 | 557.81 | +9.72% | 469.18 | +30.45% |
| Node Euler trail | 628.70 | 577.75 | +8.82% | 537.83 | +16.90% |
| OpenJDK Dreaming, long path | 157.76 | 129.30 | +22.01% | 124.24 | +26.99% |
| OpenJDK Dreaming, many trees | 136.03 | 124.07 | +9.64% | 120.41 | +12.98% |
| Erlang Dreaming, long path | 852.51 | 778.13 | +9.56% | 710.70 | +19.95% |
| Erlang Dreaming, many trees | 773.07 | 733.80 | +5.35% | 666.04 | +16.07% |
| PyPy Dreaming, long path | 216.92 | 181.56 | +19.48% | 180.61 | +20.10% |
| PyPy Dreaming, many trees | 172.33 | 179.57 | -4.03% | 172.28 | +0.03% |
| Node Dreaming, long path | 366.74 | 301.09 | +21.80% | 310.00 | +18.30% |
| Node Dreaming, many trees | 343.39 | 294.56 | +16.58% | 297.76 | +15.33% |

The GCE PyPy runtime reported a 4 MiB ordinary nursery. Cloud Run reported 19.25 MiB on two workers, 52.5 MiB on two others and 252 MiB on the fifth. All six hosts reported 4 MiB under the standardized setting. On PyPy subset sum, the five workers' ordinary median peak RSS ranged from 229,644 to 976,436 KiB. The standardized medians ranged from 93,372 to 93,680 KiB. Its same-boot ordinary error was +66.80%; the standardized error on the same target was +20.44%.

GCE exposed the kernel page policy `always` and the workers exposed `madvise`. The Erlang subset-sum median on GCE changed from 318.39 to 722.90 ms between environments. The standardized estimate was 603.10 ms. These reference differences matter even when every submission receives identical prices. The data cover one arbitrary fleet, one pinned boot and three problem families. The experiment measured fresh processes running the benchmark guest. The production judge's submission sandbox and binary, instance replacement and deadline handling require their own validation.

All 1,760 processes returned the registered output. The five private services and five revisions, the GCE VM and boot disk returned HTTP 404 on independent checks. The VM instance identifier, kernel boot identity, single SMT sibling and measurements are bound in the reference receipts. [Cloud Run deletion](evidence/independent-deletion.json) · [GCE audit](evidence/gce/audit.json) · [GCE boot identity](evidence/gce/boot-key.json)

### Replay

Run `python3 -B replay.py` and `python3 -B -m unittest test_replay` in this directory. To reproduce the payload, run `python3 -B prepare.py build PREVIOUS_PAGE_PANEL.tar.gz dreaming-bin.tar.gz OUTPUT.tar.gz NEW_REGISTRATION.json`. The new registration should match the checked-in file byte for byte. To reproduce the small binary archive with the same Java and Erlang toolchains, run `python3 -B prepare.py compile NEW_BIN.tar.gz --javac JAVAC --erl ERL`. [Source frozen before collection](https://github.com/seo-rii/aonohako/tree/f8569eb1d1ab8cc4d09d2263b60f03b1abe1faeb/docs/durante/cloud-run-standard-clock)

## Registered design

Evaluate all 16 targets on the first five fresh arbitrary Seoul Gen2 Cloud Run workers (one vCPU, 2 GiB, concurrency one, startup boost disabled). Use the same OCI image and sealed runtime bytes on a new SMT-disabled n2d-standard-4 GCE Milan VM pinned to logical CPU 1. Enroll all 24 existing boot probes and finish them before running submissions. The eight older long-input cases are regression cases. The other eight run the 100,000-vertex weighted path and the 98,124-vertex forest from IOI Dreaming in OpenJDK, Erlang, PyPy and Node.js. Every run must match its registered output, source/binary, runtime, host and input.

Every executable receives both environments. The ordinary environment inherits process page settings and the original environment. The standardized environment disables transparent huge pages for the process and exports `PYPY_GC_NURSERY=4M` for all programs and inputs. PyPy interprets that variable. Query the observed nursery size on each worker during enrollment using the same PyPy binary. The standardized reading must be exactly 4,194,304 bytes. Record the inherited nursery environment, both actual sizes, global page policy, child user and system CPU, minor and major faults and RSS. An unsupported environment is reported as incomplete. Each worker runs three paired repetitions and GCE runs seven. The source commit, runtime bundle, native guest, orders, inputs and answers are frozen before either collector starts.

The single clock is the second-smallest of five scaled native worker medians. Each worker receives one scale from the median of the 24 ratios of pinned probe medians to that worker's probe medians. Weights use no target, problem identity, runtime name, nursery reading, faults, peak RSS or wall time.

Compare the standardized clock against both standardized and ordinary pinned GCE CPU times. Report every prediction, the two eight-target groups and the full-panel maximum. Acceptance against ordinary CPU requires **all 16** to fall within ±30% of ordinary reference CPU. Separately report whether all 16 meet that bound under identical standardized conditions on both platforms. Publish an ordinary-to-ordinary baseline from the same boot and the historical #247 default calibration. Inclusive exact rational comparisons determine all counts. Neither a subset success nor a different reference can qualify the ordinary comparison.

The trial uses 5 × 240 Cloud Run processes and 560 GCE processes. Preserve the issued receipts and verify deletion of all five services, revisions, VM and boot disk independently.
