"""TRD APL-17 (T-FA-MESH): the volume-mesh rules of practice (`mesh.aspect_ratio`,
`mesh.non_orthogonality`, `mesh.skewness`) neither decide nor cap when the solver the log's Exec
line names solves only on the finite-area mesh, a set generated from the solvers' sources; behind
`--checks next` (`mesh.finite_area`) until GATE-26 is met.

The fixture `tests/fixtures/fa_mesh/sphereTransport` is v2406's own tutorial
`finiteArea/sphereSurfactantFoam/sphereTransport` as run in `opencfd/openfoam-default:2406`
(17 Dec 2026, `Allrun`: makeFaMesh, then sphereSurfactantFoam to t = 6): `0/`, the last time `6/`,
the shipped carrier mesh `constant/polyMesh`, `system/` and the solver's log, its Host and Case
lines blanked. The carrier mesh is a solid ball (1,600 hexahedra, total volume 4.1439, one
600-face `outer` patch), not a zero-thickness shell. checkMesh, run once on it in the same image
(`tests/fixtures/fa_mesh/sphereTransport.checkMesh.log`, kept outside the case so no reader sees
it), gives a max aspect ratio of 1.64112, non-orthogonality 30.1648 and skewness 0.421625, all OK.
Courant's polyMesh reading (`mesh.aspect_ratio.polymesh`, VER-7a) gives 3.14e100, which RRD
RM-43's re-judge capped at insufficient (research/notes/unseen-nonaccept-2026-12-16/PLAN.md §2,
fix 4). The cause is a reader defect, not the mesh: the shipped `neighbour` (written by v2012)
holds 5,100 entries, one per face, the 600 boundary faces padded with -1, and OpenFOAM shrinks
that padding on reading (v2406 `polyMeshInitMesh.C`, "For backward compatibility ... shrink to
remove the -1s padding"); Courant's reader keeps it, so the 600 boundary faces also count as
faces of cell 1,599 (index -1), whose volume reads -4.14 and is floored at ROOTVSMALL. This node
does not fix that reader; its own condition is about which solver ran, and holds whatever the
mesh reading gives. T-NEIGHBOUR-PAD (TRD VER-41) fixes the reader behind its own switch,
`mesh.neighbour_padding`; under `next` the mesh then reads checkMesh's 1.64 and the rule has
nothing to set aside. The two verdict tests that show the condition acting on the 3.14e100
reading turn that one switch off (`_with_the_padding_kept`), so they still test this node's
condition and nothing else (tests/unit/test_neighbour_pad.py holds the reader's side).
"""

from __future__ import annotations

import gzip
import json
import shutil
from pathlib import Path

import pytest

from courant import forks
from courant.case import solvers
from courant.verify import applicability as ap
from courant.verify import checks, kinds

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "tests" / "fixtures" / "fa_mesh" / "sphereTransport"
LOG = "log.sphereSurfactantFoam"
CORPUS = ROOT / "certification" / "corpus"
SWITCH = "mesh.finite_area"
V2512, V2606, V2412 = (forks.Pair("esi", v) for v in ("v2512", "v2606", "v2412"))
#: Tier 1b ESI pairs whose tables are packaged since T-VER-TABLES-WIRE-1B (18 Dec 2026).
V2312, V2506 = (forks.Pair("esi", v) for v in ("v2312", "v2506"))
#: An ESI pair with no generated table (tier 2, never scanned). ESI v2412 was that pair until
#: T-VER-TABLES-WIRE-V2412 packaged its table (17 Dec 2026), then ESI v2312 until
#: T-VER-TABLES-WIRE-1B packaged v2312's and v2506's (18 Dec 2026).
V2306 = forks.Pair("esi", "v2306")
#: The ESI pairs with a packaged table of their own (`solvers.PACKAGED_TABLES`).
OWN = (V2312, V2412, V2506, V2512, V2606)
FINITE_AREA = {"liquidFilmFoam", "sphereSurfactantFoam", "surfactantFoam"}
VOLUME_MESH_RULES = {"mesh.aspect_ratio", "mesh.non_orthogonality", "mesh.skewness"}


def _scan(pair) -> dict:
    name = "v2406.json" if pair == forks.V2406 else f"esi-{pair.version}.json"
    return json.loads((ROOT / "tests" / "fixtures" / "solvers" / name).read_text())


