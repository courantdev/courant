"""TRD VER-25, VER-26, VER-27 (G-UNIT-REFUSE, T-IN-REFUSE): an archive given as a path is refused
with exit 4 and one line, a `C:\\` path is named in its `/mnt/c` form, a collated decomposition is
`insufficient` (`collated_decomposition`, VER-5.20) and a case dictionary that exists and does not
parse is `insufficient` (`dictionary_unread`, VER-5.21), with no Python exception name in user
text. Each behind its own switch (`input.archive`, `case.collated`, `case.unread_dict`): under the
default nothing here moves a verdict, and each switch promoted alone acts alone.

Every case is built from committed real solver output: the demo case `courant demo` ships, the
corpus's `icoFoam_cavity__healthy` log, the real icoFoam cavity of
`tests/fixtures/real_openfoam/cavity_extreme_aspect_ratio` and the converged rhoSimpleFoam duct.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import tarfile
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from courant.verify import checks, policy, sentences, verify_path
from courant.verify.ingest import InputError, from_path

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "tests" / "fixtures" / "real_openfoam"
CAVITY = REAL / "cavity_extreme_aspect_ratio"
DUCT = REAL / "duct" / "converged"
CORPUS_LOG = ROOT / "certification" / "corpus" / "icoFoam_cavity__healthy.log.gz"

runner = CliRunner()

#: A Python exception class name, as user text must never carry one (VER-27).
EXCEPTION_NAME = re.compile(r"\b[A-Z][A-Za-z]*(?:Error|Exception)\b")
UNPACK = "unpack it and give the case directory"


def _cli(*args: str):
    from courant.cli.main import app

    return runner.invoke(app, list(args))


def _lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.strip()]


# ---------------------------------------------------------------- fixtures: real cases
def _unpacked(src: Path, dst: Path) -> Path:
    """A committed case, its gzipped solver log written out as the solver wrote it."""
    shutil.copytree(src, dst)
    for lg in dst.glob("log.*.gz"):
        (dst / lg.name[:-3]).write_bytes(gzip.decompress(lg.read_bytes()))
        lg.unlink()
    return dst


@pytest.fixture(scope="module")
def demo_tgz(tmp_path_factory) -> Path:
    """`tar czf` of the demo case `courant demo` unpacks."""
    from courant.data import extract_demo_case

    where = tmp_path_factory.mktemp("demo")
    case = extract_demo_case(where / "unpacked")
    out = where / "pitzDaily.tar.gz"
    with tarfile.open(out, "w:gz") as tar:
        tar.add(case, arcname=case.name)
    return out


@pytest.fixture(scope="module")
def demo_case(tmp_path_factory) -> Path:
    from courant.data import extract_demo_case

    return extract_demo_case(tmp_path_factory.mktemp("demo_case"))


def _tar(src: Path, out: Path, mode: str = "w") -> Path:
    with tarfile.open(out, mode) as tar:
        tar.add(src, arcname=src.name)
    return out


def _zip(src: Path, out: Path) -> Path:
    with zipfile.ZipFile(out, "w") as z:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                info = zipfile.ZipInfo(p.relative_to(src.parent).as_posix(), (1980, 1, 1, 0, 0, 0))
                z.writestr(info, p.read_bytes())
    return out


# ---------------------------------------------------------------- VER-25: archives
@pytest.mark.usefixtures("checks_as_080")
def test_tar_gz_of_a_case_is_refused(demo_tgz):
    """0.8.0 reads a `.tar.gz` of a case as a gzipped log and accepts it (the audit of 27 Nov
    2026). Under `input.archive` it is refused with exit 4 and one line naming what it is."""
    v = verify_path(demo_tgz)                           # the default: 0.8.0's reading, unchanged
    assert v.verdict == "accept"
    res = _cli("verify", str(demo_tgz), "--checks", "next")
    assert res.exit_code == 4, res.output
    lines = _lines(res.output)
    assert len(lines) == 1, lines
    assert "pitzDaily.tar.gz is a gzipped tar archive" in lines[0]
    assert UNPACK in lines[0]
    assert str(demo_tgz.parent) not in lines[0]         # named by its file name only


def test_tar_and_zip_refused(demo_case, tmp_path):
    """Recognised by their bytes, whatever their name: a plain tar (`ustar` at offset 257), a
    gzip member holding a tar header, a zip (`PK\\x03\\x04`)."""
    plain = _tar(demo_case, tmp_path / "case.tar")
    zipped = _zip(demo_case, tmp_path / "case.zip")
    disguised = _tar(demo_case, tmp_path / "run.log.gz", "w:gz")   # a tar.gz named as a log
    for path, what in ((plain, "a tar archive"), (zipped, "a zip archive"),
                       (disguised, "a gzipped tar archive")):
        with pytest.raises(InputError) as exc:
            from_path(path, checks="next")
        said = str(exc.value)
        assert said == f"{path.name} is {what}, not a case directory or a solver log: {UNPACK}"
        assert "\n" not in said
        res = _cli("verify", str(path), "--checks", "next")
        assert res.exit_code == 4 and _lines(res.output) == [f"courant verify: {said}"], \
            res.output
        # preflight, which has --checks
        res = _cli("preflight", str(path), "--checks", "next")
        assert res.exit_code == 4 and len(_lines(res.output)) == 1, res.output
        assert said in res.output


@pytest.mark.usefixtures("checks_as_080")
def test_archive_refused_by_precheck_and_gate_once_promoted(demo_case, tmp_path, monkeypatch):
    """`precheck` and `gate` take no `--checks`: they refuse an archive once `input.archive` is
    promoted (T-GATE-DEFAULT), and not before."""
    (tmp_path / "repo").mkdir()
    disguised = _tar(demo_case, tmp_path / "repo" / "run.log.gz", "w:gz")
    out = tmp_path / "pc.zip"
    before = _cli("precheck", str(disguised), "-o", str(out))
    assert "is a gzipped tar archive" not in before.output
    monkeypatch.delitem(checks.NEXT, checks.INPUT_ARCHIVE)
    out.unlink(missing_ok=True)
    res = _cli("precheck", str(disguised), "-o", str(out))
    assert res.exit_code == 4 and len(_lines(res.output)) == 1, res.output
    assert "run.log.gz is a gzipped tar archive" in res.output and UNPACK in res.output
    assert not out.exists()
    res = _cli("gate", "--root", str(disguised.parent), "--paths", "run.log.gz", "--timeout", "0")
    assert res.exit_code == 4, res.output
    assert "run.log.gz is a gzipped tar archive" in res.output


@pytest.mark.usefixtures("checks_as_080")
def test_real_log_gz_still_reads(monkeypatch):
    """A real gzipped solver log is a gzip member holding text, not a tar: it reads, and gives
    the verdict it gives without the switch."""
    on = json.loads(verify_path(CORPUS_LOG, ROOT / "certification" / "corpus" /
                                "icoFoam_cavity__healthy.case.json", checks="next").to_json())
    assert on["verdict"] == "accept"
    default = verify_path(CORPUS_LOG).to_json()
    monkeypatch.delitem(checks.NEXT, checks.INPUT_ARCHIVE)
    assert verify_path(CORPUS_LOG).to_json() == default


@pytest.mark.usefixtures("checks_as_080")
def test_windows_path_named(tmp_path, monkeypatch):
    """R-INST-3, PKG-15: a `C:\\...` (or `C:/...`) path gets one line naming its `/mnt/c/...` form;
    under the default the line is 0.8.0's."""
    monkeypatch.chdir(tmp_path)
    for given, wsl in ((r"C:\Users\me\cavity", "/mnt/c/Users/me/cavity"),
                       ("C:/Users/me/cavity", "/mnt/c/Users/me/cavity"),
                       (r"d:\runs\log.simpleFoam", "/mnt/d/runs/log.simpleFoam")):
        with pytest.raises(InputError) as exc:
            from_path(given, checks="next")
        assert wsl in str(exc.value) and "\n" not in str(exc.value)
        with pytest.raises(InputError) as exc:
            from_path(given)
        assert "/mnt/" not in str(exc.value)
        res = _cli("verify", given, "--checks", "next")
        assert res.exit_code == 4 and len(_lines(res.output)) == 1 and wsl in res.output, \
            res.output
        res = _cli("preflight", given, "--checks", "next")
        assert res.exit_code == 4 and wsl in res.output, res.output


