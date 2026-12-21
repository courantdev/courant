"""The usage sender: one detached process posts the spool (TRD USE-7, USE-1, USE-2, USE-4, USE-5;
the usage spec §7.5; T-USAGE-SEND).

This is the one module under `courant/usage/` that reaches the network or starts a process
(`docs/NETWORK.md`). It imports the standard library at module level; `httpx` is imported inside
`client`, so the command whose recorder starts a sender loads no HTTP client.

- `endpoint(environ, version, route)`: the one rule for where events go (C5). The default is
  `DEFAULT_ENDPOINT`; a non-empty `COURANT_USAGE_ENDPOINT` replaces it when it is `https://` with
  a host, or `http://` to the loopback host, either with no user information, and otherwise
  nothing is sent (no fallback). Only a release sends to the default: a version that is not a
  release by `courant.release.is_release` (a development version, or one outside the version
  grammar) or an editable install sends nothing to it.
- `due(environ)` and `start_if_due(environ)` (C1): after a recorded command whose recorder said a
  send may be considered, start one sender when an endpoint is allowed, the spool or the outbox
  holds an event, and the process is in CI or a container or `usage/last_attempt` is absent or
  at least 24 hours old. `last_attempt` is written before the sender is started.
- `argv`, `spawn_env` and the start (C2): `python -m courant.usage.send` (or, frozen, `courant
  usage flush --background`, with `PYINSTALLER_RESET_ENVIRONMENT=1` so that it unpacks its own
  bundle), with no standard streams, in a session of its own, in the spool's directory, and
  never waited on.
- `run(timeout)` (C4): the lock, the outbox, the drop and trim, the batch, the re-check of usage,
  one `POST` (C6), and the settling of the spool: a 2xx sends the batch, a refusal removes it,
  and a 429, 3xx, 5xx or no answer keeps it. `refused(status)` is the one rule for which answer
  refuses a batch for good: every 4xx but 429, the endpoint's rate limit (USE-7,
  T-USAGE-SEND-429). The drop includes every event for which `endpoint(environ, its version,
  its route)` is not the URL posted to, so a development version's or an editable install's
  spooled event never reaches the default endpoint when a release install sends later.

The take of the spool (or, when a crashed sender left an outbox, the merge of the spool into it)
and the put-back each happen under `usage/spool.lock` (`state.spool_locked`), never held across
the request (T-USAGE-HARDEN H2, H4). The bound is `state.bound` (H5). At put-back, under that
lock, the sender checks that the outbox still exists (a `reset` or `off` deletes it), then asks
`record.switched_off` with a fresh read, and puts the kept events back only if both hold (H3): so
a `courant usage off` or `reset`, or a `usage.json` that cannot be read, is never undone, while a
route lost or a directory made unwritable after the take keeps the events for the next sender
(T-USAGE-PUTBACK-FLOCK). A put-back that fails leaves the outbox for the next sender.

`record.decide` is asked before anything is taken (`due`, the start of `run`); the re-check just
before the request and the put-back ask only `record.switched_off`, the part of `decide` that a
person or a file decides. Every event sent passes `validate.problems` first (USE-1). Nothing here
decides again what `record.decide`, `record.switched_off`, `environment.ci`/`container`,
`validate`, `install_route.current` or `state` decide.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import courant
from courant import install_route
from courant.release import ReleaseError, is_release
from courant.usage import environment, record, state, validate

#: Where events go by default (S's decision 9). The notice names this host.
DEFAULT_ENDPOINT = "https://usage.courant.dev/v1/events"
#: The variable that replaces the default endpoint (C5).
ENDPOINT_VARIABLE = "COURANT_USAGE_ENDPOINT"
#: `http://` is allowed to exactly these hosts.
LOOPBACK = ("127.0.0.1", "::1", "localhost")
#: The one header the sender names besides host, content-length and content-type (C6).
USER_AGENT = "courant-usage/1"

#: A batch: at most this many events, whose compact JSON array is at most this many bytes (C4.4).
BATCH_EVENTS = 100
BATCH_BYTES = 65536
#: A person's sender is started at most once in this many hours (USE-7).
BACKOFF_HOURS = 24
#: A lock younger than this is another sender's; an older one is taken over (C4.1).
LOCK_SECONDS = 60
#: The request's limits (C6): the connect limit, and the wall-clock deadline of the whole request.
CONNECT_SECONDS = 3.0
DEADLINE_SECONDS = 10.0
#: `last_attempt`'s form: the UTC day and hour.
STAMP_FORM = "%Y-%m-%dT%H"
RATE_LIMITED = 429  #: the endpoint's rate limit (spec §9): a batch so answered is kept

#: The senders this process started. Kept so that none is collected while it runs; it is never
#: waited on, and a finished one is reaped at the next start (a long-lived caller keeps no zombie).
_STARTED: list[subprocess.Popen] = []
#: The interpreter's warning for a child still running at exit, which a detached sender always is.
#: Shown under `-W default` it would change the command's stderr (USE-5), so it is ignored, for
#: this message only.
_STILL_RUNNING = r"subprocess \d+ is still running"


# --------------------------------------------------------------------------- the endpoint (C5)
def allowed(url: str) -> bool:
    """`url` is an endpoint the sender may post to: `https://` with a host, or `http://` whose host
    is exactly the loopback host, with no user information either way."""
    if not url or any(c.isspace() or ord(c) < 32 for c in url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port                                           # noqa: B018 - a bad port raises
    except ValueError:
        return False
    if not host or "@" in parts.netloc or parts.username is not None:
        return False
    scheme = parts.scheme.lower()
    if scheme == "https":
        return True
    return scheme == "http" and host in LOOPBACK


def endpoint(environ: Mapping[str, str], version: str, route: str) -> str | None:
    """Where events go, or None when nothing may be sent (C5): the one rule the spawner, the
    sender and `courant usage flush` follow."""
    override = environ.get(ENDPOINT_VARIABLE, "")
    if override:
        return override if allowed(override) else None
    try:
        release = is_release(version)
    except ReleaseError:                                     # outside the grammar: not a release
        release = False
    if not release or route == "source":
        return None
    return DEFAULT_ENDPOINT


def current_endpoint(environ: Mapping[str, str]) -> str | None:
    """`endpoint` for this process's version and install route."""
    return endpoint(environ, courant.__version__, install_route.current())


