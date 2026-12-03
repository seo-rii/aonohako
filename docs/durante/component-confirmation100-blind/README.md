# Blinded confirmation of Cloud Run CPU time

This study compared the released startup clock and the first ordinary launch on slot zero
against the median of seven ordinary CPU1-pinned Milan observations per input.
All 1,500 Cloud Run target launches and all 700 pinned reference runs returned
the registered stdout. The gate required each method to place all 100 inputs
within ±30%.
[Protocol](protocol.md)

| Runtime | Cases | Ordinary within ±30% | Startup within ±30% |
| --- | ---: | ---: | ---: |
| CPP20 | 20 | 13 | 16 |
| RUST2024 | 20 | 7 | 18 |
| JAVA21 | 15 | 3 | 15 |
| ERLANG | 15 | 15 | 15 |
| PYPY3 | 15 | 0 | 15 |
| JAVASCRIPT | 15 | 1 | 15 |
| All | 100 | 39 | 94 |

| Comparator | Available | Median absolute error | Lowest signed error | Highest signed error | Gate |
| --- | ---: | ---: | --- | --- | --- |
| Ordinary slot zero | 100 | 37.72% | `managed-erlang-sort-bs-1` (-9.53%) | `native-grid-3` (+112.49%) | Fail |
| Startup SDK | 100 | 10.65% | `native-coins-3` (-50.02%) | `native-grid-4` (+58.79%) | Fail |

The [per-case results](results.json) include every signed error and unavailable estimate.

## Caller latency

The first SDK call, for `managed-pypy3-lcs-1`, took 59.021 s
including calibration. Its slot-zero ordinary HTTP attempt took 0.608 s.
Across 99 subsequent paired cases, the median caller-to-ordinary
HTTP ratio was 8.08×.

## Custody and replay

- seo-rii/durante#191 recorded its freeze before label release. [Committed record](https://github.com/seo-rii/durante/blob/ffa1effc03d8c30c91db450ee36e0dc99c34fc5b/experiments/contest_long_native/counter_transfer/pilot/prices.json)
- seo-rii/durante#194 recorded its rejection before label release. [Committed record](https://github.com/seo-rii/durante/blob/9b7244bd2338457e4177e00947b1f4c5bd3a4157/experiments/native_cache_transfer/README.md)

The released evidence binds both authenticated custody receipts, acquisition identities,
raw journals, teardown, and the release decision. [Evidence manifest](evidence/sha256.json)

```sh
python3 -B score.py evidence --released-by 9b7244bd2338457e4177e00947b1f4c5bd3a4157
```
