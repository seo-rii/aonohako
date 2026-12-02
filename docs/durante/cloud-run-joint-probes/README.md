# Calibrating five Cloud Run workers together

Fitting the five worker prices together missed the ±30% target in each of three archived enrollments. The errors persisted when changing a single worker. Only 10 of 70 replacement fleets passed every target, compared with 70 of 70 for the second-smallest independently calibrated time on those same two enrollments.

| Worker enrollment | Held-out targets | Joint fit within ±30% | Largest joint error | Second-smallest within ±30% |
| --- | ---: | ---: | --- | ---: |
| #247 | 36 | 35 | +30.46% on long PyPy union-find | 36 |
| #249 | 48 | 46 | +33.01% on long JVM union-find | 48 |
| #260 | 48 | 46 | +34.14% on medium CPython minimum spanning tree | 47 |

The 35 replacement fleets in #247 passed 1,233 of 1,260 individual comparisons, and 9 passed every case. In #249 they passed 1,618 of 1,680, and 1 passed every case. Fitting the fixed probes well enough to drop workers from the sum still leaves errors on unseen programs. The second-smallest estimate also exceeded the target on the independent #260 worker pool. Neither method qualifies for general judging under the registered maximum-error criterion. [Per-fleet weights, misses and reference times](results.json)

A worker pool can emulate one fixed reference clock by pricing its five native CPU readings jointly. This retrospective test holds all five prices fixed across submissions on that fleet. Changing one worker requires refitting the five prices on the same 24 boot probes.

## Registered calculation

For each probe, divide each worker's three-run median CPU time by the fixed seven-run GCE median from study #247. Fit a nonnegative least-squares regression of the constant 1 on those five ratios across all 24 probes. Use zero intercept, round each coefficient to the nearest billionth, and estimate any submitted program's CPU time by the sum of its five raw worker medians times those coefficients. Each probe gets equal weight. Worker identity determines its column throughout the calculation. No CPU model, language, input size or problem identifier selects the weights.

Score the first five workers in each of #247, #249 and #260 against each enrollment's registered target medians. Also score each of the 35 preregistered single-worker replacements in #247 and #249. All cases must be within ±30%, inclusively. Report the original policy's second-smallest independently scaled time as a comparator. Keep every miss, the number of cases inside the bound, fleets passing every case and each cohort's largest errors.

The archived reference values and earlier policies' scores were already public when this method was chosen. The clock fit uses only the fixed probes. #260 reuses #249's target programs and reference with fresh workers. Replacement fleets share workers. These data can reject a candidate before a new trial. This experiment measures completed runs and does not establish a live cutoff policy.

## Replaying the result

Run `OPENBLAS_NUM_THREADS=1 python3 -B replay.py` in this directory with NumPy and SciPy installed. The replay checks the original three worker enrollments and compares every regenerated result with the recorded JSON. The procedure was committed at `56de646ddd351b4a458256dfc0a4ea315be1bf5c` before scoring.
