"""G-UNIT-CHT-COUPLED: the coupled energy solve read as one matrix (TRD VER-44, T-CHT-COUPLED).

With `useImplicit true` on a T patch, v2406's chtMultiRegionFoam and chtMultiRegionSimpleFoam
add every region's relaxed energy matrix to one assembly and solve it once (read in the pinned
image `opencfd/openfoam-default:2406`): `include/createCoupledRegions.H:1-53`, `fluid/EEqn.H:26-33`
and `solid/solveSolid.H:14-20` (each region relaxes its own matrix, then `addFvMatrix`),
`chtMultiRegionFoam.C:134-135` (`Solving energy coupled regions `, then the one solve) and
`fvScalarMatrix.C:257-289` (one solver named `psi(0).name()`, one residual line).

Behind `--checks next` (`log.regions.coupled`) until 1.1.0, on by default from it
(T-UNSEEN-PROMOTE: RRD RM-45's `cht_coupled` set met), the first residual line after each
coupled header whose field is the thermo's energy is stored as `<field>@(coupled regions)`,
apart from every region, and is judged at the strictest bars any region gives (the required correction of
`research/notes/unseen-nonaccept-2026-12-16/SOLVER-GAPS.md`, FIX A).

The logs here are written in v2406's print order from those sources, with the banner and line
shapes of the real chtMultiRegionSimpleFoam log in `tests/fixtures/real_openfoam/cht_plate/`.
RRD RM-43's 2DImplicitCyclic log is on box 3 and was not read.
"""

from __future__ import annotations

import json
import re

import pytest

from courant.case.config import CaseConfig
from courant.events import EventKind
from courant.forks import V2406
from courant.verification import convergence
from courant.verify import RunInputs, checks, sentences, verify_inputs
from courant.verify.schema import InputFile
from courant.watcher.parser import COUPLED_PLACE, REGION_SEPARATOR, LogParser

SWITCH = "log.regions.coupled"
COUPLED_H = f"h{REGION_SEPARATOR}{COUPLED_PLACE}"

#: The real chtMultiRegionSimpleFoam log's banner (cht_plate/converged), its Exec line the
#: solver's.
BANNER = r"""/*---------------------------------------------------------------------------*\
| =========                 |                                                 |
| \\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |
|  \\    /   O peration     | Version:  2406                                  |
|   \\  /    A nd           | Website:  www.openfoam.com                      |
|    \\/     M anipulation  |                                                 |
\*---------------------------------------------------------------------------*/
Build  : _be01ca78-20240625 OPENFOAM=2406 version=2406
Arch   : "LSB;label=32;scalar=64"
Exec   : {solver}
Date   : Dec 17 2026
Time   : 10:00:00
Host   : host
PID    : 485
I/O    : uncollated
Case   : /case
nProcs : 1
trapFpe: Floating point exception trapping enabled (FOAM_SIGFPE).

// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //
Create time

Create fluid mesh for region rightFluid for time = 0

Create solid mesh for region leftSolid for time = 0

*** Reading fluid mesh thermophysical properties for region rightFluid

*** Reading solid mesh thermophysical properties for region leftSolid

Create fvMatrixAssembly.
"""


def _line(solver: str, name: str, r: float, iters: int = 3) -> str:
    return (f"{solver}:  Solving for {name}, Initial residual = {r:.10g}, "
            f"Final residual = {r / 50:.10g}, No Iterations {iters}")


