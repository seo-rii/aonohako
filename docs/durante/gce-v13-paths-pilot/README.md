# Opt-in pilot for two shortest-path cases

The ordinary public judge agreed with an independent native run on all **72 correct-solver pairs**. It issued 48 direct Durante accepts. When the upper clock crossed, the ordinary native retry returned 12 timeouts on the smaller graph and 12 accepts on the larger one. The two graph inputs and their deadlines passed the [pre-registered gates](https://github.com/seo-rii/aonohako/commit/686e096cfb65c0de74ec55773d69e655a7e7a375). [Results by solver and route](results.json)

| Exact case | Direct AC | Confirmed native AC | Confirmed native TLE | Independent native |
| --- | ---: | ---: | ---: | --- |
| 20,011 vertices, 40,009 extra edges, maximum weight 15, 22 ms | 24 | 0 | 12 | 24 AC, 12 TLE |
| 26,003 vertices, 312,113 extra edges, maximum weight 511, 116 ms | 24 | 12 | 0 | 36 AC |

Each case used radix, ordered-set, indexed-heap and Δ-stepping solvers plus two blocked implementations. Radix, ordered set, indexed heap and Δ-stepping received direct accepts. Both blocked programs crossed the upper clock on both inputs. The public API used one native retry to decide every crossing. Native controls were unanimous within each solver/case combination over these six repetitions. The frozen gate also rejects direct judgments on mixed native controls; a regression test exercises this condition. [Primary HTTP responses and kernel traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz) · [Gate tests](test_pilot.py)

Two fresh AMD Milan guests ran three repetitions per solver. SMT was disabled and CPU 1 hosted the controller, worker and target. Together the two boots served 192 independent ordinary HTTP calls, including controls. All 12 candidate requests with deliberately incorrect expected output returned direct WA with the actual graph checksum. The experimental 1 ms control produced six native-confirmed TLEs, and the unregistered problem ID took the native path six times. The first attempt of all 30 confirmations crossed during execution. Every observed crossing carried its model, budget, counters and measured target CPU. [Registration](registration.json) · [Platform and deletion receipts](evidence/infrastructure.json)

Instrumentation costs target CPU. For the 36 correct submissions on the smaller graph, total candidate CPU was 2,267.95 ms, including native confirmations, against 468.66 ms for native controls (4.84×). On the larger graph these totals were 5,192.46 ms and 1,363.01 ms (3.81×). Median caller time grew from 119 to 191 ms on the smaller graph and from 142 to 251 ms on the larger one. The operational reason to use the pilot is a deterministic upper clock for covered direct decisions. [Raw times and first-attempt receipts](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz)

## Exported configuration on a third boot

A third fresh, CPU-pinned Milan guest loaded both exported environment JSON maps. Across 16 ordinary requests, radix produced four direct accepts and four direct wrong answers. The blocked solver crossed on both graphs. Native confirmation returned two TLEs at 22 ms and two accepts at 116 ms. Removing the experimental 1 ms entry from the exported registry sent both tight requests exclusively to native execution, where they timed out. The unregistered problem ID also ran exclusively under native judging and was accepted twice. The traces contain 20 target executions. [Third-boot responses and kernel traces](evidence/export-smoke.tar.gz) · [Smoke results](smoke/results.json) · [Guest identity and cleanup](evidence/export-smoke.json)

## Operator configuration

At repository root, run the following commands to verify the study and produce JSON maps of environment variables for the public controller and its sealed worker. Each command independently replays the two-boot evidence and checks the published results. The controller map opts into automatic Durante judging and native timeout confirmation. The worker map uses the registered explicit clock and leaves automatic selection to its controller.

```sh
cd docs/durante/gce-v13-paths-pilot
python3 -B replay_pilot.py --verify
python3 -B smoke_replay.py --verify
python3 -B replay_pilot.py --controller-env > controller-env.json
python3 -B replay_pilot.py --worker-env > worker-env.json
```

Apply each map to its corresponding process in a dedicated deployment with the registered runtime. Send ordinary `/execute` requests with problem ID `shortest-paths-pilot`, language `CPP20`, a statically linked x86-64 executable, the exact inline input including its trailing newline, and the registered CPU limit. The public registry also binds a 60,000 ms wall limit, 768 MiB memory and the upper model. The study used an 8 MiB output limit. Instrumented execution has a separate watchdog of 120 s CPU, 170 s wall and 1,024 MiB. The first-attempt clock charges 0.444139 virtual ns per instruction or REP MOVS/STOS byte. The included runtime fingerprint binds the sealed CPP20 image, Durante v13 and x86-64-v2 dispatch contract. [Inputs, digests, model and runtime](plan.json) · [Ordinary requests](pilot_panel.py)

| Input line | CPU limit |
| --- | ---: |
| `20011 40009 15 728489` | 22 ms |
| `26003 312113 511 905137` | 116 ms |

The public registry keys on problem, language, stdin SHA-256, nominal resource limits and clock model. A new eligible static submission for one of the two registered inputs can receive a direct verdict. The measured agreement covers these six binaries, two inputs and the registered platform. Other deadlines and workloads need their own evidence. The general deployment default remains native. [Scoped judging contract](../../durante-judging.md)

## Reproducing the evidence

The controller was built with Go 1.26.11 for linux/amd64 from commit `243b6755fe0bcb069bfd1410f7eb2b70af25ddaa`. Its SHA-256 is `393cb8797b921c2d9c86a480d970dc80924e687e0ec1887304d4d75598d8b87e`. Build from an unmodified source tree of that commit.

```sh
CGO_ENABLED=0 go build -buildvcs=false -trimpath -tags durante_v13 -o /tmp/paths-pilot-controller ./cmd/server
```

The [four historical solver binaries](../gce-v13-paths-confirm/README.md) and [two solver holdouts](../gce-v13-paths-holdouts/README.md) came from their original registered overlays. To reproduce the current overlay byte for byte, pass both previous overlays and the pinned controller, then verify the exact request bytes against the published digests. The raw replay and operator exports also run directly from the released repository source tree.

```sh
python3 -B prepare_pilot.py /path/to/paths-confirm.tar.gz /path/to/paths-holdouts.tar.gz /tmp/paths-pilot-controller /tmp/paths-pilot.tar.gz
python3 -B -m unittest -v
python3 -B replay_pilot.py --verify --payload /tmp/paths-pilot.tar.gz
```

To reconstruct the third-boot inputs, use the resulting pilot overlay and a fresh output path. The builder regenerates the two environment files directly from the release CLI. [Pre-execution registration](https://github.com/seo-rii/aonohako/commit/cbe08ce0099464f8196353e25ecf888fa70ee145)

```sh
python3 -B smoke_prepare.py /tmp/paths-pilot.tar.gz /tmp/paths-export-smoke.tar.gz --folder /tmp/smoke-registration
python3 -B smoke_replay.py --verify --payload /tmp/paths-export-smoke.tar.gz
```
