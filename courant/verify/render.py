"""Evidence renderers (TRD REP-1 to REP-3, VER-10).

Every renderer is a pure function of the verdict. Nothing appears in a report
that is not in the verdict JSON (REP-2), and nothing is machine- or
time-specific (REP-3).

Each takes either major (GATE-3, ARC-16) and writes in that verdict's own words: a
`courant.verdict/2` says `accept`, `reject` or `insufficient` and states its basis; a
`courant.verdict/1` (`--schema 1`) renders byte for byte as version 1 did.
"""

from __future__ import annotations

import re

from courant.verify import credibility
from courant.verify.coverage import lines as coverage_lines
from courant.verify.verdict2 import AnyVerdict, VerdictV2

# C0 controls but newline and tab, DEL and C1: a run's producer chooses its name, and a terminal
# acts on these (security review 0.7.0, SEC070-6).
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def _shown(text: str) -> str:
    """`text` with every control character but newline and tab written as `\\xNN`."""
    return _CONTROL.sub(lambda m: f"\\x{ord(m.group()):02x}", text)


_LEAD_QUOTE = re.compile(r"\A( *)>")
_LEAD_HASH = re.compile(r"\A( *)#")
# A list marker that opens a list item: `-`, `+`, `*`, or 1 to 9 digits and `.` or `)`, then a
# space or the end. Inside that item a `#` or `>` would open a heading or a block quote.
_LEAD_BULLET = re.compile(r"\A( *)([-+*])(?= |\Z)")
_LEAD_ORDERED = re.compile(r"\A( *)([0-9]{1,9})([.)])(?= |\Z)")
_TILDES = re.compile(r"~{2,}")
# Four or more leading spaces (a tab is already one space) open an indented code block, at a
# paragraph's start and, one space further, inside a list item.
_LEAD_INDENT = re.compile(r"\A {4,}")


def _md_name(text: str) -> str:
    """Any evidence string a verdict carries (a run's id, a file it holds, a reason, a note, a
    hash), as inert Markdown: the one Markdown escape for every string `render_markdown`,
    `precheck.render_summary_md` and the Verification Report write (SEC070-6, GATE-15 R9).

    In order: `\\` as `\\\\` first, so no backslash in the evidence can undo an escape added
    after it; control characters as `\\xNN`, CR and LF as `\\r` and `\\n`, a tab as a space (one
    line); `&` as `&amp;` and `<` as `&lt;` (no HTML, entity or autolink); a `>` as `&gt;` only
    where it leads (a block quote), since inside the text it is inert and kept; a backtick as `'`
    and `|` as `\\|` (no code span, no table cell); `[` and `]` as `\\[` and `\\]` (no link,
    image, reference or footnote); each `~` next to another as `\\~` (no fence, no strikethrough;
    a lone `~` is kept); a leading `#` as `\\#` (no heading); and a leading list marker (`-`, `+`
    or `*`, or digits and `.` or `)`, then a space or the end) with its mark escaped, `\\-`,
    `\\+`, `\\*`, `1\\.`, `1\\)`, so the line stays a paragraph and no list item can hold a
    heading or a block quote. Leading means after any spaces. A leading run of four or more spaces
    (tabs count, as each is a space by then) has its first space written as `&#32;`, so the line
    opens no indented code block and still shows every space. A string holding none of these keeps
    its bytes."""
    text = str(text).replace("\\", "\\\\")
    text = _shown(text).replace("\r", "\\r").replace("\n", "\\n").replace("\t", " ")
    text = text.replace("&", "&amp;").replace("<", "&lt;")
    text = _LEAD_QUOTE.sub(r"\1&gt;", text)
    text = (text.replace("`", "'").replace("|", "\\|").replace("[", "\\[").replace("]", "\\]"))
    text = _TILDES.sub(lambda m: "\\~" * len(m.group()), text)
    text = _LEAD_BULLET.sub(r"\1\\\2", text)
    text = _LEAD_ORDERED.sub(r"\1\2\\\3", text)
    text = _LEAD_HASH.sub(r"\1\\#", text)
    return _LEAD_INDENT.sub(lambda m: "&#32;" + m.group()[1:], text)


def _md_item(text: str) -> str:
    """`_md_name` for a list item's text. An item with nothing to show is written `&#32;`: an
    empty or whitespace-only `- ` line under a paragraph is a setext underline in CommonMark and
    would turn that paragraph into a heading (GATE-15 R9, T-MD-ESCAPE round 5)."""
    shown = _md_name(text)
    return shown if shown.strip() else "&#32;"


