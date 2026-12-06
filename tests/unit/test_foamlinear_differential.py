"""foamlib with `courant.case.foamlinear` installed, against foamlib 1.7.10 as it ships (TRD VER-23,
H-LICENSE; research/notes/foamlinear-cleanroom/SPEC.md).

Four modes, each in its own child: **pristine** (foamlib alone, Courant never imported),
**words** (foamlib alone but its `_parse_token`, which reads OpenFOAM v2406's words:
`foamlinear.openfoam_words`, nothing installed), **off** (installed, `linear` off) and **on**
(installed, `linear` on). Each child reads the same
seeded, generated OpenFOAM snippets (lists, nested lists, dictionaries, keyword entries with and
without `;`, numbers with `inf` and `nan`, comments, mutations and cuts), each as `bytes` and as
`bytearray`, calling `_parse_keyword_entry`, `_parse_data` and `_parse_data_entry` at 0, 2 and
len//2, then the public `parse_located`, on one object per input in that order. Per call: the
result's repr, or the exception's type, `.pos`, `._expected`, `str` and `__context__` chain
(each link's type and `__suppress_context__`); and the warnings given under
`simplefilter("always")`.

- pristine and off agree exactly, warnings and chains included.
- words and on agree in every result and every exception's type, position, expectation and
  text. Two differences are allowed, and asserted to be the only ones (the module docstring of
  `foamlinear`): the number of warnings (under `linear` an entry is parsed once per outermost
  call, so a duplicate key warns as often as it is parsed), and the `__context__` chain of a
  failure re-raised from memory (a fresh `ParseError`, raised in its caller's handler).
- words and pristine agree exactly on every input that holds none of the bytes OpenFOAM's words
  add (`foamlinear.added_bytes`), and on every input pristine reads whole (`parse_located`).
  So `linear` is held to 1.7.10 as before, and changes a word only (T-GATE-DEFAULT round 2,
  1 Dec 2026: `result d@@dt2;`); the generator writes such words and bytes.

**The nesting sweep.** Closed (`x ((...));`) and unclosed (`x ((... 1`) lists, 1 to 30 deep, each
under several `sys.setrecursionlimit(k)` set in the child. pristine and off give the same outcome
(a value, an error, or `RecursionError`). on is asserted only where pristine finishes. 1.7.10
takes time exponential in the depth of a list it reads in full, so a mode stops a limit's depths
once one takes longer than `BUDGET` (past about 16 deep), and only depths both pristine and off
ran are compared. At the edge of a limit, on finishes where pristine gives `RecursionError` on
some unclosed lists (first run, 19 Nov 2026: limit 50, 12 deep): the linear path stops the cut
list one frame earlier (PROVENANCE.md, implementer's statement). Those are recorded, not
asserted. On closed lists on met `RecursionError` at the same depth as pristine at every limit
where pristine reached it.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SEED = 20261119
BUDGET = 0.5                       # seconds one nesting case may take before deeper ones stop

CHILD = textwrap.dedent(r'''
    import contextlib, json, sys, time, warnings

    mode = sys.argv[1]
    job = json.loads(sys.stdin.read())
    from foamlib._files._parsing import _parser as fp

    if mode == "pristine":
        assert "courant" not in sys.modules
        assert fp._parse_data_entry.__module__.startswith("foamlib")
        linear = contextlib.nullcontext
    elif mode == "words":
        from courant.case import foamlinear
        assert foamlinear.__file__.startswith(job["root"]), foamlinear.__file__
        assert fp._parse_data_entry.__module__.startswith("foamlib")    # nothing installed
        fp._parse_token = foamlinear.openfoam_words(fp, fp._parse_token)
        linear = contextlib.nullcontext
    else:
        from courant.case import foamlinear
        assert foamlinear.__file__.startswith(job["root"]), foamlinear.__file__
        assert foamlinear.install(), foamlinear.WHY_NOT
        linear = lambda: foamlinear.linear(mode == "on")

    def chain(e):
        out = []
        while e is not None and len(out) < 8:
            out.append([type(e).__name__, bool(e.__suppress_context__),
                        type(e.__cause__).__name__ if e.__cause__ is not None else None])
            e = e.__context__
        return out

    def call(f, *args):
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            try:
                rec = {"ok": repr(f(*args))}
            except Exception as e:                       # RecursionError included
                rec = {"exc": type(e).__name__, "pos": getattr(e, "pos", None),
                       "expected": getattr(e, "_expected", None), "str": str(e),
                       "chain": chain(e)}
        rec["warnings"] = len(w)
        return rec

    out = {"calls": [], "sweep": {}}
    for text in job["cases"]:
        data = bytes.fromhex(text)
        for kind in (bytes, bytearray):
            contents = kind(data)
            row = []
            with linear():
                for name in ("_parse_keyword_entry", "_parse_data", "_parse_data_entry"):
                    for pos in (0, 2, len(data) // 2):
                        row.append(call(getattr(fp, name), contents, pos))
                row.append(call(fp.parse_located, contents))
            out["calls"].append(row)

    def at_limit(k, text):
        old = sys.getrecursionlimit()
        sys.setrecursionlimit(k)
        try:
            return call(fp.parse_located, bytearray(text.encode()))
        finally:
            sys.setrecursionlimit(old)

    for k in job["limits"]:
        for kind in ("closed", "unclosed"):
            stopped = False
            for d in job["depths"]:
                key = f"{k}:{kind}:{d}"
                if stopped:
                    out["sweep"][key] = None
                    continue
                text = "x " + "(" * d + (")" * d + ";\n" if kind == "closed" else " 1")
                t = time.perf_counter()
                with linear():
                    out["sweep"][key] = at_limit(k, text)
                stopped = mode != "on" and time.perf_counter() - t > job["budget"]
    sys.stdout.write(json.dumps(out))
''')


# --------------------------------------------------------------------------- the generator
NUMBERS = ["0", "1", "-1", "+2", "3.5", "-0.25", "1e-5", "2.5E+3", "-7e2", "1.", ".5", "inf",
           "-inf", "Inf", "infinity", "-Infinity", "nan", "NaN", "-nan", "1e", "--1", "1.2.3"]
WORDS = ["a", "x", "nu", "uniform", "nonuniform", "on", "off", "true", "false", "yes", "none",
         "$var", "#include", '"file"', "List<scalar>", "List<vector>", "fixedValue", "U", "p",
         "inlet", "type", "value", "div(phi,U)", "Gauss linear",
         # OpenFOAM's words foamlib 1.7.10 refuses (`foamlinear.openfoam_words`): v2406's
         # pisoFoam RAS cavity's two, and one of each other added byte
         "d@@dt2", "@@zeroGrad", "a,b", "~t", "!n", "q?", "<x>", "s\\t", "`b`", "%p", "f(a@ b)"]
COMMENTS = ["// c\n", "// 1 2 )\n", "/* c */", "/* 1 ( */", "//\n"]
SPACE = [" ", " ", " ", "\n", "\t", "  "]


def _sp(r: random.Random) -> str:
    return r.choice(COMMENTS) if r.random() < 0.08 else r.choice(SPACE)


def _join(r: random.Random, items) -> str:
    out = ""
    for i, item in enumerate(items):
        out += (_sp(r) if i else (_sp(r) if r.random() < 0.5 else "")) + item
    return out + (_sp(r) if r.random() < 0.5 else "")


def _numbers(r: random.Random, n: int) -> list[str]:
    return [r.choice(NUMBERS) for _ in range(n)]


def _value(r: random.Random, depth: int) -> str:
    k = r.randrange(12 if depth < 3 else 4)
    if k == 0:
        return r.choice(NUMBERS)
    if k == 1:
        return r.choice(WORDS)
    if k == 2:
        return "(" + _join(r, _numbers(r, 3)) + ")"
    if k == 3:
        return "[" + _join(r, _numbers(r, r.choice((2, 5, 7)))) + "]"
    if k == 4:
        return "(" + _join(r, [_value(r, depth + 1) for _ in range(r.randrange(5))]) + ")"
    if k == 5:
        n = r.randrange(6)
        return f"{r.choice((n, n, n + 1))}(" + _join(r, _numbers(r, n)) + ")"
    if k == 6:
        return _dict(r, depth + 1)
    if k == 7:
        return "uniform " + r.choice((r.choice(NUMBERS), "(" + _join(r, _numbers(r, 3)) + ")"))
    if k == 8:
        rows = r.randrange(4)
        width = r.choice((1, 3, 6, 9))
        if width == 1:
            body = _join(r, _numbers(r, rows))
            kind = "scalar"
        else:
            body = _join(r, ["(" + _join(r, _numbers(r, width)) + ")" for _ in range(rows)])
            kind = {3: "vector", 6: "symmTensor", 9: "tensor"}[width]
        return f"nonuniform List<{kind}> {rows}(" + body + ")"
    if k == 9:
        dims = "[" + _join(r, _numbers(r, 7)) + "]"
        return r.choice(("nu ", "")) + dims + " " + r.choice(NUMBERS)
    if k == 10:
        faces = [f"{n}(" + _join(r, [str(r.randrange(9)) for _ in range(n)]) + ")"
                 for n in (r.choice((3, 4)) for _ in range(r.randrange(4)))]
        return f"{len(faces)}(" + _join(r, faces) + ")"
    return _join(r, [r.choice(WORDS), r.choice(NUMBERS)])


def _entry(r: random.Random, depth: int) -> str:
    key = r.choice(WORDS[:12] + ["a", "a", "x"])                  # repeats: duplicate keys
    value = _value(r, depth)
    if value.startswith("{"):
        return key + _sp(r) + value
    return key + _sp(r) + value + (";" if r.random() < 0.85 else "")


def _dict(r: random.Random, depth: int) -> str:
    entries = [_entry(r, depth) for _ in range(r.randrange(4))]
    if entries and r.random() < 0.5:                    # a repeated key: foamlib warns
        entries.insert(r.randrange(len(entries) + 1), r.choice(entries))
    return "{" + _join(r, entries) + "}"


def _snippet(r: random.Random) -> str:
    k = r.randrange(4)
    if k == 0:
        return _value(r, 0)
    if k == 1:
        return _join(r, [_value(r, 1) for _ in range(r.randrange(1, 4))])
    return _join(r, [_entry(r, 0) for _ in range(r.randrange(1, 5))])


def _mutate(r: random.Random, s: str) -> str:
    k = r.randrange(6)
    if not s or k <= 1:
        return s
    i = r.randrange(len(s) + 1)
    if k == 2:                                          # cut mid-write
        return s[:i]
    if k == 3:
        return s[:i] + s[i + 1:]
    if k == 4:
        return s[:i] + r.choice("(){};[]/ \n1e-@,") + s[i:]
    j = r.randrange(i, len(s) + 1)
    return s[:j] + s[i:j] + s[j:]


#: Each shows one of the two allowed differences: a nested repeated key warns fewer times under
#: `linear`, a repeated key in a keyword's list warns more (the early `;` check reads the list
#: once before `_parse_data` builds it), and `2` fails at its end, then from memory.
FIXED = [b"x ( ( { a 1; a 2; } ) );", b"x ( { a 1; a 2; } { a 1; a 2; } b );", b"2",
         b"x ( { a 1; a 2; } ) 1 2", b"inlet "]


def cases(n: int, seed: int = SEED) -> list[bytes]:
    r = random.Random(seed)
    out = list(FIXED)
    while len(out) < n:
        s = _mutate(r, _snippet(r))
        if len(s) <= 240:
            out.append(s.encode())
    return out


# ---------------------------------------------------------------------------- the children
def _run(mode: str, job: dict, timeout: float) -> dict:
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONNOUSERSITE": "1"}
    res = subprocess.run([sys.executable, "-c", CHILD, mode], input=json.dumps(job), cwd=ROOT,
                         env=env, capture_output=True, text=True, timeout=timeout, check=False)
    assert res.returncode == 0, res.stderr[-3000:]
    return json.loads(res.stdout)


def _all(job: dict, timeout: float) -> dict[str, dict]:
    return {mode: _run(mode, {**job, "root": str(ROOT)}, timeout)
            for mode in ("pristine", "words", "off", "on")}


EXACT = ("ok", "exc", "pos", "expected", "str")


def _added() -> frozenset[int]:
    from foamlib._files._parsing import _parser as fp

    from courant.case import foamlinear

    start, more = foamlinear.added_bytes(fp)
    return start | more


def _compare(runs: dict[str, dict], texts: list[bytes]) -> dict[str, int]:
    """Asserts the four modes agree as the module docstring says; the count of each allowed
    difference between words and on, and of the inputs OpenFOAM's words read otherwise."""
    pristine, words, off, on = (runs[m]["calls"] for m in ("pristine", "words", "off", "on"))
    assert len(pristine) == len(words) == len(off) == len(on) == 2 * len(texts)
    seen = {"calls": 0, "warnings": 0, "fewer warnings": 0, "more warnings": 0, "chain": 0,
            "holding": 0, "read otherwise": 0, "read whole otherwise": 0}
    added = _added()
    for i, (p_row, w_row, f_row, n_row) in enumerate(zip(pristine, words, off, on, strict=True)):
        text = texts[i // 2]
        holding = bool(added & set(text))
        seen["holding"] += holding
        if w_row != p_row:
            assert holding, f"OpenFOAM's words changed {text!r}, which holds none of their bytes"
            seen["read otherwise"] += 1
        # a file foamlib 1.7.10 reads whole is read the same with OpenFOAM's words
        if "ok" in p_row[9] and w_row[9] != p_row[9]:
            seen["read whole otherwise"] += 1
        for j, (p, f) in enumerate(zip(p_row, f_row, strict=True)):
            where = f"input {text!r} ({'bytes' if i % 2 == 0 else 'bytearray'}), call {j}"
            assert f == p, f"installed and off differs from foamlib 1.7.10 on {where}: {f} {p}"
        p_row = w_row                                   # on is held to 1.7.10 with OpenFOAM's words
        for j, (p, n) in enumerate(zip(p_row, n_row, strict=True)):
            where = f"input {text!r} ({'bytes' if i % 2 == 0 else 'bytearray'}), call {j}"
            seen["calls"] += 1
            for key in EXACT:
                assert n.get(key) == p.get(key), \
                    f"linear differs from 1.7.10 with OpenFOAM's words in {key} on {where}: {n} {p}"
            differs = {key for key in set(p) | set(n) if p.get(key) != n.get(key)}
            assert differs <= {"warnings", "chain"}, (where, differs)
            for key in differs:
                seen[key] += 1
            if "warnings" in differs:
                seen["fewer warnings" if n["warnings"] < p["warnings"] else "more warnings"] += 1
            if "chain" in differs:
                # a failure remembered: re-raised fresh, the same error in its caller's handler;
                # 1.7.10's own arose with its context (an IndexError at the end) suppressed
                assert p["exc"] == n["exc"] and p["chain"][0][0] == n["chain"][0][0]
                assert n["chain"][0][1] is False or j == 9, (where, p["chain"], n["chain"])
    return seen


def _compare_sweep(runs: dict[str, dict]) -> dict[str, list[str]]:
    pristine, off, on = (runs[m]["sweep"] for m in ("pristine", "off", "on"))
    both = [key for key in pristine if pristine[key] is not None and off[key] is not None]
    assert both, "no nesting case ran in both pristine and off"
    finished, edge = [], []
    for key in both:
        assert off[key] == pristine[key], f"nesting {key}: off {off[key]}, pristine {pristine[key]}"
        if pristine[key].get("exc") == "RecursionError":
            if on[key] != pristine[key]:
                edge.append(key)
            continue
        finished.append(key)
        assert {k: on[key].get(k) for k in EXACT} == {k: pristine[key].get(k) for k in EXACT}, \
            f"nesting {key}: linear {on[key]}, pristine {pristine[key]}"
    assert finished, "pristine finished no nesting case"
    for key, rec in on.items():                         # deeper than pristine ran: an answer
        assert rec is not None and rec.get("exc") != "TimeoutError", key
    return {"compared": both, "finished": finished, "edge": edge}


# ----------------------------------------------------------------------------------- tests
def test_generated_inputs_read_as_1_7_10_fast_subset():
    texts = cases(150)
    runs = _all({"cases": [t.hex() for t in texts], "limits": [60], "depths": list(range(1, 11)),
                 "budget": BUDGET}, timeout=300)
    seen = _compare(runs, texts)
    assert seen["calls"] == 150 * 2 * 10
    assert seen["fewer warnings"] and seen["more warnings"] and seen["chain"], seen
    assert seen["read otherwise"] and seen["read whole otherwise"] == 0, seen
    _compare_sweep(runs)


@pytest.mark.slow
def test_generated_inputs_read_as_1_7_10():
    texts = cases(3000, seed=SEED + 1)
    runs = _all({"cases": [t.hex() for t in texts], "limits": [], "depths": [],
                 "budget": BUDGET}, timeout=1800)
    seen = _compare(runs, texts)
    assert seen["calls"] == 3000 * 2 * 10
    assert seen["read otherwise"] and seen["read whole otherwise"] == 0, seen


@pytest.mark.slow
def test_nesting_meets_the_recursion_limit_where_1_7_10_meets_it():
    runs = _all({"cases": [], "limits": [40, 45, 50, 55, 60, 75, 100, 150],
                 "depths": list(range(1, 31)), "budget": BUDGET}, timeout=1800)
    _compare_sweep(runs)


def test_the_generator_is_deterministic_and_covers_what_it_says():
    a, b = cases(400), cases(400)
    assert a == b
    joined = b"\n".join(a)
    for needle in (b"inf", b"nan", b"{", b"(", b";", b"//", b"/*", b"nonuniform", b"["):
        assert needle in joined, needle
    assert any(not t.rstrip().endswith((b";", b"}", b")")) for t in a)    # cut or without `;`
