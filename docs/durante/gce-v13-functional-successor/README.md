# Functional-graph successor queries on two graph layouts

The same 3,072 queries walk the same 131,071-vertex functional graph in both fixtures. The first stores vertices in path order. The second uses a fixed permutation of the vertex labels, and queries and answers use those labels. The oracle computes each answer from the original tail and cycle lengths. The four static C++20 submissions use binary lifting, explicit cycle decomposition, block jumps and pointer stepping. Each submission receives the identical byte sequence for a given fixture. [Generator and oracle](fixtures.py) · [Submissions](solvers/) · [Input and answer digests](cases.json)

The public controller and private sealed v13 worker use the existing clock, priced at 0.444139 ns per instruction or requested REP byte. The registration fixed the 24, 48 and 96 ms deadlines, source and binary identities, all 56 ordinary HTTP request bodies, the six proposed registry entries and all seven existing entries before collection. Each of two fresh SMT-disabled Milan guests ran each cell three times on CPU 1 in both native and candidate arms. [Registration commit](https://github.com/seo-rii/aonohako/commit/006c5521604ed97d8402991393af33680ed75cad) · [Release conditions](protocol.json)

**The six proposed cases failed joint qualification.** The pointer-stepping submission on the permuted graph received **six direct ACs at 96 ms while all six native controls exceeded 96 ms**. Its completed work was almost unchanged by the layout, giving a modeled time of 51.56 ms on both graphs. The ordered layout completed natively in 31.50 ms (median). The permuted native runs were cut off, so their completion times were unobserved. Both role exporters withhold the proposed 13-case configuration. The existing seven-case configuration remains available from its own verified exporter. [Decisions and raw counter summaries](results.json) · [Seven-case settings](../gce-v13-shared-three-problems/README.md)

## Effect of layout at 96 ms

The CPU columns are medians of the six independent native controls. The work columns are medians of the six completed direct measurements, in millions of instructions plus requested REP bytes. All four solvers returned the correct full output under the measured clock. A native TLE can leave a matching prefix of the expected output.

| Submission | Ordered native CPU | Permuted native CPU | Permuted / ordered CPU | Ordered work (M) | Permuted work (M) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Binary lifting | 12.74 ms | 13.75 ms | 1.08× | 88.764 | 88.763 |
| Cycle decomposition | 14.02 ms | 20.40 ms | 1.45× | 96.406 | 96.404 |
| Block jumps | 9.18 ms | 13.76 ms | 1.50× | 85.099 | 85.098 |
| Pointer stepping | 31.50 ms | TLE (6/6) | unobserved | 116.096 | 116.095 |

At 24 ms all new candidate submissions crossed the upper clock. Neither layout produced the required direct AC or direct WA. One native confirmation for cycle decomposition on the permuted input timed out even though all six independently timed controls accepted. Both layouts passed the 48 ms gates. The ordered layout also passed at 96 ms. The remaining failure at 96 ms was the repeated direct AC on the permuted pointer walk. The measured work changed by less than 0.002% for each solver between layouts. The changed memory access order is consistent with a locality cost that the shared model does not observe. This trial collected no hardware cache or memory-latency counters. [Primary public responses and CPU 1 traces](evidence/primary.tar.gz) · [Repeat](evidence/repeat.tar.gz)

Across the 90 new pairs per boot, the control plane issued 54 direct verdicts and 36 native confirmations on each guest. Target CPU, including measured attempts followed by native confirmation, was 8.866 s versus 1.786 s native on the primary guest and 8.732 s versus 1.771 s on the repeat. Caller elapsed time was 26.336 s versus 13.853 s and 26.027 s versus 13.638 s. All 126 prior-case pairs retained their expected routes and verdicts, and all 30 excluded pairs used ordinary native judging in both arms. [Per-case costs](results.json) · [VM and disk cleanup](evidence/infrastructure.json)

## Reproduction

Run the following in this directory of a complete source checkout or archive. The last two commands also rebuild and check the exact serialized requests for every cell with the frozen seven-case overlay, using Debian GCC 12.2. The tracked case index holds digests and byte sizes. The full stdin, stdout and registry bindings are generated deterministically and their registered hashes are checked on every replay.

```sh
python3 -B -m unittest
python3 -B replay_successor.py --verify
python3 -B prepare_successor.py /path/to/shared-three.tar.gz /tmp/successor.tar.gz
python3 -B replay_successor.py --verify --payload /tmp/successor.tar.gz
```
