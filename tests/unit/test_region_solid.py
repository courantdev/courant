"""VER-45 (T-REGION-SOLID, G-UNIT-REGION-SOLID): a solid region owes no turbulence fields.

Behind `--checks next` (`reader.region_solid`, tagged "1.1.0"), where VER-30's region reader
(`reader.region_fields`) reads each region's fields, and on a decomposed run where VER-37's
(`reader.region_written`) reads every rank: a region that `constant/regionProperties`, read whole
(`_foam_reader.read_region_properties`), lists under `solid`, and that the log names with
`*** Reading solid mesh thermophysical properties for region <name>` (v2406's
chtMultiRegion*Foam, solid/createSolidFields.H), is not held for `k`, `epsilon` or `omega`
"(not written)". A solid builds no turbulence model (createSolidFields.H: solidThermo,
radiation, fvOptions, betav), so nothing writes them. `T` and every file that does not parse are
still owed. Both facts are needed; either alone leaves the region owed, as before.

Real fixtures: `tests/fixtures/real_openfoam/cht_plate/` (`converged`, solved serially, and
`parallel`, 2 ranks, not reconstructed). Its `plate` is listed under `solid`, and its real
chtMultiRegionSimpleFoam log prints the line for it. The stale `k`, `epsilon` and `omega` a test
adds to `0/plate/` are what 2DImplicitCyclic's dash-run `Allmesh` leaves in `0/leftSolid/`
(research/notes/unseen-nonaccept-2026-12-16/SOLVER-GAPS.md, FIX B).
"""

from __future__ import annotations

import gzip
import re
import shutil
from pathlib import Path

import pytest

from courant.verification._fluid_reader import read_fields, solid_regions
from courant.verify import checks, verify_path
from courant.verify.sentences import reading_missing_in

ROOT = Path(__file__).resolve().parents[2]
CHT = ROOT / "tests" / "fixtures" / "real_openfoam" / "cht_plate"
SWITCH = "reader.region_solid"
STALE = ("k", "epsilon", "omega")
LOG = "log.chtMultiRegionSimpleFoam.gz"
LINE = "*** Reading solid mesh thermophysical properties for region plate"


def _copy(tmp_path: Path, which: str = "converged") -> Path:
    case = tmp_path / which
    shutil.copytree(CHT / which, case)
    return case


def _log(case: Path) -> str:
    with gzip.open(case / LOG, "rt") as fh:
        return fh.read()


def _write_log(case: Path, text: str) -> None:
    with gzip.open(case / LOG, "wt") as fh:
        fh.write(text)


def _off(monkeypatch, *names: str) -> None:
    """`names` off, every other name as the mode has it."""
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name in names else real(name, mode)))


def _stale(region_dir: Path, names=STALE) -> None:
    """A turbulence field the region's solver never reads, written as a field file beside its
    `T` (the header and boundary of `T`, its object and dimensions changed)."""
    text = (region_dir / "T").read_text()
    for name in names:
        out = re.sub(r"object\s+T;", f"object      {name};", text)
        out = out.replace("[0 0 0 1 0 0 0]", "[0 2 -2 0 0 0 0]")
        (region_dir / name).write_text(out)


def _properties(case: Path, body: str) -> None:
    path = case / "constant" / "regionProperties"
    head = path.read_text().split("regions")[0]
    path.write_text(head + body + "\n")


def _missing(v) -> str:
    return reading_missing_in(v.not_assessed) or ""


def _owed(names, region="plate", time="3000") -> set[str]:
    return {n for n in names if n.endswith(" (not written)")
            and f"{time}/{region}/" in n
            and n.split("/")[-1].removesuffix(" (not written)") in STALE}


def _want(region="plate", time="3000", label="") -> set[str]:
    return {f"{label}{time}/{region}/{n} (not written)" for n in STALE}


# ------------------------------------------------------------------------------ the table
def test_the_switch_is_registered_behind_the_flag():
    from tests.conftest import NEXT_AFTER_100

    assert checks.READER_REGION_SOLID == SWITCH
    assert checks.NEXT[SWITCH] == "1.1.0"
    assert NEXT_AFTER_100[SWITCH] == "1.1.0"
    assert SWITCH not in checks.PROMOTED
    assert checks.enabled(SWITCH, "next")
    assert not checks.enabled(SWITCH, "default")
    assert not checks.enabled(SWITCH, "0.8.0")


# ------------------------------------------------------------------------- the two facts
def test_the_real_log_names_the_plate_solid(tmp_path):
    case = _copy(tmp_path)
    log = _log(case)
    assert LINE in log.splitlines()
    assert solid_regions(str(case), log) == frozenset({"plate"})
    parallel = _copy(tmp_path, "parallel")
    assert solid_regions(str(parallel), _log(parallel)) == frozenset({"plate"})


# ---------------------------------------------------------------- a solid region (serial)
def test_a_solid_region_owes_no_turbulence_field(tmp_path):
    case = _copy(tmp_path)
    _stale(case / "0" / "plate")
    before = read_fields(str(case), region_fields=True)
    assert _owed(before.regions_unread) == _want()
    after = read_fields(str(case), region_fields=True, solid_log=_log(case))
    assert _owed(after.regions_unread) == set()
    assert after.regions_unread == ()
    # Everything else is read as before.
    assert after.regions_read == before.regions_read
    assert sorted(after.regions) == sorted(before.regions) == ["air", "plate"]
    # With VER-37's switch too, the same.
    both = read_fields(str(case), region_fields=True, as_written=True, solid_log=_log(case))
    assert both.regions_unread == ()


