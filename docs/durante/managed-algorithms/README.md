# Native managed-runtime algorithm panel

This panel contains 24 ordinary submissions for JVM, Erlang/OTP, PyPy and Node.js. Every runtime solves the same two problems at three input sizes. The six inputs and expected outputs are generated deterministically. The registration records the SHA-256 of each program source, input and expected stdout. These are held-out workloads for testing a common clock. [Target registration](registration.json)

| Problem | Short | Medium | Long |
| --- | ---: | ---: | ---: |
| Subset sum, capacity / items / queries | 191 / 64 / 64 | 4,095 / 225 / 512 | 16,383 / 720 / 1,024 |
| Euler trail, vertices / graphs | 64 / 7 | 768 / 7 | 4,096 / 7 |

**Subset sum.** The first line gives `bits capacity items queries`. The next two lines contain nonnegative weights and query sums. A query produces 1 when a subset of the items adds up to it and the sum is within capacity. Otherwise it produces 0. Print the resulting bit string and a newline. Each item can be used once. Duplicate and zero weights are valid. The fixture includes an oversized item, queries on both sides of the capacity, and large weights that cross machine-word boundaries. The four programs use integer bitsets. The independent oracle uses scalar descending dynamic programming.

**Euler trail.** The first line gives `euler graph_count`. For each graph, read its vertex and edge counts followed by pairs of zero-based vertices. Print `YES` when one trail uses every undirected edge exactly once, otherwise `NO`. Empty edge sets admit the empty trail, isolated vertices can be skipped, parallel edges are distinct and a self-loop contributes two to the degree. The programs check connectivity and degree parity. The oracle constructs a trail with Hierholzer's algorithm and compares its edge multiset to the input. The fixtures exercise open and closed trails, disconnected components of even degree, and four odd vertices.

## Reproduce the 24 native runs

Run from this directory with Python 3.9 or later, a Java 17-compatible JDK, Erlang/OTP, PyPy 3, and Node.js with BigInt support. The verifier compiles the Java and Erlang programs once, launches a fresh process for each target, checks its exit status and compares stdout byte for byte.

```sh
python3 -B -m unittest test_panel
python3 -B verify_native.py
```

For toolchains outside `PATH`, the verifier accepts `--java`, `--javac`, `--erl`, `--pypy` and `--node` executable paths. Export the six inputs, six expected outputs, four program sources and registration to a new directory to use them in a separate timing run.

```sh
python3 -B panel.py --export /tmp/aonohako-managed-algorithms
```

The native checks establish the registered answers on all four runtimes. CPU accuracy comparisons require the same submissions on the candidate clock and a pinned reference CPU.

The initial native run passed all 24 cases on OpenJDK 17.0.21.1, OTP 25, PyPy 7.3.11 (Python 3.9.16) and Node.js 24.22.1 on Linux x86-64.

The long-input extension runs these same four programs on a wider subset-sum instance and a larger set of Euler-trail queries in one process per submission. [Extended inputs and local native measurements](../long-managed-algorithms/)
