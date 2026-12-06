"""G-UNIT-READING: the reading check and the residuals that are the flow's (TRD APL-7, APL-9;
T-READING-1), both behind `--checks next`.

APL-9 (`residual.flow_fields`): every residual-reading check judges only the fields the solver's
own equations or its turbulence model solve (`convergence.residual_scope`, from the generated
tables of APL-8). RRD RM-39's shapes are reproduced with synthetic logs written here (no RM-40
case is read): contactAngleCavity (pimpleFoam, the flow at 1e-8, the mesh motion's
`cellMotionUy` at 0.07), inclinedPlaneFilm (a finite-area film's `Uf_film`), buoyantPimpleFoam
with fvDOM's `ILambda_*`, interFoam's `pcorr`. A non-finite residual on any field still rejects.

APL-7 (`reading.check`): before a provisional accept the gate checks its own reading (the solver
is v2406's, its pressure, velocity where `momentumPredictor` is on, and energy have residual
history, the time loop and its end were read, a Courant number printed was read); incomplete,
the accept is `insufficient`, VER-5.17, `reading_incomplete`, naming what was not read.

Zero flips inside the envelope: on the 31 certification corpus runs both switches move no byte
of the verdict (`test_checks_next.py` holds the committed GATE-13 documents under `next`, where
both are on).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from courant.events import Event, EventKind
from courant.events.core import DivergencePayload, ResidualPayload, StallPayload
from courant.forks import V2406
from courant.verify import checks, verify_path

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"
MINE = (checks.RESIDUAL_FLOW_FIELDS, checks.READING_CHECK)

BANNER = """/*---------------------------------------------------------------------------*\\
| =========                 |                                                 |
| \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |
|  \\\\    /   O peration     | Version:  2406                                  |
\\*---------------------------------------------------------------------------*/
Build  : _be01ca78-20240625 OPENFOAM=2406 version=2406
Exec   : {solver}
nProcs : 1

Create time

