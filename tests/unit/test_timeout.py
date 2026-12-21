"""One time limit, enforced by ending a child process (TRD GATE-10 as amended 27 Nov 2026,
the 1.0.0 release spec R-IN-1; T-IN-TIMEOUT).

`courant verify` and `courant gate` read each run in a child ended at the limit
(`courant.verify.limit`): a read that never returns is exit 4 with one line naming the limit, the
file being read and the flag, and never a verdict, a pack or a record. A verdict that completes
is the same bytes in the child as in this process. The child and anything it started are killed
at the limit and on Ctrl+C: no process outlives the command.
"""

from __future__ import annotations

import gzip
import inspect
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from typer.testing import CliRunner

from courant.cli.main import app
from courant.verify import limit

ROOT = Path(__file__).resolve().parents[2]
DUCT = ROOT / "tests" / "fixtures" / "real_openfoam" / "duct" / "converged"
CORPUS = ROOT / "certification" / "corpus"
#: The checks mode under which foamlib's numeric-list parse still backtracks without bound on a
#: list cut mid-write (`tests/unit/test_review_070.py`, A6-1): `--checks 0.8.0`, 0.8.0's default,
#: since T-GATE-DEFAULT promoted `case.foam_linear` (TRD GATE-17; by default and under `next` the
#: cut phi gives a verdict).
BACKTRACKING_MODE = "0.8.0"
#: How long a test waits for a process to be gone before it calls it an orphan.
GONE_WITHIN = 10.0


def _cli(*args: str, env: dict | None = None, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "courant.cli.main", *args], capture_output=True,
                          text=True, timeout=timeout, check=False,
                          env={**os.environ, **(env or {})})


def _duct(tmp_path: Path) -> Path:
    case = tmp_path / "duct"
    shutil.copytree(DUCT, case)
    return case


