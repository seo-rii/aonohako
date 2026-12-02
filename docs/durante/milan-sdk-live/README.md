# Live matched-worker SDK judgments

The first trial enrolled twelve fresh private Seoul Cloud Run services in four batches. Every native server answered authenticated discovery. None advertised the pinned Milan profile, so no submission could be judged. [Original registration](https://github.com/seo-rii/aonohako/pull/265#issuecomment-7317484950)

A separately registered functional trial enrolled twelve more services. The first matching CPU appeared in the fourth batch at slot 9 (zero based). The SDK queried an authenticated Intel witness and the matched worker, selected the latter and made 16 decisions using 48 native executions and 80 discovery calls. It used the same fixed scale for every submission. The custody records include deletion responses for all 24 services and revisions. [Functional registration](https://github.com/seo-rii/aonohako/pull/265#issuecomment-7317564336)

| Submission | GCE median (ms) | SDK estimate (ms) | Error |
|---|---:|---:|---:|
| Bounded coins | 41.344 | 41.75 | +0.99% |
| Heap shortest paths | 33.865 | 34.50 | +1.87% |
| Range minimum | 11.057 | 8.90 | −19.49% |
| CPython | 47.300 | 48.45 | +2.44% |
| PyPy | 70.600 | 73.62 | +4.28% |
| Radix inversions | 80.258 | 62.74 | −21.82% |
| Radix inversions with ties | 81.737 | 64.50 | −21.08% |

At a 2,000 ms limit all seven estimates met the ±30% target and reproduced six accepted results and one wrong answer. At 1 ms all seven returned CPU time limit exceeded with a null duration. At 80 ms both radix programs completed within the SDK limit and returned their normal AC and WA. Both pinned GCE medians exceed 80 ms. Estimates inside the tolerance can still cross a contest cutoff. The seven GCE medians each use seven pinned launches with the identical runtime, program and input. [Pinned reference study](https://github.com/seo-rii/aonohako/pull/263)

Run `python3 -B docs/durante/milan-sdk-live/replay_sdk.py` from the repository root. It replays the actual server responses through the SDK, checks request and artifact digests, and compares each decision and exact duration with the live record. The acquisition receipts and native journals are in [evidence](evidence/). The raw times and ratios are in [results.json](results.json). Both trials used SDK commit `6abbba11439fc890131ceb1a4b8b7412d875228c` and server commit `df2338c373a46a0dd7242b148be63738195ae8db`.
