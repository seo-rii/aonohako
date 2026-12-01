"""Build the auxiliary bundle from the pinned Debian OTP package and Node binary."""
import argparse
import gzip
from hashlib import sha256
from pathlib import Path
import subprocess
import tarfile
import tempfile

ERLANG_DEB = "71731cddaf081836028de905052c69135a4d288fa804fdae5982ea83bf5b8b61"
NODE_BIN = "8142d37c6f2f372ef040419e7a111a6baf17df89f8078d02447d6c639ae20c1d"


def build(erlang_deb, node_bin, output):
    for path, digest in ((erlang_deb, ERLANG_DEB), (node_bin, NODE_BIN)):
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"unexpected source bytes: {path.name}")
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["dpkg-deb", "-x", erlang_deb, tmp], check=True)
        otp = Path(tmp) / "usr/lib/erlang"
        files = {"erlang/" + str(p.relative_to(otp)): p for p in otp.rglob("*") if p.is_file()}
        files["node/bin/node"] = node_bin
        with output.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=5, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w|") as tar:
                for name, path in sorted(files.items()):
                    info = tarfile.TarInfo(name)
                    info.size = path.stat().st_size
                    info.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
                    with path.open("rb") as src:
                        tar.addfile(info, src)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("erlang_deb", "node_bin", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    build(args.erlang_deb, args.node_bin, args.output)
