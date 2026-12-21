"""TRD VER-40 (T-STOP-REASON, `run.stop_reason`, behind `--checks next`): why the run stopped.

Every verdict names the end condition that stopped the run (endTime reached, a `runTimeControl`
met, a `residualControl` met, a `stopAt`, a wall-clock limit, a signal, the launcher, a crash)
and whether the case's own declared stopping criteria were met. A run stopped by the clock, the
launcher or a signal is never accepted as converged; a declared criterion not met with no other
cause stated leaves the run insufficient; with a specification, its endTime not reached by a run
stopped from outside is a nonconformance.

Real runs: the committed monitored case directories (`certification/monitored/`, v2406), copied
to a temporary directory. The planted faults edit those copies, each line written as v2406's
sources print it (each constant below names its source line): `runTimeControl.C`,
`simpleControl.C`, `sigStopAtWriteNow.C`, `abort.C`; OpenFOAM.org's `stopAt.C`; Slurm's own
cancel line.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from courant.verify import checks, sentences, verify_inputs, verify_path
from courant.verify.ingest import from_path

ROOT = Path(__file__).resolve().parents[2]
MONITORED = ROOT / "certification" / "monitored"
SHIPPED = "simpleFoam_pitzDaily__shipped"          # residualControl met at 282 of 2000
AIRFOIL = "simpleFoam_airFoil2D__shipped"          # residualControl declared, endTime 500 reached
T3A = "simpleFoam_T3A__fixed_budget"               # no criterion, endTime 1000 reached
CRASHED = "simpleFoam_pitzDaily__over_relaxation"  # a sigFpe crash
CONVERGED = "SIMPLE solution converged in 282 iterations"

#: v2406's sigStopAtWriteNow.C, lines 104 to 106.
SIG_STOP = "sigStopAtWriteNow : setting up write and stop at end of the next iteration\n\n"
#: Slurm's own line on a job its time limit ended.
SLURM_LIMIT = ("slurmstepd: error: *** JOB 4242 ON node17 CANCELLED AT 2026-12-17T03:00:01 "
               "DUE TO TIME LIMIT ***\n")
SLURM_CANCEL = "slurmstepd: error: *** JOB 4242 ON node17 CANCELLED AT 2026-12-17T03:00:01 ***\n"
#: OpenFOAM.org's stopAt.C (stopAtClockTime's type), lines 121 to 124.
ORG_CLOCK = "stopAtClockTime(timeIndex=282): stopping now after writing\n"
#: v2406's abort.C, lines 232 to 234.
ABORT = "USER REQUESTED ABORT (timeIndex=282): stop with writing data\n"
#: A runTimeControl in controlDict, as v2406's tutorials write one (simpleCar's runTimeControls).
RTC_DICT = """
    runTimeControl1
    {
        type            runTimeControl;
        libs            (utilityFunctionObjects);
        conditions
        {
            condition1
            {
                type            equationInitialResidual;
                fields          (U p);
                value           1e-3;
                mode            maximum;
            }
        }
        satisfiedAction end;
    }
"""


def _copy(tmp_path: Path, name: str) -> Path:
    dest = tmp_path / name
    shutil.copytree(MONITORED / name, dest)
    return dest


def _log(case: Path) -> Path:
    return case / "log.simpleFoam"


def _edit(case: Path, old: str, new: str, count: int = 1) -> None:
    log = _log(case)
    text = log.read_text()
    assert old in text, old
    log.write_text(text.replace(old, new, count))


def _with_rtc(case: Path) -> None:
    cd = case / "system" / "controlDict"
    text = cd.read_text()
    cd.write_text(text.replace("functions\n{\n", "functions\n{\n" + RTC_DICT, 1))


def _rtc_log(case: Path, *, met: bool) -> None:
    """The shipped log as a run with `runTimeControl1` prints it (runTimeControl.C): its header
    at construction, a block each step ("Conditions not met"), and, when met, the satisfied
    condition and the stop on the last step; the solver's own converged line taken out."""
    text = _log(case).read_text()
    text = text.replace("\nSIMPLE: convergence criteria", "\nrunTimeControl runTimeControl1:\n\n"
                        "SIMPLE: convergence criteria", 1)
    head, tail = text.split("Time = 282\n", 1)
    block = "runTimeControl runTimeControl1 output:\n    Conditions not met\n\n"
    head = head.replace("ExecutionTime = ", block + "ExecutionTime = ")
    last = ("runTimeControl runTimeControl1 output:\n"
            "    equationInitialResidual: condition1 condition satisfied\n"
            "    Stopping calculation\n    Writing fields\n\n") if met else block
    tail = tail.replace(f"\n\n{CONVERGED}\n", "\n").replace("ExecutionTime = ",
                                                              last + "ExecutionTime = ", 1)
    _log(case).write_text(head + "Time = 282\n" + tail)


