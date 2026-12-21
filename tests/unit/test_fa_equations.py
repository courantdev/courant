"""TRD APL-17, as amended 18 Dec 2026 (T-FA-EQUATIONS): a run of a finite-area-only solver is
not accepted on checks that judge none of its finite-area equations. Behind `--checks next`
(`fa.equations`, tagged "1.1.0") until T-UNSEEN-PROMOTE; on by default from 1.1.0, off under
`--checks 0.8.0` and 1.0.x's default (`checks_as_100`).

(a) The finite-area solution dictionary the solver read (`system/finite-area/faSolution` on
v2406: `faMesh.C` builds `faSolution(faMesh::thisDb(), MUST_READ)`, `solution.C` puts it under
`system/` in the faMesh's registry, `finite-area`) is read by the code that reads `fvSolution`'s
solver entries and judged by `solver.loose_tolerance`'s rule and bar. (b) The finite-area time
step is judged by the volume run's Courant rule and bar (`cfl.*`): where the solver prints no
Courant number its area Courant number is computed from the case, CourantNo.H's number on the
area faces with the edge flux the solver builds (`phis = linearEdgeInterpolate(Us) & Le`,
createFaFields.H); where it can be neither read nor computed, a transient run is insufficient
(VER-5.17) and the verdict says the time step was not judged.

Fixtures (`tests/fixtures/fa_equations/`): v2406's `finiteArea/surfactantFoam/planeTransport`.
`planeTransport/` is the tutorial run unchanged (`Allrun`: blockMesh, makeFaMesh, surfactantFoam
to t = 6, `opencfd/openfoam-default:2406` pinned, box 3, 18 Dec 2026): `0/`, the last time `6/`,
`constant/` (polyMesh gzipped), `system/` and the three logs, their Host and Case lines blanked.
`loose_tolerance/` and `cfl_blowup/` are RRD RM-45 part A's two kept runs (box 3, 18 Dec 2026),
each only the files it changed or wrote differently (its faSolution or controlDict, `6/`, its
solver log); `_case` lays them over `planeTransport/`, whose mesh, `0/` and other dictionaries are
byte for byte theirs. RM-45 part A's cases are held-in and are now seen.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from courant import forks
from courant.verify import checks

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures" / "fa_equations"
SPHERE = ROOT / "tests" / "fixtures" / "fa_mesh" / "sphereTransport"
LOG = "log.surfactantFoam"
SWITCH = "fa.equations"


def _case(tmp_path: Path, name: str) -> Path:
    """`planeTransport` as run, with `name`'s own files laid over it (the module docstring)."""
    case = tmp_path / name
    shutil.copytree(FIX / "planeTransport", case)
    if name != "planeTransport":
        shutil.copytree(FIX / name, case, dirs_exist_ok=True)
    return case


def _verify(case: Path, mode: str):
    from courant.verify.ingest import from_path
    from courant.verify.pipeline import decide_inputs

    return decide_inputs(from_path(case, checks=mode))


def _doc(v) -> dict:
    return json.loads(v.model_dump_json())


def _codes(items) -> list[str]:
    return [i.code for i in items]


def _said(v, *words: str) -> list[str]:
    return [s for s in v.not_assessed if all(w in s for w in words)]


def _the_default_is_next_and_1_0_x_accepts(case: Path, nxt) -> None:
    """From 1.1.0 `fa.equations` is on by default (T-UNSEEN-PROMOTE): the default gives `next`'s
    verdict and rule. Under 1.0.x's default (`checks_as_100`, the switch behind the flag) the
    run is accepted, as 1.0.x accepted it."""
    from tests.conftest import apply_checks_as_100

    v, _ = _verify(case, "default")
    assert (v.verdict, v.rule) == (nxt.verdict, nxt.rule)
    with pytest.MonkeyPatch.context() as mp:
        apply_checks_as_100(mp)
        v, _ = _verify(case, "default")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6")


# ---------------------------------------------------------------- the switch
def test_the_switch_is_on_by_default_from_1_1_0():
    from tests.conftest import NEXT_AFTER_100, PROMOTED_110

    assert checks.FA_EQUATIONS == SWITCH
    assert checks.PROMOTED[SWITCH] == "1.1.0" == NEXT_AFTER_100[SWITCH] == PROMOTED_110[SWITCH]
    assert SWITCH not in checks.NEXT
    assert checks.enabled(SWITCH, "next") and checks.enabled(SWITCH, "default")
    assert not checks.enabled(SWITCH, "0.8.0")


@pytest.mark.usefixtures("checks_as_100")
def test_under_1_0_xs_default_the_switch_is_off():
    from courant.verify import checks as patched

    assert patched.NEXT[SWITCH] == "1.1.0" and SWITCH not in patched.PROMOTED
    assert patched.enabled(SWITCH, "next") and not patched.enabled(SWITCH, "default")


# ---------------------------------------------------------------- (a) faSolution
def test_fa_solution_is_read_into_the_linear_solvers_under_the_switch_only(tmp_path):
    """Criterion 2: read with fvSolution's own reader, for a finite-area-only solver, under the
    switch alone."""
    from courant.case.config import CaseConfig

    case = str(_case(tmp_path, "loose_tolerance"))
    on = CaseConfig.from_foam(case, solver="surfactantFoam", pair=forks.V2406, area=True)
    cs = on.linear_solvers["Cs"]
    assert (cs.tolerance, cs.rel_tol, cs.solver) == (0.1, 0.0, "PBiCG")
    off = CaseConfig.from_foam(case, solver="surfactantFoam", pair=forks.V2406)
    assert "Cs" not in off.linear_solvers
    volume = CaseConfig.from_foam(case, solver="pimpleFoam", pair=forks.V2406, area=True)
    assert "Cs" not in volume.linear_solvers


def test_a_volume_entry_of_the_same_name_is_kept(tmp_path):
    """An fvSolution entry named as a faSolution one keeps its key and its values: the switch
    adds what the area dictionary says and removes nothing (no finding can leave)."""
    from courant.case.config import CaseConfig

    case = _case(tmp_path, "loose_tolerance")
    fv = case / "system" / "fvSolution"
    fv.write_text(fv.read_text().replace(
        "\n\n// ****", "\nsolvers\n{\n    Cs\n    {\n        solver PCG;\n        preconditioner "
        "DIC;\n        tolerance 1e-06;\n        relTol 0;\n    }\n}\n\n// ****", 1))
    c = CaseConfig.from_foam(str(case), solver="surfactantFoam", pair=forks.V2406, area=True)
    assert c.linear_solvers["Cs"].tolerance == 1e-06
    assert c.linear_solvers["faSolution/Cs"].tolerance == 0.1
    from courant.diagnosis.checkers import loose_solvers

    assert list(loose_solvers(c, None)) == ["faSolution/Cs"]


def test_the_loose_tolerance_fault_is_not_accepted_under_next(tmp_path):
    """Criterion 3: RM-45's `Cs` solved to 0.1 raises `solver.loose_tolerance`, a rule of
    practice that caps in zone 2. The default gives next's verdict from 1.1.0; 1.0.x's
    accepted it."""
    case = _case(tmp_path, "loose_tolerance")
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.19"), [r.code for r in v.reasons]
    assert "solver.loose_tolerance" in _codes(d.caps)
    cap = next(a for a in d.caps if a.code == "solver.loose_tolerance")
    assert (cap.value, cap.threshold) == (0.1, 1e-4)
    _the_default_is_next_and_1_0_x_accepts(case, v)


# ---------------------------------------------------------------- (b) the time step
def test_the_area_courant_number_of_each_real_run(tmp_path):
    """Criterion 4: planeTransport's uniform 0.05 m/s over 0.005 m cells gives 10 per second
    of step (1 at the tutorial's 0.1, 10 at the fault's 1); sphereTransport's own velocity
    (sphereSurfactantFoam's createFaFields.H, Uinf 1) on its 600 area faces stays below 1."""
    from courant.case.area_courant import area_courant, as_printed

    case = _case(tmp_path, "planeTransport")
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.why is None and r.faces == 2400
    assert r.per_second == pytest.approx(10.0, rel=1e-9)
    assert as_printed(r.per_second * 0.1) == 1.0 and as_printed(r.per_second * 1.0) == 10.0
    assert "0/finite-area/Us" in r.source and r.start == "0"

    sphere = area_courant(str(SPHERE), "sphereSurfactantFoam",
                          (SPHERE / "log.sphereSurfactantFoam").read_text(), pair=forks.V2406)
    assert sphere.why is None and sphere.faces == 600
    assert 0.1 < sphere.per_second * 0.1 < 1.0
    assert "sphereSurfactantFoam" in sphere.source


