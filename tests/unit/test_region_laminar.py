"""VER-37 (T-REGION-LAMINAR, G-UNIT-REGION-LAMINAR): region fields as the region's solver writes them.

Behind `--checks next` (`reader.region_written`, tagged "1.1.0"), where VER-30's region reader
(`reader.region_fields`) reads each region's fields:

- a region whose own turbulence dictionary is read whole as laminar is not held for `k`,
  `epsilon` or `omega`: v2406's laminar models build none of them as a registered field
  (`laminarModel::k()` and `epsilon()` are `volScalarField::New(..., IOobject::NO_REGISTER, ...)`,
  src/TurbulenceModels/turbulenceModels/laminar/laminarModel/laminarModel.C:239-260, pinned
  image), so nothing writes them. Anything not read whole as laminar still owes them; `T` is
  always owed;
- an unreconstructed run's region files are read from every rank, and a rank not read keeps the
  reading incomplete.

Real fixtures: `tests/fixtures/real_openfoam/cht_plate/` (`converged`, solved serially, and
`parallel`, the same case solved on 2 ranks and not reconstructed, `run_parallel.sh`). The stale
`k`, `epsilon` and `omega` a test adds to a start directory are what 2DImplicitCyclic's `0.orig/`
gives every region (v2406 tutorials/basic/chtMultiRegionFoam/2DImplicitCyclic).
"""

from __future__ import annotations

import gzip
import re
import shutil
from pathlib import Path

import pytest

from courant.verification._fluid_reader import read_fields
from courant.verify import checks, verify_path
from courant.verify.sentences import reading_missing_in

ROOT = Path(__file__).resolve().parents[2]
CHT = ROOT / "tests" / "fixtures" / "real_openfoam" / "cht_plate"
SWITCH = "reader.region_written"
STALE = ("k", "epsilon", "omega")
#: The cells of each region (make_case.py's SOLVED: splitMeshRegions made them).
CELLS = {"air": 1000, "plate": 250}


def _copy(tmp_path: Path, which: str) -> Path:
    case = tmp_path / which
    shutil.copytree(CHT / which, case)
    return case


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


def _turbulence(case: Path, region: str, body: str, name: str = "turbulenceProperties") -> None:
    path = case / "constant" / region / name
    head = path.read_text().split("simulationType")[0] if path.exists() else (
        "FoamFile\n{\n    version 2.0;\n    format ascii;\n    class dictionary;\n"
        f"    object {name};\n}}\n\n")
    path.write_text(head + body + "\n")


def _missing(v) -> str:
    return reading_missing_in(v.not_assessed) or ""


def _owed(names, time="3000", region="air", label="") -> set[str]:
    return {n for n in names if n.endswith(" (not written)")
            and n.startswith(f"{label}{time}/{region}/")
            and n.split("/")[-1].removesuffix(" (not written)") in STALE}


# ------------------------------------------------------------------------------ the table
def test_the_switch_is_registered_behind_the_flag():
    assert checks.READER_REGION_WRITTEN == SWITCH
    assert checks.NEXT[SWITCH] == "1.1.0"
    assert SWITCH not in checks.PROMOTED
    assert checks.enabled(SWITCH, "next")
    assert not checks.enabled(SWITCH, "default")
    assert not checks.enabled(SWITCH, "0.8.0")


# --------------------------------------------------------------- a laminar region (serial)
def test_a_laminar_region_owes_no_turbulence_field(tmp_path):
    """cht_plate's `air` is laminar (`constant/air/turbulenceProperties`); stale k, epsilon and
    omega in `0/air/`, which the solver never wrote at 3000."""
    case = _copy(tmp_path, "converged")
    _stale(case / "0" / "air")
    before = read_fields(str(case), region_fields=True)
    assert _owed(before.regions_unread) == {f"3000/air/{n} (not written)" for n in STALE}
    after = read_fields(str(case), region_fields=True, as_written=True)
    assert _owed(after.regions_unread) == set()
    assert after.regions_unread == ()
    # Everything else is read as before.
    assert after.regions_read == before.regions_read
    assert sorted(after.regions) == sorted(before.regions) == ["air", "plate"]


def test_the_verdict_is_the_stale_free_runs(tmp_path, monkeypatch):
    clean = verify_path(str(_copy(tmp_path, "converged")), checks="next")
    assert (clean.verdict, clean.rule) == ("accept", "VER-5.6")
    case = _copy(tmp_path / "stale", "converged")
    _stale(case / "0" / "air")
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6")
    assert "(not written)" not in _missing(v)
    _off(monkeypatch, SWITCH)
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")
    assert "3000/air/k (not written)" in _missing(v)
    assert "3000/air/epsilon (not written)" in _missing(v)


