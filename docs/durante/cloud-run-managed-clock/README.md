# Managed runtimes against a pinned GCE CPU

Cloud Run and a pinned Compute Engine VM ran the same 60 cases using the same Linux child CPU clock. All 2,160 Cloud Run and 420 GCE launches produced the expected output. A one-vCPU Cloud Run service's three-run median fell within ±30% of GCE in **343 of 720** host–case comparisons. Its median absolute error was **32.18%** and its largest error was **+175.46%**. The long PyPy interval scheduler used 191.864 ms on that Cloud Run host against 69.652 ms on the pinned CPU. [Raw receipts](evidence) · [Scores](results.json)

| Runtime | Within ±30% on the 12 hosts | Median absolute error | Largest signed error by magnitude |
| --- | ---: | ---: | ---: |
| JVM (OpenJDK 21) | 77/180 | 35.9% | +98.7% |
| Erlang (OTP 25) | 116/180 | 23.9% | +86.1% |
| PyPy (7.3.19) | 73/180 | 38.8% | +175.5% |
| JavaScript (Node 22) | 77/180 | 35.5% | +165.4% |

The primary three-model clock could not be formed. None of the 12 new placements reported AMD EPYC 9B14. The enrolled models were AMD EPYC 7B13 (two), Intel Xeon @ 2.20 GHz (five), Platinum 8481C (three) and 6985P-C (two). The earlier 28.90% result used a reference with the same three-model mix. On the exact previous workload bytes, the old clock was within 30% of the **pinned GCE** median in only 156 of 720 comparisons. [Earlier reference](../cloud-run-balanced-clock/README.md) · [Frozen reference and placement rule](protocol.md)

## One common time conversion

The earlier 20 submissions supplied a single scale of **0.7029013453** from their separate pinned reference times. C++, CPython and PyPy training cases each received one vote. The 60 managed cases supplied no coefficients. All four languages received the same scale. [Secondary checks](transfer.md) · [Transfer results and all errors](transfer-results.json)

| Estimate compared with pinned GCE | Within ±30% | Median absolute error | Maximum absolute error |
| --- | ---: | ---: | ---: |
| Raw same-model host (EPYC 7B13) | 41/120 | 35.52% | 84.70% |
| Any three enrolled hosts, raw | 6,166/13,200 | 31.97% | 132.39% |
| Any three enrolled hosts, shared scale | 11,806/13,200 | 11.25% | 63.34% |
| Same-model host, shared scale | 120/120 | 7.30% | 29.83% |

The any-three summaries enumerate 220 overlapping host triples. Even with hindsight, their ratios imply a minimum possible worst error of **50.59%** under any common multiplier. Selecting the two 7B13 hosts and applying the historical scale was an *exploratory combination*. Its observed error range was −29.25% to +29.83%. It requires confirmation on new placements. A matching model alone reached only 41 of 120. These are completed-process timings. [Live native deadlines](../cloud-run-native-cutoffs/README.md)

## Workloads and Durante compatibility

Five independently implemented algorithms cover sorting with ties, hash-map frequency counting, directed BFS, weighted interval scheduling and modular path counting. Each runs at short, medium and long sizes in every VM, with identical input bytes and independently computed answers. Fifty small generated cases separately verify the oracles by exhaustive methods. The four managed runtimes start afresh on every launch. Compilation precedes timing. [Algorithms and generator](corpus.py) · [Running the tests and reproducing the measurements](collection.md)

A separate local run exercised the actual sealed Aonohako v13 Durante package on all 60 enrolled artifacts and checked the counter journal alongside stdout. All native controls passed. OpenJDK 17, PyPy 7.3.11 and Node 24 each completed 15/15 under the instrumenter with matching answers and valid terminal counters. Erlang/OTP 25 completed 0/15 under instrumentation. Every launch ended with signal 11 and an invalid terminal work measurement. No watchdog fired. This comparison establishes an execution-compatibility issue for the tested package. It supplies no managed-runtime conversion from Durante counters to milliseconds. [Instrumented records](durante-observations.json) · [Instrumenter test runner](observe_durante.py)
