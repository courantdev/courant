"""TRD REP-9 (T-CRED-REPORT, G-UNIT-CRED-REPORT): a report section maps the verdict's evidence
onto NASA-STD-7009B, ASME V&V 20 and V&V 40, EASA CM-S-014 (draft) B.4 and Sandia PCMM, with a
placard when the case lies outside the measured envelope. It moves no verdict.

Behind `report.credibility` (`--checks next`, tagged "1.1.0"). Real runs: the committed corpus
(31 runs), the monitored case directories (6) and the real OpenFOAM fixtures `duct/converged`
(zone 2). The one constructed input is an abstention moved into a real verdict's coverage
(`test_an_abstained_check_is_named_on_its_row`).
"""

from __future__ import annotations

import fnmatch
import json
import re
from html import escape
from pathlib import Path

import pytest

from courant.verify import checks, credibility, kinds, render_markdown, render_text, verify_path
from courant.verify.html import render_html
from courant.verify.render import _md_name
from courant.verify.verdict2 import load_verdict

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"
RUNS = sorted(p.name[: -len(".log.gz")] for p in CORPUS.glob("*.log.gz"))
MONITORED = sorted(p for p in (ROOT / "certification" / "monitored").iterdir() if p.is_dir())
PITZ = ROOT / "certification" / "monitored" / "simpleFoam_pitzDaily__shipped"
DUCT = ROOT / "tests" / "fixtures" / "real_openfoam" / "duct" / "converged"
CAVITY = "icoFoam_cavity__healthy"

STANDARDS = {"NASA-STD-7009B", "ASME V&V 20", "ASME V&V 40", "EASA CM-S-014 (draft) B.4",
             "Sandia PCMM"}
#: Words the claims rule keeps out: Courant measures; it is not compliant, certified, endorsed,
#: approved, accredited or qualified under any of these standards.
FORBIDDEN = re.compile(r"complian|certif|endors|approv|accredit|qualif|v2406|2406",
                       re.IGNORECASE)


@pytest.fixture(scope="module")
def pitz():
    return verify_path(PITZ, checks="next")


def _row(v, standard: str, item: str):
    found = [r for r in v.credibility.rows if r.standard == standard and r.item.startswith(item)]
    assert len(found) == 1, (standard, item, [r.item for r in v.credibility.rows])
    return found[0]


# ---------------------------------------------------------------- the switch
def test_the_switch_is_registered_for_1_1_0_and_off_by_default():
    from tests.conftest import NEXT_AFTER_100

    assert checks.REPORT_CREDIBILITY == "report.credibility"
    assert checks.NEXT[checks.REPORT_CREDIBILITY] == "1.1.0"
    assert NEXT_AFTER_100[checks.REPORT_CREDIBILITY] == "1.1.0"
    assert not checks.enabled(checks.REPORT_CREDIBILITY)
    assert checks.enabled(checks.REPORT_CREDIBILITY, "next")


def test_the_default_verdict_and_version_1_carry_no_section(pitz):
    default = verify_path(PITZ)
    assert default.credibility is None and '"credibility"' not in default.to_json()
    assert "CREDIBILITY" not in render_text(default)
    assert "credibility" not in render_html(default).lower()
    assert pitz.credibility is not None
    assert '"credibility"' not in pitz.to_v1().to_json()
    assert pitz.to_v1().to_json() == verify_path(PITZ, checks="next").to_v1().to_json()


# ---------------------------------------------------------------- the table
def test_the_crosswalk_is_one_table_over_the_five_standards():
    rows = credibility.CROSSWALK
    assert len(rows) == 25
    assert {r.standard for r in rows} == STANDARDS
    assert len({(r.standard, r.item) for r in rows}) == len(rows)
    for r in rows:
        assert r.item and r.limit, r
        for pattern in r.evidence:
            if pattern in (credibility.ZONE, credibility.SPEC):
                continue
            ids = [e.id.split("@")[0] for e in kinds.REGISTRY]
            assert any(fnmatch.fnmatchcase(i, pattern) for i in ids) or any(
                fnmatch.fnmatchcase(i.replace("<field>", "x"), pattern) for i in ids), pattern


def test_no_row_claims_more_than_measured():
    """The claims rule, on the table itself, the placards' words and the mapping sentence."""
    said = [credibility.MAPPING, credibility.PLACARD_ZONE2, credibility.PLACARD_ZONE3,
            credibility.HEADING]
    for r in credibility.CROSSWALK:
        said += [r.standard, r.item, r.limit]
    bad = [s for s in said if FORBIDDEN.search(s)]
    assert bad == []