def _implicit_cyclic(steps: int = 20, *, h=lambda i: 1e-3 * 0.9 ** i,
                     after_header: str | None = None, headers: int = 1) -> str:
    """2DImplicitCyclic's shape, chtMultiRegionFoam (transient, nOuterCorr 1): each step the
    Courant and diffusion numbers and `deltaT =` (setMultiRegionDeltaT.H), `Time =`, the fluid's
    rhoEqn (solveFluid.H:14, oCorr 0, before any header; diagonal), the coupled header and the
    one energy line, then `Solving for fluid region rightFluid`, 3 x (p_rgh, rho, continuity)
    (nCorrectors 3, pEqn.H:113-114) and `Min/max T`. rightFluid's momentumPredictor is off, so
    no U. `after_header` replaces the energy line (None: `GAMG: Solving for h`; "" no line, as
    with `log 0`); `headers` coupled solves per step (an outer loop of more than one)."""
    out = [BANNER.format(solver="chtMultiRegionFoam")]
    t = 0.0
    for i in range(1, steps + 1):
        dt = 1e-4 * 1.2 ** min(i, 10)
        t += dt
        out += ["Region: rightFluid Courant Number mean: 0.002 max: 0.05",
                "Region: leftSolid Diffusion Number mean: 0.3 max: 0.6",
                f"deltaT = {dt:.6g}", f"Time = {t:.6g}", "",
                _line("diagonal", "rho", 0, 0)]
        for k in range(headers):
            out += ["", "Solving energy coupled regions "]
            if after_header is None:
                out.append(_line("GAMG", "h", h(i) * (0.1 if k else 1.0), 4))
            elif after_header:
                out.append(after_header)
            out += ["", "Solving for fluid region rightFluid"]
            for _ in range(3):
                out += [_line("GAMG", "p_rgh", 1e-3 * 0.8 ** i, 7), _line("diagonal", "rho", 0, 0),
                        ("time step continuity errors (rightFluid): sum local = 1e-09, "
                         "global = 1e-11, cumulative = 1e-10")]
            out.append("Min/max T:300 350")
        out += [f"ExecutionTime = {0.1 * i:.2f} s  ClockTime = {i} s", ""]
    return "\n".join(out + ["End", ""])


def _simple_coupled(steps: int = 600, *, h_last: float = 8e-4) -> str:
    """chtMultiRegionSimpleFoam's coupled shape (chtMultiRegionSimpleFoam.C:73-115): `Solving
    for fluid region rightFluid`, Ux and Uy (UEqn.H), the energy added and not printed, the
    coupled header and `h`, then the fluid's p_rgh with no header (pEqn.H) and its continuity
    and `Min/max rho` lines. Every residual falls to its last value at the half-way step and
    stays there: Ux and Uy at 1e-6, p_rgh at 1e-5, h at `h_last`."""
    half = steps // 2
    last = {"Ux": 1e-6, "Uy": 1e-6, "p_rgh": 1e-5, "h": h_last}

    def r(name: str, i: int) -> float:
        return last[name] ** (min(i, half) / half)

    out = [BANNER.format(solver="chtMultiRegionSimpleFoam")]
    for i in range(1, steps + 1):
        out += [f"Time = {i}", "", "", "Solving for fluid region rightFluid",
                _line("smoothSolver", "Ux", r("Ux", i), 1), _line("smoothSolver", "Uy", r("Uy", i), 1),
                "", "Solving energy coupled regions", _line("GAMG", "h", r("h", i), 4),
                _line("GAMG", "p_rgh", r("p_rgh", i), 9),
                ("time step continuity errors : sum local = 1e-09, global = 1e-11, "
                 "cumulative = 1e-10"),
                "Min/max rho:1.16 1.17",
                f"ExecutionTime = {0.01 * i:.2f} s  ClockTime = {i} s", ""]
    return "\n".join(out + ["End", ""])


def _parse(text: str, *, coupled: bool):
    parser = LogParser(run_id="cht", regions=True, coupled=coupled)
    return parser, list(parser.parse_text(text, return_code=0))


def _steps(events):
    return [e.payload for e in events if e.kind is EventKind.RESIDUAL
            and e.payload.iteration is not None]


def _dump(events):
    return [e.model_dump(mode="json", exclude={"ts_wall"}) for e in events]


def _off(monkeypatch, *names: str) -> None:
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name in names else real(name, mode)))


def _verify(text: str, solver: str, mode: str = "next"):
    name = f"log.{solver}"
    return verify_inputs(RunInputs(run_id="cht", log_text=text, log_name=name,
                                   inputs=(InputFile.of_text(text, name),), source="log",
                                   checks=mode))