def _stop(case: Path, mode: str = "next", exit_code: int | None = None):
    from courant.spec import stop_reason

    inputs = from_path(case, checks=mode)
    if exit_code is not None:
        inputs = inputs.model_copy(update={"exit_code": exit_code})
    return stop_reason.of_inputs(inputs)


def _verdict(case: Path, mode: str = "next", exit_code: int | None = None, spec=None):
    from courant.verify.ingest import with_spec

    inputs = from_path(case, checks=mode)
    if exit_code is not None:
        inputs = inputs.model_copy(update={"exit_code": exit_code})
    if spec is not None:
        inputs = with_spec(inputs, spec)
    return verify_inputs(inputs)


def _stopped_line(v) -> str:
    lines = [s for s in v.not_assessed if s.startswith("Why the run stopped")]
    assert len(lines) == 1, v.not_assessed
    return lines[0]


def _off(monkeypatch) -> None:
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name == checks.STOP_REASON else real(name, mode)))


#: `checks.enabled` as shipped, before any test here patches it.
_ENABLED = checks.enabled


@pytest.fixture(autouse=True)
def _settled_off(monkeypatch):
    """Each test here judges `run.stop_reason` under `next` with CONV-15's four `settled.*`
    switches off, so it pins the switch it is about. Both ship behind `next` in 1.1.0 and were
    built apart: under all of `next`, CONV-15 holds pitzDaily shipped, an accept these tests
    stand on, as `insufficient` (`answer_unsettled`), and rightly. Its residualControl (p 1e-2)
    stopped it at 282 of 2000 while its monitors still moved: the inlet's mean pressure by
    0.088 of its scale over the last 200 samples against a bar of 0.002, -5.54 to -5.38 over
    the last 11 (`test_settled.UNSETTLED_ACCEPTS`). `test_stop_reason_and_settled_together`
    pins the two together, with every switch of `next` on."""
    from courant.converge import settled

    off = set(settled.CRITERIA)
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name in off else _ENABLED(name, mode)))


# ---------------------------------------------------------------- the switch
def test_the_switch_is_behind_next_tagged_1_1_0():
    from tests.conftest import NEXT_AFTER_100

    assert checks.STOP_REASON == "run.stop_reason"
    assert checks.NEXT[checks.STOP_REASON] == "1.1.0"
    assert NEXT_AFTER_100[checks.STOP_REASON] == "1.1.0"
    assert not checks.enabled(checks.STOP_REASON) and checks.enabled(checks.STOP_REASON, "next")


# ---------------------------------------------------------------- the reading, real runs
def test_real_residual_control_met(tmp_path):
    s = _stop(_copy(tmp_path, SHIPPED))
    assert (s.condition, s.met, s.declared) == ("residual_control", True, ("residualControl",))
    assert s.at == 282 and s.end_time == 2000 and s.evidence == CONVERGED
    assert not s.from_outside and not s.unexplained_unmet


def test_real_end_time_reached_with_its_residual_control_not_met(tmp_path):
    s = _stop(_copy(tmp_path, AIRFOIL))
    assert (s.condition, s.met, s.declared) == ("end_time", False, ("residualControl",))
    assert s.at == 500 and s.end_time == 500
    assert not s.from_outside and not s.unexplained_unmet       # endTime is a cause


def test_real_end_time_reached_none_declared(tmp_path):
    s = _stop(_copy(tmp_path, T3A))
    assert (s.condition, s.met, s.declared) == ("end_time", None, ())


