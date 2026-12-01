# A live fleet clock through the native judge

Five arbitrary one-vCPU Cloud Run workers used a single fixed-reference clock to judge seven submissions at three CPU limits. The real native worker returned the expected outcomes at both extremes. At 80 ms, six of seven decisions agreed with a separate fifteen-launch timing control. Overall agreement was **20/21**. A PyPy sort passed the live limit, while its independent control estimated 82.078 ms. The registered requirement for agreement on every case was unmet. [Frozen protocol](protocol.md) · [All decisions](results.json)

| Common CPU limit | Actual outcomes | Matched independent controls | Native launches |
| --- | --- | ---: | ---: |
| 1 ms | 7 CPU timeouts | 7/7 | 42 |
| 80 ms | 6 accepted, 1 CPU timeout | 6/7 | 47 |
| 2,000 ms | 6 accepted, 1 wrong answer | 7/7 | 42 |

At 80 ms the PyPy controls ranged from 72.969 to 88.717 ms when each worker's three observations were reduced to its minimum or maximum and the five scaled values were combined by median. The live decision used eight fresh runs, six ACs and two CPU timeouts. Replaying those observed votes produced the same live decision. The independent controls and the live trial sampled different launches. Three submissions had a control range containing 80 ms. These observed spreads are descriptive. The ±30% comparison to pinned GCE uses separate data. [Six-runtime accuracy study](../cloud-run-probe-fleets/)

## Two 80 ms decisions with earlier pinned GCE controls

Two static C++ submissions also had native controls from two independent pinned Milan boots with the same executable, input, ordinary worker and known output. The good radix implementation took **78.552 and 78.776 ms** on GCE. The fleet estimated **78.305 ms** and accepted it at 80 ms. The version that mishandles ties took **81.165 and 81.113 ms** on GCE. The fleet estimated **82.764 ms** and issued a CPU timeout at 80 ms. At 2,000 ms it completed and the ordinary checker returned WA. The two independent GCE controls and the live fleet agreed on both sides of this one threshold. The PyPy discrepancy above is relative to independent ample controls on the live workers. [Original pinned experiment](../gce-v13-inversions-203/) · [Exact-artifact comparison](pinned_comparison.py)

## Accounting and execution cost

The first five enrolled services each ran the same 24 boot probes three times and used the archived Milan probe measurements to compute a single scale. They then ran 105 ample controls and 131 actual threshold trials. The judge performed 58.4% fewer threshold launches than a complete 315-launch schedule. The reduction is in invocation count. Summed across the 21 decisions, the authenticated request round trips took 31.200 seconds, including 14.343 seconds inside the guest around the local native worker requests. The median decision spent 1.358 seconds in its sequential HTTPS calls. Individual native workers reported 6.769 CPU seconds across threshold launches. These are different measurements of the same run. Bootstrap time and the independent ample controls are excluded from those timings. [Service receipts and per-request journals](evidence/)

The fixed probes and the native execute handler inherited the same logical CPU on each service. The coordinator sent the registered program, input and expected output using the native worker's normal sandbox, with an upward-rounded CPU cutoff and an independent five-second wall watchdog. For completed submissions it checked the output hash, ordinary checker verdict and exact waited-child CPU time. The deliberate wrong answer was preserved. Every decision had a usable timing result. The replay checks the exact HTTP request against the enrolled bytes, service instance, revision and trial order. All five private services were deleted and independently re-queried.

This exercise covered precompiled C++, CPython and PyPy submissions on five live services. The 24 calibration probes also ran OpenJDK, Erlang and Node. A replacement instance would need fresh probes before receiving submissions under its predecessor's scale. The experiment performs this check across one enrollment. The application still uses its existing ordinary judging configuration.

## Reproduce

From this directory run

```sh
python3 -B -m unittest test_guest test_coordinator
python3 -B replay.py
python3 -B pinned_comparison.py
```

The replay reconstructs the 105 independent control measurements and the 21 adaptive decisions from the raw receipts. It validates the fixed probe reference, CPU affinity, output hashes, real worker results and placement cleanup. The compact target archive contains only the six distinct public submission artifacts underlying the seven requests. Each changed CPU cutoff can be applied to the original request serialization and verified against its recorded body SHA-256. [Coordinator](coordinator.py) · [Receipt replay](replay.py)
