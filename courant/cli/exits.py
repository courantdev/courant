"""The exit code of every `courant` command, in one place, frozen for 1.x (TRD VER-10 as amended
27 Nov 2026, GATE-1; the 1.0.0 release spec R-CLI-1).

Two tables. (a) A command that judges one run (`verify`, `convergence`, `watch` at its end):
0 accept, 2 reject, 3 insufficient, 4 could not read, 5 a pack or record that does not re-derive.
(b) A command that judges many runs or applies a rule (`gate` and the Action's `exit-code`
output: 0, 1, 4; `verify --batch` and `audit`: the worst-of rule over table (a); `precheck`;
`preflight`; `spec check`), and every other visible command's own outcomes. Three rows hold for
every command: a usage error is 64 (sysexits' EX_USAGE: never 1 or 2, which 0.8.0 gave and which
is the code of reject), an internal error is 4 with one line (GATE-10), and an interrupt is 130.

No other module writes an exit code as a number or maps a verdict to one: each imports its names
from here (tests/unit/test_exit_codes.py lints the public packages for it). `courant explain exit`
prints `render()`, and the documentation renders `rows()`. Nothing is imported: any layer may use
this module.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass

# ------------------------------------------------------------------------- table (a): one run
ACCEPT = 0
REJECT = 2
INSUFFICIENT = 3
#: The inputs could not be read, an option was refused, or nothing could be judged. Every exit 4
#: prints one reason line on stderr.
UNREADABLE = 4
#: `--check-pack`, `--check-record`, `precheck --check`, `report`: the evidence does not re-derive.
MISMATCH = 5

# ------------------------------------------------------------------------- table (b): a rule
GATE_PASS = 0
GATE_FAIL = 1
GATE_UNJUDGED = UNREADABLE
#: A command that did what it was asked and judged nothing (`spec hash`, `demo`, `version`, ...).
OK = 0
#: `update` only: it could not update, and nothing was replaced.
FAILED = 1
#: `test run` only: stopped before scoring (the model door refused the judge, or a quota stop).
STOPPED = 3

# ------------------------------------------------------------------------- every command
USAGE = 64
INTERNAL = UNREADABLE
#: Ctrl-C: typer's own code for an interrupt, kept by `watch`, which says the run is untouched.
INTERRUPTED = 130

#: GATE-1: either verdict major's word to its code (`courant.verdict/2` and `/1`).
VERDICT_V2: dict[str, int] = {"accept": ACCEPT, "reject": REJECT, "insufficient": INSUFFICIENT}
BY_VERDICT: dict[str, int] = {"TRUSTWORTHY": ACCEPT, "NOT_TRUSTWORTHY": REJECT,
                              "NOT_ASSESSABLE": INSUFFICIENT, **VERDICT_V2}
#: `courant convergence`: a converged answer (PASS, or WARN) is 0.
CONVERGENCE: dict[str, int] = {"PASS": ACCEPT, "WARN": ACCEPT, "FAIL": REJECT,
                               "NOT_ASSESSABLE": INSUFFICIENT}
#: `courant preflight`.
PREFLIGHT: dict[str, int] = {"NO_SETUP_FAULT_FOUND": ACCEPT, "SETUP_FAULT": REJECT,
                             "NOT_ASSESSABLE": INSUFFICIENT}

#: The worst-of rule (`verify --batch`, `audit`): reject, then insufficient, then unreadable,
#: then accept. An insufficient run outranks an unreadable one (VPA-CLI-4, open).
_WORST_FIRST = (REJECT, INSUFFICIENT, UNREADABLE, ACCEPT)


def worst_of(codes: Iterable[int]) -> int:
    """The batch's code from its runs' table (a) codes: the first of reject, insufficient,
    unreadable and accept that any run has. No run at all is 4: nothing was judged (SEC070-12)."""
    seen = set(codes)
    if not seen <= set(_WORST_FIRST):
        raise ValueError(f"not a run's code under table (a): {sorted(seen - set(_WORST_FIRST))}")
    return next((c for c in _WORST_FIRST if c in seen), UNREADABLE)


def unjudged_line(command: str, unjudged: int, total: int) -> str:
    """The one reason line a many-run command (`verify --batch`, `audit`, `gate`) prints on stderr
    when it exits 4, beside its report on stdout."""
    if not total:
        return f"courant {command}: no run was found: nothing was judged"
    return f"courant {command}: {unjudged} of {total} runs could not be read or judged"


# ------------------------------------------------------------------------- the tables
EVERY = "every command"


@dataclass(frozen=True)
class Row:
    table: str          # "a", "b", or "all" for the rows that hold for every command
    command: str
    code: int
    meaning: str


def _rows(table: str, command: str, *pairs: tuple[int, str]) -> tuple[Row, ...]:
    return tuple(Row(table, command, code, meaning) for code, meaning in pairs)


_READ = (UNREADABLE, "the inputs could not be read, or an option was refused (one line says why)")

ONE_RUN: tuple[Row, ...] = (
    *_rows("a", "verify",
           (ACCEPT, "accept"), (REJECT, "reject"), (INSUFFICIENT, "insufficient"), _READ,
           (MISMATCH, "--check-pack or --check-record: the pack or record does not re-derive")),
    *_rows("a", "convergence",
           (ACCEPT, "the answer converged (PASS, or WARN)"),
           (REJECT, "it did not reach a fixed point (FAIL)"),
           (INSUFFICIENT, "not assessable (NOT_ASSESSABLE)"), _READ),
    *_rows("a", "watch",
           (ACCEPT, "at its end the verdict is accept"),
           (REJECT, "at its end the verdict is reject; with --exit-on-fail, the first FAILING state"),
           (INSUFFICIENT, ("at its end the verdict is insufficient, or the log went idle without "
                           "the solver's End; with --once, a run still going (no End, not "
                           "FAILING)")),
           (UNREADABLE, "no such case or log, or no solver log in it")),
)

_WORST = (
    (ACCEPT, "every run is accepted"),
    (REJECT, ("a run is rejected: the worst of the runs' codes under table (a), in the order "
              "reject, insufficient, unreadable, accept")),
    (INSUFFICIENT, "no run is rejected, and one is insufficient"),
    (UNREADABLE, ("no run is rejected or insufficient, and one could not be read; or no run was "
                  "found (one line on stderr says how many)")),
)

MANY_RUNS: tuple[Row, ...] = (
    *_rows("b", "gate",
           (GATE_PASS, "the check passes under fail-on (also the Action's exit-code output)"),
           (GATE_FAIL, "a judged run fails the check"),
           (GATE_UNJUDGED, ("something could not be judged: a configuration error, a pattern that "
                            "matches no run, a run with no output, an unreadable input (one line "
                            "on stderr says why or how many)"))),
    *_rows("b", "verify --batch", *_WORST),
    *_rows("b", "audit", *_WORST),
    *_rows("b", "precheck",
           (OK, ("the archive was written, whatever the verdicts in it, with the counts on its "
                 "last line; with --check, it is intact")),
           (UNREADABLE, ("no run was found, an option was refused, or the archive is not a "
                         "readable zip")),
           (MISMATCH, "--check: the archive does not re-derive")),
    *_rows("b", "preflight",
           (ACCEPT, "no setup fault found (NO_SETUP_FAULT_FOUND)"),
           (REJECT, "a setup fault (SETUP_FAULT)"),
           (INSUFFICIENT, "not assessable: no readable configuration"), _READ),
    *_rows("b", "spec check",
           (ACCEPT, "every value the specification names matches"),
           (REJECT, "a value does not match"),
           (INSUFFICIENT, ("a value could not be read, the specification is impossible in itself, "
                           "it is not the one --spec-sha256 locked, or a value does not match an "
                           "extracted specification nobody confirmed")), _READ),
    *_rows("b", "spec init", (OK, "the draft was written"), _READ),
    *_rows("b", "spec hash", (OK, "the hash was printed"), _READ),
    *_rows("b", "spec extract",
           (OK, "the draft was printed (and written with -o)"),
           (UNREADABLE, "no task file, a refused option, or no model may extract it")),
    *_rows("b", "spec confirm", (OK, "the review was recorded and the new hash printed"), _READ),
    *_rows("b", "spec lock", (OK, "the hash was printed"), _READ),
    *_rows("b", "report",
           (OK, "the report was written"),
           (UNREADABLE, "not an archive or a pack this build reads, or an option was refused"),
           (MISMATCH, "the evidence failed its own check")),
    *_rows("b", "pack check",
           (OK, "the pack's signature verifies and its verdict re-derives byte for byte"),
           (UNREADABLE, ("the public key is not 32 bytes of hex, this install has no "
                         "cryptography package, or another courant version made the pack (one "
                         "line says which)")),
           (MISMATCH, ("the pack is not signed, a byte of it or of its signature changed, it was "
                       "signed with another key, or its verdict does not re-derive"))),
    *_rows("b", "history",
           (OK, ("the recorded verdicts were listed (none found is still 0, and says so), and "
                 "with --html the page was written")),
           (UNREADABLE, ("a path does not exist, or the page would be written over a record or "
                         "report it lists or through a link, or could not be written"))),
    *_rows("b", "explain",
           (OK, "the entry (or, for `exit`, these tables) was printed"),
           (UNREADABLE, "no entry has this id")),
    *_rows("b", "mcp",
           (OK, "the server ended, or --print-config printed the configuration"),
           (UNREADABLE, ("a start-up refusal: no --root where the default would be /, the home "
                         "directory or one that holds it, or the MCP extra is missing"))),
    *_rows("b", "doctor",
           (OK, ("the installation was described, with the case's version, tier and zone when "
                 "one is named (or the support bundle written)")),
           (UNREADABLE, ("the support bundle could not be written, or the case named does not "
                         "exist or could not be read"))),
    *_rows("b", "update",
           (OK, "updated, a pip installation (pip owns it), or --check"),
           (FAILED, ("could not update: no binary for this platform, a refused version, a failed "
                     "download or signature, or no permission; nothing was replaced"))),
    *_rows("b", "test build", (OK, "the judge's tasks and labels were written")),
    *_rows("b", "test run",
           (OK, "the judge was scored"),
           (STOPPED, ("stopped before scoring: the model door refused the judge, or a quota stop; "
                      "nothing was scored or written"))),
    *_rows("b", "demo", (OK, "the four runs were shown")),
    *_rows("b", "version", (OK, "the version was printed")),
    *_rows("b", "usage status",
           (OK, ("whether usage is on or off, the deciding switch, the install id and the count "
                 "of spooled events were printed"))),
    *_rows("b", "usage show", (OK, "the spooled events were printed as stored (none: nothing)")),
    *_rows("b", "usage off", (OK, "usage was turned off and the spooled events were deleted")),
    *_rows("b", "usage on", (OK, ("`courant usage off` was undone (an environment switch still "
                                  "wins, and it says so)"))),
    *_rows("b", "usage reset", (OK, ("the install id, the notice day and the spooled events were "
                                     "deleted; an `off` stays off"))),
    *_rows("b", "usage flush", (OK, ("the spooled events were sent, kept or dropped as the line "
                                     "says; or usage is off and nothing was contacted"))),
)

EVERY_COMMAND: tuple[Row, ...] = _rows(
    "all", EVERY,
    (USAGE, ("a usage error: an unknown option or command, a missing argument, a value of the "
             "wrong type")),
    (INTERNAL, ("an internal error: one line naming the command and the version (--debug "
                "prints the traceback)")),
    (INTERRUPTED, "interrupted (Ctrl-C)"),
)


def rows() -> tuple[Row, ...]:
    """Every row: table (a), table (b), then the rows that hold for every command."""
    return ONE_RUN + MANY_RUNS + EVERY_COMMAND


_TITLES = {"a": "(a) Commands that judge one run",
           "b": "(b) Commands that judge many runs or apply a rule, and the other commands",
           "all": "Every command"}


def render() -> str:
    """The tables as `courant explain exit` prints them."""
    width = max(len(r.command) for r in rows())
    out: list[str] = []
    for table, title in _TITLES.items():
        out += [title, ""]
        out += [f"  {r.command:<{width}}  {r.code:>3}  {r.meaning}"
                for r in rows() if r.table == table]
        out.append("")
    out.append("Frozen for 1.x (TRD VER-10). Every exit 4 prints one reason line on stderr; a "
               "command that judges many runs prints it beside its report on stdout.")
    return "\n".join(out) + "\n"


def render_json() -> str:
    return json.dumps([asdict(r) for r in rows()], indent=2, sort_keys=True) + "\n"


__all__ = [
    "ACCEPT",
    "BY_VERDICT",
    "CONVERGENCE",
    "EVERY",
    "EVERY_COMMAND",
    "FAILED",
    "GATE_FAIL",
    "GATE_PASS",
    "GATE_UNJUDGED",
    "INSUFFICIENT",
    "INTERNAL",
    "INTERRUPTED",
    "MANY_RUNS",
    "MISMATCH",
    "OK",
    "ONE_RUN",
    "PREFLIGHT",
    "REJECT",
    "STOPPED",
    "UNREADABLE",
    "USAGE",
    "VERDICT_V2",
    "Row",
    "render",
    "render_json",
    "rows",
    "unjudged_line",
    "worst_of",
]
