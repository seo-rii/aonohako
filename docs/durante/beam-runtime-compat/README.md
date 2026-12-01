# Erlang/OTP 25 emulator compatibility

Can Durante collect the registered Erlang submissions with the same answers, exit status and a complete process tree? We ran the packaged BEAM JIT and the official OTP interpreter on identical bytecode, with a fresh native control for every metered run. The inputs exercise ranking, intervals, pairs, graph traversal and walks at three sizes. All 150 native controls produced the registered answers. [Enrolled cases and gold hashes](../cloud-run-managed-clock/registration.json)

| Durante package | Private UTS hostname | Metered JIT accepted | Metered interpreter correct output | Metered interpreter accepted |
| --- | --- | ---: | ---: | ---: |
| Sealed v13 | `beam-study` | 0/15 | 15/15 | 0/15 |
| Sealed v13 | `beam-study.invalid`, first run | 0/15 | 15/15 | 15/15 |
| Sealed v13 | `beam-study.invalid`, second run | 0/15 | 15/15 | 15/15 |
| Aonohako vendor | `beam-study` | 0/15 | 15/15 | 0/15 |
| Aonohako vendor | `beam-study.invalid` | 0/15 | 15/15 | 15/15 |

Acceptance required an exact stdout hash, exit 0, no watchdog, and a positive instruction total from the package's official collector with `valid`, `complete` and the fixed `x86-64-v2` CPUID profile. All 75 metered JIT runs exited with signal 11 and missed the expected output. The interpreter produced all 75 answers. The collector rejected the 30 single-label-hostname process trees for invalid terminal accounting. Changing only the private hostname in the protocol yielded complete trees for all 45 qualified-hostname interpreter runs. Sealed v13's two qualified-hostname runs differed in instructions by a median of 0.051% and a maximum of 0.464% across the 15 inputs, relative to the smaller count.

OTP 25 splits the hostname at the first dot during startup. On Linux its initialization can attempt a native hostname lookup when it has no domain, before reading the user inetrc. This gives a possible explanation for different helper activity. The observed outcomes establish a hostname dependency in this environment. They leave the cause of the rejected process trees and the JIT failure open. [OTP 25.2.3 initialization source](https://github.com/erlang/otp/blob/OTP-25.2.3/lib/kernel/src/inet_config.erl)

## Cost relative to the packaged JIT

On the same AMD EPYC 7B12 host we pinned fresh native launches to one logical CPU and recorded `wait4` user plus system CPU, including VM startup. We compared the median of seven executions per flavor and input, interleaving emulator order. All 210 executions produced the golden output. Interpreter/JIT CPU ratios ranged from 0.667 (walk, long) to 0.820 (intervals, long), with a median ratio of 0.710. Seven inputs fell below 0.70. Comparing a clock against a separately timed interpreter would therefore change the CPU reference enough to exceed the 30% target on those seven inputs. [Raw durations, answer hashes and per-input medians](native-cost.json)

The interpreter with a qualified hostname provides a reproducible environment for studying BEAM counters. Qualification of default Cloud Run grading still requires metering the actual image-owned runtime with correct answers and complete accounting, followed by comparison to native CPU time for that same runtime. This experiment ran on Linux under private UTS namespaces and supplies no Cloud Run measurements or scoring coefficients.

## Packages and replay

The sealed v13 package used Durante `6b4d74f248235f8f616aa5b8e151ca0db5a029de` and matches the earlier managed study's client, engine and launcher hashes. The separate vendor study used Aonohako main at `4e22d51779f9f483cf690cf690158d61656bf0f4`, whose Durante pin is `41743068ef9070b6e04195bf7822c5ee513660ff`. We built its release client from the vendored files, verified their digests and paired it with a cached release DynamoRIO core from the matching build recipe, source revision and two patch digests. Both studies use the same Erlang release tree, launcher, fixed CPUID and Durante process-following/REP settings. [Earlier package](../cloud-run-managed-clock/durante-observations.json) · [Build inputs and binary hashes](build-provenance.json)

Use a Durante checkout containing both revisions. From this directory run

```sh
git -C "$DURANTE_CHECKOUT" show 6b4d74f248235f8f616aa5b8e151ca0db5a029de:collect.py > /tmp/collect-beam-v13.py
git -C "$DURANTE_CHECKOUT" show 41743068ef9070b6e04195bf7822c5ee513660ff:collect.py > /tmp/collect-beam-vendor.py
python3 -B replay.py --package sealed --collector /tmp/collect-beam-v13.py
python3 -B replay.py --package vendor --collector /tmp/collect-beam-vendor.py
python3 -B -m unittest test_cost
```

Each enrollment contains stdout from every run and all available per-process JSONL journals, including those from failed executions. Replay checks the registered input, program and output hashes, calls the pinned upstream collector with the observed root PID, checks the recorded outcomes and recomputes the native CPU medians. [Sealed short](short/) · [Sealed qualified A](qualified-a/) · [Sealed qualified B](qualified-b/) · [Vendor short](vendor-short/) · [Vendor qualified](vendor-qualified/)

## Repeating the experiment

The Debian `erlang-base` package `1:25.2.3+dfsg-1+deb12u4` supplies the JIT. Build the official interpreter from the matching Debian source with GCC 12.2.0. From the unpacked OTP source directory run

```sh
export ERL_TOP="$PWD"
./configure --disable-jit --without-javac --without-wx --without-odbc --without-ssl --without-jinterface
make -C lib/erl_interface -j3 opt
make -j3 emulator FLAVOR=emu
```

Provide the resulting `bin/<target>/beam.emu` to `observe.py`. The script copies the packaged Erlang root into the trial directory, adds the interpreter there and checks the launcher and default JIT hashes. It requests the alternative through the supported `-emu_flavor emu` option and verifies `erlang:system_info(emu_flavor)` independently of the requested setting. Both flavors use `+S 1:1 +SDcpu 1 +SDio 1 -noshell`. [Erlang emulator options](https://www.erlang.org/docs/25/man/erl.html)

Repeat the command below with `label=beam-study` and `label=beam-study.invalid`. Use a fresh output directory each time. Set `PACKAGE` to `sealed` or `vendor`, `METER` to the matching package root and `COLLECTOR` to the corresponding file above. `OTP_ROOT` is the packaged Erlang installation, `INTERPRETER` is the built binary and `PAYLOAD` is the registered managed-panel archive. The hostname change is private to the new UTS namespace.

```sh
out=$(mktemp -d)
unshare --user --map-root-user --uts sh -c 'hostname "$1" && shift && exec "$@"' sh "$label" \
  python3 -B observe.py --hostname "$label" --package "$PACKAGE" --durante "$METER" \
  --collector "$COLLECTOR" --payload "$PAYLOAD" --erlang "$OTP_ROOT" --interpreter "$INTERPRETER" \
  --raw "$out/raw" --archive "$out/journals.tar.gz" --output "$out/results.json"
```

To repeat the native CPU controls on the same enrollment, use the copied installation containing both emulators.

```sh
unshare --user --map-root-user --uts sh -c 'hostname beam-study.invalid && exec "$@"' sh \
  python3 -B native_cost.py --erlang "$out/raw/erlang" --payload "$PAYLOAD" --output "$out/native-cost.json"
```
