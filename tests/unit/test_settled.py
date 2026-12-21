"""TRD CONV-15 (T-SETTLED, G-UNIT-SETTLED): a settled answer before an accept.

The convergence block's settling tests (MSER-5 transient removal, the trailing window's change,
the autocorrelation tests) and an iterative-error estimate in the manner of Eca and Hoekstra
enter the verdict behind `--checks next`, each its own switch, and can only lower a provisional
accept to `insufficient`. The real runs are `certification/monitored/`: six fresh v2406
tutorials with function-object monitors (RRD RM-15b, RM-16). Under the default and under `next`
before this node, four are accepted (two whose block PASSes, two whose block FAILs) and two
rejected.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path

import pytest

from courant.converge import settled
from courant.converge.assess import Clock, MonitorSeries, Options, RunMeta, assess
from courant.verify import checks, policy, sentences

ROOT = Path(__file__).resolve().parents[2]
MONITORED = ROOT / "certification" / "monitored"

#: The block PASSes and the gate accepts (healthy, fixed budget).
SETTLED_ACCEPTS = ("simpleFoam_T3A__fixed_budget", "simpleFoam_pitzDaily__fixed_budget")
#: The block FAILs (VER-5.4b off) and the gate accepts.
UNSETTLED_ACCEPTS = ("simpleFoam_pitzDailyExptInlet__fixed_budget", "simpleFoam_pitzDaily__shipped")
#: Rejected on the run's own evidence: VER-5.4 (airFoil2D) and VER-5.2 (over-relaxed).
REJECTS = {"simpleFoam_airFoil2D__shipped": "VER-5.4", "simpleFoam_pitzDaily__over_relaxation": "VER-5.2"}

CRITERIA = (checks.SETTLED_MSER, checks.SETTLED_WINDOW_CHANGE, checks.SETTLED_UNCERTAINTY,
            checks.SETTLED_ITERATIVE_ERROR)


def _verify(name: str, mode: str = "next"):
    from courant.verify.ingest import from_path
    from courant.verify.pipeline import verify_inputs_v1

    return verify_inputs_v1(from_path(MONITORED / name, checks=mode))


def _only(monkeypatch, *on: str) -> None:
    """Every settling switch off but `on`; the rest of `next` as it is."""
    real = checks.enabled
    off = set(CRITERIA) - set(on)
    monkeypatch.setattr(checks, "enabled",
                        lambda name, mode="default": False if name in off else real(name, mode))


# ------------------------------------------------------------------ the switches
def test_four_switches_ship_behind_next_in_1_1_0():
    from tests.conftest import NEXT_AFTER_100

    assert settled.CRITERIA == CRITERIA
    assert [c for c in CRITERIA] == ["settled.mser", "settled.window_change",
                                     "settled.uncertainty", "settled.iterative_error"]
    for name in CRITERIA:
        assert checks.NEXT[name] == "1.1.0" and NEXT_AFTER_100[name] == "1.1.0"
        assert name not in checks.PROMOTED
        assert not checks.enabled(name) and not checks.enabled(name, "0.8.0")
        assert checks.enabled(name, "next")


# ------------------------------------------------------------------ the policy
VERDICTS = (("TRUSTWORTHY", "VER-5.6"), ("NOT_TRUSTWORTHY", "VER-5.2"),
            ("NOT_TRUSTWORTHY", "VER-5.4"), ("NOT_TRUSTWORTHY", "VER-5.7"),
            ("NOT_ASSESSABLE", "VER-5.16"), ("NOT_ASSESSABLE", "VER-5.10"),
            ("NOT_ASSESSABLE", "VER-5.19"))


@pytest.mark.parametrize("verdict,rule", VERDICTS)
@pytest.mark.parametrize("held", [(), ("a settled answer: x",)])
def test_apply_settled_only_lowers_an_accept(verdict, rule, held):
    """Accept -> insufficient (VER-5.17) when anything is held; every other verdict and rule
    stands, and nothing becomes an accept or a reject."""
    out = policy.apply_settled(verdict, rule, held)
    if verdict == "TRUSTWORTHY" and held:
        assert out == ("NOT_ASSESSABLE", "VER-5.17")
    else:
        assert out == (verdict, rule)


# ------------------------------------------------------------------ real runs
@pytest.mark.parametrize("name", SETTLED_ACCEPTS + UNSETTLED_ACCEPTS + tuple(REJECTS))
def test_the_default_is_unchanged_on_the_monitored_runs(name):
    v = _verify(name, "default")
    expected = ("NOT_TRUSTWORTHY", REJECTS[name]) if name in REJECTS else ("TRUSTWORTHY", "VER-5.6")
    assert (v.verdict, v.rule) == expected
    assert not any("settled." in line for line in v.not_assessed)


@pytest.mark.parametrize("name", SETTLED_ACCEPTS)
def test_a_settled_accept_stays_an_accept(name):
    v = _verify(name)
    assert (v.verdict, v.rule) == ("TRUSTWORTHY", "VER-5.6")
    assert v.convergence is not None and v.convergence.status == "PASS"
    assert not any("settled." in line for line in v.not_assessed)


@pytest.mark.parametrize("name", UNSETTLED_ACCEPTS)
def test_an_unsettled_accept_is_insufficient(name):
    v = _verify(name)
    assert v.convergence is not None and v.convergence.status == "FAIL"
    assert (v.verdict, v.rule) == ("NOT_ASSESSABLE", "VER-5.17")
    line = next(x for x in v.not_assessed if "settled." in x)
    assert line.startswith("Not settled, so the run is not accepted: a settled answer")
    assert "(settled.window_change)" in line and "(settled.iterative_error)" in line
    # every sample was read: the cause is the run's, and the code is VER-5.17's second code,
    # with its own sentence, method and next action (review finding, 17 Dec 2026)
    assert sentences.cause_of(line) == "run"
    assert not any(x.startswith("Not read, so the run is not accepted") for x in v.not_assessed)
    entry = sentences.insufficient_for(v.rule, v.not_assessed)
    assert entry is sentences.INSUFFICIENT["answer_unsettled"] and entry.cause == "run"
    # `say.actions` (under next) says one sentence per cited code, the insufficient code first
    assert v.next_action is not None
    assert v.next_action.startswith(sentences.NEXT_ACTION["answer_unsettled"])
    assert "give Courant the files" not in v.next_action
    from courant.verify.verdict2 import to_v2

    reason = next(r for r in to_v2(v).reasons if r.kind == "insufficient")
    assert (reason.code, reason.summary) == ("insufficient.answer_unsettled",
                                             sentences.ANSWER_UNSETTLED)
    assert "CONV-15" in reason.method and "reading check" not in reason.method
    assert reason.value == sentences.answer_unsettled_in(v.not_assessed)
    assert reason.value and "(settled.window_change)" in reason.value


@pytest.mark.parametrize("name", tuple(REJECTS))
def test_a_reject_is_never_moved(name, monkeypatch):
    for k in range(len(CRITERIA) + 1):
        for on in itertools.combinations(CRITERIA, k):
            with monkeypatch.context() as mp:
                _only(mp, *on)
                v = _verify(name)
            assert (v.verdict, v.rule) == ("NOT_TRUSTWORTHY", REJECTS[name]), on


#: On the two unsettled accepts, which criteria hold each alone (measured on the files, 16 Dec
#: 2026): the window and u_it on both; no autocorrelation or MSER finding on a steady run here.
ALONE = {checks.SETTLED_MSER: False, checks.SETTLED_WINDOW_CHANGE: True,
         checks.SETTLED_UNCERTAINTY: False, checks.SETTLED_ITERATIVE_ERROR: True}


@pytest.mark.parametrize("criterion", CRITERIA)
def test_each_criterion_alone_on_real_runs(criterion, monkeypatch):
    _only(monkeypatch, criterion)
    for name in SETTLED_ACCEPTS:
        assert _verify(name).verdict == "TRUSTWORTHY"
    for name in UNSETTLED_ACCEPTS:
        v = _verify(name)
        lines = [x for x in v.not_assessed if "settled." in x]
        if ALONE[criterion]:
            assert (v.verdict, v.rule) == ("NOT_ASSESSABLE", "VER-5.17")
            assert len(lines) == 1 and f"({criterion})" in lines[0]
            assert all(f"({c})" not in lines[0] for c in CRITERIA if c != criterion)
        else:
            assert (v.verdict, v.rule) == ("TRUSTWORTHY", "VER-5.6") and not lines


def test_without_a_case_directory_nothing_is_held():
    """A log alone has no monitors: the block is not computed and nothing is held."""
    from courant.verify.ingest import from_path
    from courant.verify.pipeline import verify_inputs_v1

    log = MONITORED / "simpleFoam_pitzDaily__shipped" / "log.simpleFoam"
    v = verify_inputs_v1(from_path(log, checks="next"))
    assert v.convergence is None
    assert not any("settled." in line for line in v.not_assessed)


# ------------------------------------------------------------------ series
def _steady(values, column="total_x", mid="forces/force:total_x"):
    times = [float(i + 1) for i in range(len(values))]
    m = MonitorSeries(mid, column, "postProcessing/forces/0/force.dat", times, values)
    return assess([m], {}, Clock(), RunMeta(regime="steady", regime_basis="config"))


def _transient(values, average: bool):
    times = [0.01 * (i + 1) for i in range(len(values))]
    m = MonitorSeries("probe/p:p", "p", "postProcessing/probe/0/p", times, values)
    return assess([m], {}, Clock(), RunMeta(regime="transient", regime_basis="config"),
                  Options(transient_average=average))


def _names(found):
    return {u.criterion for u in found}


def _noise(n, seed=7, amp=1.0):
    import random

    rng = random.Random(seed)
    return [amp * rng.gauss(0.0, 1.0) for _ in range(n)]


def test_each_criterion_alone_on_series():
    drifting = [10.0 + 0.01 * i for i in range(2000)]                    # trailing window moves
    cycle = [10.0 + 0.5 * math.sin(2 * math.pi * i / 40) for i in range(2000)]   # limit cycle
    slow = [10.0 + 3.0 * math.exp(-i / 600.0) for i in range(2000)]      # geometric, still far
    conv = {name: _steady(v) for name, v in
            (("drifting", drifting), ("cycle", cycle), ("slow", slow))}
    assert conv["drifting"].status == "FAIL" and conv["cycle"].status == "FAIL"
    assert _names(settled.unsettled(conv["drifting"], [checks.SETTLED_WINDOW_CHANGE])) == \
        {checks.SETTLED_WINDOW_CHANGE}
    assert _names(settled.unsettled(conv["cycle"], [checks.SETTLED_UNCERTAINTY])) == \
        {checks.SETTLED_UNCERTAINTY}
    assert _names(settled.unsettled(conv["cycle"], [checks.SETTLED_WINDOW_CHANGE])) == set()
    assert _names(settled.unsettled(conv["slow"], [checks.SETTLED_ITERATIVE_ERROR])) == \
        {checks.SETTLED_ITERATIVE_ERROR}
    # a criterion not asked holds nothing
    for c in conv.values():
        assert settled.unsettled(c, ()) == ()
    # MSER-5, on a declared time average still in its initial transient (CONV.MONOTONE_DRIFT)
    ramp = [5.0 * (1.0 - math.exp(-i / 2000.0)) + 0.001 * x for i, x in enumerate(_noise(1000))]
    t = _transient(ramp, average=True)
    assert any(f.code == "CONV.MONOTONE_DRIFT" for f in t.findings)
    assert _names(settled.unsettled(t, [checks.SETTLED_MSER])) == {checks.SETTLED_MSER}
    assert settled.unsettled(_steady(ramp), [checks.SETTLED_MSER]) == ()


def test_a_settled_steady_series_holds_nothing():
    values = [2.0 + 1.5 * math.exp(-i / 40.0) for i in range(2000)]
    conv = _steady(values)
    assert conv.status == "PASS"
    assert settled.unsettled(conv, CRITERIA) == ()


def test_a_transient_run_without_a_declared_average_is_never_held():
    """CONV-7a stays: a transient run is judged on stationarity only when the user declares a
    time average, so without one no criterion holds it, however it moves."""
    ramp = [5.0 * (1.0 - math.exp(-i / 2000.0)) + 0.001 * x for i, x in enumerate(_noise(1000))]
    conv = _transient(ramp, average=False)
    assert not conv.counted
    assert settled.unsettled(conv, CRITERIA) == ()


def test_iterative_error_recovers_a_geometric_remainder():
    q_inf, a, r = 3.0, 2.0, 0.995
    values = [q_inf + a * r ** i for i in range(1500)]
    est = settled.iterative_error(values)
    true = abs(values[-1] - q_inf)
    assert est.estimate is not None and est.reason is None
    assert abs(est.estimate - true) / true < 0.05
    assert est.slope == pytest.approx(math.log(r), rel=1e-6)


def test_an_alternating_decaying_series_the_block_passes_holds_nothing():
    """Review finding (17 Dec 2026): a monitor that converges with a decaying alternation, which
    the block PASSes, is not held. Its differences change sign, each about twice the deviation,
    so the monotone geometric remainder (about 2 at r = 0.999) does not apply: u_it is half the
    window's range, about 1e-3, against the tolerance 0.1."""
    values = [10.0 + 0.0074 * (-0.999) ** i for i in range(2000)]
    conv = _steady(values)
    assert conv.status == "PASS"
    read = conv.steady["forces/force:total_x"]
    est = settled.iterative_error(read.values, read.smooth)
    assert est.form == settled.HALF_RANGE and est.estimate is not None
    assert est.estimate < 2.0e-3 < read.limit
    assert settled.unsettled(conv, CRITERIA) == ()