def test_the_cfl_fault_is_not_accepted_under_next(tmp_path):
    """Criterion 4, the verdict: RM-45's deltaT x10 run computes Co 10 at every step, which
    `cfl.max` judges against the stability limit of 1, as on a volume run. The default gives
    next's verdict from 1.1.0; 1.0.x's accepted it."""
    case = _case(tmp_path, "cfl_blowup")
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.19"), [r.code for r in v.reasons]
    assert "cfl.max" in _codes(d.caps)
    cap = next(a for a in d.caps if a.code == "cfl.max")
    assert (cap.value, cap.threshold) == (10.0, 1.0)
    assert _said(v, "area Courant number", "computed", "10")
    _the_default_is_next_and_1_0_x_accepts(case, v)


def test_a_time_step_that_cannot_be_judged_is_not_accepted(tmp_path):
    """Criterion 5: with no `Us` at the start time (the velocity the number is computed from)
    the time step is neither read nor computed: insufficient, the reading naming it, and "not
    assessed" saying it was not judged. The default gives next's verdict from 1.1.0; 1.0.x's
    accepted it."""
    case = _case(tmp_path, "planeTransport")
    (case / "0" / "finite-area" / "Us").unlink()
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), [r.code for r in v.reasons]
    missing = _doc(v)["coverage"]["reading"]["missing"]
    assert any("time step" in m for m in missing), missing
    assert _said(v, "time step was not judged")
    _the_default_is_next_and_1_0_x_accepts(case, v)


def test_a_steady_area_march_owes_no_time_step(tmp_path):
    """A finite-area run whose faSchemes says `ddtSchemes default steadyState` has no time step
    to judge (fam::ddt is zero): nothing is computed and nothing is owed."""
    case = _case(tmp_path, "planeTransport")
    (case / "0" / "finite-area" / "Us").unlink()
    fa = case / "system" / "finite-area" / "faSchemes"
    fa.write_text(fa.read_text().replace("default            Euler;",
                                         "default            steadyState;"))
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [r.code for r in v.reasons]
    assert not _said(v, "time step was not judged")


def test_a_volume_solvers_log_is_not_given_an_area_number(tmp_path):
    """The computed number is only for a log whose solver solves on the area mesh alone
    (`solvers.solves_on_area_only`, read off the Exec line as APL-17 reads it)."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    text = (case / LOG).read_text().replace("Exec   : surfactantFoam", "Exec   : pimpleFoam")
    r = area_courant(str(case), "pimpleFoam", text, pair=forks.V2406)
    assert r.per_second is None and r.why is not None


def test_the_healthy_runs_stay_accepted_under_next(tmp_path):
    """Criterion 6: the tutorial planeTransport (Co 1, at the limit, not above it) and
    sphereTransport (below 1) stay accepted under next with the time step judged; their
    defaults are what they were (sphereTransport's cap is APL-17's mesh rule, T-FA-MESH)."""
    case = _case(tmp_path, "planeTransport")
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [r.code for r in v.reasons]
    assert not d.caps
    assert _said(v, "area Courant number", "computed")
    _the_default_is_next_and_1_0_x_accepts(case, v)

    sphere = tmp_path / "sphereTransport"
    shutil.copytree(SPHERE, sphere)
    v, d = _verify(sphere, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [r.code for r in v.reasons]
    assert not d.caps
    assert _said(v, "area Courant number", "computed")
    v, _ = _verify(sphere, "default")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.19")


# ---------------------------------------------------------------- review fixes (18 Dec 2026)
def _not_accepted(v) -> bool:
    return v.verdict != "accept"


def _fa_schemes(case: Path, ddt: str, tail: str = "") -> None:
    fa = case / "system" / "finite-area" / "faSchemes"
    text = fa.read_text().replace("ddtSchemes\n{\n    default            Euler;\n}", ddt)
    assert text != fa.read_text()
    fa.write_text(text.replace("\n// ****", tail + "\n// ****", 1) if tail else text)


def test_a_per_field_ddt_entry_beside_a_steady_default_owes_the_time_step(tmp_path):
    """Finding 1 (blocking): v2406's `fam::ddt` asks `ddt(Cs)` before `default` (facDdt.C), so
    `default steadyState; ddt(Cs) Euler;` marches Cs in time. Read by the case reader's own rule
    (`declares_steady`'s, `_ddt_read_whole`), the run is not declared steady, and RM-45's
    deltaT x10 run is judged (cfl.max) and not accepted."""
    from courant.case.area_courant import steady_area_march

    case = _case(tmp_path, "cfl_blowup")
    _fa_schemes(case, "ddtSchemes\n{\n    default steadyState;\n    ddt(Cs) Euler;\n}")
    assert not steady_area_march(str(case))
    v, d = _verify(case, "next")
    assert _not_accepted(v) and "cfl.max" in _codes(d.caps), (v.verdict, v.rule)


def test_an_include_after_a_steady_default_owes_the_time_step(tmp_path):
    """Finding 1 (blocking): an `#include` after `ddtSchemes { default steadyState; }` that
    writes `default Euler` is merged by v2406 and kept apart by foamlib. A file with a directive
    is not read whole, so it is not declared steady; nor under `#inputMode protect` or a
    slash-scoped `ddtSchemes/default`."""
    from courant.case.area_courant import steady_area_march

    steady = "ddtSchemes\n{\n    default steadyState;\n}"
    for name, tail, extra in (
            ("include", '\n#include "faSchemes.run"\n', ("faSchemes.run",
                                                       "ddtSchemes\n{\n    default Euler;\n}\n")),
            ("protect", "\n#inputMode protect\nddtSchemes\n{\n    default steadyState;\n}\n",
             None),
            ("slash", "\nddtSchemes/default Euler;\n", None)):
        case = _case(tmp_path / name, "cfl_blowup")
        _fa_schemes(case, steady, tail)
        if extra:
            (case / "system" / "finite-area" / extra[0]).write_text(extra[1])
        assert not steady_area_march(str(case)), name
        v, _ = _verify(case, "next")
        assert _not_accepted(v), (name, v.verdict, v.rule)


def test_a_steady_area_march_written_whole_is_declared_steady(tmp_path):
    """The rule's other side: `default steadyState` and every other entry steadyState, the file
    read whole, is declared steady (`steady_entries`, the volume rule's)."""
    from courant.case.area_courant import steady_area_march

    case = _case(tmp_path, "planeTransport")
    _fa_schemes(case, "ddtSchemes\n{\n    default steadyState;\n    ddt(Cs) steadyState;\n}")
    assert steady_area_march(str(case))


def test_a_parallel_run_is_not_computed_from_the_top_level_mesh(tmp_path):
    """Finding 2 (blocking): the mesh is the one the solver read (`mesh.solver_mesh`). A parallel
    run read its ranks, which are not read here, so the number is not computed from the top-level
    mesh (nor `Us`), whatever it holds: the time step is owed and the run is insufficient. With no
    rank directory at all the mesh is not named, and the same holds."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    log = case / LOG
    log.write_text(log.read_text().replace("Exec   : surfactantFoam",
                                           "Exec   : surfactantFoam -parallel")
                   .replace("nProcs : 1", "nProcs : 2"))
    r = area_courant(str(case), "surfactantFoam", log.read_text(), pair=forks.V2406)
    assert r.per_second is None and "not named" in r.why, r.why
    for k in range(2):
        shutil.copytree(case / "constant", case / f"processor{k}" / "constant")
    r = area_courant(str(case), "surfactantFoam", log.read_text(), pair=forks.V2406)
    assert r.per_second is None and "processor*" in r.why, r.why
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), [r.code for r in v.reasons]
    assert _said(v, "time step was not judged")


def _us(case: Path) -> Path:
    return case / "0" / "finite-area" / "Us"


def test_an_include_in_the_velocity_boundary_is_not_followed_into_a_lower_number(tmp_path):
    """Finding 3 (major): an `#include` in `boundaryField` may write a patch's value (inlets at
    10x the interior); it is not skipped. Only `#includeEtc "caseDicts/setConstraintTypes"` is
    taken. The number is not computed and the run is insufficient."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    us = _us(case)
    text = us.read_text()
    start, end = text.index("    inlet1\n"), text.index("    outlet\n")
    us.write_text(text[:start] + '    #include "inletBCs"\n\n' + text[end:])
    (case / "0" / "finite-area" / "inletBCs").write_text(
        "inlet1 { type fixedValue; value uniform (0.5 0 0); }\n"
        "inlet2 { type fixedValue; value uniform (0.5 0 0); }\n")
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.per_second is None and "#include" in r.why, r.why
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), [r.code for r in v.reasons]


