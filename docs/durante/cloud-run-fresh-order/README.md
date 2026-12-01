# Five new workers against the pinned Milan reference

The registered second-of-five clock placed **47 of the 48 submissions** within ±30% of their pinned GCE CPU times. The largest error was **+34.64%** on long OpenJDK union-find, 152.708 ms against 113.423 ms. The median absolute error was 7.59%. The third-of-five comparator reached 44/48, with 10.96% median absolute error and a worst error of +39.22% on long PyPy union-find. The registered maximum-error gate failed. [Protocol frozen before enrollment](protocol.md) · [All 48 pairs of estimates](results.json)

| Runtime | Targets | Within ±30%, second | Within ±30%, third |
| --- | ---: | ---: | ---: |
| OpenJDK 21 | 9 | 8 | 8 |
| Erlang/OTP 25 | 9 | 9 | 9 |
| PyPy 7.3.19 | 9 | 9 | 7 |
| Node 22 | 9 | 9 | 9 |
| C++ | 6 | 6 | 6 |
| CPython 3.13 | 6 | 6 | 5 |

Five IAM-protected Gen2 services ran 360 control launches and 720 target launches in Seoul. Three workers reported Intel Platinum 8481C, one AMD EPYC 7B13 and one AMD EPYC 9B14. The sealed panel, interpreter versions, executables, input and output digests matched the pinned reference. All five service and revision resource URLs returned 404 after deletion. Each worker starts a new process on the same logical CPU for every repetition. No workload-specific coefficients are used. Only the placements are new. [Cloud Run receipts and CPU journals](evidence) · [Pinned GCE target reference](../cloud-run-probe-fleets/evidence/gce)

Run `python3 -B replay.py` in this directory to verify the schedules, journal digests, runtime and CPU identities, resource receipts, and both exact clock comparisons. The comparison uses the same 24 boot probe reference medians on every worker. Each target reference uses seven independent executions. [Milan probe reference](../cloud-run-global-probes/evidence/gce)
