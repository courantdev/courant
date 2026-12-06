"""foamlib's parser in time linear in what it reads, reading every file as foamlib reads it but
a word, which it reads as OpenFOAM reads one (TRD VER-23, T-FOAMGUARD-2, T-GATE-DEFAULT).

foamlib 1.7.10 (`foamlib/_files/_parsing/_parser.py`) hangs on a list cut mid-write, a typo in a
list, or a list nested a few dozen deep: its numeric-list patterns backtrack exponentially when a
list does not close as numbers, its general parser reads the rest of a list once per item, and
re-reads a nested list once per earlier sibling (research/notes/invariants-070/FINDINGS.md, the
guard's review at research/notes/cloud-batch-nov4/foamguard-review.md). `install` changes how
foamlib finds an answer, never which answer: on every input where foamlib 1.7.10 finishes, it
returns what foamlib returns, raises what foamlib raises (the same type, position, expectation
and text), with two exceptions under `linear`, both outside every verdict: how many warnings
foamlib gives on a repeated key (`_entry_parser`), and the `__context__` chain of a failure
re-raised from memory (`_entry_parser`, at the re-raise). Off, these too are 1.7.10's
(`tests/unit/test_foamlinear_differential.py`).

**One answer is changed: a word** (T-GATE-DEFAULT round 2, 1 Dec 2026: read what the solver
read). Under `linear` a word is read as OpenFOAM v2406 reads one (`openfoam_words`, from
`word::valid`, src/OpenFOAM/primitives/strings/word/wordI.H:59-71, and `ISstream::read`,
src/OpenFOAM/db/IOstreams/Sstreams/ISstream.C:542-870): it may begin with any of
`! % & < > ? @ \\ ^ | ~` and the backquote, and hold any of `, ? @ \\ ~` and the backquote,
which foamlib 1.7.10 refuses (`result @@zeroGrad;` and `result d@@dt2;` in v2406's pisoFoam RAS
cavity's `system/controlDict`). Nothing else changes, so the contract above holds against
foamlib 1.7.10 with OpenFOAM's words (`openfoam_words` on foamlib as it ships: the differential
test's `words` mode), and against foamlib 1.7.10 itself on every input that holds none of those
bytes; a file foamlib 1.7.10 reads whole is read the same.

- **The number patterns** (the five `_ASCIINumericListParser`s and the two faces patterns) are
  each replaced by `_Exact`, whose `match` is the pattern's own `match`. It first tries the same
  pattern with every repeat made possessive, which never backtracks. Without a `//` comment every
  match the original can make ends at the same byte, so a possessive match is `re`'s, and a
  possessive failure is `re`'s unless a number may be split to make up a row (the uncommented
  row and face patterns, `(?:F+\\s*){3}` reads `(1.5 2.5)` as three numbers). A `//` comment can
  end anywhere before its newline, so `re` may match where the possessive pattern does not, or
  match elsewhere where it does (`_Exact`). In those cases, and only then, `first_match` runs
  the original pattern as a backtracking machine that never visits a (state, position) twice,
  RE2's bit-state rule: the same first match, in time linear in the text (times the pattern's
  length).
- **The general parser** reads a list item by item, and tries each item as a keyword entry first,
  which reads every item left to the list's end before it fails on the missing `;` (review of
  0.7.0, R2-1; INV6-F4). `_parse_data_entry` is foamlib's own, remembering each answer at each
  position of a file (a pure function of the bytes and the position), and
  `_parse_keyword_entry` is foamlib's own, asking where `_parse_data` would stop before it builds
  a value only to fail on the `;`. Nesting is then linear too (the guard's M3). Both keep
  foamlib's frames, one per call; `_Exact.match` adds one frame at a leaf, where the pattern runs.
- **A word** (`openfoam_words`): foamlib's own `_parse_token`, its code object unchanged, run
  over word tables that also hold OpenFOAM's added word bytes; no foamlib code is restated
  (research/notes/foamlinear-cleanroom/). Inside `linear(on)` the mode's own function is put in
  `fp._parse_token` (`_set_token`), so neither mode adds a frame at that leaf.

**Behind `--checks next` (`case.foam_linear`, 0.8.0, GATE-13).** The replacements are in foamlib
for the whole process once installed, but each asks `linear` first: outside it (the default, and
every other user of foamlib in the process) each hands the question to foamlib's own pattern, or
does what foamlib's own function does, so foamlib answers as 1.7.10 and takes the time it took,
a list cut mid-write still hanging (review of 0.7.0, A6-1). The ingest, the pipeline and
preflight enter it where the mode is known (`foamguard.guarded`); outside every `linear` (a
reader no verdict path wraps, a fresh thread) a read is what the default mode gives,
`checks.enabled(FOAM_LINEAR)`. Promoted to the default in 1.0.0, a named GATE-13 exception in
GATE-17's one commit (T-GATE-DEFAULT; docs/specs/release-1.0.0.md R-IN-1): from then every read
of foamlib in the process is linear.

On any other foamlib nothing is installed (`INSTALLED` is False and `WHY_NOT` says why): the
proofs are of 1.7.10's patterns, word tables (`TOKEN_DIGEST`) and functions, which
`tests/unit/test_foam_backtracking.py` pins by hash, and `pyproject.toml` allows no other. foamlib
then reads as it ships: a word OpenFOAM reads and foamlib refuses leaves its dictionary unread
(`case.unreadable_dict`), never read otherwise.
"""

