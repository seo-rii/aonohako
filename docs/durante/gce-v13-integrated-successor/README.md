# Integrated public controller on the ten-case judging panel

This experiment repeats the completed-CPU successor trial with a public controller that also contains the reviewed change to reading sealed runtime files. The previous experiment used the completed-CPU controller alone. The three role files, 54 request digests, static C++20 submissions, inputs and expected outputs are identical. The private worker still runs the original sealed v13 server and client. The integrated executable runs only on the public controller. [Both source heads, combined tree, build flags and executable digest](protocol.json) · [Earlier controller and its two-boot results](../gce-v13-completed-successor/README.md)

Two new private SMT-disabled AMD Milan guests ran the same 972 ordinary HTTP requests, with all target executions on CPU 1. Each guest served 54 cells in native, baseline and completed-CPU guard arms three times. Per request, replay verifies its registered body, stdout, target exec trace, target CPU and caller elapsed time. Release additionally requires the independently replayed gate on the original two boots. [Immutable registration](https://github.com/seo-rii/aonohako/commit/ce8aa846284db1f495394edbfaebe19b9e6df022) · [Registered hashes](registration.json)

**The integrated controller passed the joint release gate.** On both new boots every corrected successor verdict matched its independent native control (108/108). With the guard off, 12 direct ACs disagreed with native TLEs, six each on the permuted discovery graph and independent holdout. All twelve were confirmed as native TLEs with the guard on. The 76 direct decisions consisted of 58 ACs and 18 WAs. The 32 completed-CPU confirmations returned 20 ACs and 12 TLEs. The seven retained cases and all excluded controls matched the protocol. Across all four boots, both controller builds together reproduced and corrected 24 direct false ACs. [Joint results and per-case costs](results.json) · [Primary responses and CPU 1 traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz)

| Controller and boot | Corrected / native agreement, successor trials | Completed-CPU confirmations | Extra target CPU versus guard off | Extra caller elapsed versus guard off |
| --- | ---: | ---: | ---: | ---: |
| Earlier, primary | 54/54 | 19 | 15.27% | 18.41% |
| Earlier, repeat | 54/54 | 17 | 15.46% | 19.27% |
| Integrated, primary | 54/54 | 17 | 16.00% | 17.32% |
| Integrated, repeat | 54/54 | 15 | 14.56% | 16.33% |

Within each row the arms ran on the same guest and received identical bodies. Target CPU includes the final execution and every first measured attempt. Independent ample native pointer controls on the new guests had median times of 31.805 / 31.597 ms on the ordered layout, 108.748 / 103.905 ms on the permuted layout, and 102.501 / 102.078 ms on the holdout. The virtual estimates stayed near 51.56, 51.56 and 51.30 ms. These costs and timings come from successive guests; the study did not isolate the performance effect of the runtime-file reading change. [Original and integrated gate definitions](protocol.json) · [Instance and disk deletion records](evidence/infrastructure.json)

## Operator settings

The public controller executable must have SHA-256 `8d3700e15144e1e0aafa67c8342498f9535a69ce964babd0233a98b043e9aacf`. Use the original sealed worker image with SHA-256 `5ebf65c242036f85ea8873926aa9e8721fa22cd8d0d3394dd32309e09354a3d2`. The two commands reproduce its worker environment and the integrated public controller environment only after both boot pairs pass. The controller's ten-entry registry enables completed-CPU confirmation for the three exact 96 ms successor cases. The worker registry contains the same ten scopes under schema 1. [Case identities and limits](../gce-v13-completed-successor/cases.json) · [Operator guidance](../../durante-judging.md)

```sh
python3 -B replay_integrated.py --controller-env > controller-env.json
python3 -B replay_integrated.py --worker-env > worker-env.json
```

## Reproduction

Run these commands in this directory in a complete release archive or checkout. The full replay also reconstructs the serialized request body for every new cell.

```sh
python3 -B -m unittest
python3 -B replay_integrated.py --verify
python3 -B prepare_integrated.py /path/to/completed-successor.tar.gz /path/to/integrated/controller /tmp/integrated-successor.tar.gz
python3 -B replay_integrated.py --verify --payload /tmp/integrated-successor.tar.gz
```
