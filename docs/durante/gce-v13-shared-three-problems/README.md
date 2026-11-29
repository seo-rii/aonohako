# One upper clock for shortest paths, edit distance and minimum coins

This study places seven existing input/deadline combinations behind one public controller and one sealed v13 worker. It uses the graph clock, priced at 0.444139 ns per instruction or requested REP byte. The control plane matches the problem ID, C++20 language, stdin digest, 60 s wall limit, 768 MiB memory limit and nominal CPU deadline. A measured clock crossing invokes ordinary native judging for the final verdict. [Exact registry inputs and binaries](plan.json) · [Release conditions](protocol.json)

Across two fresh boots, the public endpoint returned **96 direct ACs, 42 direct WAs and 156 native confirmations** on 294 registered request pairs. All 138 direct verdicts matched every native control in their respective cell. All 66 excluded pairs received ordinary native ACs in both arms. [Public responses, costs and per-solver outcomes](results.json)

At 14 ms on the smaller coin input, the accumulator implementation received five ACs and one TLE on the six independent native controls. All six candidate calls crossed the upper clock and ran under native confirmation. Two pairs differed on the repeat boot, once in each direction. Every other candidate verdict agreed with its paired control. The residue solver received a direct AC and the wrong-output version received a direct WA on all coin trials. At 48 ms the coin-first implementation switched from a direct verdict under the coin clock to native confirmation under the shared price. [Previous coin clock](../gce-v13-coin-pilot/README.md) · [Registered prior-work calculation](plan.json)

| Registered case | Deadline | Direct AC | Direct WA | Confirmed AC | Confirmed TLE |
| --- | ---: | ---: | ---: | ---: | ---: |
| Shortest paths, 20,011 vertices | 22 ms | 24 | 6 | 0 | 12 |
| Shortest paths, 26,003 vertices | 116 ms | 24 | 6 | 12 | 0 |
| Edit distance | 21 ms | 12 | 6 | 18 | 6 |
| Edit distance | 33 ms | 12 | 6 | 24 | 0 |
| Edit distance | 66 ms | 12 | 6 | 24 | 0 |
| Minimum coins, target 2,130,071 | 14 ms | 6 | 6 | 11 | 19 |
| Minimum coins, target 3,610,093 | 48 ms | 6 | 6 | 18 | 12 |

For the 147 eligible pairs per boot, the shared configuration used **4.23× and 4.21× native target CPU**, including every first measured execution and final native retry. Summed caller latency was **1.95× and 1.93×** native. The ratios below use the separately timed native requests for the same problem and boot. [Primary HTTP receipts and exec traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz) · [VM and disk deletion receipts](evidence/infrastructure.json)

| Problem | Target CPU ratio, primary / repeat | Caller latency ratio, primary / repeat |
| --- | ---: | ---: |
| Shortest paths | 4.20× / 4.14× | 1.93× / 1.93× |
| Edit distance | 4.47× / 4.49× | 1.91× / 1.87× |
| Minimum coins | 4.02× / 4.03× | 2.04× / 2.01× |

## Operator settings

Run these commands from this directory. Load the first JSON object's variables into the public controller and the second object's variables into its private sealed worker. Both settings use the same model binding. Use the exact `problem_ids`, `inputs[key].stdin`, `expected_stdout` and `limits_ms` in the plan for each registered request. Both role exports require all seven cases and all routing controls to qualify. [Service configuration](../../durante-judging.md)

```sh
python3 -B replay_three.py --controller-env > controller-env.json
python3 -B replay_three.py --worker-env > worker-env.json
```

## Reproduction

The registration fixed all eighteen original C++20 executables, the order and body digest of every ordinary HTTP cell, both role settings and the joint release criteria before either VM ran. Each SMT-disabled Milan guest uses CPU 1 for the public controller, sealed worker and targets. The repeat boot reverses the cell and arm order. Each registered case receives six correct programs and a wrong-output case. Six wrong-ID controls exercise all ordered pairs of problem IDs, three use an unknown ID, and two use excluded coin deadlines. Each arm receives every cell three times per boot. [Registration commit](https://github.com/seo-rii/aonohako/commit/827587a5ec4186dae1092b3d8847f67f68ec307a) · [Registered file and request hashes](registration.json)

From this directory in a complete source checkout or archive, run the following. The optional payload argument also verifies the exact serialized HTTP body for every scheduled cell. The optional preparation step requires the registered parent overlays from the graph/edit and coin studies.

```sh
python3 -B -m unittest
python3 -B replay_three.py --verify
python3 -B prepare_three.py /path/to/graph-edit.tar.gz /path/to/coin-pilot.tar.gz /tmp/shared-three.tar.gz
python3 -B replay_three.py --verify --payload /tmp/shared-three.tar.gz
```

A [retrospective rejudge analysis](rejudge/README.md) accounts for the target CPU spent on repeated, byte-identical requests after an earlier verified upper-clock crossing.
