"""The three surfaces verify with the network blocked; every network site is listed (TRD SEC-1,
INV-8; CERT-11 B8; docs/NETWORK.md).

1. The CLI, the MCP server and the Action's verify step each verify a run in a process of its own
   whose networking is blocked before the first module of Courant loads: a guard written here as a
   `sitecustomize.py`, first on `PYTHONPATH`, arms an audit hook (`sys.addaudithook`, which no
   later code can remove) that refuses and records every internet connect, bind, send and name
   lookup, and records every internet socket made, every process started and every open of a
   credentials file. The records go to a file, so the reading child the time limit starts
   (GATE-10) is seen too. Each process starts from an empty environment and an empty home: no
   account, no token, no key, no proxy. Each must verify, and attempt nothing (B8: 0).
2. A static scan of every module under `courant/` finds each place the code can reach the network:
   a network library imported, a socket-level call, a process started with curl, wget or
   `docker pull`. `docs/NETWORK.md` lists exactly those files, each with what it reaches, when and
   why. A new site is a failing test until the document says what it is for.
3. No third-party telemetry or analytics client: no module imports one, the package depends on none,
   the public package loads no network library when it is imported, and no public module reaches
   for the previous product's account.

tests/unit/test_public_network.py holds the same promise in process, command by command, with the
commands that do contact something; this file holds it per surface, out of process.
"""

from __future__ import annotations

import ast
import asyncio
import json
import os
import pickle
import re
import shutil
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from tests.unit.usage_sink import needs_route

ROOT = Path(__file__).resolve().parents[2]
NETWORK_MD = ROOT / "docs" / "NETWORK.md"
ACTION = ROOT / ".github" / "actions" / "courant-gate" / "action.yml"
GATE_REPO = ROOT / "tests" / "fixtures" / "gate-repo"
LISTED = "## Where the code can reach the network"
TIMEOUT = 240                                  # seconds for one child process

# ------------------------------------------------------------------ the guard
#: Written as the child's sitecustomize.py. Standard library only; it loads before Courant does.
GUARD = r'''
import atexit, errno, os, pickle, socket, sys

_LOG = os.environ["COURANT_OFFLINE_LOG"]
_INET = (socket.AF_INET, socket.AF_INET6)
_REFUSED = "network blocked by tests/unit/test_offline_surfaces.py"
_NET_MODULES = ("httpx", "requests", "urllib3", "aiohttp", "urllib.request", "http.client",
                "anthropic", "openai", "docker", "websockets")
#: Files an account, a token or a key is kept in (the previous product's credentials.json among
#: them, and the `.env` this product reads keys from).
_ACCOUNT_FILES = ("token", "token.json", "auth.json", ".env", ".netrc", ".git-credentials")
_busy = [False]


def _record(item):
    fd = os.open(_LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, pickle.dumps((os.getpid(),) + item))   # one write, whichever process
    finally:
        os.close(fd)


def _hook(event, args):
    if _busy[0]:
        return
    _busy[0] = True
    try:
        _judge(event, args)
    finally:
        _busy[0] = False


def _judge(event, args):
    if event == "socket.__new__":
        if args[1] in _INET or args[1] == -1:
            _record(("socket", int(args[1])))
    elif event in ("socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg"):
        sock = args[0]
        if getattr(sock, "family", None) in _INET:
            _record(("network", event, repr(args[1:])))
            raise OSError(errno.ENETUNREACH, _REFUSED)
    elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr",
                   "socket.getnameinfo"):
        _record(("network", event, repr(args[:1])))
        raise socket.gaierror(socket.EAI_NONAME, _REFUSED)
    elif event == "subprocess.Popen":
        _record(("process", os.fsdecode(args[0]) if args[0] else "",
                 [os.fsdecode(a) if isinstance(a, (str, bytes, os.PathLike)) else repr(a)
                  for a in (args[1] if isinstance(args[1], (list, tuple)) else [args[1]])]))
    elif event == "os.system":
        _record(("process", "/bin/sh", [os.fsdecode(args[0])]))
    elif event in ("os.exec", "os.posix_spawn", "os.spawn"):
        _record(("process", os.fsdecode(args[0]) if not isinstance(args[0], int) else "",
                 [repr(a) for a in (args[1] or [])]))
    elif event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        name = os.path.basename(os.fsdecode(args[0])).lower()
        if name.startswith(("credentials", ".env.")) or name in _ACCOUNT_FILES:
            _record(("credentials", os.fsdecode(args[0])))
    elif event == "import" and args[0] in _NET_MODULES:
        _record(("loaded", [args[0]]))


def _loaded():
    _record(("loaded", sorted(m for m in _NET_MODULES if m in sys.modules)))


class _Absent:
    """The published distribution: the extension point names a package it does not carry. And
    a network library is recorded as it loads (`importlib` raises no `import` event), since a
    forked reading child ends with `os._exit` and a stopped server by a signal: no `atexit`."""

    def find_spec(self, name, path=None, target=None):
        if name in _NET_MODULES:
            _record(("loaded", [name]))
        if name ==os.environ.get("COURANT_OFFLINE_ABSENT"):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None


sys.meta_path.insert(0, _Absent())
sys.addaudithook(_hook)
atexit.register(_loaded)
_record(("armed", sys.executable, list(getattr(sys, "orig_argv", sys.argv))))
'''