from __future__ import annotations

import bisect
import re
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

#: The foamlib these proofs are of. Checked at install, with `PATTERN_DIGEST`; the test pins its
#: parser file byte for byte.
FOAMLIB = "1.7.10"

#: Each replaced pattern: (where it is, which attribute, its family). The family names the one
#: ambiguity left once every repeat is possessive: "scalar" none (`(?:\\s*F+)*\\s*\\)` is any
#: run of spaces and number characters, then `)`), "rows" a number split into pieces, "comments"
#: a `//` comment ended early.
_PATTERNS = (
    ("_parse_ascii_integer_list", "_uncommented_pattern", "scalar"),
    ("_parse_ascii_integer_list", "_pattern", "comments"),
    ("_parse_ascii_float_list", "_uncommented_pattern", "scalar"),
    ("_parse_ascii_float_list", "_pattern", "comments"),
    ("_parse_ascii_vector_list", "_uncommented_pattern", "rows"),
    ("_parse_ascii_vector_list", "_pattern", "comments"),
    ("_parse_ascii_symm_tensor_list", "_uncommented_pattern", "rows"),
    ("_parse_ascii_symm_tensor_list", "_pattern", "comments"),
    ("_parse_ascii_tensor_list", "_uncommented_pattern", "rows"),
    ("_parse_ascii_tensor_list", "_pattern", "comments"),
    (None, "_UNCOMMENTED_FACES_LIKE_LIST", "faces"),
    (None, "_FACES_LIKE_LIST", "comments"),
)

INSTALLED = False
WHY_NOT: str | None = "not installed yet"

#: The bytes of a number as OpenFOAM writes it in ASCII, for use inside `[...]`: the digits, the
#: point, both signs, the exponent letter, and the letters of `inf`, `infinity` and `nan`, each
#: letter in either case (SPEC.md R1). The set matters, not the order.
_F = rb"0-9.+\-aAeEfFiInNtTyY"
#: The bytes of an integer, for use inside `[...]`: the digits and both signs.
_I = rb"0-9+\-"
_BLOCK = rb"/\*(?:[^*]|\*(?!/))*+\*/"
#: Every byte the commented patterns consume outside a comment (spaces, number characters and
#: parentheses), and whole block comments, each of which ends at its first `*/`. No `/` is
#: consumed but inside a block comment, so a path that ends a `//` comment early must begin one
#: where this stops.
_NO_LINE_COMMENT = re.compile(rb"(?:[\s()" + _F + rb"]++|" + _BLOCK + rb")*+")
#: The uncommented row patterns read a row as `(`, a number, then numbers and spaces, then `)`
#: (`\\s*\\(` + `(?:F+\\s*){k}` + `\\)\\s*`), whatever the count of written numbers. When the
#: list is not such rows then `)`, no split of a number makes it one.
_ROWS_ANY = re.compile(rb"(?:\s*+\([" + _F + rb"][\s" + _F + rb"]*+\)\s*+)*+\)")
#: The same for faces: `3` or `4`, `(`, integers and spaces, `)` (`_UNCOMMENTED_THREE_FACE_LIKE`).
_FACES_ANY = re.compile(rb"(?:\s*+[34]\s*+\(\s*+[\s" + _I + rb"]*+\))*+\s*+\)")
#: The span from `pos` to `endpos`, as a real `re.Match`.
_SPAN = re.compile(rb"(?s:.)*+")


def possessive(pattern: bytes) -> bytes:
    """`pattern` with every greedy repeat (`*`, `+`, `?`, `{m,n}`) made possessive. Text outside a
    character class only; foamlib's patterns use no lazy repeat."""
    out = bytearray()
    i, n, in_class = 0, len(pattern), False
    while i < n:
        c = pattern[i:i + 1]
        if c == b"\\":
            out += pattern[i:i + 2]
            i += 2
            continue
        if in_class:
            out += c
            i += 1
            in_class = c != b"]"
            continue
        if c == b"[":
            j = i + 1 + (pattern[i + 1:i + 2] == b"^")
            j += pattern[j:j + 1] == b"]"                 # a `]` first is a member
            out += pattern[i:j]
            i, in_class = j, True
            continue
        if c == b"(" and pattern[i + 1:i + 2] == b"?":
            out += pattern[i:i + 3]                         # `(?:`, `(?!`: not a repeat
            i += 3
            continue
        if c == b"{":
            j = pattern.index(b"}", i) + 1
            out += pattern[i:j]
            i = j
        elif c in (b"*", b"+", b"?"):
            out += c
            i += 1
        else:
            out += c
            i += 1
            continue
        if pattern[i:i + 1] in (b"+", b"?"):
            raise ValueError(f"a lazy or possessive repeat at {i}: not one of foamlib's")
        out += b"+"
    return bytes(out)


