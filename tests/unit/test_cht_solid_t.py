"""VER-45 as amended 18 Dec 2026 (T-CHT-SOLID-T, G-UNIT-CHT-SOLID-T): a region the run declares
solid, whose written temperature no solid could hold, is not accepted.

RRD RM-45 part A (box 3, 18 Dec 2026) ran chtMultiRegionFoam's multiRegionHeater with the
heater's `T` internalField set to `uniform 1e5` in `system/heater/changeDictionaryDict`. The run
completed, finite and positive everywhere, with two solids (heater, rightSolid) near 17,000 K and
liquid water near 10,000 K at its endTime. Under `--checks next` it was accepted (VER-5.6), where
the default held it insufficient (VER-5.17, item (e)): the region readers (`reader.region_fields`,
`reader.region_written`, `reader.region_solid`) read every region's fields, and item (e) of the
reading check is dropped when the plausibility check decided on them, which asks a temperature
only its sign.

Now, wherever the regions' fields were read, the reading check owes the temperature of each
region `_fluid_reader.solid_regions` names solid whose written `T` is above
`reading.SOLID_T_MAX` (5,000 K, above the melting point of every substance measured at the
pressures such a run models): insufficient, VER-5.17, the item naming the region, the field, the
value and the time. A judgement, not a law, so never a reject (T-CHT-SOLID-T).
After the review (major), the `T` each solid started from, as its solver read it
(`_fluid_reader.region_start`: each rank's own start on a decomposed run), is judged against the
same bar in the same item: a solid with no source cools, so a longer run or a smaller fault
writes every time below the bar while its start does not move.

Real fixtures: `tests/fixtures/real_openfoam/rm45_cht_solid_t/` (RM-45's run, cut; PROVENANCE),
`cht_plate` (T-REGION-SOLID's healthy solid) and RM-40's jouleHeatingSolid.
"""

from __future__ import annotations

import gzip
import hashlib
import re
import shutil
from pathlib import Path

import numpy as np
import pytest

from courant.verification import _fluid_reader
from courant.verification._fluid_reader import region_start
from courant.verify import checks, reading, verify_path
from courant.verify.reading import SOLID_T_MAX, solid_temperature
from courant.verify.sentences import reading_missing_in

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "real_openfoam"
RUN = FIXTURES / "rm45_cht_solid_t" / "chtMultiRegionFoam--multiRegionHeater"
CHT = FIXTURES / "cht_plate"
JOULE = FIXTURES / "rm40" / "heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid"
IMAGE = ("opencfd/openfoam-default@sha256:"
         "dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a")
REGIONS = ("reader.region_fields", "reader.region_written", "reader.region_solid")
SOLIDS = ("heater", "leftSolid", "rightSolid")

#: RM-45's verdicts (courant 1.0.2): default insufficient on item (e), `next` accept.
DEFAULT = ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"])
RM45_NEXT = ("accept", "VER-5.6", [])
#: Under `next` after this node: insufficient on the reading check.
NEXT = ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"])
#: The opening words of the item (`reading.solid_temperature`).
HOT = "the temperature of the solid regions"
#: What the item says of this run: each hot solid's T, its largest value, the count above the
#: bar, and the time read.
WORDS = ("T in region heater reads 17,222 K at most (64 of 80 values above 5,000 K)",
         "having started from 100,000 K at most (1 of 1 value above 5,000 K in 0/heater/T)",
         "T in region rightSolid reads 16,639 K at most (130 of 130 values above 5,000 K)",
         "at time 100",
         "no substance is known to be solid above 5,000 K",
         "the plausibility check judges only a temperature's sign")


def _copy(tmp_path: Path, src: Path = RUN, name: str = "case") -> Path:
    case = tmp_path / name
    shutil.copytree(src, case)
    note = case / "PROVENANCE.md"
    if note.exists():
        note.unlink()
    return case


#: The internal field of a written scalar field: its header, its values, its close.
_LIST = re.compile(r"(internalField\s+nonuniform List<scalar>\s*\n\d+\n\()(.*?)(\n\)\n;)",
                   re.DOTALL)
