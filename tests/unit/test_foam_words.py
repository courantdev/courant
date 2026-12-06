"""A word is read as OpenFOAM v2406 reads one (T-GATE-DEFAULT round 2, TRD VER-23 and VER-27; read
what the solver read).

v2406's pisoFoam RAS cavity tutorial sets `result d@@dt2;` (its `ddt2` function object) and
`result @@zeroGrad;` (its `zeroGradient` one) in `system/controlDict`. OpenFOAM reads each as a
word: `word::valid` (src/OpenFOAM/primitives/strings/word/wordI.H:59-71) refuses only white
space, `"`, `'`, `/`, `;`, `{` and `}`, and `ISstream::read(token&)` hands `@` to its `default:`
case, a word (src/OpenFOAM/db/IOstreams/Sstreams/ISstream.C:798-822). foamlib 1.7.10 refuses
`@`, so under `case.unread_dict` (VER-5.21) 175 Courant-10K replays of that tutorial went from
accept to insufficient in zone 1 (the B4 record at 2d21be48). `courant.case.foamlinear` reads
such a word under `case.foam_linear` (`foamlinear.openfoam_words`); off (0.8.0's default) foamlib
reads as it ships.

The tables below are transcribed from the two OpenFOAM v2406 files, not from Courant's code.
"""

from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DUCT = ROOT / "tests" / "fixtures" / "real_openfoam" / "duct" / "converged"

#: `word::valid` (wordI.H:59-71) on printable ASCII: all but `"`, `'`, `/`, `;`, `{`, `}`.
WORD_VALID = set(range(0x21, 0x7F)) - set(b"\"'/;{}")
#: What `ISstream::read(token&)` reads as anything but a word (ISstream.C:577-597, 615, 676,
#: 712-715): punctuation, a number's start, a string, a directive, a variable.
NOT_A_WORD_FIRST = set(b";()[]{}:,=+*/") | set(b"-.0123456789") | set(b'"#$')

#: The two function objects of v2406's pisoFoam RAS cavity `system/controlDict`, as written there
#: (Courant-10K's replays of the tutorial; `fields` shortened).
FUNCTIONS = """
functions
{
    ddt21
    {
        type            ddt2;
        libs            ( fieldFunctionObjects );
        fields          ( U p );
        mag             false;
        result          d@@dt2;
        executeControl  timeStep;
        writeControl    runTime;
        writeInterval   1;
    }
    zeroGradient1
    {
        type            zeroGradient;
        libs            ( fieldFunctionObjects );
        fields          ( U "(epsilon|omega)" p );
        result          @@zeroGrad;
        executeControl  timeStep;
        writeControl    timeStep;
        writeInterval   25;
    }
}
"""


@pytest.fixture
def fp():
    from foamlib._files._parsing import _parser as fp

    from courant.case import foamlinear

    assert foamlinear.install(), foamlinear.WHY_NOT
    return fp


def _read(fp, text: bytes, on: bool):
    from courant.case import foamlinear

    with foamlinear.linear(on):
        return {k: v.data for k, v in fp.parse_located(bytearray(text)).items()}


def test_the_word_tables_are_openfoam_v2406s(fp):
    from courant.case import foamlinear

    assert foamlinear._OPENFOAM_WORD == WORD_VALID
    assert foamlinear._OPENFOAM_WORD_START == WORD_VALID - NOT_A_WORD_FIRST
    start, more = foamlinear.added_bytes(fp)
    assert bytes(sorted(start)) == b"!%&<>?@\\^`|~"
    assert bytes(sorted(more)) == b",?@\\`~"
    assert foamlinear.token_digest(fp) == foamlinear.TOKEN_DIGEST


def test_the_tutorials_function_objects_read_as_the_solver_read_them(fp):
    from foamlib._files._parsing.exceptions import FoamFileDecodeError

    text = FUNCTIONS.encode()
    got = _read(fp, text, True)
    assert got[("functions", "ddt21", "result")] == "d@@dt2"
    assert got[("functions", "zeroGradient1", "result")] == "@@zeroGrad"
    assert got[("functions", "zeroGradient1", "fields")] == ["U", '"(epsilon|omega)"', "p"]
    with pytest.raises(FoamFileDecodeError):                # off: foamlib 1.7.10 as it ships
        _read(fp, text, False)


@pytest.mark.parametrize(("text", "value"), [
    (b"x a@b;", "a@b"), (b"x !a;", "!a"), (b"x ~a?b\\c`;", "~a?b\\c`"), (b"x a,b;", "a,b"),
    (b"x 1@;", (1, "@")),                    # a number, then a word, as ISstream reads them
    (b'x "a@";', '"a@"'), (b"x f(a@ b);", "f(a@ b)"), (b"x #{ @ #};", "#{ @ #}"),
])
def test_a_word_holds_what_openfoam_lets_it_hold(fp, text, value):
    assert _read(fp, text, True)[("x",)] == value


