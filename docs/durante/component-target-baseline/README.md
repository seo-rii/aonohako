# Target-only CPU on a new Cloud Run fleet

Five new private Cloud Run workers ran 32 ordinary submissions through Aonohako. Each worker ran the same compiled artifact three times for each input. A separate CPU-pinned Milan GCE VM supplied the seven ordinary CPU measurements per artifact published in [the original API trial](../component-live-clock/README.md). The four runtimes were HotSpot, Erlang/OTP, PyPy and Node.js.

The preregistered candidate measures the submission's user and system CPU by subtracting each component of the pre-exec helper baseline. It applies the 24 boot-control prices and the capped first-touch credit from the earlier study. It then multiplies the second-smallest of the five worker medians by **0.9545659600124567**. Every submission receives the same multiplier. The exact fractions and qualification rule were frozen before enrollment at [0a2639e](https://github.com/seo-rii/aonohako/commit/0a2639ec2e43b625c905f430fd439512891f8f6c).

The multiplier minimizes the largest absolute relative error on 16 historical measurements from grid BFS, LCS, Euler trail and subset sum. Given the smallest and largest training ratios of estimated to native time, the multiplier is two divided by their sum. KMP, Fenwick and both IOI Dreaming inputs were withheld across all four runtimes. The registration was informed by the earlier archived failures. Only the new fleet is prospective. The held-out programs appear in the archived corpus but supply no observations to the multiplier fit.

| Clock | New fleet within ±30% | Median absolute error | Worst signed error |
| --- | ---: | ---: | ---: |
| Stock SDK with helper CPU | 31/32 | 11.82% | +32.24% JVM KMP |
| Target-only CPU | 31/32 | 10.41% | +30.59% JVM KMP |
| Whole CPU with its own single training multiplier | 32/32 | 6.52% | +25.31% JVM KMP |
| **Target-only CPU with its single training multiplier** | **32/32** | **5.85%** | **−25.75% Erlang KMP** |

The primary candidate met the threshold on **16/16 held-out inputs** with median absolute error 6.50%. The warm stock SDK used to capture the receipts took a median 3.70 seconds per decision. This includes 15 native executions on five workers. The alternative time formulas were applied during replay.

Across the three archived cohorts the primary candidate passed 32/32, 12/12 and 11/12. The remaining error is **+30.1010% on JVM KMP** in the second repeat cohort. It exceeds the threshold at full precision. This result limits what the new fleet can establish about deployment-wide accuracy. All 480 prospective target outputs matched, and separate Cloud Run API queries confirmed deletion of all five services and five revisions.

Run the checks from this directory with Python 3. The replay checks raw target and boot receipts, exact request and output digests, worker identities, archived CPU-pinned measurements, both fitted prices and the stock SDK's 32 decisions.

```sh
python3 -B -m unittest discover
python3 -B replay.py --training-only
python3 -B replay.py | cmp - results.json
```