#: What the hot written solids are scaled by in `_cooled`: heater 17,222 K and rightSolid
#: 16,639 K at most become 3,444 K and 3,328 K, below the bar, as a longer run or a smaller
#: fault would leave them (the review's major).
COOL = 0.2


def _cooled(tmp_path: Path) -> Path:
    """RM-45's run with the two hot solids' written `T` at time 100 scaled by `COOL`, every
    other byte the run's: the written times below the bar, the start (`0/heater/T`, uniform
    1e5) as the solver read it."""
    case = _copy(tmp_path)
    for region in ("heater", "rightSolid"):
        path = case / "100" / region / "T"
        text = path.read_text()
        m = _LIST.search(text)
        assert m, path
        values = [float(x) for x in m.group(2).split()]
        assert len(values) == {"heater": 80, "rightSolid": 130}[region]
        cooled = "\n" + "\n".join(f"{v * COOL:.8g}" for v in values)
        path.write_text(text[:m.start(2)] + cooled + text[m.end(2):])
        assert max(v * COOL for v in values) < SOLID_T_MAX
    return case


def _set_uniform(path: Path, value: str) -> None:
    text = path.read_text()
    new = re.sub(r"internalField\s+uniform [^;]+;", f"internalField   uniform {value};", text,
                 count=1)
    assert new != text or f"uniform {value};" in text, path
    path.write_text(new)


def _codes(v) -> list[str]:
    return [r.code for r in v.reasons]


def _missing(v) -> tuple[str, ...]:
    return tuple(v.coverage.reading.missing) if v.coverage and v.coverage.reading else ()


def _promote(monkeypatch, *names: str) -> None:
    for name in names:
        monkeypatch.delitem(checks.NEXT, name)
        monkeypatch.setitem(checks.PROMOTED, name, "1.1.0")


# ------------------------------------------------------------------------------ the fixture
def test_the_fixture_is_real_small_and_traced():
    """Acceptance 1: RM-45's run, under 1 MB, its PROVENANCE note naming the image, the date,
    the kept tarball and the cut; every file's SHA-256 in the note is the file's (of its
    decompressed bytes where the note recompressed it), and every file is listed. The fault is
    the one RM-45 registered, and the run ended at its endTime."""
    note = (RUN / "PROVENANCE.md").read_text()
    assert IMAGE in note and "18 Dec 2026" in note
    assert "8deb6ffcf79058d584824e22caac7fe5f0f2029c09c3d43654c022f0ba80ca83" in note
    assert "is cut" in note
    total = sum(p.stat().st_size for p in RUN.rglob("*") if p.is_file())
    assert total < 1_000_000, total
    listed = dict(re.findall(r"^\| `([^`]+)` \| \d+ \| `([0-9a-f]{64})` \|", note, re.MULTILINE))
    files = {p.relative_to(RUN).as_posix() for p in RUN.rglob("*")
             if p.is_file() and p.name != "PROVENANCE.md"}
    assert set(listed) == files
    for rel, digest in listed.items():
        data = (RUN / rel).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            data = gzip.decompress(data)
        assert hashlib.sha256(data).hexdigest() == digest, rel
    fault = (RUN / "system" / "heater" / "changeDictionaryDict").read_text()
    assert re.search(r"internalField\s+uniform 100000;", fault)
    log = gzip.decompress((RUN / "log.chtMultiRegionFoam.gz").read_bytes()).decode()
    assert log.rstrip().endswith("Finalising parallel run")
    assert "\nEnd\n" in log
    for region in SOLIDS:
        assert ("*** Reading solid mesh thermophysical properties for region "
                f"{region}\n") in log


# ------------------------------------------------------------------------------ the verdicts
def test_under_next_it_is_not_accepted(tmp_path):
    """Acceptance 2: under `next` the run is insufficient on the reading check (RM-45: accept,
    VER-5.6), the one item owed naming each hot solid region, its field, the largest value read,
    how many values are above the bar, and the time; leftSolid (387 K at most) and the fluids are
    not named."""
    v = verify_path(_copy(tmp_path), checks="next")
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    missing = _missing(v)
    assert len(missing) == 1 and missing[0].startswith(HOT), missing
    for words in WORDS:
        assert words in missing[0], (words, missing[0])
    for absent in ("leftSolid", "bottomWater", "topAir"):
        assert absent not in missing[0]
    assert missing[0] in (reading_missing_in(v.not_assessed) or "")
    assert v.reasons[0].value == missing[0]