# ---------------------------------------------------------------- VER-26: collated
def _cavity(dst: Path, log: Path | None = None) -> Path:
    case = _unpacked(CAVITY, dst)
    if log is not None:
        for lg in case.glob("log.*"):
            lg.unlink()
        (case / "log.icoFoam").write_text(log.read_text())
    return case


def _collated(case: Path, name: str = "processors2") -> Path:
    (case / name / "constant" / "polyMesh").mkdir(parents=True)
    return case


def _reason(doc: dict, code: str) -> dict:
    return next(r for r in doc["reasons"] if r["code"] == code)


@pytest.mark.usefixtures("checks_as_080")
def test_collated_decomposition_insufficient(tmp_path):
    """A case with `processors2/` (a collated decomposition holding its own `constant/polyMesh`)
    and no `processor<k>/`: on a provisional accept, `insufficient`, VER-5.20, naming the
    directory. The log is the committed `cavity_converged.log`."""
    case = _collated(_cavity(tmp_path / "cavity", REAL / "cavity_converged.log"))
    assert verify_path(case).verdict == "accept"              # the default: judged on the root
    doc = json.loads(verify_path(case, checks="next").to_json())
    assert (doc["verdict"], doc["rule"]) == ("insufficient", "VER-5.20")
    reason = _reason(doc, "insufficient.collated_decomposition")
    assert reason["value"] == "processors2/"
    assert any("processors2/" in s for s in doc["not_assessed"])
    res = _cli("verify", str(case), "--checks", "next")
    assert res.exit_code == 3, res.output


