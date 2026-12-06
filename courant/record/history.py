"""`courant history`: the user's own record of verdicts (TRD REC-3; spec R-HIST-1, D1).

Finds the `courant.record/1` files under the paths it is given, lists what each recorded (case,
date, version read, verdict, the Courant that wrote it, reasons, the record's and the report's
paths) and renders one static index page that links each record and its report. It reads local files only, opens no network connection and needs no
account: it is what 1.0.0 gives in place of a hosted history.

Nothing here judges: every value comes from a record that `courant verify --record` wrote, read
through `read_record` and `load_verdict`, and is shown as recorded. `courant verify
--check-record` re-derives one.

- The date is the record file's modification time in UTC: a record holds no timestamp, by design
  (REC-1, VER-9), so the same inputs give the same record bytes on any machine.
- The record does not name its report. The report is the HTML file beside it with the same name
  (`run.json` or `run.record.json` and `run.html`, as `--record run.json --html run.html` writes
  them), linked only when it shows the record's own verdict: every line `courant.verify.html`
  writes for that verdict (its badge, reasons, conformance and specification digest, inputs with
  their SHA-256, and the Courant version and schema line), in either major, since `--schema 1`
  reports the same verdict as version 1. Otherwise it is shown as stale and not linked.
- Every value a run's producer could choose is shown on one line with its control characters
  written `\\xNN` (SEC070-6), and on the page escaped, with every link relative to the page and
  percent-encoded, so no value can make markup, a script, a handler or a link target of its own.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

from courant.forks import label
from courant.record.record import SCHEMA, RecordError, read_record
from courant.verify.html import CSS_V2, _table, render_html, verdict_sections
from courant.verify.render import _one_line, _shown
from courant.verify.verdict2 import AnyVerdict, VerdictV2, in_schema, load_verdict

#: A record or a report larger than this is not read (a record is the specification's text, the
#: verdict and a manifest: kilobytes).
MAX_BYTES = 64 * 1024 * 1024
#: The bytes a record file holds whatever its layout: the schema's own name.
_MARK = SCHEMA.encode("ascii")
#: The verdict words, in the order the counts are written.
VERDICTS = ("accept", "reject", "insufficient")
NONE = "none"
NOT_READ = "not read"


@dataclass(frozen=True)
class Entry:
    """One recorded verdict, as the record says it."""

    record: Path
    mtime: float
    case: str
    verdict: str
    fork: str | None
    solver_version: str | None
    courant_version: str
    reasons: tuple[str, ...]
    report: Path | None
    stale_report: Path | None

    @property
    def recorded(self) -> str:
        """The record file's modification time, UTC, ISO 8601 to the second."""
        return datetime.fromtimestamp(self.mtime, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    @property
    def version_read(self) -> str:
        """The fork and version the verdict recorded, as `courant.forks.label` shows a pair
        (`OpenFOAM v2406 (ESI)`, `OpenFOAM v2406 (fork not told)`); `not read` when neither was
        read. Shown, never compared (ARC-14)."""
        return label(self.fork, self.solver_version) or NOT_READ

    @property
    def report_text(self) -> str:
        if self.report is not None:
            return str(self.report)
        if self.stale_report is not None:
            return f"stale: {self.stale_report}"
        return NONE


@dataclass(frozen=True)
class Skipped:
    """A file that names `courant.record/1` and does not read as one."""

    path: Path
    reason: str


def _small_bytes(path: Path) -> bytes | None:
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        return path.read_bytes()
    except OSError:
        return None


_META = '<div class="meta">'


def _shown_lines(v: AnyVerdict) -> list[str]:
    """The lines the HTML report of `v` holds whatever its inputs' charts: the Courant version
    and schema line and the verdict's sections (`render_html`, `verdict_sections`). The charts
    add lines of their own, and the stylesheet and footer belong to the Courant that wrote it."""
    meta = [ln for ln in render_html(v).split("\n") if ln.startswith(_META)]
    return meta + "\n".join(verdict_sections(v)).split("\n")


def shows(text: str, verdict: VerdictV2) -> bool:
    """Whether `text` is an HTML report of `verdict`, in either major: every line it would hold
    is one of its lines."""
    lines = set(text.split("\n"))
    for schema in (2, 1):
        try:
            want = _shown_lines(in_schema(verdict, schema))
        except (ValueError, TypeError):
            continue
        if all(ln in lines for ln in want):
            return True
    return False


def report_of(record: Path, verdict: VerdictV2) -> tuple[Path | None, Path | None]:
    """(the report, a stale report): the HTML beside `record` with its name, linked only when it
    `shows` the record's own verdict."""
    names = [record.stem]
    if record.stem.endswith(".record"):
        names.append(record.stem[: -len(".record")])
    stale = None
    for name in names:
        candidate = record.with_name(name + ".html")
        if not candidate.is_file():
            continue
        data = _small_bytes(candidate)
        text = data.decode("utf-8", errors="replace") if data is not None else ""
        if shows(text, verdict):
            return candidate, None
        stale = stale or candidate
    return None, stale


def _text(data: dict, *keys: str) -> str:
    value = data
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    if not isinstance(value, str):
        raise RecordError(f"{'.'.join(keys)} is not a string")
    return value


def read_entry(path: Path) -> Entry:
    """The entry of the record at `path`; `RecordError` if it does not read as one."""
    data = read_record(path)
    try:
        verdict = load_verdict(data["verdict"])
    except (ValueError, TypeError, AttributeError) as exc:
        reason = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        raise RecordError(f"its verdict does not read: {reason}") from exc
    reasons = tuple(dict.fromkeys(r.code for r in verdict.reasons))
    report, stale = report_of(path, verdict)
    return Entry(record=path, mtime=path.stat().st_mtime, case=_text(data, "target", "name"),
                 verdict=verdict.verdict, fork=verdict.run.fork,
                 solver_version=verdict.run.solver_version,
                 courant_version=_text(data, "tool", "version"), reasons=reasons,
                 report=report, stale_report=stale)


def _candidates(path: Path) -> Iterable[tuple[Path, bool]]:
    """(file, given by name): `path` itself, or every `*.json` under it, in a stable order.
    Symlinked directories are not followed."""
    if not path.is_dir():
        yield path, True
        return
    for here, dirs, files in os.walk(path):
        dirs.sort()
        for name in sorted(files):
            if name.endswith(".json"):
                yield Path(here) / name, False


def _claims_record(data: bytes) -> bool:
    """Whether bytes are, or were meant to be, a record: they name `courant.record/1` and either
    do not parse (a record cut short) or parse to an object whose `schema` is it. A JSON Schema or
    any other document that only mentions the name is not one."""
    if _MARK not in data:
        return False
    try:
        doc = json.loads(data)
    except (ValueError, RecursionError):      # nested past the parser's depth: `read_record` says so
        return True
    return isinstance(doc, dict) and doc.get("schema") == SCHEMA


def find(paths: Sequence[Path]) -> tuple[list[Entry], list[Skipped]]:
    """Every record under `paths`, newest first then by path, and the files skipped. A file found
    in a walk that is not a record (`_claims_record`) is passed over in silence."""
    entries: list[Entry] = []
    skipped: list[Skipped] = []
    seen: set[str] = set()
    for root in paths:
        for path, named in _candidates(root):
            key = os.path.realpath(path)                # never raises, a symlink loop included
            if key in seen or not path.is_file():
                continue
            seen.add(key)
            data = _small_bytes(path)
            if data is None:
                if named:
                    skipped.append(Skipped(path, "cannot be read, or is over 64 MiB"))
                continue
            if not _claims_record(data):
                if named:
                    skipped.append(Skipped(path, f"not a {SCHEMA}"))
                continue
            try:
                entries.append(read_entry(path))
            except RecordError as exc:
                skipped.append(Skipped(path, str(exc)))
    entries.sort(key=lambda e: (-e.mtime, str(e.record)))
    return entries, skipped


def _one(text: str) -> str:
    """An evidence string as one line, control characters written `\\xNN` (SEC070-6)."""
    return _shown(_one_line(text))


def counts(entries: Sequence[Entry], skipped: Sequence[Skipped] = ()) -> str:
    """`3 records: 1 accept, 1 reject, 1 insufficient` (and `; 1 file skipped`)."""
    n = len(entries)
    line = f"{n} record{'' if n == 1 else 's'}: " + ", ".join(
        f"{sum(e.verdict == v for e in entries)} {v}" for v in VERDICTS)
    if skipped:
        line += f"; {len(skipped)} file{'' if len(skipped) == 1 else 's'} skipped"
    return line


HEADERS = ("RECORDED (UTC)", "VERDICT", "CASE", "VERSION READ", "COURANT", "REASONS", "RECORD",
           "REPORT")


def _cells(e: Entry) -> tuple[str, ...]:
    return (e.recorded, e.verdict, _one(e.case), _one(e.version_read), _one(e.courant_version),
            _one(", ".join(e.reasons) or NONE), _one(str(e.record)), _one(e.report_text))


def render_text(entries: Sequence[Entry], skipped: Sequence[Skipped],
                paths: Sequence[Path]) -> str:
    """The listing: one row per record, the skipped files, then the counts."""
    out: list[str] = []
    if entries:
        rows = [HEADERS, *(_cells(e) for e in entries)]
        widths = [max(len(r[i]) for r in rows) for i in range(len(HEADERS) - 1)]
        out += ["  ".join([*(c.ljust(w) for c, w in zip(r, widths, strict=False)), r[-1]])
                for r in rows]
    out += [f"skipped: {_one(str(s.path))}: {_one(s.reason)}" for s in skipped]
    if entries or skipped:
        out.append(counts(entries, skipped))
    else:
        out.append("no record found under " + ", ".join(_one(str(p)) for p in paths))
    return "\n".join(out) + "\n"


def _relative(target: Path, base: Path) -> str:
    """`target` relative to the page's directory `base`, as a POSIX path."""
    return Path(os.path.relpath(os.path.abspath(target), os.path.abspath(base))).as_posix()


def _link(target: Path, base: Path) -> str:
    """A link to `target` from a page in `base`, shown as the relative path it follows. The href
    is percent-encoded, so no value can make a scheme or a host."""
    rel = _relative(target, base)
    return (f'<a class="mono" href="{escape(quote(rel, safe="/"))}">'
            f"{escape(_one(rel))}</a>")


_CSP = "default-src 'none'; style-src 'unsafe-inline'"
FOOTER = ("Written by courant history from the courant.record/1 files listed, on this machine; "
          "the page loads nothing and runs no script. Each verdict is shown as its record states "
          "it; courant verify --check-record re-derives one from its inputs. Recorded is the "
          "record file's modification time: a record holds no timestamp. A report is linked when "
          "the HTML file beside its record, with the same name, shows that record's verdict: its "
          "reasons, its inputs by SHA-256, its specification and the Courant that wrote it. "
          "courant explain CODE says what a reason means.")
#: The report's stylesheet, with links in the first series colour (AA text contrast on the page
#: and the cards in both themes).
CSS = CSS_V2 + "a{color:var(--s1)}\n"


def _row(e: Entry, base: Path) -> str:
    if e.report is not None:
        report = _link(e.report, base)
    elif e.stale_report is not None:
        report = (f'stale: <span class="mono">{escape(_one(_relative(e.stale_report, base)))}'
                  "</span> does not show this record's verdict")
    else:
        report = NONE
    reasons = ", ".join(f'<span class="mono">{escape(_one(c))}</span>' for c in e.reasons) or NONE
    return ("<tr>"
            f'<td class="num">{escape(e.recorded)}</td>'
            f'<td><span class="badge {e.verdict}">{e.verdict}</span></td>'
            f'<td class="mono">{escape(_one(e.case))}</td>'
            f"<td>{escape(_one(e.version_read))}</td>"
            f'<td class="mono">{escape(_one(e.courant_version))}</td>'
            f"<td>{reasons}</td><td>{report}</td>"
            f"<td>{_link(e.record, base)}</td>"
            "</tr>")


def render_page(entries: Sequence[Entry], base: Path) -> str:
    """The index page for a file in directory `base`: self-contained, no script, nothing loaded,
    every link relative to `base`. Its bytes depend on the entries and `base` alone."""
    out = ["<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
           f'<meta http-equiv="Content-Security-Policy" content="{_CSP}">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           "<title>Courant history</title>", f"<style>{CSS}</style>", "</head>", "<body>",
           "<main>", "<h1>Courant history</h1>",
           f'<div class="meta">{escape(counts(entries))}</div>']
    if entries:
        out.append(_table(
            "Recorded verdicts, newest first",
            ("Recorded (UTC)", "Verdict", "Case", "Version read", "Courant", "Reasons", "Report",
             "Record"),
            [_row(e, base) for e in entries]))
    else:
        out.append("<p>No record was found.</p>")
    out += ["</main>", f"<footer>{FOOTER}</footer>", "</body>", "</html>", ""]
    return "\n".join(out)


__all__ = ["MAX_BYTES", "Entry", "Skipped", "counts", "find", "read_entry", "render_page",
           "render_text", "report_of", "shows"]