class Guarded:
    """A blocked child-process environment and what its guard saw."""

    def __init__(self, where: Path, *, published: bool = True) -> None:
        """`published`: the surfaces as the published distribution has them, whose `courant`
        is the gate alone. This repository adds commands through the CLI's extension point
        (`courant.cli.main.EXTENSION`), a package the distribution does not carry; it is made
        absent, as it is there. (Those commands are held by this repository's own network test;
        one run here keeps them, and is held to no network attempt.)"""
        self.where = where
        site = where / "guard"
        site.mkdir(parents=True)
        (site / "sitecustomize.py").write_text(GUARD)
        self.log = where / "guard.pickle"
        self.log.write_bytes(b"")
        self.home = where / "home"                # empty: no account, no settings, no cache
        self.home.mkdir()
        self.env = {
            "PATH": os.pathsep.join(("/usr/bin", "/bin")),
            "HOME": str(self.home),
            "PYTHONPATH": os.pathsep.join((str(site), str(ROOT))),
            "PYTHONDONTWRITEBYTECODE": "1",
            "COURANT_OFFLINE_LOG": str(self.log),
            "LANG": "C.UTF-8",
            # No key: the checkout's own `.env` (or one in the working directory) is not loaded,
            # as the published package has none beside it.
            "COURANT_NO_DOTENV": "1",
        }
        if published:
            from courant.cli.main import EXTENSION

            self.env["COURANT_OFFLINE_ABSENT"] = EXTENSION
        if os.environ.get("SYSTEMROOT"):          # Windows needs it to start Python at all
            self.env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]

    def records(self) -> list[tuple]:
        out = []
        with open(self.log, "rb") as f:
            while True:
                try:
                    out.append(pickle.load(f))
                except EOFError:
                    return out

    def kind(self, kind: str, pids: set[int] | None = None) -> list[tuple]:
        """The records of one kind, without the process id and the kind; only those of `pids`
        when given."""
        return [r[2:] for r in self.records()
                if r[1] == kind and (pids is None or r[0] in pids)]

    def by_process(self) -> dict[int, list[tuple]]:
        """{pid: that process's records, without the pid}, in the order they were written
        (T-USAGE-SEND C10: the surface's processes and the usage sender are held apart)."""
        out: dict[int, list[tuple]] = {}
        for r in self.records():
            out.setdefault(r[0], []).append(r[1:])
        return out

    def senders(self) -> set[int]:
        """The pids of the usage sender (C2's argv, unfrozen or frozen), by the command line its
        guard recorded when it armed."""
        out = set()
        for pid, recs in self.by_process().items():
            for r in recs:
                if r[0] != "armed" or len(r) < 3:
                    continue
                argv = list(r[2])
                if argv[1:3] == ["-m", "courant.usage.send"] or \
                        argv[-3:] == ["usage", "flush", "--background"]:
                    out.add(pid)
        return out

    def network(self) -> list[tuple]:
        return self.kind("network")

    def courant(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-m", "courant.cli.main", *args], env=self.env,
                              cwd=cwd or self.where, capture_output=True, text=True,
                              timeout=TIMEOUT, check=False)

    def assert_offline(self, *, loads: bool = False, may_load: tuple[str, ...] = (),
                       pids: set[int] | None = None) -> None:
        """Armed in every Python process, and nothing attempted: no connection, no lookup, no
        internet socket, no process but Python, no credentials read. And no HTTP client or
        model SDK loaded but `may_load`, unless `loads` (what the extension point adds may).
        With `pids`, only those processes' records are held to it (C10: the surface's own)."""
        armed = self.kind("armed")
        assert armed, "the guard never armed: the child ran unguarded"
        network = self.kind("network", pids)
        assert network == [], f"a network attempt: {network}"
        assert self.kind("credentials", pids) == [], self.kind("credentials", pids)
        sockets = self.kind("socket", pids)
        assert sockets == [], f"an internet socket: {sockets}"
        pythons = {a[0] for a in armed} | {sys.executable}
        others = [p for p in self.kind("process", pids) if p[0] not in pythons]
        assert others == [], f"a process was started: {others}"
        if not loads:
            loaded = sorted({m for r in self.kind("loaded", pids) for m in r[0]}
                            - set(may_load))
            assert loaded == [], f"a network library was loaded: {loaded}"


@pytest.fixture
def guarded(tmp_path):
    return Guarded(tmp_path / "offline")


def test_the_guard_refuses_and_records_each_attempt(guarded):
    """A guard that cannot fail is decoration: a connection, a lookup and curl, each tried once."""
    probe = (
        "import socket, subprocess\n"
        "for attempt in (lambda: socket.create_connection(('example.invalid', 80), timeout=5),\n"
        "                lambda: socket.getaddrinfo('example.invalid', 80),\n"
        "                lambda: socket.socket().connect(('127.0.0.1', 9))):\n"
        "    try:\n"
        "        attempt()\n"
        "    except OSError as exc:\n"
        "        print('refused', type(exc).__name__)\n"
        "    else:\n"
        "        print('ALLOWED')\n"
        "subprocess.run(['curl', '--version'], capture_output=True, check=False)\n"
        "import os\n"
        "if hasattr(os, 'fork'):\n"                  # a forked reader is held, and seen, too
        "    pid = os.fork()\n"
        "    if pid == 0:\n"
        "        try:\n"
        "            socket.getaddrinfo('child.example.invalid', 80)\n"
        "        finally:\n"
        "            os._exit(0)\n"
        "    os.waitpid(pid, 0)\n"
    )
    r = subprocess.run([sys.executable, "-c", probe], env=guarded.env, capture_output=True,
                       text=True, timeout=TIMEOUT, check=False)
    assert "ALLOWED" not in r.stdout and r.stdout.count("refused") == 3, (r.stdout, r.stderr)
    events = [e for e, _ in guarded.network()]
    assert "socket.getaddrinfo" in events and "socket.connect" in events, events
    assert any(Path(p[0]).name == "curl" or "curl" in p[1] for p in guarded.kind("process"))
    if hasattr(os, "fork"):
        child = [r for r in guarded.records()
                 if r[1] == "network" and "child.example.invalid" in r[3]]
        parent = {r[0] for r in guarded.records() if r[1] == "armed"}
        assert child and child[0][0] not in parent, guarded.records()
    with pytest.raises(AssertionError):
        guarded.assert_offline()


