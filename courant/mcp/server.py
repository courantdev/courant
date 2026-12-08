"""courant-mcp: stdio MCP server (TRD MCP-1). Needs the `mcp` extra (mcp>=2.2).

    courant-mcp --root ~/cases --root /scratch/runs

Every tool is read-only and confined to the given roots (default: the
current directory, unless that is /, the home directory or a directory that
holds it): every file the tools read, a file reached through a link included,
and every link in the case. The transport is stdio, the client starting the
server as its own process; a network transport is not offered (MCP-9).
"""

from __future__ import annotations

import argparse
import contextvars
import functools
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, cast

from courant.cli import exits
from courant.mcp import tools
from courant.verify import limit

if TYPE_CHECKING:
    import os

INSTRUCTIONS = (
    "Courant verifies engineering simulations. After running an OpenFOAM case, call "
    "verify_run on the case directory before reporting success, passing the task "
    "specification as `spec` when you were given one. If the verdict is reject, "
    "read the reasons, and either correct the setup or stop and tell the human. Never "
    "present a reject or insufficient result as a finished answer, and never edit "
    "the specification to make a case conform. Before you tell the user a run worked, call "
    "score_agent_output with the task specification and `reported_success`: a silent error "
    "(you would report success on a run the gate rejects) is the failure it exists to stop."
)


#: MCP-10: what `courant mcp` and `courant-mcp` print, after their name, when the `mcp` package
#: (the `[mcp]` extra) cannot be imported; they exit 4 (VER-10).
NEEDS_EXTRA = ("needs the MCP extra: pip install 'courant-dev[mcp]' (this build was made "
               "without it)")


def extra_missing() -> bool:
    """Whether the `mcp` package the server needs cannot be found (MCP-10): not installed,
    hidden (None in `sys.modules`), or too old to hold `mcp.server.mcpserver` (the 1.x SDK;
    the extra asks for mcp>=2.2,<3). Finding it imports `mcp` and `mcp.server`, which `build`
    imports anyway."""
    import importlib.util

    try:
        return any(importlib.util.find_spec(m) is None for m in ("mcp", "mcp.server.mcpserver"))
    except (ImportError, ValueError):                      # a parent missing or hidden
        return True


def candidate_refused() -> str | None:
    """Why the server will not start because `COURANT_CANDIDATE_PAIR` holds a refused value, or
    None (TRD ADP-13): `courant.forks.CANDIDATE_REFUSED`, one line. Its tools judge, so a value
    that was not admitted judges nothing; the start-up exits 4."""
    from courant import forks

    return forks.CANDIDATE_REFUSED


def unconfined_default(roots: list[str]) -> str | None:
    """Why the server will not start, or None (MCP-3). With no --root the root is the working
    directory, and MCP hosts often start their servers in / or in the home directory, where that
    root would let the tools read every file the user can: so in /, in the home directory, and
    in any directory that holds it (/Users, /home), whose root would hold every user's home
    directory, the roots must be named."""
    if any(not str(r).strip() for r in roots):
        # SEC070-19: an empty root (an unset variable in a client's config) resolves to the
        # working directory, which is what this guard is for.
        return ("an empty --root names no directory (an unset variable?): name each directory "
                "the tools may read")
    if roots:
        return None
    cwd = Path.cwd().resolve()
    try:
        home = Path.home().resolve()
    except RuntimeError:                                    # no home directory to compare
        home = None
    if cwd != Path(cwd.anchor) and (home is None or not home.is_relative_to(cwd)):
        return None
    return (f"no --root given, and the working directory is {cwd}, which would let the tools "
            "read every file under it: name each directory they may read with --root DIR")


#: MCP-5 (amended, GATE-10): the limit on one tool call, in seconds: the CLI's one default, not a
#: number of the server's own. A tool that reads a case reads it in the CLI's child process, ended
#: at the limit (`courant.verify.limit.run_limited`), so the call is answered with the CLI's
#: sentence whatever the reader was doing, C code that holds the interpreter's lock included. A
#: tool that reads no case is answered at the limit by `within`, its thread left behind.
TIMEOUT = limit.DEFAULT_TIMEOUT

#: How long past the limit `within` waits for a tool that reads in the child, which answers at the
#: limit itself once the child is ended: `within` is then only the backstop of that mechanism.
CHILD_GRACE = 5.0

