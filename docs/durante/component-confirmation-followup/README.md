# Follow-up execution suites

The runtime matrix registers 90 cases across six runtimes, three solver sources per runtime, and five sizes per solver. The native sensitivity suite registers 48 cases across C++ Coins and Rust Grid. Prepare and score each suite independently.

Use the exported Durante directories containing `manifest.json` and the exact `<case_id>.in` and `<case_id>.out` files. Build each unique registered source once from the matching Durante checkout. The builder reads source hashes before compiling and records the compiler commands and exact artifact digests. Java requires a JDK that supports `--release 21`.

```sh
python3 -B build.py "$durante_checkout" "$scratch/build" \
    --manifest runtime-matrix "$runtime_export/manifest.json" \
    --manifest native-sensitivity "$native_export/manifest.json" \
    --javac "$jdk21/bin/javac" --erlc "$erlang/bin/erlc"

python3 -B plan.py pack runtime-matrix "$runtime_export" "$scratch/build/artifacts.tar.gz" \
    "$scratch/build/build.json" "$scratch/matrix"
python3 -B plan.py pack native-sensitivity "$native_export" "$scratch/build/artifacts.tar.gz" \
    "$scratch/build/build.json" "$scratch/native"
python3 -B plan.py verify "$scratch/matrix"
python3 -B plan.py verify "$scratch/native"
```

The packet contains gzip-compressed HTTP request bodies, a request manifest, and a plan. The request digest is over the **uncompressed** bytes. The plan binds both orderings, seven GCE reference repetitions, the request and build receipts, and the exact score gate. Stream the uncompressed body verbatim to `/execute`.

## Local ordinary replay

Keep one JSONL row per attempted case with `case_id`, `request_sha256`, `http_status`, `response_body`, `response_sha256`, and an optional `transport_error`. `response_body` is the raw UTF-8 SSE text. The replay checks the request digest, response digest, terminal status, registered stdout, and target CPU accounting. Missing and failed transports remain in the cohort denominator.

```sh
python3 -B replay.py ordinary "$scratch/matrix" "$scratch/ordinary-http.jsonl"
```

## Timing replay

To use the standard acquisition receipts, register the packet's case order, manifest digest, GCE schedule digest, and startup-clock and runtime identities before enrollment. Record the inclusive OR gate and suite size under `gate`. Bind `direct_ordinary` to the unmodified `wait_target_ns` from execute attempt 1 on slot 0. Retain and hash Cloud enrollment, HTTP journals and SDK decisions under `cloud/`. Keep the GCE identity, platform, trial and raw SSE journals under `gce/`. Include both independent deletion receipts and `freeze.json`, then list each receipt in `sha256.json`.

```sh
python3 -B replay.py timing "$scratch/matrix" "$scratch/registration.json" "$scratch/evidence"
```

The replay authenticates the five Cloud workers and the pinned GCE reference. It takes only the first `/execute` attempt on Cloud slot zero for the ordinary comparator and recomputes the released startup estimate. Seven valid GCE times yield the case median. Missing measurements remain unavailable. Both comparisons use exact arithmetic for the inclusive **10 ms absolute error or 30% relative error** gate.

Replay uses the released formula in this checkout and checks the collector's reported SDK commit against the registration. Preserve the acquisition's SDK source digest receipt for independent provenance checks.

The `score` subcommand also accepts an already audited `cases` table using the expanded 240-case study's observation schema.

## Recorded validation

The [local replay summary](local-validation.json) records 90 runtime matrix
outputs, 48 native sensitivity outputs, and 12 expected terminal verdicts
through each of the ordinary and `standard-v1` worker profiles. Every positive
request returned HTTP 200 and matched its exact output oracle. The named
profiles and packet digests identify these local results. Cloud Run timing
qualification for these new inputs requires a separate pinned GCE reference.