Starting time loop
"""


def _log(solver: str, fields, *, steps: int = 5, courant: str | None = "Courant Number mean: "
         "0.05 max: 0.3", first: dict | None = None, end: bool = True, times: bool = True) -> str:
    """A v2406 log of `solver`: `steps` time steps, each solving `fields` ({name: initial
    residual}, or a callable of the step giving them), `first` solved once before the loop."""
    out = [BANNER.format(solver=solver)]
    for name, r in (first or {}).items():
        out.append(f"GAMG:  Solving for {name}, Initial residual = {r}, Final residual = {r}, "
                   "No Iterations 1")
    for i in range(1, steps + 1):
        if times:
            out.append(f"Time = {i * 0.001:g}\n")
        if courant:
            out.append(courant)
        now = fields(i) if callable(fields) else fields
        for name, r in now.items():
            out.append(f"smoothSolver:  Solving for {name}, Initial residual = {r}, "
                       f"Final residual = {r}, No Iterations 2")
        out.append(f"ExecutionTime = {i * 0.01:g} s  ClockTime = 0 s\n")
    if end:
        out.append("End\n")
    return "\n".join(out) + "\n"


def _config(solver: str, **extra) -> dict:
    """A transient laminar case of `solver`, with a fixed step."""
    cfg = {"solver": solver, "ddt_scheme": "Euler", "delta_t": 0.001, "end_time": 0.005,
           "adjust_timestep": False, "turbulence_type": "laminar", "transport": {"nu": 1e-5},
           "write_control": "timeStep", "write_interval": 1.0}
    cfg.update(extra)
    return cfg


def _mesh() -> dict:
    return json.loads((CORPUS / "icoFoam_cavity__healthy.case.json").read_text())["mesh"]


def _verify(tmp_path: Path, log: str, config: dict, *, checks_: str = "next", off=(),
            monkeypatch=None):
    """`courant verify <log> --case-json <sidecar>` with the named NEXT behaviours off."""
    name = f"log.{config['solver']}"
    (tmp_path / name).write_text(log)
    side = tmp_path / "run.case.json"
    side.write_text(json.dumps({"config": config, "mesh": _mesh(), "solver": config["solver"]}))
    if off:
        real = checks.enabled
        monkeypatch.setattr(checks, "enabled",
                            lambda n, m="default": False if n in off else real(n, m))
    return verify_path(tmp_path / name, side, checks=checks_)


def _codes(v) -> set[str]:
    return {r.code for r in v.reasons}


# ---------------------------------------------------------------- the switches
@pytest.mark.usefixtures("checks_as_070")
def test_both_behaviours_are_next_names_of_0_8_0():
    assert checks.RESIDUAL_FLOW_FIELDS == "residual.flow_fields"
    assert checks.READING_CHECK == "reading.check"
    assert all(checks.NEXT[n] == "0.8.0" for n in MINE)
    assert not any(checks.enabled(n) for n in MINE)
    assert all(checks.enabled(n, "next") for n in MINE)


# ---------------------------------------------------------------- APL-9: whose residuals
def test_the_scope_places_each_name_by_the_solvers_own_tables():
    from courant.verification.convergence import residual_scope
    from courant.watcher.parser import LogParser

    log = _log("pimpleFoam", {"Ux": 1e-8, "Uy": 1e-8, "p": 1e-8, "cellMotionUy": 0.07,
                              "Uf_film": 0.2, "T": 0.4, "k": 1e-6, "sigmaxx": 1e-6})
    events = list(LogParser(run_id="t").parse_text(log, return_code=0))
    scope = residual_scope(events, "pimpleFoam", pair=V2406)
    assert set(scope.flow) == {"Ux", "Uy", "p", "k", "sigmaxx"}
    assert dict(scope.apart) == {"cellMotionUy": "motion", "Uf_film": "finiteAreaFilm"}
    assert scope.unplaced == ("T",)             # a function object's: not placed, never "apart"
    # only a positive, unambiguous non-flow family is set aside; an unplaced name is judged
    # (review B1: a miss must never become an accept)
    assert scope.set_aside == {"cellMotionUy", "Uf_film"}
    # a solver the tables do not read places nothing, so nothing is set aside: every field is
    # judged as 0.7.0 judged it, and a reject on that evidence stands
    for unread in ("myFoam", "foamRun"):
        other = residual_scope(events, unread, pair=V2406)
        assert other.flow == () and other.apart == () and not other.read
        assert set(other.unplaced) == set(scope.flow) | {"cellMotionUy", "Uf_film", "T"}
        assert other.set_aside == frozenset()


def test_a_multi_region_key_is_placed_by_its_field():
    from courant.verification.convergence import residual_scope

    ev = Event(run_id="t", seq=0, kind=EventKind.RESIDUAL, payload=ResidualPayload(
        iteration=1, initial_residuals={"h@heater": 1e-3, "p_rgh@air": 1e-3,
                                        "cellMotionUx@air": 0.1}))
    scope = residual_scope([ev], "chtMultiRegionFoam", pair=V2406)
    assert "p_rgh@air" in scope.flow and dict(scope.apart) == {"cellMotionUx@air": "motion"}


CONTACT_ANGLE = {"Ux": 1e-8, "Uy": 1e-8, "p": 1e-8, "cellMotionUx": 1e-9, "cellMotionUy": 0.07}


def test_contact_angle_cavity_is_not_rejected_on_its_mesh_motion(tmp_path, monkeypatch):
    """RM-39: the flow ended at 1e-8 and the mesh-motion solve alone was above the bar; the
    laminar check's "never reached tolerance" rejected it."""
    log, cfg = _log("pimpleFoam", CONTACT_ANGLE), _config("pimpleFoam")
    v = _verify(tmp_path, log, cfg)
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [r.code for r in v.reasons]
    assert not _codes(v) & {"physics.laminar_unstable", "residual.not_converged"}
    said = [s for s in v.not_assessed if "not judged by a flow residual bar" in s]
    assert said == [("cellMotionUx and cellMotionUy not judged by a flow residual bar: "
                     "cellMotionUx and cellMotionUy are the mesh motion's, not an equation of "
                     "the flow the solver solves.")]
    # the switch is what does it: off, the mesh motion's residual rejects the run
    off = _verify(tmp_path, log, cfg, off=(checks.RESIDUAL_FLOW_FIELDS,), monkeypatch=monkeypatch)
    assert (off.verdict, off.rule) == ("reject", "VER-5.4")
    assert "physics.laminar_unstable" in _codes(off)
    assert not any("flow residual bar" in s for s in off.not_assessed)


@pytest.mark.usefixtures("checks_as_070")
def test_contact_angle_cavity_under_the_default_is_judged_as_0_7_0_judged_it(tmp_path):
    v = _verify(tmp_path, _log("pimpleFoam", CONTACT_ANGLE), _config("pimpleFoam"),
                checks_="default")
    assert (v.verdict, v.rule) == ("reject", "VER-5.4")
    assert "physics.laminar_unstable" in _codes(v)


