# IOI Dreaming on four managed runtimes

This panel adds 20 native workloads for OpenJDK, Erlang/OTP, PyPy and Node.js. Each runtime reads the same weighted forest, adds equal-length roads to connect its components and prints the smallest achievable diameter. The programs use the input format from the original sample grader. All five inputs are independently generated for this panel. [Official IOI 2013 problem](https://ioi.te.lv/locations/ioi13/contest/day1/dreaming/dreaming.pdf)

| Input | Vertices | Structure |
| --- | ---: | --- |
| single | 1 | Isolated vertex |
| mixed | 65 | Seven varied components |
| shuffled | 8,000 | Relabeled paths, stars, binary and random trees |
| long-path | 100,000 | One relabeled weighted path |
| many-trees | 98,124 | 416 relabeled components, including 52 isolated vertices |

The solutions find the vertex radius and diameter of each tree. They evaluate paths within one tree and paths that use one or two new roads. The independent oracle uses a rerooting dynamic program to find eccentricities, connects vertex centers explicitly and measures the diameter of the completed tree. A separate small-forest test enumerates every possible placement of new roads and compares all-pairs shortest paths. The two largest inputs exercise long iterative traversals and many components. [Immutable source, input and output hashes](registration.json)

Run `python3 -B -m unittest test_panel` and `python3 -B verify.py` in this directory to generate the fixtures, compile the JVM and BEAM programs and check all 20 native launches. The verifier takes optional `--java`, `--javac`, `--erl`, `--pypy` and `--node` executable paths. Use `python3 -B panel.py --export DIRECTORY` to export the registered sources, inputs and answers into a new directory. The panel supplies correctness fixtures for evaluating one clock shared by every submission.
