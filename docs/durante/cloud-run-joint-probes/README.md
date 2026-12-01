# Calibrating five Cloud Run workers together

A worker pool can emulate one fixed reference clock by pricing its five native CPU readings jointly. This retrospective test holds all five prices fixed across submissions on that fleet. Changing one worker requires refitting the five prices on the same 24 boot probes.

## Registered calculation

For each probe, divide each worker's three-run median CPU time by the fixed seven-run GCE median from study #247. Fit a nonnegative least-squares regression of the constant 1 on those five ratios across all 24 probes. Use zero intercept, round each coefficient to the nearest billionth, and estimate any submitted program's CPU time by the sum of its five raw worker medians times those coefficients. Each probe gets equal weight. Worker identity determines its column throughout the calculation. No CPU model, language, input size or problem identifier selects the weights.

Score the first five workers in each of #247, #249 and #260 against each enrollment's registered target medians. Also score each of the 35 preregistered single-worker replacements in #247 and #249. All cases must be within ±30%, inclusively. Report the original policy's second-smallest independently scaled time as a comparator. Keep every miss, the number of cases inside the bound, fleets passing every case and each cohort's largest errors.

The archived reference values and earlier policies' scores were already public when this method was chosen. The clock fit uses only the fixed probes. #260 reuses #249's target programs and reference with fresh workers. Replacement fleets share workers. These data can reject a candidate before a new trial. This experiment measures completed runs and does not establish a live cutoff policy.