def test_an_area_patch_with_no_velocity_entry_is_not_computed(tmp_path):
    """Finding 3 (major): every faPatch of faBoundary is matched by an entry of `Us`, or is a
    constraint patch that `setConstraintTypes` gives one; `outlet` with none is not computed."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    us = _us(case)
    text = us.read_text()
    start, end = text.index("    outlet\n"), text.index("    bound\n")
    us.write_text(text[:start] + text[end:])
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.per_second is None and "outlet" in r.why, r.why


def test_the_mesh_reader_cost_bounds_hold(tmp_path, monkeypatch):
    """Finding 5 (major): the mesh is held to the mesh reader's bounds before anything is parsed
    (`POLYMESH_MAX_BYTES` on disk or decompressed, the owner header's and the faces list's
    `POLYMESH_MAX_FACES`). Above them the number is not computed (and owed)."""
    from courant.case import mesh
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    text = (case / LOG).read_text()
    monkeypatch.setattr(mesh, "POLYMESH_MAX_BYTES", 4096)
    r = area_courant(str(case), "surfactantFoam", text, pair=forks.V2406)
    assert r.per_second is None and ("MiB read" in r.why or "bound" in r.why), r.why
    monkeypatch.undo()
    monkeypatch.setattr(mesh, "POLYMESH_MAX_FACES", 1000)
    r = area_courant(str(case), "surfactantFoam", text, pair=forks.V2406)
    assert r.per_second is None and r.why is not None
    monkeypatch.undo()
    assert area_courant(str(case), "surfactantFoam", text, pair=forks.V2406).why is None


def test_a_computed_series_is_not_read_as_an_initial_field_or_a_climb(tmp_path):
    """Finding 7 (major): the computed series is constant from its first step, so RM-45's
    deltaT x10 run is judged by `cfl.max` alone: no `cfl.absurd_at_start` (its initial fields are
    the tutorial's, byte for byte) and no `cfl.climbing`."""
    case = _case(tmp_path, "cfl_blowup")
    v, d = _verify(case, "next")
    doc = v.model_dump_json() + json.dumps(d.to_dict(), default=str)
    assert "cfl.max" in _codes(d.caps)
    assert "cfl.absurd_at_start" not in doc and "NUM.BAD_INITIAL_FIELD" not in doc
    assert "cfl.climbing" not in doc


def test_a_patch_value_bounds_its_own_edges_alone(tmp_path):
    """Finding 8 (major): a patch's fixed velocity bounds only the edges of that patch (found by
    the polyMesh patch each boundary edge borders, faBoundary's `ngbPolyPatchIndex`). A belt on
    the side walls moving at 4x the flow along them puts no flux through the inlet: the number
    stays the tutorial's 1 at its step, and the run stays accepted."""
    from courant.case.area_courant import area_courant, as_printed

    case = _case(tmp_path, "planeTransport")
    fab = case / "constant" / "finite-area" / "faMesh" / "faBoundary"
    text = fab.read_text()
    side = "type            symmetry;\n        inGroups        1(symmetry);"
    assert side in text
    fab.write_text(text.replace(side, "type            patch;"))
    us = _us(case)
    us.write_text(us.read_text().replace(
        "type        symmetry;", "type        fixedValue;\n        value       uniform (0.2 0 0);"))
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.why is None and as_printed(r.per_second * 0.1) == 1.0, r
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [r.code for r in v.reasons]
    assert not d.caps


def test_a_faboundary_that_disagrees_with_the_mesh_is_not_computed(tmp_path):
    """The edges each faPatch holds (faBoundary's `edgeLabels`) must number those the area mesh
    has on its polyMesh patch; else which edge is whose is not known, and nothing is computed."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    fab = case / "constant" / "finite-area" / "faMesh" / "faBoundary"
    text = fab.read_text()
    fab.write_text(text.replace("ngbPolyPatchIndex 6;", "ngbPolyPatchIndex 1;", 1))
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.per_second is None and r.why is not None


# ---------------------------------------------------------------- second review (18 Dec 2026)
def _gz(path: Path, *, how: str) -> None:
    """`path` gzipped beside itself (the plain file removed, as `writeCompression on` leaves
    it) and then cut to half its bytes (`cut`) or with 40 bytes of its deflate stream
    overwritten (`corrupt`): a `.gz` that does not inflate (`EOFError`, `zlib.error`)."""
    import gzip

    gz = path if path.suffix == ".gz" else path.with_name(path.name + ".gz")
    data = gzip.decompress(gz.read_bytes()) if gz.exists() else path.read_bytes()
    if path.exists() and path != gz:
        path.unlink()
    packed = bytearray(gzip.compress(data))
    if how == "cut":
        packed = packed[:len(packed) // 2]
    else:
        packed[20:60] = b"\xff" * 40
    gz.write_bytes(bytes(packed))


@pytest.mark.parametrize("rel,how", [
    ("constant/polyMesh/points.gz", "cut"),
    ("0/finite-area/Us", "cut"),
    ("constant/finite-area/faMesh/faceLabels", "cut"),
    ("constant/polyMesh/owner.gz", "corrupt"),
    ("0/finite-area/Us", "corrupt"),
    ("constant/finite-area/faMesh/faBoundary", "cut"),
])
def test_a_gz_that_does_not_inflate_leaves_the_time_step_owed(tmp_path, rel, how):
    """Second review, blocking 1: a `.gz` the area Courant number reads that is cut short
    (`EOFError`) or corrupt (`zlib.error`) is a file not read (the mesh reader's one rule,
    `polymesh.inflating`): the number is not computed, the time step is owed, and RM-45's
    deltaT x10 run is insufficient (VER-5.17), not a traceback."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "cfl_blowup")
    _gz(case / rel, how=how)
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.per_second is None and r.why is not None, r
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.verdict, v.rule)
    assert _said(v, "time step was not judged")