@pytest.mark.parametrize("solver, fields, family, extra", [
    # inclinedPlaneFilm: the finite-area film's velocity above the bar
    ("pimpleFoam", {"Ux": 1e-7, "Uy": 1e-7, "Uz": 1e-7, "p": 1e-7, "Uf_film": 0.2},
     "a finite-area film's", {}),
    # buoyantPimpleFoam with fvDOM: the radiation model's rays
    ("buoyantPimpleFoam", {"Ux": 1e-7, "Uy": 1e-7, "h": 1e-7, "p_rgh": 1e-7,
                           "ILambda_0_0": 0.05, "ILambda_1_0": 0.04},
     "the radiation model's", {}),
    # interFoam on a moving mesh: correctPhi's pcorr every step
    ("interFoam", {"alpha.water": 1e-3, "p_rgh": 1e-7, "pcorr": 0.5},
     "the flux correction's (pcorr)", {"phases": ["water", "air"]}),
])
def test_rm39s_non_flow_residuals_are_named_apart_and_judged_by_no_flow_bar(
        tmp_path, monkeypatch, solver, fields, family, extra):
    log, cfg = _log(solver, fields), _config(solver, **extra)
    v = _verify(tmp_path, log, cfg)
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), [r.code for r in v.reasons]
    line = next(s for s in v.not_assessed if "not judged by a flow residual bar" in s)
    assert family in line
    off = _verify(tmp_path, log, cfg, off=(checks.RESIDUAL_FLOW_FIELDS,), monkeypatch=monkeypatch)
    assert off.verdict == "reject" and "physics.laminar_unstable" in _codes(off)


def test_a_field_solved_only_before_the_loop_is_not_said(tmp_path):
    """interFoam's pcorr before its first step (damBreak's shape): no check reads it, so setting
    it aside says nothing."""
    v = _verify(tmp_path, _log("interFoam", {"alpha.water": 1e-3, "p_rgh": 1e-7},
                               first={"pcorr": 1.0}),
                _config("interFoam", phases=["water", "air"]))
    assert v.verdict == "accept"
    assert not any("flow residual bar" in s for s in v.not_assessed)


def test_a_non_finite_residual_on_any_field_still_rejects(tmp_path):
    """VER-5.2 is a law: a NaN on the mesh motion's solve rejects, whoever's field it is."""
    v = _verify(tmp_path, _log("pimpleFoam", lambda i: {
        "Ux": 1e-8, "Uy": 1e-8, "p": 1e-8, "cellMotionUy": "nan" if i == 5 else 1e-3}),
        _config("pimpleFoam"))
    assert (v.verdict, v.rule) == ("reject", "VER-5.2")
    assert "residual.nan" in _codes(v)


STEADY = {"solver": "simpleFoam", "ddt_scheme": "steadyState", "transport": {"nu": 1e-5},
          "turbulence_type": "laminar", "write_control": "timeStep", "write_interval": 1.0}


def test_a_field_the_tables_do_not_place_is_judged_as_0_7_0_judges_it(tmp_path, monkeypatch):
    """A function object's `T` on simpleFoam (None, not placed): judged by the bar under the
    switch, as without it (review B1). The tables' silence is not evidence that a residual is not
    the flow's, so a miss in them never turns a reject into an accept."""
    log = _log("simpleFoam", {"Ux": 1e-5, "Uy": 1e-5, "p": 1e-5, "T": 0.5}, courant=None)
    v = _verify(tmp_path, log, dict(STEADY))
    assert v.verdict == "reject" and "residual.not_converged" in _codes(v), \
        [r.code for r in v.reasons]
    assert not any("flow residual bar" in s for s in v.not_assessed)
    off = _verify(tmp_path, log, dict(STEADY), off=(checks.RESIDUAL_FLOW_FIELDS,),
                  monkeypatch=monkeypatch)
    assert (off.verdict, off.rule) == (v.verdict, v.rule)


def test_species_of_a_specie_solver_are_judged_when_the_species_are_not_read(tmp_path):
    """Review B1 (a): simpleReactingParcelFoam's species, `O2` and `H2O`, ending at 0.05. With the
    case's species unread they are not placed (UNDETERMINED), and are judged: rejected under
    `next` as under the default."""
    log = _log("simpleReactingParcelFoam", {"Ux": 1e-5, "Uy": 1e-5, "p": 1e-5, "h": 1e-5,
                                            "O2": 0.05, "H2O": 0.05}, courant=None)
    cfg = dict(STEADY, solver="simpleReactingParcelFoam")
    for mode in ("next", "default"):
        v = _verify(tmp_path, log, cfg, checks_=mode)
        assert v.verdict == "reject" and "residual.not_converged" in _codes(v), mode


