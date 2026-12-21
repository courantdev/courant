"""TRD VER-39 (T-SAY-WHY): the reason a verdict could not be better.

Behind `--checks next` (`say.why`, GATE-13; PLAN 16 Dec 2026 fix 9, S's decision 3 of the same
day) until 1.1.0; on by default from 1.1.0 (T-UNSEEN-PROMOTE: wording only, GATE-26 asks no set
of it), off under `--checks 0.8.0` and under 1.0.x's default (`checks_as_100`). Words only: each
fixture's verdict and rule are the same with the switch on and off, and 1.0.x's default says
nothing new. Each line is a not-checked line beside its rule's fixed sentence,
filled from a template of `courant.verify.sentences` whose GATE-4 cause is `run`.

Fixtures are the committed real runs where the repository holds one: pitzDaily and airFoil2D
(`certification/monitored/`, v2406), and pitzDaily's own `log.blockMesh`. No dsmcFoam log is
committed: the cloud-only one is written in the format of v2406's own (the committed pitzDaily
log's banner, `Exec : dsmcFoam`, dsmcFoam.C's `Time = ` and `ExecutionTime` lines).
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from courant.verify import checks, sentences, verify_path
from courant.verify.ingest import InputError

ROOT = Path(__file__).resolve().parents[2]
PITZ = ROOT / "certification" / "monitored" / "simpleFoam_pitzDaily__shipped"
AIRFOIL = ROOT / "certification" / "monitored" / "simpleFoam_airFoil2D__shipped"


def _case(tmp_path: Path, src: Path = PITZ) -> Path:
    case = tmp_path / src.name
    shutil.copytree(src, case, ignore=shutil.ignore_patterns("postProcessing"))
    return case


def _both(path, **kw):
    """(1.0.x's default, this default) verdicts: the switch off (`checks_as_100`) and on; the
    verdict and rule never move (VER-39: words only), and `next` says what this default says,
    nothing more."""
    from tests.conftest import apply_checks_as_100

    with pytest.MonkeyPatch.context() as mp:
        apply_checks_as_100(mp)
        off = verify_path(path, checks="default", **kw)
    d = verify_path(path, checks="default", **kw)
    n = verify_path(path, checks="next", **kw)
    assert (off.verdict, off.rule) == (d.verdict, d.rule) == (n.verdict, n.rule)
    assert [s for s in n.not_assessed if s not in d.not_assessed] == []
    return off, d


def _new(d, n) -> list[str]:
    """The lines this default says that 1.0.x's did not, each with GATE-4 cause `run`."""
    added = [s for s in n.not_assessed if s not in d.not_assessed]
    assert all(sentences.cause_of(s) == "run" for s in added), added
    return added


@pytest.fixture(autouse=True)
def _without_stop_reason(monkeypatch):
    """VER-40 (`run.stop_reason`, also behind `next` from 1.1.0) adds its own line to every
    verdict with a log; these tests compare `next`'s new lines with VER-39's alone, so VER-40 is
    off here. Its line is pinned in test_stop_reason.py, and both together in
    test_checks_next.py's NAMED_CHANGES (merge of the two nodes, 17 Dec 2026)."""
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default":
                        False if name == checks.STOP_REASON else real(name, mode))


def _without_say_why(monkeypatch) -> None:
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default":
                        False if name == checks.SAY_WHY else real(name, mode))


def test_the_switch_is_on_by_default_from_1_1_0():
    from tests.conftest import NEXT_AFTER_100, PROMOTED_110

    assert checks.SAY_WHY == "say.why"
    assert checks.PROMOTED[checks.SAY_WHY] == "1.1.0" == NEXT_AFTER_100[checks.SAY_WHY] == \
        PROMOTED_110[checks.SAY_WHY]
    assert checks.SAY_WHY not in checks.NEXT
    assert checks.enabled(checks.SAY_WHY) and checks.enabled(checks.SAY_WHY, "next")
    assert not checks.enabled(checks.SAY_WHY, "0.8.0")


@pytest.mark.usefixtures("checks_as_100")
def test_under_1_0_xs_default_the_switch_is_off():
    assert checks.NEXT[checks.SAY_WHY] == "1.1.0" and checks.SAY_WHY not in checks.PROMOTED
    assert not checks.enabled(checks.SAY_WHY) and checks.enabled(checks.SAY_WHY, "next")


