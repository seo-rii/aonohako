"""Exercise the common accounting operation and scope using only standard Linux tools."""
from hashlib import sha256
from http.server import HTTPServer
import json
import multiprocessing
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from guest import Handler, Panel


def digest(data):
    return sha256(data).hexdigest()


class GuestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "bin").mkdir()
        binary = self.root / "bin/cat"
        shutil.copy2("/bin/cat", binary)
        (self.root / "src").mkdir()
        script = self.root / "src/child.py"
        # The CPU threshold belongs to this test's child. The parent blocks in
        # waitpid until the child finishes, then forwards its fixed output.
        script.write_text("import os, time\npid=os.fork()\nif pid==0:\n"
                          "    stop=time.process_time()+0.12\n    while time.process_time()<stop: pass\n"
                          "    os._exit(0)\nos.waitpid(pid,0)\nprint('gold')\n")
        self.files = {"bin/cat": digest(binary.read_bytes()), "src/child.py": digest(script.read_bytes())}
        self.rows = []
        for case, args in (("native", ["bin/cat"]), ("interp", [sys.executable, "src/child.py"])):
            self.rows.append(dict(case=case, command=args, stdin="gold\n", expected_stdout="gold\n",
                                  program_sha256=self.files[args[-1]], input_sha256=digest(b"gold\n"),
                                  stdout_sha256=digest(b"gold\n")))
        self.write_panel()

    def write_panel(self):
        (self.root / "panel.json").write_text(json.dumps(dict(cases=self.rows, files=self.files)))

    def test_sealed_files_and_input_digests(self):
        self.rows[0]["stdin"] = "other input"
        self.write_panel()
        with self.assertRaisesRegex(ValueError, "input differs"):
            Panel(self.root)
        (self.root / "src/child.py").write_text("print('changed')")
        with self.assertRaisesRegex(ValueError, "changed panel file"):
            Panel(self.root)

    def test_http_measurements_and_refusal(self):
        panel = Panel(self.root)
        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.panel = panel
        with server:
            process = multiprocessing.get_context("fork").Process(target=server.serve_forever)
            process.start()
            try:
                addr = f"http://127.0.0.1:{server.server_address[1]}"
                with urlopen(addr + "/identity", timeout=5) as reply:
                    identity = json.load(reply)
                self.assertNotEqual(identity["instance_uuid"], Panel(self.root).identity["instance_uuid"])
                for i, name in enumerate(("native", "interp")):
                    req = Request(addr + "/run", data=json.dumps(dict(case=name, rep=i)).encode(), method="POST")
                    with urlopen(req, timeout=5) as reply:
                        row = json.load(reply)
                    self.assertEqual(row["instance_uuid"], identity["instance_uuid"])
                    self.assertEqual(row["ordinal"], i + 1)
                    self.assertEqual(row["program_sha256"], self.rows[i]["program_sha256"])
                    self.assertEqual(row["stdout_sha256"], self.rows[i]["stdout_sha256"])
                    self.assertEqual(row["cpu_ns"], row["user_ns"] + row["system_ns"])
                    if name == "interp":
                        self.assertEqual(row["executable_sha256"], digest(Path(sys.executable).read_bytes()))
                        self.assertGreaterEqual(row["cpu_ns"], 115_000_000)
                with self.assertRaises(HTTPError) as exc:
                    urlopen(Request(addr + "/run", data=b'{"case":"other","rep":0}'), timeout=5)
                self.assertEqual(exc.exception.code, 400)
            finally:
                process.terminate()
                process.join(5)