def test_an_iteration_oscillation_is_read_as_the_block_read_it():
    """Where the block judged a period-2 iteration oscillation by one period's mean (CONV-6c,
    `values_read_as`), u_it is estimated on those means: a geometric approach under the
    alternation is recovered, and a settled one holds nothing."""
    q_inf, a, r = 10.0, 1.0, 0.995
    values = [q_inf + a * r ** i + 0.05 * (-1) ** i for i in range(1500)]
    conv = _steady(values)
    row = conv.data["monitors"]["forces/force:total_x"]
    read = conv.steady["forces/force:total_x"]
    assert read.smooth == 2 and "one period" in row["values_read_as"]
    est = settled.iterative_error(read.values, read.smooth)
    assert est.form == settled.GEOMETRIC and est.smooth == 2
    true = abs(sum(values[-2:]) / 2 - q_inf)
    assert est.estimate is not None and abs(est.estimate - true) / true < 0.05
    # on each sample the alternation hides the approach: nothing would be estimated
    assert settled.iterative_error(read.values).estimate is None


def test_iterative_error_reads_the_blocks_own_tolerance():
    """Review finding (17 Dec 2026): one tolerance in the monitor's units (CONV-8), the one
    `assess._limit` gives the block's bars; `settled` keeps no copy of it."""
    from courant.converge.assess import _limit
    from courant.converge.scale import Tolerance

    assert not hasattr(settled, "_limit")
    conv = _steady([2.0 + 1.5 * math.exp(-i / 300.0) for i in range(2000)])
    row = conv.data["monitors"]["forces/force:total_x"]
    tol = Tolerance(row["tolerance"]["branch"], row["tolerance"]["value"], "default")
    assert conv.steady["forces/force:total_x"].limit == \
        _limit(tol, row["scale"]["value"])


