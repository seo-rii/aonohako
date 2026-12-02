# First 100-input contest accuracy gate

The registered global target-fault price plus 0.500 ms passed **86/100**, with a largest error of **+39.53%** on IOI Dreaming. The gate required **100/100**. Five fresh private Cloud Run workers produced 1,500 correct target executions, and all 700 ordinary executions on CPU 1 of an SMT-disabled AMD Milan GCE VM returned the registered answer. Each comparison uses one different input. The pinned CPU medians range from 1.289 to 353.736 ms. [Protocol](protocol.md) · [Per-case exact values and seven reference samples](results.json)

| Runtime | Cases within ±30% | Smallest signed error | Largest signed error |
|---|---:|---:|---:|
| C++ | 21/25 | +1.53% | +39.53% |
| Rust | 12/15 | −4.17% | +39.30% |
| Java 21 | 15/15 | −13.72% | +5.44% |
| Erlang | 8/15 | −36.23% | −19.71% |
| PyPy | 15/15 | −12.31% | +7.97% |
| JavaScript | 15/15 | −10.58% | +7.05% |

The existing live SDK v2 passed 88/100. Target-only page credit with zero offset passed 93/100, and unpriced Cloud CPU passed 63/100. The secondary global blend trained only on the 119 older comparisons passed 94/100. Its largest error was −35.59% on Erlang sieve. The blend was frozen after enrollment and before inspecting paired outcomes. [Secondary price](secondary.json) · [Pricing code](score.py)

The registered C++, Rust and managed solutions cover 20 different algorithms with five inputs per problem. Seven are IOI or ICPC World Finals tasks. Problems include Rice Hub, Money for Nothing, Wall, Catch the Plane, Dreaming, Scrivener and Posterize. Each input and its expected answer was generated and bound to the same submitted artifacts on Cloud Run and ordinary GCE. Aonohako ran them natively under the regular execution API. Prices are computed on the five worker medians. These CPU estimates and pass rates are separate from the real Durante instrumentation path. [Durante corpus](https://github.com/seo-rii/durante/tree/149330a0fec3bd8afee3a39add94a05994ea39f9/experiments/contest_hundred) · [Pre-enrollment register](https://github.com/seo-rii/aonohako/commit/115879101626a29fd169c99b821358312523fa35)

## Reproduction

From this directory in a full checkout, use Python 3.10 or newer. The accuracy replay uses the raw response streams, worker controls, accepted process identities, ordinary target CPU partition, exact integer/fraction comparisons, all seven reference samples, and deletion records. Five Cloud Run services and five revisions, the VM and the boot disk all returned 404 after cleanup. [Cloud evidence](evidence/cloud/) · [GCE evidence](evidence/gce/)

    python3 -B -m unittest test_score
    python3 -B score.py | diff - results.json

Check out the registered Durante revision, export its corpus, then reproduce the exact wire bytes using the provided artifact archive.

    python3 /path/to/durante/experiments/contest_hundred/corpus.py --export /tmp/corpus100
    python3 packet.py /tmp/corpus100 artifacts.tar.gz /tmp/corpus100-requests
    cmp request-manifest.json /tmp/corpus100-requests/manifest.json

The original host used GCC 12.2, rustc 1.94.0, javac 17 targeting Java 17 bytecode, and Erlang/OTP 25.2.3. Running the packet script with a new archive path and `--compile` rebuilt the entire archive and all 100 requests byte for byte. Java programs execute on the Java 21 worker runtime.
