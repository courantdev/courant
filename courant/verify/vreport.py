"""The Verification Report v1: one deterministic HTML file and its Markdown, from evidence (TRD
GATE-15).

`load` checks the evidence by its own check and keeps the bytes it checked:

  * a pre-check archive (GATE-14) by `precheck.read_checked`, the one archive check, which opens
    the file once;
  * an evidence pack directory (REP-4) by the checks `precheck` applies to a pack inside an
    archive (`_verdict_problem`, `_pack_problem`), each file read once, never through a link and
    never above `precheck.MAX_MEMBER_BYTES`; its files must also be the bytes `pack.pack_files`
    writes and its error rates this build's (SEC070-9). A lone pack carries no digest of its own
    files, so one another version made cannot be held to anything this build renders: it is
    refused (exit 4), and the report names what can check it.

Evidence that fails is refused (`Refused`, exit 5 for a difference, 4 for what is not evidence
this build reads), and nothing is rendered. The report claims only the checks that ran: the
evidence is self-consistent, which is not the same as the verdict having come from the run; only
`courant verify --check-pack DIR --root RUN` shows that. `render_html` and `render_markdown` are pure
functions of the checked evidence and the writer's version: no time, no path, no host, no model
and no network. The error rates shown are the evidence's own (`about.sentences` of them), never
this build's. A verdict is shown by `html.verdict_sections` and `render.render_markdown`, the one
implementation of each; the archive's own `report.md` and `summary.md` are never pasted in.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from html import escape
from pathlib import Path

from courant.cli import exits
from courant.verify import precheck
from courant.verify.pack import MANIFEST, REPORT, SPEC, VERDICT

#: How the report was made. Fixed packaged text: it names no number.
METHOD = (
    ("Courant read the evidence named on the cover and nothing else: no run, no solver, no "
     "language model, and no network connection of its own (usage counts, which carry no file, "
     "path or value, may be sent after any command: docs/NETWORK.md). Before writing anything it checked the evidence by its own "
     "check, which the next paragraph states for this evidence. Evidence that fails is refused, "
     "and no report is written."),
    ("Each run's section shows its verdict as the evidence states it: the verdict, its basis, the "
     "rule that decided it, the grade, every reason with the file it read, its method, value and "
     "threshold, the probable causes, the conformance to a task specification when one was given, "
     "what was not checked, and every input file with its size and SHA-256."),
    ("A verdict courant writes is decided by deterministic code; that this evidence's verdicts "
     "were is shown only by re-verifying a pack against its run (courant verify --check-pack DIR "
     "--root RUN). The counts on the cover are counted from the evidence's own rows, and the "
     "error rates are the ones the evidence states for the version that judged it."),
)

#: What the report does not show. Fixed packaged text: it names no number.
LIMITS = (
    ("This report's check shows that the evidence is self-consistent: it agrees with itself. It "
     "does not show that a verdict came from the run, and it does not prove a verdict: only "
     "re-verifying a pack against the run, with the run's own files, does that (courant verify "
     "--check-pack DIR --root RUN)."),
    ("A verdict reads the run's outputs and setup; it does not re-run the solver. An accept is "
     "not a comparison with experiment: it says the run is valid by the checks Courant makes and, "
     "against a task specification, that it is the problem that was asked."),
    ("What a run's section lists as not checked was not checked. A run that could not be read has "
     "no verdict, and it is counted as insufficient."),
)

#: What the evidence's own check shows, and what it does not (the cover).
SELF_CONSISTENT = ("Courant found this evidence self-consistent. That shows the evidence agrees "
                   "with itself, not that the verdict came from the run: only re-verifying a pack "
                   "against the run shows that (courant verify --check-pack DIR --root RUN).")

#: A --redact-paths archive (LIMITS and the re-check): its packs name replaced places.
REDACTED_LIMIT = ("The packs of this archive cannot be re-verified against the run as they stand: "
                  "courant precheck --redact-paths replaced their places with labels, and the "
                  "label map stays with the sender.")
REDACTED_RECHECK = (REDACTED_LIMIT + " What works: the sender re-runs courant precheck on the "
                    "runs without --redact-paths, or re-verifies each pack on their side with the "
                    "label map (courant verify --check-pack DIR --root RUN, with DIR's places "
                    "restored).")

NO_TIME = ("The evidence carries no time of judging, so this report states no time or date of "
           "its own.")

_WORDS = ("accept", "reject", "insufficient")


class Refused(Exception):
    """The evidence is refused: `code` `exits.MISMATCH` when it fails its own check,
    `exits.UNREADABLE` when it is not evidence this build reads. `message` is the first
    difference, one line."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Run:
    place: str
    verdict_word: str
    pack: str | None                  # packs/run-NN in an archive, "" for a pack alone
    verdict: object | None            # the VerdictV2 the evidence holds, None when unreadable
    unreadable: str | None


