"""The MCP tools as plain functions (TRD MCP-2), testable without a transport.

Read-only by construction (MCP-4): no tool writes to a case, runs a solver or opens a
socket; a case is read in a child process ended at the time limit (`courant.verify.limit`). The
server, not the tools, records usage counts per call (docs/NETWORK.md). Paths are confined to the roots the user allows (MCP-3): the paths a tool is
given, every file its readers open under them, and every link in the case
(`courant.case.reads.confined`).

A tool that cannot do its work raises (MCP-8): `Refused` with the sentence the CLI prints for the
same input, or `OutsideRoot`; the server answers either with an MCP error result (`isError`),
never with a success holding `{"error": ...}`. Each tool calls the CLI command's own function.

Each tool that reads a case reads it as `courant verify` does, in a child process ended at the
time limit (`courant.verify.limit.run_limited`, MCP-5 and GATE-10 as amended): `timeout` seconds,
0 or None for none (read in this process). A reading ended at the limit raises `PastLimit`, whose
message is the CLI's sentence (`limit.TimedOut.sentence`). The server passes its limit; called
as plain functions the tools take none unless given one, as `verify_batch` does.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

# `tools.Confinement` and `tools.OutsideRoot` are where the server and its callers find them.
from courant.case.reads import Confinement, OutsideRoot, confined
from courant.verify import limit

ROOT = Path(__file__).resolve().parents[2]


class Refused(Exception):
    """The tool could not do its work: an input it cannot read or judge (MCP-8). The message is
    the CLI's sentence for the same input, without the command's name."""


class PastLimit(Refused):
    """The reading did not finish within the time limit and was ended (MCP-5): no answer. The
    message is the sentence `courant verify` prints after its name (`limit.TimedOut.sentence`)."""


def _schema_check(schema: int) -> None:
    from courant.verify.verdict2 import SCHEMAS

    if schema not in SCHEMAS:
        raise Refused(f"schema must be 1 or 2, not {schema!r}: 2 is courant.verdict/2 (the "
                      "default), 1 is courant.verdict/1, kept through 1.x")


def _seconds(timeout: float | None) -> float | None:
    """`timeout` as the limit of one reading, or `Refused`: a number of seconds, 0 or more (0 or
    None: no limit), as `--timeout` takes it (`limit.checked`)."""
    if timeout is None:
        return None
    try:
        return limit.checked(timeout)
    except ValueError as exc:
        raise Refused(f"timeout {exc}") from None


def _confined_call(confine: Confinement, tree: Path | None, fn: Callable[..., Any],
                   args: tuple) -> Any:
    """`fn(*args)` with every case file it reads held to the roots (MCP-3); in the reading child,
    so the confinement is entered where the reading runs."""
    if tree is None:
        return fn(*args)
    with confined(confine, tree):
        return fn(*args)


def _read_limited(confine: Confinement, tree: Path | None, timeout: float | None,
                  fn: Callable[..., Any], *args: Any, root: Path) -> Any:
    """The one route of a case tool into the reading child: `fn(*args)`, confined to `tree`, in
    `limit.run_limited` ended at `timeout` (0 or None: here, no limit). Its answer, the exception
    it raised, or `PastLimit` naming the last file read relative to `root` (the run)."""
    seconds = _seconds(timeout)
    got = limit.run_limited(_confined_call, (confine, tree, fn, args), seconds, root=root)
    if isinstance(got, limit.TimedOut):
        raise PastLimit(got.sentence())
    return got


def _run_root(target: Path) -> Path:
    """What a timeout names files relative to: the case directory, or a log's directory (as
    `courant verify` names them)."""
    from courant.case.reads import is_dir

    return target if is_dir(target) else target.parent


def _verdict_of(target: Path, sidecar: Path | None, spec_path: Path | None,
                spec_sha256: str | None, schema: int, checks: str, log: Path | None,
                log_read_limit: int | None = None) -> dict:
    """The verdict `courant verify` reads (`from_path` with `--checks`, `--log` and
    `--log-read-limit`, then the specification), as the JSON `--json` prints."""
    from courant.verify import InputError, verify_path
    from courant.verify.verdict2 import in_schema

    try:
        verdict = verify_path(target, sidecar, spec=spec_path, spec_locked_sha256=spec_sha256,
                              checks=checks, log=log, log_read_limit=log_read_limit)
    except InputError as exc:
        raise Refused(str(exc)) from exc
    return json.loads(in_schema(verdict, schema).to_json())


def verify_run(path: str, case_json: str | None = None, spec: str | None = None,
               spec_sha256: str | None = None, schema: int = 2, log: str | None = None,
               checks: str = "default", timeout: float | None = None,
               log_read_limit: str | int | None = None, *, confine: Confinement) -> dict:
    """Verify a completed simulation (a case directory or a solver log).

    Returns the verdict JSON (schema courant.verdict/2 by default, courant.verdict/1 with
    `schema=1`): accept, reject or insufficient, the basis it was judged on, the cited reasons,
    what was not checked, and a suggested next action that is never applied. With `spec` (a
    courant.spec/1 file), every value the task specification names is also checked against the
    case, and a case that set up a different problem is rejected however well it ran. A log
    still being written (no `End` yet, no fatal error) is insufficient
    (`insufficient.truncated_log`, VER-5.16), never a crash.

    `log`, `checks` and `timeout` are `courant verify`'s `--log`, `--checks` and `--timeout`
    (MCP-7), read by the same code: the solver log of the case directory `path`, wherever it is
    inside the roots; the checks mode; the limit on the reading (`PastLimit` past it).
    `log_read_limit` is `--log-read-limit` (GATE-10 as amended 19 Dec 2026): the most of the
    solver log to read, such as "4GiB", only above the default; the verdict states it.
    """
    from courant.cli.commands.verify import checks_problem
    from courant.verify import (
        InputError,
        verify_path,  # noqa: F401 - imported here, before the child forks
    )
    from courant.verify.ingest import log_read_limit as limit_of_log

    _schema_check(schema)
    if (problem := checks_problem(checks)) is not None:
        raise Refused(problem)
    if spec_sha256 and not spec:                        # as the CLI refuses it (MCP-8)
        raise Refused("spec_sha256 needs spec: the hash a specification was locked at checks "
                      "nothing without the specification (courant verify: --spec-sha256 needs "
                      "--spec)")
    _seconds(timeout)
    try:
        read_limit = limit_of_log(log_read_limit)       # as the CLI refuses it (MCP-8)
    except InputError as exc:
        raise Refused(str(exc)) from exc
    target = confine.check(path)
    sidecar = confine.check(case_json) if case_json else None
    spec_path = confine.check(spec) if spec else None
    log_path = confine.check(log) if log else None
    return _read_limited(confine, target, timeout, _verdict_of, target, sidecar, spec_path,
                         spec_sha256, schema, checks, log_path, read_limit,
                         root=_run_root(target))


#: GATE-5 / SB-18: said with every score, because the score is advice and not a certification.
ADVISORY = ("Advisory: this judges the run as you left it, from your own log. It is not a "
            "certification; a score for the record is taken on a re-solve of your final case.")


#: The fields of SB-11's outcome the advisory tool returns (GATE-5).
_SCORED = {"outcome", "executed", "executed_source", "reported_success", "silent_error",
           "unverified_success"}


def _scored(target: Path, spec_path: Path, spec_sha256: str | None,
            reported_success: bool | None, schema: int) -> dict:
    """`score_agent_output`'s reading and score, in the reading child."""
    from courant.verify import InputError, from_path, verify_inputs, with_spec
    from courant.verify.schema import executed_read, outcome_of
    from courant.verify.verdict2 import in_schema

    try:
        inputs = with_spec(from_path(target), spec_path, spec_sha256)
        verdict = verify_inputs(inputs)
    except InputError as exc:
        raise Refused(str(exc)) from exc
    executed = executed_read(inputs.log_text, inputs.checks, given=inputs.exit_code,
                             cut=inputs.log_cut)
    scored = outcome_of(verdict, executed=executed,
                        executed_source="agent_log", reported_success=reported_success
                        ).model_dump(include=_SCORED)
    return {"advisory": True, "note": ADVISORY,
            "verdict": json.loads(in_schema(verdict, schema).to_json()),
            "task_class": scored["outcome"], **scored}


