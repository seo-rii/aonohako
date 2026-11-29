"""Ordinary graph requests and their order, shared by the guest and replay."""
from pathlib import Path
import re

from coin_panel import environment, request



def schedule(plan, phase):
    cells = plan["protocol"]["cells"]
    arms = plan["protocol"]["arms"]
    if phase == "repeat":
        cells, arms = cells[::-1], arms[::-1]
    for rep in range(plan["protocol"]["repetitions"]):
        for i,cell in enumerate(cells[rep:]+cells[:rep]):
            offset = (rep+i)%len(arms)
            for arm in arms[offset:]+arms[:offset]:
                yield rep,cell,arm


def environment_for(operator, plan, arm, public):
    price = plan["models"]["old" if arm == "native" else arm]
    config = dict(plan,**price)
    env = environment(operator,config,public)
    if public and arm != "native":
        env.update(AONOHAKO_DURANTE_JUDGE_AUTO="on",AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT="on")
    return env


def ordinary(plan,cell,artifact):
    return request(plan,[0,*cell],artifact,"native")


def attempts(events):
    current = None
    paths = []
    for line in events:
        match = re.search(r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+)",line)
        if not match:
            raise ValueError("malformed exec trace")
        cpu,path,pid = match.groups()
        name = Path(path).name
        if name not in {"server","drrun","libdynamorio.so","Main"}:
            continue
        if int(cpu) != 1:
            raise ValueError("execution left CPU1")
        if name == "server":
            if path != "/opt/durante/server":
                raise ValueError("unexpected target runner")
            current = (pid,[])
            paths.append(current)
        if current is None or current[0] != pid:
            raise ValueError("target pid differs from runner")
        current[1].append(name)
    if len({pid for pid,_ in paths}) != len(paths):
        raise ValueError("attempt PID was reused")
    kinds = []
    for _,names in paths:
        if names == ["server","drrun","libdynamorio.so"]:
            kinds.append("measured")
        elif names == ["server","Main"]:
            kinds.append("native")
        else:
            raise ValueError("unexpected target exec chain")
    return kinds
