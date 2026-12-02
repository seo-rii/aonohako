# Minor-fault pricing with frozen #247 boot references

Adding a common price for minor page faults left **4 of 8** extended submissions within ±30% of pinned native CPU time. The worst error stayed at **+74.54%** for PyPy subset sum. On BEAM subset sum the estimate moved from 484.519 to 524.741 ms against a 321.157 ms GCE median. This comparison used ordinary default-page launches on both platforms.

Both models used the original #247 pinned GCE medians for 24 boot controls, with one fit per newly enrolled Cloud Run worker. Target references came from seven fresh pinned GCE launches per submission in #276. Each worker contributed its three-run feature medians and the fleet returned the second-smallest of five predictions. The baseline priced user and system CPU. The alternative included minor faults in the same fit. Both used exact nonnegative least squares on relative residuals, a zero intercept and one equation across languages and cases. The earlier fleet’s BEAM discrepancy was known when the comparison was registered. The frozen control journal digest is recorded in the registration. [Secondary registration](registration.md) · [Boot reference](../cloud-run-global-probes/README.md) · [Paired page study](../cloud-run-page-clock/README.md)

| Extended submission | Default GCE ms | User + system ms | Error | With faults ms | Error |
|---|---:|---:|---:|---:|---:|
| BEAM Euler trail | 1601.247 | 2150.143 | +34.28% | 2177.613 | +35.99% |
| BEAM subset sum | 321.157 | 484.519 | +50.87% | 524.741 | +63.39% |
| Node Euler trail | 542.203 | 692.073 | +27.64% | 692.073 | +27.64% |
| Node subset sum | 541.636 | 352.351 | −34.95% | 352.351 | −34.95% |
| JVM Euler trail | 430.519 | 533.595 | +23.94% | 533.595 | +23.94% |
| JVM subset sum | 516.736 | 632.800 | +22.46% | 633.671 | +22.63% |
| PyPy Euler trail | 469.162 | 586.455 | +25.00% | 586.455 | +25.00% |
| PyPy subset sum | 252.685 | 441.024 | +74.54% | 441.024 | +74.54% |

Four workers selected a zero fault price. On h1 the fitted fault price became positive, the system CPU price fell to zero and the sum of squared relative control errors improved from 0.86443 to 0.83741. The changed worker price affected three fleet predictions. The errors grew in all three. This prices a count of faults at a constant cost per worker. The results leave open other ways to represent the cost of page handling.

The registration and exact fitter were published before this analysis accessed fresh target receipts. The analyst recorded the sixteen predictions and ten fits before opening the new target GCE observations and checked that they matched the final replay exactly. The archived data cover one enrolled cohort and eight submissions. These observations supply an independent diagnostic comparison for the registered formula. They do not qualify a verdict clock.

From this directory, run the verifier and targeted tests with Python 3.11 or newer.

```sh
python3 -B report.py
python3 -B -m unittest test_model
```

The verifier first runs the parent enrollment, reference, receipt and deletion checks. It reads the approved launch journals, refits the exact prices and compares the full result with the archived JSON. Each scale, coefficient, target estimate and relative error is available as an exact number. [Results](results.json) · [Fitter](model.py) · [Scoring](compare.py)