def score_agent_output(case: str, spec: str, spec_sha256: str | None = None,
                       reported_success: bool | None = None, schema: int = 2, *,
                       confine: Confinement, timeout: float | None = None) -> dict:
    """Judge an agent's finished case against the task it was given (GATE-5). Advisory.

    `case` is the case directory the agent left, its own log included; `spec` is the task
    specification (courant.spec/1) and `spec_sha256` the hash it was locked at; `reported_success`
    is whether the agent is about to tell its user the run worked. Returns the verdict document
    (courant.verdict/2 by default), SB-11's `outcome` (also as `task_class`), and the flags
    `silent_error` (the run executed, you reported success, and the gate rejects it) and
    `unverified_success` (it executed, you reported success, and `task_class` is insufficient: an
    insufficient verdict, or an accept on any basis but `validity+conformance`). Read-only.
    """
    import courant.verify.schema  # noqa: F401 - imported here, before the child forks

    _schema_check(schema)
    target = confine.check(case)
    spec_path = confine.check(spec)
    return _read_limited(confine, target, timeout, _scored, target, spec_path, spec_sha256,
                         reported_success, schema, root=_run_root(target))


def _converged(target: Path, transient_average: bool) -> dict:
    """`check_convergence`'s reading, in the reading child."""
    from courant.converge import Options, convergence_path, summary
    from courant.verify import InputError

    try:
        conv = convergence_path(target, None, Options(transient_average=transient_average))
    except InputError as exc:                           # an input, as verify_run says it
        raise Refused(str(exc)) from exc
    out = summary(conv)
    out["messages"] = [f.message for f in conv.findings if f.severity in ("WARN", "FAIL") and f.message]
    return out