def _phi_cut_mid_write(tmp_path: Path) -> Path:
    """The duct with its last `phi` cut inside its internalField list, as a run killed while
    writing leaves it (`tests/unit/test_review_070.py`, `_phi_cut_mid_write`)."""
    case = _duct(tmp_path)
    phi = case / "120" / "phi.gz"
    text = gzip.decompress(phi.read_bytes())
    phi.write_bytes(gzip.compress(text[: len(text) // 2]))
    return case


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True,
                         check=False)
    return bool(out.stdout.strip()) and not out.stdout.strip().startswith("Z")


def _gone(pids) -> bool:
    end = time.monotonic() + GONE_WITHIN
    while time.monotonic() < end:
        if not any(_alive(p) for p in pids):
            return True
        time.sleep(0.05)
    return False


#: `courant <args>` with Ctrl+C as Python's KeyboardInterrupt, even where the test runs in a
#: background job, which starts its processes with SIGINT ignored.
_INTERRUPTIBLE = ("import runpy, signal, sys; signal.signal(signal.SIGINT, "
                  "signal.default_int_handler); sys.argv = ['courant', *sys.argv[1:]]; "
                  "runpy.run_module('courant.cli.main', run_name='__main__')")


def _children(pid: int) -> list[int]:
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True,
                         check=True).stdout
    return [int(a) for a, b in (line.split() for line in out.splitlines()) if int(b) == pid]


# ------------------------------------------------------------------ the blocked read
def test_blocked_read_is_refused_at_the_limit(tmp_path):
    """A real read that never returns: foamlib backtracking on the cut phi. Exit 4, one line
    naming 2 s, `120/phi.gz` and `--timeout`, and nothing on stdout."""
    case = _phi_cut_mid_write(tmp_path)
    t0 = time.monotonic()
    out = _cli("verify", str(case), "--checks", BACKTRACKING_MODE, "--timeout", "2", timeout=60)
    took = time.monotonic() - t0
    assert out.returncode == 4, (out.returncode, out.stdout[-500:], out.stderr[-2000:])
    lines = out.stderr.splitlines()
    assert len(lines) == 1, out.stderr
    assert lines[0].startswith("courant verify: "), lines[0]
    assert "2 s" in lines[0] and "120/phi.gz" in lines[0] and "--timeout" in lines[0], lines[0]
    assert str(tmp_path) not in lines[0]                 # a relative path only (bundle leaks)
    assert out.stdout == ""
    assert took < 30, took


def _sentence(stderr: str, command: str) -> str:
    line, = stderr.splitlines()
    prefix = f"courant {command}: "
    assert line.startswith(prefix), line
    return line[len(prefix):]


def test_two_surfaces_same_sentence(tmp_path):
    """The same blocked input (the test hook blocks `system/controlDict`'s read, whatever the
    checks mode) through `courant verify --timeout 2` and `courant gate --timeout 2`: exit 4 and
    exit 4, the same sentence. The MCP leg is `tests/unit/test_mcp_tools.py::
    test_timeout_is_the_cli_limit` (T-MCP-ARGS)."""
    case = _duct(tmp_path)
    env = {limit.TEST_BLOCK_READ: "system/controlDict"}
    v = _cli("verify", str(case), "--timeout", "2", env=env, timeout=60)
    assert v.returncode == 4, (v.stdout[-500:], v.stderr)
    said = _sentence(v.stderr, "verify")
    assert said == limit.TimedOut(2.0, "system/controlDict").sentence()
    assert v.stdout == ""
    g = _cli("gate", "--root", str(tmp_path), "--paths", "duct", "--timeout", "2", env=env,
             timeout=60)
    assert g.returncode == 4, (g.stdout, g.stderr)
    assert said in g.stdout, g.stdout                   # the run's row and why the check fails
    assert len(g.stderr.splitlines()) == 1, g.stderr     # VER-10: one reason line
    assert "1 of 1 runs could not be read or judged" in g.stderr


def test_a_timeout_writes_no_verdict_pack_record_or_report(tmp_path):
    case = _duct(tmp_path)
    env = {limit.TEST_BLOCK_READ: "system/controlDict"}
    pack, record, html = tmp_path / "pack", tmp_path / "rec.json", tmp_path / "r.html"
    out = _cli("verify", str(case), "--timeout", "1", "--json", "--pack", str(pack), "--record",
               str(record), "--html", str(html), env=env, timeout=60)
    assert out.returncode == 4, out.stderr
    assert out.stdout == ""
    assert not pack.exists() and not record.exists() and not html.exists()
    assert len(out.stderr.splitlines()) == 1, out.stderr


def test_a_batch_row_that_times_out_says_error_with_the_sentence(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    _duct(runs)
    env = {limit.TEST_BLOCK_READ: "system/controlDict"}
    out = _cli("verify", "--batch", str(runs), "--timeout", "1", "--no-cache", env=env, timeout=60)
    assert out.returncode == 4, (out.stdout, out.stderr)
    row = next(line for line in out.stdout.splitlines() if line.endswith(")"))
    assert row.startswith("ERROR"), row
    assert limit.TimedOut(1.0, "system/controlDict").sentence() in row, row


# ------------------------------------------------------------------ determinism
def _corpus_logs() -> list[Path]:
    return sorted(CORPUS.glob("*.log.gz"))


def test_completed_verdict_bytes_unchanged():
    """The 31 corpus logs verified in the child (the default limit) and in this process
    (`--timeout 0`) give identical bytes and exit codes, in both schemas, and in a batch."""
    from courant.verify.batch import verify_batch

    logs = _corpus_logs()
    assert len(logs) == 31
    runner = CliRunner()
    for log in logs:
        side = log.with_name(log.name.removesuffix(".log.gz") + ".case.json")
        base = [str(log)] + (["--case-json", str(side)] if side.is_file() else [])
        for schema in ("2", "1"):
            child = runner.invoke(app, ["verify", *base, "--json", "--schema", schema])
            here = runner.invoke(app, ["verify", *base, "--json", "--schema", schema,
                                       "--timeout", "0"])
            assert child.exit_code == here.exit_code, log.name
            assert child.stdout == here.stdout, log.name
    limited = verify_batch(CORPUS, timeout=limit.DEFAULT_TIMEOUT).results
    unlimited = verify_batch(CORPUS).results
    assert [(t, None if v is None else v.to_json(), e) for t, v, e in limited] == \
        [(t, None if v is None else v.to_json(), e) for t, v, e in unlimited]
    assert len(limited) == 31 and not any(e for *_, e in limited)


def test_the_hook_unset_or_naming_no_read_file_changes_nothing(tmp_path, monkeypatch):
    """`COURANT_TEST_BLOCK_READ` only sleeps: naming a path no reader opens gives the bytes of
    the hook unset."""
    case = _duct(tmp_path)
    runner = CliRunner()
    monkeypatch.delenv(limit.TEST_BLOCK_READ, raising=False)
    unset = runner.invoke(app, ["verify", str(case), "--json"])
    monkeypatch.setenv(limit.TEST_BLOCK_READ, "no/such/file")
    named = runner.invoke(app, ["verify", str(case), "--json"])
    assert unset.exit_code == named.exit_code and unset.stdout == named.stdout
    assert unset.exit_code in (0, 2, 3)


def test_the_hook_is_read_in_one_place():
    hits = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "courant").rglob("*.py")
                  if "COURANT_TEST_BLOCK_READ" in p.read_text(encoding="utf-8"))
    assert hits == ["courant/verify/limit.py"], hits
    src = inspect.getsource(limit)
    assert src.count("os.environ.get(TEST_BLOCK_READ)") == 1
    assert "os.environ.get(TEST_BLOCK_READ)" in inspect.getsource(limit._child)