#: 2DImplicitCyclic's regions (constant/regionProperties: fluid (rightFluid) solid (leftSolid)),
#: each region's relaxation as the case reader keys it (`h@region1` is rightFluid's).
def _config(solver: str, relax: dict[str, float], **extra) -> CaseConfig:
    return CaseConfig.model_validate({
        "solver": solver, "regions": ["rightFluid", "leftSolid"],
        "relaxation_factors": relax, "relaxation_scopes": dict.fromkeys(relax, "equations"),
        "relaxation_equations": relax, **extra})


# ---------------------------------------------------------------- the switch
def test_the_switch_is_on_by_default_from_1_1_0():
    """Promoted at 1.1.0 (T-UNSEEN-PROMOTE): on by default and under `next`, off under
    `--checks 0.8.0`."""
    assert checks.REGIONS_COUPLED == SWITCH
    assert checks.PROMOTED[SWITCH] == "1.1.0"
    assert SWITCH not in checks.NEXT
    assert checks.enabled(SWITCH, "next")
    assert checks.enabled(SWITCH, "default")
    assert not checks.enabled(SWITCH, "0.8.0")


@pytest.mark.usefixtures("checks_as_100")
def test_under_1_0_xs_default_the_switch_is_behind_the_flag():
    from courant.verify import checks as patched

    assert patched.NEXT[SWITCH] == "1.1.0" and SWITCH not in patched.PROMOTED
    assert patched.enabled(SWITCH, "next") and not patched.enabled(SWITCH, "default")


def _parser_modes(text: str) -> dict[str, bool]:
    from courant.verify.pipeline import parser_for

    out = {}
    for mode in ("default", "next", "0.8.0"):
        inputs = RunInputs(run_id="cht", log_text=text, log_name="log.chtMultiRegionFoam",
                           inputs=(), source="log", checks=mode)
        out[mode] = parser_for(inputs, None).coupled_energy
    return out


def test_the_verdicts_parser_takes_the_switch():
    assert _parser_modes(_implicit_cyclic(3)) == {"default": True, "next": True, "0.8.0": False}


@pytest.mark.usefixtures("checks_as_100")
def test_under_1_0_xs_default_the_verdicts_parser_reads_no_coupled_line():
    assert _parser_modes(_implicit_cyclic(3)) == {"default": False, "next": True, "0.8.0": False}


# ---------------------------------------------------------------- the parser
def test_the_coupled_energy_line_is_stored_apart_from_every_region():
    parser, events = _parse(_implicit_cyclic(20), coupled=True)
    steps = _steps(events)
    assert len(steps) == 20
    for i, step in enumerate(steps, start=1):
        assert set(step.initial_residuals) == {"rho", COUPLED_H, "p_rgh@rightFluid",
                                               "rho@rightFluid"}
        assert step.initial_residuals[COUPLED_H] == pytest.approx(1e-3 * 0.9 ** i)
        assert step.first_initial_residuals[COUPLED_H] == pytest.approx(1e-3 * 0.9 ** i)
    assert parser.unattributed == 0


def test_without_the_switch_the_parse_is_unchanged():
    """Off, the coupled line is stored nowhere and counted, one a step; on, the events differ
    by the coupled key alone."""
    text = _implicit_cyclic(20)
    off_parser, off = _parse(text, coupled=False)
    _, on = _parse(text, coupled=True)
    assert off_parser.unattributed == 20
    assert all(COUPLED_H not in s.initial_residuals and "h" not in s.initial_residuals
               for s in _steps(off))
    assert _dump(off) == _dump(LogParser(run_id="cht", regions=True).parse_text(text,
                                                                               return_code=0))

    def without_coupled(dumped):
        for d in dumped:
            for key in ("initial_residuals", "first_initial_residuals", "final_residuals",
                        "solver_iterations"):
                (d["payload"].get(key) or {}).pop(COUPLED_H, None)
        return dumped

    assert without_coupled(_dump(on)) == _dump(off)