@pytest.mark.parametrize("files", [
    {"turbulenceProperties": "simulationType RAS;\nRAS\n{\n    RASModel kEpsilon;\n}"},
    {"turbulenceProperties": "simulationType LES;\nLES\n{\n    LESModel Smagorinsky;\n}"},
    {"turbulenceProperties": "model laminar;\nsimulationType $model;"},
    {"turbulenceProperties": '#include "turbulenceDict"\nsimulationType laminar;'},
    {"turbulenceProperties": "simulationType laminar;\nRAS\n{\n    RASModel kEpsilon;"},
    {"turbulenceProperties": None},
    {"turbulenceProperties": "simulationType RAS;\nRAS\n{\n    RASModel kEpsilon;\n}",
     "momentumTransport": "simulationType laminar;"},
    {"turbulenceProperties": "simulationType laminar;",
     "momentumTransport": "simulationType RAS;\nRAS\n{\n    model kEpsilon;\n}"},
], ids=["RAS", "LES", "macro", "include", "cut", "absent", "momentumTransport-laminar",
        "momentumTransport-RAS"])
def test_a_region_not_read_whole_as_laminar_still_owes_them(tmp_path, files):
    case = _copy(tmp_path, "converged")
    _stale(case / "0" / "air")
    for name, body in files.items():
        if body is None:
            (case / "constant" / "air" / name).unlink()
        else:
            _turbulence(case, "air", body, name)
    got = read_fields(str(case), region_fields=True, as_written=True)
    assert _owed(got.regions_unread) == {f"3000/air/{n} (not written)" for n in STALE}


def test_a_laminar_region_still_owes_T(tmp_path):
    case = _copy(tmp_path, "converged")
    _stale(case / "0" / "air")
    (case / "3000" / "air" / "T.gz").unlink()
    got = read_fields(str(case), region_fields=True, as_written=True)
    assert "3000/air/T (not written)" in got.regions_unread
    assert _owed(got.regions_unread) == set()


def test_a_written_k_is_read(tmp_path):
    """A k the laminar region did write at the time read is read and judged, never set aside."""
    case = _copy(tmp_path, "converged")
    _stale(case / "0" / "air", ("k",))
    text = (case / "0" / "air" / "k").read_text().replace('location    "0";',
                                                          'location    "3000/air";')
    (case / "3000" / "air" / "k").write_text(text)
    got = read_fields(str(case), region_fields=True, as_written=True)
    assert "3000/air/k" in got.regions_read
    assert "k" in got.regions["air"]


# -------------------------------------------------------------------- every rank's files
def test_every_rank_is_read(tmp_path):
    case = _copy(tmp_path, "parallel")
    got = read_fields(str(case), region_fields=True, as_written=True)
    assert got.regions_unread == ()
    want = {f"processor{r}/3000/{region}/{f}.gz"
            for r in (0, 1)
            for region, fs in (("air", ("T", "U", "p", "p_rgh", "phi", "rho")),
                               ("plate", ("T", "p")))
            for f in fs}
    assert set(got.regions_read) == want
    assert len(got.regions["air"]["T"]) == CELLS["air"]
    assert len(got.regions["plate"]["T"]) == CELLS["plate"]
    assert got.regions["air"]["U"].shape == (CELLS["air"], 3)


def _heat(case: Path, monkeypatch) -> dict:
    """{balance key: (its measure, the files it was read from)} of the heat balances the verdict
    judged (VER-22, `_heat_reader.read_heat` as the pipeline called it), and its sentences."""
    from courant.verification import _heat_reader

    seen = []
    real = _heat_reader.read_heat

    def spy(*a, **k):
        seen.append(real(*a, **k))
        return seen[-1]

    monkeypatch.setattr(_heat_reader, "read_heat", spy)
    v = verify_path(str(case), checks="next")
    monkeypatch.setattr(_heat_reader, "read_heat", real)
    (reading,) = seen
    return {"verdict": (v.verdict, v.rule), "sentences": reading.sentences,
            "balances": {b.key: (b.measure, b.files) for b in reading.balances}, "doc": v}