def test_a_velocity_nested_past_the_recursion_limit_leaves_the_time_step_owed(tmp_path):
    """Second review, blocking 1: foamlib raises `RecursionError` on a dictionary nested past
    Python's limit; it is a file not read, so the time step is owed (insufficient)."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "cfl_blowup")
    us = _us(case)
    deep = "        deep " + "{ a " * 3000 + "1;" + " }" * 3000 + "\n"
    us.write_text(us.read_text().replace("        type        zeroGradient;\n",
                                         "        type        zeroGradient;\n" + deep, 1))
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.per_second is None and "RecursionError" in r.why, r.why
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.verdict, v.rule)


FAST = "fast\n{\n    value       uniform (0.5 0 0);\n}\n\n"
INLET1 = "    inlet1\n    {\n        type        fixedValue;\n        value       $internalField;\n"


@pytest.mark.parametrize("name", ["include_in_patch", "merge_in_patch", "merge_at_top"])
def test_a_directive_or_merge_anywhere_in_the_velocity_is_not_followed(tmp_path, name):
    """Second review, major 2: v2406 merges a directive or a `$name` in order where it stands,
    so `#include "fastInlet"` or `$fast;` after `value` inside inlet1's entry writes inlet1's
    value over (0.5 m/s, 10x the flow); `_bound` reads `type` and `value` alone, so neither is
    taken. Any directive or `$` merge anywhere in `Us` but `#includeEtc
    "caseDicts/setConstraintTypes"` in `boundaryField` leaves the number not computed: the
    tutorial's own step (deltaT 0.1, Co 1 as written) is then owed, and not accepted."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    us = _us(case)
    text = us.read_text()
    assert INLET1 in text
    if name == "include_in_patch":
        text = text.replace(INLET1, INLET1 + '        #include "fastInlet"\n')
        (case / "0" / "finite-area" / "fastInlet").write_text(
            "value       uniform (0.5 0 0);\n")
        key = "#include"
    elif name == "merge_in_patch":
        text = text.replace("boundaryField\n", FAST + "boundaryField\n", 1)
        text = text.replace(INLET1, INLET1 + "        $fast;\n")
        key = "$fast"
    else:
        text = text.replace("boundaryField\n", FAST + "$fast;\n\nboundaryField\n", 1)
        key = "$fast"
    us.write_text(text)
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.per_second is None and key in r.why, r.why
    v, _ = _verify(case, "next")
    assert v.verdict != "accept", (name, v.verdict, v.rule)
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (name, v.verdict, v.rule)
    _the_default_is_next_and_1_0_x_accepts(case, v)


def test_the_one_constraint_include_is_still_taken(tmp_path):
    """The other side of major 2: the tutorial's own `#includeEtc
    "caseDicts/setConstraintTypes"` in `boundaryField` is taken, and the number computed."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    assert '#includeEtc "caseDicts/setConstraintTypes"' in _us(case).read_text()
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.why is None and r.per_second == pytest.approx(10.0, rel=1e-9)


# ---------------------------------------------------------------- third review (18 Dec 2026)
def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text, (path, old)
    path.write_text(text.replace(old, new, 1))


def _before_end(path: Path, block: str) -> None:
    """`block` written before the file's closing `// ****` line."""
    _edit(path, "\n// ****", "\n" + block + "\n\n// ****")


@pytest.mark.parametrize("name,rel,old,new,why", [
    ("ngb_inf", "constant/finite-area/faMesh/faBoundary", "ngbPolyPatchIndex 6;",
     "ngbPolyPatchIndex 1e999;", "OverflowError"),
    ("us_400_digits", "0/finite-area/Us", "uniform (0.05 0 0)",
     "uniform (1" + "0" * 400 + " 0 0)", ""),
])
def test_a_value_numpy_cannot_take_leaves_the_time_step_owed(tmp_path, name, rel, old, new,
                                                             why):
    """Third review, blocking 1: foamlib reads `1e999` as inf, and `int(inf)` raises
    `OverflowError`, which is no read failure of a file (`UNREAD`); a 400-digit component is an
    int numpy cannot take (`OverflowError`) or, as this foamlib reads it, inf, whose flux is no
    finite number. `pipeline._area_courant` turns any exception of the computation into "not
    computed", and a number that is not finite is not computed: the time step is owed
    (insufficient, VER-5.17), never a traceback, never a NaN judged."""
    case = _case(tmp_path, "cfl_blowup")
    _edit(case / rel, old, new)
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (name, v.verdict, v.rule)
    assert _said(v, "time step was not judged", why), v.not_assessed
    _the_default_is_next_and_1_0_x_accepts(case, v)


@pytest.mark.parametrize("exc", [OverflowError, ZeroDivisionError, MemoryError, RuntimeError])
def test_any_exception_of_the_computation_leaves_the_time_step_owed(tmp_path, monkeypatch, exc):
    """Third review, blocking 1: whatever the computation raises (the `int` of an inf, numpy's
    float of a 400-digit int, anything else), `pipeline._area_courant` says it was not computed
    and the time step is owed, as the pipeline's other optional readers guard themselves."""
    from courant.case import area_courant as module

    def boom(*_a, **_k):
        raise exc("raised inside the computation")

    monkeypatch.setattr(module, "area_courant", boom)
    case = _case(tmp_path, "cfl_blowup")
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (exc, v.verdict, v.rule)
    assert _said(v, "time step was not judged", exc.__name__), v.not_assessed


def _steady_volume(case: Path) -> None:
    """The volume `fvSchemes` declaring `default steadyState`, which an area-only solver never
    reads (its march is faSchemes', facDdt.C)."""
    _edit(case / "system" / "fvSchemes", "ddtSchemes\n{\n}",
          "ddtSchemes\n{\n    default steadyState;\n}")


def test_a_steady_volume_fvschemes_does_not_spare_the_area_march(tmp_path):
    """Third review, blocking 2: `fvSchemes` `default steadyState` beside faSchemes `Euler` on
    RM-45's deltaT x10 run. The steady question is the one `declares_steady` (and through it
    `steady_courant`, `cfl.*`'s applicability and `CourantChecker`) answers, from faSchemes for a
    solver in APL-17's set: not steady, so `cfl.max` judges the computed Co 10 and the run is not
    accepted under next."""
    from courant.case.config import CaseConfig
    from courant.diagnosis.checkers import declares_steady, steady_courant

    case = _case(tmp_path, "cfl_blowup")
    _steady_volume(case)
    v, d = _verify(case, "next")
    assert v.verdict != "accept", (v.verdict, v.rule)
    assert "cfl.max" in _codes(d.caps) + _codes(v.reasons), (v.verdict, v.rule)
    config = CaseConfig.from_foam(str(case), steady_ddt=True, solver="surfactantFoam",
                                  pair=forks.V2406)
    assert declares_steady(config)                         # the volume file alone: steady
    area = config.model_copy(update={"area_ddt_steady": False})
    assert not declares_steady(area) and steady_courant(area, (case / LOG).read_text(),
                                                         "next") is None
    # faSchemes steady too: declared steady, and spared as the switch off spares it.
    both = config.model_copy(update={"area_ddt_steady": True})
    assert declares_steady(both)
    assert steady_courant(both, (case / LOG).read_text(), "next") == \
        steady_courant(config, (case / LOG).read_text(), "next")


def test_a_steady_faschemes_never_spares_more_than_the_switch_off(tmp_path):
    """The other side, GATE-26: faSchemes steady and a volume `fvSchemes` that is not
    (planeTransport's is empty) answers "steady" (nothing owed), but a Courant number the log
    printed is still judged, as with the switch off."""
    from courant.case.config import CaseConfig
    from courant.diagnosis.checkers import declares_steady, steady_courant

    case = _case(tmp_path, "planeTransport")
    config = CaseConfig.from_foam(str(case), steady_ddt=True, solver="surfactantFoam",
                                  pair=forks.V2406).model_copy(update={"area_ddt_steady": True})
    assert declares_steady(config)
    assert steady_courant(config, (case / LOG).read_text(), "next") is None


def _deck_max_co(case: Path, max_co: str) -> None:
    """`adjustTimeStep yes; maxCo <max_co>;` in controlDict and PIMPLE's `nOuterCorrectors 2` in
    fvSolution: the decks that raise `courant_limit` past 1 for a volume solver; surfactantFoam
    reads none of them."""
    _before_end(case / "system" / "controlDict", f"adjustTimeStep yes;\nmaxCo {max_co};")
    _before_end(case / "system" / "fvSolution", "PIMPLE\n{\n    nOuterCorrectors 2;\n}")


@pytest.mark.parametrize("max_co", ["20", "8"])
def test_a_deck_maxco_does_not_raise_the_area_bar(tmp_path, max_co):
    """Third review, major 3: `courant_limit` would hold a run writing `adjustTimeStep yes; maxCo
    20` with two outer correctors to 27 (20 x 1.35), and maxCo 8 to 10.8. surfactantFoam reads
    none of them (`honours_adjust_time_step` False, as the reading check's item (d) asks it), so
    its computed series is held to the stability limit of 1: RM-45's Co 10 is not accepted."""
    from courant.diagnosis.checkers import area_fixed_step
    from courant.verification.convergence import courant_bar, courant_limit

    case = _case(tmp_path, "cfl_blowup")
    _deck_max_co(case, max_co)
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.19"), (v.verdict, v.rule)
    cap = next(a for a in d.caps if a.code == "cfl.max")
    assert (cap.value, cap.threshold) == (10.0, 1.0)
    assert area_fixed_step("surfactantFoam", pair=forks.V2406)
    assert not area_fixed_step("pimpleFoam", pair=forks.V2406)
    from courant.case.config import CaseConfig

    config = CaseConfig.from_foam(str(case), solver="surfactantFoam", pair=forks.V2406)
    assert courant_limit(config)[0] > 10                   # a volume solver's reading: unchanged
    assert courant_limit(config, fixed_step=True)[0] == 1.0
    assert (courant_bar(config), courant_bar(config, fixed_step=True)) == ("own", "default")