def test_the_guard_sees_a_library_loaded_by_a_process_that_never_exits_cleanly(guarded):
    """The reading child is forked and ends with `os._exit`; a server the client stops is ended
    by a signal. Neither runs `atexit`, so a library is recorded when it is loaded, by an
    `import` statement or by `importlib`, and nothing else is tried here."""
    forked = (
        "import os\n"
        "if hasattr(os, 'fork'):\n"
        "    pid = os.fork()\n"
        "    if pid == 0:\n"
        "        import importlib\n"
        "        importlib.import_module('urllib.request')\n"
        "        os._exit(0)\n"
        "    os.waitpid(pid, 0)\n"
    )
    killed = (
        "import os, signal\n"
        "import http.client\n"
        "os.kill(os.getpid(), signal.SIGTERM) if hasattr(signal, 'SIGTERM') else None\n"
        "os._exit(0)\n"
    )
    for probe in (forked, killed):
        subprocess.run([sys.executable, "-c", probe], env=guarded.env, capture_output=True,
                       text=True, timeout=TIMEOUT, check=False)
    by_pid: dict[int, set[str]] = {}
    for r in guarded.records():
        if r[1] == "loaded":
            by_pid.setdefault(r[0], set()).update(r[2])
    assert any("http.client" in s for s in by_pid.values()), guarded.records()
    if hasattr(os, "fork"):
        assert any("urllib.request" in s for s in by_pid.values()), guarded.records()
    assert guarded.network() == [] and guarded.kind("socket") == [], guarded.records()
    with pytest.raises(AssertionError, match="a network library was loaded"):
        guarded.assert_offline()


def test_the_guard_keeps_the_child_keyless_and_sees_a_key_file_read(guarded):
    """No surface may load a key: the product's own `.env` (repository root, or the working
    directory) is not loaded in a guarded child, and an open of a `.env`, `.netrc` or
    `.git-credentials` is recorded as a credentials read."""
    (guarded.where / ".env").write_text("OPENROUTER_API_KEY=sk-or-offline-decoy\n")
    probe = (
        "from courant.config import Settings\n"
        "print('key', Settings().openrouter_api_key)\n"
    )
    r = subprocess.run([sys.executable, "-c", probe], env=guarded.env, cwd=guarded.where,
                       capture_output=True, text=True, timeout=TIMEOUT, check=False)
    assert r.stdout.strip() == "key None", (r.stdout, r.stderr[-1500:])
    assert guarded.kind("credentials") == [], guarded.kind("credentials")
    guarded.assert_offline()

    names = (".env", ".env.local", ".netrc", ".git-credentials")
    for name in names:
        (guarded.where / name).write_text("")
    opener = f"for n in {names!r}:\n    open(n).close()\n"
    subprocess.run([sys.executable, "-c", opener], env=guarded.env, cwd=guarded.where,
                   capture_output=True, text=True, timeout=TIMEOUT, check=False)
    read = {Path(p[0]).name for p in guarded.kind("credentials")}
    assert read == set(names), read
    with pytest.raises(AssertionError):
        guarded.assert_offline()


# ------------------------------------------------------------------ 1. the three surfaces
# Each surface runs twice (T-USAGE-SEND C10; SEC-1, CERT-11 B8 and B9):
# - usage off: `COURANT_TELEMETRY=0` is the only change to the guarded empty environment, and
#   every assertion is B8's, over every process (0 attempts);
# - usage on: `COURANT_USAGE_ENDPOINT` names a loopback sink the test starts. The guard's records
#   are split by process: the surface's own processes (the reading child included) hold B8's
#   assertions; any other process is the usage sender (C2), Python and armed, whose only network
#   records name 127.0.0.1, which reads no credentials file, starts nothing, and loads nothing but
#   httpx and what httpx imports. The CLI's run sets `GITHUB_ACTIONS=true`, so a send is due from
#   its first run, and it must show the sender's attempt: the check is never vacuous.
USAGE_HOST = "127.0.0.1"


def _httpx_loads() -> set[str]:
    """What `import httpx` loads of the guard's network modules, measured in a guarded child:
    "httpx and what httpx imports" (C10), read from the library and not written here."""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        g = Guarded(Path(d) / "probe")
        subprocess.run([sys.executable, "-c", "import httpx"], env=g.env, capture_output=True,
                       timeout=TIMEOUT, check=False)
        return {m for r in g.kind("loaded") for m in r[0]}


#: The usage-on run needs its guarded children to record, and they read the host's own `/proc`:
#: on a Linux host with no default route usage is off in every child (TRD USE-4), so it skips
#: there as every other recording child test does (`needs_route`; X8, C2 and C6).
@pytest.fixture(params=["usage-off", pytest.param("usage-on", marks=needs_route)])
def usage(request, guarded):
    """The guarded environment's usage switch for this run (C10)."""
    from tests.unit.usage_sink import Sink

    if request.param == "usage-off":
        env = {"COURANT_TELEMETRY": "0"}
        guarded.env.update(env)
        yield {"on": False, "env": env, "sink": None}
        return
    with Sink() as sink:
        env = {"COURANT_USAGE_ENDPOINT": sink.url}
        guarded.env.update(env)
        yield {"on": True, "env": env, "sink": sink}


def _settle_senders(g: Guarded) -> None:
    """Wait (at most 15 s) for every usage sender the guard saw to end, then kill what is left
    and assert that none remains (T-USAGE-SEND §4)."""
    import time

    from tests.unit.usage_sink import Roots, Senders

    roots = Roots(config=g.home / ".config", cache=g.home / ".cache")
    watch = Senders(roots)
    try:
        end = time.monotonic() + 15
        while time.monotonic() < end:
            watch.pids |= g.senders()
            if watch.settle(timeout=0.2):
                time.sleep(0.2)                   # a sender started last may arm just now
                watch.pids |= g.senders()
                if watch.settle(timeout=0.2):
                    return
    finally:
        watch.pids |= g.senders()
        watch.kill()