# ---------------------------------------------------------------- VER-5.16: how far the log got
def _cut(case: Path, before: str) -> None:
    """The case's log cut just before the first line `before` (no End, no exit code)."""
    log = case / "log.simpleFoam"
    lines = log.read_text().splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines) if line.rstrip("\n") == before)
    log.write_text("".join(lines[:at]))


def test_a_truncated_log_says_its_last_step_against_endtime_and_its_last_execution_time(tmp_path):
    case = _case(tmp_path)
    _cut(case, "Time = 141")                        # after step 140's ExecutionTime
    d, n = _both(case)
    assert (n.verdict, n.rule) == ("insufficient", "VER-5.16")
    text = (case / "log.simpleFoam").read_text()
    clock = re.findall(r"ExecutionTime = (\S+) s", text)[-1]
    assert _new(d, n) == [sentences.truncated_at(140.0, "before", 2000.0, float(clock),
                                                 "log.simpleFoam")]
    assert "t = 140" in _new(d, n)[0] and "endTime 2000" in _new(d, n)[0]
    assert f"{float(clock):g} s" in _new(d, n)[0]


def test_a_step_cut_before_its_execution_time_says_the_last_one_printed(tmp_path):
    case = _case(tmp_path)
    log = case / "log.simpleFoam"
    lines = log.read_text().splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines) if line.rstrip("\n") == "Time = 141")
    end = next(i for i in range(at, len(lines)) if lines[i].startswith("ExecutionTime"))
    log.write_text("".join(lines[:end]))            # step 141's solves, not its ExecutionTime
    clock = re.findall(r"ExecutionTime = (\S+) s", log.read_text())[-1]
    d, n = _both(case)
    assert n.rule == "VER-5.16"
    (line,) = _new(d, n)
    assert "t = 141" in line and f"{float(clock):g} s" in line


def test_how_far_does_not_ask_that_the_run_ended():
    from courant.spec.as_run import Run, how_far
    from courant.watcher.parser import LogParser

    text = (PITZ / "log.simpleFoam").read_text()
    cut = text[:text.index("\nTime = 101\n")]
    events = tuple(LogParser("t").parse_text(cut, return_code=None))
    run = Run(cut, "log.simpleFoam", events, exit_code=None)
    last, where, clock = how_far(run, 2000.0, rel=1e-6)
    assert (last, where) == (100.0, "before") and clock is not None
    assert how_far(run, None, rel=1e-6)[1] is None
    assert how_far(run, 100.0, rel=1e-6)[1] == "reached"
    assert how_far(run, 50.0, rel=1e-6)[1] == "past"


# ---------------------------------------------------------------- VER-5.5: why no residual history
def _no_residuals(case: Path) -> None:
    log = case / "log.simpleFoam"
    log.write_text("".join(line for line in log.read_text().splitlines(keepends=True)
                           if "Solving for" not in line))


def test_solver_performance_0_in_controldict_is_named(tmp_path):
    case = _case(tmp_path)
    _no_residuals(case)
    cd = case / "system" / "controlDict"
    cd.write_text(cd.read_text() + "\nDebugSwitches\n{\n    SolverPerformance   0;\n}\n")
    d, n = _both(case)
    assert (n.verdict, n.rule) == ("insufficient", "VER-5.5")
    assert _new(d, n) == [sentences.SOLVER_PERFORMANCE_OFF]


def test_no_switch_no_line(tmp_path):
    case = _case(tmp_path)
    _no_residuals(case)
    d, n = _both(case)
    assert n.rule == "VER-5.5" and _new(d, n) == []


def test_the_reader_reads_the_switch_as_written(tmp_path):
    from courant.case._foam_reader import debug_switch

    case = _case(tmp_path)
    assert debug_switch(case, "SolverPerformance") is None
    cd = case / "system" / "controlDict"
    cd.write_text(cd.read_text() + "\nDebugSwitches\n{\n    SolverPerformance 1;\n}\n")
    assert debug_switch(case, "SolverPerformance") == 1
    assert debug_switch(tmp_path / "nowhere", "SolverPerformance") is None