# ------------------------------------------------------------------ one default
def test_default_is_one_constant():
    """`--timeout` on `courant verify` and `courant gate` defaults to `limit.DEFAULT_TIMEOUT`
    and says so; no other module of theirs writes the number. (`courant mcp`'s is T-MCP-ARGS's.)"""
    import typer.main

    from courant.cli.commands import gate as gate_cmd
    from courant.cli.commands import verify as verify_cmd
    from courant.gate import run as gate_run
    from courant.verify import batch

    assert limit.DEFAULT_TIMEOUT == 600.0
    command = typer.main.get_command(app)
    for name in ("verify", "gate"):
        opt, = [p for p in command.commands[name].params if p.name == "timeout"]
        assert opt.default == limit.DEFAULT_TIMEOUT, name
        assert opt.opts == ["--timeout"], name
        assert f"default {limit.DEFAULT_TIMEOUT:g}" in (opt.help or ""), name
    for mod in (verify_cmd, gate_cmd, gate_run, batch):
        assert not re.search(r"\b600\b", inspect.getsource(mod)), mod.__name__


def test_zero_is_no_limit_and_runs_here():
    assert limit.run_limited(os.getpid, (), 0) == os.getpid()
    assert limit.run_limited(os.getpid, (), None) == os.getpid()
    assert limit.run_limited(os.getpid, (), 30) != os.getpid()


def test_a_negative_limit_is_a_usage_error(tmp_path):
    out = CliRunner().invoke(app, ["verify", str(_duct(tmp_path)), "--timeout", "-1"])
    assert out.exit_code == 64, out.output


def test_an_exception_in_the_child_is_raised_here():
    from courant.verify import InputError

    with pytest.raises(InputError, match="not there"):
        limit.run_limited(_raise_input_error, (), 30)


def _raise_input_error():
    from courant.verify import InputError

    raise InputError("not there")