def _one_line(text: str) -> str:
    """`text` as one line of a report: its line breaks shown, so a value read from the run cannot
    write a report line of its own (SEC070-6)."""
    return str(text).replace("\r", "\\r").replace("\n", "\\n")


_BACKTICKS = re.compile(r"`+")


def _md_code(text: str, *, cell: bool = False) -> str:
    """A whole Markdown code span, fences included, that shows an evidence string as written
    (GATE-15 R11): a run's label, a reason code, a path. CommonMark decodes no backslash escape
    and no entity inside a code span, so `_md_name`'s escapes would show literally there; this
    writes the text itself, with control characters and line breaks shown as `_shown` and
    `_one_line` show them, so it stays one line.

    The fence is one backtick longer than the longest run of backticks in the text, so none can
    end the span. A text that starts or ends with a backtick, or both starts and ends with a
    space, gets one space of padding on each side (CommonMark strips exactly that pair), unless
    it is all spaces; a tab is written `\\x09` like any other control character; an
    empty text is written as one space, since two bare backticks are text, not a span. With
    `cell=True` (a GFM table cell) `|` is written `\\|`: GFM splits a row into cells before it
    reads code spans and drops that `\\` again inside the span. A plain name keeps its bytes."""
    shown = _one_line(_shown(str(text))).replace("\t", "\\x09")
    if cell:
        shown = shown.replace("|", "\\|")
    fence = "`" * (max((len(m.group()) for m in _BACKTICKS.finditer(shown)), default=0) + 1)
    if not shown:
        shown = " "
    elif shown.strip(" ") and ("`" in (shown[0], shown[-1]) or shown[0] == shown[-1] == " "):
        shown = f" {shown} "
    return f"{fence}{shown}{fence}"


_WHY_HEAD = {"TRUSTWORTHY": "Notes", "NOT_TRUSTWORTHY": "Why", "NOT_ASSESSABLE": "Why",
             "accept": "Notes", "reject": "Why", "insufficient": "Why"}


def _accepted(v: AnyVerdict) -> bool:
    return v.verdict in ("TRUSTWORTHY", "accept")


def _basis(v: AnyVerdict) -> str | None:
    return v.basis if isinstance(v, VerdictV2) else None


def _read_with(v: AnyVerdict) -> str | None:
    """GATE-10 as amended 19 Dec 2026: the line a verdict read with `--log-read-limit` carries in
    every report, or None for the default's (`ToolInfo.log_read_limit`)."""
    from courant.verify.sentences import read_with_limit

    limit = v.tool.log_read_limit
    return None if limit is None else read_with_limit(limit)


def render_json(v: AnyVerdict) -> str:
    return v.to_json()


def _reason_lines(r, indent: str) -> list[str]:
    """A reason's lines in the text report, each one line whatever the run wrote (SEC070-6): a
    reason's value may quote the run (the reading check's "the solver: <name>", APL-7)."""
    lines = [f"{_one_line(r.code)} — {_one_line(r.summary)}"]
    lines.append(f"{indent}read    {_one_line(r.input)}")
    lines.append(f"{indent}method  {_one_line(r.method)}")
    if r.value is not None or r.threshold is not None:
        lines.append(f"{indent}value   {_one_line(r.value) if r.value is not None else '—'}"
                     f"   threshold "
                     f"{_one_line(r.threshold) if r.threshold is not None else '—'}")
    return lines


def render_text(v: AnyVerdict) -> str:
    out = [f"VERDICT   {v.verdict}   (rule {v.rule})"]
    if _basis(v):
        out.append(f"BASIS     {_basis(v)}")
    out.append(f"GRADE     {v.grade or '—'}")
    out.append(f"RUN       {_one_line(v.run.id)}"
               + (f" · {_one_line(v.run.solver)}" if v.run.solver else ""))
    if (read_with := _read_with(v)) is not None:
        out.append(f"READ      {read_with}")
    if v.reasons:
        out += ["", _WHY_HEAD[v.verdict].upper()]
        for i, r in enumerate(v.reasons, 1):
            first, *rest = _reason_lines(r, "     ")
            out.append(f"  {i:<2} {first}")
            out += rest
    if v.probable_causes and not _accepted(v):
        out += ["", "PROBABLE CAUSES"]
        out += [f"  {c.rank}  {c.code} — {c.name}" for c in v.probable_causes]
    out += _coverage_text(v)
    out += _credibility_text(v)
    out += _convergence_text(v)
    out += _conformance_text(v)
    if v.not_assessed:
        out += ["", "NOT CHECKED"]
        out += [f"  - {_one_line(s)}" for s in v.not_assessed]
    if v.next_action:
        out += ["", f"NEXT  {_one_line(v.next_action)}"]
    return _shown("\n".join(out)) + "\n"