def _restarted(case: Path, *, speed: float, dt: float, steps: int = 60) -> list[str]:
    """planeTransport restarted at t = 1000: its start fields copied to `1000/`, controlDict's
    startTime 1000, `deltaT` `dt`, `Us` at `speed`, and the log's times as `Info` prints them (6
    significant digits), which alternate between two step lengths. Returns the printed times."""
    import re

    shutil.copytree(case / "0", case / "1000")
    shutil.rmtree(case / "6")
    for c in (case / "0", case / "1000"):
        _edit(c / "finite-area" / "Us", "uniform (0.05 0 0)", f"uniform ({speed} 0 0)")
    cd = case / "system" / "controlDict"
    printed = [f"{1000 + k * dt:.6g}" for k in range(1, steps + 1)]
    text = cd.read_text()
    text = re.sub(r"\nstartTime\s+0;", "\nstartTime 1000;", text)
    text = re.sub(r"\nendTime\s+6;", f"\nendTime {printed[-1]};", text)
    text = re.sub(r"\ndeltaT\s+[0-9.]+;", f"\ndeltaT {dt};", text)
    cd.write_text(text)
    log = case / LOG
    lines, k = [], 0
    for line in log.read_text().splitlines(keepends=True):
        if line == "Create mesh for time = 0\n":
            line = "Create mesh for time = 1000\n"
        elif line.startswith("Time = "):
            line = f"Time = {printed[k]}\n"
            k += 1
        lines.append(line)
    assert k == steps
    log.write_text("".join(lines))
    return printed


def test_a_late_restart_takes_each_step_from_controldict(tmp_path):
    """Third review, major 4: the step is the `deltaT` the solver read (controlDict), not the
    difference of two printed `Time =` values. Restarted at 1000 with deltaT 0.015, the times
    print as 1000.01, 1000.03, 1000.05 ...: steps of 0.01 and 0.02 alternate, and a step of 0.02
    would make the true Co 0.984 read as 1.312. Judged on deltaT, it stays accepted; at deltaT
    0.03 (Co 1.968) it is not."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path / "healthy", "planeTransport")
    printed = _restarted(case, speed=0.328, dt=0.015)
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.why is None and r.start == "1000" and "1000/finite-area/Us" in r.source, r
    steps = [b - a for a, b in zip([1000.0, *map(float, printed)], map(float, printed))]
    assert max(steps) * r.per_second > 1.0 > 0.015 * r.per_second    # the hazard, and the truth
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [x.code for x in v.reasons]
    assert not d.caps and _said(v, "area Courant number", "computed", "largest 0.984")

    blown = _case(tmp_path / "blown", "planeTransport")
    _restarted(blown, speed=0.328, dt=0.03)
    v, d = _verify(blown, "next")
    assert v.verdict != "accept" and "cfl.max" in _codes(d.caps), (v.verdict, v.rule)


FOAM_TO_VTK = """/*---------------------------------------------------------------------------*\\
| =========                 |                                                 |
| \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |
|  \\\\    /   O peration     | Version:  2406                                  |
|   \\\\  /    A nd           | Website:  www.openfoam.com                      |
|    \\\\/     M anipulation  |                                                 |
\\*---------------------------------------------------------------------------*/
Build  : _be01ca78-20240625 OPENFOAM=2406 version=2406
Arch   : "LSB;label=32;scalar=64"
Exec   : foamToVTK -latestTime
Date   : Dec 18 2026
Time   : 17:10:09
Host   :
PID    : 241
I/O    : uncollated
Case   :
nProcs : 1
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //
Create time

Create mesh for time = 6

VTK mesh topology: 0.01 s, 1 MB
Time: 6
    Internal  : "VTK/planeTransport_6/internal.vtu"
End

"""


def test_a_later_application_in_the_log_does_not_move_the_start(tmp_path):
    """Third review, major 5: the start is the codebase's one rule (`AsRun.start`, the log's
    first `Create mesh for time`, else controlDict). A log with foamToVTK appended after the run
    (`Create mesh for time = 6`) still computes from the solver's start, 0, where `Us` is."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    log = case / LOG
    log.write_text(log.read_text() + FOAM_TO_VTK)
    r = area_courant(str(case), "surfactantFoam", log.read_text(), pair=forks.V2406)
    assert r.why is None and r.start == "0", r
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [x.code for x in v.reasons]
    assert _said(v, "area Courant number", "computed", "largest 1 ")


def _write_binary(src: Path, dest: Path, cls: str, lists) -> None:
    """`src`'s FoamFile header with `format binary` and `class cls`, then `lists` as OpenFOAM's
    binary writer lays them out (size, newline, `(`, raw bytes, `)`; the layout
    `tests/unit/test_binary_polymesh.py` reads from blockMesh's own binary files)."""
    import gzip
    import re

    raw = gzip.decompress(src.read_bytes()) if src.suffix == ".gz" else src.read_bytes()
    head = raw[:raw.index(b"}", raw.index(b"FoamFile")) + 1]
    head = head.replace(b"format      ascii;", b"format      binary;")
    head = re.sub(rb"class\s+\w+;", f"class       {cls};".encode(), head)
    assert b"format      binary;" in head and b'arch        "LSB;label=32;scalar=64";' in head
    body = b"\n// * * //\n\n"
    for arr in lists:
        body += f"\n{len(arr)}\n".encode() + ((b"(" + arr.tobytes() + b")") if len(arr) else b"")
    dest.write_bytes(head + body + b"\n\n// ***** //\n")
    if src != dest:
        src.unlink()


def _binary_mesh(case: Path) -> None:
    """The case's points, faces, owner, neighbour and faceLabels written again binary."""
    import numpy as np

    from courant.case import polymesh

    poly = case / "constant" / "polyMesh"
    points = polymesh.read_points(poly / "points.gz")
    faces = polymesh.read_faces(poly / "faces.gz")
    owner = polymesh.read_labels(poly / "owner.gz")
    neighbour = polymesh.read_labels(poly / "neighbour.gz")
    flat = np.concatenate(faces).astype("<i4")
    offsets = np.concatenate(([0], np.cumsum([len(f) for f in faces]))).astype("<i4")
    _write_binary(poly / "points.gz", poly / "points", "vectorField", [points.astype("<f8")])
    _write_binary(poly / "faces.gz", poly / "faces", "faceCompactList", [offsets, flat])
    _write_binary(poly / "owner.gz", poly / "owner", "labelList", [owner.astype("<i4")])
    _write_binary(poly / "neighbour.gz", poly / "neighbour", "labelList",
                  [neighbour.astype("<i4")])
    labels_path = case / "constant" / "finite-area" / "faMesh" / "faceLabels"
    labels = polymesh.read_labels(labels_path)
    _write_binary(labels_path, labels_path, "labelList", [labels.astype("<i4")])
    assert b"\x00" in labels_path.read_bytes()


def test_a_binary_area_mesh_gives_the_ascii_number(tmp_path):
    """Third review, major 6: points, faces, owner, neighbour and faceLabels written binary
    (`LSB;label=32;scalar=64`, the pinned image's) are read with `binary=True`, as the other
    solver-mesh readers read them, and give the ascii mesh's number exactly."""
    from courant.case.area_courant import area_courant

    ascii_case = _case(tmp_path / "ascii", "planeTransport")
    case = _case(tmp_path / "binary", "planeTransport")
    _binary_mesh(case)
    text = (case / LOG).read_text()
    want = area_courant(str(ascii_case), "surfactantFoam", text, pair=forks.V2406)
    got = area_courant(str(case), "surfactantFoam", text, pair=forks.V2406)
    assert got.why is None, got.why
    assert (got.per_second, got.mean_per_second, got.faces) == \
        (want.per_second, want.mean_per_second, want.faces)
    v, _ = _verify(case, "next")
    assert _said(v, "area Courant number", "computed", "largest 1 "), v.not_assessed


