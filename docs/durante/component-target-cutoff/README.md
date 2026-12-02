# A confirmed common CPU timeout on Cloud Run

Five private, single-instance workers ran the same JVM KMP submission on the [target-only SDK](https://github.com/seo-rii/aonohako/commit/49cdf1287f4ec24848fc35712d86d038c50bc105). Each worker executed three repetitions in each scenario. The workers calibrated against 24 boot probes and retained their identities throughout.

| Common limit | Raw CPU watchdog | Observed worker results | SDK decision |
| ---: | ---: | --- | --- |
| 1 ms | 50 ms | 15 CPU timeouts | TLE, certified lower bound 24.505 ms |
| 6,000 ms | 12,000 ms | 15 exact-output completions | AC, estimated CPU 211.481 ms |

The certified timeout carries a null completed-time field. It uses only the calibrated target user CPU already consumed in each stopped run, then the ordinary fleet statistics and global price. For the completed case, seven pinned ordinary Milan samples of the same class files and input gave a median of 161.281 ms. The +31.126% error exceeds the ±30% accuracy target for v1 on this placement. Applying the previously registered 39/40 adjustment to that completed estimate gives +27.848%. The actual SDK run in this study used v1. This is an additional observation of a previously studied input.

All five services and five revisions returned HTTP 404 after teardown. The collection supervisor timed out fetching a token during its independent post-deletion check. A separate read-only check confirmed every deletion. The arithmetic replay and the second deletion check both exited successfully. The evidence retains the HTTP responses, request digests, enrollment records and exact rational decisions.

To replay the two outcomes and compare them with the saved results, run the following from this directory.

```sh
python3 -B replay.py | cmp - evidence/replay.json
```