def test_an_open_sets_unplaced_energy_climbing_is_judged(tmp_path):
    """Review B1 (b): reactingTwoPhaseEulerFoam's set is opened by `fluid.solve()` and names only
    `p_rgh`, so `h.gas` is not placed. Climbing to 0.1 while p_rgh sits at 1e-7, it rejects
    under `next` (the laminar check's "never reached tolerance"), as under the default."""
    log = _log("reactingTwoPhaseEulerFoam",
               lambda i: {"p_rgh": 1e-7, "h.gas": 1e-4 * 4 ** i}, steps=5)
    cfg = _config("reactingTwoPhaseEulerFoam", phases=["gas", "liquid"])
    for mode in ("next", "default"):
        v = _verify(tmp_path, log, cfg, checks_=mode)
        assert v.verdict == "reject", (mode, [r.code for r in v.reasons])


def test_a_contract_uses_exactly_the_fields_the_decks_residual_control_names(tmp_path):
    """A field the case's own SIMPLE/residualControl names is held to that tolerance whoever's
    field it is (simpleControl stops on it); without the entry it is judged by no bar."""
    log = _log("simpleFoam", {"Ux": 1e-5, "Uy": 1e-5, "p": 1e-5, "yPsi": 1e-2}, courant=None)
    held = dict(STEADY, residual_control={"SIMPLE": {"yPsi": 5e-3}})
    v = _verify(tmp_path, log, held)
    assert (v.verdict, v.rule) == ("reject", "VER-5.4")
    found = next(r for r in v.reasons if r.code == "residual.not_converged")
    assert "on yPsi > its residualControl 0.005" in found.summary
    free = _verify(tmp_path, log, dict(STEADY))
    assert free.verdict == "accept"


def test_growth_plateau_and_oscillation_of_a_non_flow_field_are_not_findings():
    from courant.diagnosis.checkers import CheckContext, ResidualAnalyzer

    step = Event(run_id="t", seq=0, kind=EventKind.RESIDUAL, payload=ResidualPayload(
        iteration=1, time=1.0, initial_residuals={"p": 1e-8, "cellMotionUy": 1e-8}))
    climb = Event(run_id="t", seq=1, kind=EventKind.DIVERGENCE,
                  payload=DivergencePayload(field="cellMotionUy", residual=0.1, slope=0.5))
    flat = Event(run_id="t", seq=2, kind=EventKind.STALL,
                 payload=StallPayload(reason="residual_plateau", field="cellMotionUy"))
    events = [step, climb, flat]
    every = {f.id for f in ResidualAnalyzer().run(CheckContext(run_id="t", events=events))}
    assert {"residual.growth", "residual.plateau"} <= every
    aside = CheckContext(run_id="t", events=events,
                         residual_set_aside=frozenset({"cellMotionUy"}))
    assert not {f.id for f in ResidualAnalyzer().run(aside)} & {"residual.growth",
                                                                "residual.plateau"}


def test_solve_converged_and_the_convergence_check_read_the_flow_alone():
    from courant.case.config import CaseConfig
    from courant.verification.checks import ConvergenceCheck, VerifyContext
    from courant.verification.convergence import solve_converged

    step = Event(run_id="t", seq=0, kind=EventKind.RESIDUAL, payload=ResidualPayload(
        iteration=1, time=1.0, initial_residuals={"p": 1e-8, "cellMotionUy": 0.07},
        courant_max=0.3))
    climb = Event(run_id="t", seq=1, kind=EventKind.DIVERGENCE,
                  payload=DivergencePayload(field="cellMotionUy", residual=0.07, slope=0.5))
    cfg = CaseConfig.model_validate(_config("pimpleFoam"))
    assert solve_converged([step, climb], config=cfg)[0] is False
    ok, why = solve_converged([step, climb], config=cfg, set_aside={"cellMotionUy"})
    assert ok, why
    nan = Event(run_id="t", seq=2, kind=EventKind.DIVERGENCE,
                payload=DivergencePayload(field="cellMotionUy", is_nan=True))
    assert solve_converged([step, nan], config=cfg, set_aside={"cellMotionUy"})[0] is False
    ctx = VerifyContext(run_id="t", events=[step, climb], config=cfg, checks="next",
                        residual_set_aside=frozenset({"cellMotionUy"}))
    result = ConvergenceCheck().run(ctx)
    assert result.passed and result.value == pytest.approx(1e-8)


