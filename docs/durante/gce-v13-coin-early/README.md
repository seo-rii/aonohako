# Earlier native fallback for a corrected minimum-coins work clock

Across two new minimum-coins inputs, switching selected intermediate deadlines to an earlier work cutoff saved **12.33% and 12.43%** of the baseline's scheduled CPU on two pinned Milan guests. On each guest, both arms directly issued the same 30 correct accepts and 18 correct in-flight timeouts among 96 trials. The adaptive policy used **5.95× and 6.01×** ordinary native CPU. Its 48 real native fallbacks per guest all agreed with the independent controls on this grid. [Frozen design](https://github.com/seo-rii/aonohako/commit/19741165687c246c01e4730b4711f4772a392068) · [All paired costs and judgments](results.json)

| New input grid | Primary | Repeat |
| --- | ---: | ---: |
| Baseline CPU / native comparison CPU | 6.78× | 6.87× |
| Adaptive CPU / native comparison CPU | 5.95× | 6.01× |
| Adaptive / baseline CPU | 87.67% | 87.57% |
| Direct decisions, baseline / adaptive | 48 / 48 | 48 / 48 |
| Direct disagreements with native, baseline / adaptive | 0 / 0 | 0 / 0 |
| Native fallback disagreements, baseline / adaptive | 1 / 0 | 2 / 0 |
| Grid cells with mixed native controls | 0/32 | 1/32 |

The baseline always used the previously corrected lower work price of 10381/200000 ns per unit. The adaptive arm used the same lower price at factors ½ and 4. For factors 4/3 and 2 it instead enforced the fixed upper price of 37370000/211922521 ns per unit. A lower crossing could issue TLE. An upper crossing always stopped the measured run and sent another ordinary native request. Both arms required checked output and completed work within the same upper bound to issue AC. Factors were selected solely from the original minimum-coins primary grid by requiring some deferral and zero direct timeouts. The new input outcomes played no part in their selection. [Earlier grid](../gce-v13-coin-live/README.md) · [Corrected lower price](../gce-v13-coin-discount/README.md) · [Earlier-cutoff comparison in edit distance](../gce-v13-edit-cutoff-cost/README.md)

On each boot the adaptive grid recorded 42 upper-price in-flight stops followed by actual native runs. A further six completed lower-price runs also required fallback. Both policies deferred on the mixed native cell on repeat. The two factors that used the upper clock saved 29.4–29.5% CPU at 4/3 and 14.7–14.9% at 2. Each arm's cost includes its own meter CPU plus any native fallback it actually executed. Each trial's single independent native control supplies the comparison. The result meets the prospective 10% savings and 90% direct retention criteria for these inputs. [Primary raw requests and traces](evidence/primary.tar.gz) · [Repeat raw requests and traces](evidence/repeat.tar.gz)

## New inputs and the previously identified 17 ms boundary

At target 1,730,039 the denominations were 1, 5, 23, 47, 101 and 257, with solution 6,735 and deadlines 6, 16, 23 and 46 ms. At target 3,180,127 they were 1, 11, 62, 127, 1,021 and 5,237, with solution 617 and deadlines 11, 28, 42 and 83 ms. The coin-first, amount-first, accumulator and breadth-first frontier programs used the same registered ELF bytes in both arms, and all four returned the oracle answers locally. Each input/solver/deadline combination ran three times per guest. [Inputs, binaries and bindings](plan.json) · [Selection and hosting procedure](protocol.json)

On each guest a separate regression panel ran the original accumulator and target 2,750,059 seven times at 17 ms. Both arms deferred all seven times, with the baseline finishing its measurement and the adaptive arm stopping in flight at the upper price. The adaptive CPU saving here was 40.87% and 41.26%, respectively. The independently executed native controls were mixed on both guests. The baseline's actual native reruns differed from their controls in 5/7 and 5/7 trials. The adaptive arm's differed in 4/7 and 3/7. These are differences between native runs at the boundary. Neither arm issued a meter verdict there. This regression was selected from earlier evidence and is excluded from the prospective grid criterion. [Earlier actual false timeouts](https://github.com/seo-rii/aonohako/pull/204) · [Paired native outcomes](results.json)

Each boot executed 419 public HTTP requests across 103 trials on CPU 1 of an SMT-disabled Milan VM. The verifier reconciles request bodies with the registered programs and requires distinct target processes per trial. Independent ordinary requests retained their nominal CPU limits. The raw CPU and wall guards for instrumented requests were 120 and 170 seconds. The temporary guests and boot disks returned HTTP 404 and their temporary keys were removed. Production routing continues to use its existing native configuration. [Resource and cleanup receipts](evidence/infrastructure.json)

## Replay

Run from this directory with Python 3.11 or newer.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

Rebuild from the prior discount study's registered guest overlay to verify the exact ELF, manifest and public request hashes as well.

```sh
python3 -B prepare.py /path/to/coin-discount-overlay.tar.gz /tmp/coin-early-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/coin-early-overlay.tar.gz
```

## One public request with native timeout confirmation

The opt-in controller was tested with ordinary requests using this study's upper price.
Both its embedded executor and its remote connection to the sealed v13 worker
returned a native AC at 23 ms for the accumulator. Changing the expected output
returned a native WA. At 6 ms the amount-first solver received native TLE.
At an ample deadline the work clock decided AC and WA directly. At 17 ms the
two native confirmations gave different verdicts, consistent with the measured
variability of this boundary. The trace distinguishes the instrumented and
native processes for each request. Two additional requests verified that a
configured diagnostic observation runs after the authoritative native judgment.
The recorded controller was built from commit
`b35740b27afbd3b65e05c663387e37b83c3159f4`. [Public responses and process traces](evidence/confirmation.tar.gz)

Replay all 20 public requests from this directory.

```sh
python3 -B verify_confirmation.py --verify
```

To repeat the live test, unpack the registered coin overlay onto its sealed v13
guest package, build `./cmd/server` with `CGO_ENABLED=0 go build -tags durante_v13
-trimpath -buildvcs=false` as the package's `controller`, and copy
`verify_confirmation.py` over `guest.py`. The existing `guest.sh primary`
starts the services and records the SSE outcomes and kernel exec events on CPU 1.