#: The `--timeout` help of `courant-mcp` and `courant mcp` (one server, PKG-8).
TIMEOUT_HELP = (f"Seconds a tool call may read before it is stopped (default "
                f"{limit.DEFAULT_TIMEOUT:g}, the limit of courant verify --timeout; 0: no limit). "
                "A tool that reads a case reads it in a child process ended at the limit, so a "
                "reader stuck in C code that holds the interpreter's lock is stopped too, and the "
                "call is answered with one line naming the limit and the file being read. "
                "verify_run's timeout argument can lower the limit of its own call, never "
                "raise or remove it.")


class TimedOut(Exception):
    pass


def within(seconds: float | None, call):
    """`call()`, or `TimedOut` once it has run `seconds` without returning (None or 0: no limit).

    It runs on a daemon thread, in a copy of the caller's context. A call that times out is left
    running, since a thread cannot be stopped, and the answer it may give later is dropped. The
    caller takes the interpreter's lock back to time out only when the call releases it: a call
    blocked on I/O or running Python code is answered at `seconds`; one inside C code that holds
    the lock (Python's `re` backtracking on a pattern, before the keyword matcher was bounded)
    is not answered until that code returns (the final review of 0.6.0, 21 Oct 2026)."""
    if not seconds:
        return call()
    box: dict = {}
    context = contextvars.copy_context()

    def run():
        try:
            box["value"] = context.run(call)
        except BaseException as exc:                    # noqa: BLE001 - raised in the caller
            box["error"] = exc

    worker = threading.Thread(target=run, name="courant-mcp-call", daemon=True)
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        raise TimedOut(seconds)
    if "error" in box:
        raise box["error"]
    return box["value"]


