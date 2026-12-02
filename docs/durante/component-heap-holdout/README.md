# A frozen common clock on an unseen shortest-path workload

The stock `component-target-v1` SDK judged eight ordinary submissions on five fresh Cloud Run workers. All eight completed within ±30% of the ordinary CPU-pinned Milan reference. Median absolute error was **8.64%**, with the largest error **−26.49%** on the Erlang lite input. The reference times ranged from 54.93 ms to 1,342.77 ms.

| Runtime | Lite GCE CPU | Lite Cloud estimate | Error | Full GCE CPU | Full Cloud estimate | Error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Erlang/OTP | 265.72 ms | 195.33 ms | −26.49% | 1,342.77 ms | 1,517.59 ms | +13.02% |
| Java 21 | 151.73 ms | 165.81 ms | +9.28% | 260.23 ms | 259.04 ms | −0.46% |
| Node.js | 54.93 ms | 51.96 ms | −5.40% | 140.29 ms | 129.07 ms | −8.00% |
| PyPy | 110.41 ms | 116.33 ms | +5.36% | 385.02 ms | 425.74 ms | +10.57% |

The [pre-enrollment registration](https://github.com/seo-rii/aonohako/commit/a04ecfdf319ab2ab4ad2254a7e5eae1de1dcebd1) fixed the compiled SDK revision, scoring rule, input and output hashes, worker count, order and limits. Every language and input used the exact common multiplier from [the previous Clock study](../component-target-baseline/README.md). The graph shape and the ordinary reference times contributed no training data. Both inputs force a shortest-path priority queue to improve each sink repeatedly. The lite and full cases come from [Durante's contest corpus](https://github.com/seo-rii/durante/pull/185).

The first Cloud Run worker compiled the four submissions through Aonohako. Discovery calls bound each compile request to that worker before and after execution. The SDK and the GCE worker used the same compiled binaries for both tiers. The Cloud Run study recorded 15 target launches and one live SDK decision per case. The separate ordinary GCE API worker ran seven launches per case on CPU 1 of an SMT-disabled n2d-standard-4. Each completed run matched the independently generated answer. Cleanup queries confirmed deletion of five temporary Cloud Run services, five revisions, the separate VM and its boot disk.

This experiment covers one algorithm at two sizes and one fresh Cloud Run allocation. The previous archived JVM KMP miss of +30.101% remains in the qualification record. The time comparison here uses measured target CPU and the fixed common correction. It does not estimate native time from Durante instruction counts.

To regenerate the inputs, use a local Durante clone containing commit `6362c6ef6aada323044b6c6e91839e9e494ecc2f`. Run in this directory with Python 3. The replay verifies compilation frames, request and output identities, calibration observations, real SDK decisions, all 56 pinned CPU samples and the deletion receipts.

```sh
python3 -B prepare.py /path/to/durante targets.tar.gz
python3 -B score.py | cmp - results.json
```
