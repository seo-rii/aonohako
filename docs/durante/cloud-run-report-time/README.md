# Common CPU times from the live judge

Five newly commissioned private Cloud Run workers judged two previously registered C++ submissions at 2,000 ms. The new CPU-time option returned the expected AC and WA. The WA's measured time exceeded the ±30% accuracy target against both independent, CPU-pinned AMD Milan boots. The native stdout checker determined its verdict. The five workers used the same 24 fixed probes and one common calculation for both programs. [Exact per-worker times and scales](results.json) · [Sealed native requests](../cloud-run-live-quorum/registration.json)

| Submission | Verdict | Estimated CPU | Pinned GCE medians | Relative errors | Caller wall time |
| --- | --- | ---: | --- | --- | ---: |
| radix | AC | 97.106 ms | 78.552 / 78.776 ms | +23.62% / +23.27% | 56.84 s |
| radix-ties | WA | 115.364 ms | 81.165 / 81.113 ms | +42.14% / +42.23% | 9.58 s |

For radix-ties, the five scaled worker medians in enrollment order were 115.364, 122.092, 89.209, 84.664 and 118.847 ms. Three workers measured over 115 ms. On an earlier Cloud Run fleet the same fixed clock estimated 82.764 ms for the same executable and input. Both pinned reference boots remained within 0.052 ms of each other. This new first-five enrollment exceeded the accuracy target before any worker replacement. The source of the difference between host and workload combinations remains open. [Original ample-time estimate and pinned references](../cloud-run-live-quorum/) · [All 30 native receipts](evidence/http.jsonl.gz)

The end-to-end times include the upload of the executable on each native request. The first submission also includes 360 calibration runs. The second reused the same five profiles. Five services and five revisions returned HTTP 404 after deletion. The trials used the pinned server binary and runtime bundle from the replacement study. Each private worker and its children shared one logical CPU. [Enrollment](evidence/enrollment.json) · [Deletion receipts](evidence/cleanup.json)

To reproduce the comparison, run `python3 -B replay_time.py` here. It checks the submitted binaries and inputs against their pre-existing digests, replays all 55 HTTP exchanges through the SDK and reads the original GCE receipts for both boots. The clock option and the two comparison cases were published before collection in [Aonohako #259](https://github.com/seo-rii/aonohako/pull/259).
