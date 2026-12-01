# A common Cloud Run clock on longer managed submissions

## Registered comparison

Use the eight extended subset-sum and Euler-trail targets already sealed for OpenJDK, Erlang/OTP, PyPy and Node. Compare with seven completed runs per target on CPU 1 of a fresh AMD Milan (EPYC 7B13) Compute Engine VM with SMT disabled. Both platforms use the same OCI image, runtime bundle, submission artifacts, stdin and expected stdout. The eight targets' local pilot medians spanned 0.43–2.79 seconds. [Target registry](../long-managed-algorithms/registration.json)

Enroll the first five fresh one-vCPU private Cloud Run placements, each pinned to its first allowed logical CPU, with concurrency one, 2 GiB and startup boost disabled. Each worker runs the same frozen 24 probes three times before the eight targets. Each target gets three fresh process launches per worker. One scale per worker is the median of the 24 ratios between #247's immutable GCE probe medians and that worker's probe medians. Use the **second-smallest** scaled worker median for every target. Record the third-smallest as a comparator and, if a worker identifies as EPYC 7B13, the first such worker's median times 183855269/261566250. The latter uses the previously frozen coefficient.

The primary criterion is that all eight estimates fall within ±30% of their pinned GCE medians, inclusive. Verify the input, output, program and runtime identities in every receipt. Missing or failed launches make the trial incomplete. Preserve every target and miss. Do not substitute workers after observing a target, refit any coefficient on target times, or use CPU model admission for the primary estimate. Each worker runs 96 fresh processes (72 probes and 24 targets). GCE runs 56 target processes. These are completed CPU times, including VM startup. No deadline verdict is inferred from the study.

The reference evaluator only receives the eight targets after the manifest is frozen. Each worker's process identity and CPU affinity must stay fixed throughout its measurements. Check deletion of all five temporary services and their revisions, and the reference VM and boot disk.
