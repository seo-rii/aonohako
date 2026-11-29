# Reading the known size of the sealed installation

The Aonohako worker verifies its Durante installation before and after observation. Each snapshot reads the manifest, launcher and client into memory, decodes the client marker and manifest, and streams the core into SHA-256. The candidate sizes each of the three buffers from the checked file length, including one extra byte to detect growth, and requires EOF at exactly that length. The core hashing path and the two independent snapshots retain their existing implementation.

The protocol fixes eight alternating baseline/candidate pairs on CPU 1 of one SMT-disabled AMD Milan VM. Each Go benchmark process runs 128 iterations on the exact sealed v13 files for each of three individual reads and one or two consecutive full snapshots. The benchmark uses the guest page cache and includes hashing, manifest parsing and client ELF verification in the full snapshot. The three individual cells include path inspection, open, read and close. Go ns/op reports elapsed time per operation. B/op and allocs/op report allocations. Both compiled arms use GOMAXPROCS=1 and GOGC=100. Two consecutive snapshots represent the two verifications in isolation. Request processing and the submission run outside this benchmark. [Registered protocol](protocol.json) · [Binary and fixture digests](registration.json)

## Results

On one private `n2d-standard-4` Milan guest, every paired round used less elapsed time and allocated fewer bytes for both the single and double snapshot. A single snapshot used 52.6% fewer allocated bytes and 48 fewer allocations per operation. All four preregistered adoption criteria passed. Median elapsed time in the two-snapshot benchmark fell by 7.1% across matched pairs. The worker checks before and after a submission, with a run in between. These consecutive snapshots isolate the cost of those checks on warm guest files. [Go benchmark output](evidence/raw.tar.gz) · [Paired results](results.json) · [Placement and resource cleanup](evidence/gce.json)

| Operation | Elapsed µs/op, base → candidate | Paired elapsed change | B/op, base → candidate | Allocs/op, base → candidate |
| --- | ---: | ---: | ---: | ---: |
| Read manifest | 20.51 → 13.71 | −27.2% | 3,632 → 1,880 | 11 → 6 |
| Read launcher | 290.37 → 160.54 | −45.9% | 2,187,472 → 1,008,056 | 30 → 6 |
| Read client | 54.59 → 26.67 | −53.2% | 212,304 → 98,744 | 23 → 6 |
| Full snapshot | 2,771.10 → 2,644.78 | −7.7% | 2,463,392 → 1,168,604 | 425 → 377 |
| Two full snapshots | 5,510.23 → 5,122.11 | −7.1% | 4,926,784 → 2,337,126 | 850 → 755 |

The base and candidate columns give the median of each arm. The change column gives the median of the eight paired candidate/base ratios. The single guest provides no between-host uncertainty estimate. Run `python3 -B replay.py --verify` to check the 80 original benchmark rows, CPU placement and cleanup receipts.

## Rebuild

To rebuild from the frozen source, use Go 1.26.11 and the four files from the sealed v13 runtime. The preparation command emits two static Linux/amd64 Go test binaries from the same checkout and uses the recorded base revision's file for the baseline. The registration records the sorted archive contents.

```sh
python3 -B prepare.py /path/to/v13-runtime /tmp/installation-read.tar.gz /tmp/registration.json
cmp registration.json /tmp/registration.json
```
