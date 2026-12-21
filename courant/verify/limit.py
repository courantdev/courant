"""One time limit on reading a run, enforced by ending a child process (TRD GATE-10, amended
27 Nov 2026; the 1.0.0 release spec R-IN-1).

`courant verify`, `courant verify --batch` and `courant gate` (so the Action) read each run in a
child process that is ended at the limit: a reader that never returns (foamlib backtracking on a
list cut mid-write, a file that blocks its reader) costs the limit, never the job. A run that
times out has no verdict: the command says so in one line naming the limit, the file being read
and the flag that raises it (`TimedOut.sentence`), and exits 4 (`courant.cli.exits.UNREADABLE`).
No verdict depends on speed: a reading that completes gives the same bytes in the child as in
this process (the result crosses the boundary as the caller's canonical JSON).

The limit is per run and has one default, `DEFAULT_TIMEOUT`, which every surface imports
(`--timeout` on `courant verify` and `courant gate`, the Action's `timeout` input through the
latter, `courant mcp --timeout` once T-MCP-ARGS reads it here). 0 or None is no limit: the
reading runs in this process, as before 1.0.0.

The child is forked where the system can fork (`START`), so it reads with this process's state:
the same modules, the same check set, and in a test the same network guard and patches. Where it
cannot (Windows) it is spawned, as `courant verify --batch --jobs` spawns its workers; the
function it runs must then be importable. With `--jobs N` each pool worker runs its run's child
itself: one mechanism, the deadline always carried by the process that reads.

No orphan: the child leads its own process group, and at the limit, on Ctrl+C or on any other
way out of `run_limited`, the group is killed (the child and anything it started) and the child
reaped. A parent ended by a signal (SIGTERM from `timeout` or a CI cancel, SIGKILL) runs no
`finally`, and the child, in a group of its own, gets no signal: so the child watches a pipe
whose writing end only the parent holds, and when it reads the end of it (the parent is gone)
it kills its group at once. An alarm a little after the limit is the last backstop, so nothing
reads on past it.

The child tells the parent each case file the readers open as it goes (`courant.case.reads.
watching`, the readers' own notes, VER-14), so a timeout names the file being read, by its path
relative to the run (never an absolute path: `tests/security/test_bundle_leaks.py`).

One test-only hook, read here in the child's entry and nowhere else: when `COURANT_TEST_BLOCK_READ`
names a relative path, the child sleeps when the readers open or note that path, so a test can
block a read on every surface whatever the checks mode. It only sleeps; unset, it does nothing.
"""

from __future__ import annotations

import math
import multiprocessing
import os
import signal
import sys
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: GATE-10: the limit on reading one run, in seconds, on every surface. Defined here only.
DEFAULT_TIMEOUT = 600.0
#: The flag that raises it, named in the sentence (`courant verify`, `courant gate`, `courant mcp`).
FLAG = "--timeout"
#: The test-only hook (module docstring). Read in `_child` alone.
TEST_BLOCK_READ = "COURANT_TEST_BLOCK_READ"
#: How the child is started: forked where the system can, else spawned (module docstring).
START = "fork" if "fork" in multiprocessing.get_all_start_methods() else "spawn"
#: How long after the limit the child ends itself whatever happens (`signal.alarm`).
_ORPHAN_GRACE = 30


def help_text() -> str:
    """The `--timeout` help, the same on every surface."""
    return (f"Seconds to read one run before it is stopped (default {DEFAULT_TIMEOUT:g}; 0: no "
            "limit). A run stopped at the limit has no verdict: one line names the limit and the "
            "file being read, and the exit code is 4.")


def checked(seconds: Any) -> float:
    """`seconds` as a time limit, or `ValueError` saying why: a finite number of seconds, 0 or
    more (0: no limit). The one check of a limit's value (`courant mcp --timeout`,
    `courant-mcp --timeout`, MCP `verify_run`'s `timeout`); its message follows the name."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
            or not math.isfinite(seconds) or seconds < 0:
        raise ValueError(f"must be a number of seconds, 0 or more (0: no limit), not "
                         f"{seconds!r}")
    return float(seconds)


@dataclass(frozen=True)
class TimedOut:
    """A reading ended at the limit. `file` is the last case file the readers opened, relative
    to the run, or None when none was opened yet."""

    seconds: float
    file: str | None
    flag: str = FLAG

    def sentence(self) -> str:
        """The one line every surface says, after its own `courant <command>: ` prefix."""
        what = f"reading {self.file}" if self.file else "reading the run"
        return (f"{what} did not finish within the time limit of {self.seconds:g} s, so the run "
                f"was not judged; {self.flag} SECONDS raises the limit (0: none)")


@dataclass(frozen=True)
class Ended(TimedOut):
    """A reading ended before the limit by a signal from outside Courant: a memory guard, the
    system's out-of-memory killer, a user's `kill` (GATE-10 as amended 18 Dec 2026,
    T-BIG-PARALLEL-READ: RM-45's 1.6 GB log, whose reading a box's memory guard ended with
    SIGTERM). No verdict, as at the limit: one line naming the signal, how long it had read, the
    limit and the file being read, never an internal error. A `TimedOut`, so every surface that
    says the limit's line says this one the same way."""

    signum: int = 0
    after: float = 0.0

    def sentence(self) -> str:
        what = f"reading {self.file}" if self.file else "reading the run"
        try:
            name = signal.Signals(self.signum).name
        except ValueError:
            name = f"signal {self.signum}"
        return (f"{what} was ended by {name} from outside Courant after {self.after:.0f} s, "
                f"within the time limit of {self.seconds:g} s, so the run was not judged; a "
                "system short of memory ends a process this way")