def test_real_crash(tmp_path):
    s = _stop(_copy(tmp_path, CRASHED))
    assert s.condition == "crash" and not s.from_outside


# ---------------------------------------------------------------- the reading, planted
def test_planted_the_converged_line_removed_is_unexplained_and_not_met(tmp_path):
    case = _copy(tmp_path, SHIPPED)
    _edit(case, CONVERGED + "\n", "")
    s = _stop(case)
    assert (s.condition, s.met, s.declared) == ("unexplained", False, ("residualControl",))
    assert s.unexplained_unmet and not s.from_outside


def test_planted_a_run_time_control_met(tmp_path):
    case = _copy(tmp_path, SHIPPED)
    _with_rtc(case)
    _rtc_log(case, met=True)
    s = _stop(case)
    assert s.condition == "run_time_control" and s.met is True
    assert s.declared == ("residualControl", "runTimeControl runTimeControl1")
    assert s.evidence == "Stopping calculation"


def test_planted_a_run_time_control_stop_line_removed(tmp_path):
    case = _copy(tmp_path, SHIPPED)
    _with_rtc(case)
    _rtc_log(case, met=False)
    s = _stop(case)
    assert (s.condition, s.met) == ("unexplained", False) and s.unexplained_unmet


def test_planted_a_run_time_control_only_in_control_dict_is_declared(tmp_path):
    """The log shows no runTimeControl at all (its lines filtered out): controlDict declares it,
    and nothing shows it met."""
    case = _copy(tmp_path, SHIPPED)
    _with_rtc(case)
    _edit(case, "\nSIMPLE: convergence criteria", "\nSIMPLE: no convergence criteria found. "
          "Calculations will run for 2000 steps.")
    _edit(case, CONVERGED + "\n", "")
    s = _stop(case)
    assert s.declared == ("runTimeControl runTimeControl1",)
    assert (s.condition, s.met) == ("unexplained", False) and s.unexplained_unmet


@pytest.mark.parametrize("line, condition", [
    (SIG_STOP, "signal"), (ORG_CLOCK, "clock"), (ABORT, "launcher"),
])
def test_planted_a_stop_from_outside_that_ended_with_end(tmp_path, line, condition):
    case = _copy(tmp_path, SHIPPED)
    _edit(case, CONVERGED + "\n", line)
    s = _stop(case)
    assert s.condition == condition and s.from_outside
    assert s.evidence == line.strip()


@pytest.mark.parametrize("line, condition", [(SLURM_LIMIT, "clock"), (SLURM_CANCEL, "launcher"),
                                             ("Terminated\n", "signal")])
def test_planted_a_launcher_line_on_a_cut_log(tmp_path, line, condition):
    case = _copy(tmp_path, T3A)
    text = _log(case).read_text()
    cut = text[: text.index("Time = 600\n")]
    _log(case).write_text(cut + line)
    s = _stop(case)
    assert s.condition == condition and s.from_outside and s.at == 599


def test_planted_a_cut_log_with_no_word_is_not_ended(tmp_path):
    case = _copy(tmp_path, T3A)
    text = _log(case).read_text()
    _log(case).write_text(text[: text.index("Time = 600\n")])
    s = _stop(case)
    assert s.condition == "not_ended" and not s.from_outside and s.at == 599


def test_planted_stop_at_write_now(tmp_path):
    case = _copy(tmp_path, SHIPPED)
    cd = case / "system" / "controlDict"
    cd.write_text(cd.read_text().replace("stopAt          endTime;", "stopAt          writeNow;"))
    _edit(case, CONVERGED + "\n", "")
    s = _stop(case)
    assert s.condition == "stop_at" and s.evidence == "stopAt writeNow"
    assert not s.from_outside and not s.unexplained_unmet       # a cause stated


def test_a_log_alone_reads_the_criterion_the_solver_printed():
    """A corpus log with its sidecar: SIMPLE's printed residualControl, met."""
    from courant.spec import stop_reason

    corpus = ROOT / "certification" / "corpus"
    inputs = from_path(corpus / "simpleFoam_pitzDaily__healthy.log.gz",
                       corpus / "simpleFoam_pitzDaily__healthy.case.json", checks="next")
    s = stop_reason.of_inputs(inputs)
    assert s.condition == "residual_control" and s.met is True