def test_the_bar_reads_the_last_step_with_a_flow_residual():
    from courant.verification.convergence import final_residuals, judge_residuals

    flow = Event(run_id="t", seq=0, kind=EventKind.RESIDUAL, payload=ResidualPayload(
        iteration=1, time=1.0, initial_residuals={"p": 5e-3}))
    motion = Event(run_id="t", seq=1, kind=EventKind.RESIDUAL, payload=ResidualPayload(
        iteration=2, time=2.0, initial_residuals={"cellMotionUy": 1e-9}))
    assert final_residuals([flow, motion]) == {"cellMotionUy": 1e-9}
    assert final_residuals([flow, motion], {"cellMotionUy"}) == {"p": 5e-3}
    judged = judge_residuals([flow, motion], None, "next", set_aside={"cellMotionUy"})
    assert judged.over == ("p",)
    assert judge_residuals([motion], None, "next", set_aside={"cellMotionUy"}) is None


# ---------------------------------------------------------------- APL-7: the reading check
def _events(log: str):
    from courant.watcher.parser import LogParser

    return list(LogParser(run_id="t").parse_text(log, return_code=0))


def _reading(solver, log, *, config=None, exit_code=0, case_dir=None):
    from courant.case.config import CaseConfig
    from courant.verify.reading import check_reading

    cfg = CaseConfig.model_validate(config) if config is not None else None
    return check_reading(solver=solver, events=_events(log), config=cfg, log_text=log,
                         exit_code=exit_code, case_dir=case_dir, pair=V2406)


def test_a_complete_reading_of_each_certification_solver():
    for log in sorted(CORPUS.glob("*__healthy.log.gz")):
        import gzip

        from courant.case.config import CaseConfig
        from courant.case.solvers import solver_exec

        text = gzip.decompress(log.read_bytes()).decode()
        side = json.loads(log.with_name(log.name.replace(".log.gz", ".case.json")).read_text())
        from courant.verify.reading import check_reading

        r = check_reading(solver=solver_exec(text).program, events=_events(text),
                          config=CaseConfig.model_validate(side["config"]), log_text=text,
                          exit_code=0, pair=V2406)
        assert r.complete and r.missing == (), (log.name, r.missing)


def test_a_solver_the_tables_do_not_read_is_an_incomplete_reading(tmp_path, monkeypatch):
    log, cfg = _log("myFoam", {"Ux": 1e-8, "Uy": 1e-8, "p": 1e-8}), _config("myFoam")
    r = _reading("myFoam", log, config=cfg)
    assert not r.complete and r.missing[0].startswith("the solver: myFoam is not one of")
    v = _verify(tmp_path, log, cfg)
    assert (v.verdict, v.rule, v.grade) == ("insufficient", "VER-5.17", "A")
    reason = v.reasons[0]
    assert reason.code == "insufficient.reading_incomplete" and reason.kind == "insufficient"
    assert reason.value and reason.value.startswith("the solver: myFoam")
    assert sum(s.startswith("Not read, so the run is not accepted: the solver: myFoam")
               for s in v.not_assessed) == 1
    assert v.next_action and "did not read this run whole" in v.next_action
    # the switch is what does it, and the default never asks
    off = _verify(tmp_path, log, cfg, off=(checks.READING_CHECK,), monkeypatch=monkeypatch)
    assert off.verdict == "accept"
    assert _verify(tmp_path, log, cfg, checks_="default").verdict == "accept"


def test_no_solver_read_is_an_incomplete_reading():
    r = _reading(None, _log("pimpleFoam", {"p": 1e-8}).replace("Exec   : pimpleFoam\n", ""))
    assert r.missing[0] == "the solver: no Exec line or application names it"


def test_the_pressure_must_have_residual_history():
    r = _reading("icoFoam", _log("icoFoam", {"Ux": 1e-8, "Uy": 1e-8}))
    assert r.missing == ("the pressure: no residual of p",)


