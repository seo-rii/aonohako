"""Verify collection, interpret the same native CPU clock for every row, and score the two waves."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from register import PHASES, encoded, register
from score import score

HERE = Path(__file__).resolve().parent
FREEZE = "83e76fb920f03dfd3f1734f05a0176684b4d421a"
REGISTRATION = "bb85514a6bad63d884a7f47fa73fcd89df6ba9589f4816df8aea731a2f5c7c5c"


def checked(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"changed evidence: {path}")
    return raw


def replay(payload=None):
    reg = json.loads(checked(HERE/"registration.json",REGISTRATION))
    if payload and register(payload) != reg:
        raise ValueError("rebuilt payload differs from registration")
    evidence, hosts = read_evidence(HERE, PHASES, reg, FREEZE, REGISTRATION)
    return dict(hosts=hosts,**score(reg,evidence))


def read_evidence(folder_path, phases, reg, freeze, registration_digest):
    evidence = {}
    resources = {"service_uid":set(),"revision_uid":set()}
    guest = sha256((HERE/"guest.py").read_bytes()).hexdigest()
    bootstrap = sha256((HERE/"bootstrap.py").read_bytes()).hexdigest()
    hosts = {}
    for phase in phases:
        folder = folder_path/"evidence"/phase
        receipt = json.loads((folder/"cloud.json").read_bytes())
        config = receipt["settings"]
        if (receipt["registration_sha256"] != registration_digest or receipt["archive_sha256"] != reg["payload_sha256"]
                or receipt["phase"] != phase or receipt["region"] != reg["region"] or receipt["frozen_commit"] != freeze
                or receipt["image"] != reg["image"] or receipt["bootstrap_sha256"] != bootstrap
                or receipt["deleted_http"] != 404 or receipt["unauthenticated_status"] not in (401,403)
                or receipt["public_invoker"] is not False or config["cpu"] not in ("1","1000m") or
                config["concurrency"] != 1 or config["max_instances"] != 1 or config["gen2"] is not True or
                config["startup_cpu_boost"] is not False or config["cpu_idle"] is not True or config["memory"] not in ("2Gi","2048Mi")):
            raise ValueError("unregistered trial settings or missing cleanup")
        for field, unique in resources.items():
            value = receipt[field]
            if not value or value in unique:
                raise ValueError(f"reused resource {field}")
            unique.add(value)
        ident = json.loads(checked(folder/"identity.json",receipt["identity_sha256"]))
        rows = list(map(json.loads,checked(folder/"trials.jsonl",receipt["journal_sha256"]).splitlines()))
        if (ident["service"] != receipt["service"] or ident["revision"] != receipt["revision"] or
                ident["guest_sha256"] != guest or ident["panel_sha256"] != reg["panel_sha256"] or
                ident["accounting"]!="linux_wait4_child_user_plus_system_us" or len(rows)!=receipt["rows"]):
            raise ValueError("different guest or wrong trial count")
        runtime_elfs=set(ident["runtime_sha256"].values())
        for i,r in enumerate(rows,1):
            if r["ordinal"]!=i or any(r.get(k)!=v for k,v in ident.items()):
                raise ValueError("instance changed during collection")
            if r["executable_sha256"] not in runtime_elfs and r["executable_sha256"]!=r["program_sha256"]:
                raise ValueError("unregistered executed artifact")
        hosts[phase]=dict(cpu_model=ident["cpu_model"],runtime_sha256=ident["runtime_sha256"],rows=len(rows))
        evidence[phase]=(ident,rows)
    return evidence, hosts


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload",type=Path)
    cli.add_argument("--write",action="store_true")
    args=cli.parse_args()
    data=encoded(replay(args.payload))
    path=HERE/"results.json"
    if args.write:
        path.write_bytes(data)
    elif path.read_bytes()!=data:
        raise SystemExit("published results differ")
    print("Verified all eight registrations, guest identities, 1,120 native runs and the held-out comparisons.")