# ------------------------------------------------------------------ the original, as a machine
_CHAR, _SPLIT, _JUMP, _NOT_NEXT, _MATCH = range(5)


def _table(node) -> bytes:
    """The bytes one single-character node of `re._parser` matches, as a 256-byte table."""
    from re import _constants as c

    op, av = node
    if op is c.LITERAL:
        return bytes(b == av for b in range(256))
    if op is c.NOT_LITERAL:
        return bytes(b != av for b in range(256))
    if op is c.IN:
        hit, negate = [False] * 256, False
        for iop, iav in av:
            if iop is c.NEGATE:
                negate = True
            elif iop is c.LITERAL:
                hit[iav] = True
            elif iop is c.RANGE:
                for b in range(iav[0], iav[1] + 1):
                    hit[b] = True
            elif iop is c.CATEGORY and iav is c.CATEGORY_SPACE:
                for b in b" \t\n\r\f\v":                 # sre's `\s` on bytes
                    hit[b] = True
            else:
                raise ValueError(f"a class member foamlib's patterns do not use: {iop}")
        return bytes(h != negate for h in hit)
    raise ValueError(f"not a single character: {op}")


def program(compiled: re.Pattern) -> tuple[list, list, list]:
    """`compiled`, parsed by `re`'s own parser, as instructions in its order of preference."""
    from re import _constants as c
    from re import _parser

    ops: list[int] = []
    a1: list = []
    a2: list = []

    def emit(op, x=None, y=None) -> int:
        ops.append(op)
        a1.append(x)
        a2.append(y)
        return len(ops) - 1

    def seq(nodes) -> None:
        for node in nodes:
            one(node)

    def one(node) -> None:
        op, av = node
        if op in (c.LITERAL, c.NOT_LITERAL, c.IN):
            emit(_CHAR, _table(node))
        elif op is c.SUBPATTERN:
            group, add, drop, body = av
            if group is not None or add or drop:
                raise ValueError("a group or a flag foamlib's patterns do not use")
            seq(body)
        elif op is c.BRANCH:
            alts, jumps = av[1], []
            for k, alt in enumerate(alts):
                if k < len(alts) - 1:
                    split = emit(_SPLIT)
                    a1[split] = len(ops)
                    seq(alt)
                    jumps.append(emit(_JUMP))
                    a2[split] = len(ops)
                else:
                    seq(alt)
            for j in jumps:
                a1[j] = len(ops)
        elif op is c.MAX_REPEAT:
            lo, hi, body = av
            if body.getwidth()[0] == 0:
                raise ValueError("a repeat that can match nothing: not one of foamlib's")
            for _ in range(lo):
                seq(body)
            if hi == c.MAXREPEAT:
                split = emit(_SPLIT, len(ops) + 1)
                seq(body)
                emit(_JUMP, split)
                a2[split] = len(ops)
            else:
                splits = []
                for _ in range(hi - lo):
                    splits.append(emit(_SPLIT, len(ops) + 1))
                    seq(body)
                for s in splits:
                    a2[s] = len(ops)
        elif op is c.ASSERT_NOT:
            direction, body = av
            if direction != 1 or len(body) != 1:
                raise ValueError("a lookaround foamlib's patterns do not use")
            emit(_NOT_NEXT, _table(body[0]))
        else:
            raise ValueError(f"an operator foamlib's patterns do not use: {op}")

    seq(_parser.parse(compiled.pattern, compiled.flags))
    emit(_MATCH)
    return ops, a1, a2


def first_match(prog: tuple[list, list, list], data, pos: int) -> int | None:
    """The end of the match `re` finds first for the program at `pos`, or None. `data` is read
    in place (bytes or the bytearray foamlib parses), never copied.

    Backtracking in `re`'s order of preference, but a (instruction, position) already visited is
    not visited again: its every continuation failed, since no repeat of these patterns can match
    nothing, so no path comes back to it while it is being tried (RE2's bit-state backtracker).
    At most one visit per instruction and byte. The visited states are a set, not RE2's bitmap: a
    bitmap is the rest of the file times the program's length (a tensor's commented pattern is
    hundreds of instructions), where the set holds only what was reached."""
    ops, a1, a2 = prog
    n, width = len(data), len(ops)
    seen: set[int] = set()
    stack = [pos * width]
    while stack:
        p, pc = divmod(stack.pop(), width)
        while True:
            key = p * width + pc
            if key in seen:
                break
            seen.add(key)
            op = ops[pc]
            if op == _CHAR:
                if p < n and a1[pc][data[p]]:
                    pc += 1
                    p += 1
                    continue
                break
            if op == _SPLIT:
                stack.append(p * width + a2[pc])
                pc = a1[pc]
            elif op == _JUMP:
                pc = a1[pc]
            elif op == _NOT_NEXT:
                if p < n and a1[pc][data[p]]:
                    break
                pc += 1
            else:
                return p
    return None