def test_only_the_first_energy_line_after_a_header_is_taken():
    """chtMultiRegionSimpleFoam: the fluid's p_rgh after the coupled solve has no header
    (C:104-115), so it stays unattributed, one a step."""
    parser, events = _parse(_simple_coupled(10), coupled=True)
    last = _steps(events)[-1]
    assert set(last.initial_residuals) == {"Ux@rightFluid", "Uy@rightFluid", COUPLED_H}
    assert parser.unattributed == 10


def test_a_non_energy_line_or_none_keys_nothing():
    """A first line that is not the energy (radiation's G) or no line at all (h at `log 0`)
    keys nothing, and the reading check still names the energy."""
    from courant.verify.reading import check_reading

    for after, unattributed in ((_line("GAMG", "G", 1e-3), 5), ("", 0)):
        text = _implicit_cyclic(5, after_header=after)
        parser, events = _parse(text, coupled=True)
        assert all(not any(k.endswith(COUPLED_PLACE) for k in s.initial_residuals)
                   for s in _steps(events))
        assert parser.unattributed == unattributed
        r = check_reading(solver="chtMultiRegionFoam", events=events, log_text=text,
                          exit_code=0, pair=V2406)
        assert any(m.startswith("the energy: no residual of") for m in r.missing), r.missing


def test_a_non_energy_line_first_still_keys_the_energy_line_after_it():
    """The first energy line after the header is taken, not the first line: a p_rgh printed
    first (unattributed) and then h still keys h. In v2406 only the coupled solve prints an
    energy line before the next region header or `Time =` (chtMultiRegionFoam.C:132-162,
    chtMultiRegionSimpleFoam.C:98-118: correctThermos.H solves nothing of the energy, then
    pEqn.H and the turbulence model), so the energy line there is always the assembly's."""
    after = "\n".join([_line("GAMG", "p_rgh", 2e-3, 7), _line("GAMG", "h", 5e-4, 4)])
    parser, events = _parse(_implicit_cyclic(5, after_header=after), coupled=True)
    steps = _steps(events)
    assert len(steps) == 5
    for step in steps:
        assert step.initial_residuals[COUPLED_H] == pytest.approx(5e-4)
        assert "p_rgh" not in step.initial_residuals
    assert parser.unattributed == 5          # the header-less p_rgh, one a step


def test_each_header_keys_its_own_line():
    """Two coupled solves a step (an outer loop, or the energyCoupling loop): each header takes
    its own first energy line; the step's first solve is the first header's."""
    parser, events = _parse(_implicit_cyclic(5, headers=2), coupled=True)
    for i, step in enumerate(_steps(events), start=1):
        assert step.first_initial_residuals[COUPLED_H] == pytest.approx(1e-3 * 0.9 ** i)
        assert step.initial_residuals[COUPLED_H] == pytest.approx(1e-4 * 0.9 ** i)
    assert parser.unattributed == 0


@pytest.mark.parametrize("coupled", [False, True])
def test_a_nan_in_the_coupled_line_still_diverges(coupled):
    text = _implicit_cyclic(10)
    bad = re.sub(r"(GAMG:  Solving for h, Initial residual = )[^,]+", r"\1nan", text, count=1)
    assert bad != text
    _, events = _parse(bad, coupled=coupled)
    assert any(e.kind is EventKind.DIVERGENCE and e.payload.field == "h" for e in events)


def test_a_nan_in_the_coupled_line_rejects_either_way(monkeypatch):
    bad = re.sub(r"(GAMG:  Solving for h, Initial residual = )[^,]+", r"\1nan",
                 _implicit_cyclic(10), count=1)
    assert _verify(bad, "chtMultiRegionFoam").verdict == "reject"
    _off(monkeypatch, SWITCH)
    assert _verify(bad, "chtMultiRegionFoam").verdict == "reject"


