# Two confirmed shortest-paths deadline errors

At **25 ms**, block-minimum Dijkstra (width 2048) finished within the native deadline in all six trials, while the public v13 work clock stopped all six in flight. At **39 ms**, ordered-set Dijkstra exceeded the native deadline in all six trials, while the clock completed with correct output and its upper-price check directly accepted all six. The two algorithms ran three times at each deadline on each of two new CPU1-pinned Milan guests. Both centers met the pre-registered requirement for a consistent direct misjudgment. [Frozen protocol](https://github.com/seo-rii/aonohako/commit/788230ecac0ac084e357801c3cc507ff3ad93b06) · [Full results](results.json)

| Graph and method | Limit | Clock route, six trials | Native AC / TLE | Incorrect direct verdicts |
| --- | ---: | --- | ---: | ---: |
| 18,017 vertices, block2048 | 24 ms | In-flight TLE | 4 / 2 | 4 false TLE |
| | **25 ms** | **In-flight TLE** | **6 / 0** | **6 false TLE** |
| | 26 ms | Native fallback | 6 / 0 | 0 |
| 28,517 vertices, ordered set | 38 ms | Native fallback | 0 / 6 | 0 |
| | **39 ms** | **Direct AC** | **0 / 6** | **6 false AC** |
| | 40 ms | Direct AC | 2 / 4 | 4 false AC |

The earlier panel's 32 registered cells passed on both boots. Its separate ample observations pointed to these two untested limits. This follow-up preserved the earlier prices, inputs, expected outputs, ELF digests and sealed controller/worker. Each guest tested both algorithms on both inputs. Each deadline had three independent native controls, three real clock requests and a fresh native rerun for each deferred request. The table shows the two targeted algorithm/input pairs. The full journal also includes the crossed pairs and 3,000 ms controls. The two guests sent 204 HTTP requests in total. [First graph panel](../gce-v13-paths-live/README.md) · [Request and runtime registration](registration.json)

The ample complete-work samples put block2048's lower-price estimate near 25.58 ms and the ordered-set upper-price estimate near 38.99 ms. These work counts were nearly constant across repetitions. The calibrated prices failed to bracket the observed native deadlines for both algorithms. The neighboring 24 and 40 ms trials also show why a mixed native boundary should be reported separately from unanimous paired disagreement. Over all 36 bounded trials per guest the hybrid used 5.24× and 5.20× the native control CPU, respectively. This graph policy fails qualification near both boundaries. Deployment continues to use native timing by default. [Primary receipts](evidence/primary.tar.gz) · [Repeat receipts](evidence/repeat.tar.gz)

## Reproduction

From this directory, rebuild the original overlay with its registered compiler (Debian 12 g++ 12.2.0) and use new destination paths.

```sh
python3 -B ../gce-v13-paths-live/prepare.py /tmp/paths-live-overlay.tar.gz
python3 -B cutoffs.py /tmp/paths-live-overlay.tar.gz /tmp/paths-cutoffs-overlay.tar.gz
python3 -B -m unittest -v
python3 -B verify_cutoffs.py --verify --payload /tmp/paths-cutoffs-overlay.tar.gz
```

The replay reconstructs the source panel, preselected centers, controls and guest execution traces. The overlay enables byte-for-byte checking of all HTTP request bodies. Both guests, their boot disks and temporary SSH keys were removed. [Infrastructure receipts](evidence/infrastructure.json)
