"""Register the two live follow-ups suggested by the earlier graph panel's ample controls."""
import argparse
import gzip
import io
from pathlib import Path
import runpy
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / "gce-v13-paths-live"
sys.path.insert(0,str(ORIGINAL))
original = runpy.run_path(str(ORIGINAL/"replay.py"))
prepare = original["prepare"]
sha, read, encoded = prepare.sha, prepare.read, prepare.encoded
require = original["require"]


def derive():
    prior, prior_reg, _ = original["registered"]()
    proto = read(HERE/"protocol.json")
    history = read(ORIGINAL/"results.json")
    samples = {phase:{(r["size"],r["solver"]):r for r in phase_result["ample_intervals"]}
               for phase,phase_result in history.items()}
    plan = {k:prior[k] for k in ("runtime","controller","lower","upper","binding","policy")}
    plan.update(protocol=proto,binaries={s:prior["binaries"][s] for s in proto["solvers"]}, inputs={},
                parent_registration_sha256=original["REG"], parent_results_sha256=sha((ORIGINAL/"results.json").read_bytes()))
    for center in proto["centers"]:
        size,solver,ms = center["size"],center["solver"],center["limit_ms"]
        predicted = []
        for phase,population in samples.items():
            intervals = population[size,solver]["hypothetical_false_direct_ms"]
            interval = intervals.get(center["hypothesis"])
            if interval and interval[0] <= ms <= interval[1]:
                predicted.append(phase)
        expected = ["primary","repeat"] if center["hypothesis"] == "false_tle" else ["repeat"]
        require(sorted(predicted) == expected and ms not in prior["inputs"][size]["limits_ms"],"different source of the held-out center")
        plan["inputs"][size] = dict(prior["inputs"][size], limits_ms=[ms-1,ms,ms+1,proto["ample_ms"]])
    return plan,prior_reg


def build(overlay, destination):
    plan,parent = derive()
    write_registered_guest(overlay, destination, plan, parent, HERE)


def write_registered_guest(overlay, destination, plan, parent, folder):
    require(sha(overlay.read_bytes()) == parent["archive_sha256"],"different source overlay")
    required = ["guest.py","panel.py","coin_panel.py",*["bin/"+s for s in plan["protocol"]["solvers"]]]
    with tarfile.open(overlay) as src:
        payload = {k:src.extractfile(k).read() for k in required}
    require(all(sha(data) == parent["payload"][k] for k,data in payload.items()),"different original bytes")
    write_guest(payload, destination, plan, parent, folder)


def write_guest(payload, destination, plan, parent, folder):
    payload["plan.json"] = encoded(plan)
    with destination.open("xb") as raw, gzip.GzipFile(fileobj=raw,mode="wb",filename="",mtime=0) as gz, tarfile.open(fileobj=gz,mode="w|") as out:
        for name,data in sorted(payload.items()):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), (0o755 if name.startswith("bin/") else 0o644)
            out.addfile(info,io.BytesIO(data))
    proto = plan["protocol"]
    rows = sum(len(d["limits_ms"]) for d in plan["inputs"].values()) * len(proto["solvers"]) * proto["repetitions"]
    reg = dict(archive_sha256=sha(destination.read_bytes()),payload={k:sha(v) for k,v in payload.items()},
               base_archive_sha256=parent["base_archive_sha256"],base_files=parent["base_files"],expected_rows={".":rows})
    (folder/"plan.json").write_bytes(payload["plan.json"])
    (folder/"registration.json").write_bytes(encoded(reg))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original_overlay",type=Path)
    parser.add_argument("destination",type=Path)
    args = parser.parse_args()
    build(args.original_overlay,args.destination)