def test_a_courant_line_in_the_log_does_not_stop_the_computed_number(tmp_path):
    """Third review, gap (a): v2406's surfactantFoam prints no Courant number, so a log holding
    one (`Courant Number mean: 0.5 max: 1`) is not the solver's word on its step. The computed
    series is judged beside it, and the worse `cfl.max` kept: RM-45's deltaT x10 run is not
    accepted under next (it was, with the printed 1 alone)."""
    case = _case(tmp_path, "cfl_blowup")
    _edit(case / LOG, "Starting time loop\n",
          "Starting time loop\n\nCourant Number mean: 0.5 max: 1\n")
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.19"), (v.verdict, v.rule)
    cap = next(a for a in d.caps if a.code == "cfl.max")
    assert (cap.value, cap.threshold) == (10.0, 1.0)
    assert _said(v, "area Courant number", "computed", "10")


def test_a_coupled_area_patch_is_not_computed(tmp_path):
    """Third review, minor: a cyclic (or any coupled) faPatch's edges take their flux from faces
    on both sides, which this reader does not pair: not computed, so the time step is owed."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "cfl_blowup")
    _edit(case / "constant" / "finite-area" / "faMesh" / "faBoundary",
          "type            symmetry;\n        inGroups        1(symmetry);",
          "type            cyclic;\n        inGroups        1(cyclic);")
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.per_second is None and "coupled" in r.why, r
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.verdict, v.rule)


def test_a_compressed_faschemes_is_read_as_openfoam_opens_it(tmp_path):
    """Third review, minor: `system/finite-area/faSchemes.gz` with no plain file is the one the
    solver reads (`reads.plain_or_gz`): a steady one is declared steady, an Euler one is not."""
    import gzip

    from courant.case.area_courant import steady_area_march

    case = _case(tmp_path, "planeTransport")
    fa = case / "system" / "finite-area" / "faSchemes"
    assert not steady_area_march(str(case))
    _fa_schemes(case, "ddtSchemes\n{\n    default steadyState;\n}")
    fa.with_name("faSchemes.gz").write_bytes(gzip.compress(fa.read_bytes()))
    fa.unlink()
    assert steady_area_march(str(case))


# ---------------------------------------------------------------- fourth review (18 Dec 2026)
def _deck_step(case: Path, dt: str) -> None:
    """controlDict's `deltaT` set to `dt` after the run (the deck edited; the run's own records,
    `<time>/uniform/time` and the log, unchanged)."""
    import re

    cd = case / "system" / "controlDict"
    text = re.sub(r"\ndeltaT\s+[0-9.e+-]+;", f"\ndeltaT          {dt};", cd.read_text())
    assert f"deltaT          {dt};" in text
    cd.write_text(text)


def test_a_controldict_edited_after_the_run_does_not_shorten_the_step(tmp_path):
    """Fourth review, major 1: RM-45's deltaT x10 run with controlDict put back to deltaT 0.1
    after the run. `6/uniform/time` records the step the run took (deltaT 1, full precision):
    the largest step the run records is 1, so Co 10, not accepted under next. With no
    `uniform/time` at all the log's own step still holds it: times 1 to 6 over 6 steps, less half
    a unit of their printed place, at least 0.8, so Co 8. A `.gz` uniform/time is read as one."""
    import gzip

    from courant.case.area_courant import log_step
    from courant.watcher.parser import LogParser

    case = _case(tmp_path / "records", "cfl_blowup")
    _deck_step(case, "0.1")
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.19"), (v.verdict, v.rule)
    cap = next(a for a in d.caps if a.code == "cfl.max")
    assert (cap.value, cap.threshold) == (10.0, 1.0)
    assert _said(v, "area Courant number", "computed", "of 1.0", "6/uniform/time's deltaT")
    _the_default_is_next_and_1_0_x_accepts(case, v)

    gz = _case(tmp_path / "gz", "cfl_blowup")
    _deck_step(gz, "0.1")
    time = gz / "6" / "uniform" / "time"
    time.with_name("time.gz").write_bytes(gzip.compress(time.read_bytes()))
    time.unlink()
    v, d = _verify(gz, "next")
    assert next(a for a in d.caps if a.code == "cfl.max").value == 10.0, (v.verdict, v.rule)

    logged = _case(tmp_path / "log", "cfl_blowup")
    _deck_step(logged, "0.1")
    time = logged / "6" / "uniform" / "time"
    time.unlink()
    events = list(LogParser(run_id="t").parse_text((logged / LOG).read_text(), return_code=0))
    assert log_step(events) == pytest.approx(0.8)
    v, d = _verify(logged, "next")
    assert v.verdict != "accept", (v.verdict, v.rule)
    cap = next(a for a in d.caps if a.code == "cfl.max")
    assert (cap.value, cap.threshold) == (8.0, 1.0)
    assert _said(v, "the log's Time = values")


def _restart_at_3(case: Path) -> None:
    """RM-45's deltaT x10 run restarted at 3 under `adjustTimeStep yes`: `3/uniform/time` says
    deltaT 1 (the step `Time::setControls` takes), controlDict deltaT 0.1, the log's steps 4, 5,
    6; `6/uniform/time` removed, so the start's record alone says 1."""
    import re

    shutil.copytree(case / "0", case / "3")
    (case / "6" / "uniform" / "time").unlink()
    (case / "3" / "uniform").mkdir()
    (case / "3" / "uniform" / "time").write_text(
        "FoamFile { version 2.0; format ascii; class dictionary; location \"3/uniform\"; "
        "object time; }\nvalue 3;\nname \"3\";\nindex 3;\ndeltaT 1;\ndeltaT0 1;\n")
    _deck_step(case, "0.1")
    cd = case / "system" / "controlDict"
    cd.write_text(re.sub(r"\nstartTime\s+0;", "\nstartTime       3;", cd.read_text()))
    _before_end(cd, "adjustTimeStep yes;\nmaxCo 1;")
    log = case / LOG
    text = log.read_text().replace("Create mesh for time = 0\n", "Create mesh for time = 3\n")
    text = re.sub(r"Time = [123]\n.*?\n\n", "", text, flags=re.DOTALL)
    assert "Time = 3\n" not in text and "Time = 4\n" in text
    log.write_text(text)


def test_a_restart_under_adjust_time_step_takes_the_start_times_step(tmp_path):
    """Fourth review, major 1: v2406's `Time::setControls` reads `deltaT` from the start time's
    `uniform/time` on a restart when controlDict says `adjustTimeStep yes`. Restarted at 3 with
    `3/uniform/time` deltaT 1 and controlDict deltaT 0.1, the run took steps of 1 (Time = 4, 5,
    6); controlDict alone would give Co 1, the log alone at least 0.5. The start's record gives
    1: Co 10, not accepted."""
    case = _case(tmp_path, "cfl_blowup")
    _restart_at_3(case)
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.19"), (v.verdict, v.rule)
    cap = next(a for a in d.caps if a.code == "cfl.max")
    assert (cap.value, cap.threshold) == (10.0, 1.0)
    assert _said(v, "3/uniform/time's deltaT")


def _no_banner(case: Path) -> None:
    """The solver log as `-noBanner` writes it: no banner, no Exec line."""
    log = case / LOG
    text = log.read_text()
    log.write_text(text[text.index("Create time\n"):])


