# Minimum-coin judgments at 27 and 48 ms

All 48 enrolled judgments matched their paired native-only and twenty-binding baseline verdicts on two private, CPU-pinned Milan boots. The opt-in export adds two deadlines on one exact CPP20 input to the [twenty existing bindings](../gce-v13-coins-size120/README.md). Ordinary deployments continue to use native judging by default. [Preregistered criteria](protocol.json) · [Replayed judgments](results.json)

| Submission | 27 ms | 48 ms | Ample native CPU on each boot |
| --- | --- | --- | --- |
| Binary bundles | Confirmed TLE after virtual cutoff | Confirmed AC after virtual cutoff | 34.402 / 34.562 ms |
| Residue shortest paths | Confirmed AC after measured completion | Direct AC | 1.287 / 1.328 ms |
| Breadth-first frontier | Confirmed AC after measured completion | Direct AC | 3.325 / 3.453 ms |
| Greedy change | Confirmed WA after measured completion | Direct WA | 1.219 / 1.181 ms |

Every entry occurred six times, three times per boot. Independent native and baseline runs agreed across all 96 comparisons. All four solvers received the true minimum of 204 coins. The original greedy solver printed `-1`. The ample column gives the median of three native-only judgments per boot at 1000 ms. [Input bytes and oracle](cases.json) · [Primary HTTP responses and launch trace](evidence/primary.tar.gz) · [Repeat HTTP responses and launch trace](evidence/repeat.tar.gz)

## Timing and cost

The input was chosen because two prior binary-bundle forecasts put it on opposite sides of 27 ms. Work alone predicted 18.837 ms and work plus the historical loop site's execution count predicted 33.950 ms. The latter was 1.3% and 1.8% below the two public native medians. The unchanged operational v13 clock crossed **both** deadlines in all bundle trials. A fresh native execution supplied each final verdict. Its 48 ms cutoff prefixes cannot measure the virtual time for a completed run. [Standalone timing study](https://github.com/seo-rii/durante/pull/166) · [Public complete-observation measurements](../gce-v13-coin-loop-observe/README.md)

The controller returned 12 ACs and 6 genuine WAs directly and used 30 native confirmations. At 27 ms, measured completion also triggered native confirmation for the three faster submissions. Across the 24 enrolled requests on each boot, candidate caller time totaled 5.388 and 5.457 seconds. Native-only requests took 2.734 and 2.810 seconds, giving ratios of **1.971× and 1.942×**. The registered 26 and 49 ms controls and an extra newline at 48 ms all used native judging. Four previously enrolled bindings retained their expected routes and verdicts. Each boot served 171 ordinary requests. Independent downloads matched the guest artifact digest, and both instances and boot disks returned 404 after deletion. [Request digests](registration.json) · [Infrastructure and cleanup receipts](evidence/infrastructure.json)

## Scope and replay

The added bindings use the exact input SHA-256 `839cebf1f5e5e34993eadadb8bb527ba292f4add66d996d8ce78da5310980807`, problem `minimum-coins-pilot`, CPP20 and limits of 27 and 48 ms. Both bindings preserve the prior runtime, options and model identities and enable completed-CPU confirmation on the controller. Replaying the evidence emits controller-role SHA-256 `acdb62bd24b38a74207a843c23d40619dae9add9c6cf183e3941df4513e27604` and worker-role SHA-256 `30a9991c072f754b2c44429464ce33a7de721c9829b9273ab38c9257ff964aea`. Each exporter verifies both boots before writing its role. [Operator guide](../../durante-judging.md)

Run the commands in this directory.

```sh
python3 -B -m unittest test_boundary
python3 -B replay_boundary.py --verify
python3 -B replay_boundary.py --controller-env > controller-env.json
python3 -B replay_boundary.py --worker-env > worker-env.json
```

To verify the original static executables and serialized HTTP request bodies, rebuild from the registered Aonohako #231 and Durante #166 payloads at a fresh destination.

```sh
python3 -B prepare_boundary.py /path/to/coins120.tar.gz /path/to/loops.tar.gz /tmp/coin-boundary.tar.gz
python3 -B replay_boundary.py --verify --payload /tmp/coin-boundary.tar.gz
```
