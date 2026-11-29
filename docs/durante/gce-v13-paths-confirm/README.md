# Public native confirmation with two candidate graph clocks

At 39 ms, six ordinary public requests for ordered-set Dijkstra received a direct Durante AC with the original graph upper price. All six paired native controls timed out. With the corrected upper price, the same six requests each triggered a native confirmation inside the controller. Five returned native TLE and one returned native AC. The correction eliminated all six incorrect **direct** accepts at this cutoff. One independently executed native confirmation still disagreed with its native control. [Registered protocol](https://github.com/seo-rii/aonohako/commit/939b1bdf062bbbbad01b3e7d312e0fc8455e8ec9) · [Public verdicts, origins and stdout](results.json)

| Graph, solver and deadline | Native control | Original upper clock with confirmation | Corrected upper clock with confirmation |
| --- | --- | --- | --- |
| 18,017 vertices, block2048, 25 ms | 5 AC, 1 TLE | 5 native AC, 1 native TLE | 5 native AC, 1 native TLE |
| 28,517 vertices, ordered set, 39 ms | 6 TLE | 6 direct AC | 1 native AC, 5 native TLE |
| 24,223 vertices, radix heap, 61 ms | 6 AC | 6 direct AC | 6 direct AC |
| 24,223 vertices, block8, 13 ms | 6 TLE | 6 native TLE | 6 native TLE |

Every row combines three repetitions on each of two new Milan guests. At 25 ms, the old-price and control verdict totals matched but two paired requests differed. The corrected-price confirmations agreed with all six controls there. Across all four cells, the original upper price agreed with 16 of 24 independent controls and the corrected price with 23 of 24. On each boot the old price issued six direct decisions and six confirmations. The corrected price issued three direct decisions and nine confirmations. [Primary raw HTTP and kernel traces](evidence/primary.tar.gz) · [Repeat raw HTTP and kernel traces](evidence/repeat.tar.gz)

All cells were selected retrospectively. The 25 and 39 ms errors came from an earlier live boundary panel. The earlier margin panel's primary boot provided the stable AC and TLE comparison cells on the 24,223-vertex graph. The public controller, guests and ordinary requests in this experiment supply fresh observations on these four cells. Qualification remains limited to these selected calls. [Earlier cutoff evidence](../gce-v13-paths-cutoffs/README.md) · [Margin study](../gce-v13-paths-margin/README.md)

## Execution and authority

Each arm exposed its own public controller backed by its own sealed v13 worker. All three controllers used the same Go binary. The two candidate arms enabled the ordinary timeout-confirmation feature. They installed the corresponding **upper** price as the actual clock, 26018000/78088377 or 444139/1000000 ns per work unit. The two exact model bindings and contestants' ELF hashes are in the registered plan. The native control had automatic judging switched off. Each arm received an identical ordinary request body. It contained the executable, input, expected stdout and nominal limits. [Controller revision](https://github.com/seo-rii/aonohako/commit/5f97d78c5615f5c96930135d7b5ca43eea87b031) · [Clock bindings](plan.json)

The panel sent **72 public HTTP requests** and recorded **102 target executions**. The CPU1 kernel trace identified one native attempt in each control, one measured attempt for each direct verdict, and a measured attempt followed by a separately identified native attempt for each confirmation. The returned receipt and output came from the final judging attempt. After confirmation, the public API returns only the final receipt. The first attempt’s termination phase and target CPU are unavailable in that receipt. Both VM instances, boot disks and temporary SSH keys were deleted after collection. [Registration](registration.json) · [Cloud receipts](evidence/infrastructure.json)

## Reproduction

Use the registered Go toolchain (Go 1.26.11, linux/amd64) in a clean checkout of controller commit `5f97d78c5615f5c96930135d7b5ca43eea87b031` to rebuild the exact public server.

```sh
CGO_ENABLED=0 go build -buildvcs=false -trimpath -tags durante_v13 -o /tmp/paths-confirm-controller ./cmd/server
```

From this study directory, use the original margin overlay and a new output path. The replay with the overlay reconstructs every serialized ordinary HTTP body and checks the sealed runtime receipts, final verdicts and stdout. The native CPU and wall watchdogs for measured execution were 120 and 170 seconds.

```sh
python3 -B prepare_confirm.py /path/to/margin-overlay.tar.gz /tmp/paths-confirm-controller /tmp/paths-confirm.tar.gz
python3 -B -m unittest -v
python3 -B replay_confirm.py --verify --payload /tmp/paths-confirm.tar.gz
```