@pytest.mark.parametrize("text", [b"x a[0];", b"x ,a;", b"x a@(b;", b"x 'a';"])
def test_what_openfoam_does_not_read_as_a_word_stays_unread(fp, text):
    """`[` and `]` stay foamlib's (a dimension set's brackets); `,` is OpenFOAM's punctuation
    first; an unclosed `(` fails as foamlib fails it; `'` is no word byte."""
    from foamlib._files._parsing.exceptions import FoamFileDecodeError

    with pytest.raises(FoamFileDecodeError):
        _read(fp, text, True)


def test_an_error_after_an_added_byte_is_said_on_the_files_own_bytes(fp):
    from foamlib._files._parsing.exceptions import FoamFileDecodeError

    with pytest.raises(FoamFileDecodeError) as e:
        _read(fp, b"x a@(b;", True)
    assert "a@(b" in str(e.value) and "aA(b" not in str(e.value)


def test_dimensions_and_numbers_read_as_before(fp):
    text = b"nu [0 2 -1 0 0 0 0] 1e-05;\nU uniform (1 0 0);\nn 12;\n"
    assert repr(_read(fp, text, True)) == repr(_read(fp, text, False))


def _duct(dst: Path, functions: str) -> Path:
    case = shutil.copytree(DUCT, dst)
    for lg in case.glob("log.*.gz"):
        (case / lg.name[:-3]).write_bytes(gzip.decompress(lg.read_bytes()))
        lg.unlink()
    cd = case / "system" / "controlDict"
    cd.write_text(cd.read_text() + functions)
    return case


def test_a_case_whose_controldict_holds_them_is_judged_as_without_them(tmp_path):
    """The committed rhoSimpleFoam duct with the tutorial's two function objects: under the 1.0.0
    default and `--checks next` the dictionary is read (no VER-5.21, nothing said unread), and
    the verdict is the one the same case gets with `@` spelt `x`."""
    from courant.verify import verify_path

    at = _duct(tmp_path / "at", FUNCTIONS)
    plain = _duct(tmp_path / "plain", FUNCTIONS.replace("@", "x"))
    for mode in ("default", "next"):
        doc = json.loads(verify_path(at, checks=mode).to_json())
        ref = json.loads(verify_path(plain, checks=mode).to_json())
        assert doc["rule"] != "VER-5.21", (mode, doc["not_assessed"])
        assert not any("controlDict" in s for s in doc["not_assessed"]), doc["not_assessed"]
        assert (doc["verdict"], doc["rule"]) == (ref["verdict"], ref["rule"]), mode


def test_on_other_word_tables_nothing_is_installed():
    """foamlib is pinned; on word tables the proofs are not of, nothing is replaced and foamlib
    reads as it ships (no word is read otherwise than it would be)."""
    code = textwrap.dedent("""
        from foamlib._files._parsing import _parser as fp
        fp._IS_TOKEN_START[ord("@")] = True
        from courant.case import foamlinear
        print(foamlinear.install())
        print(foamlinear.WHY_NOT)
        print(fp._parse_token.__module__)
    """)
    res = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                         timeout=120, check=False)
    assert res.returncode == 0, res.stderr[-2000:]
    installed, why, module = res.stdout.strip().splitlines()
    assert installed == "False"
    assert why.startswith("foamlib's word tables are not 1.7.10's")
    assert module.startswith("foamlib")


def test_each_mode_reads_a_word_with_one_function_of_one_frame(fp):
    """Inside `linear(on)` the mode's own word reader stands in `fp._parse_token`, not a function
    that asks the switch: such a function adds a frame at a leaf, so each mode met Python's
    recursion limit a frame (on: two) before foamlib 1.7.10 did (`x ((((...))));` 11 deep under a
    limit of 40, `test_nesting_meets_the_recursion_limit_where_1_7_10_meets_it`, review of
    ef14df25). Off it is foamlib's own function; on, foamlib's own code over OpenFOAM's word
    tables (`openfoam_words`); outside every `linear`, the function that asks the switch. Closing
    the last window, nested or not, puts it back; an off window open wins (foamlib's words)."""
    from courant.case import foamlinear

    asks = fp._parse_token
    assert asks.__module__ == "courant.case.foamlinear"
    with foamlinear.linear(False):
        original = fp._parse_token
        assert original.__globals__ is vars(fp)
        with foamlinear.linear(False):
            assert fp._parse_token is original
        assert fp._parse_token is original
        with pytest.raises(fp.FoamFileDecodeError):         # foamlib 1.7.10's answer
            fp.parse_located(bytearray(b"result d@@dt2;\n"))
        with foamlinear.linear(True):                       # nested on: foamlib's words still
            assert fp._parse_token is original
    assert fp._parse_token is asks
    with foamlinear.linear(True):
        words = fp._parse_token
        assert words.__code__ is original.__code__ and words.__globals__ is not vars(fp)
        assert _read(fp, b"result d@@dt2;\n", on=True) == {("result",): "d@@dt2"}
        with foamlinear.linear(False):
            assert fp._parse_token is original
        assert fp._parse_token is words
    assert fp._parse_token is asks
    assert foamlinear.TOKEN_NAMES == original.__code__.co_names
