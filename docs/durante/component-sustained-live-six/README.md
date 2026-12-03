# Six-language live verification of the sustained clock

The Python SDK at the registered commit evaluated six fixed submissions using `component-sustained-v1` on five freshly provisioned Seoul Cloud Run workers. 5 of 6 inputs fell within ±30% of the median of seven CPU-pinned Milan executions of the same request. All 90 target launches produced the expected stdout. The SDK returned times for all six submissions. The largest absolute error was +41.55% on `native-grid-6`.

The first occurrence of each language in the preceding 100-case manifest determined the selection. Each worker performed three executions per case, after measuring 24 enrollment controls. The independent calculation reproduced the online decisions from these receipts. The online decision used a 10,000 ms common budget and 20,000 ms raw CPU watchdog. The six-case transfer gate failed. [Registered protocol](protocol.md) · [Original 100-case study](../component-long-mixed100/)

| Language | Submission | Live status | Pinned median (ms) | Live SDK (ms) | New fleet error | First fleet error | Offline budget (ms) | Offline verdict |
|---|---|---|---:|---:|---:|---:|---:|---|
| Rust | native-grid-6 | Accepted | 280.799 | 397.477 | +41.55% | +81.57% | 280 | Time Limit Exceeded |
| Node.js | sort-bs-4 | Accepted | 62.052 | 54.078 | -12.85% | -7.25% | 62 | Accepted |
| C++ | native-wall-1 | Accepted | 295.669 | 311.791 | +5.45% | +17.16% | 295 | Time Limit Exceeded |
| PyPy | mst-1 | Accepted | 69.730 | 60.592 | -13.10% | -4.94% | 69 | Accepted |
| Java | dijkstra-2 | Accepted | 149.531 | 123.087 | -17.68% | -11.58% | 149 | Accepted |
| Erlang | sieve-4 | Accepted | 246.326 | 185.526 | -24.68% | -15.94% | 246 | Accepted |

The first-fleet error comes from offline evaluation of this same fixed clock on the previous 100-case live receipts. The new-fleet price was returned online by the SDK. The two experiments share the same seven GCE executions per input. [Mixed holdout results](../component-long-mixed100/results.json)

Calibration and the first decision together took 92.88 s. A single ordinary HTTP execution of that same input took a median of 3.41 s. For the five subsequent decisions, the median ratio of whole-SDK elapsed time to one ordinary HTTP execution of the same input was 7.59× (range 6.52–11.48×). [Caller and ordinary exchange timings](results.json)

The six additional threshold decisions reused the captured responses. The budget was the pinned median rounded down to whole milliseconds. The replay checks that the SDK returns TLE precisely when its exact price exceeds that budget. These rows add zero live executions. [Exact prices and seven-sample references](results.json)

Every original worker service and revision had returned HTTP 404 before the new fleet started. The five new service UIDs, process identities and revision identities are distinct. Independent checks obtained HTTP 404 for every new service and revision after collection. [Enrollment](evidence/cloud/enrollment.json) · [First-fleet deletion](evidence/first-fleet-deletion-binding.json) · [Second-fleet deletion](evidence/cloud/independent-deletion.json)

## Reproduction

Regenerate the 100 request bodies with the preceding mixed-panel study. Use a separate checkout of the SDK commit `50fe6be518af86d84526f3a52a8538d0c712e306` from PR #320. From the repository root run the following. The verifier checks input and output bytes, signed relative errors, fractional prices, public SDK thresholds, worker identities and the evidence hashes. [SDK source digests](registration.json) · [Archived evidence digests](evidence/sha256.json)

    python3 -B docs/durante/component-sustained-live-six/replay.py /path/to/mixed100/requests --sdk-root /path/to/registered-sdk | cmp - docs/durante/component-sustained-live-six/results.json
