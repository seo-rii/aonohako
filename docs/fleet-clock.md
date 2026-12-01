# Judge a submission on five calibrated workers

Each worker gets one scale from 24 fixed probes and an immutable Milan reference. The client sends an ordinary compiled submission through the native execute handler with an upward-rounded CPU cutoff. It stops when the five-worker majority is determined and preserves the native stdout checker's AC or WA for a completion within the common time limit.

Supply five distinct authenticated, single-instance worker origins in enrollment order. Each must use the fixed probe provider and direct embedded helper. The probes and submissions share one pinned logical CPU. The client checks the reference receipt and binds each request to the enrolled worker process. On replacement it refreshes the affected slot, discards every vote already cast for the pending submission, and restarts. The default allows two restarts. [Worker installation](../scripts/clock-probes/README.md) · [Fixed-reference measurements](durante/cloud-run-probe-fleets/)

Create a local JSON array with five items of the following form.

```json
{
  "url": "https://worker-one.example.org",
  "bearer_env": "AONOHAKO_API_BEARER_TOKEN",
  "identity_token_env": "WORKER_ONE_ID_TOKEN"
}
```

The optional `identity_token_env` supplies the Cloud Run ingress token in `X-Serverless-Authorization`. The application bearer travels in `Authorization` and defaults to `AONOHAKO_API_BEARER_TOKEN`. A long-running caller can pass each `HTTPWorker` a callable that supplies current authentication headers.

Use an ordinary single-program stdout `POST /execute` body for each submission, with its binaries, input, expected output and limits. The client interprets `limits.time_ms` as the common CPU limit and preserves the configured wall watchdog. Inline input and expected output stay identical across launches. A binary fetched by URL requires a content digest.

```sh
PYTHONPATH=python python3 -B -m aonohako.http_fleet \
  --workers workers.json submission-one.json submission-two.json
```

The CLI prints one JSON verdict per completed request. An ineligible native result produces `Unavailable`, includes the native receipt, and exits with code 2. A truncated stream or a fleet that keeps changing cannot yield a timing verdict. Keep one `FleetClock` alive across submissions to reuse the process-bound scales.

```python
from aonohako.fleet import FleetClock
from aonohako.http_fleet import HTTPWorker, fixed_reference

workers = [HTTPWorker(origin, header_provider) for origin, header_provider in endpoints]
clock = FleetClock(fixed_reference(), workers)
verdict = clock.judge(submission, submission["limits"]["time_ms"])
```

A live worker replacement after the first vote exercised this path with four ordinary submissions. The replay includes the native outputs, stale-process rejection, calibration and end-to-end latency. [Cloud Run replacement trial](durante/cloud-run-clock-replacement/)
