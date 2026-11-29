# Target CPU spent on repeated upper-clock crossings

When each registered HTTP request arrived for the first time, no previous result could help route it. With one rejudge of every request, **25 of the 98 registered candidate runs on each boot** repeated a verified clock crossing on a request with stable routes and verdicts. Those 25 first attempts consumed 22.45% and 22.48% of registered candidate target CPU. With two rejudges, the respective shares were 29.96% and 29.95%. These are retrospective CPU accounts for the repeated seven-case panel. The original controller executed every attempt. [Original experiment](../README.md) · [Machine-readable results](results.json)

| Visits per exact request | Registered candidate runs per boot | Proposed hits per boot | Hits on stable bodies per boot | First CPU on all confirmed hits, primary / repeat | First CPU on stable confirmed hits, primary / repeat | All registered candidate CPU, primary / repeat |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First use only | 49 | 0 | 0 | 0 / 0 ms | 0 / 0 ms | 3,471.6 / 3,504.8 ms |
| First use and one rejudge | 98 | 26 | 25 | 1,597.6 / 1,620.1 ms | 1,554.5 / 1,577.5 ms | 6,924.4 / 7,017.8 ms |
| First use and two rejudges | 147 | 52 | 50 | 3,192.2 / 3,255.0 ms | 3,106.6 / 3,169.9 ms | 10,368.1 / 10,582.3 ms |

The simulation starts with empty history on each boot. It follows the guest's actual candidate request order, including the reversed order on the repeat boot. Its key is the SHA-256 of the complete serialized public HTTP body within that boot's operator configuration. After the first observed measured clock crossing and native confirmation for that body, a subsequent identical request is marked as a proposed native-only run. A proposed hit never supplies a new training observation. A changed ELF, stdin, expected stdout, problem ID or limit has a different body. Each boot included 11 excluded bodies per visit, all of which went straight to native judging. They neither seed the history nor enter the cost denominator. [Frozen request identities](../registration.json) · [Validation of public calls and kernel execution traces](../replay_three.py)

On each boot, 26 of the 49 distinct registered bodies crossed on first use and 23 returned a direct verdict. Those 23 bodies remained misses on every visit. All 52 proposed hits on the three-visit schedule again crossed the measured clock. The stable column removes all hits for any digest with varying candidate routes, varying verdicts in either arm, or disagreement between arms anywhere across the two observed boots. The 14 ms minimum-coins accumulator is the only such body. Its independent native controls and confirmations include both AC and TLE. If a previously confirmed body later returns a direct verdict, the replay reports the changed route and assigns zero stable credit to that entire body. Future observations affect this audit classification only. [Per-visit totals and unstable cells](results.json)

The target CPU denominator sums the measured first attempt, when present, and final execution for every registered candidate. The numerator counts only the recorded CPU of confirmed first attempts on proposed hits. The ordinary judge would still run the submission afresh. Caller elapsed times include transport, execution setup, scheduling and both attempts. The recorded totals cannot establish what a native-only request would cost on that same trial. Production hit rates, CPU savings after lookup costs, and latency effects require a live comparison that preserves final verdicts and direct coverage. No policy or operator setting changes with this study.

## Reproduction

Run the following commands from this directory in an Aonohako checkout or complete source archive. The optional original three-problem payload also reconstructs the sealed HTTP bodies and the 18 submitted binaries.

```sh
python3 -B -m unittest -v
python3 -B replay.py --verify
python3 -B replay.py --verify --payload /path/to/shared-three.tar.gz
```
