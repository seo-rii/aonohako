import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from prefetch import prefetch


class PinnedFetchTests(unittest.TestCase):
    def test_retry_uses_the_sealed_pin_and_preserves_verified_cache(self):
        self.check_transfer(b"pinned", b"pinned")

    def test_rejected_asset_never_becomes_a_cache_entry(self):
        self.check_transfer(b"pinned", b"broken")

    def check_transfer(self, expected, body):
        requests = []

        class Endpoint(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                if len(requests) == 1:
                    self.send_error(500)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        with HTTPServer(("127.0.0.1", 0), Endpoint) as server, TemporaryDirectory() as directory:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                script = Path(directory) / "fetch_sdk.py"
                digest = hashlib.sha256(expected).hexdigest()
                source = (f"NAME = 'sdk.tar.gz'\nURL = 'http://127.0.0.1:{server.server_port}/release'\n"
                          f"EXPECTED_BYTES = {len(expected)}\nEXPECTED_SHA256 = '{digest}'\n"
                          "if __name__ == '__main__':\n    raise AssertionError('unexpected extraction')\n")
                script.write_text(source)
                archive = script.with_name("sdk.tar.gz")
                with (patch("sdk_archive.shutil.disk_usage", return_value=SimpleNamespace(free=4 << 30)),
                      patch("sdk_archive.time.sleep") as sleep):
                    if expected == body:
                        self.assertEqual(prefetch(script), digest)
                        self.assertEqual(archive.read_bytes(), expected)
                        self.assertEqual(prefetch(script), digest)
                    else:
                        with self.assertRaisesRegex(SystemExit, "SHA-256 mismatch"):
                            prefetch(script)
                        self.assertFalse(archive.exists())
                self.assertEqual(requests, ["/release", "/release"])
                sleep.assert_called_once_with(1)
                self.assertEqual(script.read_text(), source)
                self.assertFalse(list(Path(directory).glob("*.part")))
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