# ------------------------------------------------------------------------- the switch
#: Whether foamlib's reads in this context are the linear ones: `case.foam_linear` (`--checks
#: next`, 0.8.0, GATE-13), set by `linear` where the mode is known (`foamguard.guarded`). Off,
#: every replacement hands its question to foamlib's own pattern or does what foamlib's own
#: function does, frame for frame: foamlib answers and takes the time it took in 0.7.0. None,
#: outside every `linear` (a reader no verdict path wraps, a fresh thread): what the default
#: mode gives, `_checks.FOAM_LINEAR not in _checks.NEXT`, which is `checks.enabled(FOAM_LINEAR)`
#: written out where it is asked so that it adds no frame at a leaf. So the promotion (T-GATE-
#: DEFAULT, GATE-17) turns the linear reader on for every read in the process.
_ON: ContextVar[bool | None] = ContextVar("courant_foam_linear", default=None)
#: `courant.verify.checks`, bound at `install`: `NEXT` read where it is asked, as `enabled` reads
#: it (a test may replace the dictionary).
_checks = None


#: (foamlib's module, its own `_parse_token`, `openfoam_words` on it, the function that asks the
#: switch), bound at `install`, or None before it; and how many `linear(False)` and
#: `linear(True)` are open, in every thread.
_TOKENS: tuple | None = None
_open = {False: 0, True: 0}
_SWAP = threading.Lock()


def _set_token(on: bool, delta: int) -> None:
    """Open (+1) or close (-1) a `linear(on)`, and put in `fp._parse_token` the one function its
    mode reads a word with: foamlib's own while a `linear(False)` is open anywhere in the
    process, else `openfoam_words` while a `linear(True)` is, else the function that asks the
    switch (`_token_parser`). Each of the first two is one frame, as foamlib's is: a function
    that asks the switch at that leaf adds a frame, so a read under `linear` would meet Python's
    recursion limit a frame before foamlib does
    (`test_nesting_meets_the_recursion_limit_where_1_7_10_meets_it`). The cost: a read under
    `linear(True)` while a `linear(False)` is open, in another thread or nested in it, reads a
    word as foamlib 1.7.10 does (a dictionary with such a word left unread,
    `case.unreadable_dict`), never otherwise."""
    with _SWAP:
        _open[on] += delta
        if _TOKENS is not None:
            fp, original, words, asks = _TOKENS
            fp._parse_token = original if _open[False] else words if _open[True] else asks


@contextmanager
def linear(on: bool) -> Iterator[None]:
    """foamlib's reads within are the linear ones when `on` (`case.foam_linear`)."""
    on = bool(on)
    token = _ON.set(on)
    _set_token(on, +1)
    try:
        yield
    finally:
        _set_token(on, -1)
        _ON.reset(token)


def active() -> bool:
    """Whether foamlib's reads here are the linear ones."""
    on = _ON.get()
    if on is None:
        return _checks is not None and _checks.FOAM_LINEAR not in _checks.NEXT
    return on


# ------------------------------------------------------------- what the scans have learned
_local = threading.local()
_CLASS_RUN = re.compile(rb"[\s()" + _F + rb"]++")
_BLOCK_RE = re.compile(_BLOCK)


class _Scans:
    """(A thread keeps the last file's buffer and what was learned of it until it parses another:
    one file per thread, released then.) What the ambiguity scans learned of one `contents`, by position: each run of spaces,
    number characters and parentheses (`starts`, `ends`, sorted), where `_NO_LINE_COMMENT`
    stops from a position (`stops`), and the rows and faces answers. So a file of many short
    lists in one long run (`((0)) ((0)) ...`) is scanned once, not once per list (the review of
    235dc2d4, B1). Kept for the last `contents` this thread scanned, by identity: foamlib parses
    a file's bytes as it read them and never parses them again once changed (`ParsedFile` reads
    once; Courant writes nothing)."""

    __slots__ = ("data", "ends", "faces", "rows", "starts", "stops")

    def __init__(self, data) -> None:
        self.data = data
        self.starts: list[int] = []
        self.ends: list[int] = []
        self.stops: dict[int, int] = {}
        self.rows: dict[int, bool] = {}
        self.faces: dict[int, bool] = {}


def _scans(data) -> _Scans:
    s = getattr(_local, "scans", None)
    if s is None or s.data is not data:
        s = _local.scans = _Scans(data)
    return s


def _run_end(scans: _Scans, q: int) -> int:
    """Where the run of `_CLASS_RUN` bytes from `q` ends (`q` when none starts there)."""
    i = bisect.bisect_right(scans.starts, q) - 1
    if i >= 0 and q < scans.ends[i]:
        return scans.ends[i]
    m = _CLASS_RUN.match(scans.data, q)
    if m is None:
        return q
    scans.starts.insert(i + 1, q)
    scans.ends.insert(i + 1, m.end())
    return m.end()


def no_line_comment_stop(data, pos: int) -> int:
    """`_NO_LINE_COMMENT.match(data, pos).end()`, from what was learned of `data`: a run, then a
    block comment, then a run, until neither starts. Each position on the way is remembered."""
    scans = _scans(data)
    path, q = [], pos
    while True:
        stop = scans.stops.get(q)
        if stop is not None:
            break
        path.append(q)
        end = _run_end(scans, q)
        if end > q:
            q = end
            continue
        m = _BLOCK_RE.match(data, q)
        if m is None:
            stop = q
            break
        q = m.end()
    for p in path:
        scans.stops[p] = stop
    return stop