# ---------------------------------------------------------------- an appended restart
CORPUS = ROOT / "certification" / "corpus"


def _appended_log(tmp_path: Path, first_of) -> Path:
    """A log given alone (read whole: no section is cut from it), as `simpleFoam >> log` leaves
    it after a restart: a first segment `first_of(text)`, stopped from outside, then the corpus
    pitzDaily run in full (parser.py rule 3 reads the appended restart as the run)."""
    import gzip

    text = gzip.decompress((CORPUS / "simpleFoam_pitzDaily__healthy.log.gz").read_bytes()).decode()
    log = tmp_path / "log.simpleFoam"
    log.write_text(first_of(text) + text)
    return log


def _alone(log: Path, mode: str = "next"):
    return from_path(log, CORPUS / "simpleFoam_pitzDaily__healthy.case.json", checks=mode)


@pytest.mark.parametrize("first_of", [
    lambda t: t.replace(CONVERGED + "\n", SIG_STOP),                       # signal, then End
    lambda t: t[: t.index("Time = 150\n")] + SLURM_LIMIT,                  # Slurm's clock
    lambda t: t[: t.index("Time = 150\n")] + SLURM_CANCEL,                 # Slurm's cancel
], ids=["signal", "clock", "launcher"])
def test_a_stop_from_outside_in_an_earlier_segment_is_not_this_runs(tmp_path, first_of):
    """Review finding (T-STOP-REASON, major): a signal, clock or launcher line of an earlier
    segment of an appended log does not decide the stop of the segment the run ends with."""
    from courant.spec import stop_reason

    log = _appended_log(tmp_path, first_of)
    s = stop_reason.of_inputs(_alone(log))
    assert (s.condition, s.met, s.evidence) == ("residual_control", True, CONVERGED)
    assert not s.from_outside
    nxt, default = verify_inputs(_alone(log)), verify_inputs(_alone(log, "default"))
    assert (nxt.verdict, nxt.rule) == (default.verdict, default.rule)
    assert not [x for x in nxt.not_assessed
                if x.startswith(sentences.READING_NOT_READ.split("{")[0])
                and "own end" in x]


def test_a_stop_from_outside_in_the_last_segment_still_counts(tmp_path):
    """The other way: a full first segment, then a restart a signal stopped."""
    from courant.spec import stop_reason

    log = _appended_log(tmp_path, lambda t: t)
    first, last = log.read_text().rsplit(CONVERGED + "\n", 1)
    log.write_text(first + SIG_STOP + last)
    s = stop_reason.of_inputs(_alone(log))
    assert s.condition == "signal" and s.from_outside
    v = verify_inputs(_alone(log))
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")


def test_a_case_directory_under_next_is_cut_to_its_last_solver_section(tmp_path):
    """In a case directory `next` already reads the log's last solver section (VER-24,
    `ingest._section`), so an earlier segment's stop never reaches the reading there."""
    case = _copy(tmp_path, SHIPPED)
    text = _log(case).read_text()
    _log(case).write_text(text.replace(CONVERGED + "\n", SIG_STOP) + text)
    s = _stop(case)
    assert s.condition == "residual_control" and not s.from_outside


# ---------------------------------------------------------------- OpenFOAM.org's SIMPLE
FORKS = ROOT / "tests" / "fixtures" / "forks"


def _fork_case(tmp_path: Path, fork: str, log: str) -> Path:
    """A committed fork fixture's case: its inputs and its solver log, unpacked."""
    import gzip
    import tarfile

    src = FORKS / fork / "steady_pitzdaily__healthy"
    case = tmp_path / fork
    case.mkdir()
    with tarfile.open(src / "inputs.tar.gz") as tar:
        tar.extractall(case, filter="data")
    (case / log).write_bytes(gzip.decompress((src / f"{log}.gz").read_bytes()))
    return case


@pytest.mark.parametrize("fork, log, n", [("foundation-14", "log.foamRun", 285),
                                          ("foundation-10", "log.simpleFoam", 287)])