# ---------------------------------------------------------------- measured or not, real runs
def test_zone_1_pitzdaily_rows(pitz):
    cred = pitz.credibility
    assert pitz.coverage.zone == 1 and cred.placard is None
    m = _row(pitz, "EASA CM-S-014 (draft) B.4", "Iterative convergence")
    assert m.status == credibility.STATUS_MEASURED and "convergence.residual@steady" in m.evidence
    assert _row(pitz, "EASA CM-S-014 (draft) B.4", "Conservation").evidence == (
        "conservation.continuity",)
    for standard, item in (("EASA CM-S-014 (draft) B.4", "Grid convergence"),
                           ("EASA CM-S-014 (draft) B.4", "Mesh quality"),
                           ("EASA CM-S-014 (draft) B.4", "First cell height"),
                           ("ASME V&V 40", "Discretisation error"),
                           ("NASA-STD-7009B", "[M&S 33]")):
        r = _row(pitz, standard, item)
        assert r.status == credibility.STATUS_NOT_MEASURED and r.evidence == (), r
    zone = _row(pitz, "NASA-STD-7009B", "[M&S 26]")
    assert zone.status == credibility.STATUS_MEASURED and zone.evidence == ("applicability zone 1",)
    # V&V 20's items are numbers Courant does not compute: none is measured.
    assert {r.status for r in cred.rows if r.standard == "ASME V&V 20"} == {credibility.STATUS_NOT_MEASURED}
    # PCMM's solution verification rests on every check that decided.
    sver = _row(pitz, "Sandia PCMM", "Solution verification")
    assert set(sver.evidence) == {credibility.named(i.code, i.bar) for i in pitz.coverage.decided}
    # The use-error row: no specification, so only the set-up checks count. None fired, and they
    # read the case configuration, so the row is measured by that read (review of T-CRED-REPORT,
    # M1: a clean read is not "not measured"); the note says no specification was given.
    use = _row(pitz, "ASME V&V 40", "Use error")
    assert use.status == credibility.STATUS_MEASURED
    assert use.evidence == ("the case configuration read",)
    assert "No specification was given." in use.note
    # No log.checkMesh in this case: the mesh row says so, in the verdict's own words.
    from courant.verify import sentences
    assert sentences.NO_MESH in pitz.not_assessed
    assert sentences.NO_MESH in _row(pitz, "EASA CM-S-014 (draft) B.4", "Mesh quality").note


def test_every_measured_row_names_a_decided_check_and_no_other(pitz):
    """Evidence is a decided check, the zone, or, on a row of finding-only checks
    (`Item.reads`), the input they read in `READS`' words: nothing else."""
    decided = {credibility.named(i.code, i.bar) for i in pitz.coverage.decided}
    reads = {r.item: credibility.READS[r.reads][0] for r in credibility.CROSSWALK if r.reads}
    for r in pitz.credibility.rows:
        assert (r.status == credibility.STATUS_MEASURED) == bool(r.evidence)
        allowed = decided | {"applicability zone 1"} | ({reads[r.item]} if r.item in reads else set())
        assert set(r.evidence) <= allowed, r


def test_zone_2_duct_has_the_placard():
    v = verify_path(DUCT, checks="next")
    assert v.coverage.zone == 2 and v.verdict == "accept"
    assert v.credibility.placard == (
        "Outside the measured envelope: application rhoSimpleFoam is no measured kind's. This "
        "kind of case is not one Courant's error rates were measured on.")
    assert _row(v, "NASA-STD-7009B", "[M&S 26]").evidence == ("applicability zone 2",)
    assert _row(v, "EASA CM-S-014 (draft) B.4", "Conservation").evidence == (
        "conservation.continuity", "conservation.mass_flux")


def test_zone_3_has_the_placard():
    """A committed run Courant did not read whole (zone 3): hotRoom's crashed `cfl_blowup`, whose
    reject on evidence outlives it. The placard names what the reading missed."""
    sid = "buoyantPimpleFoam_hotRoom__cfl_blowup"
    v = verify_path(CORPUS / f"{sid}.log.gz", CORPUS / f"{sid}.case.json", checks="next")
    assert v.coverage.zone == 3 and v.verdict == "reject"
    assert v.credibility.placard == (
        "Outside what Courant measured: it did not read this run whole ("
        + "; ".join(v.coverage.reading.missing) + ").")
    assert "the run's end: no exit code was given" in v.credibility.placard
    assert _row(v, "NASA-STD-7009B", "[M&S 26]").evidence == ("applicability zone 3",)


