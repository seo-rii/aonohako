"""Download and verify the pinned SDK release archive (Python 3.10+)."""
import errno
import hashlib
import http.client
import os
from pathlib import Path
import shutil
import socket
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request

RETRY_DELAYS = (1, 2, 4)


def _verify_stream(source, expected_bytes, expected_sha256, output=None, *, promised_length=False):
    # The runtime image also uses Python 3.10, which lacks hashlib.file_digest.
    checksum = hashlib.sha256()
    size = 0
    while block := source.read(1024 * 1024):
        size += len(block)
        if size > expected_bytes:
            raise SystemExit("SDK asset size does not match the pinned GitHub release")
        checksum.update(block)
        if output is not None:
            output.write(block)
    if size != expected_bytes:
        if promised_length:
            # HTTPResponse.read(n) can return EOF without raising IncompleteRead.
            raise http.client.IncompleteRead(b"", expected_bytes - size)
        raise SystemExit("SDK asset size does not match the pinned GitHub release")
    digest = checksum.hexdigest()
    if digest != expected_sha256:
        raise SystemExit("SDK SHA-256 mismatch")
    return digest


def _transient(error):
    if isinstance(error, urllib.error.HTTPError):
        return error.code in (408, 429, 500, 502, 503, 504)
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    if isinstance(error, socket.gaierror):
        return error.errno == socket.EAI_AGAIN
    return (isinstance(error, (TimeoutError, ConnectionError, ssl.SSLEOFError, http.client.IncompleteRead))
            or isinstance(error, OSError) and error.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH))


def _download_archive(archive, url, expected_bytes, expected_sha256):
    with urllib.request.urlopen(url, timeout=120) as response:
        length = response.headers.get("Content-Length")
        if length is not None and length.strip() != str(expected_bytes):
            raise SystemExit("SDK asset size does not match the pinned GitHub release")
        descriptor, name = tempfile.mkstemp(prefix=archive.name + ".", suffix=".part", dir=archive.parent)
        temporary = Path(name)
        try:
            with os.fdopen(descriptor, "wb") as output:
                digest = _verify_stream(response, expected_bytes, expected_sha256, output,
                                        promised_length=length is not None)
            temporary.replace(archive)
            return digest
        finally:
            temporary.unlink(missing_ok=True)


def ensure_archive(path: Path, url: str, expected_bytes: int, expected_sha256: str) -> str:
    """Use a verified cache entry or atomically publish the validated release asset."""
    archive = Path(path)
    if archive.exists():
        if archive.stat().st_size != expected_bytes:
            raise SystemExit("SDK asset size does not match the pinned GitHub release")
        with archive.open("rb") as source:
            return _verify_stream(source, expected_bytes, expected_sha256)
    if shutil.disk_usage(archive.parent).free < 3 * 1024**3:
        raise SystemExit("Need at least 3 GiB free for the SDK download/extraction")
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            return _download_archive(archive, url, expected_bytes, expected_sha256)
        except (OSError, http.client.IncompleteRead) as error:
            if isinstance(error, urllib.error.HTTPError):
                error.close()
            if not _transient(error) or attempt == len(RETRY_DELAYS):
                raise
            delay = RETRY_DELAYS[attempt]
            print(f"Transient SDK download failure ({error}); retrying in {delay}s", file=sys.stderr, flush=True)
            time.sleep(delay)
