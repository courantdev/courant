"""A log given alone keeps its Courant reject, and its climbing sentence names the solver that
ran (TRD VER-13, VER-13b; gate G-UNIT-CFL-LOG).

Every input is a committed real OpenFOAM v2406 log, read in place, or a string made from one in
memory (or written under `tmp_path`, TST-4). Verdicts go through `verify_inputs`, the function
users call; checker-level assertions feed the real log text through `Watcher`, as
`tests/integration/test_solver_families.py` does. Nothing is mocked.

Tests 7 and 8 build new strings: `solvers.solver_exec` caches its last answer on the identity of
the log string (TST-3).
"""

from __future__ import annotations

import gzip
import re
from pathlib import Path

import pytest

from courant.diagnosis.checkers import CheckContext, CourantChecker
from courant.verify import RunInputs, from_log, from_path, verify_inputs
from courant.verify.schema import InputFile
from courant.watcher import Watcher

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"

#: v2406's damBreak tutorial: `Exec   : interFoam`, Co 1.24, 1.08 over its last fifth.
DAM = ROOT / "tests" / "fixtures" / "real_openfoam" / "interFoam_damBreak_healthy.log"
#: The same tutorial in the corpus, with its captured configuration.
DAM_CASE = (CORPUS / "interFoam_damBreak__healthy.log.gz",
            CORPUS / "interFoam_damBreak__healthy.case.json")
#: icoFoam's cavity at ten times its step, given without its sidecar.
CAVITY = CORPUS / "icoFoam_cavity__cfl_blowup.log.gz"

DAM_EXEC = "Exec   : interFoam"
#: Program names in a sentence: OpenFOAM names its solvers `...Foam`.
_SOLVER_WORD = re.compile(r"\b[A-Za-z0-9_]+Foam\b")


# ------------------------------------------------------------------ helpers
def _reason(verdict, code):
    found = [r for r in verdict.reasons if r.code == code]
    assert found, f"no {code} among {[r.code for r in verdict.reasons]}"
    return found[0]


def _climbing_summary(verdict) -> str:
    return _reason(verdict, "cfl.climbing").summary


def _dam_text() -> str:
    return DAM.read_text()


def _no_exec_text() -> str:
    """DAM with its `Exec` line cut, as `-noBanner` or a log cut at its head leaves it."""
    text = _dam_text()
    assert text.count(DAM_EXEC) == 1
    out = "".join(line for line in text.splitlines(keepends=True)
                  if not line.startswith("Exec "))
    assert "Exec " not in out
    return out


def _acme_text() -> str:
    """DAM's banner naming a solver the capability table does not: it ends in `Foam`, so it is
    a solver (`names_a_solver`), and the table does not know it (`is_known`)."""
    text = _dam_text()
    assert text.count(DAM_EXEC) == 1
    return text.replace(DAM_EXEC, "Exec   : acmeVoFFoam")


def _verify_text(text: str, name: str = "derived.log"):
    """A log string verified as a log given alone, as `ctest/judges/courant.py` builds one."""
    return verify_inputs(RunInputs(
        run_id=name.removesuffix(".log"), log_text=text, log_name=name,
        inputs=(InputFile.of_text(text, name),), source="log"))


def _checker_findings(text: str) -> dict:
    events = list(Watcher("r").feed(text))
    found = CourantChecker().run(CheckContext(run_id="r", events=events, config=None,
                                              log_text=text))
    return {f.id: f for f in found}


@pytest.fixture(scope="module")
def dam_alone():
    return verify_inputs(from_log(DAM))


@pytest.fixture(scope="module")
def cavity_alone():
    return verify_inputs(from_log(CAVITY))


# ------------------------------------------------------------------ C1: S's decision, kept
def test_the_damBreak_log_alone_is_still_rejected_against_one(dam_alone):
    assert dam_alone.verdict == "reject"
    cfl_max = _reason(dam_alone, "cfl.max")
    assert cfl_max.threshold == "1.0"
    assert "exceeds limit 1.0" in cfl_max.summary


def test_the_same_tutorial_with_its_configuration_is_accepted():
    v = verify_inputs(from_log(*DAM_CASE))
    assert v.verdict == "accept"
    assert [r.code for r in v.reasons if r.code.startswith("cfl.")] == []


# ------------------------------------------------------------------ C2, C4, C6: interFoam
def test_its_climbing_sentence_names_interfoam_and_says_what_its_log_shows(dam_alone):
    """Round 2 (review): v2406 prints `deltaT = ` only when adjustTimeStep is on, and the log
    prints it 120 times, so the sentence says the step adapted and never that it is unknown."""
    summary = _climbing_summary(dam_alone)
    for said in ("interFoam", "adapted deltaT", "adjustTimeStep was on", "maxCo was not read"):
        assert said in summary, summary
    for unsaid in ("has no adaptive timestep", "this solver", "fixed timestep",
                   "without adaptive timestep", "not known"):
        assert unsaid not in summary, summary


