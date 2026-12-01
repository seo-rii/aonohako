"""Price one completed submission/input from nine trusted worker receipts, using a common CPU clock."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from plan import LABELS


def estimate(rows):
    if len(rows)!=9:
        raise ValueError("nine completed executions are required")
    # These identities only establish that the same bytes were run everywhere.
    fields=("program_sha256","executable_sha256","input_sha256","stdout_sha256","guest_sha256","panel_sha256")
    for field in fields:
        ids={r.get(field) for r in rows}
        if len(ids)!=1 or not all(isinstance(v,str) and len(v)==64 and all(c in "0123456789abcdef" for c in v) for v in ids):
            raise ValueError(f"missing or different artifact: {field}")
    hosts=defaultdict(list)
    for r in rows:
        cpu=r["cpu_ns"]
        if (r["returncode"]!=0 or r["accounting"]!="linux_wait4_child_user_plus_system_us" or
                type(cpu) is not int or cpu<=0 or any(type(r[k]) is not int or r[k]<0 for k in ("user_ns","system_ns"))
                or cpu!=r["user_ns"]+r["system_ns"]):
            raise ValueError("requires completed native CPU receipts")
        hosts[r["cpu_model"]].append(r)
    if set(hosts)!=set(LABELS):
        raise ValueError("required CPU cohort unavailable")
    medians={}
    identities=set()
    for model,group in hosts.items():
        uuids={r["instance_uuid"] for r in group}
        if (len(group)!=3 or len(uuids)!=1 or not all(uuids) or identities & uuids
                or len({r["service"] for r in group})!=1 or len({r["revision"] for r in group})!=1
                or len({r["ordinal"] for r in group})!=3 or len({r["rep"] for r in group})!=3):
            raise ValueError("requires three distinct runs on one stable instance per cohort")
        medians[model]=median(r["cpu_ns"] for r in group)
        identities.update(uuids)
    return dict(cpu_ns=median(medians.values()),per_model_ns=medians,launches=len(rows))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path,help="JSONL containing nine unmodified trusted worker receipts")
    args=p.parse_args()
    try:
        with args.journal.open() as f:
            out=estimate([json.loads(line) for line in f])
        print(json.dumps(out,sort_keys=True))
    except (KeyError,ValueError,OSError) as e:
        p.exit(2,f"cannot compute a balanced clock: {e}\n")
