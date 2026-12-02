# Lower bounds for a common five-worker CPU clock

Even with the answers for all 32 inputs, the smallest possible worst error on this cohort is **39.51%** for a weighted sum of five workers’ total CPU times. Pricing user and system CPU independently reduces that optimum to **32.89%**. Extra boot probes can help choose the weights. Every possible choice in these two classes still misses ±30% on this cohort.

| Submission features available to the clock | Best worst error across 32 inputs | Lower bound from two inputs |
|---|---:|---:|
| One median of total CPU per worker, five nonnegative weights | 39.51062156% | 39.31773864% |
| Separate user and system medians per worker, ten nonnegative weights | 32.88666995% | 31.90684842% |

The five workers are the placements enrolled for the extended managed-runtime study. Each ran every input three times, giving 480 Cloud Run launches. The 24 boot controls use the frozen seven-run GCE reference from the earlier probe study. The eight long submissions use seven measurements each on the new pinned Milan VM. This retrospective calculation fits all 32 reference medians simultaneously. Each worker has its own weights, shared across every input and language. There is no intercept. [Five-worker journals](../README.md) · [Boot-control reference](../../cloud-run-global-probes/README.md)

## A two-input proof

Divide each Cloud Run feature by its input’s GCE reference. Compare the normalized features for two inputs A and B. If every worker feature for A is at least *k* times the corresponding feature for B, the same inequality holds after taking any nonnegative weighted sum. For both predictions to fall within ±30%, that ratio could be at most 1.30/0.70, or 13/7 ≈ 1.85714. More generally, the required error is at least (*k* − 1)/(*k* + 1).

The following ratios use worker order h0 through h4. Each pair in the second row lists user and system CPU in that order.

| Features | Input A and GCE median | Input B and GCE median | A/B normalized ratios for the five workers |
|---|---|---|---|
| Total CPU | BEAM extended subset sum, 348.799 ms | BEAM short rank, 171.067 ms | 2.41041, 2.50759, **2.29586**, 2.36646, 2.33110 |
| User and system CPU | BEAM extended subset sum, 348.799 ms | JS extended subset sum, 574.933 ms | (2.61905, 2.10747), (2.26585, 2.29748), (2.02665, 2.37680), (2.55981, **1.93715**), (2.56432, 1.97085) |

The two exact minima are 24455396186/10651972661 and 273155267764/141008622931. Both exceed 13/7. The component comparison uses two long targets measured on the same GCE VM. Separate medians mean first taking the three-run median for each component on its own. Summing the two component medians can differ from the median of the three totals.

## Proving the 32-input optima

Let *xᵢ* be the vector of normalized worker features for case *i*. The linear program minimizes *e* over nonnegative weights *w*, subject to |*xᵢ*·*w* − 1| ≤ *e* for every input. Minimizing the maximum relative error addresses the specified tolerance directly. The fitted coefficients are hindsight witnesses for this fleet.

The certificate gives two independently checkable bounds. Its primal weights achieve the stated maximum error on the raw rows. Its dual assigns nonnegative masses λ to selected signed case constraints, where sign *s* is +1 for overestimation and −1 for underestimation. The masses sum to one and every feature of Σλ*s xᵢ* is nonnegative. Weighting the constraints *s*(*xᵢ*·*w* − 1) ≤ *e* by λ then proves *e* ≥ −Σλ*s* for every feasible *w*. The exact dual lower bound equals the primal error for both feature sets. [Rational certificates](certificates.json)

From this directory, run the following checks with Python 3.11 or newer.

```sh
python3 -B bounds.py
python3 -B -m unittest test_bounds
```

The verifier uses the standard library, replays the original worker and GCE receipts, recomputes the medians and checks the exact inequalities using rational arithmetic. To independently derive the coefficients, run `python3 -B solve.py` with SciPy and SymPy installed. The optional solver compares HiGHS dual simplex and interior point and reconstructs the active equations exactly. [Verifier](bounds.py) · [Solver](solve.py)

The result rules out a zero-intercept, nonnegative linear combination of these five workers’ measured total times or their ten separate component medians as a general ±30% guarantee on the recorded reference values. It leaves open predictors with additional per-execution measurements, different aggregation rules and the effect of reference variability. An independent cohort would still be necessary to qualify any replacement.
