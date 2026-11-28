# An HTTP cutoff for two loop orders in unlimited minimum coins

At twice the trusted solver's native time, the public judge returned **10 CPU timeouts in 10 bounded requests** for the second solver. The original basic v13 shadow also reported 10 timeouts. Scaling those same completed shadow estimates to the trusted solver predicted **10 accepts**.

| Independent guest | Trusted native median | Submitted CPU limit | Candidate native at ample limit | Basic v13 estimate at cutoff | Reference-adjusted estimate at cutoff |
|---|---:|---:|---:|---:|---:|
| Primary | 14.264 ms | 29 ms | 36.906–37.481 ms | 50.810 ms | 24.830 ms |
| Repeat | 13.509 ms | 28 ms | 36.320–36.536 ms | 50.810 ms | 23.515 ms |

Both static C++ solvers return 8,637 for target 2,097,169 with unlimited denominations 1, 3, 9, 27, 81 and 243. One traverses denominations first and the other traverses amounts first. The input and both ELF hashes come from the longest instance in [Durante's coin-scale measurement](https://github.com/seo-rii/durante/pull/142). The basic clock assigns about 1.74 times the reference work to the second loop order. Its median native time at an ample limit was 2.60 and 2.69 times the trusted median on the two guests, respectively. A single reference scale preserves the 1.74 work ratio.

## Collection and replay

[Registration](https://github.com/seo-rii/aonohako/commit/1c1ec83409d5d725510e1685985ef2e9e9d6e6d5) fixed the input, solver hashes, request order, 2× limit, calibration and decision criterion before collection. Each guest processed 5 initial reference requests, 5 ample and 5 bounded candidate requests, and 3 final reference controls. All 26 ample requests completed with the expected answer. Each bounded public response identifies native CPU enforcement as its verdict source. The completed shadow in the same response supplies the candidate work estimate. Its original diagnostic verdict and the offline reference-scaled verdict appear separately in [results.json](results.json). The ample native times come from separate executions.

The [paired-reference collector](../gce-v13-paired-reference/) provided the unchanged localhost controller, worker image, request builder and pinned guest bootstrap. A separate 1.4 MiB overlay supplied the coin ELFs and protocol. The two independent private GCE n2d-standard-4 guests used AMD Milan, CPU 1, one thread per core and a one-CPU effective cpuset. Kernel traces confirm both native and instrumented executions stayed on CPU 1. The CPU recorded zero steal ticks during each panel. The [teardown records](evidence/infrastructure.json) identify the two removed VMs, boot disks and temporary keys.

Run from this directory with Python 3.11 or later:

```sh
python3 -B -m unittest -v test_replay
python3 -B replay.py --verify
```

The archived receipts and traces suffice to replay the verdicts. With the original paired-reference and Durante coin-scale archives, rebuild the overlay and verify the SHA-256 of each complete HTTP request, including its submitted ELF:

```sh
python3 -B prepare.py /path/to/paired-reference.tar.gz /path/to/coin-scale.tar.gz /tmp/coin-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/coin-overlay.tar.gz
```

The two solvers and cutoff deliberately test a previously observed timing separation. These ten bounded verdicts establish the behavior for the registered case. They cannot estimate false-accept frequency across contest submissions.
