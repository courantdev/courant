"""`courant explain CODE`: what an id a verdict cites means (TRD GATE-20).

Prints one entry of the registry (`courant.verify.codes`): what the id means, what to change and
what is not checked. Any id a verdict can carry: a reason code (`cfl.max`, `cfl.max@own`,
`bounding.k`), an `insufficient.*` code, a rule id (`VER-5.10`) or a taxonomy code
(`NUM.CFL_VIOLATION`). `courant explain exit` prints the exit codes of every command, VER-10's two
tables (`courant.cli.exits`).

Exit codes:
- 0 the entry (or the tables) was printed
- 4 no entry has this id: one line names it and the three nearest ids

Reads only the package and opens no network connection of its own (usage counts may be
recorded and sent after it: docs/NETWORK.md).
"""

from __future__ import annotations

import json
import sys

import typer

from courant.cli import exits
from courant.cli.guard import guarded


def _text(entry) -> str:
    lines = [f"{entry.id}  ({entry.family}{', ' + entry.verdict if entry.verdict else ''})",
             "", "Means:", entry.means, "", "What to change:", entry.action_text, "",
             "Not checked:", entry.not_checked]
    if entry.note:
        lines += ["", f"Note: {entry.note}"]
    lines += ["", f"Source: {entry.source}"]
    return "\n".join(lines) + "\n"


@guarded("explain")
def explain(
    code: str = typer.Argument(..., help="A reason code, insufficient.* code, rule id (VER-5.x) "
                                         "or taxonomy code; `exit` for every command's exit "
                                         "codes."),
    as_json: bool = typer.Option(False, "--json", help="Print the entry as JSON."),
    debug: bool = typer.Option(False, "--debug", help="Print the traceback of an internal error."),
) -> None:
    """What a code in a verdict means, what to change, and what is not checked."""
    if code == "exit":                                  # VER-10: the two tables
        sys.stdout.write(exits.render_json() if as_json else exits.render())
        return
    from courant.verify import codes

    entry = codes.lookup(code)
    if entry is None:
        near = ", ".join(codes.nearest(code))
        print(f"courant explain: no code {code!r}; nearest: {near}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    if as_json:
        sys.stdout.write(json.dumps(entry.to_dict(), indent=2, sort_keys=True) + "\n")
    else:
        sys.stdout.write(_text(entry))