def test_its_climbing_finding_suggests_the_cause_its_log_allows():
    """A run whose log shows the step adapted cannot be missing the switch: its climb is past
    its maxCo (NUM.CFL_VIOLATION), as cfl.max says."""
    found = _checker_findings(_dam_text())
    assert found["cfl.climbing"].suggests == ["NUM.CFL_VIOLATION"]
    assert found["cfl.max"].suggests == ["NUM.CFL_VIOLATION"]


def test_without_an_adapted_deltat_whether_it_was_on_is_not_known(tmp_path):
    """The same interFoam log with its `deltaT = ` lines taken out: nothing shows the step
    adapted, so the sentence says it is not known and the switch is the suggested cause."""
    text = "".join(ln for ln in _dam_text().splitlines(keepends=True)
                   if not ln.startswith("deltaT = "))
    assert "deltaT = " not in text and DAM_EXEC in text
    log = tmp_path / "damBreak_noDeltaT.log"
    log.write_text(text)
    v = verify_inputs(from_log(log))
    assert v.verdict == "reject"
    summary = _climbing_summary(v)
    for said in ("interFoam", "adjustTimeStep", "not known"):
        assert said in summary, summary
    assert "adapted deltaT" not in summary.replace("no adapted deltaT", ""), summary
    assert _checker_findings(text)["cfl.climbing"].suggests == ["NUM.MISSING_ADJUSTABLE_DT"]


def test_the_damBreak_verdicts_causes_and_action_do_not_move(dam_alone):
    """The causes do not move. The next action is one registry sentence per reason from 1.0.0
    (`say.actions`, GATE-16, promoted by GATE-17); `--checks 0.8.0` still says 0.8.0's."""
    assert [c.code for c in dam_alone.probable_causes] == [
        "NUM.CFL_VIOLATION", "NUM.MISSING_ADJUSTABLE_DT"]
    assert dam_alone.next_action == (
        "Let the time step fall as the flow speeds up (adjustTimeStep yes with a maxCo in "
        "system/controlDict), or set a smaller deltaT, then re-run. Lower the Courant number: a "
        "smaller deltaT, or adjustTimeStep yes with a maxCo the case meets, in "
        "system/controlDict, then re-run.")
    old = verify_inputs(from_path(DAM, checks="0.8.0"))
    assert [c.code for c in old.probable_causes] == [
        "NUM.CFL_VIOLATION", "NUM.MISSING_ADJUSTABLE_DT"]
    assert old.next_action == "Suggested, not applied: Reduce deltaT in controlDict"


# ------------------------------------------------------------------ C3: icoFoam
def test_the_cavity_blowup_log_alone_names_icofoam(cavity_alone):
    # The sidecar golden's words: tests/golden/verify/icoFoam_cavity__cfl_blowup.v2.md:15.
    assert _climbing_summary(cavity_alone) == (
        "Courant number climbing on a fixed timestep: Co rose 0 -> 9.66; "
        "icoFoam has no adaptive timestep")
    found = _checker_findings(_gz_text(CAVITY))
    assert found["cfl.climbing"].suggests == ["NUM.CFL_VIOLATION"]


def _gz_text(path: Path) -> str:
    with gzip.open(path, "rt") as fh:
        return fh.read()


# ------------------------------------------------------------------ C5, C6: nothing claimed
def test_a_log_whose_banner_names_no_solver_claims_nothing_of_it(tmp_path):
    log = tmp_path / "damBreak_noBanner.log"
    log.write_text(_no_exec_text())
    v = verify_inputs(from_log(log))
    assert v.run.solver is None
    assert v.verdict == "reject"
    summary = _climbing_summary(v)
    for said in ("names no solver", "not known"):
        assert said in summary, summary
    for unsaid in ("has no adaptive timestep", "this solver", "fixed timestep"):
        assert unsaid not in summary, summary
    assert _checker_findings(_no_exec_text())["cfl.climbing"].suggests == ["NUM.CFL_VIOLATION"]


def test_a_solver_the_table_does_not_name_is_not_said_to_lack_adaptivity():
    v = _verify_text(_acme_text(), "damBreak_acme.log")
    assert v.run.solver == "acmeVoFFoam"
    assert v.verdict == "reject"
    summary = _climbing_summary(v)
    for said in ("acmeVoFFoam", "not known"):
        assert said in summary, summary
    for unsaid in ("has no adaptive timestep", "this solver", "fixed timestep"):
        assert unsaid not in summary, summary
    assert _checker_findings(_acme_text())["cfl.climbing"].suggests == ["NUM.CFL_VIOLATION"]


