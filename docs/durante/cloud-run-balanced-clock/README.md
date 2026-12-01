# A single hardware-balanced CPU clock for all tested submissions

The prospective nine-run clock passed the frozen ±30% gate. Twelve new private Cloud Run services ran 20 new cases seven times apiece. Eight placements supplied the three preregistered CPU cohorts, forming 18 possible measurement fleets and 72 ordered, disjoint fleet pairs. All **2,880/2,880** primary comparisons were within 30% of the independent balanced reference. Median absolute error was **3.20%** and worst error **28.90%**. The comparisons reuse 1,680 actual runs. [Decision rules frozen before enrolling](protocol.md) · [Per-host identities, coverage and errors](results.json)

| Executions per cohort | Total launches per estimate | Within ±30% | Worst error |
| --- | ---: | ---: | ---: |
| One | 3 | 9,904/10,080 | 89.57% |
| Three (primary policy) | 9 | 2,880/2,880 | 28.90% |
| Seven | 21 | 1,440/1,440 | 9.42% |

Every submission is run on one Intel Xeon @ 2.20 GHz instance, one Intel Xeon Platinum 8481C and one AMD EPYC 9B14. On each instance take the median of three fresh native user-plus-system CPU runs, then take the median across the three instance medians. The rule takes no problem-specific coefficient, cutoff or price lookup. A separate fleet of three instances of the same composition supplies the evaluation target using seven repetitions on each. Thus the reported error concerns an explicit balanced Cloud Run reference. It does not establish accuracy against every individual Cloud Run host. The hardest primary case was the new PyPy longest-increasing-subsequence input, 78.328 ms against 60.765 ms.

The corpus contains native C++ submissions, CPython, PyPy, and serial versus joined-child processing. New algorithms include longest increasing subsequence, weighted intervals and inversions. CPU strings identify requested cohorts; only deployment-time observation determines which are actually available. On this occasion all twelve preregistered slots were needed. Four services fell outside the required cohorts. A future worker pool can reuse long-lived eligible instances across different problems but has to handle replacement or shortage explicitly. Nine launches consume three runs on each of three workers. A completed-time estimate also does not guarantee identical decisions at a tight boundary: at limits 5% below and above the reference, 376/2,880 and 450/2,880 primary comparisons, respectively, fell on the opposite side. [Cloud Run CPU contract](https://docs.cloud.google.com/run/docs/container-contract#cpu)

## Compute or reproduce a time

The estimate command accepts nine genuine, completed receipt lines for one submission and input. It verifies matching executable, input, output and guest identity, a common accounting method, distinct run ordinals and one stable instance per required hardware cohort. The caller must authenticate the receipt source. Missing cohorts, failed executions or mixed submission bytes produce an error. This standalone operator computes the completed CPU estimate; deployment and native timeout handling remain separate.

```sh
python3 -B estimate.py nine-receipts.jsonl
python3 -B evaluate.py
python3 -B -m unittest test_panel test_clock
```

The replay checks the maximum placement count, wave stopping rule, all enrolled HTTP journals, regional service receipts and deletion. Rebuild the panel with the [source and independent oracles](make_panel.py), pack it with the [shared guest packer](../cloud-run-common-clock/pack.py), and pass the archive to `evaluate.py --payload` to verify the frozen registration. [Previous exploratory clock comparison](../cloud-run-common-clock/README.md) · [Raw evidence](evidence)