def test_no_zone_corpus_view():
    v = verify_path(CORPUS / f"{CAVITY}.log.gz", CORPUS / f"{CAVITY}.case.json", checks="next")
    assert v.coverage.zone is None and v.credibility.placard is None
    r = _row(v, "NASA-STD-7009B", "[M&S 26]")
    assert r.status == credibility.STATUS_NOT_MEASURED
    assert "applicability not assessed: no case directory" in r.note


def test_an_abstained_check_is_named_on_its_row():
    """A check that abstained is not measured: its row names it and why."""
    v = verify_path(PITZ, checks="next")
    cov = v.coverage
    from courant.verify.verdict2 import AbstainedItem
    moved = cov.model_copy(update={
        "decided": tuple(i for i in cov.decided if i.code != "conservation.continuity"),
        "abstained": (*cov.abstained, AbstainedItem(code="conservation.continuity", bar=None,
                                                    reason="the reason it gave"))})
    out = credibility.attach(v.model_copy(update={"coverage": moved, "credibility": None}))
    r = _row(out, "EASA CM-S-014 (draft) B.4", "Conservation")
    assert r.status == credibility.STATUS_NOT_MEASURED and r.evidence == ()
    assert "conservation.continuity abstained: the reason it gave" in r.note


def test_the_section_is_a_function_of_the_verdict_document(pitz):
    loaded = load_verdict(pitz.to_json())
    assert loaded.credibility == pitz.credibility
    again = credibility.attach(loaded.model_copy(update={"credibility": None}))
    assert again.to_json() == pitz.to_json()


# ---------------------------------------------------------------- renderers
def _renderings(v) -> dict:
    """Each renderer's output, with the escape it writes evidence strings in."""
    return {"text": (render_text(v), lambda s: s),
            "md": (render_markdown(v), _md_name),
            "html": (render_html(v), escape)}


def test_every_renderer_shows_the_section(pitz):
    data = json.loads(pitz.to_json())
    assert len(data["credibility"]["rows"]) == 25 and data["credibility"]["placard"] is None
    measured = sum(r.status == credibility.STATUS_MEASURED for r in pitz.credibility.rows)
    assert 0 < measured < 25
    count = f"{measured} of 25 items measured by Courant on this run"
    for kind, (out, esc) in _renderings(pitz).items():
        assert credibility.HEADING in out and count in out, kind
        for r in pitz.credibility.rows:
            assert esc(r.item) in out, (kind, r.item)
    assert "CREDIBILITY" in render_text(pitz)
    page = render_html(pitz)
    assert f'<caption class="sr">{escape(credibility.TABLE_LABEL)}</caption>' in page
    assert '<th scope="col">Measured by Courant</th>' in page


def test_the_placard_is_shown_first():
    v = verify_path(DUCT, checks="next")
    for kind, (out, esc) in _renderings(v).items():
        start = out.index(credibility.HEADING)
        placard = out.index(esc("Outside the measured envelope"), start)
        assert placard < out.index(esc("[M&S 26]"), start), kind


def test_no_rendering_claims_more_than_measured(pitz):
    v = verify_path(DUCT, checks="next")
    for verdict in (pitz, v):
        section = credibility.lines(verdict)
        assert section and not [s for s in section if FORBIDDEN.search(s)]


# ---------------------------------------------------------------- no verdict moves
def _off(monkeypatch):
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default":
                        False if name == checks.REPORT_CREDIBILITY else real(name, mode))


def _without_section(v) -> str:
    return v.model_copy(update={"credibility": None}).to_json()


def test_no_verdict_moves_on_the_committed_runs(monkeypatch):
    """The 31 corpus runs and the 6 monitored case directories: the `next` verdict with the
    switch on, less its section, is the switch-off document byte for byte."""
    assert len(RUNS) == 31 and len(MONITORED) == 6
    subjects = [(CORPUS / f"{s}.log.gz", CORPUS / f"{s}.case.json") for s in RUNS] + \
        [(c, None) for c in MONITORED]
    on = []
    for log, side in subjects:
        v = verify_path(log, side, checks="next") if side else verify_path(log, checks="next")
        assert v.credibility is not None and len(v.credibility.rows) == 25
        on.append(_without_section(v))
    _off(monkeypatch)
    off = [(verify_path(log, side, checks="next") if side else verify_path(log, checks="next"))
           for log, side in subjects]
    assert all(v.credibility is None for v in off)
    assert on == [v.to_json() for v in off]


