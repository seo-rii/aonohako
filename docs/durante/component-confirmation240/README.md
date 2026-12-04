# Expanded confirmation of Cloud Run CPU time

The expanded plan compares the released `component-startup-v1` estimate and the first ordinary execute attempt on Cloud Run slot zero with the median of seven normal executions on a CPU1-pinned AMD Milan GCE guest. It uses 240 fresh inputs across the same 22 solvers as the previous confirmation. Each of C++20, Rust 2024, Java 21, Erlang, PyPy and Node.js contributes 40 cases.

The pass criterion is inclusive. A case passes when its absolute CPU time error is at most 10 ms **or** its relative error is at most 30%. Exact rational arithmetic preserves equality at either boundary. Each comparator must pass all 240 registered cases to qualify. Missing observations, invalid outputs and incomplete reference rounds remain in the denominator. Summaries include each threshold separately and the number of absolute-only passes so the effect on shorter submissions is visible. The previous 100-case report retains its published relative-only criterion.

## Prepare the request packet

Run `python3 -B experiments/contest_confirmation/expanded.py --export /path/to/new-expanded-corpus` from a checkout of the Durante corpus. From this directory in the Aonohako checkout, run the planner with a new destination directory.

```sh
python3 -B prepare.py /path/to/new-expanded-corpus /path/to/new-expanded-wires
```

The planner checks the corpus input and expected output digests and requires the artifact archive to match its build receipt and the 22 required source hashes. By default it uses the published 100-case archive, whose binaries can be reused when the source hashes match. Use `--artifacts` and `--build` together for a different verified artifact set. The output contains 240 deterministic gzip request bodies, their SHA-256 hashes over the uncompressed HTTP bytes, their artifact identities and the SHA-256 of the source registration. `plan.json` fixes the Cloud case order, seven seeded GCE round orders and acceptance rule.

## Acquisition and scoring

The plan uses five private single-instance Cloud Run Gen2 workers in Seoul (`asia-northeast3`) with three launches per worker. The independent reference uses one private `n2d-standard-4` AMD Milan VM in `asia-northeast3-a`, with SMT disabled, CPU 1 affinity, and seven ordinary executions per case. The plan requires 3,600 Cloud Run target executions and 1,680 GCE target executions, excluding calibration probes. Keep the first slot-zero launch as the ordinary comparator even if its receipt is invalid. Provisioning, measurement and verified deletion of the temporary services, revisions, VM and boot disk are pending.

```sh
python3 -B collectors.py /path/to/new-expanded-collectors
```

This materializes the existing collectors under a new path with the expanded cardinality and GCE order domain. It emits source hashes and leaves the previous 100-case collectors intact. Before enrollment, bind these source hashes, the request manifest, exact worker artifacts and frozen SDK in a new registration. Provisioner inputs, runtime and calibration artifacts, the guest bundle and its lifecycle deadlines need the same operator verification as the previous study. This command prepares local files.

Once the signed-off acquisition receipts are available, `project.py` checks the frozen registration, the archive's SHA-256 manifest, enrolled Cloud workers and their SDK decisions, the CPU1 GCE SSE journal and the teardown receipts. The scorer uses the resulting observation table. The reference schedule and 15-launch condition are independently verified.

```sh
python3 -B project.py /path/to/new-expanded-wires/plan.json /path/to/new-expanded-wires/manifest.json \
    /path/to/registration.json /path/to/evidence > /path/to/audited-observations.json
```

The audited observation JSON contains a `cases` array with each row's `case_id`, `request_sha256`, valid reference times in `gce_samples_ns`, the comparators `startup_ns` and `ordinary_ns`, and independent flags `startup_valid` and `ordinary_valid`. Time values are positive integer nanoseconds or, for the exact startup price, a positive integer numerator/denominator pair. The score treats an absent row, a mismatched request digest, fewer than seven valid reference times and any invalid comparator as unavailable.

```sh
python3 -B score.py /path/to/new-expanded-wires/manifest.json /path/to/audited-observations.json
python3 -B -m unittest discover -s . -p 'test_*.py'
```

## Runtime and memory verdicts

Register negative submissions separately from the 240 timing cases. Each manifest row declares the case ID, language, uncompressed request SHA-256 and the expected `Runtime Error` or `Memory Limit Exceeded` verdict. Run each case through the ordinary worker with its registered limits. Keep the request hash and canonical terminal status in its audited observation. A transport failure can carry `transport_error` and stays distinct from a submission verdict. Missing observations, mismatched request hashes and other verdicts each fail the negative gate.

```sh
python3 -B verdicts.py /path/to/verdict-manifest.json /path/to/audited-verdicts.json
python3 -B score.py /path/to/new-expanded-wires/manifest.json /path/to/audited-observations.json \
    --verdict-manifest /path/to/verdict-manifest.json --verdict-observations /path/to/audited-verdicts.json
```

The combined report keeps the two denominators separate. A comparator qualifies when it passes all 240 CPU cases and every registered negative verdict matches.

The acquisition executes the 240 timing cases first. It then submits the eight verdict cases once to each enrolled Cloud Run worker and once to the same pinned GCE worker, producing 40 and eight ordinary verdict receipts. Every required receipt must match. The six original startup-clock misses are also repeated once per Cloud worker and once on the pinned VM. Their 30 Cloud and six GCE receipts are diagnostic observations and remain outside both qualification denominators.
