# Startup correction on the fourth independent 100-input panel

Use the original 20 artifacts, five fresh inputs per artifact, five new one-vCPU Cloud Run workers and an independently booted, CPU1-pinned, SMT-disabled Milan VM. Collect three completed ordinary executions per worker and seven ordinary executions per GCE input. Compare the single estimate for each case to the median of its seven reference times. To qualify, every one of the 100 registered inputs must have matching output and an absolute relative error at most 30%. Missing or censored measurements fail their case. The source of the estimate is Cloud Run. The paired GCE target timings are for evaluation only.

Each Cloud worker already runs generic rank and walk controls at boot. For each managed runtime, take each short control's median of three CPU times, average those two medians on each worker, then take the second-smallest of five worker values, B. G is the corresponding mean of the two seven-repetition ordinary CPU1 median times archived before this study. The runtime is the evaluator language of the request. Native processes do not have a VM bootstrap contribution. No problem ID, input size, target native runtime, or fitted per-language coefficient enters the price.

Compute A2 and A3 as the second and third worker medians of target-fault-adjusted CPU time before the SDK multiplier. R2 is the second worker median of raw target CPU; M2 is the second worker median of raw CPU multiplied by the observed anonymous share of peak RSS, capped at one, zero if unsampled. The first median for each quantity is always over three attempts on the same worker. All times are nanoseconds.

    P = (470385 A2 + 337356 A3 + 97334 M2) / 1000000 + 415278
    estimate = (1 - 0.5 min(1, B/R2)) P + 0.5 min(1, R2/B) G

Use P itself for a native process. The half-strength correction was chosen among {0, 0.25, 0.5, 0.75, 1} by minimum maximum relative error on 319 earlier paired observations. The third cohort's first results motivated investigating startup. Its observations were excluded from the coefficient fit. The fourth cohort is the prospective test. Its separate seed changes the input bytes while preserving the problem families and size schedule. All five workers are predeclared. Preserve original enrollment, outcomes and cleanup records.