@dataclass(frozen=True)
class Evidence:
    kind: str                         # "archive" or "pack"
    digest: str                       # its SHA-256: the archive's, or of its files' lines
    judged_by: str                    # the version the evidence names
    rates: dict                       # the evidence's own error rates (courant.error-rates/1)
    rendered: bool                    # made by this version, so its renderings were checked
                                      # (always, for a pack: another version's is refused)
    runs: tuple[Run, ...]
    files: tuple[tuple[str, str], ...]   # (name, SHA-256) of each of the evidence's own files
    include_logs: bool | None = None
    redacted: bool | None = None
    spec: bool = False


# ------------------------------------------------------------------ the check
def load(path: str | Path) -> Evidence:
    """The evidence at `path`, checked, from the bytes that were checked. Raises `Refused`."""
    p = Path(path)
    if p.is_dir():
        return _load_pack(p)
    if p.is_file():
        return _load_archive(p)
    raise Refused(exits.UNREADABLE,
                  f"{p} is neither a pre-check archive nor an evidence pack directory")


def _load_archive(p: Path) -> Evidence:
    from courant.verify.verdict2 import load_verdict

    try:
        ok, message, data, digest, doc = precheck.read_checked(p)
    except precheck.ArchiveError as exc:
        raise Refused(exits.UNREADABLE, str(exc)) from exc
    if not ok or doc is None:
        raise Refused(exits.MISMATCH, message)
    runs = tuple(
        Run(place=row.place, verdict_word=row.verdict, pack=row.pack, unreadable=row.unreadable,
            verdict=None if row.pack is None
            else load_verdict(json.loads(data[f"{row.pack}/{VERDICT}"])))
        for row in doc.runs)
    files = []
    for line in data[precheck.MANIFEST].decode("utf-8").splitlines():
        sha, name = line.split("  ", 1)          # held to sha256sum lines by the check
        files.append((name, sha))
    from courant import __version__

    return Evidence(kind="archive", digest=digest, judged_by=doc.courant_version,
                    rates=doc.error_rates.model_dump(mode="json", by_alias=True),
                    rendered=doc.courant_version == __version__, runs=runs, files=tuple(files),
                    include_logs=doc.include_logs, redacted=doc.redacted)