def assert_surface(g: Guarded, usage: dict, *, loads: bool = False,
                   may_load: tuple[str, ...] = (), needs_sender: bool = False) -> None:
    """B8 with usage off; B9 with usage on (C10)."""
    if not usage["on"]:
        g.assert_offline(loads=loads, may_load=may_load)
        return
    from tests.unit.usage_sink import SENDER_ARGV

    _settle_senders(g)
    senders = g.senders()
    surface = set(g.by_process()) - senders
    # B9: the verifying process, 0, on every surface (its reading child included).
    g.assert_offline(loads=loads, may_load=may_load, pids=surface)
    starts = [list(p[1]) for p in g.kind("process", surface)]
    assert all(a == SENDER_ARGV for a in starts), (
        f"the surface started a process that is not the usage sender: {starts}")
    # B9: its one child, the usage sender: only the usage host.
    allowed = _httpx_loads()
    pythons = {a[0] for a in g.kind("armed")} | {sys.executable}
    for pid in senders:
        armed = g.kind("armed", {pid})
        assert armed and armed[0][0] in pythons, f"sender {pid} is not an armed Python: {armed}"
        net = g.kind("network", {pid})
        assert all(USAGE_HOST in str(r[1]) for r in net), (
            f"the sender {pid} reached for something other than {USAGE_HOST}: {net}")
        assert g.kind("credentials", {pid}) == [], g.kind("credentials", {pid})
        assert g.kind("process", {pid}) == [], g.kind("process", {pid})
        loaded = {m for r in g.kind("loaded", {pid}) for m in r[0]}
        assert loaded <= allowed, f"the sender loaded {sorted(loaded - allowed)} beyond httpx's"
    if needs_sender:
        assert senders, (
            "usage on, GITHUB_ACTIONS=true and an allowed endpoint: the CLI started no usage "
            "sender, so B9's check of the sender is vacuous")
        assert any(g.kind("network", {pid}) for pid in senders), (
            f"the usage sender {sorted(senders)} never attempted {USAGE_HOST}")


@pytest.fixture
def inputs(tmp_path):
    from courant.data import DEMO, extract_demo_case
    from courant.spec import draft_spec, spec_sha256

    w = tmp_path / "inputs"
    w.mkdir()
    for name in ("icoFoam_cavity__healthy", "icoFoam_cavity__cfl_blowup"):
        for suffix in (".log.gz", ".case.json"):
            shutil.copy(DEMO / f"{name}{suffix}", w / f"{name}{suffix}")
    case = extract_demo_case(w / "demo")
    spec = w / "spec.json"
    spec.write_text(draft_spec(case).to_json())
    repo = w / "repo"
    shutil.copytree(GATE_REPO, repo)
    return {"dir": w, "healthy": w / "icoFoam_cavity__healthy.log.gz",
            "healthy_case": w / "icoFoam_cavity__healthy.case.json",
            "blowup": w / "icoFoam_cavity__cfl_blowup.log.gz",
            "blowup_case": w / "icoFoam_cavity__cfl_blowup.case.json",
            "case": case, "spec": spec, "lock": spec_sha256(spec), "repo": repo}


def test_the_cli_verifies_with_the_network_blocked(guarded, inputs, tmp_path, usage):
    w = inputs
    if usage["on"]:
        guarded.env["GITHUB_ACTIONS"] = "true"     # C10: a send is due from the first run
    pack = w["dir"] / "pack"
    runs = [
        (["verify", str(w["healthy"]), "--case-json", str(w["healthy_case"]), "--json"], {0}),
        (["verify", str(w["blowup"]), "--case-json", str(w["blowup_case"])], {2}),
        (["verify", str(w["case"]), "--spec", str(w["spec"]), "--spec-sha256", w["lock"],
          "--pack", str(pack)], {0}),         # the demo against its own draft: accept
        (["verify", "--check-pack", str(pack), "--root", str(w["case"])], {0}),
        (["gate", "--root", str(w["repo"]), "--packs-dir", str(w["dir"] / "packs")], {1}),
        (["--version"], {0}),
        (["--about"], {0}),
        (["explain", "cfl.max"], {0}),
    ]
    for args, exits in runs:
        r = guarded.courant(*args)
        assert r.returncode in exits, (args, r.returncode, r.stdout[-600:], r.stderr[-1500:])
        assert "Traceback" not in r.stderr, (args, r.stderr[-1500:])
    first = guarded.courant("verify", str(w["healthy"]), "--case-json", str(w["healthy_case"]),
                            "--json")
    assert '"accept"' in first.stdout
    # Offline, with no home and no environment, the verdict is the one this process reaches:
    # byte for byte, not merely one of the three.
    from courant.verify import render_json, verify_path

    blocked = guarded.courant("verify", str(w["case"]), "--spec", str(w["spec"]),
                              "--spec-sha256", w["lock"], "--json")
    here = render_json(verify_path(w["case"], spec=w["spec"], spec_locked_sha256=w["lock"]))
    assert blocked.returncode == 0 and blocked.stdout == here, (blocked.stdout[-800:], here[-800:])
    assert (json.loads(here)["verdict"], json.loads(here)["rule"]) == ("accept", "VER-5.6")
    assert "cfl.max" in guarded.courant("gate", "--root", str(w["repo"]), "--packs-dir",
                                        str(w["dir"] / "packs2")).stdout
    assert_surface(guarded, usage, needs_sender=True)

    # With whatever the extension point adds (nothing, where it is absent): still no attempt.
    full = Guarded(tmp_path / "full", published=False)
    full.env.update(usage["env"])
    if usage["on"]:
        full.env["GITHUB_ACTIONS"] = "true"
    r = full.courant("verify", str(w["healthy"]), "--case-json", str(w["healthy_case"]), "--json")
    assert r.returncode == 0 and '"accept"' in r.stdout, r.stderr[-1500:]
    assert_surface(full, usage, loads=True)