def test_foundation_simple_residual_control_is_declared_and_met(tmp_path, fork, log, n):
    """Review finding (T-STOP-REASON, major): OpenFOAM.org prints `SIMPLE: Convergence criteria
    found` (its committed logs), not v2406's `SIMPLE: convergence criteria`. A converged run
    there declares its residualControl and meets it; the sentence does not contradict itself."""
    from courant.spec import stop_reason

    case = _fork_case(tmp_path, fork, log)
    assert "SIMPLE: Convergence criteria found\n" in (case / log).read_text()
    s = _stop(case)
    assert (s.condition, s.declared, s.met) == ("residual_control", ("residualControl",), True)
    assert s.evidence == f"SIMPLE solution converged in {n} iterations"
    # The time is the parser's: these logs print `Time = 1s`, which it reads as no step time
    # without the fork's pair, so the sentence says "an unread time" (not this node's reading).
    said = stop_reason.sentence(s)
    assert said.startswith(f"Why the run stopped ({log}): its residualControl was met at ")
    assert f"('SIMPLE solution converged in {n} iterations')" in said
    assert said.endswith("; the case's own stopping criteria (residualControl) were met.")
    assert "no stopping criterion" not in said


def test_foundation_simple_without_its_converged_line_declares_a_criterion_not_met(tmp_path):
    """On the Foundation fork too, the header alone declares the residualControl, and a run
    without the converged line has it not met. Where the run ended against its endTime needs the
    last step's time, which the parser does not read from these logs' `Time = 1s` without the
    fork's pair, so the end is "ended" (its endTime not compared), not "unexplained"."""
    case = _fork_case(tmp_path, "foundation-14", "log.foamRun")
    log = case / "log.foamRun"
    log.write_text(log.read_text().replace("SIMPLE solution converged in 285 iterations\n", ""))
    s = _stop(case)
    assert (s.declared, s.met) == (("residualControl",), False)
    assert s.at is None and s.condition == "ended" and not s.unexplained_unmet
    from courant.spec import stop_reason

    assert stop_reason.sentence(s) == (
        "Why the run stopped (log.foamRun): it ended at an unread time; where that is against "
        "its endTime 300 was not read; the case's own stopping criteria (residualControl) were "
        "not met.")


def test_the_converged_line_alone_shows_a_residual_control_declared(tmp_path):
    """A log with the solver's converged line and no header (a header filtered out): the solver
    prints that line only when a residualControl is declared."""
    case = _copy(tmp_path, SHIPPED)
    _edit(case, "\nSIMPLE: convergence criteria", "\nSIMPLE: criteria filtered")
    s = _stop(case)
    assert (s.condition, s.declared, s.met) == ("residual_control", ("residualControl",), True)


# ---------------------------------------------------------------- one rule for every reader
def test_a_run_time_control_only_in_control_dict_is_not_own_for_every_reader(tmp_path):
    """Review finding (T-STOP-REASON, major): under next the ended-short line, the STOPPED
    sentence and the rule read the same end. A runTimeControl in controlDict the log does not
    show met is not the case's own stop for any of them; by the default it still "may end it"."""
    case = _copy(tmp_path, SHIPPED)
    _with_rtc(case)
    _rtc_log(case, met=False)
    nxt = _verdict(case)
    short = [x for x in nxt.not_assessed if x.startswith(sentences.ENDED_SHORT.split("{")[0])]
    assert len(short) == 1 and "282" in short[0] and "2000" in short[0], nxt.not_assessed
    assert "neither the log nor controlDict names why" in _stopped_line(nxt)
    assert (nxt.verdict, nxt.rule) == ("insufficient", "VER-5.17")
    default = _verdict(case, "default")
    assert not [x for x in default.not_assessed
                if x.startswith(sentences.ENDED_SHORT.split("{")[0])]


