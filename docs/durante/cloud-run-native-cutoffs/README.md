# Native CPU deadlines through the Cloud Run worker

Seven submissions ran through the actual embedded worker and its public `POST /execute` handler on two private, one-vCPU Cloud Run instances. Each C++, CPython and PyPy submission received the same three deadlines. Each service executed three repetitions in the registered order. The ample wall watchdog was 5 seconds. The worker returned 60 ACs, six WAs and 60 CPU timeouts across the 126 requests. [Frozen protocol](protocol.md) · [Machine-readable results](results.json)

| CPU limit | Observed outcomes on both hosts | Independent check |
| --- | --- | --- |
| 1 ms | 42 CPU timeouts | Every timeout reports the CPU limit as its cause. |
| 80 ms | 24 ACs and 18 CPU timeouts | On the 13 host–submission pairs with all three completed controls on the same side, 36 of 39 decisions agreed. The remaining pair had controls on both sides. |
| 2,000 ms | 36 ACs and 6 WAs | Each output matched the registered solver output. The incorrect inversion solver counted equal keys and produced a genuine WA in all six runs. |

On the Xeon Platinum 8481C, PyPy completed its ample controls in 63.616–72.186 ms and timed out once at 80 ms. On the EPYC 7B13, CPython completed its controls in 78.323–79.325 ms and timed out twice. The C++ long-bundles controls on the EPYC straddled the deadline at 62.788–83.202 ms. As a secondary check, pairing each middle verdict with the ample control of the same repetition gave agreement in 38 of 42 comparisons. These were separate launches. Stopped executions give a verdict but cannot supply a completed CPU time.

The first pair of services returned 126 initialization failures. The enrollment directory had mode 0700, so the sandbox helper could not traverse the path after dropping privileges. The retry made the verified executable path traversable, preserved the private request files and used two fresh services. The worker, program bytes, inputs, outputs, limits and scheduling rules stayed identical. Both enrollments preserve their original journals and confirm deletion of their services. [First enrollment](attempt1) · [Retry](evidence)

Run `python3 -B replay_live.py` in this directory to verify the checked-in journals and results. The optional `--payload` argument additionally verifies the archived retry bundle. The deployment wrapper exercised the sealed worker binary used for this study and supplied precompiled submissions. This experiment checks single-worker enforcement. The nine-run estimator has a separate evaluation on completed submissions. [Common clock evaluation](../cloud-run-balanced-clock/README.md)
