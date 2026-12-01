# One matching Cloud Run worker with a fixed Milan conversion

The first batch of three private Cloud Run workers contained one AMD EPYC 7B13. On that worker, the two registered C++ submissions were within ±30% against each of the two earlier, independent CPU-pinned Compute Engine boots. The rule applies the same pre-existing fraction, 183855269/261566250 (about 0.7029), to the median native CPU time of three fresh launches. It uses the reported CPU model for admission and requires no per-worker performance probes. [Frozen trial](protocol.md) · [Original scale](../cloud-run-affinity-clock/estimate_milan.py)

| Submission | Cloud Run estimate | Pinned GCE boot 1 | Pinned GCE boot 2 | Signed errors |
| --- | ---: | ---: | ---: | --- |
| Inversion count, radix (AC) | 64.753 ms | 78.552 ms | 78.776 ms | −17.57%, −17.80% |
| Inversion count, radix with ties bug (WA) | 64.415 ms | 81.165 ms | 81.113 ms | −20.64%, −20.59% |

All 21 authenticated native executions returned their expected statuses using a 2,000 ms ample CPU limit. The other five submissions had estimated times of 42.588 ms (bounded coins), 34.772 ms (heap shortest paths), 8.371 ms (range minimum), 54.279 ms (CPython sort) and 76.639 ms (PyPy sort). The two earlier pinned references cover only the two radix submissions. At a hypothetical 80 ms limit both reported estimates would fall below the limit, even though the pinned medians for the version with incorrect tie handling exceed 80 ms. An approximate duration can change a verdict close to a cutoff. [All time and status receipts](results.json)

The three workers reported Intel Xeon 6985P-C, Intel Platinum 8481C and AMD EPYC 7B13 in enrollment order. All three services and their three revisions were deleted. A successful placement in this batch does not establish how often a matching worker can be obtained. Reproduce the recorded results with `python3 -B score_milan.py`. [Enrollment, native HTTP journals and cleanup](evidence)

## Transfer to previous managed-runtime measurements

Using the same factor on every matching worker from two earlier twelve-service collections gave 36/36 and 48/48 held-out cases within ±30%. The first pool had a single matching worker at slot 5. Its largest error was −29.71% on medium Erlang DAG shortest paths. The second had one match at slot 11. Its largest error was −27.03% on a different medium Erlang DAG input. The four managed runtimes were JVM, BEAM, PyPy and Node, and the second pool also included C++ and CPython. The hardware selection used the boot CPU model without inspecting the target. Each collection had eleven ineligible workers. These are retrospective comparisons. Run `python3 -B history.py` to verify both archived panels. [All 84 estimates](history.json)