def test_end_against_logged_only_drops_the_control_dict_fallback(tmp_path):
    from courant.spec import as_run
    from courant.spec.model import DEFAULT_REL_TOL

    case = _copy(tmp_path, SHIPPED)
    _with_rtc(case)
    _rtc_log(case, met=False)
    inputs = from_path(case, checks="next")
    from courant.case.config import CaseConfig
    from courant.verify.pipeline import parser_for
    from courant.watcher.exitcode import verdict_exit_code

    code = verdict_exit_code(inputs.log_text, inputs.exit_code, inputs.checks)
    config = CaseConfig.from_view(inputs.config_view, read_here=True)
    events = parser_for(inputs, config).parse_text(inputs.log_text, return_code=code)
    run = as_run.Run(inputs.log_text, inputs.log_name, tuple(events), exit_code=code)
    text = as_run.control_text(case)
    assert as_run.end_against(run, 2000, rel=DEFAULT_REL_TOL, control_text=text)[0] == "own"
    assert as_run.end_against(run, 2000, rel=DEFAULT_REL_TOL, control_text=text,
                              logged_only=True)[0] == "before"


# ---------------------------------------------------------------- the sentence
def test_the_sentence_is_one_function_filled_from_a_registered_template(tmp_path):
    from courant.spec import stop_reason

    s = _stop(_copy(tmp_path, SHIPPED))
    said = stop_reason.sentence(s)
    assert said == ("Why the run stopped (log.simpleFoam): its residualControl was met at "
                    "t = 282 ('SIMPLE solution converged in 282 iterations'), before its endTime "
                    "2000; the case's own stopping criteria (residualControl) were met.")
    assert sentences.cause_of(said) == "run"
    assert sentences.NOT_CHECKED_CAUSE[sentences.STOPPED] == "run"


def test_the_sentence_says_a_criterion_not_met(tmp_path):
    from courant.spec import stop_reason

    said = stop_reason.sentence(_stop(_copy(tmp_path, AIRFOIL)))
    assert said == ("Why the run stopped (log.simpleFoam): it reached its endTime 500 at "
                    "t = 500; the case's own stopping criteria (residualControl) were not met.")


# ---------------------------------------------------------------- every verdict names it
@pytest.mark.parametrize("name", [SHIPPED, AIRFOIL, T3A, CRASHED])
def test_every_verdict_names_why_the_run_stopped_under_next(tmp_path, name):
    case = _copy(tmp_path, name)
    nxt = _verdict(case)
    _stopped_line(nxt)
    default = _verdict(case, "default")
    assert not [s for s in default.not_assessed if s.startswith("Why the run stopped")]
    # the sentence moves no verdict on a real run
    assert (nxt.verdict, nxt.rule) == (default.verdict, default.rule)


@pytest.mark.parametrize("name", [SHIPPED, AIRFOIL, T3A, CRASHED])
def test_with_the_switch_off_next_is_unchanged(tmp_path, monkeypatch, name):
    case = _copy(tmp_path, name)
    on = _verdict(case)
    _off(monkeypatch)
    off = _verdict(case)
    assert [s for s in on.not_assessed if s != _stopped_line(on)] == list(off.not_assessed)
    assert (on.verdict, on.rule) == (off.verdict, off.rule)


# ---------------------------------------------------------------- the rule
@pytest.mark.parametrize("line", [SIG_STOP, ORG_CLOCK, ABORT])
def test_a_run_stopped_from_outside_is_never_accepted(tmp_path, monkeypatch, line):
    case = _copy(tmp_path, SHIPPED)
    _edit(case, CONVERGED + "\n", line)
    nxt = _verdict(case)
    assert (nxt.verdict, nxt.rule) == ("insufficient", "VER-5.17")
    assert any(r.code == "insufficient.reading_incomplete" for r in nxt.reasons)
    assert any(s.startswith(sentences.READING_NOT_READ.split("{")[0]) and line.strip()[:40] in s
               for s in nxt.not_assessed)
    # the default, and next with the switch off, accept it (the run's residuals converged)
    assert _verdict(case, "default").verdict == "accept"
    _off(monkeypatch)
    assert _verdict(case).verdict == "accept"


def test_a_clock_stopped_run_given_exit_0_is_never_accepted(tmp_path, monkeypatch):
    """A cut log with Slurm's time limit, the caller's exit code 0: by the default accepted
    (the run is taken as finished), under next insufficient."""
    case = _copy(tmp_path, T3A)
    text = _log(case).read_text()
    _log(case).write_text(text[: text.index("Time = 600\n")] + SLURM_LIMIT)
    assert _verdict(case, "default", exit_code=0).verdict == "accept"
    nxt = _verdict(case, exit_code=0)
    assert (nxt.verdict, nxt.rule) == ("insufficient", "VER-5.17")
    # without the exit code it is VER-5.16's, as before, and names the clock
    cut = _verdict(case)
    assert (cut.verdict, cut.rule) == ("insufficient", "VER-5.16")
    assert "DUE TO TIME LIMIT" in _stopped_line(cut)