def test_a_field_the_tables_do_not_place_never_stands_in_for_one_and_is_named():
    """APL-7 (e): `p_rgh` is not pimpleFoam's, so it is not its pressure."""
    r = _reading("pimpleFoam", _log("pimpleFoam", {"Ux": 1e-8, "p_rgh": 1e-8}))
    assert r.missing == (("the pressure: no residual of p (not placed by the solver's tables: "
                          "p_rgh)"),)
    assert r.unplaced == ("p_rgh",)


def test_an_open_set_with_no_pressure_of_its_own_cannot_show_it():
    """A cloud solver's set is opened by its `.evolve()`: its pressure is a library's."""
    r = _reading("uncoupledKinematicParcelFoam", _log("uncoupledKinematicParcelFoam", {}))
    assert any(m.startswith("the pressure: uncoupledKinematicParcelFoam solves it in a library")
               for m in r.missing)


def test_the_energy_where_the_solver_solves_the_thermos():
    r = _reading("buoyantPimpleFoam", _log("buoyantPimpleFoam", {"Ux": 1e-7, "p_rgh": 1e-7}))
    assert r.missing == ("the energy: no residual of {energy}",)
    assert _reading("buoyantPimpleFoam", _log("buoyantPimpleFoam", {"p_rgh": 1e-7, "h": 1e-7})
                    ).complete
    # rhoCentralFoam: no pressure equation of its own; its conserved energy counts
    central = _log("rhoCentralFoam", {"rho": 0, "rhoUx": 0, "rhoE": 0},
                   courant="Courant Number mean: 0.1 max: 0.2")
    assert _reading("rhoCentralFoam", central).complete


def _fv_solution(tmp_path: Path, block: str) -> Path:
    case = tmp_path / "case"
    (case / "system").mkdir(parents=True)
    (case / "system" / "fvSolution").write_text(
        "FoamFile { version 2.0; format ascii; class dictionary; object fvSolution; }\n" + block)
    return case


@pytest.mark.parametrize("block, wants_u", [
    ("PISO { momentumPredictor yes; nCorrectors 2; }\n", True),
    ("PISO { momentumPredictor on; }\n", True),
    ("PISO { momentumPredictor no; }\n", False),
    ("PISO { momentumPredictor off; }\n", False),
    # not written: solutionControl.C reads it with getOrDefault("momentumPredictor", true)
    ("PISO { nCorrectors 2; }\n", True),
    ("PIMPLE { momentumPredictor no; }\n", True),   # not the dictionary icoFoam's control reads
    ("PISO { momentumPredictor $mp; }\n", True),    # not read as a switch: taken as on
    ("PISO { #include \"controls\" }\n", True),     # a directive the reader does not follow
])
def test_the_velocity_only_where_the_solvers_control_reads_momentum_predictor_on(
        tmp_path, block, wants_u):
    case = _fv_solution(tmp_path, block)
    no_u = _log("icoFoam", {"p": 1e-8})
    r = _reading("icoFoam", no_u, case_dir=str(case))
    assert (r.missing == (("the velocity: PISO/momentumPredictor is on and no velocity "
                           "component has a residual"),)) is wants_u, r.missing
    assert _reading("icoFoam", _log("icoFoam", {"Ux": 1e-8, "p": 1e-8}),
                    case_dir=str(case)).complete


def test_each_solver_reads_momentum_predictor_from_its_own_controls_dictionary():
    """Review M1: which solvers guard their momentum solve with `<control>.momentumPredictor()`,
    and the dictionary that control reads, are generated from the pinned image's sources
    (`solvers.V2406_MOMENTUM_PREDICTOR`, held to `tests/fixtures/solvers/v2406.json`)."""
    from courant.verify.reading import control_dictionary

    assert control_dictionary("simpleFoam", pair=V2406) == "SIMPLE"
    assert control_dictionary("pimpleFoam", pair=V2406) == "PIMPLE"
    assert control_dictionary("interFoam", pair=V2406) == "PIMPLE"
    assert control_dictionary("icoFoam", pair=V2406) == "PISO" \
        and control_dictionary("pisoFoam", pair=V2406) == "PISO"
    assert control_dictionary("chtMultiRegionFoam", pair=V2406) is None \
        and control_dictionary("myFoam", pair=V2406) is None
    # solvers that never ask it: no velocity is asked of them
    assert control_dictionary("rhoCentralFoam", pair=V2406) is None
    assert control_dictionary("multiphaseEulerFoam", pair=V2406) is None


