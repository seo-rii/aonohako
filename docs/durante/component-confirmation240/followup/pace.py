"""Space chargeable requests to one private worker in a repeatable study."""

from datetime import timezone
from email.utils import parsedate_to_datetime
import hashlib
from http.client import HTTPException
import json
from threading import Lock
from time import monotonic_ns, sleep, time_ns
from urllib.parse import urlsplit


NANOSECONDS_PER_SECOND = 1_000_000_000
WINDOW_NS = 60 * NANOSECONDS_PER_SECOND
REQUESTS_PER_MINUTE = 54
START_INTERVAL_NS = (WINDOW_NS + REQUESTS_PER_MINUTE - 1) // REQUESTS_PER_MINUTE
CHARGEABLE_PATHS = frozenset({"/execute", "/compile"})


class PacedOpener:
    """Share one start cadence between the SDK and supplemental runs on a slot."""

    def __init__(self, opener, *, now=monotonic_ns, wait=sleep):
        self.opener = opener
        self.now = now
        self.wait = wait
        self.lock = Lock()
        self.next_start_ns = 0

    def open(self, request, *args, on_start=None, deadline_ns=None, **kwargs):
        if urlsplit(request.full_url).path not in CHARGEABLE_PATHS:
            return self._open(request, args, kwargs, on_start, deadline_ns)
        with self.lock:
            while self.now() < self.next_start_ns:
                if deadline_ns is not None and self.next_start_ns >= deadline_ns:
                    raise TimeoutError("worker pacing would exceed the retry deadline")
                self.wait(max(0, self.next_start_ns - self.now()) / NANOSECONDS_PER_SECOND)
            return self._open(request, args, kwargs, on_start, deadline_ns, charge=True)

    def _open(self, request, args, kwargs, on_start, deadline_ns, *, charge=False):
        now = self.now()
        if deadline_ns is not None:
            remaining = deadline_ns - now
            if remaining <= 0:
                raise TimeoutError("retry deadline passed before the request started")
            kwargs["timeout"] = min(kwargs.get("timeout", float("inf")), remaining / NANOSECONDS_PER_SECOND)
        if charge:
            self.next_start_ns = now + START_INTERVAL_NS
        if on_start is not None:
            on_start(now)
        return self.opener.open(request, *args, **kwargs)


def retry_after_ns(header, received_wall_ns):
    """Parse a Retry-After delta in seconds or absolute HTTP-date."""
    if not isinstance(header, str) or len(header) > 80 or not header.isascii():
        return None
    value = header.strip()
    if value.isdecimal():
        return int(value) * NANOSECONDS_PER_SECOND
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            return None
        epoch_seconds = int(date.astimezone(timezone.utc).timestamp())
    except (OverflowError, TypeError, ValueError):
        return None
    return max(0, epoch_seconds * NANOSECONDS_PER_SECOND - received_wall_ns)


def rate_limit_metadata(error, *, now=monotonic_ns, wall=time_ns):
    return dict(rate_limit_received_ns=now(),
                retry_after_ns=retry_after_ns(error.headers.get("Retry-After") if error.headers else None, wall()))


def rate_limit_receipt(error):
    """Record bounded diagnostic metadata without storing an arbitrary HTTP error body."""
    result = rate_limit_metadata(error)
    try:
        with error:
            body = error.read(4097)
    except (HTTPException, OSError):
        result["rate_limit_response_unavailable"] = True
        return result
    result["rate_limit_response_truncated"] = len(body) > 4096
    if len(body) <= 4096:
        result["rate_limit_response_sha256"] = hashlib.sha256(body).hexdigest()
        try:
            problem = json.loads(body)
        except (UnicodeError, ValueError):
            problem = None
        code = problem.get("error") if isinstance(problem, dict) else None
        if isinstance(code, str) and code and len(code) <= 64 and all(
            c in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in code
        ):
            result["rate_limit_error_code"] = code
    return result
