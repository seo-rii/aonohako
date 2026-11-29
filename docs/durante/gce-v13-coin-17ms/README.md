# A live 17 ms cutoff for minimum coins

At a 17 ms CPU limit, the registered Durante clock stopped the correct accumulator solver in flight in **all seven trials on both fresh Milan guests**. On each guest the independent native comparison accepted six of those seven submissions and timed out once. This reproduces six false timeouts per guest. The prespecified stronger claim of seven unanimous native accepts per guest did not hold. [Preregistration](https://github.com/seo-rii/aonohako/commit/5fff75b9ac7dcbe47ccb4ad782fdb3b4863f7186) · [All seven pairs at each deadline](results.json)

| CPU limit | Actual work-clock route on each guest | Native controls on each guest | False direct timeouts per guest |
| ---: | --- | --- | ---: |
| 16 ms | 7 in-flight TLE | 1 AC, 6 TLE | 1 |
| 17 ms | 7 in-flight TLE | 6 AC, 1 TLE | 6 |
| 18 ms | 7 native fallbacks, all AC | 7 AC | 0 |
| 3,000 ms | 7 direct AC | 7 AC | 0 |

The 17 ms native controls used 16.036–17.116 ms on primary and 15.876–17.711 ms on repeat. The generous native controls used 15.789–17.681 ms and 15.657–17.313 ms. The stable work-clock timeout coexists with real native variability around the deadline. Across both boots there were 28 direct in-flight timeouts at 16 and 17 ms combined, 14 of which had native AC. All 14 independent confirmations at 18 ms returned AC. Each guest issued 63 public HTTP requests for its 28 trials. [Primary request records and kernel trace](evidence/primary.tar.gz) · [Repeat request records and kernel trace](evidence/repeat.tar.gz)

## Why this specific case was selected

The earlier minimum-coins panel on target 2,750,059 used bounded deadlines of 9, 24, 36 and 72 ms. Every direct decision on those scheduled cutoffs agreed with native. Its repeat guest's separate generous-limit observations showed three native completions below 17 ms while the empirical lower work price predicted over 17 ms. We used that observation to select the follow-up case before starting either of the new guests. The repeat guest's three observations are selection data and are excluded from the new counts. [Earlier evidence](../gce-v13-coin-live/README.md) · [Frozen source and input](plan.json)

The registered static accumulator ELF, six denominations, expected output 684, v13 worker, compiler/runtime profile, clock binding, and exact lower and upper work prices are identical to that earlier study. Only the nominal deadline schedule and repetitions changed. A native control ran independently of every deciding request. At 18 ms the meter completed and deferred, triggering another ordinary native request with a distinct PID. The outer CPU and wall guards were 120 and 170 seconds. Both VMs were pinned to a single Milan core with SMT disabled. The instance and boot disk deletion checks returned HTTP 404 and the temporary keys were removed. [Resource identities and cleanup](evidence/infrastructure.json)

## Replay

Run in this directory with Python 3.11 or newer.

```sh
python3 -B -m unittest
python3 -B replay.py --verify
```

To also verify serialized public request bodies and executable bytes, rebuild from the exact preceding overlay with a fresh destination. This subset reuses the previous ELF and client byte for byte.

```sh
python3 -B prepare.py /path/to/coin-live-overlay.tar.gz /tmp/coin-17ms-overlay.tar.gz
python3 -B replay.py --verify --payload /tmp/coin-17ms-overlay.tar.gz
```
