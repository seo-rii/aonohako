# Reproducing the measurements

Run the algorithm and oracle tests from this directory with `REQUIRE_ALL_VM_RUNTIMES=1 python3 -B -m unittest test_corpus`. The suite accepts `JAVA`, `JAVAC`, `ERL`, `NODE` and `PYPY3` executable paths. The generator writes 15 input files and their independent expected outputs. Each fresh managed VM reads one of these files on stdin and writes one integer. Compilation occurs before timing.

For the published panel use the base image, runtime archive and payload identified by digest in the registration. The image supplied OpenJDK 21.0.13, PyPy 7.3.19 and the Python measurement service. The additional bundle supplied Node 22.16.0 and Debian's Erlang/OTP 25 with ERTS 13.1.5. Compile the Erlang module with `compile:file("vm_suite.erl", [deterministic])`. The builder compiles the Java classes with `javac --release 17 -g:none`. Using the published compiler inputs, rebuild the archives as follows. [Runtime bundle builder](runtime_bundle.py) · [Panel builder](prepare.py)

```sh
python3 -B runtime_bundle.py erlang-base.deb /path/to/node runtime.tar.gz
python3 -B prepare.py panel.tar.gz runtime.tar.gz vm_suite.beam registration-rebuilt.json
cmp registration-rebuilt.json registration.json
```

**Cloud Run.** Enroll the shared payload into each private Gen2 service in Seoul, with one vCPU, two GiB memory, one concurrent request and at most one instance. The bootstrap accepts the runtime archive in indexed SHA-256-checked parts, verifies the whole archive, and starts the sealed measurement guest. Compare its identity before and after the schedule. Issue one request per registered case/repetition. Preserve the raw JSONL before deleting the service and confirming HTTP 404. [Enrollment service](runtime_bootstrap.py) · [Benchmark guest](guest.py)

**Compute Engine.** Use an `n2d-standard-4` machine on AMD Milan with one hardware thread per core in `asia-northeast3-a`. The reference booted Debian 12, image `debian-12-bookworm-v20261117` (ID `2250282185721494505`). The VM had no public IP or service account. Verify the OCI config and layer digests against the same image used on Cloud Run, unpack the root filesystem, and mount the guest's `/proc`, `/sys` and `/dev`. Install the same runtime archive at `/tmp/clock-runtime` inside that filesystem. Pin the measurement guest and all its children to logical CPU 1 using `taskset -c 1 chroot`; run the request driver on CPU 0. Record the CPU model and guest affinity. Use the registered seven-run schedule and archive the journals before deleting the instance and boot disk.

**Replaying the checked-in records.** Run `python3 -B score.py` for the 60-case managed panel and `python3 -B transfer.py` for the independent historical panel and sensitivity analyses. The validators check the trial order, CPU accounting, guest and artifact identities, deployment receipts and cleanup. Raw journals are gzip-compressed without altering their contents.