def _verify(case: Path, mode: str):
    from courant.verify.ingest import from_path
    from courant.verify.pipeline import decide_inputs

    return decide_inputs(from_path(case, checks=mode))


def _copy(tmp_path: Path, exec_as: str | None = None) -> Path:
    """The sphereTransport case, its log's Exec line naming `exec_as` when given."""
    case = tmp_path / "sphereTransport"
    shutil.copytree(CASE, case)
    if exec_as is not None:
        log = case / LOG
        text = log.read_text()
        assert "Exec   : sphereSurfactantFoam\n" in text
        log.write_text(text.replace("Exec   : sphereSurfactantFoam\n", f"Exec   : {exec_as}\n"))
    return case


def _codes(items) -> list[str]:
    return [i.code for i in items]


def _with_the_padding_kept(monkeypatch) -> None:
    """`mesh.neighbour_padding` (VER-41) off under every mode: the carrier mesh reads 3.14e100,
    the reading this node's condition was built on (the module docstring)."""
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": False
                        if name == checks.NEIGHBOUR_PADDING else real(name, mode))


# ---------------------------------------------------------------- the generated set
def test_the_finite_area_set_is_the_scans_finiteArea_directory():
    """Criterion 1: every pair's set is the solvers its scan places under
    `applications/solvers/finiteArea`; v2406's typed constant is its scan's."""
    for pair in (forks.V2406, *OWN):
        scan = _scan(pair)["solvers"]
        assert {n for n, f in scan.items() if f["dir"].split("/")[0] == "finiteArea"} \
            == FINITE_AREA, pair
    assert solvers.V2406_FINITE_AREA == FINITE_AREA
    assert solvers._V2406_TABLES.finite_area == solvers.V2406_FINITE_AREA
    assert solvers._tables_from(_scan(forks.V2406)).finite_area == solvers.V2406_FINITE_AREA
    for pair in OWN:
        assert solvers._GENERATED[tuple(pair)].finite_area == FINITE_AREA, pair


def test_the_lookup_answers_by_pair_and_says_not_known():
    """Criterion 2: True for the three, False for a volume solver the table holds, None for a
    solver it does not hold and for every solver of a pair with no table (APL-8)."""
    with forks.by_pair(True):
        for pair in (forks.V2406, *OWN):
            for name in FINITE_AREA:
                assert solvers.solves_on_area_only(name, pair=pair) is True, (pair, name)
            for name in ("icoFoam", "pimpleFoam", "interFoam", "buoyantPimpleFoam"):
                assert solvers.solves_on_area_only(name, pair=pair) is False, (pair, name)
            assert solvers.solves_on_area_only("myFoam", pair=pair) is None
            assert solvers.solves_on_area_only(None, pair=pair) is None
        for pair in (V2306, None):
            assert solvers.solves_on_area_only("sphereSurfactantFoam", pair=pair) is None


# ---------------------------------------------------------------- the condition
def _subject(log_text: str | None, mode: str = "next", solver: str | None = None) -> ap.Subject:
    return ap.Subject(fingerprint=None, log_text=log_text, checks=mode, solver=solver)


def test_the_switch_is_registered_off_by_default():
    """Criterion 4: a NEXT name tagged "1.1.0" (a name added after 1.0.0), off under the default
    and under 0.8.0."""
    assert checks.FA_MESH == SWITCH and checks.NEXT[SWITCH] == "1.1.0"
    assert not checks.enabled(SWITCH) and not checks.enabled(SWITCH, "0.8.0")
    assert checks.enabled(SWITCH, "next")
    text = (CASE / LOG).read_text()
    for mode in ("default", "0.8.0"):
        assert ap.volume_mesh_solved(_subject(text, mode))[0] is True, mode


def test_the_condition_reads_the_logs_exec_not_the_case():
    """Criterion 3: the log's Exec line decides; the verdict's solver (the controlDict's
    `application`) does not."""
    text = (CASE / LOG).read_text()
    ok, why = ap.volume_mesh_solved(_subject(text, solver="icoFoam"))
    assert ok is False and "sphereSurfactantFoam" in why and "finite-area" in why
    pimple = text.replace("Exec   : sphereSurfactantFoam\n", "Exec   : pimpleFoam\n")
    assert ap.volume_mesh_solved(_subject(pimple, solver="sphereSurfactantFoam"))[0] is True
    # A log written by makeFaMesh then the solver: the solver's Exec is the one read.
    both = text.replace("Exec   : sphereSurfactantFoam\n", "Exec   : makeFaMesh\n", 1) + text
    assert ap.volume_mesh_solved(_subject(both))[0] is False