def test_iterative_error_of_a_constant_tail_is_zero():
    values = [1.0 + math.exp(-i / 10.0) for i in range(100)] + [1.0] * 400
    values[100:] = [values[99]] * 400
    est = settled.iterative_error(values)
    assert est.estimate == 0.0


@pytest.mark.parametrize("values,reason", [
    ([1.0 + 1e-12 * x for x in _noise(1000)], "differences not falling"),       # round-off
    ([1.0 + (1e-6 if i % 50 == 0 else 0.0) for i in range(1000)], "too few changes"),
    ([1.0 + 0.1 * math.exp(-i / 30.0) for i in range(150)], "too few samples"),
])
def test_iterative_error_not_estimated_holds_nothing(values, reason):
    est = settled.iterative_error(values)
    assert est.estimate is None and est.reason == reason


def test_iterative_error_on_real_settled_monitors_holds_nothing():
    """On the 15 counted monitors of the two healthy accepts, u_it is either not estimated or
    within the monitor's own tolerance."""
    from courant.converge import convergence_path

    for name in SETTLED_ACCEPTS:
        conv = convergence_path(MONITORED / name)
        assert settled.unsettled(conv, [checks.SETTLED_ITERATIVE_ERROR]) == ()


def test_settled_is_pure():
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(settled))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not {"open", "Path", "subprocess", "random", "time"} & names
    assert not {"read_text", "read_bytes", "open"} & attrs
    values = [2.0 + 1.5 * math.exp(-i / 300.0) for i in range(2000)]
    assert settled.unsettled(_steady(values), CRITERIA) == settled.unsettled(_steady(values), CRITERIA)