def test_the_place_names_no_region():
    """An OpenFOAM `word` holds no blank and no parenthesis, so the place is never a region's
    name, and the trust boundary learns no region word from it."""
    from courant.diagnosis.redact import region_places
    from courant.verify.support import _keyed_regions

    assert " " in COUPLED_PLACE and "(" in COUPLED_PLACE
    assert region_places(["rightFluid", "leftSolid"], "", [COUPLED_H, "h@rightFluid"]) == [
        "rightFluid", "leftSolid"]
    assert region_places((), "", [COUPLED_H]) == []
    assert _keyed_regions({"reasons": [f"Residual of {COUPLED_H} plateaued"]}) == []


# ---------------------------------------------------------------- the strictest region's bars
def test_the_coupled_relaxation_is_the_strictest_regions():
    """The finding's weakening: looked up as "a region", the coupled key found no factor (1.0).
    Each region relaxes its own matrix before adding it (EEqn.H:26, solveSolid.H:14), so the
    assembly carries the smallest factor any region gives an energy field."""
    cfg = _config("chtMultiRegionSimpleFoam", {"h@region1": 1.0, "h@region2": 0.05})
    assert convergence.equation_relaxation(cfg, "h@rightFluid") == 1.0
    assert convergence.equation_relaxation(cfg, "h@leftSolid") == 0.05
    assert convergence.equation_relaxation(cfg, COUPLED_H) == 0.05
    # a region relaxing its own thermo's energy under another name (a fluid's `e`)
    other = _config("chtMultiRegionSimpleFoam", {"e@region1": 0.04, "h@region2": 1.0})
    assert convergence.equation_relaxation(other, COUPLED_H) == 0.04
    # a region's pattern the matcher does not evaluate is named, as for a region's own key
    unsure = _config("chtMultiRegionSimpleFoam", {'"(?=h)h"@region2': 0.5, "h@region1": 1.0})
    assert convergence.keywords_not_evaluated(unsure, COUPLED_H, relaxation=True) == (
        'relaxationFactors "(?=h)h"',)
    assert convergence.equation_relaxation(unsure, COUPLED_H) == 0.5


def test_the_coupled_residual_control_is_the_strictest_regions():
    """No ESI CHT solver reads a residualControl (`_foam_reader._read_region`;
    chtMultiRegionSimpleFoam loops on `runTime.loop()`), so the reader keys none by region and
    a real case's coupled `h` is held to the flat bar. Keyed by region (as a configuration view
    may write them), the coupled key takes the strictest over the regions, never one region's
    or none."""
    keyed = {"SIMPLE": {"h@rightFluid": 1e-2, "h@leftSolid": 2e-3}}
    cfg = _config("simpleFoam", {}, residual_control=keyed)
    assert convergence.declared_tolerance(cfg, "h@rightFluid") == 1e-2
    assert convergence.declared_tolerance(cfg, COUPLED_H) == 2e-3
    assert convergence.control_entry(cfg, COUPLED_H) == ("SIMPLE", "h@leftSolid", 2e-3)
    real = _config("chtMultiRegionSimpleFoam", {}, residual_control=keyed)
    assert convergence.declared_tolerance(real, COUPLED_H) is None
    assert convergence.residual_bar(real, COUPLED_H, "next") == convergence.RESIDUAL_TARGET


def test_a_region_with_no_residual_control_holds_the_coupled_key_to_the_flat_bar():
    """A coupled region whose fvSolution names no residualControl entry for its energy is held
    to the flat bar, so the coupled key is held to the strictest over every region, the flat bar
    among them: rightFluid's h 1e-2 alone does not loosen the bar to 1e-2."""
    one = _config("simpleFoam", {}, residual_control={"SIMPLE": {"h@rightFluid": 1e-2}})
    assert convergence.declared_tolerance(one, "h@rightFluid") == 1e-2
    assert convergence.declared_tolerance(one, "h@leftSolid") is None
    assert convergence.declared_tolerance(one, COUPLED_H) == convergence.RESIDUAL_TARGET
    for mode in ("default", "next"):
        assert convergence.residual_bar(one, COUPLED_H, mode) == convergence.RESIDUAL_TARGET
    # the entry written is still the run's own, for the sentence that cites it
    assert convergence.control_entry(one, COUPLED_H) == ("SIMPLE", "h@rightFluid", 1e-2)
    # a coupled h at 5e-3: under rightFluid's 1e-2, over the flat bar leftSolid holds it to
    _, events = _parse(_simple_coupled(40, h_last=5e-3), coupled=True)
    for mode in ("default", "next"):
        assert COUPLED_H in convergence.judge_residuals(events, one, mode).over, mode
    both = _config("simpleFoam", {}, residual_control={
        "SIMPLE": {"h@rightFluid": 1e-2, "h@leftSolid": 1e-2}})
    assert convergence.declared_tolerance(both, COUPLED_H) == 1e-2
    for mode in ("default", "next"):
        assert COUPLED_H not in convergence.judge_residuals(events, both, mode).over, mode


