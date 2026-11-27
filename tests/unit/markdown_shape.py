"""Markdown shape helpers shared by the Markdown-escape suites (GATE-15 R9, R11).

Moved, byte for byte but for their public names, from `tests/security/test_report_injection.py`
(c82646a), so that suite and `tests/unit/test_gate_summary_md.py` hold one payload list and one
parser setup. A real CommonMark parser with GFM tables (`markdown-it-py`, which `rich` requires),
never a regex written to match the escape under test. Imports only `markdown_it`.
"""

from __future__ import annotations

#: Tokens no evidence string may make (R9).
FORBIDDEN = {"html_block", "html_inline", "link_open", "image", "fence", "code_block",
             "blockquote_open"}
PAYLOADS = ["<!-- x", "<img src=x onerror=alert(1)>", "[l](https://example.invalid)",
            "![i](https://example.invalid/i.png)", "\\[l](https://example.invalid)", "a | b",
            "`x`", "~~~", "> q", "# h", "&lt;!-- x", "x\n## Limits",
            # A leading list marker opens a list item, and inside it `#` or `>` opens a heading
            # or a block quote; leading means after up to 3 spaces too (round 2, B1).
            "- # h", "- > q", "1. # h", "* ## Limits", "   - # h",
            # Four leading spaces, or tabs a space each, open an indented code block (round 3,
            # M1): R9 says no code block.
            "    x", "\t\tx", "\t\t\t\tx",
            # A backslash in the evidence that would undo the escape added after it, were the
            # backslash not doubled first: `\[l\](...)` became `\\[l\\](...)`, a link (M3).
            "\\[l\\](https://example.invalid)"]
#: The benign value the hostile render is compared with: same verdict, same field, plain text.
PLAIN = "PLAINVALUE"


def md_parser():
    from markdown_it import MarkdownIt

    return MarkdownIt("commonmark").enable("table")


def flat_tokens(md: str) -> list:
    out = []
    for tok in md_parser().parse(md):
        out.append(tok)
        out += list(tok.children or ())
    return out


def md_shape(md: str) -> tuple[list[tuple[str, str]], list[list[list[str]]], int]:
    """(headings as (tag, raw text), each table's rows as their cells' raw text, code spans) of
    `md` parsed."""
    toks = md_parser().parse(md)
    heads, tables = [], []
    for i, tok in enumerate(toks):
        if tok.type == "heading_open":
            heads.append((tok.tag, toks[i + 1].content))
        elif tok.type == "table_open":
            tables.append([])
        elif tok.type == "tr_open":
            tables[-1].append([])
        elif tok.type in ("th_open", "td_open"):
            tables[-1][-1].append(toks[i + 1].content)
    spans = sum(1 for t in flat_tokens(md) if t.type == "code_inline")
    return heads, tables, spans