def host_of(url: str) -> str:
    """The host (and port, when given) a request to `url` contacts, as `flush` names it."""
    return urlsplit(url).netloc


# --------------------------------------------------------------------------- when a send is due (C1)
def _now() -> datetime:
    return datetime.now(UTC)


def _has_events(path: Path | None) -> bool:
    try:
        return path is not None and path.stat().st_size > 0
    except OSError:
        return False


def _last_attempt(path: Path | None) -> datetime | None:
    """The time `last_attempt` names, or None when it is absent or cannot be read."""
    if path is None:
        return None
    try:
        with open(path, encoding="ascii") as fh:
            text = fh.read(64).strip()
        return datetime.strptime(text, STAMP_FORM).replace(tzinfo=UTC)
    except (OSError, ValueError):
        return None


def due(environ: Mapping[str, str], *, now: datetime | None = None) -> bool:
    """A sender should be started now: usage is on, an endpoint is allowed, the spool or the
    outbox holds an event, and the process is in CI or a container or no sender was started in
    the last 24 hours."""
    if current_endpoint(environ) is None:
        return False
    if not (_has_events(state.spool_file()) or _has_events(state.outbox_file())):
        return False
    if not record.decide(environ).on:
        return False
    if environment.ci(environ) is not None or environment.container(environ):
        return True
    last = _last_attempt(state.last_attempt_file())
    if last is None:
        return True
    age = (now or _now()) - last
    return age >= timedelta(hours=BACKOFF_HOURS) or age < timedelta(0)


def write_last_attempt(now: datetime | None = None) -> bool:
    """Write `last_attempt` (atomically, 0600). False if it could not be written."""
    path = state.last_attempt_file()
    if path is None:
        return False
    try:
        state.replace(path, ((now or _now()).strftime(STAMP_FORM) + "\n").encode("ascii"))
    except OSError:
        return False
    return True


