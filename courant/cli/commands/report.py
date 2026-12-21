"""`courant report EVIDENCE`: the Verification Report (TRD GATE-15).

EVIDENCE is a pre-check archive (`courant precheck`) or an evidence pack directory (`courant
verify --pack`). It is first checked by its own check; evidence that fails is refused, and the
command itself writes nothing. Otherwise one self-contained HTML file and its Markdown (`FILE.md` beside it) are
written, from the bytes that were checked and nothing else, with no network connection of its own and no model.

Exit codes:
- 0 the report was written
- 4 EVIDENCE is not an archive or a pack this build reads, or an option is refused
- 5 the evidence failed its own check (the first difference is printed)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import typer

from courant.cli import exits
from courant.cli.guard import guarded


def _inert(text: str) -> str:
    """`text` as one inert terminal line: the evidence's names and fields can hold control
    characters and line breaks, which are shown, never acted on (SEC070-6)."""
    from courant.verify.render import _one_line, _shown

    return _one_line(_shown(text))


def _refuse(message: str, code: int = exits.UNREADABLE) -> typer.Exit:
    print(f"courant report: {_inert(message)}", file=sys.stderr)
    return typer.Exit(code)


def _same(a: Path, b: Path) -> bool:
    """`a` and `b` are one file (or directory) by identity: device and inode, so a case-variant
    spelling on a case-insensitive filesystem, a hard link or a link to it is caught."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _in_pack(p: Path, pack: os.stat_result) -> bool:
    """The directory `p` would be written into, or any directory above it, is the pack."""
    # Resolved, so `..` is collapsed and a symlink into a pack subdirectory is followed, as the
    # OS will when it writes; identity, so a case variant or a hard link is still the pack.
    try:
        where = p.parent.resolve()
    except (OSError, RuntimeError):
        return True                    # a directory that cannot be resolved is not written into
    for d in (where, *where.parents):
        try:
            if os.path.samestat(os.stat(d), pack):
                return True
        except OSError:
            continue
    return False


def _refuse_target(target: Path, evidence: Path) -> None:
    """Exit 4 when the report or its Markdown would be written into the pack, over the archive,
    or over one of the pack's files: the evidence is never written to (TST-4). Decided by file
    identity, not by path strings (GATE-15, D4)."""
    from courant.verify.pack import MANIFEST, REPORT, SPEC, VERDICT

    is_pack = evidence.is_dir()
    pack = os.stat(evidence) if is_pack else None
    for p in (target, target.with_suffix(".md")):
        if is_pack and (_in_pack(p, pack) or _same(p, evidence)):
            raise _refuse(f"{p} is inside the evidence pack, and the evidence is never written "
                          "to; name the report with -o outside it")
        if is_pack and any(_same(p, evidence / n) for n in (VERDICT, REPORT, MANIFEST, SPEC)):
            raise _refuse(f"{p} is one of the evidence pack's own files, and the evidence is "
                          "never written to; name the report with -o")
        if not is_pack and _same(p, evidence):
            raise _refuse(f"{p} is the archive itself; name the report with -o")
        if p.is_symlink() or (p.exists() and not p.is_file()):
            raise _refuse(f"{p} is a link or not a file; a report is never written through one")


@guarded("report")
def report(
    evidence: str = typer.Argument(..., help="A pre-check archive (courant precheck) or an evidence pack directory (courant verify --pack)."),
    out: str = typer.Option(None, "-o", "--output", help="Write the HTML report here, and its Markdown beside it as FILE.md (default: courant-report-<digest>.html and .md in the working directory)."),
    debug: bool = typer.Option(False, "--debug", help="Print the traceback of an internal error instead of one line."),
) -> None:
    """Write the Verification Report of checked evidence: one HTML file and its Markdown. Sends no file."""
    from courant.verify import vreport

    src = Path(evidence)
    if not src.exists():
        raise _refuse(f"{evidence} does not exist: no report was written")
    target = None
    if out is not None:
        target = Path(out)
        if target.suffix.lower() == ".md":
            raise _refuse(f"-o {out} names the Markdown; name the HTML file, and FILE.md is "
                          "written beside it")
        if target.is_dir():
            raise _refuse(f"-o {out} is a directory; name the report file")
        if not target.parent.is_dir():
            raise _refuse(f"-o {out}: its directory does not exist")
        _refuse_target(target, src)
    elif src.is_dir():                     # the working directory, held to the same rule
        _refuse_target(Path.cwd() / "courant-report.html", src)

    try:
        ev = vreport.load(src)
    except vreport.Refused as exc:
        if exc.code == exits.MISMATCH:
            raise _refuse(f"MISMATCH {exc.message}; no report was written", exits.MISMATCH) from exc
        raise _refuse(f"{exc.message}; no report was written", exc.code) from exc

    if target is None:
        target = Path.cwd() / f"courant-report-{ev.digest[:12]}.html"
        _refuse_target(target, src)
    page = vreport.render_html(ev).encode("utf-8")
    md = vreport.render_markdown(ev).encode("utf-8")

    import hashlib

    from courant.verify.pack import _write

    md_path = target.with_suffix(".md")
    try:
        _write(target, page)               # pack._write: O_NOFOLLOW, a link is refused (SEC070-5)
        _write(md_path, md)
    except OSError as exc:
        raise _refuse(f"cannot write the report: {exc}") from exc
    # Every string from the evidence goes through the refusal path's filter (D3).
    from courant.verify.vreport import consistency

    print(_inert(f"courant report: {ev.kind}, {len(ev.runs)} "
                 f"{'run' if len(ev.runs) == 1 else 'runs'}, judged by courant {ev.judged_by}. "
                 + consistency(ev)))
    print(_inert(f"written: {target} (sha256 {hashlib.sha256(page).hexdigest()})"))
    print(_inert(f"written: {md_path} (sha256 {hashlib.sha256(md).hexdigest()})"))
    print("This command itself sent no file and opened no network connection; usage counts may "
          "be sent after it (docs/NETWORK.md).")