def test_under_the_default_it_keeps_its_verdict(tmp_path, monkeypatch):
    """Acceptance 3: under the default the run keeps RM-45's verdict (item (e): the region files
    no check read), the item is not asked, and the document is the one the gate gives with the
    new item never asked (`read.regions` is empty: the region readers are off)."""
    case = _copy(tmp_path)
    v = verify_path(case)
    assert (v.verdict, v.rule, _codes(v)) == DEFAULT, (v.rule, v.not_assessed)
    assert not any(m.startswith(HOT) for m in _missing(v))
    assert _missing(v)[0].startswith("the fields the run wrote under its regions")
    monkeypatch.setattr(reading, "solid_temperature", lambda *a, **k: None)
    assert verify_path(case).to_json() == v.to_json()


def test_without_the_item_it_is_accepted_under_next(tmp_path, monkeypatch):
    """The hole, pinned: with the item never asked, the run is accepted under `next`, as RM-45
    recorded (so acceptance 2 is this node's doing)."""
    monkeypatch.setattr(reading, "solid_temperature", lambda *a, **k: None)
    v = verify_path(_copy(tmp_path), checks="next")
    assert (v.verdict, v.rule, _codes(v)) == RM45_NEXT, (v.rule, v.not_assessed)


def test_promoted_it_is_not_accepted(tmp_path, monkeypatch):
    """Acceptance 4: with the three region switches promoted together (GATE-13's table edit, as
    T-UNSEEN-PROMOTE would make it), the run is insufficient by default for the same item. Each
    pair promoted without the third leaves it insufficient on item (e), as before."""
    _promote(monkeypatch, *REGIONS)
    v = verify_path(_copy(tmp_path))
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    assert _missing(v)[0].startswith(HOT) and len(_missing(v)) == 1


def test_the_solid_is_asked_without_the_solid_switch(tmp_path, monkeypatch):
    """Acceptance 4, the other path: a solid whose start holds no `k`, `epsilon` or `omega` owes
    none, so `reader.region_solid` is not needed for the accept. With `reader.region_fields` and
    `reader.region_written` promoted and the solids' start turbulence files removed, the item is
    still owed (`solid_regions` is asked wherever the regions were read); with it never asked,
    the run would be accepted."""
    case = _copy(tmp_path)
    for region in SOLIDS:
        for name in ("k", "epsilon", "omega"):
            (case / "0" / region / name).unlink(missing_ok=True)
    _promote(monkeypatch, "reader.region_fields", "reader.region_written")
    v = verify_path(case)
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    assert _missing(v)[0].startswith(HOT)
    monkeypatch.setattr(reading, "solid_temperature", lambda *a, **k: None)
    hole = verify_path(case)
    assert (hole.verdict, hole.rule) == ("accept", "VER-5.6")


@pytest.mark.parametrize("src", [CHT / "converged", CHT / "parallel", JOULE],
                         ids=["cht_plate-converged", "cht_plate-parallel", "jouleHeatingSolid"])
def test_the_healthy_solids_keep_their_verdicts(tmp_path, src, monkeypatch):
    """Acceptance 5: the committed healthy solids (cht_plate's plate, 314 to 350 K; jouleHeating
    Solid's Joule-heated solid, 501 to 679 K) keep their `next` verdicts (accept), their documents
    unchanged with the item never asked."""
    case = _copy(tmp_path, src, src.name)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule, _codes(v)) == RM45_NEXT, (v.rule, v.not_assessed)
    monkeypatch.setattr(reading, "solid_temperature", lambda *a, **k: None)
    assert verify_path(case, checks="next").to_json() == v.to_json()