def test_the_verdict_is_the_stale_free_runs(tmp_path, monkeypatch):
    clean = verify_path(str(_copy(tmp_path)), checks="next")
    assert (clean.verdict, clean.rule) == ("accept", "VER-5.6")
    case = _copy(tmp_path / "stale")
    _stale(case / "0" / "plate")
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6")
    assert "(not written)" not in _missing(v)
    _off(monkeypatch, SWITCH)
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")
    for n in STALE:
        assert f"3000/plate/{n} (not written)" in _missing(v)


def test_a_solid_region_still_owes_T(tmp_path, monkeypatch):
    case = _copy(tmp_path)
    _stale(case / "0" / "plate")
    (case / "3000" / "plate" / "T.gz").unlink()
    got = read_fields(str(case), region_fields=True, solid_log=_log(case))
    assert "3000/plate/T (not written)" in got.regions_unread
    assert _owed(got.regions_unread) == set()
    v = verify_path(str(case), checks="next")
    assert v.verdict != "accept"
    assert "3000/plate/T (not written)" in _missing(v)


def test_an_unparsed_file_is_still_owed(tmp_path):
    """A `k` the solid region holds at the time read that does not parse is named, never set
    aside: the switch sets aside only fields not on disk."""
    case = _copy(tmp_path)
    _stale(case / "0" / "plate")
    (case / "3000" / "plate" / "k").write_text("FoamFile\n{\n    class volScalarField;\n")
    got = read_fields(str(case), region_fields=True, solid_log=_log(case))
    assert "3000/plate/k" in got.regions_unread
    assert "k" not in got.regions.get("plate", {})
    v = verify_path(str(case), checks="next")
    assert v.verdict != "accept"
    assert "3000/plate/k" in _missing(v)


def _no_line(log: str) -> str:
    return log.replace(LINE + "\n", "")


@pytest.mark.parametrize("log, properties", [
    (lambda log: None, None),
    (lambda log: "", None),
    (_no_line, None),
    (lambda log: _no_line(log).replace("Create time\n", f"Create time\n{LINE}2\n"), None),
    (lambda log: log.replace(LINE, LINE.replace("solid", "fluid")), None),
    (lambda log: log.replace(LINE, "x" + LINE), None),
    (lambda log: log, "regions\n(\n    fluid       (air plate)\n);"),
    (lambda log: log, ("regions\n(\n    fluid       (air)\n    solid       (plate)\n);\n"
                       "#include \"extra\"")),
    (lambda log: log, "kind solid;\nregions\n(\n    fluid       (air)\n    $kind  (plate)\n);"),
    (lambda log: log, ""),
], ids=["no-log", "empty-log", "no-line", "another-region", "named-fluid", "not-at-line-start",
        "listed-fluid", "include", "macro", "no-regions-entry"])
def test_without_both_facts_it_is_still_owed(tmp_path, log, properties):
    case = _copy(tmp_path)
    _stale(case / "0" / "plate")
    if properties is not None:
        _properties(case, properties)
    text = log(_log(case))
    assert solid_regions(str(case), text) == frozenset()
    got = read_fields(str(case), region_fields=True, as_written=True, solid_log=text)
    assert _owed(got.regions_unread) == _want()


def test_without_regionproperties_it_is_still_owed(tmp_path):
    case = _copy(tmp_path)
    _stale(case / "0" / "plate")
    (case / "constant" / "regionProperties").unlink()
    assert solid_regions(str(case), _log(case)) == frozenset()
    got = read_fields(str(case), region_fields=True, solid_log=_log(case))
    assert _owed(got.regions_unread) == _want()


def test_a_fluid_region_still_owes_them(tmp_path):
    """Only the region both facts name: a RAS `air` (no laminar dictionary, VER-37 cannot clear
    it) keeps its stale k, epsilon and omega owed beside a cleared solid `plate`."""
    case = _copy(tmp_path)
    _stale(case / "0" / "plate")
    _stale(case / "0" / "air")
    path = case / "constant" / "air" / "turbulenceProperties"
    path.write_text(path.read_text().split("simulationType")[0]
                    + "simulationType RAS;\nRAS\n{\n    RASModel kEpsilon;\n}\n")
    got = read_fields(str(case), region_fields=True, as_written=True, solid_log=_log(case))
    assert _owed(got.regions_unread, region="plate") == set()
    assert _owed(got.regions_unread, region="air") == _want(region="air")


# -------------------------------------------------------------------------- every rank
def test_solid_regions_on_ranks(tmp_path):
    case = _copy(tmp_path, "parallel")
    for r in (0, 1):
        _stale(case / f"processor{r}" / "0" / "plate")
    before = read_fields(str(case), region_fields=True, as_written=True)
    assert _owed(before.regions_unread) == (
        _want(label="processor0/") | _want(label="processor1/"))
    after = read_fields(str(case), region_fields=True, as_written=True, solid_log=_log(case))
    assert after.regions_unread == ()
    assert after.regions_read == before.regions_read


def test_the_parallel_verdict(tmp_path, monkeypatch):
    case = _copy(tmp_path, "parallel")
    for r in (0, 1):
        _stale(case / f"processor{r}" / "0" / "plate")
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6")
    _off(monkeypatch, SWITCH)
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")
    assert "processor1/3000/plate/k (not written)" in _missing(v)


# ------------------------------------------------------------------------- the default
def test_the_default_is_unchanged(tmp_path, monkeypatch):
    case = _copy(tmp_path)
    _stale(case / "0" / "plate")
    on = verify_path(str(case), checks="default")
    _off(monkeypatch, SWITCH)
    off = verify_path(str(case), checks="default")
    assert on.model_dump_json() == off.model_dump_json()
