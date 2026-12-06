"""The GitHub job summary's strings are inert (TRD GATE-15 R11; T-GATE-MD-ESCAPE).

`courant gate`'s summary (`courant/gate/run.py` `render_summary`: its stdout and the `--summary`
file the Action appends to `$GITHUB_STEP_SUMMARY`) writes every string a run or the repository
supplies through R9's one escape, `render._md_name`, with the 180-character cell cap applied
before the escape. Parsed as CommonMark with GFM tables (`tests/unit/markdown_shape.py`, the
parser and payloads the R9 suite uses), no such string makes HTML, a link or an image, a code
span or block, a block quote, a heading, a list item, or a table cell or row of its own, and no
control character reaches the summary.

Every row comes from a real `run_gate` on the real icoFoam cavity logs of
`tests/fixtures/gate-repo/` (a reject on `cfl.max`, an accept) plus a real `no-match` row; one
field is varied with `dataclasses.replace`. End to end, the real `cavity_blowup` log and its
sidecar are copied under hostile file names. The fixture is copied to a temporary directory
before anything runs (TST-4); nothing opens a connection (TST-5); `render_summary` is a pure
function of the result and is called for real (TST-3).

Written against 0.8.0's default summary (no tier or zone): from 1.0.0 (TRD GATE-17) the default
states both, so the plain results are judged with 0.8.0's tables (`checks_as_080`, and
`apply_checks_as_080` for the module's results) and GATE-25's form is `tiered_result`'s.
"""

from __future__ import annotations

import ast
import dataclasses
import shutil
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from courant import __version__
from courant.gate.config import load_config
from courant.gate.run import GateResult, render_summary, run_gate
from courant.verify.render import _CONTROL, _one_line, _shown
from tests.unit.markdown_shape import FORBIDDEN, PAYLOADS, PLAIN, flat_tokens, md_parser, md_shape

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "gate-repo"
RUN_PY = ROOT / "courant" / "gate" / "run.py"
NO_MATCH = "nothing/*.log"
pytestmark = pytest.mark.usefixtures("checks_as_080")


