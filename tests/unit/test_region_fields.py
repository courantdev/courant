"""A multi-region run whose fields Courant does not read is not accepted (S, 25 Nov 2026).

The internal-field reader reads a time directory's own files (`_fluid_reader._read_one`). A
multi-region case writes its fields under `<time>/<region>/`. Until reading them is built
(P-REGION-FIELDS), such a run is `insufficient` (VER-5.17, `reading_incomplete`), with a reason
naming the region files no check read, and "not checked" says where the fields are rather than
that none were found. Found on a rebuilt finned heat sink (stopped early, accepted at grade A
by the default before this): the conservative choice, as 0.7.1 gave such runs
insufficient.

The region directories are read off the disk (`_fluid_reader.region_files`), not off
`CaseConfig.regions` (the review of 0.8.0, C1): a `regionProperties` the case reader cannot read
whole (`#include`, `$macro`) or a solver not on the multi-region list leaves the configuration with
no region, and the run's region fields are still unread. A file another reader read (the
energy-flow balance reads an open region's phi, T and U, VER-22 (c)) is not named as unread: the
verdict subtracts what its manifest notes as read (C4).
"""

from __future__ import annotations

import gzip
import os
import shutil
from pathlib import Path

import pytest

from courant.case.reads import Confinement, OutsideRoot, confined
from courant.forks import V2406
from courant.verification._fluid_reader import read_fields, region_files
from courant.verify import verify_path
from courant.verify.reading import check_reading

ROOT = Path(__file__).resolve().parents[2]
CHT = ROOT / "tests" / "fixtures" / "real_openfoam" / "cht_plate" / "converged"
#: What `region_files` lists of the committed plate at 3000, and of those, what the energy-flow
#: balance reads of the open `air` region (`_flow_heat.read_openings`: phi, T and U).
PLATE = ("3000/air/T.gz", "3000/air/U.gz", "3000/air/p.gz", "3000/air/p_rgh.gz",
         "3000/air/phi.gz", "3000/air/rho.gz", "3000/plate/T.gz", "3000/plate/p.gz")
FLOW_READS = ("3000/air/T.gz", "3000/air/U.gz", "3000/air/phi.gz")


#: A field file's header, as the region listing recognises one (`_fluid_reader._FIELD_CLASS`).
FIELD = "FoamFile { class volScalarField; object x; }\n"


def _synthetic(tmp: Path, *, time: str = "200", regions=("fluid", "solid")) -> Path:
    """A small multi-region case on disk: `regionProperties`, a written time with each region's
    field files, `0/` the same, and a top-level `uniform/` the solver writes beside them."""
    case = tmp / "case"
    (case / "constant").mkdir(parents=True)
    (case / "constant" / "regionProperties").write_text(
        "regions ( fluid (fluid) solid (solid) );\n")
    for t in ("0", time):
        for region, names in zip(regions, (("T", "U", "p", "p_rgh"), ("T", "p")), strict=False):
            where = case / t / region
            where.mkdir(parents=True)
            for name in names:
                (where / name).write_text("FoamFile { class volScalarField; object x; }\n")
    (case / time / "uniform").mkdir()
    (case / time / "uniform" / "time").write_text("value 200;\n")
    return case


def test_region_files_lists_each_regions_files_at_the_time_read(tmp_path):
    case = _synthetic(tmp_path)
    got = region_files(str(case), "200")
    assert got == ("200/fluid/T", "200/fluid/U", "200/fluid/p", "200/fluid/p_rgh",
                   "200/solid/T", "200/solid/p")
    assert region_files(str(case), "0") == ()                    # rule 2: `0/`
    assert region_files(str(case), None) == ()
    assert region_files(str(case), "300") == ()                  # nothing written
    assert region_files(str(case), "200", label="processor0/")[0] == "processor0/200/fluid/T"


def test_regions_are_read_off_the_disk_not_off_the_configuration(tmp_path):
    """C1: with no `regionProperties` at all, the region directories are still listed; the
    directories a solver writes beside one region's fields are not regions."""
    case = _synthetic(tmp_path)
    (case / "constant" / "regionProperties").unlink()
    for name in ("polyMesh", "lagrangian", "finite-area", "faMesh", ".hidden", "empty"):
        (case / "200" / name).mkdir()
        if name != "empty":
            (case / "200" / name / "f").write_text("x\n")
    (case / "200" / "fluid" / ".DS_Store").write_text("x\n")
    assert region_files(str(case), "200") == (
        "200/fluid/T", "200/fluid/U", "200/fluid/p", "200/fluid/p_rgh", "200/solid/T",
        "200/solid/p")


