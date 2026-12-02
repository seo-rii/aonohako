"""Build the product study's sealed inputs and fixed acceptance protocol."""
import argparse
import json
from pathlib import Path

import packet


IMAGE = "asia.gcr.io/hancomac/aonohako-jungol@sha256:4300ef9276d94a8fd549e8720c6e47f950829dd8c661bd5a6c51082de3a57f77"
SERVER_HEADS = ("70b4c24c1c4892b232eec660de3dc32430deddb3", "4aab494ebe1fd3a89e50e74fce117100ce722459")
SDK_HEAD = "f3d7c729b235cf6a9834ca47bf879e145dee62f5"


def save(args):
    cases = packet.cases_for_panel(args.panel, args.aonohako)
    output = Path(__file__).resolve().parent
    targets = output / "targets.tar.gz"
    packet.write_packet(cases, targets)
    fingerprints = {name + "_sha256": packet.digest((output / name).read_bytes()) for name in ("packet.py", "bootstrap.py")}
    collectors = ("cloud_collect_py_sha256", "gce_gce_guest_py_sha256", "gce_contract_py_sha256", "gce_guest_sh_sha256")
    reg = {
        "image": IMAGE, "server_commit": SERVER_HEADS[0], "server_sources": list(SERVER_HEADS), "server_tree": args.tree,
        "server_sha256": packet.digest(args.server.read_bytes()), "sdk_commit": SDK_HEAD,
        "calibration_panel_sha256": packet.digest(args.calibration_panel.read_bytes()),
        "runtime_bundle_sha256": packet.digest(args.runtime.read_bytes()),
        "erlang_fallback": 'The same registered bundle is copied into /usr/lib/erlang when absent; missing erl and erlc are linked into /usr/local/bin. The registered calibration tree remains intact.',
        "node_fallback": 'If Node is absent from the compile sandbox PATH, copy the registered executable to /usr/local/bin/node on both environments.',
        "durante_panel_sha256": packet.DURANTE_KIT, "targets_sha256": packet.digest(targets.read_bytes()),
        "packet_sha256": fingerprints["packet.py_sha256"], "bootstrap_sha256": fingerprints["bootstrap.py_sha256"],
        **{name: packet.digest(path.read_bytes()) for name, path in zip(collectors, args.collectors, strict=True)},
        "runtime_profile": "standard-v1", "profile": "standard-v1", "clock": "component-v1",
        "workers": 5, "cloud_repeats": 3, "gce_repeats": 7, "control_count": 24,
        "accepted_limit_ms": 6000, "raw_watchdog_ms": 12000, "memory_mb": 1536, "wall_time_ms": 30000,
        "stdout_capture_bytes": 2 << 20, "stdout_execution_bytes": 2 << 20, "absolute_error_limit_percent": 30, "case_order": sorted(cases), "cases": packet.case_manifest(cases),
        "cloud": {"region": "asia-northeast3", "cpu": 1, "memory": "2Gi", "generation": 2, "max_instances": 1,
                  "concurrency": 1, "boost": False, "replace_workers": False, "compile_before_other_workers": True},
        "gce": {"zone": "asia-northeast3-a", "machine": "n2d-standard-4", "cpu_model": "AMD EPYC 7B13",
                "pinned_cpu": 1, "threads_per_core": 1, "policy": "ordinary"},
        "diagnostics": [
            {"case": "pypy-contest-kmp", "kind": "wrong-answer", "threshold_ms": 6000},
            {"case": "jvm-subset-sum-extended", "kind": "completed-over-limit", "threshold_ms": 1},
            {"case": "pypy-subset-sum-extended", "kind": "native-watchdog", "threshold_ms": 1, "raw_watchdog_ms": 5},
        ],
    }
    with (output / "registration.json").open("x") as file:
        json.dump(reg, file, sort_keys=True, indent=2)
        file.write("\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--targets-only", type=Path, help="derive the registered content archive at this path")
    for name in ("panel", "aonohako", "server", "calibration-panel", "runtime"):
        cli.add_argument("--" + name, type=Path, required=name in ("panel", "aonohako"))
    cli.add_argument("--tree")
    cli.add_argument("--collectors", type=Path, nargs=4)
    args = cli.parse_args()
    if args.targets_only:
        packet.write_packet(packet.cases_for_panel(args.panel, args.aonohako), args.targets_only)
    else:
        if not all((args.tree, args.collectors, args.server, args.calibration_panel, args.runtime)):
            cli.error("a new registration requires the server tree, collectors, and runtime artifacts")
        save(args)
