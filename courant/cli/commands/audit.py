"""`courant audit`: what a folder of runs cost, and how much of it bought nothing (TRD AUDIT-1).

Exit codes follow `courant verify --batch`:
- 2 if any run is NOT_TRUSTWORTHY;
- 3 if any is NOT_ASSESSABLE;
- 4 if any could not be read;
- 0 otherwise.

Read-only; it opens no network connection itself. The command itself writes only the files you
name; usage counts may be recorded and sent after it (docs/NETWORK.md).
"""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from courant.cli import exits


def audit(
    root: str = typer.Argument(..., help="A directory of runs: case directories with a log, or *.log / *.log.gz files."),
    cost: float = typer.Option(None, "--cost-per-core-hour", help="Your rate, to price the core-hours. Without it no money is shown."),
    as_json: bool = typer.Option(False, "--json", help="Print the canonical audit JSON."),
    html: str = typer.Option(None, "--html", help="Write a self-contained HTML audit to this file."),
) -> None:
    """The compute audit: core-hours on untrusted results, after convergence, and on broken setups."""
    from courant.verify.audit import audit as run_audit
    from courant.verify.audit import render_html, render_text
    from courant.verify.schema import canonical_json

    if not Path(root).is_dir():
        print(f"courant audit: not a directory: {root}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    doc = run_audit(root, cost)
    if html:
        Path(html).write_text(render_html(doc))
        print(f"audit written: {html}", file=sys.stderr)
    sys.stdout.write(canonical_json(doc) if as_json else render_text(doc))
    t = doc["totals"]
    # VER-10's worst-of rule over the runs' codes; no run at all is not a pass (SEC070-12).
    code = exits.worst_of(
        c for key, c in (("trustworthy", exits.ACCEPT), ("not_trustworthy", exits.REJECT),
                               ("not_assessable", exits.INSUFFICIENT),
                               ("unreadable", exits.UNREADABLE)) if t.get(key))
    if code == exits.UNREADABLE:                        # VER-10: one reason line on stderr
        print(exits.unjudged_line("audit", t["unreadable"], t["runs"]), file=sys.stderr)
    raise typer.Exit(code)