#: What a `//` comment's line must not hold for a commented pattern's possessive match to be
#: `re`'s (`_plain_comments`).
_NOT_PLAIN = (b"(", b")", b"/*", b"\\")


def _plain_comments(data, start: int, end: int) -> bool:
    """Whether no `//` in `data[start:end]` begins a line holding a `(`, a `)`, a `/*` or a
    backslash before its newline (or `end`). Then a commented pattern's possessive match, ending
    at `end`, is `re`'s, so the machine is not needed (the review of the default switch, 28 Nov
    2026: a valid field with one comment in its list ran it over the whole list, 2.2 GB for a
    million numbers).

    Why. Every way the original reads the span ends at a `)` consumed by its last `\\)`, and only
    where it ends matters: foamlib reads the span's bytes, not the groups. Outside the lines that
    `//` begins, every way reads alike: a `/` begins a comment and nothing else, a block comment
    ends at its first `*/`, a `(` or a `)` is a row's, a face's or the list's, each where the
    possessive match put it. Inside such a line a way may end the comment early and read its
    bytes as numbers, spaces or another `//`, but with no `(`, `)`, `/*` or line continuation
    there it can open nothing, close nothing and leave the line only at its newline, so it ends
    at the same `)` or not at all. The possessive match is one of these ways, so `re`'s first
    match ends where it ends. Where a line holds one of the four, `first_match` answers (B1: a
    `)` in a comment, `// last cell (outlet)`)."""
    i = data.find(b"//", start, end)
    while i != -1:
        stop = data.find(b"\n", i, end)
        if stop == -1:
            stop = end
        for b in _NOT_PLAIN:
            if data.find(b, i + 2, stop) != -1:
                return False
        i = data.find(b"//", stop, end)
    return True


class _Exact:
    """A foamlib pattern's `match`. Off (`linear`), foamlib's own pattern answers. On, the answer
    is `re`'s, found in linear time:

    - Where no `//` comment is involved, every match the original can make from a position ends
      at the same byte: `scalar` (`(?:\\s*F+)*\\s*\\)`) at the first `)` after a run of spaces and
      number characters; `rows` and `faces`, and the commented patterns without a `//`, at the
      `)` the parentheses fix, since a row or a face closes at its own `)` and a block comment at
      its first `*/`. So a possessive match, which is one of them, is `re`'s, and where the
      possessive pattern fails the original fails too unless a number may be split to make a
      row or a face (`rows`, `faces`: `_ROWS_ANY`, `_FACES_ANY`).
    - A `//` comment can end anywhere before its newline, so with one the original may match
      where the possessive pattern does not, or match elsewhere where it does (`re` takes a
      number inside the comment for one more item and ends the comment at a `)` in it: the
      review of 235dc2d4, B1). Then `first_match` answers: when the possessive match holds a
      `//` whose line is not plain (`_plain_comments`), or when it failed and a `//` is
      reachable (`no_line_comment_stop`)."""

    def __init__(self, original: re.Pattern, family: str) -> None:
        self.original = original
        self.pattern = original.pattern
        self.flags = original.flags
        self.family = family
        self._fast = re.compile(possessive(original.pattern), original.flags)
        self._program = program(original)

    def ambiguous(self, data, pos: int) -> bool:
        """Whether the original may match where its possessive version did not."""
        if self.family == "scalar":
            return False
        if self.family == "comments":
            stop = no_line_comment_stop(data, pos)
            return data[stop:stop + 2] == b"//"
        scans = _scans(data)
        known = scans.rows if self.family == "rows" else scans.faces
        found = known.get(pos)
        if found is None:
            anything = _ROWS_ANY if self.family == "rows" else _FACES_ANY
            found = known[pos] = anything.match(data, pos) is not None
        return found

    def match(self, data, pos: int = 0):
        on = _ON.get()
        if on is None:                                  # `active()`, without its frame
            on = _checks.FOAM_LINEAR not in _checks.NEXT
        if not on:
            return self.original.match(data, pos)
        m = self._fast.match(data, pos)
        if m is not None:
            if self.family != "comments" or _plain_comments(data, pos, m.end()):
                return m
        elif not self.ambiguous(data, pos):
            return None
        end = first_match(self._program, data, pos)
        return None if end is None else _SPAN.match(data, pos, end)


