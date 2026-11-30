# Guarded inversion judging at 203 ms

The twenty-third opt-in binding qualified for one exact CPP20 inversion-counting request. In 60 enrolled judgments across ten submissions, the candidate returned the same verdict as both independent native controls every time. Four correct submissions formerly rejected by the unguarded clock now received AC in all 24 trials. Their virtual clocks still crossed 203 ms. A second execution under the original native limit supplied each final verdict. [Earlier false timeouts](../gce-original-inversion-boundary/README.md) · [Preregistered criteria](protocol.md) · [Results by boot](results.json)

| Submission | Candidate at 203 ms, all six trials | Ample native median, primary / repeat (ms) |
| --- | --- | ---: |
| Hybrid insertion/merge, cutoff 512 | Confirmed AC | 82.757 / 82.527 |
| Hybrid insertion/merge, cutoff 1,024 | Confirmed AC | 141.928 / 141.771 |
| Frequency blocks, size 512 | Confirmed AC | 86.605 / 86.068 |
| Frequency blocks, size 1,024 | Confirmed AC | 157.565 / 156.975 |
| Frequency blocks, size 2,048 | Confirmed TLE | 295.047 / 293.625 |
| Quadratic enumeration | Confirmed TLE | 842.740 / 842.395 |
| Fenwick tree | Direct AC | 17.736 / 17.595 |
| Fenwick tree, counts ties | Direct WA | 14.549 / 14.152 |
| New stable radix partition | Direct AC | 78.552 / 78.776 |
| New stable radix partition, counts ties | Direct WA | 81.165 / 81.113 |

Eight historical ELFs were selected using the earlier inversion trial. Both radix implementations were new. Their first timing measurements came after preregistration. All ten received the same expected output of `603431314`. The two incorrect submissions printed `603726024`, which counts 294,710 equal pairs as inversions. The regression test also compares both radix variants with quadratic enumeration on 36 independent inputs apiece. [Radix submissions](radix.cpp) · [Oracle tests](test_radix.py) · [Frozen registration](https://github.com/seo-rii/aonohako/commit/7516b801abec51b7ebea9ec8ae1ff526080f7316)

## Cost and scope

The operational clock estimated 88.641 ms for completed strict radix runs and 87.763 ms for the inclusive variant. Its 36 cutoff receipts contain only a prefix. Of the 60 candidate decisions, 24 were direct and 36 required a native rerun. The 30 enrolled requests on each boot took 13.416 and 13.269 seconds on the candidate endpoint, versus 6.680 and 6.621 seconds on native-only (2.009× and 2.004×). The pass criterion covers this guarded verdict at 203 ms. Other inputs, deadlines and untested implementations may behave differently. [Individual CPU samples and elapsed totals](results.json)

All ample-limit requests, the 202 and 204 ms neighbors and the 203 ms extra-newline input used native execution on every endpoint. The retained coin controls reproduced direct AC at 48 ms for the residue solution and native-confirmed TLE at 27 ms for binary bundles. Each private Milan guest served 225 ordinary HTTP requests across the three public endpoints, with submissions pinned to CPU 1 and SMT disabled. Two independent downloads per boot matched the remote archive. Both instances and boot disks returned 404 after deletion, and both temporary keys were removed. [Primary receipts and kernel traces](evidence/primary.tar.gz) · [Repeat receipts and kernel traces](evidence/repeat.tar.gz) · [Resource identities and cleanup](evidence/infrastructure.json)

## Operator replay

Run these commands from this directory. The exporter verifies both boots and produces the role bytes used by the candidate for the recorded HTTP requests. The worker and controller each preserve the previous 22 bindings and add input SHA-256 `c5cf74a7d28c9e1610bacf9a6d6ca35fabbc9507bb9bf9161b3a6a672fc1d1e2` for problem `inversions`, CPP20 and 203 ms. The controller also matches the 60,000 ms wall and 768 MiB memory limits and enables native confirmation. Use the matching two roles only for explicit opt-in. Ordinary deployment defaults to native. [Operator guide](../../durante-judging.md)

```sh
python3 -B -m unittest discover -s . -p 'test_*.py'
python3 -B replay_inversions.py --verify
python3 -B replay_inversions.py --controller-env > /tmp/inversions-controller-env.json
python3 -B replay_inversions.py --worker-env > /tmp/inversions-worker-env.json
sha256sum /tmp/inversions-{controller,worker}-env.json
```

The controller SHA-256 is `119071430611416e73e0b3cc4b7dc597329878bf705d26729cdb25d45b06c1b4`. The worker SHA-256 is `5bd68dd68686f081bfca5e14b6a477208358cae9923b8133c2251782a55dbd71`. A frozen source checkout also rebuilds the overlay byte-for-byte using Debian g++ 12.2, the registered completed-successor payload and the Go 1.26.11 corrected controller from commit `d97298e84d1cb1adc1e190409ad180da25e90f7c`. Supply a fresh destination. The optional payload check reconstructs all 25 serialized request identities and verifies every file and contestant executable. [Rebuild the precursor](../gce-v13-completed-successor/README.md) · [Build the public controller](../gce-v13-runtime-error-boundary/README.md)

```sh
python3 -B prepare_inversions.py /path/to/completed.tar.gz /path/to/nonzero-controller /tmp/inversions-panel.tar.gz
python3 -B replay_inversions.py --verify --payload /tmp/inversions-panel.tar.gz
```