def test_the_parallel_verdict_is_the_serial_ones(tmp_path, monkeypatch):
    """The same verdict on the same evidence (the review of T-REGION-LAMINAR, major 1): each run
    judges the air's heat balance with the heat its flow carries through `inlet` and `outlet`
    (VER-22 (c)), the plate's and the interface's; none is left as a sentence. The parallel run's
    openings are read on its 2 ranks, every rank's faces together."""
    serial = _heat(_copy(tmp_path, "converged"), monkeypatch)
    parallel = _heat(_copy(tmp_path, "parallel"), monkeypatch)
    assert parallel["verdict"] == serial["verdict"] == ("accept", "VER-5.6")
    keys = {"air", "plate", ("air_to_plate", "plate_to_air")}
    assert set(serial["balances"]) == set(parallel["balances"]) == keys
    assert serial["sentences"] == parallel["sentences"] == ()
    assert {f"processor{r}/3000/air/{n}.gz" for r in (0, 1) for n in ("phi", "T", "U")} <= \
        set(parallel["balances"]["air"][1])
    assert {"3000/air/phi.gz", "3000/air/T.gz", "3000/air/U.gz"} <= \
        set(serial["balances"]["air"][1])
    # Two solves of one case to the same converged state: both balances at round-off, the same
    # to within the solves' own difference.
    for run in (serial, parallel):
        assert run["balances"]["air"][0] < 1e-8


def _warm(path: Path, patch: str, by: float) -> None:
    """Every face value of `patch` in the gzipped field `path` written `by` warmer."""
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    m = re.search(rf"\n    {patch}\n    \{{[^}}]*?value\s+nonuniform List<scalar>\s*\n?(\d+)\s*\n"
                  rf"\(\n([^)]*)\)", text)
    assert m is not None and int(m.group(1)) > 0, (patch, path)
    warmer = "\n".join(f"{float(x) + by!r}" for x in m.group(2).split())
    with gzip.open(path, "wt") as fh:
        fh.write(text[:m.start(2)] + warmer + "\n" + text[m.end(2):])


def test_an_open_region_out_of_balance_on_ranks_is_rejected(tmp_path, monkeypatch):
    """The review's failure scenario: an unreconstructed run whose open region's heat does not
    balance is rejected by the heat balance (VER-22 (c)), as its serial run would be, and not
    accepted with that balance unjudged. `outlet`'s 20 faces are all on rank 1 (its boundary
    gives rank 0 none); each is written 1 K warmer, so the flow carries out more heat than the
    walls gave. Without the switch the ranks' region files are unread, as before: insufficient."""
    case = _copy(tmp_path, "parallel")
    _warm(case / "processor1" / "3000" / "air" / "T.gz", "outlet", 1.0)
    got = _heat(case, monkeypatch)
    assert got["verdict"][0] == "reject", got["verdict"]
    assert "air" in got["balances"] and got["balances"]["air"][0] > 1e-2
    assert any(r.code == "conservation.energy" and "`outlet`" in r.summary
               for r in got["doc"].reasons), got["doc"].reasons
    _off(monkeypatch, SWITCH)
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")


def test_without_the_switch_an_open_region_on_ranks_is_said_not_judged(tmp_path, monkeypatch):
    """Off, the heat reader keeps its sentence for a mesh on ranks, byte for byte."""
    case = _copy(tmp_path, "parallel")
    _off(monkeypatch, SWITCH)
    got = _heat(case, monkeypatch)
    assert "air" not in got["balances"]
    assert any("its mesh is read on 2 ranks (`processor0/constant/air/polyMesh/boundary.gz` and "
               "`processor1/constant/air/polyMesh/boundary.gz`), and only a mesh in one "
               "directory is read for it" in s for s in got["sentences"]), got["sentences"]


def test_a_rank_whose_opening_field_is_missing_is_said(tmp_path, monkeypatch):
    """A rank's `phi` gone: the openings are not read on that rank, so the air's balance is not
    judged, and the sentence names the rank's file; the run is not accepted (the rank's file is
    named unread, VER-5.17)."""
    case = _copy(tmp_path, "parallel")
    (case / "processor1" / "3000" / "air" / "phi.gz").unlink()
    got = _heat(case, monkeypatch)
    assert "air" not in got["balances"]
    assert any("its mesh is read on 2 ranks" in s and
               "there is no `processor1/3000/air/phi` at the log's last time" in s
               for s in got["sentences"]), got["sentences"]
    assert got["verdict"] != ("accept", "VER-5.6")


def test_without_the_switch_the_ranks_are_listed_as_before(tmp_path, monkeypatch):
    case = _copy(tmp_path, "parallel")
    got = read_fields(str(case), region_fields=True)
    assert got.regions == {} and got.regions_read == ()
    assert all(n.startswith("processor0/3000/") for n in got.regions_unread)
    assert len(got.regions_unread) == 8
    _off(monkeypatch, SWITCH)
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")
    assert "processor0/3000/air/T.gz" in _missing(v)


