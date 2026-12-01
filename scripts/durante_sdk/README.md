# Verified SDK archive downloads for runtime images

Each image builder verifies or materializes its selected Durante profile, then runs `prefetch.py` with that profile's `toolkit/fetch_sdk.py`. The prefetch reads the URL, archive name, expected size and SHA-256 from the verified source. The profile's own script subsequently verifies the same cache entry and performs its normal extraction and runtime build.

`sdk_archive.py` is a byte-for-byte copy of the upstream build helper. It retries transient transfer failures with bounded exponential backoff and publishes a cache entry only after verification. [Upstream source](https://github.com/seo-rii/durante/blob/5bc1eba5e0c4b849bade32e3b120f5beca68c06a/toolkit/sdk_archive.py) · [Durante license](../../third_party/durante/LICENSE)

Run `python3 -B -m unittest discover -s scripts/durante_sdk` to exercise the sealed-profile pins against a local HTTP server.