# ------------------------------------------------------------------ no orphans
def _stub_starts_a_grandchild_and_sleeps(pidfile: str) -> None:
    """A reader that never returns and has started a process of its own."""
    grandchild = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    Path(pidfile).write_text(f"{os.getpid()} {grandchild.pid}")
    time.sleep(120)


def _pids(pidfile: Path, within: float = 30.0) -> list[int]:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if pidfile.is_file() and len(pidfile.read_text().split()) == 2:
            return [int(p) for p in pidfile.read_text().split()]
        time.sleep(0.05)
    raise AssertionError("the stub never started")


def test_at_the_limit_the_child_and_its_children_are_killed(tmp_path):
    pidfile = tmp_path / "pids"
    got = limit.run_limited(_stub_starts_a_grandchild_and_sleeps, (str(pidfile),), 3,
                            root=tmp_path)
    assert isinstance(got, limit.TimedOut) and got.seconds == 3.0
    pids = _pids(pidfile, within=1)
    assert _gone(pids), [p for p in pids if _alive(p)]


_CTRL_C_SCRIPT = """
import signal, sys
signal.signal(signal.SIGINT, signal.default_int_handler)
sys.path.insert(0, sys.argv[2])
from tests.unit.test_timeout import _stub_starts_a_grandchild_and_sleeps
from courant.verify import limit
limit.run_limited(_stub_starts_a_grandchild_and_sleeps, (sys.argv[1],), 60)
"""


