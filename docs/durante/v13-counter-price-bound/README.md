# Can a common Durante v13 counter price meet the 30% bound?

**No nonnegative price for the observed instructions, REP MOVS bytes and REP STOS bytes fits all 55 completed v13 submissions within ±30% of ordinary GCE CPU time.** A shared nonnegative fixed startup term improves the best possible worst error to **36.47%**. Allowing each reference to assume the most favorable value anywhere between its fastest and slowest of seven runs still gives **35.05%**. These are exact minimax bounds for the specified models. [Rational certificates](results.json)

| Inputs to the common clock | Best possible worst error against the seven-run median | Best possible worst error with favorable references |
|---|---:|---:|
| Instructions, MOVS bytes and STOS bytes | 87.08% | 86.13% |
| Same three counts and a shared intercept | 36.47% | 35.05% |

The inputs are the 25 C++, 15 Rust and 15 PyPy cases with complete, uninterrupted diagnostic counters and matching stdout. The same submitted artifacts and inputs were executed seven times on the ordinary pinned GCE worker. Another 45 cases lacked a complete v13 measurement across Java, Erlang and Node. The theorem concerns the 55 measured inputs. These prices were fitted after observation and have no judging authority. [Durante v13 receipts](../instrumentation-hundred/) · [Pinned CPU references](../component-corpus100/)

## Five cases suffice for the affine bound

At the optimal shared affine prices, three estimates reach +36.47% and two reach −36.47%. A feasible price vector and nonnegative weights for these five inequalities prove that every permissible price vector incurs at least this much worst-case error. All five inputs belong to different problems.

| Input | Instructions | REP MOVS bytes | REP STOS bytes | GCE median (ms) | Active limit |
|---|---:|---:|---:|---:|---|
| Rust convolution-5 | 268,256,649 | 0 | 632 | 17.669 | Upper |
| PyPy matching-5 | 358,801,055 | 1,456 | 1,272,240 | 95.274 | Upper |
| C++ posterize-1 | 227,172 | 0 | 1,984 | 1.289 | Upper |
| PyPy mst-5 | 1,045,978,007 | 1,456 | 605,024 | 236.255 | Lower |
| C++ scrivener-5 | 58,874,615 | 0 | 1,984 | 10.495 | Lower |

For an individual pair, Wall-5 took 18.306 ms and convolution-4 took 8.774 ms, a CPU ratio of 2.086. Both recorded 0 MOVS and 632 STOS bytes. Wall-5's instruction count was 1.332 times the convolution count. With common nonnegative weights and intercept, the predicted ratio can be at most 1.332. That pair alone forces a 22.06% worst error. The five-case certificate establishes the stronger 36.47% result. [Certificate verifier](replay.py)

## Leaving out one runtime

Fit the affine model on the other two runtimes and evaluate each omitted case against its seven-run median. All held-out inputs are scored. The zero weight for an unobserved MOVS component in the native-only fold is one admissible minimax training choice.

| Omitted runtime | Within ±30% | Worst signed error | Worst input |
|---|---:|---:|---|
| C++ | 21/25 | −39.82% | scrivener-5 |
| Rust | 12/15 | +93.08% | convolution-5 |
| PyPy | 3/15 | +409.48% | matching-5 |

To reproduce the exact certificates from the frozen evidence, run in this directory with Python 3.10 or later.

    python3 -B replay.py | diff - results.json

For each observation and sign s in {−1,+1}, an admissible price vector p obeys s·(p·x/y − 1) ≤ e. The verifier reconstructs one price vector and checks both inequalities on every observation. It then solves for nonnegative weights on a few active inequalities. The weights sum to one and their weighted coefficient for each feature is nonnegative. Summing the inequalities therefore implies e ≥ −sum(weight·s). The verifier establishes equality with the feasible primal error using exact rational arithmetic. For the range sensitivity it uses the largest GCE measurement for the upper constraint and the smallest for the lower constraint.