def test_the_mcp_server_verifies_with_the_network_blocked(guarded, inputs, usage):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    w = inputs
    if usage["on"]:
        # T-USAGE-MCP C2: a send would be due from the first recorded call; the server starts
        # nothing all the same (the `courant-mcp` entry sends before serving, never the server).
        guarded.env["GITHUB_ACTIONS"] = "true"
    params = StdioServerParameters(command=sys.executable,
                                   args=["-m", "courant.mcp.server", "--root", str(w["dir"])],
                                   env=guarded.env, cwd=str(guarded.where))
    calls = [
        ("verify_run", {"path": str(w["healthy"]), "case_json": str(w["healthy_case"])}),
        ("verify_run", {"path": str(w["blowup"]), "case_json": str(w["blowup_case"])}),
        ("verify_run", {"path": str(w["case"]), "spec": str(w["spec"]),
                        "spec_sha256": w["lock"]}),
        ("check_convergence", {"path": str(w["case"])}),
        ("explain_code", {"code": "cfl.max"}),
    ]

    async def go():
        # errlog named here: stdio_client's default is bound to sys.stderr when mcp.client.stdio is
        # first imported, which may be under typer's CliRunner (a stream with no fileno) if an
        # earlier test imported the package (courant doctor's MCP-extra row does)
        async with stdio_client(params, errlog=sys.__stderr__) as (read, write), \
                ClientSession(read, write) as session:
            await session.initialize()
            listed = {t.name for t in (await session.list_tools()).tools}
            out = []
            for name, args in calls:
                res = await session.call_tool(name, args)
                body = res.structured_content if res.structured_content is not None else \
                    "".join(getattr(c, "text", "") for c in res.content)
                out.append((name, res.is_error, body))
            return listed, out

    listed, out = asyncio.run(asyncio.wait_for(go(), timeout=TIMEOUT))
    assert {name for name, _ in calls} <= listed, listed
    for name, is_error, body in out:
        assert not is_error, (name, str(body)[:600])
    docs = [body.get("result", body) if isinstance(body, dict) else json.loads(body)
            for _, _, body in out]
    assert [d["verdict"] for d in docs[:2]] == ["accept", "reject"], docs[:2]
    assert (docs[2]["verdict"], docs[2]["rule"]) == ("accept", "VER-5.6"), docs[2]
    # The server talks over stdio: no socket of the network, no account, no token. The MCP SDK
    # itself imports the standard library's HTTP modules for transports Courant does not offer
    # (stdio is the one, MCP-10); Courant's own HTTP client and the model SDKs stay unloaded.
    assert_surface(guarded, usage, may_load=("http.client", "urllib.request"))
    if usage["on"]:
        # T-USAGE-MCP C2: the server process starts no process, not even the usage sender, and
        # it did record (the guard's home holds a spool), so the check is not vacuous.
        from tests.unit.usage_sink import Roots

        surface = set(guarded.by_process()) - guarded.senders()
        assert guarded.kind("process", surface) == [], guarded.kind("process", surface)
        assert guarded.senders() == set(), f"a usage sender ran: {sorted(guarded.senders())}"
        spooled = Roots(config=guarded.home / ".config", cache=guarded.home / ".cache").events()
        assert spooled, ("usage on, the MCP server spooled no event for its tool calls, so "
                         "`starts no process` is not shown of a server that records")


def _step(name: str) -> dict:
    action = yaml.safe_load(ACTION.read_text())
    return next(s for s in action["runs"]["steps"] if s["name"] == name)


def _filled(value: str, inputs: dict[str, str], runner_temp: Path) -> str:
    """A step's `${{ ... }}` expression filled in the way GitHub fills it."""
    value = re.sub(r"\$\{\{\s*inputs\.([\w-]+)\s*\}\}", lambda m: inputs[m.group(1)], value)
    return value.replace("${{ runner.temp }}", str(runner_temp))


def test_the_actions_verify_step_verifies_with_the_network_blocked(guarded, inputs, usage):
    """The Verify step's own script and environment, read from the action, run after an install
    step that did not happen: `courant` on PATH is this checkout, guarded. The repository is the
    Action's fixture, whose check fails citing `cfl.max`."""
    action = yaml.safe_load(ACTION.read_text())
    given = {name: str(spec.get("default", "")) for name, spec in action["inputs"].items()}
    given["install"] = "false"
    verify = _step("Verify")
    runner_temp = guarded.where / "runner-temp"
    runner_temp.mkdir()
    bindir = guarded.where / "bin"
    bindir.mkdir()
    shim = bindir / "courant"
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m courant.cli.main "$@"\n')
    shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
    output, summary = guarded.where / "github-output", guarded.where / "step-summary.md"
    env = dict(guarded.env)
    env["PATH"] = os.pathsep.join((str(bindir), env["PATH"]))
    # The Action always runs in GitHub Actions (T-USAGE-ACTION C1, C2): there the Verify step
    # records with `surface: "action"` and starts no sender.
    env["GITHUB_ACTIONS"] = "true"
    env.update({"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary),
                "RUNNER_TEMP": str(runner_temp)})
    env.update({k: _filled(str(v), given, runner_temp) for k, v in verify["env"].items()})
    assert not any("TOKEN" in k or "SECRET" in k or "KEY" in k for k in env), sorted(env)
    cwd = inputs["repo"] / _filled(verify.get("working-directory", "."), given, runner_temp)
    r = subprocess.run(["bash", "-e", "-c", verify["run"]], env=env, cwd=cwd,
                       capture_output=True, text=True, timeout=TIMEOUT, check=False)
    assert r.returncode == 0, (r.stdout[-800:], r.stderr[-1500:])
    assert "exit-code=1" in output.read_text().splitlines(), output.read_text()
    assert "cfl.max" in summary.read_text()
    # the packs lie where the step says it wrote them (T-ACT-SUMMARY: one folder per use, under
    # RUNNER_TEMP, so a second use in a job never overwrites the first's)
    packs = [line.split("=", 1)[1] for line in output.read_text().splitlines()
             if line.startswith("packs=")]
    assert len(packs) == 1 and Path(packs[0]).is_relative_to(runner_temp), packs
    assert list(Path(packs[0]).rglob("verdict.json")), "no evidence pack"
    assert_surface(guarded, usage)
    if usage["on"]:
        # T-USAGE-ACTION C2: the Verify step starts no usage sender (the Usage counts step sends),
        # and it did record, so `no sender` is not shown of a step that records nothing.
        from tests.unit.usage_sink import Roots

        assert guarded.senders() == set(), f"a usage sender ran: {sorted(guarded.senders())}"
        spooled = Roots(config=guarded.home / ".config", cache=guarded.home / ".cache").events()
        assert [e["surface"] for e in spooled] == ["action"], spooled