def _relative(path: str, root: str | None) -> str:
    """`path` as the timeout line names it: relative to the run, else its file name alone."""
    p = os.path.abspath(path)
    if root is not None:
        base = os.path.join(os.path.abspath(root), "")
        if p.startswith(base):
            return p[len(base):].replace(os.sep, "/")
    return os.path.basename(p)


def _end_when_parent_gone(alive) -> None:
    """In the child: block on the pipe only the parent writes to; its end means the parent is
    gone without `run_limited`'s `finally`, so end the child's group (the child and what it
    started), as `_kill` would have."""
    try:
        alive.recv_bytes()
    except (EOFError, OSError):
        pass
    if hasattr(os, "killpg"):
        try:
            os.killpg(0, signal.SIGKILL)
        except OSError:                 # pragma: no cover - the group is the child's own
            pass
    os._exit(1)


def _child(conn, fn: Callable[..., Any], args: tuple, root: str | None, seconds: float,
           alive, parent_end) -> None:
    """The child's entry: lead a process group, end it when the parent is gone, report each
    file opened, run `fn(*args)`, send ("ok", result) or ("error", exception)."""
    from courant.case import reads

    if hasattr(os, "setpgrp"):
        os.setpgrp()                    # killed as a group: the child and what it starts
    parent_end.close()                  # only the parent holds it: EOF here once it is gone
    threading.Thread(target=_end_when_parent_gone, args=(alive,), name="courant-read-parent",
                     daemon=True).start()
    if hasattr(signal, "alarm"):        # the last backstop: end a little past the limit
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
        signal.alarm(math.ceil(seconds) + _ORPHAN_GRACE)
    block = os.environ.get(TEST_BLOCK_READ) or None
    last: list[str | None] = [None]

    def opened(path: str) -> None:
        rel = _relative(path, root)
        if rel != last[0]:
            last[0] = rel
            conn.send(("open", rel))
        if block is not None and rel == block:
            time.sleep(10 * (seconds + _ORPHAN_GRACE))

    try:
        with reads.watching(opened):
            result = fn(*args)
    except BaseException as exc:        # noqa: BLE001 - raised again in the parent
        exc.add_note("".join(traceback.format_exception(exc)).rstrip())
        try:
            conn.send(("error", exc))
        except Exception:               # noqa: BLE001 - an exception that does not pickle
            conn.send(("error", RuntimeError(f"{type(exc).__name__}: {exc}")))
    else:
        conn.send(("ok", result))
    finally:
        conn.close()


def _kill(proc) -> None:
    """End the child's process group (the child and anything it started), then reap it."""
    if proc.pid is None:
        return
    if proc.is_alive():
        try:
            if hasattr(os, "killpg"):
                os.killpg(proc.pid, signal.SIGKILL)
            else:                       # pragma: no cover - Windows
                proc.kill()
        except (ProcessLookupError, PermissionError):
            proc.kill()
    proc.join()


def _no_answer(code: int | None, seconds: float, last: str | None, after: float) -> TimedOut:
    """The child ended without sending an answer (`run_limited`). Ended by its own alarm (the
    backstop a little past the limit): the limit's line. Ended by any other signal (a memory
    guard's SIGTERM, the out-of-memory killer's SIGKILL): `Ended`, naming it. Any other way out
    (an exit with no answer sent) is Courant's own fault: an internal error (GATE-10's line),
    which still names the file being read."""
    if code is not None and code < 0:
        if hasattr(signal, "SIGALRM") and -code == signal.SIGALRM:
            return TimedOut(seconds, last)
        return Ended(seconds, last, signum=-code, after=after)
    where = f" while reading {last}" if last else ""
    raise RuntimeError(f"the reading process ended without an answer (exit code {code}){where}")


def run_limited(fn: Callable[..., Any], args: tuple = (), seconds: float | None = DEFAULT_TIMEOUT,
                *, root: str | os.PathLike[str] | None = None) -> Any:
    """`fn(*args)` read in a child process ended at `seconds`: its result, or a `TimedOut`
    naming the limit and the last file the readers opened (relative to `root`, the run), or an
    `Ended` (a `TimedOut`) when a signal from outside ended the child first. An exception `fn`
    raises is raised here. `seconds` 0 or None: no limit, run in this process.

    `fn` returns something that pickles (a verdict's canonical JSON); with `START` "spawn" it
    must be importable as well."""
    if not seconds:
        return fn(*args)
    seconds = float(seconds)
    ctx = multiprocessing.get_context(START)
    recv, send = ctx.Pipe(duplex=False)
    alive, parent_end = ctx.Pipe(duplex=False)    # never written: its end tells the child
    proc = ctx.Process(target=_child, args=(send, fn, tuple(args),
                                            None if root is None else str(Path(root)), seconds,
                                            alive, parent_end),
                       name="courant-read", daemon=True)
    for stream in (sys.stdout, sys.stderr):    # a forked child flushes its copy: none to repeat
        stream.flush()
    started = time.monotonic()
    deadline = started + seconds
    last: str | None = None
    try:
        proc.start()
        send.close()                    # the child's end: EOF here once the child has gone
        alive.close()
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or not recv.poll(left):
                return TimedOut(seconds, last)
            try:
                kind, value = recv.recv()
            except EOFError:
                proc.join()
                return _no_answer(proc.exitcode, seconds, last, time.monotonic() - started)
            if kind == "open":
                last = value
            elif kind == "error":
                raise value
            else:
                return value
    finally:
        recv.close()
        _kill(proc)
        parent_end.close()


__all__ = ["DEFAULT_TIMEOUT", "FLAG", "START", "TEST_BLOCK_READ", "Ended", "TimedOut", "checked",
           "help_text", "run_limited"]
