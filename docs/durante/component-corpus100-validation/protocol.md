# Another 100 inputs on a fresh validation fleet

The first 100-input prospective test of the offset clock passed 86 cases. We used those 100 completed pairs and all 119 earlier pairs to choose a single affine predictor of the ordinary GCE CPU median. It uses only target CPU and the target-fault-adjusted estimates from the five Cloud Run workers. It never uses the problem name, input size or language to choose prices. The fit and its entire calibration dataset are separate from the 100 new input byte strings in this registration. The same twenty algorithms and twenty executables recur.

For each worker, take the median of its three raw target CPU durations and the median of its three target-fault-adjusted costs (before v2's global multiplier). Let R2 denote the second-smallest raw median. Let A2 and A3 denote the second-smallest and third-smallest adjusted medians. All quantities are in nanoseconds. The common completed-time estimate is exactly

    (362129 * R2 + 227256 * A2 + 288198 * A3) / 1000000 + 337765

The coefficients were rounded after minimizing worst relative error on the earlier 219 comparisons. The three observed quantities share a common price for every program. A previous comparison evaluated a larger set of nonnegative coefficients. These three quantities and one intercept gave the smaller model with an apparent worst error below 30%. This is calibration evidence and does not count toward the prospective test.

Retain the first five standard-v1 Cloud Run worker processes and one ordinary CPU1-pinned SMT-disabled AMD Milan GCE boot. Use the same 24 boot controls, solver executables, upper budgets, 3×5 Cloud launches, 7 GCE repetitions, and exact stdout protocol as the first study. Run all 100 fixed cases and archive failed attempts. An unavailable/missing result or a wrong answer cannot count as a pass. The primary metric is exact absolute relative error against the median of seven ordinary CPU durations. Every one of the 100 new cases must lie in the closed ±30% band. Identical solution binaries and disjoint input digests are verified before enrollment.