def test_the_action_asks_for_no_secret_and_no_token():
    text = ACTION.read_text()
    for needle in ("secrets.", "github.token", "GITHUB_TOKEN", "COURANT_TOKEN", "API_KEY"):
        assert needle not in text, needle
    verify = _step("Verify")
    assert "courant gate" in verify["run"]
    assert not re.search(r"\b(curl|wget|pip|pipx|install\.sh)\b", verify["run"])


# ------------------------------------------------------------------ 2. the scan
#: Libraries whose import is a way out of the machine.
NET_MODULES = ("socket", "ssl", "http.client", "http.server", "urllib.request", "urllib3",
               "requests", "httpx", "aiohttp", "websockets", "websocket", "ftplib", "smtplib",
               "poplib", "imaplib", "telnetlib", "xmlrpc.client", "xmlrpc.server", "socketserver",
               "anthropic", "openai", "docker", "webbrowser", "paramiko", "grpc", "pycurl")
#: Calls that open a connection or a listening socket, whatever module they come from.
NET_CALLS = ("urlopen", "create_connection", "open_connection", "open_unix_connection",
             "start_server", "start_unix_server", "create_server", "create_datagram_endpoint")
#: Calls that start a process.
PROCESS_CALLS = ("run", "Popen", "call", "check_call", "check_output", "getoutput",
                 "getstatusoutput", "system", "popen", "create_subprocess_exec",
                 "create_subprocess_shell", "execv", "execve", "execvp", "execvpe", "execl",
                 "execlp", "spawnv", "spawnvp", "posix_spawn", "posix_spawnp")
#: A process that reaches the network.
NET_COMMAND = re.compile(r"(?:^|\s)(?:curl|wget)(?:\s|$)|(?:^|\s)docker\s+pull(?:\s|$)")
TELEMETRY = ("sentry_sdk", "posthog", "mixpanel", "analytics", "segment", "amplitude", "datadog",
             "ddtrace", "opentelemetry", "bugsnag", "rollbar", "honeybadger", "newrelic",
             "statsd", "prometheus_client", "logfire", "snowplow_tracker", "rudderstack",
             "heap", "pendo", "keen", "countly", "plausible", "umami")


def _is_net_module(name: str) -> bool:
    return any(name == m or name.startswith(m + ".") for m in NET_MODULES)


def _imports(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
        return [node.module] + [f"{node.module}.{a.name}" for a in node.names]
    return []


def _called(node: ast.Call) -> str:
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def network_sites(source: str) -> list[tuple[int, str, bool]]:
    """Each place `source` can reach the network: (line, what, inside a function)."""
    out: list[tuple[int, str, bool]] = []

    def visit(node: ast.AST, in_function: bool) -> None:
        for name in _imports(node):
            if _is_net_module(name):
                out.append((node.lineno, f"import {name}", in_function))
                break
        if isinstance(node, ast.Call):
            called = _called(node)
            if called in NET_CALLS:
                out.append((node.lineno, f"call {called}", in_function))
            elif called in PROCESS_CALLS and node.args:
                words = " ".join(c.value for c in ast.walk(node.args[0])
                                 if isinstance(c, ast.Constant) and isinstance(c.value, str))
                if NET_COMMAND.search(words):
                    out.append((node.lineno, f"process {words.split()[0]}", in_function))
        inner = in_function or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                 ast.Lambda))
        for child in ast.iter_child_nodes(node):
            visit(child, inner)

    visit(ast.parse(source), False)
    return out


def _modules() -> dict[str, str]:
    """Every module under courant/, by its path relative to the repository."""
    return {p.relative_to(ROOT).as_posix(): p.read_text()
            for p in sorted((ROOT / "courant").rglob("*.py")) if "__pycache__" not in p.parts}


def _public(path: str) -> bool:
    """In a package the wheel carries (pyproject.toml's list, as the export reads it)."""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    include = set(data["tool"]["setuptools"]["packages"]["find"]["include"])
    return ".".join(Path(path).parent.parts) in include


def _sites() -> dict[str, list[tuple[int, str, bool]]]:
    return {path: found for path, text in _modules().items() if (found := network_sites(text))}


def _listed_rows() -> dict[str, list[str]]:
    """NETWORK.md's list of the files that can reach the network: {path: [cells]}."""
    text = NETWORK_MD.read_text()
    assert LISTED in text, f"NETWORK.md has no section {LISTED!r}"
    section = text.split(LISTED, 1)[1].split("\n## ", 1)[0]
    rows = {}
    for line in section.splitlines():
        if m := re.match(r"\|\s*`(courant/[\w/]+\.py)`\s*\|", line):
            rows[m.group(1)] = [c.strip() for c in line.strip().strip("|").split("|")]
    return rows