def test_the_momentum_predictor_table_is_the_generated_files():
    from courant.case import solvers

    data = json.loads((ROOT / "tests" / "fixtures" / "solvers" / "v2406.json").read_text())
    assert solvers.V2406_MOMENTUM_PREDICTOR == {
        name: facts["momentum_predictor"] for name, facts in data["solvers"].items()
        if facts["momentum_predictor"]}
    control = data["controls"]["solutionControl"]
    assert control["source"].endswith("solutionControl/solutionControl/solutionControl.C")
    assert control["momentumPredictor_default"] is True is solvers.MOMENTUM_PREDICTOR_DEFAULT
    assert data["controls"]["dictionaries"] == {"pimpleControl": "PIMPLE", "pisoControl": "PISO",
                                                "simpleControl": "SIMPLE"}
    assert len(solvers.V2406_MOMENTUM_PREDICTOR) == 64


def test_the_velocity_where_no_fv_solution_could_be_read_is_asked(tmp_path):
    """No file at the case's `system/fvSolution`: the entry cannot be read, so it is taken as on
    (asks more, never less)."""
    case = tmp_path / "case"
    case.mkdir()
    r = _reading("icoFoam", _log("icoFoam", {"p": 1e-8}), case_dir=str(case))
    assert r.missing[0].startswith("the velocity: PISO/momentumPredictor is on")


def test_a_stored_view_holds_no_fv_solution_and_asks_no_velocity():
    """Without a case directory (a sidecar or a corpus view) `fvSolution` is not there to read:
    the velocity is not asked (damBreak and planarContraction run with it off)."""
    assert _reading("icoFoam", _log("icoFoam", {"p": 1e-8})).complete


def test_the_time_loop_and_its_end():
    r = _reading("icoFoam", _log("icoFoam", {"Ux": 1e-8, "p": 1e-8}, times=False))
    assert "the time loop: no time step was read" in r.missing
    r = _reading("icoFoam", _log("icoFoam", {"Ux": 1e-8, "p": 1e-8}, end=False), exit_code=None)
    assert r.missing == ("the run's end: no exit code was given and the log does not end in End",)


def test_a_courant_number_the_solver_printed_must_have_been_read():
    """centralCourantNo.H's line is one the parser does not read, and a region's Courant line
    (compressibleCourantNo.C) in a log not read by region is another."""
    r = _reading("rhoCentralFoam", _log("rhoCentralFoam", {"rho": 0, "rhoE": 0},
                                        courant="Mean and max Courant Numbers = 0.1 0.2"))
    assert r.missing == ("the Courant number the solver printed",)
    r = _reading("pimpleFoam", _log("pimpleFoam", {"Ux": 1e-8, "p": 1e-8},
                                    courant="Region: air Courant Number mean: 0.1 max: 0.2"))
    assert r.missing == ("the Courant number the solver printed",)


def test_a_run_that_adjusts_its_step_printed_a_courant_number():
    log = _log("pimpleFoam", {"Ux": 1e-8, "p": 1e-8}, courant=None)
    r = _reading("pimpleFoam", log, config=_config("pimpleFoam", adjust_timestep=True,
                                                   max_co=0.5))
    assert r.missing == (("the Courant number: the run adjusts its time step on it "
                          "(adjustTimeStep yes) and none was read"),)
    assert _reading("pimpleFoam", log, config=_config("pimpleFoam")).complete
    assert _reading("simpleFoam", log.replace("pimpleFoam", "simpleFoam"),
                    config=dict(STEADY)).complete


# ---------------------------------------------------------------- the policy
@pytest.mark.parametrize("verdict, rule, complete, want", [
    ("TRUSTWORTHY", "VER-5.6", False, ("NOT_ASSESSABLE", "VER-5.17")),
    ("TRUSTWORTHY", "VER-5.6", True, ("TRUSTWORTHY", "VER-5.6")),
    ("NOT_TRUSTWORTHY", "VER-5.4", False, ("NOT_TRUSTWORTHY", "VER-5.4")),
    ("NOT_TRUSTWORTHY", "VER-5.7", False, ("NOT_TRUSTWORTHY", "VER-5.7")),
    ("NOT_ASSESSABLE", "VER-5.10", False, ("NOT_ASSESSABLE", "VER-5.10")),
    ("NOT_ASSESSABLE", "VER-5.16", False, ("NOT_ASSESSABLE", "VER-5.16")),
])
def test_only_a_provisional_accept_changes(verdict, rule, complete, want):
    from courant.verify.policy import apply_reading
    from courant.verify.reading import Reading

    reading = Reading(complete=complete, missing=() if complete else ("the pressure",))
    assert apply_reading(verdict, rule, reading) == want
    assert apply_reading(verdict, rule, None) == (verdict, rule)