def _cut(path: Path) -> None:
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    with gzip.open(path, "wt") as fh:
        fh.write(text[: len(text) // 2])


@pytest.mark.parametrize("edit, named", [
    (lambda c: _cut(c / "processor1" / "3000" / "air" / "T.gz"), "processor1/3000/air/T.gz"),
    (lambda c: (c / "processor1" / "3000" / "plate" / "T.gz").unlink(),
     "processor1/3000/plate/T (not written)"),
    (lambda c: (c / "processor1" / "3000" / "air" / "rho.gz").unlink(),
     "processor1/3000/air/rho (not written)"),
    (lambda c: shutil.rmtree(c / "processor1" / "3000" / "plate"),
     "processor1/3000/plate/ (not written)"),
], ids=["cut", "bounded-field-gone", "field-gone", "region-gone"])
def test_a_rank_not_read_keeps_the_reading_incomplete(tmp_path, edit, named):
    case = _copy(tmp_path, "parallel")
    edit(case)
    got = read_fields(str(case), region_fields=True, as_written=True)
    assert named in got.regions_unread
    v = verify_path(str(case), checks="next")
    assert v.verdict != "accept"
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")
    assert named in _missing(v)


def test_ranks_whose_values_cannot_be_joined_are_named(tmp_path):
    """One rank's `U` a scalar field where the other's is a vector: read on each rank, not
    joined, so judged by nothing and named on both."""
    case = _copy(tmp_path, "parallel")
    air = case / "processor1" / "3000" / "air"
    with gzip.open(air / "T.gz", "rt") as fh:
        text = fh.read()
    with gzip.open(air / "U.gz", "wt") as fh:
        fh.write(re.sub(r"object\s+T;", "object      U;", text))
    got = read_fields(str(case), region_fields=True, as_written=True)
    assert "U" not in got.regions["air"]
    assert {"processor0/3000/air/U.gz", "processor1/3000/air/U.gz"} <= set(got.regions_unread)
    assert not {"processor0/3000/air/U.gz", "processor1/3000/air/U.gz"} & set(got.regions_read)
    v = verify_path(str(case), checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")


def test_a_rank_with_no_region_listing_is_named(tmp_path):
    """With no `regionProperties` read whole, each rank's regions are those that hold a field;
    a region one rank holds and the other does not is named on the rank that lacks it."""
    case = _copy(tmp_path, "parallel")
    (case / "constant" / "regionProperties").write_text('#include "regions"\n')
    shutil.rmtree(case / "processor1" / "3000" / "plate")
    got = read_fields(str(case), region_fields=True, as_written=True)
    assert "processor1/3000/plate/ (not written)" in got.regions_unread


def test_a_negative_field_on_one_rank_is_rejected(tmp_path):
    case = _copy(tmp_path, "parallel")
    path = case / "processor1" / "3000" / "plate" / "T.gz"
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    head, _, tail = text.partition("(\n")
    _first, _, rest = tail.partition("\n")
    with gzip.open(path, "wt") as fh:
        fh.write(f"{head}(\n-5\n{rest}")
    v = verify_path(str(case), checks="next")
    assert v.verdict == "reject"
    assert any(r.code == "bounds.plausibility" and r.summary.startswith(
        "negative T in region plate (min -5.00e+00)") for r in v.reasons), v.reasons


def test_laminar_regions_on_ranks(tmp_path):
    case = _copy(tmp_path, "parallel")
    for r in (0, 1):
        _stale(case / f"processor{r}" / "0" / "air")
    got = read_fields(str(case), region_fields=True, as_written=True)
    assert got.regions_unread == ()
    _turbulence(case, "air", "simulationType RAS;\nRAS\n{\n    RASModel kEpsilon;\n}")
    got = read_fields(str(case), region_fields=True, as_written=True)
    for r in (0, 1):
        assert _owed(got.regions_unread, label=f"processor{r}/") == {
            f"processor{r}/3000/air/{n} (not written)" for n in STALE}


# ------------------------------------------------------------------------------ the default
@pytest.mark.parametrize("which", ["converged", "parallel"])
def test_the_default_is_unchanged(tmp_path, monkeypatch, which):
    """Under the default the switch is off and no region field is read: the same verdict and the
    same "not assessed" lines with and without the switch's code path."""
    case = _copy(tmp_path, which)
    _stale(case / "0" / "air")
    on = verify_path(str(case), checks="default")
    _off(monkeypatch, SWITCH)
    off = verify_path(str(case), checks="default")
    assert (on.verdict, on.rule, on.not_assessed) == (off.verdict, off.rule, off.not_assessed)
    assert (on.verdict, on.rule) == ("insufficient", "VER-5.17")
