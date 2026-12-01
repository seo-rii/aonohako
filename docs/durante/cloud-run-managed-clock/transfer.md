# Secondary transfer checks against the same pinned CPU

The primary evaluation stays at its published commit. At the time of registering this secondary analysis the first Cloud Run wave had completed, its CPU model strings were available, and the pinned GCE collection was in progress. We had inspected Cloud Run identities but had not examined its managed-run times or any pinned GCE reference times for either panel.

1. Re-evaluate the 20 submissions from the previous balanced-clock study against the seven-run medians on this pinned VM. Use the exact previous payload and both original three-run batches on every eligible three-model fleet. Compute one ratio per case by dividing its pinned GCE median by the median of all its Cloud Run estimates. Freeze one common scale as the median of the 20 ratios, giving each case one vote. Multiply every new nine-run estimate for all 60 managed submissions by that same number. Report counts and maximum error. No managed-panel timings inform this scale.
2. Compare the raw three-run median from each enrolled Cloud Run instance whose reported CPU model string exactly equals the GCE guest's model string to each of the 60 pinned reference times. Use all matches. Report availability and every error. The algorithm takes no CPU scale. A missing match yields no estimate.

Both alternatives use the original inclusive ±30% maximum-error target. Report failure and keep all cases if a candidate misses it. These supplementary comparisons share the same VM and the same 60 validation workloads, so they do not replace a fresh independent confirmation.