def _read_once(d: Path, name: str, *, required: bool) -> bytes | None:
    """`name` in the pack `d`, read once: never through a link, a regular file, at most
    `precheck.MAX_MEMBER_BYTES`. None when it is absent and not required."""
    p = d / name
    try:
        st = p.lstat()
    except FileNotFoundError:
        if required:
            raise Refused(exits.UNREADABLE,
                          f"{name} is missing: this is not an evidence pack") from None
        return None
    except OSError as exc:
        raise Refused(exits.UNREADABLE, f"{name} cannot be read ({type(exc).__name__})") from exc
    if stat.S_ISLNK(st.st_mode):
        raise Refused(exits.UNREADABLE,
                      f"{name} is a symbolic link; a pack's files are read only as themselves")
    if not stat.S_ISREG(st.st_mode):
        raise Refused(exits.UNREADABLE, f"{name} is not a file")
    if st.st_size > precheck.MAX_MEMBER_BYTES:
        raise Refused(exits.UNREADABLE, f"{name} is larger than {precheck.MAX_MEMBER_BYTES} bytes")
    try:
        fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as exc:
        raise Refused(exits.UNREADABLE, f"{name} cannot be read ({type(exc).__name__})") from exc
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise Refused(exits.UNREADABLE, f"{name} is not a file")
        body = fh.read(precheck.MAX_MEMBER_BYTES + 1)
    if len(body) > precheck.MAX_MEMBER_BYTES:
        raise Refused(exits.UNREADABLE, f"{name} is larger than {precheck.MAX_MEMBER_BYTES} bytes")
    return body


def _load_pack(d: Path) -> Evidence:
    from courant import __version__
    from courant.verify import about
    from courant.verify.verdict2 import SCHEMA_V1

    files: dict[str, bytes] = {}
    for name in (VERDICT, REPORT, MANIFEST, SPEC):
        body = _read_once(d, name, required=name != SPEC)
        if body is not None:
            files[name] = body
    try:
        raw = json.loads(files[VERDICT])
    except (ValueError, RecursionError):
        raw = None
    if isinstance(raw, dict) and raw.get("schema") == SCHEMA_V1:
        raise Refused(exits.UNREADABLE,
                      f"{VERDICT} is a {SCHEMA_V1} verdict (--schema 1); the report reads "
                      "courant.verdict/2: make the pack again without --schema 1")
    tool = raw.get("tool") if isinstance(raw, dict) else None
    made_by = tool.get("version") if isinstance(tool, dict) else None
    if isinstance(made_by, str) and made_by != __version__:
        # A lone pack holds no digest of its own files: another version's renderings are not
        # this build's to hold, so nothing in it could be checked. Refused before any field is
        # read as a verdict (GATE-15, D1).
        raise Refused(exits.UNREADABLE,
                      f"this build, courant {__version__}, cannot check a pack courant "
                      f"{made_by} made: report it with courant {made_by}'s courant report, or "
                      "send a pre-check archive (courant precheck), whose manifest this build "
                      "checks")
    verdict, problem = precheck._verdict_problem(VERDICT, files[VERDICT])
    if problem:
        raise Refused(exits.MISMATCH, problem)
    version = verdict.tool.version
    if version != __version__:                   # the schema's reading of the same field
        raise Refused(exits.UNREADABLE,
                      f"this build, courant {__version__}, cannot check a pack courant "
                      f"{version} made: report it with that version's courant report, or "
                      "send a pre-check archive (courant precheck)")
    rates = about.error_rates()
    problem = precheck._pack_problem("", verdict, files, True, rates=rates, version=version,
                                     allow_spec=True)
    if problem:
        raise Refused(exits.MISMATCH, problem)
    digest = hashlib.sha256(precheck.manifest_sha256(files)).hexdigest()
    run = Run(place=verdict.run.id, verdict_word=verdict.verdict, pack="", verdict=verdict,
              unreadable=None)
    return Evidence(kind="pack", digest=digest, judged_by=version, rates=rates,
                    rendered=True, runs=(run,),
                    files=tuple((n, hashlib.sha256(b).hexdigest()) for n, b in sorted(files.items())),
                    spec=SPEC in files)


# ------------------------------------------------------------------ what the report says
def _counts(ev: Evidence) -> str:
    n = len(ev.runs)
    count = {w: sum(1 for r in ev.runs if r.verdict_word == w) for w in _WORDS}
    line = (f"{n} {'run' if n == 1 else 'runs'} judged: {count['accept']} of {n} accept, "
            f"{count['reject']} of {n} reject, {count['insufficient']} of {n} insufficient")
    unreadable = sum(1 for r in ev.runs if r.unreadable is not None)
    if unreadable:
        line += f" ({unreadable} of {n} could not be read, and are counted as insufficient)"
    return line + "."