def test_on_ctrl_c_the_child_and_its_children_are_killed(tmp_path):
    pidfile = tmp_path / "pids"
    parent = subprocess.Popen([sys.executable, "-c", _CTRL_C_SCRIPT, str(pidfile), str(ROOT)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        pids = _pids(pidfile)
        parent.send_signal(signal.SIGINT)
        parent.wait(timeout=GONE_WITHIN)
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait()
    assert parent.returncode != 0
    assert b"KeyboardInterrupt" in parent.stderr.read()
    assert _gone(pids), [p for p in pids if _alive(p)]


def test_ctrl_c_on_courant_verify_leaves_no_process(tmp_path):
    """The reader stub that sleeps (the test hook), through the command itself: Ctrl+C ends
    `courant verify` and its reading child with it."""
    case = _duct(tmp_path)
    parent = subprocess.Popen(
        [sys.executable, "-c", _INTERRUPTIBLE, "verify", str(case), "--timeout", "60"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, limit.TEST_BLOCK_READ: "system/controlDict"})
    try:
        end, kids = time.monotonic() + 30, []
        while not kids and time.monotonic() < end:
            time.sleep(0.2)
            kids = _children(parent.pid)
        assert kids, "no reading child was started"
        time.sleep(1.0)                                   # the child is in the blocked read
        parent.send_signal(signal.SIGINT)
        parent.wait(timeout=GONE_WITHIN)
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait()
    assert parent.returncode != 0
    assert _gone(kids), [p for p in kids if _alive(p)]
    assert not (case / "verdict.json").exists()


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGKILL], ids=["SIGTERM", "SIGKILL"])
def test_a_parent_ended_by_a_signal_leaves_no_process(tmp_path, sig):
    """`timeout 5 courant verify`, a CI cancel, `kill -9`: the parent dies without running its
    `finally`, and its reading child (in a group of its own) gets no signal. The child sees its
    parent gone and ends itself, and what it started, at once, not at the limit's alarm."""
    case = _duct(tmp_path)
    parent = subprocess.Popen(
        [sys.executable, "-m", "courant.cli.main", "verify", str(case), "--timeout", "60"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, limit.TEST_BLOCK_READ: "system/controlDict"})
    try:
        end, kids = time.monotonic() + 30, []
        while not kids and parent.poll() is None and time.monotonic() < end:
            time.sleep(0.2)
            kids = _children(parent.pid)
        assert kids, "no reading child was started"
        time.sleep(1.0)                                   # the child is in the blocked read
        parent.send_signal(sig)
        parent.wait(timeout=GONE_WITHIN)
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait()
    assert parent.returncode == -sig
    gone = _gone(kids)
    left = [p for p in kids if _alive(p)]
    for p in left:                                        # a failing test leaves no orphan
        try:
            os.killpg(p, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    assert gone, left


def test_at_the_limit_courant_verify_leaves_no_process(tmp_path):
    case = _duct(tmp_path)
    parent = subprocess.Popen(
        [sys.executable, "-m", "courant.cli.main", "verify", str(case), "--timeout", "2"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, limit.TEST_BLOCK_READ: "system/controlDict"})
    end, kids = time.monotonic() + 30, []
    while not kids and parent.poll() is None and time.monotonic() < end:
        time.sleep(0.1)
        kids = _children(parent.pid)
    parent.wait(timeout=60)
    assert parent.returncode == 4
    assert kids, "no reading child was seen"
    assert _gone(kids), [p for p in kids if _alive(p)]


# ------------------------------------------------------------------ ended from outside
# GATE-10 as amended 18 Dec 2026 (T-BIG-PARALLEL-READ): RM-45's reading of a 1.6 GB log was ended
# by a box's memory guard (SIGTERM) and said "the reading process ended without an answer (exit
# code -15)", an internal error. A child ended by a signal says which, the file and the limit.
def _note_then_end(path: str, how: str) -> None:
    """A reader that opens `path` (so the child tells the parent) and then ends: by `how`, a
    signal's name, or "exit" (no answer sent)."""
    from courant.case import reads

    with reads.reading(path):
        Path(path).read_bytes()
    if how == "exit":
        os._exit(3)
    os.kill(os.getpid(), getattr(signal, how))
    time.sleep(30)


@pytest.mark.parametrize("how", ["SIGTERM", "SIGKILL"])
def test_a_child_ended_from_outside_names_the_signal_the_file_and_the_limit(tmp_path, how):
    log = tmp_path / "log.chtMultiRegionFoam"
    log.write_text("Time = 1\n")
    got = limit.run_limited(_note_then_end, (str(log), how), 60, root=tmp_path)
    assert isinstance(got, limit.Ended) and isinstance(got, limit.TimedOut)
    assert (got.signum, got.file, got.seconds) == (getattr(signal, how), log.name, 60.0)
    said = got.sentence()
    assert said.startswith(f"reading log.chtMultiRegionFoam was ended by {how} from outside "
                           "Courant after "), said
    assert "within the time limit of 60 s, so the run was not judged" in said, said
    assert "without an answer" not in said and str(tmp_path) not in said


def test_a_child_ended_by_its_own_alarm_says_the_limit_and_the_file(tmp_path):
    log = tmp_path / "log.x"
    log.write_text("Time = 1\n")
    got = limit.run_limited(_note_then_end, (str(log), "SIGALRM"), 60, root=tmp_path)
    assert type(got) is limit.TimedOut and got == limit.TimedOut(60.0, "log.x")


def test_a_child_that_exits_without_an_answer_is_an_internal_error_naming_the_file(tmp_path):
    log = tmp_path / "log.x"
    log.write_text("Time = 1\n")
    with pytest.raises(RuntimeError, match=r"without an answer \(exit code 3\) while reading log\.x$"):
        limit.run_limited(_note_then_end, (str(log), "exit"), 60, root=tmp_path)


def test_courant_verify_says_the_signal_in_one_line_and_exits_4(tmp_path, monkeypatch):
    ended = limit.Ended(600.0, "log.chtMultiRegionFoam", signum=signal.SIGTERM, after=180.0)
    monkeypatch.setattr(limit, "run_limited", lambda *a, **k: ended)
    out = CliRunner().invoke(app, ["verify", str(_duct(tmp_path))])
    assert out.exit_code == 4, out.output
    assert f"courant verify: {ended.sentence()}" in out.output
    assert "internal error" not in out.output and "Traceback" not in out.output
