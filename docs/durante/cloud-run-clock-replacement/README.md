# A worker replacement during a live judgment

Four ordinary submissions received their predeclared verdicts on five private Cloud Run services. During the second judgment the coordinator kept the same service URL and replaced its worker immediately after one native vote. The new process rejected the next execution request for the retired process with HTTP 412. The coordinator discarded the vote, remeasured only the changed worker and restarted the judgment. [Frozen submissions and expected answers](protocol.json) · [HTTP receipts and service records](evidence/) · [Replayed decisions](results.json)

| Submission | Common limit | Verdict | Native submissions executed | Workers calibrated | End-to-end wall time |
| --- | ---: | --- | ---: | ---: | ---: |
| CPython weighted shortest paths, first enrollment | 2,500 ms | AC | 6 | 5 | 48.241 s |
| CPython submission counts edges, replacement during judging | 2,500 ms | WA | 7 | 1 | 27.162 s |
| CPython weighted shortest paths, tight cutoff | 1 ms | TLE | 6 | 0 | 1.620 s |
| PyPy weighted shortest paths | 2,500 ms | AC | 6 | 0 | 2.358 s |

The 27.162 seconds include provisioning the replacement revision. Its reported CPU changed from AMD EPYC 9B14 to Intel Xeon at 2.20 GHz. The reference-to-worker scale fell from 0.8846 to 0.7139. The other four worker identities and scales stayed the same. All submissions used the same 24 fixed probes and immutable Milan reference. Their source, input, output and time limit were fixed before collection. [Protocol](protocol.json) · [Worker revisions](evidence/services.json)

The client made 45 identity requests, six calibration requests and 26 native execution requests. Each calibration ran the same 24 probes three times on one pinned CPU. That cost 360 executions at first enrollment and 72 after replacement. The first five sequential calibration requests took 46.61 seconds together. The replacement calibration took 11.45 seconds. Of the 26 execution requests, 25 returned native receipts and one returned HTTP 412 before launching the submission. Two judgments after replacement reused all five cached scales. The measurements cover one sequential client and one forced replacement. They contain no fresh pinned-GCE submission times. The separate fixed-reference accuracy study covers six runtimes. [Accuracy results](../cloud-run-probe-fleets/) · [Client setup](../../fleet-clock.md)

## Reproduce the decisions

From this directory, run the following commands with Python 3. The replay verifies the program and evidence digests and feeds the recorded HTTP exchanges through the SDK.

```sh
python3 -B replay.py
python3 -B -m unittest test_replay
```

The first commissioning attempt supplied a development setting that Aonohako rejected on Cloud Run. It produced zero probe or submission runs. The successful trial used the Cloud Run deployment target, a 256 MiB in-memory work volume, authenticated ingress and one active instance per service. All ten temporary services and eleven revisions across both attempts returned HTTP 404 after deletion. [Initial commissioning and deletion receipts](commissioning-attempt.json) · [Trial bootstrap](bootstrap.py) · [Successful trial and deletion receipts](evidence/services.json)
