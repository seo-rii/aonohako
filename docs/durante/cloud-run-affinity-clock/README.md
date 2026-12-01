# One CPU model and one common time conversion on fresh Cloud Run workers

One of twelve new Cloud Run placements matched the pinned GCE model, AMD EPYC 7B13. On this worker the registered rule estimated all **60/60** managed workloads within ±30%. Its median absolute error was **8.58%**. The worst was **−25.15%** for the medium Java weighted-interval submission (48.966 ms estimated versus 65.418 ms on GCE). The prospective experiment required **two** new matching workers, so it failed its placement criterion. The CPU model was available on three of 24 placements across the discovery and follow-up studies. [Frozen procedure](protocol.md) · [All results](results.json)

All four VMs, all five algorithms and all three problem sizes used **the median of three native child CPU times multiplied by 183855269/261566250 (about 0.7029)**. The factor came from 20 earlier submissions. The 60 managed inputs and their pinned GCE reference from the discovery study were reused here. Only the placements were new. The twelve private Seoul services executed all 4,320 launches successfully, with identical input, output and runtime hashes and confirmed removal. [Earlier calibration](../cloud-run-managed-clock/README.md) · [Per-service evidence](evidence)

| Placement and CPU affinity | Within ±30% using the same factor | Median absolute error | Worst signed error by magnitude |
| --- | ---: | ---: | ---: |
| Matching worker, default affinity | 60/60 | 8.58% | −25.15% |
| Matching worker, one logical CPU | 60/60 | 13.09% | −28.44% |
| All twelve workers, default affinity | 610/720 | 13.82% | +62.36% |
| All twelve workers, one logical CPU | 569/720 | 17.92% | −54.02% |

A service configured for one vCPU exposed multiple logical CPUs in its affinity mask. For each input and repetition the bootstrap interleaved the original mask with a single allowed CPU, setting the sealed guest's mask immediately before starting a new runtime. The independent GCE reference always ran on logical CPU 1 with SMT disabled. Pinning alone left the worst error above 50% for arbitrary placements. On the matching worker the default-affinity medians had the smaller worst error. [Trial wrapper](guest.py) · [Scorer](evaluate.py)

Run `python3 -B evaluate.py` here to replay registration, identities, every paired receipt, errors and cleanup. To calculate a completed submission's time on a matching worker, save its three trusted default-affinity JSONL receipts and run `python3 -B estimate_milan.py receipts.jsonl`. The estimator returns the scaled time in nanoseconds, rounded once, plus the raw median. It checks worker, CPU model, submission, input, output and distinct repetitions. It requires no problem or language lookup. This operator tool has no live worker-selection or TLE authority. [Three-run estimator](estimate_milan.py)