def test_the_case_reader_asks_the_verdicts_solver_rule(tmp_path):
    """Fourth review, major 2: a log written with `-noBanner` holds no Exec line, so the verdict
    names the solver by controlDict's `application` (`solvers.run_solver`); the case reader
    reads faSolution for that same solver. RM-45's `Cs` solved to 0.1 is not accepted under
    next (it was: faSolution was read only for an Exec line)."""
    from courant.case.solvers import run_solver

    case = _case(tmp_path, "loose_tolerance")
    _no_banner(case)
    text = (case / LOG).read_text()
    assert "Exec   :" not in text and "OpenFOAM" not in text
    assert run_solver(text, None, "surfactantFoam") == "surfactantFoam"
    assert run_solver(text, "pimpleFoam", "surfactantFoam") == "pimpleFoam"
    v, d = _verify(case, "next")
    assert v.verdict != "accept", (v.verdict, v.rule, [r.code for r in v.reasons])
    assert "solver.loose_tolerance" in _codes(d.caps) + _codes(v.reasons)
    _the_default_is_next_and_1_0_x_accepts(case, v)


def _empty_bound(case: Path) -> None:
    """`bound` an empty faPatch, with no `bound` entry in `Us` and no `setConstraintTypes`."""
    _edit(case / "constant" / "finite-area" / "faMesh" / "faBoundary",
          "type            symmetry;\n        inGroups        1(symmetry);",
          "type            empty;\n        inGroups        1(empty);")
    us = _us(case)
    text = us.read_text().replace('    #includeEtc "caseDicts/setConstraintTypes"\n', "")
    start, end = text.index("    bound\n"), text.index("}\n\n\n// ****")
    us.write_text(text[:start] + text[end:])
    assert "    bound\n" not in us.read_text() and "#includeEtc" not in us.read_text()


