# Transferring a repeated-store count to the public v13 judge

A diagnostic count of repeated store destinations fixed three incorrect accepts at the 2× deadline on **each** of two fresh CPU-pinned Milan guests. Correct verdicts increased from 23 to 26 of 36 bounded cells per guest. The remaining ten errors per guest included eight false timeouts and two false accepts. All 300 public HTTP requests used native judging. [Frozen HTTP protocol](https://github.com/seo-rii/aonohako/commit/cdcb157f08f5bfc7318c88ba6f8154c2323db124) · [Full results](results.json)

| Guest | Median absolute time error, public basic / reference point / repeat count | Ample cases within ±20%, point → repeat count | Correct bounded cells, point → repeat count | Newly incorrect cells |
| --- | ---: | ---: | ---: | ---: |
| Primary | 130.93% / 45.17% / 34.48% | 0 → 3 of 6 | 23 → 26 of 36 | 0 |
| Repeat | 134.25% / 45.82% / 35.59% | 0 → 3 of 6 | 23 → 26 of 36 | 0 |

The amount-first program updates a DP entry inside its denomination loop. For this program the candidate's errors ranged from −19.03% to −2.67% across both guests and all three inputs. The accumulator visits the same predecessor entries but writes only the final minimum. Its error stayed between +52.15% and +66.20%. Thus the candidate missed the requirement that all six ample cases fall within ±20% on each guest. [Independent compiler control](https://github.com/seo-rii/durante/pull/144) · [Diagnostic study](https://github.com/seo-rii/durante/pull/145)

## Where the two counters came from

The sealed public v13 worker supplied the instruction and REP byte counts on each HTTP request. Their unrounded sum is W. The experimental diagnostic supplied R, the number of eligible scalar store visits that wrote to the same address as the preceding visit to that store instruction. These R values were measured on **two other** pinned VMs, on the identical hashed executable and input. Duplicate diagnostic runs and both experimental guests had to agree exactly on every transferred R. This test assesses predictions for known executable/input pairs. Measuring R for a new submission inside the public judge would require new runtime support. [External protocol and binary registration](https://github.com/seo-rii/durante/commit/ecebbedf93cdb02a44c099fd181d4ee770dd0dd0) · [HTTP payload identities](registration.json)

Replay fits a single price of 40361374906/5404048881 work units per repeat using the native medians, W and R for two external training executables at target 524,309. All public cases used target 2,097,169. Each guest received five initial coin-first reference requests per input, with six denominations that were powers of 2, 3 or 17. For each candidate the judge comparison scales the reference's native CPU median by the ratio of the alternative score to the initial reference's median score. Both sides use W + price × R. Setting the price to zero gives the point control. Basic v13 is the actual unscaled shadow estimate.

The two alternatives each ran three times at an ample limit and three times at each of six bounded limits from 1× to 3× the initial native reference median. Limits were rounded up to whole milliseconds once before the HTTP request. Three final reference requests per input tracked drift. Absolute errors use ample medians, and bounded decisions use the actual submitted deadline and native verdict in the same HTTP receipt. All three native outcomes agreed in every bounded cell. The base public runtime, controller and empty routing registry match the previous v13 panel. [Primary public archive](evidence/primary.tar.gz) · [Repeat public archive](evidence/repeat.tar.gz) · [Two public guest cleanups](evidence/infrastructure.json)

## Replay

Run with Python 3.11 or newer in this directory. The first two commands require only the checkout. The verifier re-derives the price and repeat counts from the archived external raw measurements and checks the public receipts, CPU traces, work counts and decisions.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

With the original registered Durante diagnostic payload, rebuild the HTTP overlay and verify the exact serialized request bodies including the submitted ELF bytes. Use a fresh overlay path. [External primary archive](evidence/probe-primary.tar.gz) · [External repeat archive](evidence/probe-repeat.tar.gz) · [External guest identities](evidence/probe-evidence.json)

```sh
python3 -B prepare.py /path/to/durante-coin-reuse-payload.tar.gz /tmp/coin-reuse-http.tar.gz
python3 -B replay.py --verify --payload /tmp/coin-reuse-http.tar.gz
```