def test_a_volume_solvers_exec_anywhere_in_the_log_keeps_the_rules():
    """The review of a283bf3e: a log written by a volume solver and then a finite-area one
    (`(icoFoam; sphereSurfactantFoam) > log.run`) holds a solve on the volume mesh, so the rules
    apply, whichever comes last; only a log whose every solver Exec is finite-area-only lifts
    them."""
    text = (CASE / LOG).read_text()
    ico = text.replace("Exec   : sphereSurfactantFoam\n", "Exec   : icoFoam\n")
    for log in (ico + text, text + ico):
        ok, why = ap.volume_mesh_solved(_subject(log, solver="sphereSurfactantFoam"))
        assert ok is True and "finite-area" not in why
    surf = text.replace("Exec   : sphereSurfactantFoam\n", "Exec   : surfactantFoam\n")
    ok, why = ap.volume_mesh_solved(_subject(text + surf))
    assert ok is False and "sphereSurfactantFoam, surfactantFoam" in why


def test_a_volume_solver_then_a_finite_area_solver_keeps_the_fault_rejected(tmp_path):
    """The review of a283bf3e's failure scenario: the Courant Test's icoFoam aspect-ratio fault
    with sphereSurfactantFoam's output appended to its log stays rejected on
    `mesh.aspect_ratio` under `next`."""
    from courant.verify.ingest import from_path
    from courant.verify.pipeline import decide_inputs

    sid = "icoFoam_cavity__extreme_aspect_ratio"
    log = tmp_path / f"{sid}.log"
    log.write_text(gzip.decompress((CORPUS / f"{sid}.log.gz").read_bytes()).decode()
                   + (CASE / LOG).read_text())
    v, d = decide_inputs(from_path(log, CORPUS / f"{sid}.case.json", checks="next"))
    assert v.verdict == "reject" and "mesh.aspect_ratio" in [r.code for r in v.reasons]
    assert "mesh.aspect_ratio" in _codes(d.decided)


def test_checkmesh_on_the_carrier_mesh_and_the_padded_neighbour():
    """The fixture's mesh as OpenFOAM reads it: checkMesh's own figures (committed, run once in
    `opencfd/openfoam-default:2406`), and the backward-compatible `neighbour` padding
    (`polyMeshInitMesh.C`) behind Courant's 3.14e100 (the module docstring)."""
    cm = (CASE.parent / "sphereTransport.checkMesh.log").read_text()
    for line in ("Exec   : checkMesh", "cells:            1600", "Max aspect ratio = 1.64112 OK.",
                 "Total volume = 4.1439.", "Max skewness = 0.421625 OK.",
                 "Mesh non-orthogonality Max: 30.1648"):
        assert line in cm, line
    from courant.case.polymesh import read_labels

    poly = CASE / "constant" / "polyMesh"
    owner = read_labels(poly / "owner.gz")
    neighbour = read_labels(poly / "neighbour.gz")
    assert len(neighbour) == len(owner) == 5100
    assert int((neighbour == -1).sum()) == 600 and (neighbour[:4500] >= 0).all()


def test_no_log_or_no_solver_exec_keeps_the_rules():
    """Criterion 3 and D10: no log, a log with no Exec line, or one naming only a utility, and
    the rules apply."""
    text = (CASE / LOG).read_text()
    no_exec = "\n".join(ln for ln in text.splitlines() if not ln.startswith("Exec"))
    utility = text.replace("Exec   : sphereSurfactantFoam\n", "Exec   : makeFaMesh\n")
    for log in (None, "", no_exec, utility):
        assert ap.volume_mesh_solved(_subject(log, solver="sphereSurfactantFoam"))[0] is True


