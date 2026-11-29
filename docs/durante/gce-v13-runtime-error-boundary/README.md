# Nonzero contestant exits at a native deadline

The pre-fix automatic judge returned a runtime error (RE) on 11 submissions that independently timed out under the 96 ms native limit. The corrected controller matched all 36 paired native outcomes. Both guarded controllers used the fourteen previously qualified case registrations and the same released v13 worker. Only the admitting controller changed. [Protocol](protocol.json) · [Public trials and costs](results.json)

The two submitted C++20 programs compute the original successor answers using pointer stepping or precomputed block jumps. Each returns exit code 1 after printing every answer. The test preserves the golden outputs and changes only the final return of each existing reference submission. At a generous 1,000 ms, all three services returned RE with the complete correct output in every trial. The enrolled 96 ms cases can instead time out before the program returns. [Build and input identities](prepare.py) · [Frozen registration](registration.json)

| Two fresh Milan boots, 96 ms | Pre-fix | Corrected |
| --- | ---: | ---: |
| Final judgments matching the paired native execution | 25/36 | 36/36 |
| Direct RE | 36 | 18 |
| Fresh native run returning RE | 0 | 7 |
| Fresh native run returning TLE | 0 | 11 |

Both boots held target processes on CPU 1 with SMT off. Three repetitions of the two programs on three inputs gave six independent native observations per program and input. Block jumps finished with RE on all three inputs and every guarded attempt stayed direct. Pointer stepping took the native RE path on the ordered input in all six trials. On the relabelled input all six native controls timed out, while every old-controller execution reported direct RE. Five native executions on the held-out input timed out and one returned RE. The corrected controller sent all six to native confirmation, and each paired outcome matched. The measured pointer exits consumed 108.49–196.33 ms of scheduled CPU before confirmation. [Primary responses and launch traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz)

Across the eighteen enrolled nonzero requests per boot, the corrected route consumed 1.30 times the target CPU of the pre-fix service, or 3.69–3.70 times ordinary native CPU. The corresponding elapsed-time ratios to the pre-fix service were 1.27 and 1.28. The corrected service adds one native attempt only when the enrolled normal nonzero exit consumed more scheduled CPU than nominal. All fourteen fast AC checks, a wrong-answer check and both existing confirmation controls retained their expected routes. The entire two-boot panel covers 522 HTTP submissions. [Per-boot totals](results.json)

## Operator configuration

The corrected public controller SHA-256 is `83ee9092c24a29ac73dc3b934e6bffd52e79a82a5e1153f833505ed6b7569437`. The pre-fix controller was `8d3700e15144e1e0aafa67c8342498f9535a69ce964babd0233a98b043e9aacf`. Both measured services installed the public controller role `4306edef160f710a718bd0360efcabd2c159923c432ba8f39b102672c5c21849` and sealed worker role `637c8856692259a11b228acaaa9ab6294528719c1d12487c3a7c01840f7887d9`. Operators can reproduce the fourteen-case settings with the existing exporter. The change applies to automatic scopes carrying `confirm_completed_cpu`; ordinary deployments default to native judging. A version-3 receipt records the measured contestant exit code and CPU, while the public verdict, output and CPU fields describe the native run. [Role exporter](../gce-v13-connectivity-64ms/README.md) · [Operator guide](../../durante-judging.md)

## Reproducibility

The successful registration followed two setup attempts that stopped before their first request. The original harness selected an enrolled confirmation-enabled role for the native control, which disables automatic confirmation. Startup validation caught this inconsistency. The revised harness preserves the earlier native-only role and puts the same fourteen enrolled entries on both measured controllers. The target binaries, scheduling, threshold and success conditions remained the same. All four temporary VMs and disks returned HTTP 404, and their SSH keys were removed. [Preflight and cleanup](evidence/preflight.json) · [Successful guests](evidence/infrastructure.json)

From this directory, run the following commands to replay the recorded evidence.

```sh
python3 -B -m unittest -v test_replay
python3 -B replay.py --verify
```

To reconstruct the input archive, build the Go 1.26.11 corrected controller at the registered implementation commit using the v13 tags, and supply the prior fourteen-case payload. The preparation compiles the two submitted static programs with Debian g++ 12.2.0.

```sh
CGO_ENABLED=0 go build -trimpath -buildvcs=false -tags durante_v13 -o /tmp/nonzero-controller ../../../cmd/server
python3 -B prepare.py /path/to/connectivity-64ms.tar.gz /tmp/nonzero-controller /tmp/nonzero-panel.tar.gz
python3 -B replay.py --verify --payload /tmp/nonzero-panel.tar.gz
```