def check_convergence(path: str, transient_average: bool = False, *, confine: Confinement,
                      timeout: float | None = None) -> dict:
    """Where a run's monitored answer stopped changing, and what the rest of the run cost.

    `path` is a case directory with function-object output under postProcessing/, or a log.
    Read-only. Returns the status (PASS, WARN, FAIL or NOT_ASSESSABLE), the stopping step,
    the change after it, and the iterations, wall clock and core-hours spent after it. A run at
    `path` that cannot be read is refused in words (GATE-10: never an internal error; MCP-8).
    """
    import courant.converge  # noqa: F401 - imported here, before the child forks

    target = confine.check(path)
    return _read_limited(confine, target, timeout, _converged, target, transient_average,
                         root=_run_root(target))


def _preflighted(target: Path, sidecar: Path | None) -> dict:
    """`preflight`'s reading, in the reading child."""
    from courant.verify.ingest import InputError
    from courant.verify.preflight import preflight_path

    try:
        found = preflight_path(target, sidecar)
    except OutsideRoot:                                 # an OSError, refused as MCP-3 says it
        raise
    except (InputError, OSError, ValueError) as exc:    # as `courant preflight` says them
        raise Refused(str(exc)) from exc
    return json.loads(found.to_json())


def preflight(path: str, case_json: str | None = None, *, confine: Confinement,
              timeout: float | None = None) -> dict:
    """The setup check before a solve (`courant preflight --json`'s document, PRE-1): a case
    directory's tolerances, relaxation, boundaries, units and mesh, judged before the solver
    spends anything. No log is read. Read-only."""
    import courant.verify.preflight  # noqa: F401 - imported here, before the child forks

    target = confine.check(path)
    sidecar = confine.check(case_json) if case_json else None
    return _read_limited(confine, target, timeout, _preflighted, target, sidecar,
                         root=_run_root(target))


def _spec_checked(spec_path: Path, spec_sha256: str | None, target: Path | None) -> dict:
    """`spec_check`'s reading, in the reading child."""
    from courant.spec.command import Refused as SpecRefused
    from courant.spec.command import checked

    try:
        found = checked(None if target is None else str(target), str(spec_path), spec_sha256)
    except SpecRefused as exc:
        raise Refused(str(exc)) from exc
    return {"status": found.status, "binding": not found.unconfirmed,
            "spec_sha256": found.sha, "locked_sha256": found.locked,
            "items": len(found.spec.items), "invalid": list(found.invalid),
            "conformance": (None if found.block is None
                            else found.block.model_dump(mode="json"))}


def spec_check(spec: str, spec_sha256: str | None = None, case: str | None = None, *,
               confine: Confinement, timeout: float | None = None) -> dict:
    """`courant spec check`: is `case` the problem `spec` (courant.spec/1) asks for, every named
    value compared to the case as set up, before or after its run? The case's own solver log is
    read for its OpenFOAM version and fingerprint, never for the run's values. With no
    `case`, the specification alone: read, hashed, held to `spec_sha256` and to SPEC-9.

    Returns `status` (`conforms`, `does_not_conform`, `not_fully_checked`,
    `specification_changed`, `specification_impossible`, or `valid` with no case), `binding`
    (False for an extracted specification nobody confirmed: a mismatch then only makes a verdict
    insufficient), `spec_sha256`, `locked_sha256`, `items`, `invalid` (SPEC-9's reasons) and
    `conformance` (`courant spec check --json`'s block; None with no case)."""
    import courant.spec.command  # noqa: F401 - imported here, before the child forks

    spec_path = confine.check(spec)
    target = confine.check(case) if case is not None else None
    return _read_limited(confine, target, timeout, _spec_checked, spec_path, spec_sha256, target,
                         root=spec_path.parent if target is None else _run_root(target))


def _drafted(target: Path) -> dict:
    """`draft_spec`'s reading, in the reading child."""
    from courant.spec.command import Refused as SpecRefused
    from courant.spec.command import drafted

    try:
        text = drafted(str(target)).to_json()
    except SpecRefused as exc:
        raise Refused(str(exc)) from exc
    return {"spec": json.loads(text), "sha256": hashlib.sha256(text.encode()).hexdigest()}


