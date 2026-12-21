"""`courant history`: the verdicts recorded with `--record`, listed, and one static page that links
their reports (TRD REC-3; the 1.0.0 release spec R-HIST-1).

    courant history [PATH ...] [--html FILE]

Each PATH (default: the current directory) is a record or a directory searched for records. The
listing names each record's case, date, version read, verdict, reasons and report; `--html` writes
the same as one self-contained page whose links are relative to it (`courant.record.history`).

Exit codes:
- 0 the records were listed (none found is still 0, and says so), and the page written if asked
- 4 a path does not exist, the page would be written over a record or report it lists or
  through a link, or could not be written: one line says which

Reads local files only. The command itself writes only the page named, never over the evidence it
lists and never through a link (TST-4, as `courant report` decides it: by file identity), and opens
no network connection of its own; usage counts may be recorded and sent after it
(docs/NETWORK.md). No account.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated

import typer

from courant.cli import exits
from courant.cli.guard import guarded


def _refusal(page: Path, entries, skipped) -> str | None:
    """Why the page may not be written at `page`, or None: it is a record or report the listing
    names (by identity, `courant report`'s `_same`), or a link, or not a regular file."""
    from courant.cli.commands.report import _same

    listed = [p for e in entries for p in (e.record, e.report, e.stale_report) if p is not None]
    listed += [s.path for s in skipped]
    if any(_same(page, p) for p in listed):
        return f"{page} is a record or report this listing names, and evidence is never written to"
    if page.is_symlink() or (page.exists() and not page.is_file()):
        return f"{page} is a link or not a file; the page is never written through one"
    return None


@guarded("history")
def history(
    paths: Annotated[list[str] | None, typer.Argument(
        help="Record files, or directories searched for them (default: the current directory).",
        show_default=False)] = None,
    html: str = typer.Option(None, "--html", help="Write one static index page here that links "
                                                  "each record and its report."),
    debug: bool = typer.Option(False, "--debug", help="Print the traceback of an internal error."),
) -> None:
    """The verdicts you recorded with --record: case, date, version read, verdict, reasons and
    report, and one static page that links them. Reads local files only.

    It opens no network connection of its own; usage counts may be recorded and sent after it
    (docs/NETWORK.md)."""
    from courant.record.history import find, render_page, render_text
    from courant.verify.render import _one_line, _shown

    roots = [Path(p) for p in (paths or ["."])]
    for root in roots:
        if not root.exists():
            print(f"courant history: no such path: {_shown(_one_line(str(root)))}",
                  file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE)
    entries, skipped = find(roots)
    if html:
        page = Path(html)
        refused = _refusal(page, entries, skipped)
        if refused is not None:
            print(f"courant history: {_shown(_one_line(refused))}; name the page elsewhere",
                  file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE)
        try:
            page.write_text(render_page(entries, page.parent), encoding="utf-8")
        except OSError as exc:
            print(f"courant history: cannot write {html}: {exc}", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE) from exc
    sys.stdout.write(render_text(entries, skipped, roots))
    if html:
        print(f"page written: {html}", file=sys.stderr)