def _what(ev: Evidence) -> str:
    if ev.kind == "archive":
        return f"a courant.precheck/1 pre-check archive, SHA-256 {ev.digest}"
    return (f"an evidence pack of one courant.verdict/2 verdict, SHA-256 {ev.digest} (of the "
            "sha256sum lines of its files, listed under Evidence files)")


def _versions(ev: Evidence) -> str:
    from courant import __version__

    return (f"Judged by courant {ev.judged_by}, the version the evidence names. Written by "
            f"courant {__version__}, the version that wrote this report.")


def _checked(ev: Evidence) -> str:
    """Exactly the checks that ran on this evidence, and nothing more (GATE-15, D2)."""
    from courant import __version__

    if ev.kind == "pack":
        spec = ("; its spec.json against the specification hash the verdict states;" if ev.spec
                else ",")
        return ("What was checked: the pack's verdict.json against the courant.verdict/2 schema "
                f"as written{spec} and its report.md and inputs.manifest against this build's "
                "renderings of that verdict, which this build can hold because its version made "
                "the pack. Its error rates are this build's.")
    checked = ("What was checked: every member of the archive against its line in "
               f"{precheck.MANIFEST}; every verdict and the summary against their schemas "
               "(courant.verdict/2, courant.precheck/1) as written; every pack against its row of "
               "the summary")
    if ev.rendered:
        return checked + ("; and, because this build's version made the archive, every rendering "
                          "against the bytes this build writes.")
    return checked + (f". This build, courant {__version__}, did not re-render the evidence's own "
                      "files (report.md, summary.md, inputs.manifest and the canonical bytes): "
                      f"they were made by courant {ev.judged_by}, so no rendering was checked "
                      "against this build's.")


def _source(rates: dict) -> str | None:
    m = rates.get("measured_on")
    if not m:
        return None
    return (f"The rates are read from {m.get('source')}, tag {m.get('tag') or 'none'}, measured "
            f"on courant {m.get('verifier_version') or 'unknown'}.")


def _recheck(ev: Evidence) -> list[str]:
    if ev.kind == "archive":
        again = ("courant precheck --check ARCHIVE checks the archive again: its manifest, its "
                 "verdicts and its summary.")
        if ev.redacted:
            return [again, REDACTED_RECHECK]
        return [again, ("courant verify --check-pack DIR --root RUN re-verifies one of its packs, "
                        "extracted to DIR, against the run it judged.")]
    spec = " --spec-sha256 HASH" if ev.spec else ""
    return [f"courant verify --check-pack DIR --root RUN{spec} re-verifies the pack against the "
            "run it judged" + (", held to the hash the specification was locked at"
                              if ev.spec else "") + "."]


#: The cover's claim for an archive another version made (`rendered` false): its own renderings
#: were not compared with its verdicts, so "agrees with itself" is not claimed (round 3).
CONSISTENT_UNRENDERED = ("Courant found this evidence consistent in its hashes, its schemas as "
                         "written and its rows. Its own report.md and summary.md were not compared "
                         "with its verdicts, because another courant version made them, so they "
                         "may say otherwise. None of this shows that a verdict came from the run: "
                         "only re-verifying a pack against the run shows that (courant verify "
                         "--check-pack DIR --root RUN).")


def consistency(ev: Evidence) -> str:
    """What the evidence's own check showed, said once for the cover, the limits and the
    terminal: self-consistent only when its renderings were compared (round 3)."""
    said = SELF_CONSISTENT if ev.rendered else CONSISTENT_UNRENDERED
    if ev.kind == "archive" and ev.redacted:      # that command cannot succeed as the packs stand
        said += (" For this redacted archive it cannot succeed as its packs stand: see the "
                 "limits and the re-check.")
    return said