def test_only_the_three_volume_mesh_rules_get_the_condition():
    """Criterion 8: the condition is the own condition of the three volume-mesh rules and of no
    other entry; with it false they neither apply nor cap, and `mesh.negative_volume`, a law,
    still applies."""
    held = {i for i, c in ap._OWN_CONDITIONS.items() if c is ap._volume_mesh_solved}
    assert held == VOLUME_MESH_RULES
    s = _subject((CASE / LOG).read_text())
    for code in VOLUME_MESH_RULES:
        entry = ap.BY_ID[code]
        assert entry.kind == kinds.PRACTICE
        ok, why = entry.applies(s)
        assert ok is False and "finite-area" in why, code
        assert ap.capped(entry, s) is False, code
    assert ap.BY_ID["mesh.negative_volume"].applies(s)[0] is True


# ---------------------------------------------------------------- the verdicts
def test_the_real_sphere_transport_run_flips_only_under_next(tmp_path, monkeypatch):
    """Criterion 5: the real run. Under `next` the aspect ratio neither decides nor caps, and
    the run is accepted; under the default and under 0.8.0 nothing moves. On the 3.14e100
    reading (`_with_the_padding_kept`), so the abstention is this node's condition's."""
    _with_the_padding_kept(monkeypatch)
    case = _copy(tmp_path)
    v, d = _verify(case, "next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [r.code for r in v.reasons]
    assert "mesh.aspect_ratio" not in _codes(d.caps) and "mesh.aspect_ratio" not in _codes(
        d.decided)
    why = {i.code: i.reason for i in d.abstained}
    assert "finite-area" in why["mesh.aspect_ratio"]

    v, d = _verify(case, "default")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.19")
    assert _codes(d.caps) == ["mesh.aspect_ratio"]
    v, _ = _verify(case, "0.8.0")
    assert (v.verdict, v.rule) == ("reject", "VER-5.4")
    assert [r.code for r in v.reasons] == ["mesh.aspect_ratio"]


def test_the_carrier_mesh_under_a_volume_solvers_log_still_caps(tmp_path, monkeypatch):
    """Criterion 6: the same mesh with a pimpleFoam log (the controlDict still names
    sphereSurfactantFoam) keeps the cap under `next`, on the 3.14e100 reading
    (`_with_the_padding_kept`)."""
    _with_the_padding_kept(monkeypatch)
    case = _copy(tmp_path, exec_as="pimpleFoam")
    assert "application         sphereSurfactantFoam;" in (case / "system" / "controlDict").read_text()
    ok, why = ap.volume_mesh_solved(_subject((case / LOG).read_text()))
    assert ok is True and "finite-area" not in why
    v, d = _verify(case, "next")
    assert v.verdict != "accept"
    # Kept because a volume solver ran; not a claim that its value is right (the module
    # docstring: checkMesh gives 1.64112, Courant's reader 3.14e100).
    assert "mesh.aspect_ratio" in _codes(d.caps) + _codes(d.decided)
    assert "finite-area" not in {i.code: i.reason for i in d.abstained}.get("mesh.aspect_ratio", "")


def test_the_icofoam_aspect_ratio_fault_is_still_rejected(tmp_path):
    """Criterion 7: the Courant Test's committed icoFoam fault is rejected on
    `mesh.aspect_ratio` under `next`: its log names icoFoam."""
    from courant.verify.ingest import from_path
    from courant.verify.pipeline import decide_inputs

    sid = "icoFoam_cavity__extreme_aspect_ratio"
    log = tmp_path / f"{sid}.log"
    log.write_text(gzip.decompress((CORPUS / f"{sid}.log.gz").read_bytes()).decode())
    v, d = decide_inputs(from_path(log, CORPUS / f"{sid}.case.json", checks="next"))
    assert v.verdict == "reject" and "mesh.aspect_ratio" in [r.code for r in v.reasons]
    assert "mesh.aspect_ratio" in _codes(d.decided)


@pytest.mark.parametrize("pair", OWN, ids=[p.version for p in OWN])
def test_the_condition_reads_the_pairs_own_table(pair):
    """The set is read through the run's pair (APL-8), as the verdict reads it (under
    `solvers.by_pair`): on v2312, v2412, v2506, v2512 and v2606 their own tables give the same
    three; on a pair with no table nothing is set aside."""
    text = (CASE / LOG).read_text()

    class Config:
        def __init__(self, p):
            self.pair = p

    with forks.by_pair(True):
        for p, want in ((pair, False), (V2306, True)):
            s = ap.Subject(fingerprint=None, log_text=text, checks="next", config=Config(p))
            assert ap.volume_mesh_solved(s)[0] is want, p
