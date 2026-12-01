"""Check mask inheritance and restoration for paired trials on a real Linux child."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


@contextmanager
def worker():
    script = """
import json, os, sys
for request in sys.stdin:
    child = os.fork()
    if child == 0:
        print(json.dumps(sorted(os.sched_getaffinity(0))), flush=True)
        os._exit(0)
    os.waitpid(child, 0)
"""
    with subprocess.Popen([sys.executable, "-u", "-c", script], text=True, stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as process:
        try:
            yield process
        finally:
            process.stdin.close()


class AffinityTest(unittest.TestCase):
    def setUp(self):
        common = SimpleNamespace(CHILD="http://localhost", worker=None)
        spec = importlib.util.spec_from_file_location("affinity_guest_test", Path(__file__).with_name("guest.py"))
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, clock_bootstrap=common, runtime_bootstrap=SimpleNamespace(RuntimeServer=BaseHTTPRequestHandler)):
            spec.loader.exec_module(self.module)
        self.common = common
        self.handler = object.__new__(self.module.AffinityServer)
        self.handler.path = "/run"
        self.responses = []
        self.handler.reply = lambda status, data: self.responses.append((status, json.loads(data)))

    def test_child_inherits_requested_mask_and_parent_is_restored_after_an_error(self):
        with worker() as proc:
            self.common.worker = proc
            original = os.sched_getaffinity(proc.pid)
            for mode in ("single", "default"):
                def receive(request, timeout):
                    self.assertEqual(json.loads(request.data), {"case": "input", "rep": 0})
                    proc.stdin.write("check\n")
                    proc.stdin.flush()
                    child_mask = json.loads(proc.stdout.readline())
                    self.assertEqual(set(child_mask), self.module.choose_mask(original, mode))
                    return io.BytesIO(json.dumps(dict(affinity=sorted(original))).encode())
                with patch.object(self.module.urllib.request, "urlopen", side_effect=receive):
                    self.handler.handle_route(json.dumps(dict(case="input", rep=0, mode=mode)).encode())
                status, result = self.responses[-1]
                self.assertEqual(status, 200)
                self.assertEqual(set(result["launch_affinity"]), self.module.choose_mask(original, mode))
                self.assertEqual(os.sched_getaffinity(proc.pid), original)
            with patch.object(self.module.urllib.request, "urlopen", side_effect=OSError("unavailable")):
                self.handler.handle_route(b'{"case":"input","rep":1,"mode":"single"}')
            self.assertEqual(self.responses[-1][0], 500)
            self.assertEqual(os.sched_getaffinity(proc.pid), original)