def argv(*, frozen: bool | None = None, executable: str | None = None) -> list[str]:
    """The sender's command line (C2)."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    executable = sys.executable if executable is None else executable
    if frozen:
        return [executable, "usage", "flush", "--background"]
    return [executable, "-m", "courant.usage.send"]


#: Set in a frozen sender's environment so that it unpacks its own bundle and does not reuse the
#: parent's `_MEI` directory, which is deleted when the parent exits (T-USAGE-HARDEN H7).
RESET_ENVIRONMENT = "PYINSTALLER_RESET_ENVIRONMENT"


def spawn_env(environ: Mapping[str, str], *, frozen: bool | None = None) -> dict[str, str] | None:
    """The sender's environment (C2, H7): frozen, the CLI's environment plus
    `PYINSTALLER_RESET_ENVIRONMENT=1`; otherwise inherited (None) when `environ` is
    `os.environ`, and a copy of `environ` when it is not."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if frozen:
        return {**environ, RESET_ENVIRONMENT: "1"}
    return None if environ is os.environ else dict(environ)


def start_if_due(environ: Mapping[str, str]) -> bool:
    """Start one detached sender when a send is due; True if one was started. Never waits for
    it, and never raises: a failure to start it is dropped (USE-5)."""
    try:
        if not due(environ):
            return False
        spool = state.spool_file()
        if spool is None or not write_last_attempt():
            return False
        _STARTED[:] = [p for p in _STARTED if p.poll() is None]
        import warnings

        warnings.filterwarnings("ignore", message=_STILL_RUNNING, category=ResourceWarning)
        proc = subprocess.Popen(
            argv(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, start_new_session=True,
            cwd=str(spool.parent), env=spawn_env(environ))
        _STARTED.append(proc)
        return True
    except Exception:                       # noqa: BLE001 - the command never fails for it
        return False


# --------------------------------------------------------------------------- the sender (C4)
@dataclass
class Result:
    """What one sender run did."""
    sent: int = 0
    kept: int = 0
    dropped: int = 0
    #: Why nothing was sent ("off", "no endpoint", "busy", "nothing to send"), or None.
    skipped: str | None = None
    #: The HTTP status, or None (no request, a network error or the deadline).
    status: int | None = None
    attempted: bool = False


def _take_lock(path: Path) -> bool:
    """`usage/send.lock`, created with `O_EXCL` and holding this pid. A lock younger than
    `LOCK_SECONDS` is another sender's; an older one is taken over."""
    for _ in range(2):
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | state.NOFOLLOW, 0o600)
        except FileExistsError:
            try:
                age = time.time() - path.lstat().st_mtime
            except FileNotFoundError:
                continue
            if age < LOCK_SECONDS:
                return False
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            continue
        try:
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        finally:
            os.close(fd)
        return True
    return False


def _release(path: Path) -> None:
    """Remove the lock if it is still this process's."""
    try:
        with open(path, encoding="ascii") as fh:
            mine = fh.read(32).split()[:1] == [str(os.getpid())]
        if mine:
            path.unlink()
    except (OSError, ValueError):
        pass


def _events(data: bytes) -> tuple[list[dict[str, Any]], int]:
    """(the valid events of `data`, one per line, how many lines were dropped). A line that is
    not JSON, or that `validate.problems` refuses, is dropped."""
    out, dropped = [], 0
    for line in data.splitlines():
        if not line.strip():
            continue
        try:
            doc = json.loads(line)
        except ValueError:
            dropped += 1
            continue
        if validate.problems(doc):
            dropped += 1
            continue
        out.append(doc)
    return out, dropped