def _limits(ev: Evidence) -> list[str]:
    """LIMITS, every part in every report, and what this evidence adds to them. The first part
    follows what was compared (`consistency`)."""
    first = LIMITS[0] if ev.rendered else consistency(ev)
    return [first, *LIMITS[1:], *([REDACTED_LIMIT] if ev.kind == "archive" and ev.redacted else [])]


def _not_checked(ev: Evidence) -> list[str]:
    out = []
    if ev.kind == "archive":
        out.append(f"Paths redacted: {'yes' if ev.redacted else 'no'}. Solver logs included: "
                   f"{'yes' if ev.include_logs else 'no'}.")
    unreadable = [r for r in ev.runs if r.unreadable is not None]
    if unreadable:
        out.append(f"{len(unreadable)} of {len(ev.runs)} runs could not be read and have no "
                   "verdict: " + "; ".join(r.place for r in unreadable) + ".")
    out.append("Each run's own list of what its checks did not assess is in its section, under "
               "Not checked.")
    return out


# ------------------------------------------------------------------ HTML
def _css() -> str:
    """REP-6's stylesheet, with the headings a report of many runs nests. No colour of its own."""
    from courant.verify.html import CSS_V2

    return (CSS_V2.rstrip("\n") + "\nh3{font-size:15px;margin:26px 0 8px}"
            "h4{font-size:14px;margin:18px 0 8px}p{margin:6px 0}\n")


def render_html(ev: Evidence) -> str:
    from courant import __version__
    from courant.verify import about
    from courant.verify.html import _table, verdict_sections

    out = ["<!doctype html>", '<html lang="en">', "<head>", '<meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           "<title>Courant verification report</title>", f"<style>{_css()}</style>", "</head>",
           "<body>", "<main>", "<h1>Verification report</h1>",
           f'<div class="meta">From {escape(_what(ev))}</div>']
    out.append("<h2>Cover</h2>")
    out.append('<div class="card"><ul>'
               f"<li>{escape(_counts(ev))}</li>"
               f"<li>{escape(_versions(ev))}</li>"
               f"<li>Evidence: {escape(_what(ev))}.</li>"
               f"<li>{escape(consistency(ev))}</li>"
               f"<li>{escape(_checked(ev))}</li>"
               f"<li>{escape(NO_TIME)}</li></ul></div>")
    out.append("<p>The error rates the evidence states:</p><ul>")
    out += [f"<li>{escape(s)}</li>" for s in about.sentences(ev.rates)]
    source = _source(ev.rates)
    if source:
        out.append(f"<li>{escape(source)}</li>")
    out.append("</ul>")

    out.append("<h2>Runs</h2>")
    n = len(ev.runs)
    for i, r in enumerate(ev.runs, 1):
        out.append(f"<h3>Run {i} of {n}: {escape(r.place)}</h3>")
        if r.verdict is None:
            out.append(f'<div class="card"><span class="badge insufficient">insufficient</span>'
                       f"could not be read: {escape(r.unreadable or '')}</div>")
            out.append("<p>No verdict and no pack: the run is counted as insufficient.</p>")
            continue
        v = r.verdict
        where = f" · pack <span class=\"mono\">{escape(r.pack)}</span>" if r.pack else ""
        out.append(f'<div class="meta">{escape(v.run.solver or "solver unknown")} · judged by '
                   f"{escape(v.tool.name)} {escape(v.tool.version)} · schema "
                   f'<span class="mono">{escape(v.schema_)}</span>{where}</div>')
        out += verdict_sections(v, level=4)
        if v.probable_causes and v.verdict == "accept":
            out.append("<p>Probable causes the verdict lists, though it accepts: "
                       + "; ".join(f'<span class="mono">{escape(c.code)}</span> {escape(c.name)}'
                                   for c in v.probable_causes) + ".</p>")

    out.append("<h2>Checked and not checked</h2><ul>")
    out += [f"<li>{escape(s)}</li>" for s in _not_checked(ev)]
    out.append("</ul>")
    out.append("<h2>Evidence files</h2>")
    out.append(_table("The evidence's files with their SHA-256", ("File", "SHA-256"),
                      [f'<tr><td class="mono">{escape(name)}</td>'
                       f'<td class="mono">{escape(sha)}</td></tr>' for name, sha in ev.files]))
    if ev.kind == "archive":
        out.append(f'<div class="cap">The lines of {precheck.MANIFEST}, each checked against its '
                   "member. The manifest itself is held only by the archive's SHA-256 on the cover, which "
                   "proves nothing until it is compared with the digest the sender stated.</div>")
    out.append("<h2>Method</h2>")
    out += [f"<p>{escape(s)}</p>" for s in (METHOD[0], _checked(ev), *METHOD[1:])]
    out.append("<h2>Limits</h2>")
    out += [f"<p>{escape(s)}</p>" for s in _limits(ev)]
    out.append("<h2>Re-check</h2>")
    out += [f'<p class="mono">{escape(s)}</p>' for s in _recheck(ev)]
    out.append("</main>")
    out.append(f"<footer>Written by courant {escape(__version__)} from the evidence's bytes "
               "alone. Every number above is in the evidence, apart from the SHA-256 digests "
               "computed over it, the writer's version and the interval percentages of the "
               "evidence's error rates. Courant is read-only on the evidence: it did not edit it, "
               "run a solver or open a network connection of its own (usage counts may be sent "
               "after any command: docs/NETWORK.md).</footer>")
    out += ["</body>", "</html>", ""]
    return "\n".join(out)