def test_collated_with_ranks_and_ranged_collated(tmp_path):
    """`processors4_0-1/` is collated too (`mesh._COLLATED`); rank directories beside a collated
    one are read, so VER-5.20 is not asked."""
    ranged = _collated(_cavity(tmp_path / "ranged"), "processors4_0-1")
    doc = json.loads(verify_path(ranged, checks="next").to_json())
    assert doc["rule"] == "VER-5.20"
    assert _reason(doc, "insufficient.collated_decomposition")["value"] == "processors4_0-1/"
    ranks = _collated(_cavity(tmp_path / "ranks"))
    (ranks / "processor0").mkdir()
    assert verify_path(ranks, checks="next").rule != "VER-5.20"


def test_a_reject_on_evidence_stands_beside_a_collated_decomposition(tmp_path):
    case = _collated(_cavity(tmp_path / "diverged", REAL / "cavity_cfl_diverged.log"))
    base = verify_path(case)
    assert base.verdict == "reject"
    v = verify_path(case, checks="next")
    assert v.verdict == "reject" and v.rule == base.rule


# ---------------------------------------------------------------- VER-27: unread dictionaries
def _cut(p: Path) -> None:
    p.write_bytes(p.read_bytes()[: len(p.read_bytes()) // 2])


def _broken_duct(dst: Path, rel: str, change=_cut) -> Path:
    case = _unpacked(DUCT, dst)
    change(case / rel)
    return case


def _user_text(case: Path) -> list[str]:
    """Every user-facing rendering of the verdict under `--checks next`: JSON, text, Markdown."""
    from courant.verify import render_json, render_markdown, render_text

    v = verify_path(case, checks="next")
    return [render_json(v), render_text(v), render_markdown(v)]


def _broken_is_insufficient(rel: str, tmp_path: Path) -> None:
    """A committed case with one dictionary cut mid-dictionary: under the default 0.8.0's accept
    and its "not assessed" line; under `case.unread_dict`, `insufficient`, VER-5.21, the file
    named, and no exception name in any rendering."""
    case = _broken_duct(tmp_path / "duct", rel)
    base = verify_path(case)
    assert base.verdict == "accept"
    assert any(rel in s and "FoamFileDecodeError" in s for s in base.not_assessed)  # 0.8.0's
    doc = json.loads(verify_path(case, checks="next").to_json())
    assert (doc["verdict"], doc["rule"]) == ("insufficient", "VER-5.21")
    assert _reason(doc, "insufficient.dictionary_unread")["value"] == f"{rel} (does not parse)"
    assert any(rel in s for s in doc["not_assessed"])
    for text in _user_text(case):
        assert not EXCEPTION_NAME.search(text), EXCEPTION_NAME.search(text)
    res = _cli("verify", str(case), "--checks", "next")
    assert res.exit_code == 3 and not EXCEPTION_NAME.search(res.output), res.output


@pytest.mark.usefixtures("checks_as_080")
def test_broken_fvsolution(tmp_path):
    _broken_is_insufficient("system/fvSolution", tmp_path)


@pytest.mark.usefixtures("checks_as_080")
def test_broken_controldict(tmp_path):
    _broken_is_insufficient("system/controlDict", tmp_path)


@pytest.mark.usefixtures("checks_as_080")
def test_broken_zero_field(tmp_path):
    _broken_is_insufficient("0/U", tmp_path)


def _deep(p: Path) -> None:
    p.write_text(p.read_text() + "\nx " + "(" * 2000 + ")" * 2000 + ";\n")


@pytest.mark.usefixtures("checks_as_080")
def test_a_zero_field_that_cannot_be_opened_or_nests_too_deep_is_said(tmp_path):
    """From T-FOAMGUARD-2's review: under `case.foam_guard` (on by default) a `0/` field that
    cannot be opened, or that nests past Python's recursion limit, is recorded as unread, so it
    is said ("0/T") and, under `case.unread_dict`, VER-5.21 names it."""
    shapes = [("deep", _deep, "0/T (does not parse)")]
    probe = tmp_path / "probe"
    probe.write_text("x")
    probe.chmod(0)
    if not os.access(probe, os.R_OK):                   # root reads every file: not this shape
        shapes.append(("closed", lambda p: p.chmod(0), "0/T (could not be opened:"))
    for name, change, value in shapes:
        case = _broken_duct(tmp_path / name, "0/T", change)
        base = verify_path(case)
        assert base.verdict == "accept"
        assert any("0/T" in s for s in base.not_assessed), (name, base.not_assessed)
        doc = json.loads(verify_path(case, checks="next").to_json())
        assert doc["rule"] == "VER-5.21", name
        assert _reason(doc, "insufficient.dictionary_unread")["value"].startswith(value)
        assert not EXCEPTION_NAME.search(json.dumps(doc)), name


def test_a_zero_file_no_solver_opens_is_not_ruled_on(tmp_path):
    """T-IN-REFUSE's review: VER-5.21 rules on a `0/` field, not on every file the listing holds.
    A dot file (Finder's `.DS_Store`, an editor's `.U.swp`) and a backup by name (`U~`, `p.orig`,
    `T.bak`) are never opened by the solver, which opens its fields by their own names; beside
    a healthy case they keep its accept under `next`. A field that does not parse beside them
    still gives VER-5.21."""
    case = _unpacked(DUCT, tmp_path / "duct")
    zero = case / "0"
    (zero / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1\xff\xfe" + bytes(range(256)))
    (zero / ".U.swp").write_bytes(b"b0VIM 9.0\x00\xff" * 8)
    for src, name in (("U", "U~"), ("p", "p.orig"), ("T", "T.bak")):
        (zero / name).write_bytes((zero / src).read_bytes())
        _cut(zero / name)
    assert verify_path(case).verdict == "accept"
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) != ("insufficient", "VER-5.21"), v.not_assessed
    assert v.verdict == "accept"
    _cut(zero / "U")
    doc = json.loads(verify_path(case, checks="next").to_json())
    assert doc["rule"] == "VER-5.21"
    assert "0/U (does not parse)" in _reason(doc, "insufficient.dictionary_unread")["value"]


def test_an_archive_beside_the_log_is_not_chosen_as_the_log(tmp_path):
    """T-IN-REFUSE's review: under `log.by_content` an archive in the case root that holds the
    run's log (a plain tar stores it unencoded; a tar.gz decompresses to it) is not a candidate
    for the run's log. Newer than the log, it is passed over: the case is judged on its own log,
    not refused as an archive."""
    plain = _unpacked(DUCT, tmp_path / "plain")
    ref = verify_path(plain, checks="next")
    tar = _tar(plain / "log.rhoSimpleFoam", plain / "results.tar")
    os.utime(tar, (tar.stat().st_mtime + 60,) * 2)
    v = verify_path(plain, checks="next")
    assert (v.verdict, v.rule) == (ref.verdict, ref.rule)
    assert "results.tar" not in json.dumps(json.loads(v.to_json()).get("reasons"))
    res = _cli("verify", str(plain), "--checks", "next")
    assert res.exit_code != 4 and UNPACK not in res.output, res.output
    gz = shutil.copytree(DUCT, tmp_path / "gz")                 # the committed log.rhoSimpleFoam.gz
    ref = verify_path(gz, checks="next")
    tgz = _tar(_unpacked(DUCT, tmp_path / "src") / "log.rhoSimpleFoam", gz / "results.tar.gz",
               "w:gz")
    os.utime(tgz, (tgz.stat().st_mtime + 60,) * 2)
    v = verify_path(gz, checks="next")
    assert (v.verdict, v.rule) == (ref.verdict, ref.rule)
    res = _cli("verify", str(gz), "--checks", "next")
    assert res.exit_code != 4 and UNPACK not in res.output, res.output


@pytest.mark.parametrize("why, plain", [
    ("FoamFileDecodeError: parsing failed on line 13, column 1:", "does not parse"),
    ("PermissionError: Permission denied", "could not be opened: Permission denied"),
    ("NotRegularFile: a FIFO, not a regular file",
     "could not be opened: a FIFO, not a regular file"),
    ("RecursionError: maximum recursion depth exceeded", "does not parse"),
    ("ValueError: it names no region", "does not parse"),
    ("UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff", "does not parse"),
])
def test_the_three_shapes_carry_no_exception_name(why, plain):
    """The reader keeps 0.8.0's reasons (type and message, `reads.reason`, `_parse_failure`);
    VER-5.21's words are plain: a file that could not be opened, with the system's own words, or
    one that does not parse. No class name."""
    said = sentences.unread_dictionaries({"system/fvSolution": why})
    assert f"system/fvSolution ({plain})" in said
    assert not EXCEPTION_NAME.search(said)
    assert sentences.cause_of(said) == "run"


@pytest.mark.usefixtures("checks_as_080")
def test_a_sidecars_unread_dictionary_is_said_and_not_ruled_on():
    """A corpus sidecar's view was read by another reader when it was captured: VER-5.21 asks of
    a case directory this verdict read. The committed pisoFoam_RAS_cavity sidecar records a
    controlDict that capture could not parse; under `next` the healthy run keeps its accept and
    the line says the file in plain words. Open for S (T-IN-REFUSE's review): R-IN-5 read alone
    would rule on it, and B4's 0 flips on the Courant Test's 31 runs would not; this pins B4's."""
    corpus = ROOT / "certification" / "corpus"
    log, side = corpus / "pisoFoam_RAS_cavity__healthy.log.gz", \
        corpus / "pisoFoam_RAS_cavity__healthy.case.json"
    assert any("FoamFileDecodeError" in s for s in verify_path(log, side).not_assessed)  # 0.8.0
    v = verify_path(log, side, checks="next")
    assert v.verdict == "accept"
    assert sentences.unread_dictionaries(
        {"system/controlDict": "FoamFileDecodeError: x"}).split(": ")[0] in " ".join(
        v.not_assessed)
    assert not EXCEPTION_NAME.search(json.dumps(list(v.not_assessed)))


def test_reject_on_evidence_stands_beside_an_unread_dictionary():
    assert policy.apply_input("NOT_TRUSTWORTHY", "VER-5.4", collated="processors2",
                              unread=("system/fvSolution",)) == ("NOT_TRUSTWORTHY", "VER-5.4")
    assert policy.apply_input("NOT_ASSESSABLE", "VER-5.17", collated=None,
                              unread=("system/fvSolution",)) == ("NOT_ASSESSABLE", "VER-5.17")
    assert policy.apply_input("TRUSTWORTHY", "VER-5.6", collated="processors2",
                              unread=("system/fvSolution",)) == ("NOT_ASSESSABLE", "VER-5.20")
    assert policy.apply_input("TRUSTWORTHY", "VER-5.6", collated=None,
                              unread=("system/fvSolution",)) == ("NOT_ASSESSABLE", "VER-5.21")
    assert policy.apply_input("TRUSTWORTHY", "VER-5.6", collated=None, unread=()) == \
        ("TRUSTWORTHY", "VER-5.6")


# ---------------------------------------------------------------- each switch alone
@pytest.mark.usefixtures("checks_as_080")
def test_each_switch_promoted_alone_acts_alone(tmp_path, monkeypatch):
    """Under the default each case keeps 0.8.0's verdict; promoting one switch (removing it from
    `checks.NEXT`, as T-GATE-DEFAULT will) moves only its own case."""
    collated = _collated(_cavity(tmp_path / "collated"))
    broken = _broken_duct(tmp_path / "broken", "system/fvSolution")
    base = {n: verify_path(c).to_json() for n, c in (("collated", collated), ("broken", broken))}
    assert all(json.loads(d)["verdict"] == "accept" for d in base.values())
    for switch, moves, rule in ((checks.CASE_COLLATED, "collated", "VER-5.20"),
                                (checks.CASE_UNREAD_DICT, "broken", "VER-5.21"),
                                (checks.INPUT_ARCHIVE, None, None)):
        with monkeypatch.context() as m:
            m.delitem(checks.NEXT, switch)
            for name, case in (("collated", collated), ("broken", broken)):
                doc = verify_path(case).to_json()
                if name == moves:
                    assert json.loads(doc)["rule"] == rule, (switch, name)
                else:
                    assert doc == base[name], (switch, name)


def test_the_two_codes_join_the_closed_table_and_the_registry():
    from courant.verify import codes

    for name, rule in (("collated_decomposition", "VER-5.20"), ("dictionary_unread", "VER-5.21")):
        e = sentences.INSUFFICIENT[name]
        assert (e.rule, e.cause) == (rule, "run")
        assert sentences.BY_RULE[rule] is e
        c = codes.lookup(f"insufficient.{name}")
        assert c is not None and c.action and c.rule == rule and c.note is None
        assert codes.lookup(rule).verdict == "insufficient"
        assert codes.POLICY_RULES[rule] == "insufficient"


def test_refusal_lines_carry_no_absolute_path(demo_case, tmp_path):
    """`tests/security/test_bundle_leaks.py`'s rule for the refusal: a file name, never where it
    lives."""
    (tmp_path / "deep" / "er").mkdir(parents=True)
    arc = _tar(demo_case, tmp_path / "deep" / "er" / "x.tar")
    with pytest.raises(InputError) as exc:
        from_path(arc, checks="next")
    assert str(tmp_path) not in str(exc.value)
    res = _cli("verify", str(arc), "--checks", "next")
    assert str(tmp_path) not in res.output and "x.tar is a tar archive" in res.output
