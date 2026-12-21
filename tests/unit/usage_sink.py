"""The public half of the usage tests' helpers (T-USAGE-SEND): the files the recorder and the
sender keep, events made by the real builder, the detached senders a test causes, and a real HTTP
sink on the loopback host.

It reads no path the public repository lacks, so the public network tests may import it
(the export's rules for a public test). `usage_helpers.py`, which reads the notice from the
spec, re-exports all of it for the private usage tests. Moved from `usage_helpers.py`.

Nothing here reads a case or touches a network beyond the loopback sink a test starts (TST-4,
TST-5).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
#: Fixture F1: two containers' `/proc/net/route` and `/proc/net/ipv6_route`, as captured.
PROC_NET = ROOT / "tests" / "fixtures" / "usage" / "proc-net"


def proc_root(base: Path, network: str) -> Path:
    """A filesystem root whose `proc/net/` holds F1's `network` capture ("none" or "bridge"),
    byte for byte: what the recorder's `/proc` seam (`courant.usage.record.PROC_ROOT`, and the
    `proc_root` that `decide` and `after_command` take) reads instead of the machine's `/`."""
    root = base / f"proc-{network}"
    net = root / "proc" / "net"
    if not net.is_dir():
        net.mkdir(parents=True)
        for name in ("route", "ipv6_route"):
            shutil.copyfile(PROC_NET / network / name, net / name)
    return root


def _route_less() -> bool:
    from courant.usage import environment

    return environment.network_less() is True


#: TRD USE-4, C5: on a Linux machine with no default route usage is off, so a child that expects
#: usage on cannot record there. In process the recorder's `/proc` seam is pointed at F1's bridge
#: capture (`point_at`); a child reads the machine's own `/proc`, so a test that needs a child
#: to record carries this mark. It sits in this public half so the public
#: `test_offline_surfaces.py` may carry it (`usage_helpers.py` reads `docs/specs/`).
needs_route = pytest.mark.skipif(
    _route_less(), reason=("this Linux host has no default route in /proc/net/route or "
                           "/proc/net/ipv6_route, so usage is off in every child (TRD USE-4, "
                           "T-USAGE-RECORD C5); a usage-on child test cannot record here"))


#: Every variable that decides usage or classifies the machine (spec §6.1, §6.3). A test that
#: wants one sets it; none leaks in from the shell or a CI runner.
DECIDING = ("COURANT_TELEMETRY", "DO_NOT_TRACK", "GITHUB_ACTIONS", "GITLAB_CI", "BUILDKITE",
            "CIRCLECI", "JENKINS_URL", "TF_BUILD", "CI", "container", "COURANT_SURFACE",
            "COURANT_USAGE_ENDPOINT")

#: The one endpoint the usage tests' environments name unless a test names its own sink
#: (T-USAGE-HARDEN H8): `courant.usage.send.allowed` refuses it (`http://` to a host that is not
#: the loopback host), so whatever the version and install route, a usage-on test sends only to a
#: sink it started. A test of the default rule removes the variable on purpose.
NO_ENDPOINT = "http://usage.invalid/refused-by-the-tests"


# --------------------------------------------------------------------------- the recorder's files
@dataclass
class Roots:
    """The per-user directories one run sees."""

    config: Path                               # $XDG_CONFIG_HOME, or ~/.config
    cache: Path                                # $XDG_CACHE_HOME, or ~/.cache

    @property
    def state(self) -> Path:
        return self.config / "courant" / "usage.json"

    @property
    def spool(self) -> Path:
        return self.cache / "courant" / "usage" / "spool.jsonl"

    def events(self) -> list[dict]:
        if not self.spool.is_file():
            return []
        return [json.loads(line) for line in self.spool.read_text().splitlines() if line]

    def read_state(self) -> dict | None:
        return json.loads(self.state.read_text()) if self.state.is_file() else None

    def files(self) -> list[Path]:
        """Every file and directory under both roots."""
        out: list[Path] = []
        for root in (self.config, self.cache):
            if root.is_dir():
                out += sorted(root.rglob("*"))
        return out


# --------------------------------------------------------------------------- in process
def fresh_roots(base: Path) -> Roots:
    roots = Roots(config=base / "config", cache=base / "cache")
    roots.config.mkdir(parents=True, exist_ok=True)
    roots.cache.mkdir(parents=True, exist_ok=True)
    return roots