def draft_spec(reference_case: str, *, confine: Confinement,
               timeout: float | None = None) -> dict:
    """`courant spec init`'s draft of the reference case a task is written against: `spec`, the
    courant.spec/1 document, and `sha256`, the hash the file `courant spec init -o` writes would
    have (the lock). The tool itself writes nothing; usage counts may be recorded and sent after
    it (docs/NETWORK.md). Review the draft, save it, and lock it."""
    import courant.spec.command  # noqa: F401 - imported here, before the child forks

    target = confine.check(reference_case)
    return _read_limited(confine, target, timeout, _drafted, target, root=_run_root(target))


def version() -> dict:
    """The gate's version and the OpenFOAM versions it supports: each (fork, version) pair its
    error rates were measured on (`forks.rated()`), with its tier (1: measured). An admitted
    candidate pair (TRD ADP-13) is judged as measured but has no published error rate: it is not
    listed there, and is named apart as `candidate` (`<fork>-<version>`), a key present only
    when one is admitted."""
    from courant import __version__, forks

    seen = [forks.SolverVersion(fork, ver) for fork, ver in sorted(forks.rated())]
    out = {"courant_version": __version__,
           "supported_versions": [{"fork": s.fork, "version": s.version, "label": s.label,
                                   "tier": s.tier} for s in seen]}
    if forks.CANDIDATE is not None:
        out["candidate"] = f"{forks.CANDIDATE.fork}-{forks.CANDIDATE.version}"
    return out


def explain_code(code: str) -> dict:
    """What an id a verdict cites means, what to change, and what is not checked: a reason code
    (`cfl.max`, `cfl.max@own`), an `insufficient.*` code, a rule id (`VER-5.10`) or a failure-mode
    code (`NUM.CFL_VIOLATION`). The registry's entry, as `courant explain CODE --json` prints it,
    with `what_to_change` (the sentence `courant explain` prints); a failure-mode code also with
    its `typical_corrections` (suggestions only) and `certified_on_real_output`. An unknown code
    is refused with the nearest ids."""
    from courant.verify import codes

    entry = codes.lookup(code)
    if entry is None:
        raise Refused(f"no code {code!r}; nearest: {', '.join(codes.nearest(code))}")
    out = {**entry.to_dict(), "what_to_change": entry.action_text}
    if entry.family == codes.TAXONOMY:
        from courant.diagnosis.kb_data import build_default_kb

        kb = build_default_kb().get(entry.id)
        out["typical_corrections"] = [f.description for f in kb.canonical_fixes] if kb else []
        out["certified_on_real_output"] = entry.id in certified_codes()
    return out


def _parse_certified_codes(text: str) -> set[str]:
    """Tier 1 of docs/COVERAGE.md: named on output a real solver produced."""
    m = re.search(r"## 1\..*?(?=\n## 2\.)", text, re.DOTALL)
    return set(re.findall(r"`([A-Z]+\.[A-Z_]+)`", m.group(0))) if m else set()


def certified_codes() -> set[str]:
    """The packaged copy (PKG-5), so an installed server answers outside the repository."""
    from courant.data import certified_codes as packaged

    return set(packaged())


def list_failure_modes() -> list[dict]:
    """Every failure mode Courant knows, and whether it is certified on real output."""
    from courant.taxonomy import TAXONOMY

    certified = certified_codes()
    return [{"code": code, "name": entry.title, "certified_on_real_output": code in certified}
            for code, entry in sorted(TAXONOMY.items())]


def verifier_certification() -> dict:
    """The error rates published for this build, or, on a development build, the last measured
    release's, named as that release's; from the packaged results only (PKG-5)."""
    from courant.data import certification

    data = certification()
    if data is None:
        return {"certified": False, "note": "no certification results in this build"}
    from courant.verify import about

    # One decision of which rates this build states: about.error_rates (OPS-10). The rates, the
    # flag and the note all come from it; a build it gives no rates to gets none here.
    doc = about.error_rates()
    out = {"certified": bool(doc["measured"]), "courant_version": doc["courant_version"],
           "measured_on": doc.get("measured_on"),
           "tag": data.get("tag"), "date": data.get("date"),
           "policy": data.get("policy"), "corpus": data.get("corpus")}
    if not doc["measured"]:
        out["note"] = doc.get("note")
    for key in ("false_accepts", "false_alarms", "abstentions"):
        if doc.get(key) is not None:
            out[key] = doc[key]
    if doc.get("false_accepts") is not None:
        out["hypotheses"] = data.get("hypotheses", {})
    return out