# ------------------------------------------------------------------------------ the decision
def test_the_decision():
    """Acceptance 6: above the bar in a region named solid is said, with the largest finite
    value and the count above; at the bar, below it, a fluid region (not in `solid`), a solid
    with no `T` read, an empty `T`, and a non-finite value alone (the plausibility law's) are
    not. Several hot solids are named in the regions' order."""
    assert SOLID_T_MAX == 5000.0
    hot = {"T": np.array([300.0, 6000.0, 12345.6])}
    cool = {"T": np.array([300.0, 5000.0])}
    assert solid_temperature({"heater": hot}, frozenset({"heater"}), "100") is not None
    words = solid_temperature({"heater": hot}, {"heater"}, "100")
    assert "T in region heater reads 12,346 K at most (2 of 3 values above 5,000 K)" in words
    assert "at time 100" in words
    assert solid_temperature({"heater": cool}, {"heater"}, "100") is None
    assert solid_temperature({"water": hot}, {"heater"}, "100") is None
    assert solid_temperature({"heater": hot}, frozenset(), "100") is None
    assert solid_temperature({"heater": {"p": np.array([1e9])}}, {"heater"}, "100") is None
    assert solid_temperature({"heater": {"T": np.array([])}}, {"heater"}, "100") is None
    assert solid_temperature({"heater": {"T": np.array([np.nan, np.inf])}}, {"heater"},
                             "100") is None
    mixed = {"T": np.array([np.nan, 7000.0])}
    assert "reads 7,000 K at most (1 of 2 values above" in solid_temperature(
        {"heater": mixed}, {"heater"}, "100")
    two = solid_temperature({"b": hot, "a": hot}, {"a", "b"}, "3")
    assert two.index("region a") < two.index("region b")
    assert solid_temperature({}, {"heater"}, "100") is None


# ------------------------------------------------------------------------------ the start
def test_the_start_alone_holds_the_accept(tmp_path, monkeypatch):
    """The review's major: a solid with no source started above the bar cools below it given
    time, so the written times alone would let a longer run (or a smaller fault) through. With
    the written solids scaled below 5,000 K (`_cooled`), the start the solver read (`0/heater/T`,
    uniform 1e5) still owes the item under `next`, naming the start's value and file and no
    written value; with the start never read, the same case is accepted (the hole the start
    closes)."""
    case = _cooled(tmp_path)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    missing = _missing(v)
    assert len(missing) == 1 and missing[0].startswith(HOT), missing
    assert ("T in region heater started from 100,000 K at most (1 of 1 value above 5,000 K "
            "in 0/heater/T)") in missing[0]
    assert " reads " not in missing[0] and "rightSolid" not in missing[0]
    monkeypatch.setattr(_fluid_reader, "region_start", lambda *a, **k: None)
    hole = verify_path(case, checks="next")
    assert (hole.verdict, hole.rule, _codes(hole)) == RM45_NEXT, (hole.rule, hole.not_assessed)


def test_the_start_alone_holds_it_promoted(tmp_path, monkeypatch):
    """The same with the three region switches promoted: by default, insufficient on the start."""
    _promote(monkeypatch, *REGIONS)
    v = verify_path(_cooled(tmp_path))
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    assert "started from 100,000 K" in _missing(v)[0]


def _ranked(tmp_path: Path, rank_value: str, root_value: str, *, as_run: bool = False) -> Path:
    """`_cooled`, with each of the four ranks given its own start `processor<N>/0/heater/T` (the
    root's file, its internal field `uniform <rank_value>`) and the root's start set to
    `uniform <root_value>`: the ranks are what a decomposed solver read. `as_run`: the layout
    RM-45's run wrote (its kept tarball, read on box 3, 18 Dec 2026): processor0 holds every
    heater cell (`uniform 100000`), processors 1 to 3 none (`nonuniform List<scalar> 0()`)."""
    case = _cooled(tmp_path)
    root = case / "0" / "heater" / "T"
    for n in range(4):
        rank = case / f"processor{n}" / "0" / "heater"
        rank.mkdir(parents=True)
        shutil.copyfile(root, rank / "T")
        _set_uniform(rank / "T", rank_value)
        if as_run and n:
            text = (rank / "T").read_text()
            (rank / "T").write_text(text.replace(f"internalField   uniform {rank_value};",
                                                 "internalField   nonuniform List<scalar> 0();"))
    _set_uniform(root, root_value)
    return case