def point_at(monkeypatch, base: Path, **env: str) -> Roots:
    """This process's environment for one in-process run: a home, both XDG roots under `base`,
    usage on unless `env` turns it off, nothing from the shell or a CI runner, and the endpoint
    the refused `NO_ENDPOINT` unless `env` names one."""
    roots = fresh_roots(base)
    home = base / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(roots.config))
    monkeypatch.setenv("XDG_CACHE_HOME", str(roots.cache))
    for name in DECIDING:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("COURANT_USAGE_ENDPOINT", NO_ENDPOINT)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    # The recorder's one `/proc` seam (T-USAGE-RECORD review, finding H): in process it reads
    # F1's bridge capture, which has a default route, never the host's own `/proc`.
    from courant.usage import record

    monkeypatch.setattr(record, "PROC_ROOT", str(proc_root(base, "bridge")), raising=False)
    return roots


#: The sender's files beside the spool (T-USAGE-SEND C1, C4): the outbox a running
#: sender sends from, the day and hour of the last attempt, and the lock that holds its pid.
OUTBOX_NAME, LAST_ATTEMPT_NAME, LOCK_NAME = "sending.jsonl", "last_attempt", "send.lock"
#: The sender's argv when Courant is not frozen (C2).
SENDER_ARGV = [sys.executable, "-m", "courant.usage.send"]
#: The longest a sender may live (C6: a 10 s deadline, so it exits within 12 s), and the longest a
#: test waits for one before it kills it (T-USAGE-SEND §4: at most 15 s).
SENDER_LIMIT = 12.0
SENDER_WAIT = 15.0


def usage_dir(roots: Roots) -> Path:
    return roots.spool.parent


def outbox(roots: Roots) -> Path:
    return usage_dir(roots) / OUTBOX_NAME


def last_attempt(roots: Roots) -> Path:
    return usage_dir(roots) / LAST_ATTEMPT_NAME


def lock(roots: Roots) -> Path:
    return usage_dir(roots) / LOCK_NAME


def private_usage_dir(roots: Roots) -> Path:
    """`<cache>/courant/usage/`, made as the recorder makes it: 0700 under a 0700 cache root."""
    base = roots.spool.parent
    base.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(base.parent, 0o700)
    base.mkdir(exist_ok=True)
    os.chmod(base, 0o700)
    return base


def make_events(n: int, *, days: list[str] | None = None, command: str = "explain",
                options: list[str] | tuple[str, ...] = (), ci: bool = False) -> list[dict]:
    """`n` events made by the real builder (`courant.usage.record.event`), each checked by
    `validate.problems`. Only `day` is changed, when `days` is given (one per event)."""
    from courant.usage import record, validate

    environ = {"GITHUB_ACTIONS": "true"} if ci else {}
    out = []
    for i in range(n):
        event = record.event(command, options, 0, environ,
                             install=None if ci else "0123456789abcdef0123456789abcdef")
        if days is not None:
            event["day"] = days[i]
        assert validate.problems(event) == [], (event, validate.problems(event))
        out.append(event)
    return out


def write_spool(roots: Roots, lines: list[dict | bytes | str], *, append: bool = False) -> None:
    """The spool as the recorder writes it: one compact JSON line per event (a `bytes` or `str`
    item is written as it is, for a line that is not an event), 0600 in a private directory."""
    from courant.usage import validate

    private_usage_dir(roots)
    data = b""
    for item in lines:
        if isinstance(item, dict):
            data += validate.compact(item) + b"\n"
        else:
            raw = item.encode("utf-8") if isinstance(item, str) else item
            data += raw if raw.endswith(b"\n") else raw + b"\n"
    with open(roots.spool, "ab" if append else "wb") as fh:
        fh.write(data)
    os.chmod(roots.spool, 0o600)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def lock_pid(roots: Roots) -> int | None:
    try:
        text = lock(roots).read_text().strip()
    except OSError:
        return None
    try:
        return int(text.split()[0])
    except (ValueError, IndexError):
        return None


