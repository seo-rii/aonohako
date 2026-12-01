"""Populate the cache used by a verified, pinned Durante SDK build script."""
from pathlib import Path
import runpy
import sys

from sdk_archive import ensure_archive


def prefetch(fetch_script):
    script = Path(fetch_script).resolve(strict=True)
    pin = runpy.run_path(str(script))
    return ensure_archive(script.parent / pin["NAME"], pin["URL"], pin["EXPECTED_BYTES"], pin["EXPECTED_SHA256"])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: prefetch.py PATH/TO/toolkit/fetch_sdk.py")
    prefetch(sys.argv[1])