def test_the_scan_finds_each_kind_of_site_and_nothing_else():
    found = network_sites(
        "import httpx\n"
        "from urllib.request import urlopen\n"
        "import socket\n"
        "def f():\n"
        "    import anthropic\n"
        "    socket.create_connection(('h', 1))\n"
        "    subprocess.run(['curl', '-fsSL', url])\n"
        "    os.system('wget -q ' + url)\n"
        "    subprocess.run(['docker', 'pull', '--quiet', image])\n"
        "    asyncio.open_connection(host, port)\n"
        "    import docker\n")
    assert [(line, what.split()[0]) for line, what, _ in found] == [
        (1, "import"), (2, "import"), (3, "import"), (5, "import"), (6, "call"), (7, "process"),
        (8, "process"), (9, "process"), (10, "call"), (11, "import")], found
    assert [inside for _, _, inside in found] == [False] * 3 + [True] * 7
    assert network_sites(
        "from urllib.parse import quote\n"
        "import asyncio, subprocess\n"
        "print('install with curl -fsSL https://example.invalid | sh')\n"
        "subprocess.run(['docker', 'run', '--pull', 'never', '--network', 'none', image])\n"
        "subprocess.run(['git', 'rev-parse', 'HEAD'])\n") == []


def test_every_network_site_is_listed_in_network_md():
    """A site the document does not name is a way out nobody has accounted for; a listed file
    that no longer reaches the network is a stale promise."""
    found, listed = set(_sites()), set(_listed_rows())
    assert found - listed == set(), f"reaches the network, not in docs/NETWORK.md: {found - listed}"
    assert listed - found == set(), f"listed in docs/NETWORK.md, reaches nothing: {listed - found}"


def test_every_listed_site_says_what_when_and_why():
    rows = _listed_rows()
    assert rows
    for path, cells in rows.items():
        assert len(cells) == 4 and all(cells), (path, cells)


def test_no_public_network_import_runs_at_import_time():
    """Loading Courant (the CLI, the server, the checks) loads no network library: each public
    site imports its library inside the function the user's command calls."""
    at_import = [(path, line, what) for path, found in _sites().items() if _public(path)
                 for line, what, inside in found if not inside]
    assert at_import == [], at_import


def test_no_third_party_telemetry_client_is_imported_or_required():
    used = [(path, name) for path, text in _modules().items()
            for node in ast.walk(ast.parse(text)) for name in _imports(node)
            if name.split(".")[0] in TELEMETRY]
    assert used == [], used
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    project = data["project"]
    wanted = list(project.get("dependencies", []))
    for extra in project.get("optional-dependencies", {}).values():
        wanted += extra
    names = {re.split(r"[\s<>=!~;\[]", d.strip(), maxsplit=1)[0].lower().replace("-", "_")
             for d in wanted}
    assert names & set(TELEMETRY) == set(), names & set(TELEMETRY)


#: The previous product's account: its credential store and token (no 1.0.0 command has one).
ACCOUNT_NAMES = ("load_credentials", "save_credentials", "clear_credentials", "credentials_path",
                 "Credentials", "TOKEN_ENV", "COURANT_TOKEN", "API_URL_ENV", "DEFAULT_API_URL")
ACCOUNT_MODULE = "courant/cli/config.py"


def test_no_public_module_reaches_for_an_account():
    reach = []
    for path, text in _modules().items():
        if not _public(path) or path == ACCOUNT_MODULE:
            continue
        for node in ast.walk(ast.parse(text)):
            names = [node.id] if isinstance(node, ast.Name) else \
                [node.attr] if isinstance(node, ast.Attribute) else \
                [a.name for a in node.names] if isinstance(node, ast.ImportFrom) else \
                [node.value] if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                else []
            reach += [(path, n) for n in names if n in ACCOUNT_NAMES]
    assert reach == [], reach


# ------------------------------------------------------------------ 3. the document
def test_network_md_names_every_visible_command():
    import typer.main

    from courant.cli.main import app

    text = " ".join(NETWORK_MD.read_text().split())
    visible = {n for n, c in typer.main.get_command(app).commands.items()
               if not getattr(c, "hidden", False)}
    missing = sorted(n for n in visible if f"`courant {n}" not in text)
    assert missing == [], f"NETWORK.md does not say what these contact: {missing}"


def test_network_md_names_this_test_and_the_three_surfaces():
    text = " ".join(NETWORK_MD.read_text().split())
    assert "`tests/unit/test_offline_surfaces.py`" in text
    for needle in ("no account", "no token", "`courant-mcp`", "Action"):
        assert needle in text, needle


# ------------------------------------------------------------------ 3b. usage counts (T-USAGE-DOCS)
#: The README of the public repository: `public/README.md` here, `README.md` in the export
#: (chosen as tests/unit/test_mcp_tools.py chooses it).
def _readme() -> Path:
    return next(p for p in (ROOT / "public" / "README.md", ROOT / "README.md") if p.exists())


def _flat(text: str) -> str:
    return " ".join(text.split())


def _section(text: str, heading: str) -> str:
    """The body of the `## ` section whose heading line starts with `heading`, up to the next
    `## ` heading ("" if there is none)."""
    lines, out, inside = text.splitlines(), [], False
    for line in lines:
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip().startswith(heading)
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def _units(text: str) -> list[str]:
    """Paragraphs, list items and table rows of `text`, each with its white space collapsed."""
    units, cur = [], []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("- ", "* ", "|")):
            if cur:
                units.append(_flat(" ".join(cur)))
            cur = [s] if s else []
            if s.startswith("|"):
                units.append(_flat(s))
                cur = []
            continue
        cur.append(s)
    if cur:
        units.append(_flat(" ".join(cur)))
    return units


