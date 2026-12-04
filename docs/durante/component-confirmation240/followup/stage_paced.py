"""Prepare a separate paced operator while keeping the completed study immutable."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from recovery import TRANSPORT_POLICY


HERE = Path(__file__).resolve().parent
ASSETS = (
    "aonohako-server", "objects.git", "sdk", "sdk-commit", "panel.tar.gz", "runtime.tar.gz",
    "fixed-price-sha256", "packetdir", "negative-dir", "diagnostic-dir",
)


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError("the sealed source no longer matches the paced adapter")
    return source.replace(before, after)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def stage(source, destination, output):
    source, destination, output = (p.resolve() for p in (source, destination, output))
    if not output.is_dir() or any(output.iterdir()):
        raise ValueError("use an empty output directory for the new study")
    if destination.exists() or source in destination.parents:
        raise ValueError("use a new operator directory outside the completed study")
    bindings = json.loads((source / "cloud-sources.json").read_bytes())
    if any(Path(name).name != name or digest(source / name) != sha for name, sha in bindings.items()):
        raise ValueError("original operator sources do not match their binding")
    runner = replace_once(
        (source / "run.py").read_text(),
        "    m.HTTPWorker=HTTPWorker\n",
        """    from pace import PacedOpener
    from recovery import recover_rejected

    class PacedWorker(HTTPWorker):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.opener = PacedOpener(self.opener)

    m.HTTPWorker=PacedWorker
""",
    )
    runner = replace_once(runner, "    from supplemental import bind\n",
                          """    from supplemental import bind
    from recovery import TRANSPORT_POLICY
    assert prereg["cloud_transport_policy"] == TRANSPORT_POLICY
""")
    runner = replace_once(
        runner, "            collect_suite(suite, entries, workers, openers)\n",
        """            collect_suite(suite, entries, workers, openers)
        recover_rejected(workers, rows, openers)
""",
    )
    capture = replace_once((source / "capture.py").read_text(),
                           "from io import BytesIO\n", "from io import BytesIO\nfrom pace import rate_limit_receipt\n")
    capture = replace_once(capture, "            started=time.monotonic_ns()\n",
        """            entered = started = time.monotonic_ns()
            def note_wire_start(stamp):
                nonlocal started
                started = stamp
""")
    capture = replace_once(capture, "with self.opener.open(req,timeout=timeout) as response:",
                           "with self.opener.open(req,timeout=timeout,on_start=note_wire_start) as response:")
    capture = replace_once(capture, '                    row["http_status"]=e.code\n',
        """                    row["http_status"]=e.code
                    if e.code == 429:
                        row.update(rate_limit_receipt(e))
""")
    capture = replace_once(capture, '                row["elapsed_ns"]=time.monotonic_ns()-started\n',
        """                row["elapsed_ns"]=time.monotonic_ns()-started
                row["pace_wait_ns"]=started-entered
                row["wire_started_ns"]=started
""")

    with TemporaryDirectory(prefix=".paced-operator-", dir=destination.parent) as tmp:
        staged = Path(tmp)
        (staged / "logdir").write_text(str(output) + "\n")
        (staged / "run.py").write_text(runner)
        (staged / "capture.py").write_text(capture)
        for name in ("pace.py", "recovery.py"):
            shutil.copyfile(HERE / name, staged / name)
        for name in bindings.keys() - {"run.py", "capture.py"}:
            shutil.copyfile(source / name, staged / name)
        for name in ASSETS:
            path = source / name
            (staged / name).symlink_to(path.resolve(strict=True), target_is_directory=path.is_dir())
        updated = {}
        for name in sorted(bindings.keys() | {"pace.py", "recovery.py"}):
            if name.endswith(".py"):
                compile((staged / name).read_bytes(), name, "exec")
            updated[name] = digest(staged / name)
        (staged / "cloud-sources.json").write_text(json.dumps(updated, indent=2, sort_keys=True) + "\n")
        (staged / "transport-policy.json").write_text(json.dumps(TRANSPORT_POLICY, indent=2, sort_keys=True) + "\n")
        destination.mkdir(mode=0o700)
        try:
            staged.rename(destination)
        except OSError:
            destination.rmdir()
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("source", "destination", "output"):
        parser.add_argument(argument, type=Path)
    stage(**vars(parser.parse_args()))