# ------------------------------------------------------------------ C2: one reading
@pytest.mark.parametrize("which", ["damBreak", "cavity", "acme"])
def test_the_climbing_sentence_and_run_solver_are_one_reading(which):
    v = {"damBreak": lambda: verify_inputs(from_log(DAM)),
         "cavity": lambda: verify_inputs(from_log(CAVITY)),
         "acme": lambda: _verify_text(_acme_text(), "damBreak_acme.log")}[which]()
    assert v.run.solver
    assert _SOLVER_WORD.findall(_climbing_summary(v)) == [v.run.solver]


# ------------------------------------------------------------------ C7: configured runs unchanged
#: Every corpus run judged with its sidecar whose verdict carries `cfl.climbing`: its summary
#: and its probable causes, recorded by running `verify_inputs` on `main` 3d6491e (not by
#: reading the checker). pisoFoam's sidecar carries no `solver`, so it keeps "this solver"
#: (work order section 9).
CONFIGURED_CLIMBING = {
    "buoyantPimpleFoam_hotRoom__cfl_blowup": (
        "Courant number climbing without adaptive timestep: Co rose 0 -> 1.87e+03; "
        "adjustTimeStep off/unknown",
        ["NUM.MISSING_ADJUSTABLE_DT", "NUM.CFL_VIOLATION"]),
    "icoFoam_cavity__cfl_blowup": (
        "Courant number climbing on a fixed timestep: Co rose 0 -> 9.66; "
        "icoFoam has no adaptive timestep",
        ["NUM.CFL_VIOLATION", "NUM.MISSING_ADJUSTABLE_DT"]),
    "icoFoam_cavity__extreme_aspect_ratio": (
        "Courant number climbing on a fixed timestep: Co rose 0 -> 2.78e+03; "
        "icoFoam has no adaptive timestep",
        ["NUM.CFL_VIOLATION", "MESH.ASPECT_RATIO", "NUM.MISSING_ADJUSTABLE_DT"]),
    "icoFoam_cavity__high_skewness": (
        "Courant number climbing on a fixed timestep: Co rose 0 -> 3.49e+03; "
        "icoFoam has no adaptive timestep",
        ["NUM.CFL_VIOLATION", "MESH.SKEWNESS", "NUM.MISSING_ADJUSTABLE_DT"]),
    "interFoam_damBreak__fixed_dt_on_adaptive_solver": (
        "Courant number climbing without adaptive timestep: Co rose 0 -> 7.37; "
        "adjustTimeStep off/unknown",
        ["NUM.MISSING_ADJUSTABLE_DT", "NUM.CFL_VIOLATION"]),
    "pimpleFoam_planarContraction__cfl_blowup": (
        "Courant number climbing without adaptive timestep: Co rose 0.00312 -> 1.99; "
        "adjustTimeStep off/unknown",
        ["NUM.CFL_VIOLATION", "NUM.MISSING_ADJUSTABLE_DT"]),
    "pimpleFoam_planarContraction__fixed_dt_on_adaptive_solver": (
        "Courant number climbing without adaptive timestep: Co rose 0.00312 -> 1.99; "
        "adjustTimeStep off/unknown",
        ["NUM.MISSING_ADJUSTABLE_DT", "NUM.CFL_VIOLATION"]),
    "pisoFoam_RAS_cavity__cfl_blowup": (
        "Courant number climbing on a fixed timestep: Co rose 0 -> 2.33; "
        "this solver has no adaptive timestep",
        ["NUM.CFL_VIOLATION", "NUM.MISSING_ADJUSTABLE_DT"]),
    "rhoPimpleFoam_RAS_cavity__cfl_blowup": (
        "Courant number climbing without adaptive timestep: Co rose 0 -> 3.73; "
        "adjustTimeStep off/unknown",
        ["NUM.MISSING_ADJUSTABLE_DT", "NUM.CFL_VIOLATION"]),
}


def test_with_a_configuration_the_words_are_unchanged():
    seen = {}
    for log in sorted(CORPUS.glob("*.log.gz")):
        sid = log.name.removesuffix(".log.gz")
        v = verify_inputs(from_log(log, CORPUS / f"{sid}.case.json"))
        climbing = [r.summary for r in v.reasons if r.code == "cfl.climbing"]
        if climbing:
            seen[sid] = (climbing[0], [c.code for c in v.probable_causes])
    assert seen == CONFIGURED_CLIMBING