def _coverage_text(v: AnyVerdict) -> list[str]:
    """TRD APL-5: what the verdict rests on, in `coverage.lines`' words; nothing for a verdict
    with no coverage (the default, and version 1)."""
    said = coverage_lines(v)
    if not said:
        return []
    head, *rest = said
    return ["", "COVERAGE", f"  {_one_line(head)}"] + [f"  - {_one_line(s)}" for s in rest]


def _credibility_text(v: AnyVerdict) -> list[str]:
    """TRD REP-9: the credibility section in `credibility.lines`' words; nothing for a verdict
    with none (the default, and version 1)."""
    said = credibility.lines(v)
    if not said:
        return []
    head, *rest = said
    return ["", "CREDIBILITY", f"  {_one_line(head)}"] + [f"  - {_one_line(s)}" for s in rest]


def _conformance_text(v: AnyVerdict) -> list[str]:
    c = v.conformance
    if c is None:
        return []
    conforming = sum(1 for i in c.items if i.conforms)
    out = ["", f"CONFORMANCE  {conforming} of {len(c.items)} specified values match the case"
               f" · spec {c.spec_sha256[:12]}"
               + (f" (locked {c.locked_sha256[:12]})" if c.locked_sha256 else "")]
    width = max((len(i.name) for i in c.items), default=0)
    for i in c.items:
        if i.conforms:
            continue
        if i.conforms is False:
            what = i.note or f"{i.found} in the case, {i.specified} specified"
            out.append(f"  ✗ {i.name:<{width}}  {what}  [{i.file}; {i.tolerance}]")
        else:
            out.append(f"  ? {i.name:<{width}}  not checked: {i.note}")
    return out


def _share(c) -> str:
    if c.wasted_steps is None:
        return ""
    pct = f" ({100 * float(c.wasted_fraction):.1f}%)" if c.wasted_fraction else ""
    wall = f"; {c.wasted_wall_clock_s} s wall clock" if c.wasted_wall_clock_s else ""
    ch = f"; {c.wasted_core_hours} core-hours" if c.wasted_core_hours else ""
    return f"{c.wasted_steps:,} of {c.steps_total:,} steps{pct} came after it{wall}{ch}"


def unrenderable(v: AnyVerdict) -> str | None:
    """Why this build cannot render `v`'s convergence block, or None (GATE-15 R10).

    None when there is no block or it found no monitor, which is when every renderer skips it.
    Otherwise the check is the rendering itself: `_share`, which the text, Markdown and HTML
    renderers all use. Its sentence names the block and no value in it, so nothing the sender
    wrote is echoed."""
    c = v.convergence
    if c is None or not c.monitors_found:
        return None
    try:
        _share(c)
    except (TypeError, ValueError, OverflowError) as exc:
        return (f"has a convergence block this build cannot render ({type(exc).__name__}: its "
                "wasted steps, steps total or wasted fraction)")
    return None


def _convergence_text(v: AnyVerdict) -> list[str]:
    c = v.convergence
    if c is None or not c.monitors_found:
        return []
    head = f"CONVERGENCE  {c.status} · {c.regime or 'regime unknown'}"
    if c.converged_at_step is not None:
        head = head + f" · the answer stopped changing at step {c.converged_at_step:,}"
    out = ["", head]
    if c.wasted_steps is not None:
        out.append(f"  {_share(c)}")
    out += [f"  {_one_line(m)}" for m in c.messages]
    out.append("  Reported beside the verdict, not in it (VER-5.4b is off). "
               "Details: courant convergence <case>.")
    return out


