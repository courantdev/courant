"""courant-mcp: stdio MCP server (TRD MCP-1). Needs the `mcp` extra (mcp>=2.2).

    courant-mcp --root ~/cases --root /scratch/runs

Every tool is read-only on your cases and confined to the given roots (default: the
current directory, unless that is /, the home directory or a directory that
holds it): every file the tools read, a file reached through a link included,
and every link in the case. The transport is stdio, the client starting the
server as its own process; a network transport is not offered (MCP-9).
"""

from __future__ import annotations

import argparse
import contextvars
import functools
import inspect
import json
import os
import sys
import threading
import typing
from collections.abc import Callable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any, cast

from courant.cli import exits
from courant.mcp import tools
from courant.usage import notice, record
from courant.verify import limit, verdict2
from courant.verify.ingest import LOG_READ_LIMIT, log_read_limit, read_cost, size_words
from courant.verify.schema import InputError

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


#: The `--max-log-read-limit` help of `courant-mcp` and `courant mcp` (one server, PKG-8).
MAX_LOG_READ_LIMIT_HELP = (
    f"The most of one solver log a verify_run call may ask to read with its log_read_limit, "
    f"such as 4GiB (KiB, MiB, GiB, TiB are powers of 1,024; default "
    f"{size_words(LOG_READ_LIMIT)}, the most courant verify reads, so no call raises it). "
    + read_cost("A call that raises it", "the call's timeout") + ", within --timeout.")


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


