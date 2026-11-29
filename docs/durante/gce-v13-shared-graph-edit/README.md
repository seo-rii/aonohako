# One upper clock for shortest paths and edit distance

One ordinary v13 endpoint graded both problems with the released graph clock, priced at 0.444139 ns per instruction or requested REP byte. The two CPU-pinned Milan guests served 444 HTTP requests in 222 independently timed pairs. All candidate verdicts agreed with the paired native controls. Of 180 correct-solver pairs, 84 received direct Durante accepts and 96 triggered native confirmation. All 30 wrong-output controls received direct WA. Changing the problem ID on an otherwise registered request sent all 12 controls directly to the native judge. [Paired outcomes and costs](results.json) · [Frozen protocol](protocol.json)

| Problem and nominal CPU limit | Correct pairs | Direct AC | Confirmed AC | Confirmed TLE | Direct WA controls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Shortest paths, 22 ms | 36 | 24 | 0 | 12 | 6 |
| Shortest paths, 116 ms | 36 | 24 | 12 | 0 | 6 |
| Edit distance, 21 ms | 36 | 12 | 18 | 6 | 6 |
| Edit distance, 33 ms | 36 | 12 | 24 | 0 | 6 |
| Edit distance, 66 ms | 36 | 12 | 24 | 0 | 6 |

The edit input was a previously unseen pair of strings of lengths 2,879 and 4,093 with Levenshtein distance 3,090. The fixed-word Myers and multiprecision bit-vector programs finished inside the shared clock at all three deadlines. The four dynamic-programming submissions triggered native confirmation. At 21 ms full-table DP received TLE in all six confirmations, and one-row, two-row and antidiagonal DP received AC. Each solver's six independent native controls at each deadline were unanimous. The two bit-vector implementations illustrate how implementation choice changes the measured work on identical strings. [Submissions, exact input and resource identity](plan.json) · [Fixed-word implementation](block_myers.cpp) · [Row-DP oracle tests](test_block_myers.py)

For registered edit requests, including the wrong-output controls, the candidate consumed **4.48× and 4.51×** native target CPU on the two boots. Its caller latency was **1.88× and 1.90×** ordinary native latency. For registered graph requests those factors were **4.18× and 4.18×** for target CPU and **1.93× and 1.91×** for latency. These ratios divide summed costs within each boot. The candidate CPU includes the first measured execution and every native retry. All 96 verified upper-clock crossings occurred during execution. The experiment covers twelve static C++20 submissions, two graph inputs, one edit input and the five deadlines above. [Primary HTTP receipts and CPU 1 traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz) · [Instance and disk cleanup](evidence/infrastructure.json)

## Operator settings

Run the two commands from this directory in a complete source checkout or release archive. Load each JSON object as environment variables for its named service. Both outputs reproduce the exact bytes installed on the guests. Export requires the joint gate to pass for all five cases. The nominal wall limit is 60 s and memory is 768 MiB. The separate measured-execution envelope is 120 s target CPU, 170 s wall, and 1,024 MiB. The updated public controller enables automatic judging and native confirmation. Its private sealed v13 worker accepts forwarded judgments with automatic selection off. [Judging configuration](../../durante-judging.md) · [Original graph pilot](../gce-v13-paths-pilot/README.md)

```sh
python3 -B replay_shared.py --controller-env > controller-env.json
python3 -B replay_shared.py --worker-env > worker-env.json
```

Use the exact `stdin` bytes and `expected_stdout` in the plan under the matching `problem_ids` entry. For example, to write the registered edit input, including both trailing line separators, run the following from this directory.

```sh
python3 -c 'import json, sys; sys.stdout.buffer.write(json.load(open("plan.json"))["inputs"]["2879"]["stdin"].encode())' > edit.in
```

## Reproduction

The [registration commit](https://github.com/seo-rii/aonohako/commit/8118cf7c356311af30da341587615694735e0c0a) fixed the seeds, submissions, graph price and bindings, deadlines, request order and both role configurations before collection. The three new deadlines scale the historical 15, 24 and 48 ms edit limits by the change in table area. Their values depend only on the registered lengths. Each guest ran the controller, sealed worker and submissions on CPU 1 of a fresh SMT-disabled AMD Milan VM.

```sh
python3 -B -m unittest
python3 -B replay_shared.py --verify
python3 -B prepare_shared.py /path/to/paths-pilot.tar.gz /tmp/shared-graph-edit.tar.gz
python3 -B replay_shared.py --verify --payload /tmp/shared-graph-edit.tar.gz
```

The optional rebuild uses Debian g++ 12.2 and the graph pilot's registered overlay. It checks the five historical edit binaries byte for byte and checks all six edit programs against an independent oracle. Replaying with the payload reconstructs the full serialized HTTP body for every scheduled cell and verifies both exported environment files against the registered archive.