def test_the_converged_line_removed_is_insufficient_under_next(tmp_path, monkeypatch):
    case = _copy(tmp_path, SHIPPED)
    _edit(case, CONVERGED + "\n", "")
    nxt = _verdict(case)
    assert (nxt.verdict, nxt.rule) == ("insufficient", "VER-5.17")
    assert _verdict(case, "default").verdict == "accept"
    _off(monkeypatch)
    assert _verdict(case).verdict == "accept"


def test_a_run_time_control_stop_line_removed_is_insufficient_and_met_is_accepted(tmp_path):
    met = _copy(tmp_path / "met", SHIPPED)
    _with_rtc(met)
    _rtc_log(met, met=True)
    assert _verdict(met).verdict == "accept"
    unmet = _copy(tmp_path / "unmet", SHIPPED)
    _with_rtc(unmet)
    _rtc_log(unmet, met=False)
    nxt = _verdict(unmet)
    assert (nxt.verdict, nxt.rule) == ("insufficient", "VER-5.17")
    # by the default the runTimeControl in controlDict "may end it", and it is accepted
    assert _verdict(unmet, "default").verdict == "accept"


def test_a_stop_at_is_a_cause_and_moves_nothing(tmp_path):
    case = _copy(tmp_path, SHIPPED)
    cd = case / "system" / "controlDict"
    cd.write_text(cd.read_text().replace("stopAt          endTime;", "stopAt          writeNow;"))
    _edit(case, CONVERGED + "\n", "")
    nxt, default = _verdict(case), _verdict(case, "default")
    assert (nxt.verdict, nxt.rule) == (default.verdict, default.rule)
    assert "stopAt writeNow" in _stopped_line(nxt)


def test_a_crash_stays_a_reject(tmp_path):
    v = _verdict(_copy(tmp_path, CRASHED))
    assert (v.verdict, v.rule) == ("reject", "VER-5.2")


def test_apply_stop_lowers_only_an_accept():
    from courant.spec.stop_reason import Stop
    from courant.verify import policy

    outside = Stop("signal", "log", at=1.0, end_time=2.0, evidence="x")
    unmet = Stop("unexplained", "log", at=1.0, end_time=2.0, declared=("residualControl",),
                 met=False)
    plain = Stop("end_time", "log", at=2.0, end_time=2.0, declared=("residualControl",),
                 met=False)
    for s in (outside, unmet):
        assert policy.apply_stop("TRUSTWORTHY", "VER-5.6", s) == ("NOT_ASSESSABLE", "VER-5.17")
        assert policy.apply_stop("NOT_TRUSTWORTHY", "VER-5.4", s) == ("NOT_TRUSTWORTHY", "VER-5.4")
        assert policy.apply_stop("NOT_ASSESSABLE", "VER-5.16", s) == ("NOT_ASSESSABLE", "VER-5.16")
    assert policy.apply_stop("TRUSTWORTHY", "VER-5.6", plain) == ("TRUSTWORTHY", "VER-5.6")
    assert policy.apply_stop("TRUSTWORTHY", "VER-5.6", None) == ("TRUSTWORTHY", "VER-5.6")


# ---------------------------------------------------------------- the specification's endTime
END_TIME = {"name": "end time", "file": "system/controlDict", "key": "endTime", "value": 2000}


def _spec(where: Path) -> Path:
    where.mkdir(parents=True, exist_ok=True)
    path = where / "spec.json"
    path.write_text(json.dumps({"schema": "courant.spec/1", "items": [END_TIME]}))
    return path


def _end_item(v):
    return next(i for i in v.conformance.items if i.name == "end time")


def test_spec_a_run_that_met_its_own_criterion_conforms(tmp_path):
    case = _copy(tmp_path, SHIPPED)
    v = _verdict(case, spec=_spec(tmp_path / "s"))
    assert _end_item(v).conforms is True and v.verdict == "accept"