# ------------------------------------------------------------------------- OpenFOAM's words
#: The printable ASCII bytes OpenFOAM v2406 keeps in a word: `Foam::word::valid`
#: (src/OpenFOAM/primitives/strings/word/wordI.H:59-71) refuses white space, `"`, `'`, `/`,
#: `;`, `{` and `}`, and admits every other byte. `ISstream::read(word&)`
#: (src/OpenFOAM/db/IOstreams/Sstreams/ISstream.C:829-870) reads a word byte by byte while
#: `word::valid` holds, counting `(` and `)`: a `)` with none open ends it.
_OPENFOAM_WORD = frozenset(c for c in range(0x21, 0x7F) if c not in b"\"'/;{}")
#: The bytes a word may begin with: those `ISstream::read(token&)`
#: (ISstream.C:542-827) hands to its `default:` case (ISstream.C:798-822, a word), that is every
#: byte of `_OPENFOAM_WORD` but punctuation (ISstream.C:577-594: `; ( ) [ ] { } : , = + * /`),
#: the start of a number (ISstream.C:712-715: `-`, `.`, a digit), a string (`"`, ISstream.C:597),
#: a directive (`#`, ISstream.C:615) and a variable (`$`, ISstream.C:676).
_OPENFOAM_WORD_START = _OPENFOAM_WORD - frozenset(b";()[]{}:,=+*/-.0123456789\"#$")
#: The bytes OpenFOAM keeps inside a word that Courant does not add to foamlib's: `(` and `)`,
#: whose nesting foamlib counts as OpenFOAM does, and `[` and `]`, which foamlib reads as a
#: dimension set's brackets (OpenFOAM reads a dimension set with its own tokeniser,
#: `dimensionSet::tokeniser`). A word holding a `[` or `]` outside parentheses stays unread
#: (`case.unreadable_dict`), never read otherwise than the solver read it.
_NOT_ADDED = frozenset(b"()[]")
#: sha256 of foamlib 1.7.10's word tables (`_IS_TOKEN_START`, then `_IS_TOKEN_CONTINUATION`, one
#: byte per entry), checked at `install`: the bytes added below are found from these tables at
#: run time, so another table is refused, not guessed at.
TOKEN_DIGEST = "ae5b379c0c6b08e70a8320288ab3e5a252318271960229fcbe20a8a12a5488d4"


def token_digest(fp) -> str:
    """sha256 of foamlib's word tables, as `TOKEN_DIGEST` is."""
    import hashlib

    return hashlib.sha256(bytes(fp._IS_TOKEN_START) + bytes(fp._IS_TOKEN_CONTINUATION)).hexdigest()


def added_bytes(fp) -> tuple[frozenset[int], frozenset[int]]:
    """The bytes OpenFOAM reads in a word and foamlib does not, from foamlib's own tables: (may
    begin a word, may continue one). On 1.7.10, `! % & < > ? @ \\ ^ | ~` and the backquote, and
    `, ? @ \\ ~` and the backquote. The bytes foamlib reads in a word and OpenFOAM does not (`/`,
    and `#`, `$`, `.` and `/` first) stay foamlib's."""
    start = frozenset(c for c in _OPENFOAM_WORD_START if not fp._IS_TOKEN_START[c])
    more = frozenset(c for c in _OPENFOAM_WORD - _NOT_ADDED if not fp._IS_TOKEN_CONTINUATION[c])
    return start, more


#: The global names foamlib 1.7.10's `_parse_token` reads (its code's `co_names`), checked at
#: `install`: `openfoam_words` changes two of them, the word tables, and nothing else.
TOKEN_NAMES = ("IndexError", "ParseError", "_IS_TOKEN_START", "decode", "ord", "contextlib",
               "suppress", "_IS_TOKEN_CONTINUATION", "UnicodeDecodeError", "find", "len")


def openfoam_words(fp, original):
    """`original` (foamlib's `_parse_token`) reading a word as OpenFOAM v2406 reads one
    (`_OPENFOAM_WORD`, `_OPENFOAM_WORD_START`), unconditionally: foamlib's own function, its
    code object unchanged, run over word tables that also hold the bytes `added_bytes` finds
    (may begin a word: foamlib's and OpenFOAM's added starts; may continue one: foamlib's and
    OpenFOAM's added continuations). No foamlib code is restated, and the function is one frame,
    as foamlib's is, so it meets Python's recursion limit where foamlib's does.

    So nothing foamlib reads is read differently but a word, and only where OpenFOAM's is
    longer: a word that begins with an added byte (`@@zeroGrad`) or meets one (`d@@dt2`). A
    string, a `#{...#}` block and an error are foamlib's (an error at its position, with its
    expectation, on the file's own bytes), and an input that holds no added byte outside a
    string, a comment, a `#{...#}` block or parentheses is read exactly as foamlib 1.7.10 reads
    it (`tests/unit/test_foamlinear_differential.py`)."""
    import types

    start, more = added_bytes(fp)
    starts = [bool(v) or c in start for c, v in enumerate(fp._IS_TOKEN_START)]
    continues = [bool(v) or c in more for c, v in enumerate(fp._IS_TOKEN_CONTINUATION)]
    space = dict(original.__globals__)
    space["_IS_TOKEN_START"], space["_IS_TOKEN_CONTINUATION"] = starts, continues
    words = types.FunctionType(original.__code__, space, original.__name__,
                               original.__defaults__, original.__closure__)
    words.__qualname__ = original.__qualname__
    words.__kwdefaults__ = original.__kwdefaults__
    return words


