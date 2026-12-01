# A common CPU clock calibrated by fixed worker probes

A fleet clock used exactly the same calculation for all 36 previously unseen submissions. Its estimate was within 30% of a pinned AMD Milan CPU on **35 of 36** cases. The median absolute error was **10.36%**. It missed the registered maximum-error criterion on the long PyPy union-find submission, at 99.168 ms versus 74.359 ms on GCE (**+33.36%**). All seven GCE controls were between 72.232 and 74.626 ms. Each of the twelve calibrated Cloud Run workers overestimated that case. [Prespecified policy](protocol.md) · [All estimates](results.json)

Each of twelve arbitrary one-vCPU Cloud Run workers ran 24 fixed sorting and dynamic-programming probes. Each CPU-pinned worker received one scale, the median of the ratios between GCE and Cloud Run probe times. The primary rule selected the five workers with the lowest typical multiplicative probe error. A target's time was the median of the five scaled worker medians, three fresh launches per worker. Its calculation requires no problem ID, CPU model or language. This costs 864 one-time probe launches across the twelve enrolled workers and 15 launches per reported submission. Replacing a worker requires new calibration. [Reusable calculator and numeric CLI](clock_model.py)

| Prespecified method | Within ±30% | Median absolute error | Worst signed error |
| --- | ---: | ---: | ---: |
| Five best individual probe fits | 35/36 | 10.36% | +33.36% |
| First five enrolled, independently scaled | 36/36 | 10.10% | +28.80% |
| Best three individual fits | 35/36 | 11.33% | +36.83% |
| All twelve workers | 35/36 | 10.96% | +31.08% |
| Older common multiplier on the selected five | 34/36 | 9.91% | +33.53% |

The first-five comparator passed these 36 inputs. Its transfer to another pool still needs confirmation. The holdouts cover longest increasing subsequence, connected pairs by union-find and weighted shortest paths on a DAG. Each has three sizes and implementations in OpenJDK, Erlang, PyPy and Node. All 2,160 Cloud Run and 420 GCE launches produced their expected answers. The GCE reference used a separate VM, the same binaries and runtime bytes, one pinned logical CPU and local hostname resolution. All twelve services, the reference VM and its boot disk were deleted. [Raw journals and platform receipts](evidence)

Reusing the earlier GCE boot's probe reference also reached 35/36. Its largest error was +35.01% for the same submission. With example limits 5% below and 5% above the fresh GCE time, the primary policy produced 12 and 13 different threshold decisions respectively. These are comparisons on completed CPU timings. [Reference transfer and cutoff sensitivity](transfer-results.json)

Run the following from this directory. The panel builder takes the original managed study's sealed workload and runtime archives plus an OTP 25 launch command. It builds the three new solvers' four implementations and regenerates the registration. The target oracle uses a Fenwick tree, graph traversal and Dijkstra respectively. Local small-case checks also compare the oracle with exhaustive subsequences, transitive reachability and Floyd–Warshall.

```sh
python3 -B -m unittest test_holdout test_clock_model
python3 -B evaluate.py
python3 -B transfer.py
```
