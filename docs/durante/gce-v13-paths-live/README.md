# Shortest-paths judging on two held-out graphs

On each of two fresh GCE Milan boots, the public v13 clock directly accepted 36 submissions, stopped 24 in flight and sent 36 to an independent native rerun. Every direct decision and fallback verdict agreed with its paired native control at the registered deadlines. Together, the work clock and its conditional native reruns used **6.05× the native control CPU** on each boot. The separate ample runs identified 25 ms as a possible false-timeout deadline for one submission, immediately above its 23 ms test. [Protocol](protocol.json) · [Results](results.json)

| Solver, per boot | Direct AC | In-flight TLE | Native fallback |
| --- | ---: | ---: | ---: |
| Block-minimum Dijkstra, width 8 | 0 | 12 | 12 |
| Block-minimum Dijkstra, width 2048 | 3 | 12 | 9 |
| Ordered-set Dijkstra | 15 | 0 | 9 |
| Radix-heap Dijkstra, held out of training | 18 | 0 | 6 |

The panel used the 12 correct variants of the earlier shortest-paths experiment. For each variant on the same 22,000-vertex graph, its three successful native CPU samples and two completed work counts gave six possible ns/W ratios. The smallest and largest of all 72 combinations were 0.09670 and 0.33319 ns/W. The lower price stopped running submissions. A completed run received a direct AC only when the upper price also fit the deadline and stdout matched. Each remaining request triggered a fresh native execution. Judging from the lower price alone would have produced 15 false accepts per boot. [Training receipts](../gce-shortest-paths-boundary/README.md) · [Registered bindings and inputs](plan.json)

The new graphs contained 18,017 vertices and 90,011 extra edges with weights up to 7, and 28,517 vertices and 300,101 extra edges with weights up to 1023. Both had a directed cycle and a new generator seed. The first had 9, 23, 45 and 90 ms deadlines. The second had 15, 36, 72 and 143 ms deadlines. They came from four fixed multiples of the historical block8 native median per vertex. Three solver ELFs matched the calibration binaries byte for byte. The fourth used monotone integer radix buckets. An independent queue-relaxation oracle supplied the exact distance sum for each graph. [Pre-registration commit](https://github.com/seo-rii/aonohako/commit/d446d7de1dcedf47c1ee644a7dee5db404320b4e)

Both boots passed all 32 registered bounded cells in triplicate. Twenty cells issued direct decisions and twelve deferred in all three repetitions. The native controls and routes were stable within each triplicate. Each boot sent 276 HTTP requests including 24 ample trials at 3,000 ms. The CPU ratio excludes ample trials and includes actual fallback CPU only when the router requested it. The clock's outer limits allowed 120 s CPU and 170 s wall time. CPU1 affinity and the executing process for every request were checked from kernel traces. Both guests, their boot disks and their temporary SSH keys were removed. [Primary receipts](evidence/primary.tar.gz) · [Repeat receipts](evidence/repeat.tar.gz) · [Infrastructure receipts](evidence/infrastructure.json)

## Untested deadlines near the boundary

For the smaller graph, all six ample native samples of block2048 finished in 23.2–24.4 ms, while the lower price put complete work above 25 ms. The primary triplicate implied false TLEs at 24–25 ms and the repeat triplicate at 25 ms. On the larger graph, ordered-set Dijkstra's repeat triplicate implied a false AC at 39 ms. These are offline intervals derived from ample observations. No bounded request used 25 or 39 ms. Qualification covers only the registered grid. Native CPU remains the deployment default. [Per-sample CPU, work and intervals](results.json)

## Reproduction

Run from this directory with Debian 12 g++ 12.2.0 and matching static libraries. Use a new path for the reconstructed payload.

```sh
python3 -B prepare.py /tmp/paths-live-overlay.tar.gz
python3 -B -m unittest -v
python3 -B replay.py --verify --payload /tmp/paths-live-overlay.tar.gz
```

The replay checks the historical price population, both fresh guests, the frozen runtime, input and stdout identities, and actual native, clock and fallback receipts. With the overlay it also reconstructs the serialized HTTP request digest for every arm. [Registration](registration.json)