DSMC_LOG = (PITZ / "log.simpleFoam").read_text().split("// * *")[0].replace(
    "Exec   : simpleFoam", "Exec   : dsmcFoam") + """\
// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //
Create time

Create mesh for time = 0


Constructing dsmcCloud

Starting time loop

Time = 1e-06

    Number of dsmc particles = 1250
ExecutionTime = 0.05 s  ClockTime = 0 s

Time = 2e-06

    Number of dsmc particles = 1262
ExecutionTime = 0.09 s  ClockTime = 0 s

End

"""


def test_a_cloud_only_solver_is_named_with_why_it_stays_insufficient(tmp_path):
    log = tmp_path / "log.dsmcFoam"
    log.write_text(DSMC_LOG)
    d, n = _both(log)
    assert (n.verdict, n.rule) == ("insufficient", "VER-5.5")
    (line,) = _new(d, n)
    assert line == sentences.cloud_only("dsmcFoam", ("dsmc.evolve()",))
    assert "dsmcFoam" in line and "dsmc.evolve()" in line and "--spec" in line


@pytest.mark.parametrize("solver, calls", [
    ("dsmcFoam", ("dsmc.evolve()",)), ("mdFoam", ("molecules.evolve()",)),
    ("icoUncoupledKinematicParcelFoam", ("kinematicCloud.evolve()",)),
    ("simpleFoam", None), ("chemFoam", None), ("twoPhaseEulerFoam", None), ("myFoam", None)])
def test_advances_only_is_the_generated_tables_answer(solver, calls):
    from courant.case.solvers import advances_only

    assert advances_only(solver, pair=None) == calls


# ------------------------------------------- VER-5.5 with a specification: no verdict misstated
def _spec(tmp_path: Path, application: str) -> Path:
    from courant.spec import Spec

    spec = tmp_path / "spec.json"
    spec.write_text(Spec.model_validate({"schema": "courant.spec/1", "items": [
        {"name": "solver", "file": "system/controlDict", "key": "application",
         "value": application}]}).to_json())
    return spec


def _says_insufficient_only_without_a_spec(lines) -> None:
    """A VER-5.5 line names the verdict only as the run's own, without a specification."""
    for line in lines:
        said = line.split("insufficient")[0]
        assert "insufficient" not in line or said.endswith(
            "without a task specification the run is "), line
        assert "stays insufficient" not in line, line


def test_a_nonconformant_spec_s_reject_beside_solver_performance_0_is_not_contradicted(tmp_path):
    """The review of T-SAY-WHY (major, semantics): a specification that does not match the case
    turns VER-5.5 into a VER-5.7 reject (`policy.apply_conformance`); the line beside it must not
    say the run stays insufficient."""
    case = _case(tmp_path)
    _no_residuals(case)
    cd = case / "system" / "controlDict"
    cd.write_text(cd.read_text() + "\nDebugSwitches\n{\n    SolverPerformance   0;\n}\n")
    d, n = _both(case, spec=_spec(tmp_path, "pimpleFoam"))
    assert (n.verdict, n.rule) == ("reject", "VER-5.7")
    assert _new(d, n) == [sentences.SOLVER_PERFORMANCE_OFF]
    _says_insufficient_only_without_a_spec(_new(d, n))


def test_a_nonconformant_spec_s_reject_of_a_cloud_only_run_is_not_contradicted(tmp_path):
    case = _case(tmp_path)
    (case / "log.simpleFoam").unlink()
    (case / "log.dsmcFoam").write_text(DSMC_LOG)
    cd = case / "system" / "controlDict"
    cd.write_text(re.sub(r"application\s+simpleFoam;", "application     dsmcFoam;",
                         cd.read_text()))
    alone = verify_path(case, checks="next")
    assert (alone.verdict, alone.rule) == ("insufficient", "VER-5.5")
    d, n = _both(case, spec=_spec(tmp_path, "simpleFoam"))
    assert (n.verdict, n.rule) == ("reject", "VER-5.7")
    (line,) = _new(d, n)
    assert line == sentences.cloud_only("dsmcFoam", ("dsmc.evolve()",))
    _says_insufficient_only_without_a_spec([line])