def test_a_reject_on_evidence_stands_whatever_the_reading(tmp_path):
    v = _verify(tmp_path, _log("myFoam", lambda i: {"p": "nan" if i == 5 else 1e-3}),
                _config("myFoam"))
    assert (v.verdict, v.rule) == ("reject", "VER-5.2")
    # a solver the tables do not read: its residuals are all judged, so one above the bar still
    # rejects (the laminar check's "never reached tolerance"), as in 0.7.0
    high = _verify(tmp_path, _log("myFoam", {"Ux": 1e-8, "p": 0.07}), _config("myFoam"))
    assert (high.verdict, high.rule) == ("reject", "VER-5.4")
    assert "physics.laminar_unstable" in _codes(high)


def test_openfoam_orgs_drivers_are_known_by_the_existing_rules_and_asked_for_a_pressure():
    """`foamRun` and `foamMultiRun` are in VER-21's table, their modules in no APL-8 table: the
    pressure is asked by OpenFOAM's names, a region key read by its field."""
    assert _reading("foamRun", _log("foamRun", {"Ux": 1e-8, "p_rgh": 1e-8})).complete
    r = _reading("foamRun", _log("foamRun", {"Ux": 1e-8, "alpha.water": 1e-3}))
    assert r.missing == ("the pressure: no residual of p or p_rgh",)
    from courant.verify.reading import check_reading

    ev = Event(run_id="t", seq=0, kind=EventKind.RESIDUAL, payload=ResidualPayload(
        iteration=1, initial_residuals={"p_rgh@bottomAir": 1e-4}, courant_max=0.2))
    assert check_reading(solver="foamMultiRun", events=[ev], exit_code=0, pair=V2406).complete


def test_reading_incomplete_is_gate_4s_code_for_ver_5_17():
    from courant.verify import sentences

    entry = sentences.insufficient_for("VER-5.17")
    assert entry.code == "insufficient.reading_incomplete" and entry.cause == "fork"
    line = sentences.reading_not_read(("the pressure: no residual of p", "the time loop"))
    assert sentences.cause_of(line) == "fork"
    assert sentences.reading_missing_in(("x", line)) == \
        "the pressure: no residual of p; the time loop"
    assert sentences.reading_missing_in(("x",)) is None


def test_the_not_flow_sentence_names_each_family_in_words():
    from courant.case.solvers import NON_FLOW_FAMILIES
    from courant.verify import sentences

    assert set(sentences.FAMILY_WORDS) == set(NON_FLOW_FAMILIES)
    line = sentences.residuals_not_flow((("ILambda_0_0", "radiation"), ("pcorr", "pcorr")))
    assert line.startswith("ILambda_0_0 and pcorr not judged by a flow residual bar")
    assert sentences.cause_of(line) == "run"


@pytest.mark.usefixtures("checks_as_070")
def test_the_default_reads_no_momentum_predictor_and_next_reads_it_on_an_accept(
        tmp_path, monkeypatch):
    from courant.case import _foam_reader
    from courant.data import extract_demo_case

    asked = []
    real = _foam_reader.momentum_predictor
    monkeypatch.setattr(_foam_reader, "momentum_predictor",
                        lambda case, loop: asked.append(loop) or real(case, loop))
    case = extract_demo_case(tmp_path / "demo")
    assert verify_path(case).verdict == "accept" and asked == []
    nxt = verify_path(case, checks="next")
    assert nxt.verdict == "accept" and asked == ["SIMPLE"]


# ---------------------------------------------------------------- zero flips in the envelope
def test_both_switches_move_no_byte_of_any_certification_corpus_verdict(monkeypatch):
    """APL-6, APL-7, APL-9: the 31 Courant Test runs are complete readings of the seven solvers,
    so under `next` both switches change no verdict, no rule and no byte."""
    logs = sorted(CORPUS.glob("*.log.gz"))
    assert len(logs) == 31
    on = {log.name: verify_path(log, log.with_name(log.name.replace(".log.gz", ".case.json")),
                                checks="next").to_json() for log in logs}
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled",
                        lambda n, m="default": False if n in MINE else real(n, m))
    for log in logs:
        off = verify_path(log, log.with_name(log.name.replace(".log.gz", ".case.json")),
                          checks="next").to_json()
        assert on[log.name] == off, log.name