def test_an_empty_area_patch_with_no_velocity_entry_is_computed(tmp_path):
    """Fourth review, major 3: v2406's `readField` gives an empty patch `empty` with no entry,
    as the case reader's resolver does (`_foam_reader.resolved_entries`). `bound` made an empty
    faPatch, with no `bound` entry in `Us` and no `setConstraintTypes`: computed (Co 1), and the
    healthy tutorial stays accepted under next."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    _empty_bound(case)
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.why is None and r.per_second == pytest.approx(10.0, rel=1e-9), r
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [x.code for x in v.reasons]
    assert not d.caps


def _uncertain_inlets(case: Path) -> None:
    """The inlets' entries as `"inlet.*"` (the interior's speed), then `"(i)\\1nlet.*"` at 10x
    it: a pattern the matcher does not evaluate, tried first (the last added)."""
    us = _us(case)
    text = us.read_text()
    start, end = text.index("    inlet1\n"), text.index("    outlet\n")
    us.write_text(text[:start]
                  + '    "inlet.*"\n    {\n        type fixedValue;\n        value $internalField;'
                    '\n    }\n\n    "(i)\\1nlet.*"\n    {\n        type fixedValue;\n'
                    '        value uniform (0.5 0 0);\n    }\n\n' + text[end:])


def test_an_uncertain_pattern_bounds_the_patch_with_the_one_found(tmp_path):
    """Fourth review, major 3: the resolver's union (`resolved_entries(union=True)`): a pattern
    tried before the one found that the matcher does not evaluate (a backreference) may be the
    one v2406 takes, so its value bounds the patch too. Without the union the resolver answers
    nothing (the case reader's `_resolved` is unchanged)."""
    from courant.case._foam_reader import _resolved, resolved_entries

    a = {"type": "fixedValue", "value": "$internalField"}
    b = {"type": "fixedValue", "value": [0.5, 0, 0]}
    entries = [('"inlet.*"', a), ('"(i)\\1nlet.*"', b)]
    mesh = [("inlet1", "patch", frozenset())]
    assert resolved_entries(entries, mesh) is None and _resolved(entries, mesh) is None
    assert resolved_entries(entries, mesh, union=True) == \
        {"inlet1": [("fixedValue", a), ("fixedValue", b)]}

    case = _case(tmp_path, "planeTransport")
    _uncertain_inlets(case)
    v, d = _verify(case, "next")
    assert v.verdict != "accept", (v.verdict, v.rule)
    assert "cfl.max" in _codes(d.caps) + _codes(v.reasons)


_STRAY = "Starting time loop\n\nCourant Number mean: 0.05 max: 0.1\n"


def _stray_parallel(case: Path) -> None:
    """A parallel run (its ranks' meshes, which are not read: not computed) whose log holds a
    Courant line surfactantFoam never prints."""
    log = case / LOG
    log.write_text(log.read_text().replace("Exec   : surfactantFoam",
                                           "Exec   : surfactantFoam -parallel")
                   .replace("nProcs : 1", "nProcs : 2")
                   .replace("Starting time loop\n", _STRAY, 1))
    for k in range(2):
        shutil.copytree(case / "constant", case / f"processor{k}" / "constant")


def _stray_include(case: Path) -> None:
    """An `#include` in `Us` (not followed: not computed) and a stray Courant line in the log."""
    _edit(case / LOG, "Starting time loop\n", _STRAY)
    us = _us(case)
    text = us.read_text()
    start, end = text.index("    inlet1\n"), text.index("    outlet\n")
    us.write_text(text[:start] + '    #include "inletBCs"\n\n' + text[end:])
    (case / "0" / "finite-area" / "inletBCs").write_text(
        "inlet1 { type fixedValue; value uniform (0.05 0 0); }\n"
        "inlet2 { type fixedValue; value uniform (0.05 0 0); }\n")


@pytest.mark.parametrize("edit", [_stray_parallel, _stray_include])
def test_a_stray_courant_line_does_not_stand_for_an_uncomputed_area_number(tmp_path, edit):
    """Fourth review, minor (a): v2406's surfactantFoam prints no Courant number, so a line in its
    log is not the solver's. Where the area number is not computed (a parallel run; an
    `#include` in `Us`), the time step is owed whatever line the log holds: insufficient,
    VER-5.17, under next."""
    case = _case(tmp_path, "planeTransport")
    edit(case)
    v, _ = _verify(case, "next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.verdict, v.rule)
    assert any("time step" in m for m in _doc(v)["coverage"]["reading"]["missing"])
    assert _said(v, "time step was not judged")


def test_an_area_entry_never_writes_over_an_fvsolution_entry(monkeypatch):
    """Fourth review, minor (c): `_area_solvers` puts each faSolution entry under the first key
    no entry holds. fvSolution holding both `Cs` and `faSolution/Cs` keeps both, and
    faSolution's `Cs` goes under `faSolution/Cs #2`."""
    from courant.case import _foam_reader

    volume, named, area = object(), object(), object()
    monkeypatch.setattr(_foam_reader, "_solver_entries", lambda fa: {"Cs": area})
    data = {"linear_solvers": {"Cs": volume, "faSolution/Cs": named}}
    _foam_reader._area_solvers(data, None)
    assert data["linear_solvers"] == {"Cs": volume, "faSolution/Cs": named,
                                      "faSolution/Cs #2": area}
    data = {"linear_solvers": {"Cs": volume}}
    _foam_reader._area_solvers(data, None)
    assert data["linear_solvers"] == {"Cs": volume, "faSolution/Cs": area}
    data = {}
    _foam_reader._area_solvers(data, None)
    assert data["linear_solvers"] == {"Cs": area}


# ---------------------------------------------------------------- fifth review (18 Dec 2026)
#: inlet1's `Us` entry as types whose patch value v2406 does not take from `value`
#: (`*FaPatchField.C`'s dictionary constructors): `refValue*edgeNormals`, the face's value plus
#: `gradient/deltaCoeffs`, and the mix of `refValue` and `refGradient` by `valueFraction`.
NOT_FROM_VALUE = {
    "edgeNormalFixedValue": "inlet1 { type edgeNormalFixedValue; refValue uniform -1; "
                            "value $internalField; }\n",
    "fixedGradient": "inlet1 { type fixedGradient; gradient uniform (100 0 0); "
                     "value $internalField; }\n",
    "mixed": "inlet1 { type mixed; refValue uniform (5 0 0); refGradient uniform (0 0 0); "
             "valueFraction uniform 1; value $internalField; }\n",
}


def _inlet1(case: Path, entry: str) -> None:
    """inlet1's entry in `0/finite-area/Us` replaced by `entry`."""
    us = _us(case)
    text = us.read_text()
    start, end = text.index("    inlet1\n"), text.index("    inlet2\n")
    us.write_text(text[:start] + "    " + entry + "\n" + text[end:])


@pytest.mark.parametrize("kind", sorted(NOT_FROM_VALUE))
def test_a_patch_whose_velocity_is_not_its_value_is_not_computed(tmp_path, kind):
    """Fifth review, item 1: `_bound` took a faPatch's `value` for every type, but v2406's
    edgeNormalFixedValue (`refValue*edgeNormals`: -1 m/s along the edge normal, 20x the flow),
    fixedGradient and mixed set their patch value from other entries and never read `value`.
    The number is not computed for them, so the time step is owed: not accepted under next; the
    default gives next's verdict from 1.1.0; 1.0.x's accepted it."""
    from courant.case.area_courant import area_courant

    case = _case(tmp_path, "planeTransport")
    _inlet1(case, NOT_FROM_VALUE[kind])
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.per_second is None and kind in r.why and "inlet1" in r.why, r.why
    v, _ = _verify(case, "next")
    assert v.verdict != "accept", (kind, v.verdict, v.rule)
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (kind, v.verdict, v.rule)
    assert _said(v, "time step was not judged")
    _the_default_is_next_and_1_0_x_accepts(case, v)


def test_the_types_that_take_their_value_or_the_face_still_compute(tmp_path):
    """The other side of item 1: the tutorial (fixedValue `value $internalField`, zeroGradient,
    symmetry) still computes 10 per second, Co 1 at its 0.1, and is accepted under next. A
    zeroGradient patch takes the face's own velocity (`extrapolateInternal`), whatever `value`
    it writes: 5 m/s written on outlet does not move the number. A fixedValue written 0.5 m/s
    on inlet1 is its patch field and raises it."""
    from courant.case.area_courant import _bound, area_courant

    case = _case(tmp_path, "planeTransport")
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.why is None and r.per_second == pytest.approx(10.0, rel=1e-9)
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6") and not d.caps
    assert _said(v, "area Courant number", "computed", "largest 1 ")

    us = _us(case)
    us.write_text(us.read_text().replace("        type        zeroGradient;\n",
                                         "        type        zeroGradient;\n"
                                         "        value       uniform (5 0 0);\n", 1))
    r = area_courant(str(case), "surfactantFoam", (case / LOG).read_text(), pair=forks.V2406)
    assert r.why is None and r.per_second == pytest.approx(10.0, rel=1e-9)

    internal = np.zeros((1, 3))
    assert _bound({"type": "fixedValue", "value": [0.5, 0, 0]}, internal, "Us", "p")[0] \
        .tolist() == [[0.5, 0.0, 0.0]]
    assert _bound({"type": "inletOutlet", "inletValue": [9, 0, 0]}, internal, "Us", "p") == []
    assert _bound({"type": "calculated"}, internal, "Us", "p") == []
    for kind in ("uniformFixedValue", "fixedValue", "wedge", "codedFixedValue"):
        with pytest.raises(Exception, match=kind):
            _bound({"type": kind, "uniformValue": [9, 0, 0]}, internal, "Us", "p")


def _step_changes(case: Path) -> list[str]:
    """RM-45's deltaT x10 run with its step cut mid-run (`runTimeModifiable`): Time = 1 to 5 at
    deltaT 1, then 5.01 to 6 at 0.01, as `Info` prints them; controlDict and `6/uniform/time`
    say 0.01, the step in force at the end. Returns the printed times."""
    import re

    _deck_step(case, "0.01")
    time = case / "6" / "uniform" / "time"
    time.write_text(re.sub(r"\ndeltaT(0?)\s+1;", r"\ndeltaT\1 0.01;", time.read_text()))
    assert "deltaT          1;" not in time.read_text()
    log = case / LOG
    text = log.read_text()
    block = text[text.index("Time = 6\n"):text.index("\nEnd\n") + 1]
    late = [f"{round(5 + k / 100, 2):.6g}" for k in range(1, 101)]
    text = text.replace(block, "".join(block.replace("Time = 6\n", f"Time = {t}\n")
                                       for t in late))
    log.write_text(text)
    return ["1", "2", "3", "4", "5", *late]


def test_a_larger_early_step_is_not_hidden_by_the_mean(tmp_path):
    """Fifth review, item 2: the mean of the log's steps hid a larger early one. Steps of 1 to
    t = 5, then 0.01 to 6, controlDict and `6/uniform/time` both 0.01: the mean of the 104 steps
    is under 0.05 (Co 0.5, accepted), but the step from 1 to 2 is at least 1 less one unit of
    the printed place (3 significant digits, 0.01): 0.99, Co 9.9, not accepted under next."""
    from courant.case.area_courant import log_step
    from courant.watcher.parser import LogParser

    case = _case(tmp_path, "cfl_blowup")
    printed = _step_changes(case)
    events = list(LogParser(run_id="t").parse_text((case / LOG).read_text(), return_code=0))
    times = [e.payload.time for e in events if getattr(e.payload, "time", None) is not None]
    assert [f"{t:.6g}" for t in dict.fromkeys(times)] == printed
    assert (6 - 1) / (len(printed) - 1) < 0.05
    assert log_step(events) == pytest.approx(0.99)
    v, d = _verify(case, "next")
    assert v.verdict != "accept", (v.verdict, v.rule)
    cap = next(a for a in d.caps if a.code == "cfl.max")
    assert (cap.value, cap.threshold) == (9.9, 1.0)
    assert _said(v, "the log's Time = values")
    _the_default_is_next_and_1_0_x_accepts(case, v)


def test_each_steps_bound_is_a_lower_bound_of_that_step(tmp_path):
    """Item 2's bound never exceeds a step taken: the late restart (true step 0.015, printed
    1000.01, 1000.03, ...: differences 0.01 and 0.02) bounds each pair by its difference less
    0.01, at most 0.015, and stays accepted (`test_a_late_restart_takes_each_step_from_
    controldict`); times printed to the place of their step (1 ... 6) still give the mean's
    0.8."""
    from courant.case.area_courant import log_step
    from courant.watcher.parser import LogParser

    case = _case(tmp_path, "planeTransport")
    _restarted(case, speed=0.328, dt=0.015)
    events = list(LogParser(run_id="t").parse_text((case / LOG).read_text(), return_code=0))
    assert 0 < log_step(events) <= 0.015
    blown = _case(tmp_path / "blown", "cfl_blowup")
    events = list(LogParser(run_id="t").parse_text((blown / LOG).read_text(), return_code=0))
    assert log_step(events) == pytest.approx(0.8)


def test_the_area_bar_asks_the_verdicts_solver_rule(tmp_path, monkeypatch):
    """Fifth review, item 3: `cfl.max`'s area bar named the solver by the log's Exec line, else
    controlDict's `application`, skipping the caller's hint, which the verdict's solver takes
    between them (`solvers.run_solver`). The context now carries the hint and asks the one
    rule (`CheckContext.solver`)."""
    from courant.case.config import CaseConfig
    from courant.case.solvers import run_solver
    from courant.diagnosis import checkers
    from courant.watcher.parser import LogParser

    case = _case(tmp_path, "cfl_blowup")
    _no_banner(case)
    text = (case / LOG).read_text()
    events = list(LogParser(run_id="t").parse_text(text, return_code=0))
    config = CaseConfig.from_foam(str(case), pair=forks.V2406).model_copy(
        update={"solver": "pimpleFoam"})                # controlDict's application, as written
    asked: list[str | None] = []
    real = checkers.area_fixed_step
    monkeypatch.setattr(checkers, "area_fixed_step",
                        lambda solver, *, pair: asked.append(solver) or real(solver, pair=pair))
    for hint in ("surfactantFoam", None):
        ctx = checkers.CheckContext(run_id="t", events=events, config=config, log_text=text,
                                    checks="next", pair=forks.V2406,
                                    computed_courant=((10.0, 6.0),), solver_hint=hint)
        assert ctx.solver == run_solver(text, hint, "pimpleFoam")
        found = checkers.CourantChecker().run(ctx)
        if hint:
            assert next(f for f in found if f.id == "cfl.max").threshold == 1.0
    assert asked == ["surfactantFoam", "pimpleFoam"]