def _token_parser(fp):
    """(foamlib's `_parse_token`, `openfoam_words` on it, the function that asks the switch). The
    last stands for `fp._parse_token` outside every `linear` (`_set_token`): off, foamlib's own;
    on, a word is read as OpenFOAM v2406 reads one (T-GATE-DEFAULT, round 2: the v2406 pisoFoam
    RAS cavity's `system/controlDict` sets `result d@@dt2;` and `result @@zeroGrad;`, which the
    solver reads and foamlib 1.7.10 refuses). Inside a `linear`, the mode's own function stands
    there, with no frame of Courant's at that leaf."""
    original = fp._parse_token
    words = openfoam_words(fp, original)

    def _parse_token(contents, pos):
        on = _ON.get()
        if on is None:                                  # `active()`, without its frame
            on = _checks.FOAM_LINEAR not in _checks.NEXT
        return (words if on else original)(contents, pos)

    return original, words, _parse_token


# ------------------------------------------------------------------------ the general parser
class _Scope:
    """What one outermost `_parse_data_entry` call learned of one `contents`: each data entry's
    value, by position. Dropped when that call returns, so no two calls share a value object
    (only a failed attempt and the reading that keeps it, as in foamlib)."""

    __slots__ = ("contents", "entries")

    def __init__(self, contents) -> None:
        self.contents = contents
        self.entries: dict[int, object] = {}


class _Positions:
    """What the general parser learned of one `contents` that is only positions: where a data
    entry fails, and why (`ParseError`'s position and expectation), and where a run of data
    entries stops. Kept for the last `contents` this thread parsed, by identity, as `_Scans` is,
    so a file's passes (its statements, then its standalone data) share it."""

    __slots__ = ("contents", "failed", "runs")

    def __init__(self, contents) -> None:
        self.contents = contents
        self.failed: dict[int, tuple[int, str]] = {}
        self.runs: dict[int, int] = {}


def _positions(contents) -> _Positions:
    s = getattr(_local, "positions", None)
    if s is None or s.contents is not contents:
        s = _local.positions = _Positions(contents)
    return s


#: What a data entry may be, tried in this order, each looked up on foamlib's module when it is
#: tried (SPEC.md R2). When none reads, the entry is a token.
_ENTRY_PARSERS = ("_parse_field", "_parse_list", "_parse_dimensioned", "_parse_dimensions",
                  "_parse_number", "_parse_switch")


def _entry_parser(fp):
    """The function that stands for `fp._parse_data_entry` (SPEC.md R2, TRD VER-23).

    Off, it is the six-way try as 1.7.10 does it: same calls, same order, same answers. On, the
    same answers, remembered by position: a failure for the file (`_Positions.failed`), a value
    for one outermost call (`_Scope`). One function, one frame per call, on and off: it tries the
    six itself, so deep nesting meets Python's recursion limit where foamlib meets it.

    Warnings. Under `linear` an entry is parsed once per position in an outermost call, so a
    warning foamlib gives while parsing it (a repeated dictionary key) is given once, where
    1.7.10 gives it once per re-parse. The count can also rise: `_parse_keyword_entry`'s early
    `;` check reads a keyword's data once before `_parse_data` builds it, and at the top level
    each of those reads is its own outermost call, so a repeated key in a keyword's list warns
    twice where 1.7.10 warns once (`x ( { a 1; a 2; } { a 1; a 2; } b );`). No verdict reads
    them: `courant/case/_foam_reader.py` (line 248) ignores foamlib's warnings."""
    error = fp.ParseError

    def _parse_data_entry(contents, pos):
        on = _ON.get()
        if on is None:                                  # `active()`, without its frame
            on = _checks.FOAM_LINEAR not in _checks.NEXT
        if not on:
            for name in _ENTRY_PARSERS:
                try:
                    return getattr(fp, name)(contents, pos)
                except error:
                    pass
            return fp._parse_token(contents, pos)

        positions = _positions(contents)
        failed = positions.failed.get(pos)
        if failed is not None:
            # A fresh error: the same `.pos`, `._expected` and `str` as the one remembered, but
            # not its chain. 1.7.10's arose with its context suppressed (`__suppress_context__`
            # True, `__context__` an IndexError at the end of the input); this one has whatever
            # its caller is handling as `__context__`. Seen only by walking `__context__`:
            # `parse` raises its own error `from None`. The context is not faked.
            raise error(contents, failed[0], expected=failed[1])
        scope = getattr(_local, "scope", None)
        outermost = scope is None or scope.contents is not contents
        if outermost:
            before = scope
            scope = _local.scope = _Scope(contents)
        elif pos in scope.entries:
            return scope.entries[pos]
        try:
            for name in _ENTRY_PARSERS:
                try:
                    found = getattr(fp, name)(contents, pos)
                except error:
                    continue
                break
            else:
                try:
                    found = fp._parse_token(contents, pos)
                except error as e:
                    positions.failed[pos] = (e.pos, e._expected)
                    raise
            scope.entries[pos] = found
            return found
        finally:
            if outermost:
                _local.scope = before

    return _parse_data_entry