def test_regionproperties_read_whole_names_the_regions(tmp_path):
    """The re-judging of RRD RM-40's kept tutorials, R2: where `constant/regionProperties` is
    read whole, the regions are the ones it names, so a subdirectory it does not name is none,
    field or not."""
    case = _synthetic(tmp_path)
    (case / "200" / "stray").mkdir()
    (case / "200" / "stray" / "T").write_text(FIELD)
    assert not any("/stray/" in f for f in region_files(str(case), "200"))
    (case / "constant" / "regionProperties").unlink()
    assert "200/stray/T" in region_files(str(case), "200")      # read off the disk: a field


def test_a_function_objects_storage_is_no_region(tmp_path):
    """R2: squareBend (rhoSimpleFoam) wrote `<time>/expressions/exprResultGlobals`, which made it
    insufficient under next. A directory of no field files (an expression's stored results, any
    other function object's dictionary) is no region; the run is accepted as before."""
    case = tmp_path / "duct"
    shutil.copytree(ROOT / "tests" / "fixtures" / "real_openfoam" / "duct" / "converged", case)
    store = case / "120" / "expressions"
    store.mkdir()
    (store / "exprResultGlobals").write_text(
        "FoamFile { version 2.0; format ascii; class dictionary; object exprResultGlobals; }\n"
        "default { }\n")
    other = case / "120" / "myStore"
    other.mkdir()
    (other / "state").write_text("FoamFile { class dictionary; object state; }\nvalue 1;\n")
    assert region_files(str(case), "120") == ()
    for mode in ("default", "next"):
        v = verify_path(case, checks=mode)
        assert (v.verdict, v.rule) == ("accept", "VER-5.6"), (mode, v.not_assessed)


def test_a_region_linked_out_of_the_confined_roots_is_not_listed(tmp_path):
    """MCP-3: the region directories are listed only inside the roots, as `_numeric_time_dirs`
    lists the time directories, so no file name from outside them reaches the verdict."""
    case = _synthetic(tmp_path)
    (case / "constant" / "regionProperties").unlink()          # regions read off the disk
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret_name").write_text(FIELD)
    os.symlink(outside, case / "200" / "linked")
    got: list[tuple[str, ...]] = []
    with pytest.raises(OutsideRoot), confined(Confinement([str(case)]), str(case)):
        got.append(region_files(str(case), "200"))
    assert got and got[0][0] == "200/fluid/T"
    assert not any("secret_name" in g for g in got[0]), got
    # Without a confinement the link is a region like any other.
    assert "200/linked/secret_name" in region_files(str(case), "200")


def test_the_field_reader_reads_none_of_them_and_says_which_exist(tmp_path):
    case = _synthetic(tmp_path)
    data = read_fields(str(case))
    assert data.source_time == "200" and not data.internal
    assert data.regions_unread == region_files(str(case), "200")


def test_the_reading_check_is_incomplete_while_region_fields_are_unread():
    """Item (e): on its own it makes the reading incomplete, naming the files."""
    names = ("200/fluid/T", "200/solid/T")
    got = check_reading(solver="chtMultiRegionSimpleFoam", events=[], regions_unread=names,
                        pair=V2406)
    assert not got.complete
    assert got.missing[-1] == ("the fields the run wrote under its regions, read by no check: "
                               "200/fluid/T, 200/solid/T")
    without = check_reading(solver="chtMultiRegionSimpleFoam", events=[], pair=V2406)
    assert not any("regions" in m for m in without.missing)


def _insufficient_naming_regions(v, unread) -> str:
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), [r.code for r in v.reasons]
    assert [r.code for r in v.reasons] == ["insufficient.reading_incomplete"]
    said = " ".join(v.not_assessed)
    assert ("the fields the run wrote under its regions, read by no check: "
            + ", ".join(unread)) in said, said
    assert "the field checks read a time directory's own fields, not a region's" in said
    assert "no time directory with fields was found" not in said
    return said