def test_spec_a_run_stopped_from_outside_before_its_end_time_is_a_nonconformance(tmp_path,
                                                                               monkeypatch):
    case = _copy(tmp_path, T3A)
    text = _log(case).read_text()
    _log(case).write_text(text[: text.index("Time = 600\n")] + SLURM_LIMIT)
    spec = tmp_path / "s" / "spec.json"
    spec.parent.mkdir()
    spec.write_text(json.dumps({"schema": "courant.spec/1", "items": [
        dict(END_TIME, value=1000)]}))
    v = _verdict(case, spec=spec)
    item = _end_item(v)
    assert item.conforms is False and item.found == "599"
    assert (v.verdict, v.rule) == ("reject", "VER-5.7")
    # the default (and the switch off) cannot say it was not reached: the deck's 1000 conforms
    assert _end_item(_verdict(case, "default", spec=spec)).conforms is True
    _off(monkeypatch)
    assert _end_item(_verdict(case, spec=spec)).conforms is True


def test_spec_a_run_time_control_not_shown_met_is_not_the_cases_own_stop(tmp_path, monkeypatch):
    case = _copy(tmp_path, SHIPPED)
    _with_rtc(case)
    _rtc_log(case, met=False)
    spec = _spec(tmp_path / "s")
    v = _verdict(case, spec=spec)
    assert _end_item(v).conforms is False and _end_item(v).found == "282"
    assert v.verdict == "reject"
    _off(monkeypatch)
    assert _end_item(_verdict(case, spec=spec)).conforms is True


def test_default_is_unchanged_on_every_planted_case(tmp_path, monkeypatch):
    """The default never reads the stop: each planted case's default verdict is its verdict with
    the switch patched off under the default too, byte for byte."""
    cases = []
    for i, line in enumerate((SIG_STOP, ORG_CLOCK, ABORT, "")):
        case = _copy(tmp_path / str(i), SHIPPED)
        _edit(case, CONVERGED + "\n", line)
        cases.append(case)
    before = [verify_path(c).to_json() for c in cases]
    _off(monkeypatch)
    assert [verify_path(c).to_json() for c in cases] == before


# ---------------------------------------------------------------- with CONV-15's settled.*
def test_stop_reason_and_settled_together(tmp_path, monkeypatch):
    """Every switch of `next` on, `settled.*` among them. pitzDaily shipped met its own
    residualControl, and its monitored answer had not settled: the stop moves nothing and names
    the criterion met, and CONV-15 holds the accept (`answer_unsettled`, cause `run`). A stop
    from outside is held first, as `reading_incomplete`, and CONV-15 adds no second hold. The
    other real runs keep the default's verdict."""
    monkeypatch.setattr(checks, "enabled", _ENABLED)
    case = _copy(tmp_path / "shipped", SHIPPED)
    nxt = _verdict(case)
    assert _verdict(case, "default").verdict == "accept"
    assert (nxt.verdict, nxt.rule) == ("insufficient", "VER-5.17")
    assert [r.code for r in nxt.reasons if r.kind == "insufficient"] == [
        "insufficient.answer_unsettled"]
    assert "its residualControl was met at t = 282" in _stopped_line(nxt)
    assert sum(s.startswith("Not settled, so the run is not accepted") for s in nxt.not_assessed) \
        == 1
    assert not any(s.startswith(sentences.READING_NOT_READ.split("{")[0])
                   for s in nxt.not_assessed)
    # a stop from outside on the same run: the stop's hold, and no second
    outside = _copy(tmp_path / "outside", SHIPPED)
    _edit(outside, CONVERGED + "\n", SIG_STOP)
    held = _verdict(outside)
    assert (held.verdict, held.rule) == ("insufficient", "VER-5.17")
    assert [r.code for r in held.reasons if r.kind == "insufficient"] == [
        "insufficient.reading_incomplete"]
    assert not any(s.startswith("Not settled") for s in held.not_assessed)
    for name in (AIRFOIL, T3A, CRASHED):
        run = _copy(tmp_path, name)
        both, default = _verdict(run), _verdict(run, "default")
        assert (both.verdict, both.rule) == (default.verdict, default.rule), name
        _stopped_line(both)