def build(roots: list[str] | None = None, timeout: float | None = TIMEOUT,
          max_log_read_limit: int | None = None):
    """The server: its tools confined to `roots`, a call's reading held to `timeout` seconds
    (MCP-5) and a call's `log_read_limit` to `max_log_read_limit` characters (None: the default
    `LOG_READ_LIMIT`, so no call raises it; GATE-10 as amended 19 Dec 2026)."""
    from mcp.server.mcpserver import MCPServer
    from mcp.types import ToolAnnotations

    from courant import __version__

    confine = tools.Confinement(cast("list[str | os.PathLike[str]]", roots or []))   # str is a root
    server = MCPServer(name="courant", instructions=INSTRUCTIONS, version=__version__)
    ro = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                         idempotent_hint=True, open_world_hint=False)
    declared: dict[str, frozenset[str]] = {}

    def add(fn) -> None:
        """Register `fn` as a tool, and keep its declared parameters for the usage event."""
        declared[fn.__name__] = frozenset(inspect.signature(fn).parameters)
        server.add_tool(fn, annotations=ro)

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

    ceiling = LOG_READ_LIMIT if max_log_read_limit is None else max_log_read_limit

    def read_limit_of(given: str | int | None) -> int | None:
        """A call's log read limit (GATE-10 as amended 19 Dec 2026): `log_read_limit()` of it,
        held to the server's (`courant mcp --max-log-read-limit`, by default the default). As with
        `timeout` (MCP-5), the operator is the trusted side of this boundary and the agent, whom a
        case can steer, is not: a raised limit costs the host memory in proportion to it, so no
        call reads more of a log than the operator allowed because it asked to (T-LOG-LIMIT's
        review: a gzip bomb read to 1TiB). Past it, or not a size, is `Refused` in words."""
        try:
            asked = log_read_limit(given)
        except InputError as exc:
            raise tools.Refused(str(exc)) from exc
        if asked is not None and asked > ceiling:
            raise tools.Refused(
                f"log_read_limit {asked:,} characters is above the {ceiling:,} this server lets a "
                "call read of one log; whoever runs the server can raise that with courant mcp "
                "--max-log-read-limit SIZE")
        return asked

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
                   checks: str = "default", timeout: float | None = None,
                   log_read_limit: str | int | None = None) -> dict:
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

        `log_read_limit` is `courant verify`'s `--log-read-limit`: the most of the solver log to
        read, such as "4GiB", where the default reads %(default)s and judges a longer log on its
        head (insufficient). A call may read at most %(ceiling)s, the server's limit
        (`courant mcp --max-log-read-limit`), set by whoever runs the server: by default the
        default, so no call raises it unless they allowed it; above it a call is an error
        result. %(cost)s, within the server's limit (`courant mcp --timeout`). The verdict
        states the limit (`tool.log_read_limit`), so it is never taken for the default's.
        """
        seconds = _guard("verify_run", lambda: limit_of(timeout), None)
        read_limit = _guard("verify_run", lambda: read_limit_of(log_read_limit), None)
        return _guard("verify_run", lambda: tools.verify_run(
            path, case_json, spec, spec_sha256, schema, log, checks, seconds, read_limit,
            confine=confine), seconds, child=True)

    verify_run.__doc__ = cast(str, verify_run.__doc__) % {
        "default": size_words(LOG_READ_LIMIT), "ceiling": size_words(ceiling),
        "cost": read_cost("A call that raises it", "`timeout`")}
    add(verify_run)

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
        and raises neither flag. A log longer than Courant reads (GATE-10) has an unknown end
        (`executed` null): it is judged by its verdict, never passes, and raises neither flag.
        """
        return _guard("score_agent_output", lambda: tools.score_agent_output(
            case, spec, spec_sha256, reported_success, schema, confine=confine,
            timeout=timeout), child=True)

    add(score_agent_output)

    def check_convergence(path: str, transient_average: bool = False) -> dict:
        """Where a run's monitored answer stopped changing, and what the rest of the run cost.

        Read-only. `path` is a case directory with function-object output under
        postProcessing/ (forces, forceCoeffs, surfaceFieldValue, probes), or a solver log.
        Set transient_average for a transient run whose answer is a time-average. A run that
        cannot be read at `path` is answered with an error result saying why.
        """
        return _guard("check_convergence", lambda: tools.check_convergence(
            path, transient_average, confine=confine, timeout=timeout), child=True)

    add(check_convergence)

    def preflight(path: str, case_json: str | None = None) -> dict:
        """Check a case's setup before the solver spends anything: tolerances, relaxation,
        boundaries, units and mesh (courant.preflight/1, as `courant preflight --json` prints
        it). `path` is the case directory; no log is read, since nothing has run yet.
        `case_json` is a captured-configuration sidecar (`*.case.json`), read instead of the
        case's files. Run behaviour is judged after the run, by verify_run."""
        return _guard("preflight", lambda: tools.preflight(path, case_json, confine=confine,
                                                           timeout=timeout), child=True)

    add(preflight)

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

    add(spec_check)

    def draft_spec(reference_case: str) -> dict:
        """Draft a task specification (courant.spec/1) from the reference case a task is
        written against, as `courant spec init` does: `spec` and `sha256`, the hash of the file
        it would write. The tool itself writes nothing; usage counts may be recorded and sent
        after it (docs/NETWORK.md). Draft it from the reference case, never from the run being
        judged, which would conform to itself; a person reviews it before it is locked."""
        return _guard("draft_spec", lambda: tools.draft_spec(reference_case, confine=confine,
                                                             timeout=timeout), child=True)

    add(draft_spec)

    # The tools that take no path: each answered through the same guard (GATE-10, MCP-8).
    for fn in (tools.explain_code, tools.list_failure_modes, tools.verifier_certification,
               tools.version):
        add(_guarded_by(_guard, fn))
    _record_calls(server, declared)
    # The tools and their declared parameters, read-only: the one table the usage recorder
    # intersects a call's arguments with, and the one `scripts/usage_metrics.py` keys U5 and U6
    # by (T-USAGE-METRICS-FIX C3). It opens nothing.
    server.courant_declared = MappingProxyType(declared)
    return server