# ---------------------------------------------------------------- finding-only checks (review M1)
def _corpus(sid: str):
    return verify_path(CORPUS / f"{sid}.log.gz", CORPUS / f"{sid}.case.json", checks="next")


def test_a_clean_read_mesh_and_a_faulted_one_give_the_same_status():
    """`mesh.*` are findings only: they enter `coverage.decided` only when they fire. The
    healthy cavity's mesh is read and clean; `extreme_aspect_ratio`'s fires. Both rows are
    measured, by the read, and the faulted one names its finding too."""
    from courant.verify import sentences

    clean, faulted = _corpus(CAVITY), _corpus("icoFoam_cavity__extreme_aspect_ratio")
    for v in (clean, faulted):
        assert sentences.NO_MESH not in v.not_assessed
    a = _row(clean, "EASA CM-S-014 (draft) B.4", "Mesh quality")
    b = _row(faulted, "EASA CM-S-014 (draft) B.4", "Mesh quality")
    assert a.status == b.status == credibility.STATUS_MEASURED
    assert a.evidence == ("the mesh's quality metrics read",)
    assert b.evidence[0] == "the mesh's quality metrics read" and "mesh.aspect_ratio" in b.evidence
    assert "No check it names decided" not in a.note
    assert not any(i.code.startswith("mesh.") for i in clean.coverage.decided)


def test_zone_2_counts_only_the_laws_of_a_clean_read():
    """In zone 2 the rules of practice do not decide (`applicability.applies`): the duct's mesh
    was read for the aspect ratio only, a rule of practice, so its row is not measured; its
    case configuration was read, and the row says it counts for the laws alone."""
    from courant.verify import sentences

    v = verify_path(DUCT, checks="next")
    assert v.coverage.zone == 2 and sentences.MESH_PARTIAL in v.not_assessed
    mesh = _row(v, "EASA CM-S-014 (draft) B.4", "Mesh quality")
    assert mesh.status == credibility.STATUS_NOT_MEASURED and mesh.evidence == ()
    assert "a rule of practice, which does not decide here" in mesh.note
    use = _row(v, "ASME V&V 40", "Use error")
    assert use.evidence == (("the case configuration read for its laws bc.overconstrained and "
                             "crash.missing_dict alone"),)


# ---------------------------------------------------------------- the specification (review M2)
@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    from courant.data import extract_demo_case

    return extract_demo_case(tmp_path_factory.mktemp("demo"))


def _spec_file(demo, tmp_path, nu=None) -> tuple[Path, str]:
    import hashlib

    from courant.spec import draft_spec

    data = json.loads(draft_spec(demo).to_json())
    if nu is not None:
        for item in data["items"]:
            if item["name"] == "nu":
                item["value"] = nu
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(data))
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def test_a_locked_conforming_specification_measures_use_error(demo, tmp_path):
    path, sha = _spec_file(demo, tmp_path)
    v = verify_path(demo, spec=path, spec_locked_sha256=sha, checks="next")
    assert v.basis == "validity+conformance" and v.conformance.checked > 0
    r = _row(v, "ASME V&V 40", "Use error")
    assert r.status == credibility.STATUS_MEASURED and r.evidence[0] == "the locked specification"


def test_an_impossible_locked_specification_is_not_counted(demo, tmp_path):
    """SPEC-9: an impossible specification compares nothing (`checked == 0`), even locked."""
    path, sha = _spec_file(demo, tmp_path, nu=-1e-5)
    v = verify_path(demo, spec=path, spec_locked_sha256=sha, checks="next")
    assert v.basis == "validity+conformance" and v.conformance.invalid
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.11")
    r = _row(v, "ASME V&V 40", "Use error")
    assert "the locked specification" not in r.evidence
    assert "The specification is impossible in itself, so nothing was compared with it." in r.note


def test_an_unlocked_specification_is_not_counted(demo, tmp_path):
    path, _ = _spec_file(demo, tmp_path)
    v = verify_path(demo, spec=path, checks="next")
    assert v.basis != "validity+conformance"
    r = _row(v, "ASME V&V 40", "Use error")
    assert "the locked specification" not in r.evidence
    assert "The specification was not locked before the run, so it does not count." in r.note
