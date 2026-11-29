# Three shortest-path inputs at 39 ms

The seventeen-case opt-in configuration passed on two private Compute Engine AMD Milan guests. It adds three CPP20 inputs for `shortest-paths-pilot` to the fourteen cases tested with the corrected public controller. All 72 new candidate judgments agreed with their paired native verdicts. Across both boots, the controller returned 30 ACs and 12 WAs directly. Native confirmation returned another 18 ACs, 6 WAs and 6 TLEs. [Frozen registration](https://github.com/seo-rii/aonohako/commit/3990c29d697643dbdff83571779bd976b467315b) · [Results by solver, route and boot](results.json)

| Input | Radix heap | Block scan, 8 vertices | Indexed heap | Unweighted BFS submission |
| --- | --- | --- | --- | --- |
| 853 vertices | Direct AC | Direct AC | Direct AC | Direct WA |
| 4,993 vertices | Direct AC | Native-confirmed AC | Direct AC | Direct WA |
| 24,007 vertices | Native-confirmed AC | Native-confirmed TLE | Native-confirmed AC | Native-confirmed WA |

Each table entry occurred three times per boot with the same outcome. The input seed, edge density and weight distribution were fixed. Each submitted program received the original weighted-distance checksum as its expected output. The incorrect BFS program minimizes the number of edges and prints a different checksum on every graph. The size study and the public judge used byte-identical radix and block-scan executables. The indexed heap came from the previous public-judge panel. [Input and answer hashes](cases.json) · [Incorrect submission](hop_count.cpp) · [Original size study](https://github.com/seo-rii/durante/commit/0d263649627780586ff4c5172cd1b592fc34e3bb)

The largest block scan was selected because the preceding study's frozen affine estimate was 33.998 ms, below the 39 ms cutoff, while its native whole-launch medians were 54.860 and 52.669 ms. In the public judge's 1,000 ms native-only controls, the median scheduled CPU for this program was 53.728 ms on the first boot and 55.772 ms on the second (nine observations each). At 39 ms the operational v13 clock crossed its budget in all six candidate executions. Each version-1 receipt was followed by a fresh native execution that timed out. The two measurements use different clocks and the selection was made before the public requests. The study kept the operational coefficients at 444,139/1,000,000 throughout. [Protocol](protocol.json) · [Per-arm native CPU and budgets](results.json)

## Execution cost and controls

| 36 new requests at 39 ms per arm | Native caller elapsed | Candidate caller elapsed | Ratio |
| --- | ---: | ---: | ---: |
| First boot | 4.096 s | 7.523 s | 1.837× |
| Second boot | 4.246 s | 7.602 s | 1.790× |

These are sums of elapsed time for the public caller. The candidate launched 36 measured attempts and 15 native confirmations per boot. Twelve confirmations per boot followed completed measurements that used more scheduled CPU than nominal (version 2). The other three followed the virtual budget crossing (version 1). At 40 ms the same largest block-scan input used native-only routing on every arm. All twelve input/solver combinations at 1,000 ms also used native-only routing. The fourteen previous fast ACs and the existing genuine WA, virtual timeout, nonzero-exit confirmation (version 3) and direct RE controls kept their expected routes. [Primary HTTP responses and CPU 1 traces](evidence/primary.tar.gz) · [Second boot](evidence/repeat.tar.gz)

Three public services ran the same corrected controller executable and sealed v13 worker. The independent native service disabled automatic enrollment. The existing enrolled service retained fourteen scopes, and the candidate added three exact input/limit bindings. The runner rotated the arm order across three repetitions and reversed the schedule on the second boot. Each guest used CPU 1 for the submitted program with SMT off. Replay checks request hashes, output, first and final receipts, target CPU, execution traces, loaded package and distinct boot identities for all 774 requests. Both VMs, disks and temporary keys were removed. [Controller and runtime identities](registration.json) · [Infrastructure and cleanup](evidence/infrastructure.json)

## Use the registered roles

The public controller SHA-256 is `83ee9092c24a29ac73dc3b934e6bffd52e79a82a5e1153f833505ed6b7569437`. The worker image is `sha256:5ebf65c242036f85ea8873926aa9e8721fa22cd8d0d3394dd32309e09354a3d2`. The public role SHA-256 is `5c2040b2480efa42ca36082a8b4f1a676add6634976635add66fffc33d39d299` and the private worker role is `b1adef2391ed0487efc2f0e06ed62729201cbad435db4dfd12ac5dd21df07294`. The new public entries enable completed-CPU confirmation. Both roles use the prior model binding `work-clock-v1:sha256:b5692be21f3b1b52d0b8c5a7a8e9f8b262c2d2e7c3ad9220b499ad396fcc9d75`. Ordinary deployments default to native judging. [Operator guide](../../durante-judging.md)

Run the exporter from this directory. It verifies both archived panels and the qualification gate before printing the requested role.

```sh
python3 -B -m unittest test_size
python3 -B replay_size.py --verify
python3 -B replay_size.py --controller-env > controller-env.json
python3 -B replay_size.py --worker-env > worker-env.json
```

For a full package and serialized-request check, supply the registered #229 and Durante size-study input archives and a fresh destination. The preparation compiles the incorrect C++20 submission with Debian g++ 12.2.0, checks both source archives and recreates the frozen payload.

```sh
python3 -B prepare_size.py /path/to/runtime-error-boundary.tar.gz /path/to/size.tar.gz /tmp/paths39.tar.gz
python3 -B replay_size.py --verify --payload /tmp/paths39.tar.gz
```
