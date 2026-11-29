# Frozen shortest-path bounds on two unseen submissions

The corrected graph clock directly judged **174 of 372 bounded trials (46.8%)** on two previously unseen submissions. All 174 direct verdicts agreed with an independent native control. The client requested native confirmation for the other 198 trials. Eight of those confirmations disagreed with their paired native controls. Each submission met the frozen live criterion on both Milan guests. [Results by solver, graph and boot](results.json)

| Submission | Direct AC / TLE per boot | Coverage per boot | Direct errors, primary / repeat | Native confirmation disagreements, primary / repeat | Charged target CPU / native, primary / repeat |
| --- | ---: | ---: | ---: | ---: | ---: |
| Indexed four-way heap | 30 / 12 | 42/93 (45.2%) | 0 / 0 | 2/51 / 4/51 | 5.67× / 5.70× |
| Sequential Δ-stepping | 36 / 9 | 45/93 (48.4%) | 0 / 0 | 2/48 / 0/48 | 5.92× / 5.88× |

Across the six repetitions, native controls gave both verdicts for three of the 62 bounded cells. This happened at **7 ms** for Δ-stepping on the smaller graph (4 AC, 2 TLE), **8 ms** for the indexed heap on the same graph (3 AC, 3 TLE) and **23 ms** for the indexed heap on the larger graph (5 AC, 1 TLE). The measured route deferred all 18 times. Repeating an identical native request could still change the returned verdict near a cutoff. For both submissions the measured routes were stable within every triplicate on each boot. [Paired disagreements and mixed cells](results.json)

| Graph vertices / extra arcs / max weight | Submission | Ample native target CPU across six runs | Complete work count range |
| --- | --- | ---: | ---: |
| 20,011 / 40,009 / 15 | Indexed heap | 7.205–8.459 ms | 31,051,624–31,051,650 |
| 20,011 / 40,009 / 15 | Δ-stepping | 6.551–7.080 ms | 23,812,909–23,812,935 |
| 26,003 / 312,113 / 511 | Indexed heap | 21.567–22.213 ms | 86,520,182–86,520,208 |
| 26,003 / 312,113 / 511 | Δ-stepping | 20.998–22.700 ms | 79,960,675 |

For each submission and graph, the six ample times and six complete work counts yielded no whole-millisecond interval where every sample predicted a wrong direct verdict. This calculation covers hypothetical deadlines. The live comparison covers the 31 registered bounded deadlines across two graphs, two submissions and two guests. The data establish transfer to these implementations within this generator family. Target CPU cost remained between 5.67× and 5.92× native for each submission and boot. [All ample samples and interval checks](results.json)

## Method

The frozen prices were 0.075383 ns per work unit for an in-flight timeout and 0.444139 ns per unit for a direct acceptance. Work is the number of guest instructions plus the number of REP bytes. Each trial sent a measured and an ordinary native request to the public `/execute` API. The client accepted a matching complete output if the upper estimate fit, took a lower-clock timeout directly, and sent a fresh ordinary request for every remaining case. It charged both the measured target and any fallback against a separate native control. The measured request allowed 120 s of raw target CPU and 170 s wall time. [Previous price correction](../gce-v13-paths-margin/README.md) · [Immutable plan](plan.json)

The submissions were a four-way indexed decrease-key Dijkstra and sequential Δ-stepping with width 16, light-edge closure and one heavy-edge pass. Both were static x86-64-v2 C++20 binaries. An independent queue-relaxation oracle verified their answers on both registered graphs and 57 test inputs. Each weighted directed graph started with a cycle. The xorshift32 generator then added arcs and assigned positive weights. The two inputs changed the random seed, density and weight range within this graph family. On the smaller graph every weight was at most 15, so every Δ-stepping edge was light. On the denser graph weights went up to 511. [Solver tests](test_solvers.py) · [Inputs and expected outputs](plan.json)

For each new graph the registered grid scaled native time and work from the earlier primary boot's 24,223-vertex graph by the ratio of total edges. The reference implementations were radix heap and ordered-set Dijkstra. The grid sampled the predicted native limit and both priced work limits, each with its immediate neighbors. It also included 1 ms, twice the largest center and a separate 3 s control. This yielded 12 and 19 bounded deadlines for the two graphs. The repeat boot reversed the schedule. Each boot tested each cell three times, alternating the order of the independent control and measured request. All judging processes ran on CPU 1 of an SMT-disabled AMD Milan Compute Engine instance. Both instances, boot disks and temporary SSH keys were removed after collection. [Registration](https://github.com/seo-rii/aonohako/commit/86287ff27d63253cdf60da27a148673bc68da4ae) · [Cloud receipts](evidence/infrastructure.json)

## Reproduction

From this directory, use Debian g++ 12.2.0, the registered static link flags and a fresh output path. The replay with the reconstructed overlay checks every serialized request digest, returned verdict, output, execution order and CPU trace. The archive-free replay checks the committed evidence and registered bindings. [Primary raw receipts](evidence/primary.tar.gz) · [Repeat raw receipts](evidence/repeat.tar.gz)

```sh
python3 -B -m unittest -v
python3 -B replay_holdouts.py --verify
python3 -B holdouts.py /tmp/paths-holdouts.tar.gz
python3 -B replay_holdouts.py --verify --payload /tmp/paths-holdouts.tar.gz
```
