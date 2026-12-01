"""Package registered regular files and the HTTP guest with deterministic gzip/tar metadata."""
import argparse
import gzip
from io import BytesIO
import json
from pathlib import Path
import tarfile


def pack(root, output):
    manifest = json.loads((root/"panel.json").read_bytes())
    files = {path:root/path for path in manifest["files"]}
    files.update({"panel.json":root/"panel.json", "guest.py":Path(__file__).with_name("guest.py")})
    with output.open("wb") as f, gzip.GzipFile(fileobj=f,filename="",mode="wb",mtime=0) as gzipper:
        with tarfile.open(fileobj=gzipper,mode="w") as tar:
            for name,path in sorted(files.items()):
                data = path.read_bytes()
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o755 if name.startswith("bin/") else 0o644
                tar.addfile(info,BytesIO(data))


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("output",type=Path)
    opts=cli.parse_args()
    pack(opts.root,opts.output)
