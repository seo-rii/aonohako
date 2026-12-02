"""Capture the target-v1 SDK's decisions and the corresponding native HTTP receipts."""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from threading import Lock
import time
from urllib.parse import urlsplit

from aonohako.component import ComponentFleetClock
from aonohako.fleet import FleetUnavailable
from aonohako.http_fleet import INSTANCE, _terminal
from aonohako.threshold_vote import TimingUnavailable


def digest(raw):
    return sha256(raw).hexdigest()


def save(directory, name, value):
    dest = directory / name
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, sort_keys=True) + "\n")
    tmp.replace(dest)


def capture(directory, workers, cases, reg, packet, artifacts):
    clients = []
    instances = tuple(row["instance"] for _,row in workers)
    assert len(workers)==len(set(instances))==5
    save(directory, "enrollment.json",[dict(meta,cohort="fresh") for _,meta in workers])
    phase="warmup"
    counters=defaultdict(int)
    lock=Lock()
    seq=0
    class Record:
        def __init__(self,slot,opener):
            self.slot,self.opener=slot,opener
        def open(self,req,timeout):
            nonlocal seq
            path=urlsplit(req.full_url).path
            start=time.monotonic_ns()
            with self.opener.open(req,timeout=timeout) as res:
                raw=res.read((32 << 20)+1)
                headers,code=res.headers,res.status
            assert len(raw)<=(32 << 20)
            sent=req.data or b""
            obj=json.loads(sent) if sent else None
            expected={k.lower():v for k,v in req.header_items()}.get(INSTANCE.lower())
            observed=headers.get(INSTANCE)
            row=dict(slot=self.slot,phase=phase,cohort="fresh",path=path,block=None if phase=="warmup" else 0,
                rep=None,mode="parallel",expected_instance=expected,response_instance=observed,
                http_status=code,request_sha256=digest(sent),response_sha256=digest(raw),
                elapsed_ns=time.monotonic_ns()-start)
            assert observed==instances[self.slot]
            assert expected==(None if path=="/internal/worker-instance" else instances[self.slot])
            if path=="/internal/clock-probes":
                assert phase=="warmup" and code==200
                row["body"]=json.loads(raw)
            elif path=="/execute":
                assert phase in cases and code==200
                term=_terminal(BytesIO(raw))
                assert obj["limits"]["time_ms"]==reg["raw_watchdog_ms"]
                answer=term.get("stdout")
                delivered=answer.encode() if isinstance(answer,str) else None
                row.update(stdin_sha256=digest(obj["stdin"].encode()),raw_limit_ms=obj["limits"]["time_ms"],
                    stdout_bytes=len(delivered) if delivered is not None else None,
                    stdout_sha256=digest(delivered) if delivered is not None else None,
                    expected_stdout_sha256=digest(obj["expected_stdout"].encode()),
                    output_matches_oracle=delivered==cases[phase]["expected"],
                    terminal={k:term[k] for k in ("status","verdict_source","exit_code","cpu_time_ns","cpu_accounting","reason") if k in term})
                assert row["stdin_sha256"]==digest(cases[phase]["input"]) and row["expected_stdout_sha256"]==digest(cases[phase]["expected"])
                assert packet.artifact_digests(cases[phase],obj["binaries"])==packet.artifact_digests(cases[phase],artifacts[phase])
            else:
                assert path=="/internal/worker-instance" and code==204
            with lock:
                seq += 1
                row["ordinal"]=seq
                key=(phase,path,self.slot)
                if path=="/execute": row["rep"]=counters[key]
                counters[key]+=1
                journal.write(json.dumps(row,separators=(",",":"))+"\n");journal.flush()
            if path=="/execute" and row["terminal"]["status"]=="Accepted":
                assert row["output_matches_oracle"]
            stream=BytesIO(raw);stream.headers=headers;stream.status=code
            return stream
    for slot,(worker,meta) in enumerate(workers):
        assert meta["slot"]==slot
        worker.opener=Record(slot,worker.opener);clients.append(worker)
    clock=ComponentFleetClock(clients,raw_watchdog_ms=reg["raw_watchdog_ms"],max_restarts=0,parallel_workers=True,clock="component-target-v1")
    decisions=[]
    with (directory/"http.jsonl").open("x") as journal:
        start=time.monotonic_ns()
        with clock._lock:
            assert clock._snapshot()==instances
            scales=[clock._profile(slot,who) for slot,who in enumerate(instances)]
            assert clock._snapshot()==instances
        save(directory, "warmup.json",dict(cohort="fresh",elapsed_ns=time.monotonic_ns()-start))
        assert all(counters["warmup","/internal/clock-probes",s]==1 for s in range(5))
        for phase in reg["case_order"]:
            req=packet.execute_request(phase,cases[phase],artifacts[phase],limit_ms=reg["accepted_limit_ms"])
            start=time.monotonic_ns()
            row=dict(case=phase,cohort="fresh",block=0,clock="component-target-v1",original_request_sha256=packet.fingerprint(req))
            try:
                result=clock.judge(req,reg["accepted_limit_ms"],report_time=True)
                assert result.instances==instances and result.scales==tuple(scales)
                assert result.restarts==0 and result.launches==15
                assert all(counters[phase,"/execute",s]==3 for s in range(5))
                row.update(status=result.status,within_limit=result.within_limit,reference_cpu_ns=result.reference_cpu_ns.as_integer_ratio(),
                           launches=result.launches,restarts=result.restarts,instances=list(instances))
            except (TimingUnavailable,FleetUnavailable) as e:
                row.update(status="Unavailable",reason=type(e).__name__,reference_cpu_ns=None,
                           launches=sum(counters[phase,"/execute",s] for s in range(5)),instances=list(instances))
                assert tuple(w.identity() for w in clients)==instances
            row["elapsed_ns"]=time.monotonic_ns()-start
            decisions.append(row)
            save(directory, "block-decisions.json",decisions)
    assert len(decisions) == len(reg["case_order"])
    print("Completed",len(decisions),"SDK decisions with",sum(x["launches"] for x in decisions),"target launches",flush=True)


