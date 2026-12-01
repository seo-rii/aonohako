"""Apply one scheduling mask to the sealed, serial HTTP measurement guest."""
import http.server
import json
import os
import urllib.request

import clock_bootstrap
from runtime_bootstrap import RuntimeServer


def choose_mask(original, mode):
    if mode == "default":
        return original
    if mode == "single":
        return {min(original)}
    raise ValueError("unregistered affinity mode")


class AffinityServer(RuntimeServer):
    def reply(self, status, data):
        if status == 200 and self.path in ("/identity", "/enroll", "/run"):
            result = json.loads(data)
            result["affinity_guest_sha256"] = os.environ["AFFINITY_GUEST_SHA256"]
            data = json.dumps(result).encode()
        super().reply(status, data)

    def handle_route(self, data):
        if self.path != "/run":
            return super().handle_route(data)
        worker = clock_bootstrap.worker
        if worker is None or worker.poll() is not None:
            return self.reply(409, b"{}")
        try:
            request = json.loads(data)
            if set(request) != {"case", "rep", "mode"}:
                raise ValueError("invalid scheduled trial")
            mode = request.pop("mode")
            original = os.sched_getaffinity(worker.pid)
            selected = choose_mask(original, mode)
            try:
                os.sched_setaffinity(worker.pid, selected)
                effective = os.sched_getaffinity(worker.pid)
                if effective != selected:
                    raise RuntimeError("worker affinity differs")
                # The sealed single-thread HTTP guest launches a new VM process.
                # Linux passes its parent's effective mask to the new process.
                query = urllib.request.Request(clock_bootstrap.CHILD + "/run", data=json.dumps(request).encode(),
                                               headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(query, timeout=100) as response:
                    row = json.load(response)
                if os.sched_getaffinity(worker.pid) != effective or set(row["affinity"]) != original:
                    raise RuntimeError("worker mask changed during collection")
            finally:
                os.sched_setaffinity(worker.pid, original)
            row.update(mode=mode, launch_affinity=sorted(effective))
            return self.reply(200, json.dumps(row).encode())
        except Exception as error:
            print(f"affinity trial failed: {error}", flush=True)
            return self.reply(500, b'{"error":"affinity trial failed"}')


if __name__ == "__main__":
    http.server.HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), AffinityServer).serve_forever()