def _batch(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The oldest events, at most 100, whose compact JSON array is at most 64 KiB."""
    out, size = [], 2                                      # "[" and "]"
    for e in events[:BATCH_EVENTS]:
        extra = len(validate.compact(e)) + (1 if out else 0)
        if size + extra > BATCH_BYTES:
            break
        out.append(e)
        size += extra
    return out


def body(events: list[dict[str, Any]]) -> bytes:
    """The request's body: the batch as a compact JSON array."""
    return b"[" + b",".join(validate.compact(e) for e in events) + b"]"


def _usage_on(environ: Mapping[str, str]) -> str | None:
    """None when the sender may send now; otherwise why not."""
    if not record.decide(environ).on:
        return "off"
    if current_endpoint(environ) is None:
        return "no endpoint"
    return None


def _still_on(environ: Mapping[str, str]) -> str | None:
    """The re-check just before the request: None when the sender may still send; otherwise why
    not. Only the switches (`record.switched_off`) and the endpoint rule: a route lost or a
    directory made unwritable after the take does not stop a send that has begun."""
    if record.switched_off(environ) is not None:
        return "off"
    if current_endpoint(environ) is None:
        return "no endpoint"
    return None


def run(timeout: float = DEADLINE_SECONDS, *, environ: Mapping[str, str] | None = None,
        announce: Callable[[str], None] | None = None) -> Result:
    """One sender run (C4): lock, outbox, drop and trim, batch, re-check, one `POST`, settle.
    `announce(host)` is called just before the request (`courant usage flush` names the host).
    Every exception inside is dropped."""
    environ = os.environ if environ is None else environ
    result = Result()
    with contextlib.suppress(Exception):    # a sender's failure is dropped
        _run(result, timeout, environ, announce)
    return result


def _run(result: Result, timeout: float, environ: Mapping[str, str],
         announce: Callable[[str], None] | None) -> None:
    why = _usage_on(environ)
    if why:
        result.skipped = why
        return
    spool, outbox, lock = state.spool_file(), state.outbox_file(), state.lock_file()
    if spool is None or outbox is None or lock is None:
        result.skipped = "off"
        return
    if not (_has_events(spool) or _has_events(outbox)):
        result.skipped = "nothing to send"
        return
    if not state.writable_spool() or not state.can_lock():
        result.skipped = "off"
        return
    if not _take_lock(lock):
        result.skipped = "busy"
        return
    try:
        _send(result, timeout, environ, announce, spool, outbox)
    finally:
        _release(lock)


def _goes_to(environ: Mapping[str, str], event: dict[str, Any], url: str) -> bool:
    """`event` may be posted to `url`: `endpoint` for the version and route that recorded it is
    `url` (C5, spec §6.4). A valid event names both (`validate.problems`)."""
    return endpoint(environ, event["version"], event["route"]) == url


def _lines(events: list[dict[str, Any]]) -> list[bytes]:
    return [validate.compact(e) for e in events]


def refused(status: int | None) -> bool:
    """True when the endpoint's answer `status` refuses the batch for good (USE-7, T-USAGE-SEND-429):
    every 4xx but 429. A 2xx sends the batch; a refusal removes it, since it will never be
    accepted; a 429 (the endpoint's rate limit), a 3xx, a 5xx or no answer keeps it for a later
    send. The one rule: the sender's settle step and `courant usage flush`'s line both ask it."""
    return status is not None and 400 <= status < 500 and status != RATE_LIMITED


def _send(result: Result, timeout: float, environ: Mapping[str, str],
          announce: Callable[[str], None] | None, spool: Path, outbox: Path) -> None:
    today = _now()
    # 2. The outbox, under the spool's lock: the spool becomes it, and events the recorder spools
    # meanwhile go to a new spool. A crashed sender's outbox is kept, and the spool is merged into
    # it (then deleted), so the bound applies to the union (H4).
    with state.spool_locked(state.SWITCH_WAIT):
        if os.path.lexists(outbox):
            pending = state.spooled(spool)
            if pending.strip():
                state.append(outbox, pending)
            state.delete(spool)
        else:
            try:
                os.rename(spool, outbox)
            except FileNotFoundError:
                result.skipped = "nothing to send"
                return
        taken = state.spooled(outbox)

    # 3. Drop and bound (`state.bound`, the spool's one bound). An event goes only where
    # `endpoint` sends its own version and route (spec §6.4, T-REL-REVIEW-1-0-2 X2): a spool
    # shared by several installs may hold a development version's or an editable install's
    # events, which a release install's sender must not post to the default endpoint. Every
    # other event is dropped; with no endpoint now, nothing is posted and every event is kept.
    events, invalid = _events(taken)
    url = current_endpoint(environ)
    foreign = 0
    if url is not None:
        ours = [e for e in events if _goes_to(environ, e, url)]
        foreign, events = len(events) - len(ours), ours
    lines, aged = state.bound(_lines(events), today)
    kept = [json.loads(line) for line in lines]
    result.dropped = invalid + foreign + aged

    # 4. The batch, and 5. the re-check just before the request (`_still_on`: the switches and
    # the endpoint rule only).
    batch = _batch(kept)
    status: int | None = None
    if batch and url is not None and _still_on(environ) is None:
        if announce is not None:
            announce(host_of(url))
        result.attempted = True
        status = _post(url, body(batch), timeout)
    elif batch:
        result.skipped = _still_on(environ) or "no endpoint"
    else:
        result.skipped = "nothing to send"
    result.status = status

    # 7. Settle: 2xx and a refusal (`refused`: every 4xx but 429) remove the sent events; anything
    # else keeps them.
    accepted = status is not None and 200 <= status < 300
    refused_batch = refused(status)
    left = kept[len(batch):] if accepted or refused_batch else kept
    if accepted:
        result.sent = len(batch)
    elif refused_batch:                     # the endpoint refused them: never sent again
        result.dropped += len(batch)

    # The put-back, under the spool's lock (H3): the outbox still exists (`courant usage off` or
    # `reset` deletes it), and `record.switched_off` says None with a fresh read (an `off`, or a
    # usage.json that cannot be read, says off; a lost route or an unwritable directory does not).
    # Only then are the kept events put back, before the spool's newer ones and within the bound.
    # If this raises, the outbox is left for the next sender.
    with state.spool_locked(state.SWITCH_WAIT):
        # Lines appended to the outbox in the instant before it was taken are kept.
        late, _ = _events(state.spooled(outbox)[len(taken):])
        left = left + late
        if os.path.lexists(outbox) and left and record.switched_off(environ) is None:
            result.kept = state.add(spool, _lines(left), today, first=True)
        state.delete(outbox)


# --------------------------------------------------------------------------- the request (C6)
def client(timeout: float = DEADLINE_SECONDS):
    """The sender's HTTP client: a 3 s connect limit, no redirect followed, and nothing read from
    the environment (no proxy, `.netrc` or certificate variable)."""
    import httpx

    return httpx.Client(timeout=httpx.Timeout(timeout, connect=CONNECT_SECONDS),
                        follow_redirects=False, trust_env=False)


class _Deadline(Exception):
    """The request's wall-clock deadline passed."""


def _alarm(seconds: float):
    """Arm a wall-clock alarm that raises `_Deadline` in this thread; returns how to disarm it,
    or None where the platform or thread cannot have one."""
    import signal
    import threading

    if not hasattr(signal, "setitimer") or threading.current_thread() is not threading.main_thread():
        return None

    def fire(signum, frame):
        raise _Deadline()

    previous = signal.signal(signal.SIGALRM, fire)
    signal.setitimer(signal.ITIMER_REAL, max(seconds, 0.01))

    def disarm() -> None:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)

    return disarm


def _post(url: str, data: bytes, timeout: float) -> int | None:
    """One `POST` of `data` to `url`; the status, or None on a network error or the deadline.
    No retry. The header names are exactly host, content-length, content-type and user-agent."""
    deadline = time.monotonic() + timeout
    disarm = None
    try:
        with client(timeout) as c:
            request = c.build_request("POST", url, content=data)
            for name in list(request.headers.keys()):
                if name.lower() not in ("host", "content-length"):
                    del request.headers[name]
            request.headers["content-type"] = "application/json"
            request.headers["user-agent"] = USER_AGENT
            disarm = _alarm(deadline - time.monotonic())
            try:
                response = c.send(request)
                try:
                    return response.status_code
                finally:
                    response.close()
            finally:
                if disarm is not None:
                    disarm()
                    disarm = None
    except Exception:                       # noqa: BLE001 - a failed send (or the deadline) keeps
        return None                         # its events
    finally:
        if disarm is not None:
            disarm()


# --------------------------------------------------------------------------- the process
def main() -> int:
    """`python -m courant.usage.send`: one run, nothing written to any stream, exit 0."""
    with contextlib.suppress(BaseException):  # the detached sender never complains
        import warnings

        warnings.simplefilter("ignore")
        run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
