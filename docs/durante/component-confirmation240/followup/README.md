# Paced Cloud Run follow-up operator

Use this separate operator for a future measured study. It keeps the prior acquisition and scoring receipts intact and works with the pinned historical SDK. Each enrolled worker shares one pacer across its SDK, supplemental and diagnostic requests. The minimum interval between native execute or compile request starts is 1,111,111,112 ns, which allows at most 54 starts in a rolling minute. Discovery and calibration calls do not consume that interval.

```sh
python3 -B stage_paced.py /path/to/sealed-baseline /path/to/new-operator /path/to/empty-output
python3 -B -m unittest discover -s . -p 'test_*.py'
```

Use the new `cloud-sources.json` for the follow-up registration's `collector_sources` field and `transport-policy.json` for `cloud_transport_policy`. Bind a fresh registration before any enrollment. Asset symlinks avoid copying the frozen SDK, executables or packet. No cloud resources are created by the staging or check commands.

Measured SDK launches use one wire attempt each. The primary HTTP journal captures the first status even when it is 429. It also records pacing wait separately from wire duration and captures the response digest and a bounded, allowlisted 429 error code when available. An unavailable first ordinary attempt remains unavailable.

After the positive block and supplemental sets finish, the collector may retry up to 20 primary case/slot pairs that returned 429, prioritizing slot zero. It honors Retry-After in seconds or HTTP-date form. The allowance is two actual requests per pair, up to 15 seconds of waiting per attempt and 120 seconds to schedule diagnostics. A retry skipped for a budget reason is recorded separately from a wire attempt. A wait that cannot fit its bound is skipped instead of shortening the server delay. The per-attempt socket timeout is also capped at 15 seconds.

Each diagnostic request uses the exact original wire bytes and the same bound worker identity. Attempts and skips go to `rate-limit-diagnostic-http.jsonl.gz` with the original primary ordinal. Keep this journal separate from the primary CPU gate and first ordinary comparator.

The [earlier acquisition results and RSS replay](../results/) record the
baseline to compare against in the paced follow-up.
The original study's [six-target audited scorer](../results/README.md#qualification-with-audited-observations)
applies its sealed 240/240 timing criterion and checks all 48 required
negative verdict observations.
