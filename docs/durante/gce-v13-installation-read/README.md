# Reading the known size of the sealed installation

The Aonohako worker verifies its Durante installation before and after observation. Each snapshot reads the manifest, launcher and client into memory, decodes the client marker and manifest, and streams the core into SHA-256. The candidate sizes each of the three buffers from the checked file length, including one extra byte to detect growth, and requires EOF at exactly that length. The core hashing path and the two independent snapshots retain their existing implementation.

The protocol fixes eight alternating baseline/candidate pairs on CPU 1 of one SMT-disabled AMD Milan VM. Each Go benchmark process runs 128 iterations on the exact sealed v13 files for each of three individual reads and one or two consecutive full snapshots. The benchmark uses the guest page cache and includes hashing, manifest parsing and client ELF verification in the full snapshot. The three individual cells include path inspection, open, read and close. Go ns/op reports elapsed time per operation. B/op and allocs/op report allocations. Both compiled arms use GOMAXPROCS=1 and GOGC=100. Two consecutive snapshots represent the two verifications in isolation. Request processing and the submission run outside this benchmark. [Registered protocol](protocol.json) · [Binary and fixture digests](registration.json)

To rebuild from the frozen source, use Go 1.26.11 and the four files from the sealed v13 runtime. The preparation command emits two static Linux/amd64 Go test binaries from the same checkout and uses the recorded base revision's file for the baseline. The registration records the sorted archive contents.

```sh
python3 -B prepare.py /path/to/v13-runtime /tmp/installation-read.tar.gz /tmp/registration.json
cmp registration.json /tmp/registration.json
```
