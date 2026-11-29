# Three minimum-coin inputs at 120 ms

On two private CPU-pinned Milan guests, the public judge agreed with independent native runs on all 72 new judgments. The twenty-case opt-in configuration adds three CPP20 input/limit bindings for `minimum-coins-pilot` to the previous seventeen. The controller returned 42 ACs and 18 genuine WAs directly. All twelve native confirmations returned AC. [Preregistered protocol](protocol.json) · [Per-solver and per-boot results](results.json)

| Target amount | Residue shortest path | Binary-bundle knapsack | Breadth-first search | Greedy change |
| ---: | --- | --- | --- | --- |
| 9,654 | Direct AC | Direct AC | Direct AC | Direct WA |
| 135,254 | Direct AC | Direct AC | Direct AC | Direct WA |
| 2,672,448 | Direct AC | Confirmed AC after clock crossing | Confirmed AC after measured completion | Direct WA |

Each entry occurred three times on each boot. Every solver received the same expected answer on a given input. The minimum coin counts are 22, 56 and 223. Taking the largest available coin at each step produced 98, 463 and 2,226. The binary-bundle and residue executables and all input bytes are identical to those in the Durante size study. [Inputs and output hashes](cases.json) · [Greedy submission](greedy.cpp) · [Original study](https://github.com/seo-rii/durante/tree/f49b1939c00951547c719c45b1fe3439214f8e57/experiments/contest_size_clock)

## Where the clocks disagree

The 120 ms cutoff was chosen before the HTTP trials. The earlier pooled affine forecast for large binary bundles was **129.142 ms**, above the cutoff. Its prior native medians were **105.388 and 105.602 ms**. In the public judge, nine ample-limit native controls per boot gave median scheduled CPU of **106.426 and 106.614 ms**. On all six enrolled runs the operational v13 clock crossed 120 ms before completion. The controller then ran the same submission natively and accepted it. All eighteen native-only 80 ms controls timed out and all eighteen 119 ms controls accepted the submission. The recorded virtual time for a crossing covers only the executed prefix. [Frozen registration](https://github.com/seo-rii/aonohako/commit/a5ceaf4ac970e7c4026d59664fccb0821de86558) · [Clock prefixes and native samples](results.json)

The large breadth-first solver completed under the virtual budget, with a clock estimate of **117.130 ms** on both boots. Its ample-limit native CPU medians were **24.104 and 24.928 ms**. The operational estimate was 4.86× and 4.70× the corresponding native median. Instrumented execution exceeded 120 ms of scheduled CPU on all six trials, triggering the completed-CPU guard and a fresh native AC. This separates verdict agreement from timing accuracy for a completed observation. [HTTP responses and CPU traces, first boot](evidence/primary.tar.gz) · [Second boot](evidence/repeat.tar.gz)

Of the 12 input/submission pairs, 11 had completed virtual observations in all three repetitions on each boot. **Only 2 of 11** estimates were within ±20% of the ample-limit native CPU median on each boot. Median absolute percentage error was **95.77% and 95.85%**. Each pair contributes one ratio of medians. Nine of the eleven native medians were below 3 ms, where launch and accounting costs are a substantial part of the comparison. The largest binary-bundle run is excluded because only its cutoff prefix was observed. The two pairs within tolerance were small binary bundles and the large residue solver. [Complete estimates and native medians for every pair](results.json)

| 36 nominal requests per arm | Native caller elapsed | Candidate caller elapsed | Caller ratio | Target CPU ratio |
| --- | ---: | ---: | ---: | ---: |
| First boot | 4.366 s | 7.894 s | 1.808× | 5.705× |
| Second boot | 4.400 s | 7.781 s | 1.769× | 5.687× |

Each guest processed 432 ordinary requests across native-only, seventeen-case and twenty-case public configurations. The runner rotated the roles over three repetitions and reversed their order on the second guest. The seventeen existing scope checks and the existing virtual timeout, wrong-answer and nonzero-exit controls kept their expected verdicts and routes. Both guests ran with SMT disabled and CPU 1 reserved for the submission. Both instances and boot disks returned 404 after deletion and the temporary SSH keys were removed. [Registered request hashes](registration.json) · [Compute Engine receipts](evidence/infrastructure.json)

## Export and replay

The public controller SHA-256 is `83ee9092c24a29ac73dc3b934e6bffd52e79a82a5e1153f833505ed6b7569437`. The sealed v13 worker image is `sha256:5ebf65c242036f85ea8873926aa9e8721fa22cd8d0d3394dd32309e09354a3d2`. The exported public and private role SHA-256 values are `d4d23ca4734ab88a5ab16541990aa37cefeef845f79ca92dba12590bc38bc48b` and `7970333567cc450dd4261e6c7efd5a69af8ce1afba73bd654101e3f2a5046eb8`. Enrollment applies to these inputs at 120 ms with the registered worker, options and model binding. Ordinary deployments default to native judging. [Operator guide](../../durante-judging.md)

Run these commands in this directory. Each role exporter verifies both boots and the registration before printing its settings.

```sh
python3 -B -m unittest test_coins120
python3 -B replay_coins120.py --verify
python3 -B replay_coins120.py --controller-env > controller-env.json
python3 -B replay_coins120.py --worker-env > worker-env.json
```

To check the submitted executables and serialized request bodies, rebuild from the registered #230 and Durante #161 archives with Debian g++ 12.2.0 and a fresh destination.

```sh
python3 -B prepare_coins120.py /path/to/paths39.tar.gz /path/to/size.tar.gz /tmp/coins120.tar.gz
python3 -B replay_coins120.py --verify --payload /tmp/coins120.tar.gz
```