def _as_080(judge):
    """`judge()` under 0.8.0's tables (a module fixture cannot use the function fixture)."""
    from tests.conftest import apply_checks_as_080

    with pytest.MonkeyPatch.context() as mp:
        apply_checks_as_080(mp)
        return judge()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """TST-5: nothing here opens a connection (test_action.py's guard)."""
    def no_socket(*a, **k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", no_socket)
    monkeypatch.setattr(socket, "create_connection", no_socket)
    monkeypatch.setattr(socket, "getaddrinfo", no_socket)


def _copy_fixture(dest: Path) -> Path:
    shutil.copytree(FIXTURE, dest)
    return dest


@pytest.fixture(scope="module")
def fixture_result(tmp_path_factory) -> GateResult:
    """`run_gate` on a copy of the fixture repository as it is: one reject, one accept."""
    repo = _copy_fixture(tmp_path_factory.mktemp("gate_md_plain") / "repo")
    return _as_080(lambda: run_gate(repo, load_config(repo / "courant.toml")))


@pytest.fixture(scope="module")
def real_result(tmp_path_factory) -> GateResult:
    """`run_gate` on a copy of the fixture repository whose `courant.toml` names a second group
    that matches nothing: a real reject row, a real accept row and a real `no-match` row.
    `pack_store` is `evidence`, as the fixture has it; `packs_dir` is None."""
    repo = _copy_fixture(tmp_path_factory.mktemp("gate_md") / "repo")
    toml = repo / "courant.toml"
    toml.write_text(toml.read_text() + f'\n[[run]]\npaths = ["{NO_MATCH}"]\n')
    result = _as_080(lambda: run_gate(repo, load_config(toml)))
    kinds = sorted((r.kind, r.verdict or "") for r in result.rows)
    assert kinds == [("no-match", ""), ("verdict", "accept"), ("verdict", "reject")], kinds
    assert result.pack_store == "evidence" and result.packs_dir is None
    return result


def _row_index(result: GateResult, which: str) -> int:
    for i, r in enumerate(result.rows):
        if which == "no-match" and r.kind == "no-match":
            return i
        if which == "reject" and r.verdict == "reject":
            return i
    raise AssertionError(which)


def _on_row(which: str, **fields):
    def put(result: GateResult, s: str) -> GateResult:
        i = _row_index(result, which)
        rows = list(result.rows)
        rows[i] = dataclasses.replace(rows[i], **{k: s for k in fields})
        return dataclasses.replace(result, rows=rows)
    return put


def _on_pack_store(result: GateResult, s: str) -> GateResult:
    # The footer naming the pack store is written only when packs were asked for.
    return dataclasses.replace(result, pack_store=s, packs_dir="packs")


#: field -> how the string is set on the real result. Every string R11 lists.
SUMMARY_FIELDS = {
    "reject.run": _on_row("reject", run=1),
    "reject.rule": _on_row("reject", rule=1),
    "reject.reason_code": _on_row("reject", reason_code=1),
    "reject.reason": _on_row("reject", reason=1),
    "reject.why": _on_row("reject", why=1),
    "no-match.run": _on_row("no-match", run=1),
    # run_gate sets a no-match row's why to its error (run.py, judge_groups).
    "no-match.error": _on_row("no-match", error=1, why=1),
    "pack_store": _on_pack_store,
}

SUMMARY_PAYLOADS = [*PAYLOADS,
                    "x\n- y",                          # a list item in the failing list
                    "a`b",                             # one backtick ends the run's code span
                    # ... and what follows it is Markdown again: `a`b` alone keeps the number of
                    # code spans, this one makes HTML outside the span.
                    "a`<img src=x onerror=1>",
                    "x\n<!--",                         # an HTML block on its own line
                    "\x1b[31mred",                     # a terminal control sequence
                    "[" * 400 + "(https://e.invalid)"]  # hostile past the cap


def _block_types(md: str) -> list[str]:
    return [t.type for t in md_parser().parse(md)]


def _code_spans(md: str) -> list[str]:
    return [t.content for t in flat_tokens(md) if t.type == "code_inline"]


def _versionless(md: str) -> str:
    return md.replace(__version__, "{VERSION}")


# ------------------------------------------------------------------ A1


@pytest.mark.parametrize("payload", SUMMARY_PAYLOADS, ids=repr)
@pytest.mark.parametrize("field", sorted(SUMMARY_FIELDS))
def test_every_summary_string_is_inert(real_result, field, payload):
    """GATE-15 R11 (A1). The hostile summary makes none of FORBIDDEN and no control character;
    against the same result with the field holding plain text it has the same block structure
    (so no new heading, list item, paragraph or table row), the same headings, the same cells
    per row with every other cell unchanged, and the same number of code spans with every other
    span unchanged."""
    put = SUMMARY_FIELDS[field]
    plain_md = render_summary(put(real_result, PLAIN))
    assert PLAIN in plain_md, (field, "the field is not written into the summary")
    md = render_summary(put(real_result, payload))
    _assert_inert_against_plain(field, payload, md, plain_md)


def _assert_inert_against_plain(field: str, payload: str, md: str, plain_md: str) -> None:
    """A1's assertions: `md` (the field holding `payload`) against `plain_md` (the field holding
    PLAIN)."""
    made = sorted({t.type for t in flat_tokens(md)} & FORBIDDEN)
    assert made == [], (field, payload, made)
    assert not _CONTROL.search(md), (field, payload, "a control character reaches the summary")
    assert _block_types(md) == _block_types(plain_md), (field, payload, md)

    heads, tables, spans = md_shape(md)
    plain_heads, plain_tables, plain_spans = md_shape(plain_md)
    assert heads == plain_heads, (field, payload, heads)
    assert [[len(r) for r in t] for t in tables] == [[len(r) for r in t] for t in plain_tables], \
        (field, payload, tables, plain_tables)
    for t, want_t in zip(tables, plain_tables):
        for row, want_row in zip(t, want_t):
            for cell, want in zip(row, want_row):
                if PLAIN not in want:
                    assert cell == want, (field, payload, row, want_row)
    assert spans == plain_spans, (field, payload, spans, plain_spans)
    # The same holds for code spans as for cells: a backtick in a string that ends one span and
    # opens another keeps the count, so every span not holding the field reads as it did.
    for got, want in zip(_code_spans(md), _code_spans(plain_md)):
        if PLAIN not in want:
            assert got == want, (field, payload, got, want)


# ------------------------------------------------------------------ A2

HOSTILE_NAMES = ["<img src=x onerror=1>", "[l](x)", "a|b", "a`b", "x\n<!--", "\x1b[31mred",
                 "- # h", "a`<img src=x onerror=1>"]


@pytest.mark.parametrize("name", HOSTILE_NAMES, ids=repr)
def test_a_hostile_file_name_is_inert_end_to_end(tmp_path, name):
    """GATE-15 R11 (A2). The real `cavity_blowup` log and its sidecar, copied under a hostile
    file name (paired as `ingest.sidecar_of` pairs them), through `courant gate --summary`: the
    stdout is the summary file, it makes none of FORBIDDEN, its table has one row of 4 cells per
    run, its failing list one item per failing run, and no control character reaches either."""
    from courant.cli.main import app

    repo = _copy_fixture(tmp_path / "repo")
    runs = repo / "runs"
    shutil.copy(runs / "cavity_blowup.log.gz", runs / f"{name}.log.gz")
    shutil.copy(runs / "cavity_blowup.case.json", runs / f"{name}.case.json")
    summary = tmp_path / "summary.md"
    r = CliRunner().invoke(app, ["gate", "--root", str(repo), "--summary", str(summary)],
                           env={"COURANT_CACHE_DIR": str(tmp_path / "cache")})
    assert r.exit_code == 1, r.output                  # two copies of a real reject fail it
    text = summary.read_bytes().decode("utf-8")
    assert r.stdout == text

    for out in (r.stdout, text):
        assert not _CONTROL.search(out), (name, "a control character reaches the output")
    made = sorted({t.type for t in flat_tokens(text)} & FORBIDDEN)
    assert made == [], (name, made, text)
    _, tables, _ = md_shape(text)
    assert len(tables) == 1, (name, tables)
    header, *rows = tables[0]
    assert len(rows) == 3, (name, rows)                # the hostile copy, blowup, healthy
    assert all(len(row) == 4 for row in [header, *rows]), (name, tables)
    items = sum(1 for t in md_parser().parse(text) if t.type == "list_item_open")
    assert items == 2, (name, items, text)             # the hostile copy and cavity_blowup


# ------------------------------------------------------------------ A3

LONG = [c * 400 for c in ("a", "\\", "&", "[", "<", "|")]


def _cell_text(md: str, row_of: str, col: int) -> str:
    """The text a CommonMark reader sees in column `col` of the body row whose first cell holds
    `row_of`: the concatenated `text` children of that cell's inline token."""
    toks = md_parser().parse(md)
    rows, row, cell = [], None, None
    for i, tok in enumerate(toks):
        if tok.type == "tr_open":
            row = []
            rows.append(row)
        elif tok.type in ("th_open", "td_open") and row is not None:
            cell = toks[i + 1]
            row.append(cell)
    for row in rows:
        if row and row_of in row[0].content:
            return "".join(c.content for c in row[col].children or () if c.type == "text")
    raise AssertionError((row_of, md))


@pytest.mark.parametrize("s", LONG, ids=lambda s: repr(s[0]))
@pytest.mark.parametrize("field", ["reject.reason", "no-match.error"])
def test_a_long_cell_is_cut_before_it_is_escaped(real_result, field, s):
    """GATE-15 R11 (A3). A table cell shows at most the evidence's first 180 characters: a longer
    string is its first 179 and `…`, as a CommonMark reader sees it, whether or not its
    characters are ones the escape rewrites, so no escape is cut in half. (A reason's cell opens
    with its code span and `: `.)"""
    md = render_summary(SUMMARY_FIELDS[field](real_result, s))
    if field == "reject.reason":
        shown, prefix = _cell_text(md, "cavity_blowup", 3), ": "
    else:
        shown, prefix = _cell_text(md, NO_MATCH, 3), ""
    assert shown == prefix + s[:179] + "…", (field, s[0], len(shown), shown[-12:])


# ------------------------------------------------------------------ A4

#: `render_summary` at c82646a (before T-GATE-MD-ESCAPE) of `fixture_result`, version `{VERSION}`.
HONEST_FIXTURE = (
    "## Courant gate: 1 of 2 runs accepted\n"
    "\n"
    "`fail-on: not-accept` · Courant {VERSION} · 2 runs\n"
    "\n"
    "| Run | Verdict | Basis | First reason |\n"
    "|---|---|---|---|\n"
    "| `runs/cavity_blowup.log.gz` | **reject (VER-5.3), grade C** | validity | `cfl.max`: "
    "Courant number exceeds stability limit: max Co=9.66 at t=0.15 exceeds limit 1.0; still "
    "8.92 over the final fifth of the run |\n"
    "| `runs/cavity_healthy.log.gz` | accept (VER-5.6), grade A | validity | none |\n"
    "\n"
    "**The check fails:** 1 of 2 runs fail it.\n"
    "- `runs/cavity_blowup.log.gz`: reject (VER-5.3), first reason `cfl.max`\n")

#: The same, at c82646a, of `real_result` (its no-match row) with `packs_dir` set (the footer).
HONEST_NO_MATCH_FOOTER = (
    "## Courant gate: 1 of 3 runs accepted\n"
    "\n"
    "`fail-on: not-accept` · Courant {VERSION} · 3 runs\n"
    "\n"
    "| Run | Verdict | Basis | First reason |\n"
    "|---|---|---|---|\n"
    "| `nothing/*.log` | **no match** | – | the pattern 'nothing/*.log' matches no case "
    "directory or log |\n"
    "| `runs/cavity_blowup.log.gz` | **reject (VER-5.3), grade C** | validity | `cfl.max`: "
    "Courant number exceeds stability limit: max Co=9.66 at t=0.15 exceeds limit 1.0; still "
    "8.92 over the final fifth of the run |\n"
    "| `runs/cavity_healthy.log.gz` | accept (VER-5.6), grade A | validity | none |\n"
    "\n"
    "**The check fails:** 2 of 3 runs could not be judged or fail it.\n"
    "- `nothing/*.log`: the pattern 'nothing/*.log' matches no case directory or log\n"
    "- `runs/cavity_blowup.log.gz`: reject (VER-5.3), first reason `cfl.max`\n"
    "\n"
    "Evidence packs are kept in `evidence/` and attached to the workflow run.\n")


def test_honest_summaries_keep_their_bytes(fixture_result, real_result):
    """GATE-15 R11 (A4), a guard: a summary whose strings hold none of R9's characters keeps its
    bytes. Both expected texts were captured from `render_summary` at commit c82646a, before any
    change to `courant/gate/run.py`, with the version written `{VERSION}`. Passes today; must
    still pass."""
    assert _versionless(render_summary(fixture_result)) == HONEST_FIXTURE
    footer = dataclasses.replace(real_result, packs_dir="packs")
    assert _versionless(render_summary(footer)) == HONEST_NO_MATCH_FOOTER


# ------------------------------------------------------------------ A5


@pytest.mark.parametrize("blank", ["", "   ", "\t"], ids=repr)
@pytest.mark.parametrize("field", ["reject.reason", "no-match.error", "reject.why"])
def test_a_blank_string_makes_no_heading_and_no_block(real_result, field, blank):
    """GATE-15 R11 (A5). A blank or whitespace-only reason, error or why makes none of FORBIDDEN,
    the same headings (level and text) as the plain render, and no new list item: the class of
    bug T-MD-ESCAPE round 5 found in `_md_item` (an empty `- ` line is a setext underline)."""
    put = SUMMARY_FIELDS[field]
    plain_md = render_summary(put(real_result, PLAIN))
    md = render_summary(put(real_result, blank))
    made = sorted({t.type for t in flat_tokens(md)} & FORBIDDEN)
    assert made == [], (field, blank, made)
    assert md_shape(md)[0] == md_shape(plain_md)[0], (field, blank, md)
    items = [t for t in md_parser().parse(md) if t.type == "list_item_open"]
    plain_items = [t for t in md_parser().parse(plain_md) if t.type == "list_item_open"]
    assert len(items) == len(plain_items), (field, blank, md)


# ------------------------------------------------------------------ code spans (review major 1)
#
# The run label, the first reason's code and the pack store sit in code spans. CommonMark decodes
# no backslash escape and no entity inside a code span, so `_md_name`'s `\[` and `&amp;` would
# show as written. Each such span is written whole by `render._md_code`: a reader sees the
# evidence's own text (after the 180-character cut in a table cell; control characters and line
# breaks shown as `_shown` and `_one_line` show them), a backtick in it cannot end the span, and
# in a table cell a `|` cannot start a cell (GFM drops the `\` of `\|` inside a code span too).

#: Run labels and reason codes a reader must see as written.
CODE_NAMES = ["a&b[1]", "runs/cavity[Re100]&fine.log.gz", "x\\y", "x\\", "&amp;", "a`b",
              "a``b", "`a`", "`", "``` x", "a|b", "a\\|b", " a ", "<img src=x onerror=1>",
              "[l](https://e.invalid)", "- # h", "a`<img src=x onerror=1>", "a`|`b",
              "x\ny", "\x1b[31mred"]

#: field -> how many code spans hold it: the table and the failing list, or the footer alone.
CODE_SPAN_FIELDS = {"reject.run": 2, "no-match.run": 2, "reject.reason_code": 2, "pack_store": 1}


def _seen(s: str) -> str:
    """What a reader sees for `s`: its text, a control character as `\\xNN` and a line break as
    `\\n` (render._shown, render._one_line)."""
    return _one_line(_shown(s))


def _field_spans(result: GateResult, field: str, s: str) -> tuple[list[str], list[str], str]:
    """(the code spans holding the field in the plain render, the same spans with the field
    holding `s`, the hostile summary). The pack store's span holds the path and `/`."""
    put = SUMMARY_FIELDS[field]
    plain = _code_spans(render_summary(put(result, PLAIN)))
    at = [i for i, c in enumerate(plain) if c in (PLAIN, PLAIN + "/")]
    assert len(at) == CODE_SPAN_FIELDS[field], (field, plain)
    md = render_summary(put(result, s))
    got = _code_spans(md)
    assert len(got) == len(plain), (field, s, "the number of code spans changed", got, plain)
    return [plain[i] for i in at], [got[i] for i in at], md


@pytest.mark.parametrize("name", CODE_NAMES, ids=repr)
@pytest.mark.parametrize("field", sorted(CODE_SPAN_FIELDS))
def test_a_code_span_shows_the_evidence_as_written(real_result, field, name):
    """Review major 1. A run label or reason code (in the table and in the failing list) and the
    pack store (in the footer), parsed as CommonMark with GFM tables: the code span holding it
    reads exactly the evidence's text, with no escape shown literally, no backtick ending it
    early and no `\\` left before a `|`."""
    plain, got, _ = _field_spans(real_result, field, name)
    want = [_seen(name) + ("/" if p.endswith("/") else "") for p in plain]
    assert got == want, (field, name, got, want)


@pytest.mark.parametrize("name", CODE_NAMES, ids=repr)
@pytest.mark.parametrize("field", sorted(CODE_SPAN_FIELDS))
def test_a_code_span_name_stays_inert(real_result, field, name):
    """Review major 1, the guard. Written as itself, a hostile name still makes no HTML, link,
    image, code block or block quote, no heading, list item, paragraph, table row or cell of its
    own, and leaves every other cell and every other code span as it was (A1's assertions)."""
    put = SUMMARY_FIELDS[field]
    _assert_inert_against_plain(field, name, render_summary(put(real_result, name)),
                                render_summary(put(real_result, PLAIN)))


@pytest.mark.parametrize("c", ["a", "`", "|", "\\", "[", "&"], ids=repr)
@pytest.mark.parametrize("field", ["reject.run", "no-match.run"])
def test_a_long_run_label_is_cut_inside_its_code_span(real_result, field, c):
    """Review major 1 with R11's cap. A 400-character run label reads, in its table cell's code
    span, as its first 179 characters and `…`, and in the failing list (not capped) as itself,
    whatever its characters."""
    s = c * 400
    _, (table, listed), _ = _field_spans(real_result, field, s)
    assert table == s[:179] + "…", (field, c, len(table), table[-8:])
    assert listed == s, (field, c, len(listed), listed[-8:])


# ------------------------------------------------------------------ GATE-25's form (T-ACT-SUMMARY)
#
# Under `verdict.tier` (`--checks next` until GATE-17's promotion) the summary gives each run's
# tier, zone and every reason: the reasons' codes in the table (code spans) and each reason's
# sentence in a nested list. R11 holds there too.


@pytest.fixture(scope="module")
def tiered_result(tmp_path_factory) -> GateResult:
    """`real_result`'s repository judged under `--checks next`: a real reject (three reasons), a
    real accept and a real `no-match` row, the summary in GATE-25's form."""
    repo = _copy_fixture(tmp_path_factory.mktemp("gate_md_tiered") / "repo")
    toml = repo / "courant.toml"
    toml.write_text(toml.read_text() + f'\n[[run]]\npaths = ["{NO_MATCH}"]\n')
    result = run_gate(repo, load_config(toml), checks="next")
    reject = result.rows[_row_index(result, "reject")]
    assert len(reject.reasons) == len(reject.messages) == 3, reject
    assert "| Tier | Zone |" in render_summary(result)
    return result


def _on_messages(result: GateResult, s: str) -> GateResult:
    i = _row_index(result, "reject")
    rows = list(result.rows)
    rows[i] = dataclasses.replace(rows[i], messages=(s,) * len(rows[i].messages))
    return dataclasses.replace(result, rows=rows)


def _on_codes(result: GateResult, s: str) -> GateResult:
    i = _row_index(result, "reject")
    rows = list(result.rows)
    rows[i] = dataclasses.replace(rows[i], reasons=(s, *rows[i].reasons[1:]))
    return dataclasses.replace(result, rows=rows)


#: Every string R11 lists that GATE-25's form writes: the first reason's sentence is one of the
#: reasons' sentences there, so `reject.reason` gives way to `reject.messages`.
TIERED_FIELDS = {**{k: v for k, v in SUMMARY_FIELDS.items() if k != "reject.reason"},
                 "reject.messages": _on_messages, "reject.reasons": _on_codes}


@pytest.mark.parametrize("payload", SUMMARY_PAYLOADS, ids=repr)
@pytest.mark.parametrize("field", sorted(TIERED_FIELDS))
def test_every_tiered_summary_string_is_inert(tiered_result, field, payload):
    """GATE-15 R11 in GATE-25's form: A1's assertions, with every reason's code and sentence; and
    no line of the summary (the step's log) can start a workflow command."""
    put = TIERED_FIELDS[field]
    plain_md = render_summary(put(tiered_result, PLAIN))
    assert PLAIN in plain_md, (field, "the field is not written into the summary")
    md = render_summary(put(tiered_result, payload))
    _assert_inert_against_plain(field, payload, md, plain_md)
    assert not any(ln.lstrip().startswith("::") for ln in md.splitlines()), (field, payload)


@pytest.mark.parametrize("s", LONG, ids=lambda s: repr(s[0]))
def test_a_long_reason_is_cut_before_it_is_escaped(tiered_result, s):
    """Each reason's sentence in GATE-25's list is shown whole up to `run.SENTENCE_LIMIT`
    characters, then cut as R11 cuts a cell, before its escape: its first 999 characters and `…`,
    as a CommonMark reader sees it, whatever its characters; a 400-character sentence whole."""
    from courant.gate.run import SENTENCE_LIMIT

    assert SENTENCE_LIMIT == 1000
    md = render_summary(_on_messages(tiered_result, s))
    first = tiered_result.rows[_row_index(tiered_result, "reject")].reasons[0]
    whole = [t for t in md_parser().parse(md) if t.type == "inline" and t.children
             and t.children[0].type == "code_inline" and t.children[0].content == first
             and len(t.children) > 1 and t.children[1].content.startswith(": ")]
    assert len(whole) == 1, md
    assert "".join(c.content for c in whole[0].children[1:] if c.type == "text") == ": " + s
    s = s * 5
    md = render_summary(_on_messages(tiered_result, s))
    first = tiered_result.rows[_row_index(tiered_result, "reject")].reasons[0]
    items = [t for t in md_parser().parse(md) if t.type == "inline" and t.children
             and t.children[0].type == "code_inline" and t.children[0].content == first
             and len(t.children) > 1 and t.children[1].content.startswith(": ")]
    assert len(items) == 1, md
    shown = "".join(c.content for c in items[0].children[1:] if c.type == "text")
    assert shown == ": " + s[:999] + "…", (s[0], len(shown), shown[-12:])


def test_an_empty_run_label_still_makes_its_code_spans(real_result):
    """Review major 1. An empty run label makes no empty or broken span: its table cell and its
    failing-list item each hold one code span showing nothing but space, and no backtick is left
    as text."""
    _, got, md = _field_spans(real_result, "reject.run", "")
    assert all(g.strip() == "" for g in got), got
    text = [t.content for t in flat_tokens(md) if t.type == "text" and "`" in t.content]
    assert text == [], (text, md)


@pytest.mark.parametrize("cell", [False, True], ids=["paragraph", "table cell"])
@pytest.mark.parametrize("name", [*CODE_NAMES, "a" * 300, "`" * 7], ids=lambda s: repr(s[:12]))
def test_the_code_span_writer(name, cell):
    """`courant.verify.render._md_code(text, *, cell=False)`, the one code-span writer: the whole
    span, fences included. In a paragraph, and with `cell=True` in a GFM table row between two
    plain cells, it parses to exactly one code span reading `text` as written (a control
    character `\\xNN`, a line break `\\n`; no cut: the cap is the caller's), makes none of
    FORBIDDEN, and leaves the row at three cells with its neighbours intact."""
    from courant.verify import render

    span = render._md_code(name, cell=cell)
    assert not _CONTROL.search(span) and "\n" not in span and "\r" not in span, repr(span)
    if cell:
        md = f"| A | B | C |\n|---|---|---|\n| left | {span} | right |\n"
    else:
        md = f"before {span} after\n"
    made = sorted({t.type for t in flat_tokens(md)} & FORBIDDEN)
    assert made == [], (name, span, made)
    assert _code_spans(md) == [_seen(name)], (name, span, _code_spans(md))
    if cell:
        _, tables, _ = md_shape(md)
        assert tables[0][1][0] == "left" and tables[0][1][2] == "right", (name, span, tables)
        assert [len(r) for r in tables[0]] == [3, 3], (name, span, tables)


def test_the_code_span_writer_keeps_plain_names_and_never_makes_an_empty_span():
    """A plain name keeps the bytes the summary has always written (A4), in a paragraph and in a
    cell; an empty string is still one code span (two bare backticks are not a span in
    CommonMark, they are text), showing nothing but space."""
    from courant.verify import render

    for name in ("runs/cavity_blowup.log.gz", "cfl.max", "nothing/*.log", "evidence/"):
        assert render._md_code(name) == f"`{name}`"
        assert render._md_code(name, cell=True) == f"`{name}`"
    for cell in (False, True):
        md = f"before {render._md_code('', cell=cell)} after\n"
        spans = _code_spans(md)
        assert len(spans) == 1 and spans[0].strip() == "", (cell, md, spans)
        assert not [t for t in flat_tokens(md) if t.type == "text" and "`" in t.content], md


# ------------------------------------------------------------------ A6

#: The strings R11 lists, as `render_summary` reads them.
_ROW_FIELDS = {"run", "rule", "reason_code", "reason", "why", "error"}
#: R9's escape and the code-span writer, both defined once, in `courant/verify/render.py`; a
#: helper `run.py` defines counts as one of them only when it calls one and `.replace`s nothing
#: (`_writers`), as `_cell` does with its cut.
_RENDER_WRITERS = {"_md_name", "_md_code"}
_ESCAPES = _RENDER_WRITERS | {"_cell"}
#: Characters R9's escape rewrites; a `.replace` of one in run.py is an escape of its own.
_R9_LITERALS = {"\\", "\n", "\r", "&", "<", ">", "`", "|", "[", "]", "~", "#"}


def _parents(tree: ast.AST) -> dict[ast.AST, ast.AST]:
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def _is_escape_call(node: ast.AST, escapes: set[str] = _ESCAPES) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
        and node.func.id in escapes


def _writers(tree: ast.Module) -> set[str]:
    """`_RENDER_WRITERS` and every function `run.py` defines that calls one of them and calls no
    `.replace`: a cut, then the one writer."""
    out = set(_RENDER_WRITERS)
    for f in tree.body:
        if not isinstance(f, ast.FunctionDef):
            continue
        calls = [c for c in ast.walk(f) if isinstance(c, ast.Call)]
        if any(isinstance(c.func, ast.Attribute) and c.func.attr == "replace" for c in calls):
            continue
        if any(isinstance(c.func, ast.Name) and c.func.id in _RENDER_WRITERS for c in calls):
            out.add(f.name)
    return out


def _in_a_test(node: ast.AST, parent: ast.AST) -> bool:
    """`node` is (inside) the condition of an if, a conditional expression or a comprehension."""
    if isinstance(parent, (ast.If, ast.IfExp, ast.While)) and node is parent.test:
        return True
    return isinstance(parent, ast.comprehension) and node in parent.ifs


def test_the_summary_has_one_markdown_escape():
    """GATE-15 R11 (A6). `courant/gate/run.py` defines no Markdown escape of its own: it imports
    `_md_name` from `courant.verify.render`, defines no `_md_name`, no `_cell` that calls
    `.replace`, and no `.replace` of a character R9 rewrites; and every string R11 lists that
    `render_summary` writes (a row's run, rule, reason code, reason, why and error, and the
    pack store) is written through `_md_name` or the cell helper."""
    tree = ast.parse(RUN_PY.read_text(encoding="utf-8"))

    imported = {(n.module, a.name) for n in tree.body if isinstance(n, ast.ImportFrom)
                for a in n.names}
    assert ("courant.verify.render", "_md_name") in imported, sorted(imported)

    assert ("courant.verify.render", "_md_code") in imported, \
        ("run.py writes its code spans by hand, not through render._md_code", sorted(imported))

    funcs = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert "_md_name" not in funcs, "run.py defines an _md_name of its own"
    assert "_md_code" not in funcs, "run.py defines an _md_code of its own"
    if "_cell" in funcs:
        replaces = [c for c in ast.walk(funcs["_cell"]) if isinstance(c, ast.Call)
                    and isinstance(c.func, ast.Attribute) and c.func.attr == "replace"]
        assert replaces == [], "_cell escapes on its own with .replace"
    own = [ast.unparse(c) for c in ast.walk(tree) if isinstance(c, ast.Call)
           and isinstance(c.func, ast.Attribute) and c.func.attr == "replace" and c.args
           and isinstance(c.args[0], ast.Constant) and c.args[0].value in _R9_LITERALS]
    assert own == [], own

    render = funcs["render_summary"]
    escapes = _writers(tree) | {"_cell"}
    parents = _parents(render)
    raw = []
    for node in ast.walk(render):
        if not isinstance(node, ast.Attribute) or not isinstance(node.ctx, ast.Load):
            continue
        if not isinstance(node.value, ast.Name):
            continue
        if not ((node.value.id == "r" and node.attr in _ROW_FIELDS)
                or (node.value.id == "result" and node.attr == "pack_store")):
            continue
        cur, ok = node, False
        while cur in parents:
            up = parents[cur]
            if _is_escape_call(up, escapes) or _in_a_test(cur, up):
                ok = True
                break
            cur = up
        if not ok:
            raw.append(f"{ast.unparse(node)} at line {node.lineno}")
    assert raw == [], raw

    # The review's finding, structurally: a field written between hand-typed backticks sits in a
    # code span `_md_name` was not written for (CommonMark decodes no escape inside one), and
    # a backtick in it ends the span. A code span holding a field is written whole, fences and
    # all, by `_md_code`. (`fail-on: {...}` is a fixed word after a space, not a field.)
    by_hand = []
    for js in ast.walk(render):
        if not isinstance(js, ast.JoinedStr):
            continue
        for before, value in zip(js.values, js.values[1:]):
            if isinstance(value, ast.FormattedValue) and isinstance(before, ast.Constant) \
                    and str(before.value).endswith("`"):
                by_hand.append(f"`{{{ast.unparse(value.value)}}} at line {value.lineno}")
    assert by_hand == [], by_hand


def test_the_code_span_writer_pads_only_where_commonmark_strips_and_shows_a_tab():
    """Review of the code-span fix (17 Nov 2026): a single leading or trailing space is kept by
    CommonMark, so it needs no padding and the old bytes stay; a tab is a control character and
    is written `\\x09` like the rest (R11)."""
    from courant.verify import render
    assert render._md_code("cavity ") == "`cavity `"
    assert render._md_code(" x/") == "` x/`"
    assert render._md_code(" a ") == "`  a  `"
    assert render._md_code("a\tb") == "`a\\x09b`"
    assert render._md_code("a\tb", cell=True) == "`a\\x09b`"