#: Where a tool's result holds its verdict word (T-USAGE-MCP C1): `verdict` of verify_run's
#: document, `verdict.verdict` of score_agent_output's. Every other tool's event has none. The
#: last key is the word; the keys before it lead to the verdict document, whose `schema` says
#: whether the word is a `courant.verdict/1` word, mapped by `verdict2.FROM_V1` (T-USAGE-MCP-FIX F1).
VERDICT_AT = {"verify_run": ("verdict",), "score_agent_output": ("verdict", "verdict")}
#: The verdict words, from the gate's own type (no copy here).
DECISIONS = typing.get_args(verdict2.Decision)
#: The event's verdict word for a call that ends in an error result.
ERROR = "error"


def _record_calls(server, declared: dict[str, frozenset[str]]) -> None:
    """One usage event per tool call that comes over the transport (TRD USE-6; T-USAGE-MCP C1).

    The server's `call_tool` is wrapped, so the event is made once around the whole tool,
    whatever guards run inside it (verify_run's limit check included), after the result or the
    error is fixed, and the result and the error are returned and raised unchanged. The request's
    argument names, intersected with the tool's declared parameters, and the client's
    `clientInfo.name` are read from the SDK's request context; a call with none (an in-process
    `call_tool`) records nothing. `record.note` prints nothing, starts no process and never
    raises; it imports no network library. It may wait up to `state.RECORD_WAIT` for a lock
    another Courant process holds, so it runs on a worker thread (`_noted`): that wait delays
    only this call's reply, never the server's event loop or another request (T-REL-REVIEW-1-0-2
    X6, A9)."""
    call = server.call_tool

    async def call_tool(name: str, arguments: dict[str, Any], context=None):
        request = _request_of(context)
        if request is None or name not in declared:
            return await call(name, arguments, context)
        names = declared[name] & set(arguments or ())
        try:
            result = await call(name, arguments, context)
        except Exception:
            await _noted(name, names, ERROR, request)
            raise
        await _noted(name, names, _verdict_of(name, result), request)
        return result

    server.call_tool = call_tool


def _request_of(context) -> Any:
    """The SDK's request context of a call over the transport, or None."""
    try:
        return context.request_context if context is not None else None
    except Exception:                                      # noqa: BLE001 - not over a transport
        return None


async def _noted(tool: str, names: frozenset[str] | set[str], verdict: str | None,
                 request) -> None:
    """`_note` on a worker thread, awaited in a scope no cancellation enters: the event loop
    serves other requests while the note waits on a lock, the note is finished before the call's
    result or error is returned, and a note that cannot be started is dropped (USE-5)."""
    import anyio

    try:
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(_note, tool, names, verdict, request)
    except Exception:                                      # noqa: BLE001 - USE-5: dropped
        return


def _note(tool: str, names: frozenset[str] | set[str], verdict: str | None, request) -> None:
    try:
        params = request.session.client_params
        client = params.client_info.name if params is not None else None
    except Exception:                                      # noqa: BLE001 - no client named
        client = None
    try:
        record.note(tool, sorted(names), verdict, client)
    except BaseException:                                  # noqa: BLE001 - USE-5: a Ctrl-C in the
        # recorder's lock poll never replaces the tool's result or its error
        return


def _verdict_of(tool: str, result) -> str | None:
    """The verdict word of a tool's result: "error" for an error result, the word at
    `VERDICT_AT[tool]` when it is one of `verdict2.Decision`, else None. A word in a
    `courant.verdict/1` document (`schema` is `verdict2.SCHEMA_V1`) is first mapped through
    `verdict2.FROM_V1`, the table the gate's own reader uses (`to_v2`, `load_verdict`), so a call
    asked for either verdict major records the version 2 word (TRD USE-6, made precise 9 Dec
    2026; T-USAGE-MCP-FIX F1). Only the event changes; the result is never touched."""
    try:
        if getattr(result, "is_error", False):
            return ERROR
        path = VERDICT_AT.get(tool)
        if path is None:
            return None
        doc = getattr(result, "structured_content", None)
        if isinstance(doc, dict) and set(doc) == {"result"}:
            doc = doc["result"]
        if not isinstance(doc, dict):
            doc = json.loads("".join(getattr(c, "text", "") for c in result.content))
        for key in path[:-1]:
            doc = doc.get(key) if isinstance(doc, dict) else None
        if not isinstance(doc, dict):
            return None
        word = doc.get(path[-1])
        if doc.get("schema") == verdict2.SCHEMA_V1 and isinstance(word, str):
            word = verdict2.FROM_V1.get(word)
        return word if word in DECISIONS else None
    except Exception:                                      # noqa: BLE001 - no word, not an error
        return None