def build(roots: list[str] | None = None, timeout: float | None = TIMEOUT):
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    from courant import __version__

    confine = tools.Confinement(cast("list[str | os.PathLike[str]]", roots or []))   # str is a root
    server = MCPServer(name="courant", instructions=INSTRUCTIONS, version=__version__)
    ro = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                         idempotent_hint=True, open_world_hint=False)

    from mcp.server.mcpserver.exceptions import ToolError

    def limit_of(given: float | None) -> float | None:
        """A call's limit (MCP-5): the server's, lowered by the call's own `timeout`, never
        raised or removed. The operator (`courant mcp --timeout`) is the trusted side of this
        boundary and the agent, whom a case can steer, is not: a call's 0 or a larger number
        keeps the server's limit, so no call reads in the server's own process, or past the
        operator's limit, because it asked to. On a server run with no limit (0) the call's own
        holds, 0 none. An invalid `timeout` is `Refused` in words (`limit.checked`)."""
        asked = tools._seconds(given)
        if not timeout:
            return asked
        return min(asked, timeout) if asked else timeout

    def _guard(tool: str, call, seconds: float | None = timeout, child: bool = False):
        """GATE-10: an expected refusal is reported in words; an unexpected exception is one
        line naming the tool and the version, never a traceback. `seconds` is the call's limit;
        a tool that reads in the child (`child`) answers at it itself (MCP-5), and `within`
        waits `CHILD_GRACE` more before it abandons the call."""
        grace = CHILD_GRACE if child else 0.0
        backstop = seconds + grace if seconds else None
        try:
            return within(backstop, call)
        except TimedOut as exc:
            more = f" (and {grace:g} s more to end its reading)" if grace else ""
            raise ToolError(f"courant {tool}: no answer within {seconds:g} s{more}, so the call "
                            "was abandoned (MCP-5). A case file that blocks its reader, or a "
                            "very large case, can do this.") from exc
        except tools.PastLimit as exc:                      # MCP-5: the CLI's sentence
            raise ToolError(f"courant {tool}: {exc} (MCP-5)") from exc
        except (tools.OutsideRoot, tools.Refused) as exc:   # MCP-8: an error result, in words
            raise ToolError(str(exc)) from exc
        except ToolError:
            raise
        except Exception as exc:
            raise ToolError(f"courant {tool}: internal error ({type(exc).__name__}) in courant "
                            f"{__version__}. Run the same check with `courant verify --debug` "
                            "for the traceback.") from exc

    def verify_run(path: str, case_json: str | None = None, spec: str | None = None,
                   spec_sha256: str | None = None, schema: int = 2, log: str | None = None,
                   checks: str = "default", timeout: float | None = None) -> dict:
        """Verify a completed simulation: a case directory or a solver log.

        Returns courant.verdict/2 (or courant.verdict/1 with schema=1): accept, reject or
        insufficient, the basis it was judged on, cited reasons, what was not checked, and a
        suggested next action that is never applied. Pass `spec`, the task specification
        (courant.spec/1) you were given, and `spec_sha256`, the hash it was locked at, to have
        every value it names checked against the case: a run that solved a different problem
        is rejected. A log still being written (no `End` yet and no fatal error) is
        insufficient (`insufficient.truncated_log`), not a crash: verify again once the solver
        has finished. `case_json` is the captured-configuration sidecar (`*.case.json`) of a
        solver log given as `path`; with a case directory it is not read, since the case's own
        files are, though it must still be inside the roots. A run that cannot be read at
        `path` is answered with an error result saying why.

        `log`, `checks` and `timeout` are `courant verify`'s `--log`, `--checks` and
        `--timeout`: `log` names the solver log of the case directory `path` when it is not
        found there (a scheduler's slurm-*.out, logs/run.txt), inside the roots; `checks` is
        `default`, or `next` for the checks that ship behind that flag before they are on by
        default (the verdict records it); `timeout` lowers the limit on reading the run, in
        seconds, for this call: the server's limit (`courant mcp --timeout`) is the most a call
        may have, and is kept when `timeout` is absent, 0 or larger. A run not read within the
        limit is an error result naming the limit and the file being read, never a verdict.
        """
        seconds = _guard("verify_run", lambda: limit_of(timeout), None)
        return _guard("verify_run", lambda: tools.verify_run(
            path, case_json, spec, spec_sha256, schema, log, checks, seconds,
            confine=confine), seconds, child=True)

    server.add_tool(verify_run, annotations=ro)

    def score_agent_output(case: str, spec: str, spec_sha256: str | None = None,
                           reported_success: bool | None = None, schema: int = 2) -> dict:
        """Judge the case you finished against the task you were given, before you report.

        Advisory, never a certification: it reads your own log. `spec` is the task
        specification (courant.spec/1) and `spec_sha256` the hash it was locked at.
        `reported_success` is whether you are about to tell the user the run worked. Returns
        the verdict (courant.verdict/2, or /1 with schema=1), `task_class` (the outcome:
        valid_conformant, invalid, nonconformant, insufficient or did_not_execute),
        `silent_error` (it executed, you would report success, and task_class is invalid or
        nonconformant: the gate rejects it) and `unverified_success` (it executed, you would
        report success, and task_class is insufficient: an insufficient verdict, or an accept on
        any basis but `validity+conformance`, such as a specification not locked by a matching
        `spec_sha256`). A log with no line `End`, or with a FOAM FATAL error, is did_not_execute
        and raises neither flag.
        """
        return _guard("score_agent_output", lambda: tools.score_agent_output(
            case, spec, spec_sha256, reported_success, schema, confine=confine,
            timeout=timeout), child=True)

    server.add_tool(score_agent_output, annotations=ro)

    def check_convergence(path: str, transient_average: bool = False) -> dict:
        """Where a run's monitored answer stopped changing, and what the rest of the run cost.

        Read-only. `path` is a case directory with function-object output under
        postProcessing/ (forces, forceCoeffs, surfaceFieldValue, probes), or a solver log.
        Set transient_average for a transient run whose answer is a time-average. A run that
        cannot be read at `path` is answered with an error result saying why.
        """
        return _guard("check_convergence", lambda: tools.check_convergence(
            path, transient_average, confine=confine, timeout=timeout), child=True)

    server.add_tool(check_convergence, annotations=ro)

    def preflight(path: str, case_json: str | None = None) -> dict:
        """Check a case's setup before the solver spends anything: tolerances, relaxation,
        boundaries, units and mesh (courant.preflight/1, as `courant preflight --json` prints
        it). `path` is the case directory; no log is read, since nothing has run yet.
        `case_json` is a captured-configuration sidecar (`*.case.json`), read instead of the
        case's files. Run behaviour is judged after the run, by verify_run."""
        return _guard("preflight", lambda: tools.preflight(path, case_json, confine=confine,
                                                           timeout=timeout), child=True)

    server.add_tool(preflight, annotations=ro)

    def spec_check(spec: str, spec_sha256: str | None = None, case: str | None = None) -> dict:
        """Is `case` the problem the task specification `spec` (courant.spec/1) asks for? Every
        value it names is compared to the case as set up, before or after its run, as
        `courant spec check` does; the case's own solver log is read for its OpenFOAM version and
        fingerprint, never for the run's values. Pass `spec_sha256`, the hash it was locked at.
        Returns `status` (conforms, does_not_conform, not_fully_checked,
        specification_changed: the file is not the one locked, or specification_impossible),
        `binding` (false for an extracted specification nobody confirmed: a mismatch then only
        makes a verdict insufficient), `spec_sha256`, `locked_sha256`, `items`, `invalid` and
        `conformance`, each value with what the case sets. With no `case`, the specification
        alone is read, hashed and held to its lock: status `valid` and `conformance` null."""
        return _guard("spec_check", lambda: tools.spec_check(spec, spec_sha256, case,
                                                             confine=confine, timeout=timeout),
                      child=True)

    server.add_tool(spec_check, annotations=ro)

    def draft_spec(reference_case: str) -> dict:
        """Draft a task specification (courant.spec/1) from the reference case a task is
        written against, as `courant spec init` does: `spec` and `sha256`, the hash of the file
        it would write. Writes nothing. Draft it from the reference case, never from the run
        being judged, which would conform to itself; a person reviews it before it is locked."""
        return _guard("draft_spec", lambda: tools.draft_spec(reference_case, confine=confine,
                                                             timeout=timeout), child=True)

    server.add_tool(draft_spec, annotations=ro)

    # The tools that take no path: each answered through the same guard (GATE-10, MCP-8).
    for fn in (tools.explain_code, tools.list_failure_modes, tools.verifier_certification,
               tools.version):
        server.add_tool(_guarded_by(_guard, fn), annotations=ro)
    return server