def _run_end_of_data(fp, contents, pos: int) -> int:
    """Where `fp._parse_data(contents, pos)` stops, or what it raises, without building its value
    (SPEC.md R3). Reads entry after entry with the installed `_parse_data_entry`, skipping
    between them, until one fails; the stop is the position after that last skip. Each entry
    start passed is remembered with the stop (`_Positions.runs`), and a start already known ends
    the walk at once. Asked only when `linear` is on."""
    runs = _positions(contents).runs
    stop = runs.get(pos)
    if stop is not None:
        return stop
    _, q = fp._parse_data_entry(contents, pos)          # the first entry's error is the run's
    passed = [pos]
    while True:
        q = fp._skip(contents, q)
        stop = runs.get(q)
        if stop is not None:
            break
        try:
            _, after = fp._parse_data_entry(contents, q)
        except fp.ParseError:
            stop = q
            break
        passed.append(q)
        q = after
    for start in passed:
        runs[start] = stop
    return stop


def _keyword_entry_parser(fp):
    """The function that stands for `fp._parse_keyword_entry` (SPEC.md R4, TRD VER-23).

    A keyword, then a dictionary, or data and `;`. Off, as 1.7.10 does it. On, before the data is
    built, `_run_end_of_data` says where it would stop and the `;` is looked for there: a list
    item tried as a keyword entry fails on its missing `;` with foamlib's own error, without
    reading the rest of the list into a value first. One frame per call."""
    error = fp.ParseError

    def _parse_keyword_entry(contents, pos):
        keyword, pos = fp._parse_data_entry(contents, pos)
        pos = fp._skip(contents, pos)
        try:
            value, pos = fp._parse_dictionary(contents, pos)
        except error:
            on = _ON.get()
            if on is None:                              # `active()`, without its frame
                on = _checks.FOAM_LINEAR not in _checks.NEXT
            if on:
                fp._expect(contents, fp._skip(contents, _run_end_of_data(fp, contents, pos)),
                           b";")
            value, pos = fp._parse_data(contents, pos)
            pos = fp._expect(contents, fp._skip(contents, pos), b";")
        return (keyword, value), pos

    return _parse_keyword_entry


def pattern_digest(fp) -> str:
    """sha256 of the replaced patterns' strings, in `_PATTERNS` order."""
    import hashlib

    h = hashlib.sha256()
    for owner, attr, _ in _PATTERNS:
        h.update(_pattern(fp, owner, attr).pattern + b"\0")
    return h.hexdigest()


#: `pattern_digest` of foamlib 1.7.10.
PATTERN_DIGEST = "727dc544fc561fa125b3cd85591753412710ad32eedbce4003e12e2b47f0b369"


def _pattern(fp, owner, attr):
    return getattr(getattr(fp, owner), attr) if owner else getattr(fp, attr)


_LOCK = threading.Lock()
#: The replacements could not be built on this `re` (`install`'s `try`): remembered, so each
#: reader's `check_path` does not build the twelve programs again.
_GAVE_UP = False


def install() -> bool:
    """Put the replacements in foamlib, once; True when installed. Never raises: on a foamlib
    or a `re` these proofs are not of, nothing is replaced and `WHY_NOT` says why."""
    global INSTALLED, WHY_NOT, _GAVE_UP, _TOKENS, _checks
    with _LOCK:
        if INSTALLED:
            return True
        if _GAVE_UP:                                    # the build failed once: not again
            return False
        try:
            import foamlib
            from foamlib._files._parsing import _parser as fp

            if foamlib.__version__ != FOAMLIB:
                WHY_NOT = f"foamlib {foamlib.__version__}, not {FOAMLIB}"
                return False
            digest = pattern_digest(fp)
            if digest != PATTERN_DIGEST:
                WHY_NOT = f"foamlib's patterns are not 1.7.10's (sha256 {digest})"
                return False
            digest = token_digest(fp)
            if digest != TOKEN_DIGEST:
                WHY_NOT = f"foamlib's word tables are not 1.7.10's (sha256 {digest})"
                return False
            if fp._parse_token.__code__.co_names != TOKEN_NAMES:
                WHY_NOT = "foamlib's _parse_token reads other names than 1.7.10's"
                return False
            exact = [(owner, attr, _Exact(_pattern(fp, owner, attr), family))
                     for owner, attr, family in _PATTERNS]
            entry, keyword, token = _entry_parser(fp), _keyword_entry_parser(fp), _token_parser(fp)
            from courant.verify import checks
        except Exception as e:                      # noqa: BLE001 - not installed, said why
            WHY_NOT = f"not installed: {type(e).__name__}: {e}"
            _GAVE_UP = True
            return False
        _checks = checks                            # before any replacement can ask it
        for owner, attr, replacement in exact:
            setattr(getattr(fp, owner) if owner else fp, attr, replacement)
        fp._parse_data_entry = entry
        fp._parse_keyword_entry = keyword
        with _SWAP:
            _TOKENS = (fp, *token)
            original, words, asks = token
            fp._parse_token = original if _open[False] else words if _open[True] else asks
        INSTALLED, WHY_NOT = True, None
        return True


__all__ = ["FOAMLIB", "INSTALLED", "PATTERN_DIGEST", "TOKEN_DIGEST", "TOKEN_NAMES", "WHY_NOT",
           "active", "added_bytes", "first_match", "install", "linear", "no_line_comment_stop",
           "openfoam_words", "pattern_digest", "possessive", "program", "token_digest"]