def test_a_deflated_coupled_plateau_stalls():
    """The finding's fault: leftSolid relaxes h at 0.05 and the printed coupled h plateaus at
    8e-4, under the 1e-3 bar and 16 times it once the relaxation is undone: the stall detector
    names it. With every region at 1 it does not."""
    _, events = _parse(_simple_coupled(), coupled=True)
    relaxed = _config("chtMultiRegionSimpleFoam", {"h@region1": 1.0, "h@region2": 0.05})
    judged = convergence.judge_residuals(events, relaxed, "next")
    assert judged.over == ()
    assert judged.stall is not None and judged.stall.field == COUPLED_H
    assert judged.stall.relaxation == 0.05
    plain = _config("chtMultiRegionSimpleFoam", {"h@region1": 1.0, "h@region2": 1.0})
    assert convergence.judge_residuals(events, plain, "next").stall is None


def test_the_deflated_coupled_plateau_reaches_the_verdict(tmp_path):
    """The same fault through `courant verify <log> --case-json`: `residual.stalled` is among
    the verdict's reasons with leftSolid at 0.05, and not with every region at 1."""
    from courant.verify import verify_path

    log = tmp_path / "log.chtMultiRegionSimpleFoam"
    log.write_text(_simple_coupled())
    codes = {}
    for solid in (0.05, 1.0):
        relax = {"h@region1": 1.0, "h@region2": solid}
        side = tmp_path / f"run{solid}.case.json"
        side.write_text(json.dumps({"solver": "chtMultiRegionSimpleFoam", "config": _config(
            "chtMultiRegionSimpleFoam", relax).model_dump(mode="json")}))
        codes[solid] = {r.code for r in verify_path(log, side, checks="next").reasons}
    assert "residual.stalled" in codes[0.05]
    assert "residual.stalled" not in codes[1.0]


# ---------------------------------------------------------------- the reading and the verdict
def test_the_reading_owes_no_energy_with_the_switch(monkeypatch):
    """Under `next` (check_reading's default mode). chtMultiRegionFoam's `rho` is its own
    field under TRD VER-46 (`reader.library_fields`, T-SOLVES-LIBRARY): `rhoEqn.H:45` of
    `$(LIB_SRC)/finiteVolume`, which its closure includes. So `rho` and `rho@rightFluid` are
    placed with that switch on and unplaced with it off, as before; the energy item is the
    same both ways."""
    from courant.verify.reading import check_reading

    text = _implicit_cyclic(20)
    readings = {}
    for library in (True, False):
        with monkeypatch.context() as m:
            if not library:
                _off(m, "reader.library_fields")
            for coupled in (False, True):
                _, events = _parse(text, coupled=coupled)
                readings[coupled, library] = check_reading(
                    solver="chtMultiRegionFoam", events=events, log_text=text, exit_code=0,
                    pair=V2406)
    for library in (True, False):
        assert any(m.startswith("the energy: no residual of")
                   for m in readings[False, library].missing)
        assert not any(m.startswith("the energy") for m in readings[True, library].missing)
    for coupled in (False, True):
        assert not {"rho", "rho@rightFluid"} & set(readings[coupled, True].unplaced), \
            readings[coupled, True].unplaced
        assert {"rho", "rho@rightFluid"} <= set(readings[coupled, False].unplaced)