def render_markdown(v: AnyVerdict) -> str:
    out = [f"# Verification: {_md_name(v.run.id)}", ""]
    out.append(f"**Verdict:** `{v.verdict}` (rule {_md_name(v.rule)})  ")
    if _basis(v):
        out.append(f"**Basis:** `{_basis(v)}`  ")
    out.append(f"**Grade:** {v.grade or '—'}  ")
    out.append(f"**Solver:** {_md_name(v.run.solver) if v.run.solver else '—'}  ")
    out.append(f"**Verifier:** {_md_name(v.tool.name)} {_md_name(v.tool.version)}, schema `{v.schema_}`"
               + ("  " if _read_with(v) else ""))
    if (read_with := _read_with(v)) is not None:
        out.append(f"**Read:** {_md_name(read_with)}")
    out += ["", f"## {_WHY_HEAD[v.verdict]}", ""]
    if not v.reasons:
        out.append("No reason was raised.")
    else:
        out.append("| # | Code | Severity | Finding | Read | Method | Value | Threshold |")
        out.append("|---|---|---|---|---|---|---|---|")
        for i, r in enumerate(v.reasons, 1):
            out.append(f"| {i} | `{_md_name(r.code)}` | {r.severity} | {_md_name(r.summary)} "
                       f"| {_md_name(r.input)} | {_md_name(r.method)} "
                       f"| {_md_name(r.value) if r.value else '—'} "
                       f"| {_md_name(r.threshold) if r.threshold else '—'} |")
    if v.probable_causes:
        out += ["", "## Probable causes", ""]
        out += [f"{c.rank}. `{_md_name(c.code)}` — {_md_name(c.name)}" for c in v.probable_causes]
    said = coverage_lines(v)                    # TRD APL-5: absent from a default verdict
    if said:
        out += ["", "## Coverage", "", _md_name(said[0]), ""]
        out += [f"- {_md_item(s)}" for s in said[1:]]
    cred = getattr(v, "credibility", None)       # TRD REP-9: absent from a default verdict
    if cred is not None:
        out += ["", f"## {credibility.HEADING}", "", _md_name(credibility.count(cred)), ""]
        if cred.placard:
            out += [f"**{_md_name(cred.placard)}**", ""]
        out += [_md_name(credibility.MAPPING), "",
                "| Standard | Item | Measured by Courant | Evidence | Note |",
                "|---|---|---|---|---|"]
        out += [f"| {_md_name(r.standard)} | {_md_name(r.item)} | {r.status} "
                f"| {_md_name(', '.join(r.evidence) or '—')} | {_md_name(r.note)} |"
                for r in cred.rows]
    c = v.convergence
    if c is not None and c.monitors_found:
        regime = _md_name(c.regime) if c.regime else "—"
        out += ["", "## Convergence", "", f"**Status:** {c.status} · regime: {regime}  "]
        if c.converged_at_step is not None:
            out.append(f"**Stopping point:** step {c.converged_at_step:,}, binding monitor "
                       f"`{_md_name(c.binding_monitor)}`  ")
        if c.wasted_steps is not None:
            out.append(f"**After it:** {_md_name(_share(c))}  ")
        out += [f"- {_md_item(m)}" for m in c.messages]
        out.append("")
        out.append("Reported beside the verdict, not in it: policy rule VER-5.4b is off.")
    k = v.conformance
    if k is not None:
        out += ["", "## Conformance to the task specification", "",
                f"**Specification:** `{_md_name(k.spec_schema)}`, "
                f"SHA-256 `{_md_name(k.spec_sha256)}`"
                + (f", locked at `{_md_name(k.locked_sha256)}`" if k.locked_sha256 else "")
                + "  "]
        if k.task:
            out.append(f"**Task:** {_md_name(k.task)}  ")
        out += ["", "| Value | Specified | In the case | Tolerance | Read | Result |",
                "|---|---|---|---|---|---|"]
        for i in k.items:
            result = ("matches" if i.conforms else "**does not match**" if i.conforms is False
                      else f"not checked: {_md_name(i.note or '')}")
            if i.conforms is False and i.note:
                result += f" ({_md_name(i.note)})"
            name = i.name + (" (modelling choice)" if i.modelling_choice else "")
            out.append(f"| {_md_name(name)} | {_md_name(i.specified or '—')} "
                       f"| {_md_name(i.found or '—')} "
                       f"| {_md_name(i.tolerance)} | `{_md_name(i.file)}` {_md_name(i.location)}"
                       + (f" ({_md_name(i.basis)})" if i.basis else "") + f" | {result} |")
    out += ["", "## Not checked", ""]
    out += [f"- {_md_item(s)}" for s in v.not_assessed] or ["- Nothing."]
    if v.next_action:
        out += ["", "## Next action", "", _md_name(v.next_action)]
    out += ["", "## Inputs", "", "| File | Bytes | SHA-256 |", "|---|---|---|"]
    out += [f"| `{_md_name(f.path)}` | {f.bytes} | `{_md_name(f.sha256)}` |" for f in v.run.inputs]
    s = v.stats
    out += ["", (f"Parsed {s.events} events, {s.residual_steps} residual steps, "
                 f"{s.crashes} crash events, {s.divergences} divergence events.")]
    return _shown("\n".join(out)) + "\n"