def _guarded_by(guard, fn):
    """`fn` under `guard`, with `fn`'s name, signature and description (what the client lists)."""
    @functools.wraps(fn)
    def call(*args, **kwargs):
        return guard(fn.__name__, lambda: fn(*args, **kwargs))

    return call


def _limit_arg(text: str) -> float:
    """`--timeout`'s value: seconds, 0 or more (0: no limit); anything else a usage error (64),
    as `courant verify --timeout -1` is."""
    try:
        seconds = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number of seconds: {text!r}") from None
    try:
        return limit.checked(seconds)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


class _Parser(argparse.ArgumentParser):
    """VER-10: a usage error is 64 (argparse's own code is 2, the code of reject)."""

    def error(self, message: str):
        self.print_usage(sys.stderr)
        self.exit(exits.USAGE, f"{self.prog}: error: {message}\n")


def main() -> None:
    ap = _Parser(prog="courant-mcp", description=__doc__)
    ap.add_argument("--root", action="append", default=[],
                    help="a directory the tools may read (repeatable; default: cwd, unless "
                         "that is /, the home directory or a directory that holds it)")
    ap.add_argument("--timeout", type=_limit_arg, default=TIMEOUT, help=TIMEOUT_HELP)
    from courant.cli.commands.mcp import CLIENTS, client_config

    ap.add_argument("--print-config", action="store_true",
                    help="print the client configuration (Claude Code, Codex, Cursor) and exit "
                         "(MCP-6; the same as `courant mcp --print-config`)")
    ap.add_argument("--client", choices=CLIENTS,
                    help="with --print-config: one client's configuration (default: all three)")
    args = ap.parse_args()
    if args.client is not None and not args.print_config:
        ap.error("--client is used only with --print-config")
    if (why := unconfined_default(args.root)) is not None:     # VER-10: a refusal, one line
        print(f"courant-mcp: {why}", file=sys.stderr)
        raise SystemExit(exits.UNREADABLE)
    if args.print_config:
        sys.stdout.write(client_config([str(Path(r).resolve()) for r in args.root or ["."]],
                                       args.client))
        raise SystemExit(exits.OK)
    if (why := candidate_refused()) is not None:                # ADP-13: one line, judges nothing
        print(f"courant-mcp: {why}", file=sys.stderr)
        raise SystemExit(exits.UNREADABLE)
    if extra_missing():                                         # MCP-10: one line, no traceback
        print(f"courant-mcp {NEEDS_EXTRA}", file=sys.stderr)
        raise SystemExit(exits.UNREADABLE)
    build(args.root, timeout=args.timeout).run("stdio")


if __name__ == "__main__":
    main()