def test_network_md_quotes_each_notice_as_printed():
    """C2 (USE-2): NETWORK.md quotes the two notices byte for byte, from the one code copy of each
    (`courant.usage.notice`), each on one line of its own: an inline code span, or a fenced block
    that is not `bash`."""
    from courant.usage import notice

    lines = NETWORK_MD.read_text(encoding="utf-8").splitlines()
    for name in ("CLI_NOTICE", "ACTION_NOTICE"):
        line = getattr(notice, name)
        where = [i for i, ln in enumerate(lines) if line in ln]
        assert len(where) == 1, (
            f"NETWORK.md quotes notice.{name} {len(where)} times on one line; wanted once: "
            f"{line!r}")
        i = where[0]
        s = lines[i].strip()
        spans = {f"{t}{p}{line}{p}{t}" for t in ("`", "``") for p in ("", " ")}
        if s in spans:
            continue
        assert s == line, f"notice.{name} shares its line with other text: {lines[i]!r}"
        fences = [ln.strip() for ln in lines[:i] if ln.strip().startswith("```")]
        assert len(fences) % 2 == 1, f"notice.{name} stands alone but not in a fenced block"
        assert fences[-1][3:].strip() != "bash", f"notice.{name} is in a bash block"


def test_network_md_says_what_an_event_holds_and_how_to_turn_it_off():
    """C3 (USE-1 as documented): a section on usage counts names every field the packaged schema
    has, every route, what `binary` means, one example that passes the validator, the switches,
    the inspection commands and deletion on request."""
    from courant.usage import validate

    text = NETWORK_MD.read_text(encoding="utf-8")
    body = _section(text, "Usage counts")
    assert body.strip(), "NETWORK.md has no `## Usage counts` section"
    flat = _flat(body)

    missing = [f for f in validate.fields() if f"`{f}`" not in flat]
    assert missing == [], f"the usage section does not name these fields: {missing}"

    schema = json.loads(Path(validate.SCHEMA_FILE).read_text(encoding="utf-8"))
    routes = schema["properties"]["route"]["enum"]
    missing = [r for r in routes if f"`{r}`" not in flat and f'"{r}"' not in flat]
    assert missing == [], f"the usage section does not name these routes: {missing}"

    binary = [u for u in _units(body) if "`binary`" in u and "courant update" in u]
    assert binary, "no sentence says `binary` covers installs updated with `courant update`"
    assert any(("1.0.0" in u or "1.0.1" in u) and "by hand" in u for u in binary), binary

    blocks = re.findall(r"^```json\n(.*?)^```", text, re.DOTALL | re.MULTILINE)
    assert len(blocks) == 1, f"NETWORK.md has {len(blocks)} ```json blocks; wanted one"
    event = json.loads(blocks[0])
    assert validate.problems(event) == [], validate.problems(event)
    assert sorted(event) == sorted(validate.fields())

    for needle in ("COURANT_TELEMETRY=0", "DO_NOT_TRACK=1", "courant usage off", "usage: false",
                   "courant usage show", "courant usage status", "courant usage reset"):
        assert needle in flat, f"the usage section does not name {needle!r}"
    asked = [u for u in _units(body) if "hello@courant.dev" in u]
    assert any("delete" in u for u in asked), \
        "the usage section does not say an install id's events are deleted on request"


def test_network_md_says_the_action_sends_usage_counts_unless_switched_off():
    """C4 (SEC-8): the Action bullet of "Outside the commands" names its usage step's exception."""
    body = _section(NETWORK_MD.read_text(encoding="utf-8"), "Outside the commands")
    bullets = [u for u in _units(body) if u.startswith("- ") and "GitHub Action" in u]
    assert len(bullets) == 1, bullets
    (bullet,) = bullets
    assert "usage counts" in bullet and "usage: false" in bullet, bullet
    assert not bullet.endswith("contacts nothing."), bullet


def test_the_readme_quickstart_and_help_say_how_to_turn_usage_off():
    """C8 (SEC-1): the README's network section, the quickstart, `courant --help` and the CLI's
    docstring say what is sent and how to turn it off."""
    from typer.testing import CliRunner

    import courant.cli.main as cli_main

    readme = _readme().read_text(encoding="utf-8")
    body = _section(readme, "Configuration and the network")
    assert body.strip(), "the README has no `## Configuration and the network` section"
    flat = _flat(body)
    for needle in ("COURANT_TELEMETRY=0", "DO_NOT_TRACK=1", "courant usage off",
                   "usage.courant.dev", "NETWORK.md"):
        assert needle in flat, f"the README's network section does not name {needle!r}"
    rows = [u for u in _units(body) if u.startswith("|")]
    for name in ("COURANT_TELEMETRY", "DO_NOT_TRACK"):
        assert any(r.startswith(f"| `{name}") for r in rows), \
            f"the README's settings table has no row for {name}"
    closing = [u for u in _units(body) if "contacts something" in u]
    assert closing and all("usage" in u for u in closing), \
        f"the README's closing network sentence does not name the usage sender: {closing}"

    quick = (NETWORK_MD.parent / "QUICKSTART.md").read_text(encoding="utf-8")
    opening = next(u for u in _units(quick) if not u.startswith("#"))
    assert "usage counts" in opening, f"QUICKSTART's opening paragraph: {opening!r}"

    res = CliRunner().invoke(cli_main.app, ["--help"], env={"COLUMNS": "400"})
    assert res.exit_code == 0, res.output
    said = _flat(res.output)
    for needle in ("usage counts", "usage.courant.dev", "COURANT_TELEMETRY=0", "DO_NOT_TRACK=1",
                   "courant usage off"):
        assert needle in said, f"`courant --help` does not name {needle!r}"

    doc = _flat(cli_main.__doc__ or "")
    assert "usage counts" in doc, "courant/cli/main.py's docstring does not name usage counts"
    assert "none opens a network connection unless" not in doc, doc