class Senders:
    """The detached senders a test caused, by the pid each writes in `usage/send.lock` (C4). A
    test waits on them with a hard deadline and kills whatever is left in a `finally`
    (T-USAGE-SEND §4: no orphan processes)."""

    def __init__(self, *roots: Roots) -> None:
        self.roots = list(roots)
        self.pids: set[int] = set()

    def look(self) -> None:
        for r in self.roots:
            pid = lock_pid(r)
            if pid is not None and pid != os.getpid():
                self.pids.add(pid)

    def first_pid(self, timeout: float = 5.0) -> int | None:
        """The pid in the lock, as soon as one is there, waiting at most `timeout`."""
        import time

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for r in self.roots:
                pid = lock_pid(r)
                if pid is not None and pid != os.getpid():
                    self.pids.add(pid)
                    return pid
            time.sleep(0.02)
        return None

    def settle(self, done=lambda: True, timeout: float = SENDER_WAIT) -> bool:
        """Wait until `done()` holds, no lock and no outbox is left, and every pid seen has
        exited; False if `timeout` passed first."""
        import time

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.look()
            quiet = not any(lock(r).exists() or outbox(r).exists() for r in self.roots)
            if done() and quiet and not any(alive(p) for p in self.pids):
                return True
            time.sleep(0.05)
        self.look()
        return False

    def kill(self) -> None:
        """Kill every sender seen, and assert that none remains."""
        import signal
        import time

        self.look()
        for pid in self.pids:
            if alive(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        end = time.monotonic() + 5
        while time.monotonic() < end and any(alive(p) for p in self.pids):
            time.sleep(0.05)
        left = [p for p in self.pids if alive(p)]
        assert left == [], f"a sender process remains: {left}"


# --------------------------------------------------------------------------- the sink
@dataclass
class Request:
    method: str
    path: str
    headers: list[str]                          # the header names, lower case, as sent
    raw_headers: dict[str, str]
    body: bytes

    @property
    def events(self) -> list:
        return json.loads(self.body)


class Sink:
    """A real HTTP endpoint on `127.0.0.1:0`, started by the test (T-USAGE-SEND §4). It records
    each request's method, path, header names and body, then:

    - `status`: answers that status (`location` for a redirect);
    - `hold`: waits until `release(status)`;
    - `never`: never answers;
    - `trickle`: answers one byte a second;
    - `reset`: closes the socket with a reset, answering nothing.
    """

    PATH = "/v1/events"

    def __init__(self, mode: str = "status", status: int = 204, *,
                 location: str | None = None) -> None:
        import http.server
        import socketserver
        import threading

        self.mode, self.status, self.location = mode, status, location
        self.requests: list[Request] = []
        self.released = threading.Event()
        self.stopping = threading.Event()
        sink = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                return

            def _any(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                sink.requests.append(Request(
                    self.command, self.path, [k.lower() for k in self.headers],
                    {k.lower(): v for k, v in self.headers.items()}, body))
                sink._answer(self)

            do_POST = do_GET = do_PUT = do_HEAD = _any

        class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            block_on_close = False
            allow_reuse_address = True

            def handle_error(self, request, client_address):
                return

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}{self.PATH}"

    def _reply(self, handler, status: int) -> None:
        handler.send_response(status)
        if self.location and 300 <= status < 400:
            handler.send_header("Location", self.location)
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        handler.wfile.flush()

    def _answer(self, handler) -> None:
        import socket
        import struct

        if self.mode == "status":
            self._reply(handler, self.status)
        elif self.mode == "hold":
            self.released.wait(60)
            if not self.stopping.is_set():
                self._reply(handler, self.status)
        elif self.mode == "never":
            self.stopping.wait(60)
            handler.close_connection = True
        elif self.mode == "trickle":
            line = b"HTTP/1.1 204 No Content\r\nContent-Length: 0\r\n\r\n"
            for i in range(len(line)):
                if self.stopping.wait(1.0):
                    break
                try:
                    handler.wfile.write(line[i:i + 1])
                    handler.wfile.flush()
                except OSError:
                    break
            handler.close_connection = True
        elif self.mode == "reset":
            handler.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                                          struct.pack("ii", 1, 0))
            handler.connection.close()
            handler.close_connection = True
        else:
            raise ValueError(self.mode)

    def release(self, status: int = 204) -> None:
        self.status = status
        self.released.set()

    def wait_for(self, n: int, timeout: float = SENDER_WAIT) -> bool:
        import time

        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if len(self.requests) >= n:
                return True
            time.sleep(0.02)
        return len(self.requests) >= n

    def events(self) -> list[dict]:
        """Every event received, in the order received."""
        return [e for r in self.requests for e in r.events]

    def close(self) -> None:
        self.stopping.set()
        self.released.set()
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()
