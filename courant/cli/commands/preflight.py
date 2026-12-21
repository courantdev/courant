"""`courant preflight`: catch a broken setup before the solver runs (TRD PRE-1).

Exit codes:
- 0: NO_SETUP_FAULT_FOUND;
- 2: SETUP_FAULT;
- 3: NOT_ASSESSABLE (no readable configuration);
- 4: the input could not be read.

Read-only; it opens no network connection itself. No log is needed, because nothing has run yet.
"""

from __future__ import annotations

import sys

import typer

from courant.cli import exits

EXIT = exits.PREFLIGHT


def preflight(
    case: str = typer.Argument(..., help="A case directory, before (or after) it runs."),
    case_json: str = typer.Option(None, "--case-json", help="A captured configuration sidecar (*.case.json), read instead of a case directory (CASE is still required, and is not read)."),
    as_json: bool = typer.Option(False, "--json", help="Print the canonical preflight JSON."),
    log: str = typer.Option(None, "--log", help="The case's solver log, as on courant verify. Preflight judges the setup before the solve and reads no log: the file must exist, and is not read."),
    checks: str = typer.Option("default", "--checks", help="'next' also runs the checks that ship behind this flag for one minor release before they are on by default (GATE-13); the result records it. '0.8.0' gives 0.8.0's default (GATE-17)."),
) -> None:
    """Check a case's setup before the solver spends anything: tolerances, relaxation, boundaries, units, mesh."""
    from courant.verify.checks import MODES
    from courant.verify.ingest import InputError
    from courant.verify.preflight import preflight_path, render_text

    if checks not in MODES:
        print(f"courant preflight: --checks must be one of {', '.join(MODES)}, not {checks}",
              file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    from courant.case.reads import is_file

    if log is not None and not is_file(log):            # VER-24: one --log on every surface
        print(f"courant preflight: no such log file: {log}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    try:
        p = preflight_path(case, case_json, checks=checks)
    except (InputError, OSError, ValueError) as exc:
        print(f"courant preflight: {exc}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from exc
    sys.stdout.write(p.to_json() if as_json else render_text(p))
    raise typer.Exit(EXIT[p.verdict])