# ------------------------------------------------------------------ Markdown
def render_markdown(ev: Evidence) -> str:
    from courant.verify import about
    from courant.verify.render import _md_item, _md_name, _shown
    from courant.verify.render import render_markdown as verdict_markdown

    out = ["# Courant verification report", "", "## Cover", "",
           f"- {_md_item(_counts(ev))}",
           f"- {_md_item(_versions(ev))}",
           f"- Evidence: {_md_name(_what(ev))}.",
           f"- {_md_item(consistency(ev))}",
           f"- {_md_item(_checked(ev))}",
           f"- {NO_TIME}",
           "", "### Error rates the evidence states", ""]
    out += [f"- {_md_item(s)}" for s in about.sentences(ev.rates)]
    source = _source(ev.rates)
    if source:
        out.append(f"- {_md_item(source)}")
    out += ["", "## Runs", ""]
    n = len(ev.runs)
    for i, r in enumerate(ev.runs, 1):
        out += [f"### Run {i} of {n}: {_md_name(r.place)}", ""]
        if r.verdict is None:
            out += [f"Could not be read: {_md_name(r.unreadable or '')}", "",
                    "No verdict and no pack: the run is counted as insufficient.", ""]
            continue
        if r.pack:
            out += [f"Pack: `{_md_name(r.pack)}`", ""]
        out.append(verdict_markdown(r.verdict))
    out += ["## Checked and not checked", ""]
    out += [f"- {_md_item(s)}" for s in _not_checked(ev)]
    out += ["", "## Evidence files", "", "| File | SHA-256 |", "|---|---|"]
    out += [f"| `{_md_name(name)}` | `{_md_name(sha)}` |" for name, sha in ev.files]
    if ev.kind == "archive":
        out += ["", (f"The lines of {precheck.MANIFEST}, each checked against its member. The "
                     "manifest itself is held only by the archive's SHA-256 on the cover, which "
                     "proves nothing until it is compared with the digest the sender stated.")]
    out += ["", "## Method", ""]
    for s in (METHOD[0], _checked(ev), *METHOD[1:]):  # _checked names the evidence's version
        out += [_md_name(s), ""]
    out += ["## Limits", ""]
    for s in _limits(ev):
        out += [_md_name(s), ""]
    out += ["## Re-check", ""]
    for s in _recheck(ev):
        out += [s, ""]
    return _shown("\n".join(out).rstrip("\n")) + "\n"
