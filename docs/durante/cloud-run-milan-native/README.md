# One matching Cloud Run worker with a fixed Milan conversion

A fresh, CPU-pinned GCE reference placed **all 7 actual Cloud Run submissions within ±30%** using one worker and one fixed scale. Each submission had three Cloud Run launches and seven GCE launches. The largest error was −24.29% on the C++ range-minimum query. Raw Cloud Run CPU without this scale reached 3/7. The independent seven-case reference was registered after collecting the Cloud Run outcomes and before provisioning the VM. [Frozen reference schedule](reference/registration.json) · [All seven comparisons](fresh-reference-results.json)

| Submission | Common estimate | Pinned GCE median | Signed error |
| --- | ---: | ---: | ---: |
| Bounded coins, C++ | 42.588 ms | 41.344 ms | +3.01% |
| Heap shortest paths, C++ | 34.772 ms | 33.865 ms | +2.68% |
| Range minimum, C++ | 8.371 ms | 11.057 ms | −24.29% |
| Sort, CPython | 54.279 ms | 47.300 ms | +14.75% |
| Sort, PyPy | 76.639 ms | 70.600 ms | +8.55% |
| Inversion count, radix, C++ | 64.753 ms | 80.258 ms | −19.32% |
| Inversion count, radix with ties bug, C++ | 64.415 ms | 81.737 ms | −21.19% |

The reference used an AMD Milan n2d-standard-4 with SMT off and the worker bound to logical CPU 1. It ran the same native server, OCI root filesystem, compiled executables, interpreted submissions and inputs. The frozen guest checked each output before recording the native terminal result. The terminal records omit stdout when the judge sent it only as a stream event. The private VM and its boot disk both returned HTTP 404 after deletion. Run `python3 -B fresh_reference.py` to verify the registration, timing receipts, placement and comparisons. [Pinned raw results](reference/trials.jsonl) · [Resource cleanup](reference/cleanup.json)

## Comparison registered before Cloud Run enrollment

The first batch of three private Cloud Run workers contained one AMD EPYC 7B13. On that worker, the two registered C++ submissions were within ±30% against each of the two earlier, independent CPU-pinned Compute Engine boots. The rule applies the same pre-existing fraction, 183855269/261566250 (about 0.7029), to the median native CPU time of three fresh launches. It uses the reported CPU model for admission and requires no per-worker performance probes. [Frozen trial](protocol.md) · [Original scale](../cloud-run-affinity-clock/estimate_milan.py)

| Submission | Cloud Run estimate | Pinned GCE boot 1 | Pinned GCE boot 2 | Signed errors |
| --- | ---: | ---: | ---: | --- |
| Inversion count, radix (AC) | 64.753 ms | 78.552 ms | 78.776 ms | −17.57%, −17.80% |
| Inversion count, radix with ties bug (WA) | 64.415 ms | 81.165 ms | 81.113 ms | −20.64%, −20.59% |

All 21 authenticated native executions returned their expected statuses using a 2,000 ms ample CPU limit. The two earlier pinned references cover only the two radix submissions. At a hypothetical 80 ms limit both reported estimates would fall below the limit, even though the pinned medians for the version with incorrect tie handling exceed 80 ms. An approximate duration can change a verdict close to a cutoff. [All time and status receipts](results.json)

The three workers reported Intel Xeon 6985P-C, Intel Platinum 8481C and AMD EPYC 7B13 in enrollment order. All three services and their three revisions were deleted. A successful placement in this batch does not establish how often a matching worker can be obtained. Reproduce the recorded results with `python3 -B score_milan.py`. [Enrollment, native HTTP journals and cleanup](evidence)

## Transfer to previous managed-runtime measurements

Using the same factor on every matching worker from two earlier twelve-service collections gave 36/36 and 48/48 held-out cases within ±30%. The first pool had a single matching worker at slot 5. Its largest error was −29.71% on medium Erlang DAG shortest paths. The second had one match at slot 11. Its largest error was −27.03% on a different medium Erlang DAG input. The four managed runtimes were JVM, BEAM, PyPy and Node, and the second pool also included C++ and CPython. The hardware selection used the boot CPU model without inspecting the target. Each collection had eleven ineligible workers. These are retrospective comparisons. Run `python3 -B history.py` to verify both archived panels. [All 84 estimates](history.json)