def test_a_decomposed_start_is_read_from_the_ranks(tmp_path):
    """Read what the solver read: on a decomposed run the start is each rank's own
    `processor<N>/0/<region>/T`. Ranks hot and the root's start cool: owed, naming the ranks'
    files. Ranks cool and the root's hot: the ranks are read, and the root's is not."""
    case = _ranked(tmp_path / "hot", "100000", "300")
    files, values = region_start(str(case), "100", "heater", "T")
    assert files == tuple(f"processor{n}/0/heater/T" for n in range(4))
    assert values.tolist() == [100000.0] * 4
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    assert ("started from 100,000 K at most (4 of 4 values above 5,000 K in "
            "processor0/0/heater/T to processor3/0/heater/T, 4 ranks)") in _missing(v)[0]
    cool = _ranked(tmp_path / "cool", "300", "100000")
    files, values = region_start(str(cool), "100", "heater", "T")
    assert files[0] == "processor0/0/heater/T" and float(values.max()) == 300.0
    # As RM-45's run wrote them: a rank holding no heater cell is read as holding no start.
    run = _ranked(tmp_path / "run", "100000", "300", as_run=True)
    files, values = region_start(str(run), "100", "heater", "T")
    assert files == ("processor0/0/heater/T",) and values.tolist() == [100000.0]
    v = verify_path(run, checks="next")
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    assert ("started from 100,000 K at most (1 of 1 value above 5,000 K in "
            "processor0/0/heater/T)") in _missing(v)[0]


def test_the_start_is_read_as_the_case_holds_it(tmp_path):
    """`region_start` on a serial (or cut) case: the case's own earliest time before the time
    read; None with no time, no start before it, no such region or field, or a file that does
    not parse."""
    case = _copy(tmp_path)
    files, values = region_start(str(case), "100", "heater", "T")
    assert files == ("0/heater/T",) and values.tolist() == [100000.0]
    files, values = region_start(str(case), "100", "leftSolid", "T")
    assert files == ("0/leftSolid/T",) and float(values.max()) == 300.0
    assert region_start(str(case), None, "heater", "T") is None
    assert region_start(str(case), "0", "heater", "T") is None
    assert region_start(str(case), "100", "nowhere", "T") is None
    assert region_start(str(case), "100", "heater", "omega") is None
    (case / "0" / "heater" / "T").write_text("FoamFile { class volScalarField; }\ninternalField")
    assert region_start(str(case), "100", "heater", "T") is None


def test_the_decision_on_the_start():
    """The start is judged as the written time is: above the bar in a solid region is said, with
    its file or its ranks; at the bar, in a fluid, non-finite alone, not. A solid hot at both
    says both, the written time first."""
    hot = ((("0/heater/T",), np.array([1e5])))
    words = solid_temperature({}, {"heater"}, "100", starts={"heater": hot})
    assert ("T in region heater started from 100,000 K at most (1 of 1 value above 5,000 K in "
            "0/heater/T)") in words
    assert " reads " not in words and "at time" not in words
    ranks = (("processor0/0/h/T", "processor1/0/h/T"), np.array([300.0, 6000.0, 7000.0]))
    assert ("(2 of 3 values above 5,000 K in processor0/0/h/T to processor1/0/h/T, 2 ranks)"
            in solid_temperature({}, {"h"}, "1", starts={"h": ranks}))
    at = (("0/heater/T",), np.array([5000.0]))
    assert solid_temperature({}, {"heater"}, "100", starts={"heater": at}) is None
    assert solid_temperature({}, {"water"}, "100", starts={"heater": hot}) is None
    nan = (("0/heater/T",), np.array([np.nan]))
    assert solid_temperature({}, {"heater"}, "100", starts={"heater": nan}) is None
    both = solid_temperature({"heater": {"T": np.array([9000.0])}}, {"heater"}, "100",
                             starts={"heater": hot})
    assert ("T in region heater reads 9,000 K at most (1 of 1 value above 5,000 K) at time 100, "
            "having started from 100,000 K at most") in both