# ---------------------------------------------------------------- VER-5.1: no solver output
def test_a_utility_log_judged_names_the_application_and_the_program_that_wrote_it(tmp_path):
    case = _case(tmp_path)
    d, n = _both(case, log=case / "log.blockMesh")
    assert (n.verdict, n.rule) == ("insufficient", "VER-5.1")
    (line,) = _new(d, n)
    assert line == sentences.no_application_output("simpleFoam", "log.blockMesh", "blockMesh", [])
    assert "application simpleFoam" in line and "written by blockMesh" in line


def test_the_case_s_other_utility_logs_are_listed(tmp_path):
    case = _case(tmp_path)
    shutil.copy(case / "log.blockMesh", case / "log.checkMesh")
    d, n = _both(case, log=case / "log.blockMesh")
    (line,) = _new(d, n)
    assert line == sentences.no_application_output("simpleFoam", "log.blockMesh", "blockMesh",
                                                   ["log.checkMesh"])
    assert "utility logs: log.checkMesh" in line


def test_a_case_with_only_utility_logs_names_the_application_in_the_refusal(tmp_path):
    case = _case(tmp_path)
    (case / "log.simpleFoam").unlink()
    from tests.conftest import apply_checks_as_100

    with pytest.raises(InputError) as nxt:
        verify_path(case, checks="next")
    with pytest.raises(InputError) as default:
        verify_path(case)
    with pytest.MonkeyPatch.context() as mp, pytest.raises(InputError) as old:
        apply_checks_as_100(mp)
        verify_path(case)
    assert "system/controlDict names the application simpleFoam" in str(nxt.value)
    assert str(default.value) == str(nxt.value)
    assert "application" not in str(old.value)
    assert str(nxt.value).startswith(str(old.value).split(". Looked")[0])


# ---------------------------------------------------------------- VER-5.3/5.4: the end condition
def test_a_reject_that_ran_to_endtime_names_its_residual_control_not_met(tmp_path):
    case = _case(tmp_path, AIRFOIL)
    d, n = _both(case)
    assert (n.verdict, n.rule) == ("reject", "VER-5.4")
    (line,) = _new(d, n)
    # t = 500: Ux 5.36e-6 and Uy 1.71e-6 meet U's 1e-5; p 7.50e-5 and nuTilda 1.23e-3 do not.
    assert line == sentences.end_unmet(500.0, "log.simpleFoam", "SIMPLE",
                                       [("p", 7.50472e-05, 1e-05), ("nuTilda", 0.00123492, 1e-05)])
    assert "endTime 500" in line and "p 7.5e-05 against 1e-05" in line
    assert "nuTilda 0.00123 against 1e-05" in line and " U " not in line


def test_a_run_that_met_its_residual_control_says_no_end_condition(tmp_path):
    from courant.case.config import CaseConfig
    from courant.verification.convergence import control_unmet
    from courant.watcher.parser import LogParser

    case = _case(tmp_path)                          # converged on its own criterion at 282
    cfg = CaseConfig.from_foam(str(case), solver="simpleFoam")
    text = (case / "log.simpleFoam").read_text()
    events = list(LogParser("t").parse_text(text, return_code=0))
    assert control_unmet(events, cfg) == ()
    d, n = _both(case)
    assert n.verdict == "accept" and _new(d, n) == []


# ---------------------------------------------------------------- the switch off: nothing new
def test_with_the_switch_off_next_says_nothing_new(tmp_path, monkeypatch):
    case = _case(tmp_path, AIRFOIL)
    on = verify_path(case, checks="next")
    _without_say_why(monkeypatch)
    off = verify_path(case, checks="next")
    default = verify_path(case)
    assert (on.verdict, on.rule) == (off.verdict, off.rule)
    assert off.not_assessed == default.not_assessed != on.not_assessed


def test_every_new_template_carries_cause_run():
    for t in (sentences.TRUNCATED_AT, sentences.TRUNCATED_AT_NO_CLOCK,
              sentences.SOLVER_PERFORMANCE_OFF, sentences.CLOUD_ONLY,
              sentences.NO_APPLICATION_OUTPUT, sentences.END_UNMET):
        assert sentences.NOT_CHECKED_CAUSE[t] == "run"
        assert "v2406" not in t