def test_the_verdict_no_longer_names_the_energy_missing(monkeypatch):
    text = _implicit_cyclic(20)

    def said(v) -> str:
        return json.dumps(json.loads(v.to_json()))

    on = _verify(text, "chtMultiRegionFoam")
    assert "the energy: no residual of" not in said(on)
    _off(monkeypatch, SWITCH)
    off = _verify(text, "chtMultiRegionFoam")
    assert "the energy: no residual of" in said(off)
    assert (off.verdict, off.rule) == ("insufficient", "VER-5.17")


def test_the_unjudged_sentence_follows_what_was_left(monkeypatch):
    """Under the switch, with the coupled energy line taken, the verdict says it was judged as
    one matrix over the coupled regions, and says a line was not judged only of the lines left
    unstored (chtMultiRegionSimpleFoam's p_rgh), never of the energy line; with no energy line
    taken (radiation's G alone), the sentence as before. Without the switch, on every coupled
    log, as before."""
    coupled = (sentences.MULTI_REGION_COUPLED, sentences.MULTI_REGION_COUPLED_JUDGED,
               sentences.MULTI_REGION_COUPLED_REST)

    def said(text, solver):
        return [s for s in _verify(text, solver).not_assessed if s in coupled]

    assert said(_implicit_cyclic(20), "chtMultiRegionFoam") == [
        sentences.MULTI_REGION_COUPLED_JUDGED]
    assert said(_simple_coupled(20), "chtMultiRegionSimpleFoam") == [
        sentences.MULTI_REGION_COUPLED_JUDGED, sentences.MULTI_REGION_COUPLED_REST]
    assert said(_implicit_cyclic(20, after_header=_line("GAMG", "G", 1e-3)),
                "chtMultiRegionFoam") == [sentences.MULTI_REGION_COUPLED]
    for s in (sentences.MULTI_REGION_COUPLED_JUDGED, sentences.MULTI_REGION_COUPLED_REST):
        assert sentences.NOT_CHECKED_CAUSE[s] == "run"
    assert "not judged" not in sentences.MULTI_REGION_COUPLED_JUDGED
    _off(monkeypatch, SWITCH)
    for text, solver in ((_implicit_cyclic(20), "chtMultiRegionFoam"),
                         (_simple_coupled(20), "chtMultiRegionSimpleFoam")):
        assert said(text, solver) == [sentences.MULTI_REGION_COUPLED]


def _doc(v) -> dict:
    d = json.loads(v.to_json())
    d.pop("timestamp", None)
    return d


@pytest.mark.usefixtures("checks_as_100")
def test_under_1_0_xs_default_the_verdict_is_unchanged(monkeypatch):
    """Under 1.0.x's default (`checks_as_100`) the switch is off: the verdict is the one the
    switch forced off gives, byte for byte (nothing of it is read)."""
    text = _implicit_cyclic(20)
    default = _doc(_verify(text, "chtMultiRegionFoam", "default"))
    _off(monkeypatch, SWITCH)
    assert _doc(_verify(text, "chtMultiRegionFoam", "default")) == default


def test_under_0_8_0_the_verdict_is_unchanged(monkeypatch):
    """Under `--checks 0.8.0` the switch is off: the verdict is the one the switch forced off
    gives, byte for byte."""
    text = _implicit_cyclic(20)
    old = _doc(_verify(text, "chtMultiRegionFoam", "0.8.0"))
    _off(monkeypatch, SWITCH)
    assert _doc(_verify(text, "chtMultiRegionFoam", "0.8.0")) == old


def test_the_default_is_next_on_the_coupled_log():
    """From 1.1.0 the default reads the coupled line as `next` does: the same verdict, reason
    for reason, on the coupled log."""
    text = _implicit_cyclic(20)
    default = _doc(_verify(text, "chtMultiRegionFoam", "default"))
    nxt = _doc(_verify(text, "chtMultiRegionFoam", "next"))
    assert (default["verdict"], default.get("rule")) == (nxt["verdict"], nxt.get("rule"))
    assert default["reasons"] == nxt["reasons"]
