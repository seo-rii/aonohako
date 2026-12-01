# Why a uniform adjustment cannot cover every worker replacement

On the two existing twelve-worker Cloud Run cohorts, even the best retrospective multiplier leaves a **30.234%** maximum absolute error against pinned Milan CPU time. This is a lower bound for multiplying every prediction of the existing five-worker clock by one constant. Each test changes one member of the first five to each possible spare and retains the original reference and the same 24-probe calibration procedure. [Single-replacement results](replacement-results.json) · [Exact bound and GCE samples](replacement-bounds.json)

| Extreme observed on the first cohort | Cloud Run estimate | Pinned GCE median | Estimate error | Multiplier needed for ±30% |
| --- | ---: | ---: | ---: | ---: |
| OTP short DAG, slot 2 replaced by 6 | 127.16 ms | 169.252 ms | −24.87% | At least 0.931697 |
| PyPy long union-find, slot 0 replaced by 6 | 104.29 ms | 74.359 ms | +40.25% | At most 0.926914 |

Let the smallest and largest estimated/reference ratios be L and H. A common multiplier must be at least 0.7/L and at most 1.3/H. The two requirements above have no overlap. The multiplier that equalizes the absolute errors at the endpoints is 2/(H+L). Its worst error is (H−L)/(H+L). The endpoints come from different worker replacements. The conclusion concerns a single adjustment covering all placements.

The PyPy union-find estimate still exceeds the **slowest** of seven pinned GCE runs by 39.75%. In the first cohort all 15 out-of-band comparisons, across two PyPy programs, miss the ±30% target even when they can choose the most favorable of their seven reference runs. In the second cohort each of its nine misses against the median has at least one GCE reading inside tolerance. The first cohort establishes a clock discrepancy too large to attribute to the observed reference spread. [Native samples and counts](replacement-bounds.json)

## Can boot probes identify a suitable spare?

For each departing worker, we chose among available spares using only the 24 boot probes. For each probe, compare the old fleet's median scaled CPU time with the replacement fleet's median, divide the larger by the smaller, and take the maximum ratio over the probes. Choose the spare with the smallest maximum ratio, breaking ties by enrollment order. All choices were scored retrospectively using the registered held-out submissions after the probe-based decision. The benchmark ran every spare during original collection. Commissioning them in a live system carries additional probe and startup cost.

| Spare candidates | Cohort | Fleets with every input within ±30% | Individual comparisons within ±30% |
| --- | --- | ---: | ---: |
| Each pair of spares | First, 36 inputs | 63/105 | 3,733/3,780 |
| Each pair of spares | Second, 48 inputs | 78/105 | 5,013/5,040 |
| All seven spares | First | 2/5 | 177/180 |
| All seven spares | Second | 4/5 | 239/240 |

With seven candidates the choice is still outside the limit on at least one input for four of ten retired slots. Similar boot-probe times alone do not establish replacement accuracy. The enumerations reuse measured inputs and workers, so their proportions describe these cohorts only. Reproduce both analyses with `python3 -B replacement_bounds.py` in this directory.