@pytest.mark.parametrize("mode", ["default", "next"])
def test_a_converged_multi_region_run_is_insufficient_naming_its_region_fields(tmp_path, mode,
                                                                                monkeypatch):
    """The committed CHT plate, converged, its fields under `3000/air/` and `3000/plate/`: no
    longer accepted, in either mode; with the region directories removed, accepted as before.
    C4: the energy-flow balance read the open `air` region's phi, T and U (the manifest notes
    them), so they are not named as unread; the rest are. Under `next` with `reader.rm40_gaps`
    off: with it (VER-30, P-REGION-FIELDS) the regions are read and the plate is accepted
    (`tests/unit/test_rm40_reader_gaps.py`)."""
    from courant.verify import checks

    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, m="default": (
        False if name == checks.READER_RM40_GAPS else real(name, m)))
    case = tmp_path / "cht"
    shutil.copytree(CHT, case)
    v = verify_path(case, checks=mode)
    read = {f.path for f in v.run.inputs}
    assert set(FLOW_READS) <= read, sorted(read)
    unread = tuple(f for f in PLATE if f not in FLOW_READS)
    said = _insufficient_naming_regions(v, unread)
    for f in FLOW_READS:
        assert f not in said, f
    for region in ("air", "plate"):
        shutil.rmtree(case / "3000" / region)
    v = verify_path(case, checks=mode)
    assert (v.verdict, v.rule) == ("accept", "VER-5.6")


def _regions_by_include(case: Path) -> None:
    """`constant/regionProperties` through a `#include`: the case reader does not read it whole
    (`read_region_properties` refuses the directive), so `CaseConfig.regions` is empty."""
    rp = case / "constant" / "regionProperties"
    text = rp.read_text()
    head = text[:text.index("regions")]
    (case / "constant" / "regionList").write_text("regions ( fluid (air) solid (plate) );\n")
    rp.write_text(head + '#include "regionList"\n')


def _gz_replace(path: Path, old: str, new: str) -> None:
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    assert old in text
    with gzip.open(path, "wt") as fh:
        fh.write(text.replace(old, new))


def _unlisted_solver(case: Path) -> None:
    """An in-house CHT solver's name, on no multi-region list: the log's `Exec` and
    `controlDict`'s `application` both name it."""
    _gz_replace(case / "log.chtMultiRegionSimpleFoam.gz", "chtMultiRegionSimpleFoam",
                "myChtMultiRegionSimpleFoam")
    cd = case / "system" / "controlDict"
    cd.write_text(cd.read_text().replace("chtMultiRegionSimpleFoam",
                                         "myChtMultiRegionSimpleFoam"))


@pytest.mark.parametrize("edit", [_regions_by_include, _unlisted_solver],
                         ids=["regionProperties-include", "unlisted-solver"])
@pytest.mark.usefixtures("checks_as_080")
def test_a_multi_region_run_the_configuration_does_not_name_is_still_insufficient(tmp_path,
                                                                                   edit):
    """C1: `CaseConfig.regions` is empty in both cases, so item (e), asking it, was silent. With
    the `#include` the run was accepted (VER-5.6) with "no time directory with fields was
    found"; the unlisted solver was insufficient already, on item (a) alone (a solver whose
    equations Courant does not read), and its region fields went unnamed. Read off the disk,
    the region fields are named as unread in both and the run is insufficient by default."""
    case = tmp_path / "cht"
    shutil.copytree(CHT, case)
    edit(case)
    v = verify_path(case)
    # No heat balance is judged here (the regions are not read whole, or the solver is not
    # one whose equations Courant reads), so every region file is named.
    _insufficient_naming_regions(v, PLATE)


@pytest.mark.usefixtures("checks_as_070")
def test_under_0_7_xs_default_the_case_is_read_as_one_region_and_accepted(tmp_path):
    """0.7.x's default read no `regionProperties` (`case.regions` off) and asked no reading
    check (`reading.check` off), so the run is judged as 0.7.x judged it."""
    case = tmp_path / "cht"
    shutil.copytree(CHT, case)
    v = verify_path(case)
    assert (v.verdict, v.rule) == ("accept", "VER-5.6")


def test_a_region_file_read_and_not_parsed_is_still_named_as_read_by_no_check(tmp_path):
    """The second review of 0.8.0, minor 3: the open `air` region's `phi` written as binary. The
    energy-flow balance opens it and refuses it (ASCII only), so the manifest notes it (its
    bytes were read) and no balance is judged on it: it is named among the files no check read,
    with the region's T and U, which no judged balance read either."""
    case = tmp_path / "cht"
    shutil.copytree(CHT, case)
    phi = case / "3000" / "air" / "phi.gz"
    with gzip.open(phi, "rt") as fh:
        text = fh.read()
    head, rest = text.split("ascii", 1)
    with gzip.open(phi, "wt") as fh:
        fh.write(head + "binary" + rest)
    v = verify_path(case)
    assert "3000/air/phi.gz" in {f.path for f in v.run.inputs}        # noted: its bytes read
    _insufficient_naming_regions(v, PLATE)                             # every region file named
