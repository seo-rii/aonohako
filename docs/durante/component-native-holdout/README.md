# A single Cloud Run clock for native C++ and Rust submissions

The unmodified `component-target-v1` SDK completed all six cases within ±30% of ordinary CPU time on an SMT-disabled AMD Milan reference. Across six paired medians the median absolute error was **6.54%** and the largest error was **−14.64%**. Applying the same fleet order statistic to uncalibrated target CPU placed two of six within ±30%, with a largest error of +61.32%.

| Language | Algorithm and input | GCE CPU (ms) | Cloud Run SDK (ms) | SDK error | Raw Cloud CPU error |
| --- | --- | ---: | ---: | ---: | ---: |
| C++20 | Dijkstra lite | 5.144 | 4.741 | −7.83% | +40.77% |
| C++20 | Dijkstra full | 47.596 | 45.686 | −4.01% | +30.95% |
| C++20 | LCS full | 120.606 | 125.260 | +3.86% | +23.88% |
| Rust 2024 | Dijkstra lite | 5.372 | 4.585 | −14.64% | +18.04% |
| Rust 2024 | Dijkstra full | 56.166 | 63.297 | +12.70% | +61.32% |
| Rust 2024 | LCS full | 166.465 | 175.224 | +5.26% | +40.52% |

[Registration](https://github.com/seo-rii/aonohako/commit/5303ae5f5a9b0df4abe4e71ca287c172179818eb) fixed the six inputs, outputs, SDK revision, both compiler images, ordering, common price and reference procedure before either side enrolled. Two real Aonohako compiler services built four x86-64 executables. The first measured worker sponsored C++ and a private compiler-only worker supplied Rust. Each language reused its Dijkstra executable for both inputs. The compile journals contain the exact artifact bytes sent to both environments.

The same five standard-profile Cloud Run workers executed each case three times with exact output checks. The live SDK returned one decision per case. Each GCE reference is the median of seven ordinary API executions pinned to CPU 1 of one n2d-standard-4. All 90 Cloud Run and 42 GCE executions returned the registered answers. The six live SDK calls each took 1.86–3.50 seconds wall time. A collector interruption before enrollment on an initial service triggered one commissioning retry. The evidence includes independent deletion receipts for that service, the five measured services, the Rust compiler service, all seven revisions, and the GCE VM and boot disk.

Combining previous archived and fresh comparisons with these six yields **101/102** within ±30% using the registered clock. The original +30.101% JVM KMP miss is retained. A single additional multiplier between 0.95224 and 0.99922 would cover all 102 observed pairs. The best possible worst absolute error on those same data is 27.79%. This interval is a retrospective sensitivity analysis. The SDK price was fixed throughout. Repeated comparisons share programs and reference inputs. Generalization to new hosts, languages, interactive tasks and executions stopped by the raw watchdog remains open.

From this directory, regenerate the input bundle using a Durante checkout that contains `6362c6ef6aada323044b6c6e91839e9e494ecc2f`. The replay verifies compilation replies, executable identities, both measurement journals, boot calibration, exact SDK fractions, output hashes and resource deletion.

```sh
python3 -B prepare.py /path/to/durante targets.tar.gz
python3 -B -m unittest test_sensitivity
python3 -B score.py | cmp - results.json
```