def serve(roots: list[str] | None, timeout: float | None = TIMEOUT,
          before: Callable[[Mapping[str, str]], Any] | None = None,
          max_log_read_limit: int | None = None) -> None:
    """Serve over stdio: `courant-mcp`'s and `courant mcp`'s one start, reached only after every
    refusal, usage error and `--print-config`. In order: `before(os.environ)` when given, then
    the start-up line, then stdio.

    `before` is the sender hook (`courant.usage.entry.before_serving`, passed in by the
    `courant-mcp` entry and by `courant mcp`): the sender hook runs here, after every refusal, so
    a start that is refused never starts the sender (TRD USE-6, made precise 9 Dec 2026;
    T-USAGE-MCP-FIX F2), and before the first message (T-USAGE-MCP C3, C5); the server imports
    neither `entry` nor `send`. `before` prints nothing and never raises (USE-5), so it is not
    guarded here. With usage on and (in CI, or the install id not yet shown the notice by a
    person's command), the start-up line (`notice.CLI_NOTICE`) is written once on stderr, never
    on stdout, and never marked shown (spec §5; review finding D; `record.serving`)."""
    if before is not None:
        before(os.environ)
    if record.serving(os.environ).line:
        notice.show(sys.stderr)
    # The ceiling is passed only when given, so a server started without it is built as before.
    raised = {} if max_log_read_limit is None else {"max_log_read_limit": max_log_read_limit}
    build(roots, timeout=timeout, **raised).run("stdio")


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


def _read_limit_arg(text: str) -> int | None:
    """`--max-log-read-limit`'s value: a size `ingest.log_read_limit` takes (None at the
    default); anything else a usage error (64), as `--timeout`'s is."""
    try:
        return log_read_limit(text)
    except InputError as exc:
        raise argparse.ArgumentTypeError(str(exc).replace("--log-read-limit",
                                                          "--max-log-read-limit")) from None


class _Parser(argparse.ArgumentParser):
    """VER-10: a usage error is 64 (argparse's own code is 2, the code of reject)."""

    def error(self, message: str):
        self.print_usage(sys.stderr)
        self.exit(exits.USAGE, f"{self.prog}: error: {message}\n")


def main(before: Callable[[Mapping[str, str]], Any] | None = None) -> None:
    """`courant-mcp`: parse, refuse or print the configuration, else `serve`. `before`, the
    sender hook, is passed to `serve` unchanged, so it runs only on a start that serves (the
    `courant-mcp` entry passes `courant.usage.entry.before_serving`; a direct call passes none)."""
    ap = _Parser(prog="courant-mcp", description=__doc__)
    ap.add_argument("--root", action="append", default=[],
                    help="a directory the tools may read (repeatable; default: cwd, unless "
                         "that is /, the home directory or a directory that holds it)")
    ap.add_argument("--timeout", type=_limit_arg, default=TIMEOUT, help=TIMEOUT_HELP)
    ap.add_argument("--max-log-read-limit", type=_read_limit_arg, default=None, metavar="SIZE",
                    help=MAX_LOG_READ_LIMIT_HELP)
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
    # Passed only when given, so a server started without it starts as before.
    raised = ({} if args.max_log_read_limit is None
              else {"max_log_read_limit": args.max_log_read_limit})
    serve(args.root, timeout=args.timeout, before=before, **raised)


if __name__ == "__main__":
    main()
