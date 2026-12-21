"""The gate's own reading, checked before an accept (TRD APL-7, VER-5.17).

Outside the seven certification solvers Courant's readers are as unmeasured as its rules. So
before a provisional accept stands, the gate checks that it read the run as the run is: if it
did not, the run is `insufficient`, `reading_incomplete`, naming what was not read
(`courant.verify.policy.apply_reading`; zone 3 of the applicability design's D7). A reject on
evidence stands whatever the reading.

What is checked, each from the solver's own tables and the run's own output, never from names
guessed from a log:

(a) **The solver** is one of OpenFOAM v2406's, whose equations the gate's tables read
    (`courant.case.solvers.solved_fields`, generated from the pinned image's sources, APL-8), or
    one VER-21's table knows by the existing rules (`solvers.is_known`: OpenFOAM.org's `foamRun`
    and `foamMultiRun`, whose solver modules no table reads, so their pressure is asked by
    OpenFOAM's own names, `p` or `p_rgh`, and nothing else of (b)). A custom solver, or a run
    whose solver was not read, is not.
(b) **Its flow fields have residual history**, of the fields a log must show, which is not
    every field the solver can solve (which a log shows depends on the case: interFoam solves
    `alpha.<phase>` with a matrix only under `MULESCorr`, no isoAdvection solver does, and a
    solver with `momentumPredictor` off solves no velocity). So it asks only for:
    - a **pressure**: one of the solver's own pressure fields (`PRESSURES`) with a residual the
      tables place as the flow's (`convergence.residual_scope`). A solver whose own set names no
      pressure asks for a residual of any of its own fields; one whose set a library leaves open
      (`solvers.V2406_SOLVES_OPEN`) cannot show it, and its reading is incomplete;
    - a **velocity component**, for a solver whose own sources guard its momentum solve with
      `<control>.momentumPredictor()` (`solvers.V2406_MOMENTUM_PREDICTOR`, generated), unless
      `system/fvSolution` writes `momentumPredictor` off in the dictionary that control reads
      (`SIMPLE`, `PIMPLE`, `PISO`). Not written, it is on: solutionControl.C reads it with
      `getOrDefault("momentumPredictor", true)` (`solvers.MOMENTUM_PREDICTOR_DEFAULT`). Written
      as something not read as a switch (a `$macro`, a directive), or a file that cannot be read:
      taken as on, which asks more and never less. Without a case directory (a stored view holds
      no `fvSolution`) it is not asked. Behind `reader.explicit_momentum` (TRD VER-43) it is not
      asked of a solver whose own sources update the velocity under that switch without solving
      it (`explicit_momentum`: PDRFoam, UEqn.H:17, generated), which prints no velocity residual;
    - the **energy**, where the solver's own set solves the thermo's energy (`{energy}`, the
      template for `thermo.he()`: h, e, ha or ea), as `{energy}`, `{energy}u` or `rhoE`. A case
      whose energy equation the solver can switch off is not told apart: such a run reads
      incomplete, never accepted on a reading that may be short.
    A field the tables do not place (None) never satisfies an item: where it is the only
    candidate the reading is incomplete (it is listed as such).
    Under `reader.prescribed_flow` (TRD VER-30, by default from 1.1.0), a prescribed flow (`prescribed_flow`: interIsoFoam
    under `PIMPLE/frozenFlow yes`, and a log with no residual of its pressure or velocity) owes
    no pressure and no velocity, and owes instead the one equation it solves: the lines its
    solver prints of the advected phase fraction, read whole (every number read by a strict
    reader, `_strict`), in every time step (`solvers.phase_fraction_printed`, generated, looked
    up by the run's pair; `phase_fraction_missing`): every such line of every step is read
    (each subcycle's, when the solver subcycles its advection), but a `Phase-1` line the log
    itself shows to be the implicit predictor's print (`_predictor`: the nearest earlier
    non-blank line of its step is a linear solver's residual of the field the line names, not a
    `MULES:` line); a solver whose printed phase fraction the gate does not know owes
    it whole, so such a run is never accepted on a phase fraction not read. A prescribed flow
    that moves nothing (every Courant number read is 0, a flux of zero through every face:
    `prescribed_motion`, VER-30 as amended 18 Dec 2026), or of which no Courant number was read
    (an LTS one prints none), owes that it moves: insufficient, never accepted, never rejected.
    A printed number
    that is not finite is the law `bounds.phase_fraction`'s (a reject,
    `courant.verification.checks.phase_fraction_bounds`); a printed Phase-1 Min or Max outside
    [0, 1] beyond round-off is owed here (`phase_fraction_out_of_bounds`): no measured rule
    judges it, so the run is never accepted on it, in any zone, and never rejected on it.
    A run that is not shown prescribed (its log solved the flow in some steps, or its
    `fvSolution` does not end with the switch on) owes its pressure and velocity as any flowing
    run; and v2406 reads the switch at every outer loop, so the file as it ends does not show
    which steps ran frozen: for a solver of the prescribed-flow table, each step of the log that
    holds no residual of the solver's own pressure or velocity was frozen, whatever the switch
    reads at the end, and the phase fraction lines of those steps are owed and judged exactly as
    on a prescribed run (`frozen_phase_fraction`; the reviews of 70e0cadd and bfcff2bb).
(c) **The time loop and its end were read**: a `Time =` line for a solver with a time loop
    (VER-5.15's `no_time_markers`), and an exit code or the solver's `End` (VER-3, VER-5.16's
    `run_exit_code`).
(d) **A Courant number the solver printed was read**: a line CourantNo.H, compressibleCourantNo.H
    or a region's form writes (`Courant Number mean: ... max: ...`), or centralCourantNo.H's
    `Mean and max Courant Numbers`, with no Courant number in any step the parser read (the
    parser reads the last only behind `log.central_courant`, TRD VER-30, part 2, each value as
    the step's whose `Time =` follows it; there a run whose one central value read was printed
    for a step the log never opened, stopped before its first `Time =`, owes `PRE_STEP_ONLY`,
    the Courant number of a step taken). And a run
    that adjusts its time step on the Courant number (`adjustTimeStep yes` on a solver that
    honours it, `solvers.honours_adjust_time_step`, a transient march): setDeltaT.H divides
    `maxCo` by the `CoNum` CourantNo.H computes and prints, so its log printed one every step;
    none read is a reading incomplete. Only of a solver that computes one: a Courant number is
    a face flux over a cell, so a solver whose tables place no velocity among the fields it
    solves (`solvers.solved_fields`, complete; v2406's solidFoam, whose time step follows the
    diffusion number) prints none and owes none (`_computes_courant`; the re-judging of RRD
    RM-40's kept tutorials, heatTransfer/solidFoam/movingCone).

(e) **The fields the run wrote were read**: the files under the time read's `<time>/<region>/`
    directories (`courant.verification._fluid_reader.region_files`: those regionProperties
    names when read whole, whatever the solver's name, else each subdirectory holding a field
    file), less those a judged check read (`pipeline._regions_unread`: the energy-flow balance's
    phi, T and U of an open region), are
    read by no check, so such a run's reading is incomplete (S, 25 Nov 2026). Its region
    residuals may all be within their bars; its fields, and so whether the run reached its
    answer, were not looked at. Behind `reader.rm40_gaps` (TRD VER-30, P-REGION-FIELDS) each
    region's files are read per region (`_fluid_reader._read_regions`); a file read leaves item
    (e) only when the field plausibility check, which reads each one, decided
    (`pipeline._regions_unread`: read is not judged). Still named: a file that did not read as
    a field, a region regionProperties names with no directory at the time read, and a field
    the plausibility check bounds that the region started with and did not write (each
    `(not written)`). So item (e) is dropped only for regions read whole and judged (the aim:
    RRD RM-40's chtMultiRegionFoam/solarBeamWithTrees, externalSolarLoad and
    chtMultiRegionSimpleFoam/jouleHeatingSolid, whose kept runs are not yet judged here). Not
    for a decomposed run, whose region files stay named.
    Where the regions' fields were read, the plausibility check that leaves them out of (e)
    asks a temperature only its sign, so a region the run declares solid
    (`_fluid_reader.solid_regions`) whose written `T`, or the `T` it started from as its solver
    read it (`_fluid_reader.region_start`), is above `SOLID_T_MAX` (5,000 K, no solid's) is owed
    beside (e), naming the region, the value and the time or the start's files
    (`solid_temperature`; TRD VER-45 as amended 18 Dec 2026, T-CHT-SOLID-T).

Deterministic, read-only: it reads one entry of `system/fvSolution` and, for a multi-region
case, `constant/regionProperties` (which regions are solids), files the case reader already
read (noted in the manifest, VER-14), and only for a case directory. Asked of a provisional
accept, under `reading.check` (on by default from 0.8.0).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace

from courant.case import solvers
from courant.events import EventKind
from courant.watcher.parser import SCOPED_FIELD_NAME

#: The pressure fields v2406's flow solvers solve, as their tables name them (APL-8): `p`,
#: `p_rgh` (buoyant and VoF), `p_gh` (potentialFreeSurfaceFoam and its DyM twin), `ph_rgh`
#: (fireFoam's hydrostatic pressure, beside its `p_rgh`).
PRESSURES = ("p", "p_rgh", "p_gh", "ph_rgh")
#: The velocity templates of the tables.
VELOCITIES = ("U", "U.{phase}", "U[.{phase}]")
#: The energy templates: the thermo's `he()` (`{energy}`, per phase, the unburnt gas's
#: `{energy}u`) and a density-based solver's conserved total energy (`rhoE`).
ENERGIES = ("{energy}", "{energy}[.{phase}]", "{energy}u", "rhoE")

#: A Courant number line a v2406 solver prints: CourantNo.H and compressibleCourantNo.H
#: (`Courant Number mean: <mean> max: <max>`, a multi-region solver's prefixed with
#: `Region: <name>`; not alphaCourantNo.H's `Interface Courant Number`, which is an extra one),
#: and centralCourantNo.H's (`Mean and max Courant Numbers = <mean> <max>`).
_COURANT_PRINTED = re.compile(
    r"(?<![A-Za-z] )Courant Number mean:|^Region: \S+ Courant Number mean:"
    r"|^Mean and max Courant Numbers", re.MULTILINE)
#: Behind `reader.rm40_gaps` (TRD VER-30), also cavitatingFoam's own line (its own CourantNo.H,
#: v2406 applications/solvers/multiphase/cavitatingFoam/CourantNo.H:59-62: `phi Courant Number
#: mean: <mean> max: <max> acoustic max: <acoustic>`), which the parser then reads
#: (`courant.watcher.parser`, `phi_courant`).
_COURANT_PRINTED_RM40 = re.compile(_COURANT_PRINTED.pattern + r"|^phi Courant Number mean:",
                                   re.MULTILINE)
#: TRD VER-30, part 2 (behind `log.central_courant`; the sixth review of 0.8.0): item (d) of a
#: run whose only central Courant value read is one the parser set aside, printed for a step
#: whose `Time =` the log does not hold (`ResidualPayload.courant_pre_step`; a run stopped, or a
#: log cut, before its first `Time =`; T-READERS-2-REAL).
PRE_STEP_ONLY = ("the Courant number of a step taken: only a value printed for a step whose "
                 "`Time =` line the log does not hold was read")

#: The `fvSolution` dictionaries a v2406 solver's control reads `momentumPredictor` from.
SIMPLE, PIMPLE, PISO = "SIMPLE", "PIMPLE", "PISO"

#: TRD VER-30 (T-GATE-READERS-1, behind `reader.rm40_gaps`; the review's major 1): the lines a
#: v2406 VoF solver prints of the phase fraction it advects, at every step, which a prescribed
#: flow (`prescribed_flow`) owes in item (b) in place of the pressure and velocity it does not
#: solve (their opening words are the source scan's `PHASE_1` and `ISO_BOUNDING`). The solver's
#: own line, `Phase-1 volume fraction = <domain fraction>  Min(<alpha1>) = <min>  Max(<alpha1>)
#: = <max>` (interIsoFoam/alphaEqn.H:37-41, VoF/alphaEqn.H:263-267), the field as advanced; and
#: isoAdvection's, `isoAdvection: After conservative bounding: min(alpha) = <min>, max(alpha) =
#: 1 + <max - 1>` (src/transportModels/geometricVoF/advectionSchemes/isoAdvection/
#: isoAdvectionTemplates.C:457-458, `isoAdvection::advect`, printed on every call before any
#: clipping, `applyBruteForceBounding` at line 463).
PHASE_1 = "Phase-1 volume fraction"
ISO_BOUNDING = "isoAdvection: After conservative bounding"
_PHASE_1_LINE = re.compile(
    r"^Phase-1 volume fraction = (\S+)\s+Min\((\S+?)\) = (\S+)\s+Max\(\S+?\) = (\S+)[ \t\r]*$",
    re.MULTILINE)
_ISO_BOUNDING_LINE = re.compile(
    r"^isoAdvection: After conservative bounding: min\(alpha\) = (\S+), max\(alpha\) = 1 \+ "
    r"(\S+)[ \t\r]*$", re.MULTILINE)
#: A step's start, as the parser reads one (`courant.watcher.parser._RE_TIME`).
_TIME_LINE = re.compile(r"^Time = (\S+)", re.MULTILINE)
#: {solver: the lines its own sources print of the phase fraction at every step it advects it,
#: in the order printed, with where}: `solvers.phase_fraction_printed(pair=)`, generated from
#: the sources of the run's (fork, version) pair (v2406's: the source scan's `phase_fraction`
#: section; one fact, one implementation), looked up per run (`_printed`): a pair with no table
#: knows no line, so its phase fraction is owed (insufficient), never judged by the law.
#: interIsoFoam: its alphaEqn.H (through alphaEqnSubCycle.H, interIsoFoam.C:164, ahead of the
#: frozenFlow guard at 168) calls `advector.advect` (alphaEqn.H:10), which prints the bounding
#: line, and then prints its own (alphaEqn.H:37). interFoam: VoF/alphaEqnSubCycle.H includes
#: VoF/alphaEqn.H (interFoam.C:152, ahead of its guard at 156), whose last statement prints the
#: line (263). A solver of `solvers.prescribed_flow` not in its pair's table
#: (icoReactingMultiphaseInterFoam) owes the phase fraction all the same, and its reading is
#: never complete.
#:
#: Which `Phase-1` lines are read is decided from the log alone, for every solver alike: all of
#: them, in every step, but the implicit predictor's. interFoam's VoF/alphaEqn.H prints the
#: Phase-1 words twice: under `if (MULESCorr)`, straight after `alpha1Eqn.solve()` (the
#: predictor's field, before the limited correction; the print at 124, the solve just above
#: it), and as its last statement (263, the table's, the field as advanced, after
#: `MULES::correct` or `MULES::explicitSolve`, whose own prints open with `MULES:`); and
#: VoF/alphaEqnSubCycle.H includes alphaEqn.H once per subcycle, so a step of a run with
#: `nAlphaSubCycles` above 1 prints the table's line once per subcycle, each one read. A
#: linear solver's `solve` prints its residual line (`<solver>:  Solving for <field>, Initial
#: residual = ...`) as it returns, so the predictor's line is the one whose nearest earlier
#: non-blank line in its step is such a residual of the very field the line names
#: (`_predictor`; the real damBreak runs: `smoothSolver:  Solving for alpha.water` before the
#: predictor's line, `MULES: Correcting alpha.water` before the table's). Any other line is read:
#: reading one line more can only hold a run back (a value outside [0, 1] is owed, never a
#: reject; only a number not finite rejects). The line numbers are the source scan's
#: (scripts/v2406_solvers.py `scan_phase_fraction`); the order of solve and print is also the
#: committed real interFoam logs'. interIsoFoam solves no matrix of its phase fraction, so none
#: of its lines follows such a residual (RM-40's four real runs), and every one is read.
#:
#: A linear solver's residual line as it prints one (the parser's `_RE_RESIDUAL`, with the
#: solver's name, which that leaves out), the whole line. Its field is the parser's
#: `SCOPED_FIELD_NAME` (TRD VER-46): a scoped name (`kinematicCloud:alpha`) is never the field
#: a Phase-1 line names, so reading one more line here answers no differently.
_RESIDUAL_LINE = re.compile(
    r"^(\S+):\s+Solving for (" + SCOPED_FIELD_NAME + r"),\s*Initial residual = \S+,"
    r"\s*Final residual = \S+,\s*No Iterations \d+\s*$")
#: The name MULES's own prints open with (`MULES: Correcting alpha.water` in the real logs):
#: never a linear solver's residual, whatever follows it.
MULES = "MULES"
#: TRD VER-30: how far a printed Phase-1 Min or Max may be outside [0, 1] and still be read as
#: in it: round-off. A clamp is exact, a coupled face is a weighted average of two values off
#: [0, 1] by a few units in the last place (2.2e-16 each), and printing to the stream's precision
#: rounds no value of [0, 1] out of it; the unclipped real discInConstantFlow prints 9.99e-14
#: outside. Past it a printed extreme is outside [0, 1], which no measured rule judges
#: (`phase_fraction_out_of_bounds`): the run is never accepted on it, and never rejected.
PHASE_FRACTION_ROUND_OFF = 1e-12

#: A number as a C++ stream prints a double: a decimal (`-0.2`, `1`, `9.38958e-06`), or a
#: value that is not finite (`nan`, `-nan`, `inf`, `-inf`; case aside). Nothing else is read
#: (`_strict`): Python's own `float` would also take `1_0`, `infinity` with spaces around it and
#: other forms no OpenFOAM stream writes.
_DECIMAL = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_NOT_FINITE = re.compile(r"[+-]?(?:nan|inf)", re.IGNORECASE)


def _strict(token: str) -> float | None:
    """`token` read strictly as a printed double (`_DECIMAL`, `_NOT_FINITE`): the value, which
    is nan or infinite for a printed `nan` or `inf`; None for anything else, and for a decimal a
    double cannot hold (`1e999`), which no stream prints. None is a number not read, never a
    finite one."""
    if _NOT_FINITE.fullmatch(token):
        return float(token)
    if not _DECIMAL.fullmatch(token):
        return None
    value = float(token)
    return value if math.isfinite(value) else None


@dataclass(frozen=True)
class Excursion:
    """One printed number of the phase fraction: how far it is outside [0, 1] (`math.inf` when it
    is not finite), the value, the line it was printed on, the field, the step's time, and which
    number of the line it is (`Min`, `Max`, `the domain fraction`, `min`, `max`)."""

    excursion: float
    value: float
    line: str
    field: str
    time: str | None
    number: str = ""


@dataclass(frozen=True)
class PhaseFraction:
    """`phase_fraction`'s reading of a log: the steps (each `Time =` line), how many of them
    do not hold each kind of line read whole (`lacking`, by `PHASE_1` and `ISO_BOUNDING`: no
    such line, or one with a number `_strict` does not read), the phase fraction fields the
    Phase-1 lines name, the worst excursion over every extreme read (None when none was), and
    by kind of line (`worst_of`): its worst extreme (None for a kind none of whose extremes was
    read) and its first number that is not finite (`not_finite`, None when every one read is
    finite; a Phase-1 line's domain fraction counts here, though it is no extreme). `solved`:
    the steps left out because they solved the flow (`phase_fraction`'s `flow`); `steps` counts
    only the steps read (on a prescribed flow, every one). `frozen`: read as the frozen steps of a
    run not shown prescribed (`frozen_phase_fraction`), which the words then call frozen.
    `fractions`: the domain fractions the Phase-1 lines read print, each once, as printed, in the
    order first read (T-FROZEN-FLOW-MOTION: `prescribed_motion` says the one a still flow keeps)."""

    steps: int
    lacking: dict[str, int]
    phases: tuple[str, ...]
    worst: Excursion | None
    worst_of: dict[str, Excursion | None] = field(default_factory=dict)
    not_finite: dict[str, Excursion | None] = field(default_factory=dict)
    solved: int = 0
    frozen: bool = False
    fractions: tuple[str, ...] = ()


def _excursion(value: float) -> float:
    if not math.isfinite(value):
        return math.inf
    return max(0.0, -value, value - 1.0)


def _solves_flow(step: str, flow) -> bool:
    """Whether one step's text holds a residual of a field `flow` names (the solver's own
    pressure and velocity templates, any phase): a `Solving for <field>` line as the parser reads
    one (`courant.watcher.parser._RE_RESIDUAL`, one reader of the line)."""
    from courant.watcher.parser import _RE_RESIDUAL

    return _matches([m.group(1) for m in _RE_RESIDUAL.finditer(step)], flow, None)


def phase_fraction(log_text: str | None, *, flow=()) -> PhaseFraction:
    """TRD VER-30: read the advected phase fraction's lines (`_PHASE_1_LINE`,
    `_ISO_BOUNDING_LINE`) in each step of the log (the text from one `Time =` line to the next):
    every number each prints, read by `_strict`. A step whose line of a kind is absent, or holds
    a number not read, lacks that line (it is not read whole); a number read as nan or inf is
    kept as not finite, wherever it stands. `flow` (the solver's own pressure and velocity
    templates; empty: none) leaves out each step that holds a residual of one of them
    (`_solves_flow`): only the frozen steps are read, and the rest counted in `solved`. Every
    line of each kind in a step is read (one per subcycle where the solver subcycles), but a
    `Phase-1` line the log shows to be the implicit predictor's print (`_predictor`), which is
    not read at all. Decided from the log alone, whatever the solver. Deterministic; reads the
    text it is given."""
    text = log_text or ""
    starts = [(m.start(), m.group(1)) for m in _TIME_LINE.finditer(text)]
    solved = 0
    lacking = {PHASE_1: 0, ISO_BOUNDING: 0}
    phases: list[str] = []
    worst: Excursion | None = None
    worst_of: dict[str, Excursion | None] = {PHASE_1: None, ISO_BOUNDING: None}
    not_finite: dict[str, Excursion | None] = {PHASE_1: None, ISO_BOUNDING: None}
    fractions: list[str] = []

    def judge(value: float, line: str, name: str, time: str, number: str,
              excursion: float | None = None, extreme: bool = True) -> None:
        nonlocal worst
        ex = _excursion(value) if excursion is None else excursion
        held = Excursion(ex, value, line, name, time, number)
        if not math.isfinite(ex) and not_finite[line] is None:
            not_finite[line] = held
        if not extreme and math.isfinite(ex):
            return
        if worst is None or ex > worst.excursion:
            worst = held
        kept = worst_of[line]
        if kept is None or ex > kept.excursion:
            worst_of[line] = held

    for i, (at, time) in enumerate(starts):
        step = text[at:starts[i + 1][0] if i + 1 < len(starts) else len(text)]
        if flow and _solves_flow(step, flow):
            solved += 1
            continue
        # In the order interIsoFoam prints them: isoAdvection's line inside `advect`, then the
        # solver's (alphaEqn.H:10, then 37), so a value both print is named by the first.
        seen, whole = False, True
        for m in _ISO_BOUNDING_LINE.finditer(step):
            seen, (lo, over) = True, (_strict(m.group(1)), _strict(m.group(2)))
            if lo is not None:
                judge(lo, ISO_BOUNDING, "alpha", time, "min")
            if over is not None:
                # `1 + <max - 1>`: the excursion is the printed difference itself, read whole.
                judge(1.0 + over, ISO_BOUNDING, "alpha", time, "max",
                      excursion=max(0.0, over) if math.isfinite(over) else math.inf)
            whole = whole and lo is not None and over is not None
        lacking[ISO_BOUNDING] += not (seen and whole)
        seen, whole = False, True
        for m in _PHASE_1_LINE.finditer(step):
            name = m.group(2)
            if _predictor(step, m.start(), name):
                continue
            fraction, lo, hi = (_strict(m.group(k)) for k in (1, 3, 4))
            seen = True
            if name not in phases:
                phases.append(name)
            if m.group(1) not in fractions:
                fractions.append(m.group(1))
            if fraction is not None:
                judge(fraction, PHASE_1, name, time, "the domain fraction", extreme=False)
            if lo is not None:
                judge(lo, PHASE_1, name, time, "Min")
            if hi is not None:
                judge(hi, PHASE_1, name, time, "Max")
            whole = whole and None not in (fraction, lo, hi)
        lacking[PHASE_1] += not (seen and whole)
    return PhaseFraction(steps=len(starts) - solved, lacking=lacking, phases=tuple(phases),
                         worst=worst, worst_of=worst_of, not_finite=not_finite, solved=solved,
                         fractions=tuple(fractions))


def _predictor(step: str, at: int, name: str) -> bool:
    """Whether the `Phase-1` line at `at` of one step's text, naming the field `name`, is the
    implicit predictor's print (VoF/alphaEqn.H, under `if (MULESCorr)`, right after its
    `alpha1Eqn.solve()`): the nearest earlier non-blank line of the step is a linear solver's
    residual line (`_RESIDUAL_LINE`) of that same field, and not MULES's. Anything else (another
    field, a `MULES:` line, no line before it in the step, a line read any other way) is not the
    predictor's, and the line is read."""
    before = step[:at].rstrip().rpartition("\n")[2].strip()
    residual = _RESIDUAL_LINE.match(before)
    return residual is not None and residual.group(1) != MULES and residual.group(2) == name


def _printed(solver: str | None, *, pair) -> tuple[tuple[str, str], ...] | None:
    """The lines `solver` prints of the phase fraction it advects, each with where, in the
    order printed, from the table generated for the run's (fork, version) `pair`
    (`solvers.phase_fraction_printed`, looked up per call), the solver named as the tables name
    it (`solvers.solved_fields`); None for a solver that table does not hold, and for a pair
    with no table (its phase fraction is then owed whole, never judged by the law)."""
    fields = solvers.solved_fields(solver, pair=pair)
    name = fields.solver if fields is not None else solver
    return (solvers.phase_fraction_printed(pair=pair) or {}).get(name or "")


def printed_phase_fraction(solver: str | None, *, pair) -> tuple[str, ...]:
    """The opening words of the lines `solver` prints of the phase fraction it advects, in the
    order printed (`_printed`, generated, for the run's `pair`); empty for a solver that prints
    none the gate reads, and for a pair with no table."""
    return tuple(line for line, _ in _printed(solver, pair=pair) or ())


def phase_fraction_out_of_bounds(read: PhaseFraction) -> str | None:
    """TRD VER-30, item (b) of a prescribed flow: a printed Phase-1 Min or Max outside [0, 1] by
    more than `PHASE_FRACTION_ROUND_OFF`, in plain words with the value exactly as read (its
    `repr`, never rounded: `1.000000001` is not shown as `1`) and the step; None when
    every one read is within it, or the worst is not finite (the law `bounds.phase_fraction`
    rejects that). No measured rule judges a phase fraction printed outside its bounds: whether
    the solver clips the field before it prints it or not, the gate has no committed
    measurement of how far a sound run's printed value strays, so such a run is never accepted
    on it, in any zone and with or without the applicability decision (the reading check is
    zone-free, VER-5.17), and never rejected on it either (a law-based reject on a clipped run
    waits for a measurement)."""
    worst = read.worst_of.get(PHASE_1)
    if (worst is None or not math.isfinite(worst.excursion)
            or worst.excursion <= PHASE_FRACTION_ROUND_OFF):
        return None
    return (f"the phase fraction: printed outside [0, 1], {worst.field} {worst.number} "
            f"{worst.value!r} at time {worst.time} (the `{PHASE_1}` line), by "
            f"{worst.excursion:.3g}, beyond round-off ({PHASE_FRACTION_ROUND_OFF:g}); "
            "out-of-bounds phase fractions are not judged by a measured rule, whether or not "
            "the solver clips the field, so the run is not accepted on it")


def phase_fraction_missing(solver: str, log_text: str | None, *, pair,
                           advected: PhaseFraction | None = None) -> list[str]:
    """Item (b) of a prescribed flow (`prescribed_flow`), and of the frozen steps of a run not
    shown prescribed (`frozen_phase_fraction`): the phase fraction lines `solver` prints at every
    step (`_printed`, from the table of the run's `pair`, looked up here) that the log does not
    hold read whole in each step, and a printed Phase-1 extreme outside [0, 1] beyond round-off
    (`phase_fraction_out_of_bounds`), in plain words; a solver whose printed phase fraction its
    pair's table does not know (or a pair with no table) owes it whole: insufficient, never a
    reject. `advected`: the log's `phase_fraction`, where the caller has it; on a run
    not shown prescribed, the reading of its frozen steps alone (`frozen_phase_fraction`), whose
    steps the words then call frozen."""
    printed = _printed(solver, pair=pair)
    frozen = advected is not None and (advected.frozen or advected.solved > 0)
    if printed is None and frozen:
        # Frozen in some steps (`frozen_phase_fraction`): those steps' phase fraction is owed
        # whole all the same (icoReactingMultiphaseInterFoam; the reviews of 70e0cadd and
        # bfcff2bb).
        solved = (f"it was solved in {advected.solved} others" if advected.solved else
                  "no step solved it")
        return [(f"the phase fraction: the flow was frozen in {advected.steps} time steps "
                 f"({solved}), so the phase fraction is those steps' whole solve, and the gate "
                 f"reads no line {solver} prints of it")]
    if printed is None:
        return [(f"the phase fraction: the flow is prescribed, so the phase fraction is the "
                 f"run's whole solve, and the gate reads no line {solver} prints of it")]
    read = advected if advected is not None else phase_fraction(log_text)
    if read.steps == 0:
        return ["the phase fraction: no time step was read"]
    steps = (f"{read.steps} frozen time steps (the flow was solved in {read.solved} others)"
             if read.solved else
             f"{read.steps} frozen time steps (no step solved the flow)" if read.frozen else
             f"{read.steps} time steps")
    missing = [(f"the phase fraction: no `{line}` line read whole ({where}) in "
                f"{read.lacking[line]} of {steps}")
               for line, where in printed if read.lacking[line]]
    if any(line == PHASE_1 for line, _ in printed):
        out = phase_fraction_out_of_bounds(read)
        missing.extend([out] if out is not None else [])
    return missing


@dataclass(frozen=True)
class Reading:
    """The gate's reading of one run (TRD APL-7). `complete`: every item read; `missing`, what
    was not, each in plain words, in the order (a) to (d). `unplaced` and `apart`: the run's
    residual names the tables do not place, and those of a non-flow family with the family
    (APL-9's `convergence.ResidualScope`), for whoever states the coverage."""

    complete: bool
    missing: tuple[str, ...]
    unplaced: tuple[str, ...] = ()
    apart: tuple[tuple[str, str], ...] = ()


def control_dictionary(solver: str | None, *, pair) -> str | None:
    """The `fvSolution` dictionary whose `momentumPredictor` `solver`'s own sources ask
    (`solvers.V2406_MOMENTUM_PREDICTOR`, generated from the pinned image), for the (fork,
    version) `pair` the run was read as (APL-8); None for a solver that never asks it, or one the
    tables do not read."""
    from courant.case import solvers

    fields = solvers.solved_fields(solver, pair=pair)
    return None if fields is None else solvers.momentum_predictor(pair=pair).get(fields.solver)


def explicit_momentum(solver: str | None, *, pair, checks: str = "next") -> str | None:
    """TRD VER-43 (T-MOMENTUM-EXPLICIT, behind `reader.explicit_momentum`): the guard's file and
    line where `solver`'s own sources update the velocity under `<control>.momentumPredictor()`
    without solving any matrix of it (`solvers.momentum_unsolved`, generated from the pinned
    image, looked up by the run's `pair`: PDRFoam, UEqn.H:17), so its log prints no velocity
    residual and item (b) asks none. None with the switch off, for a solver the tables do not
    read, and for every other solver."""
    from courant.verify import checks as _checks

    if not _checks.enabled(_checks.READER_EXPLICIT_MOMENTUM, checks):
        return None
    fields = solvers.solved_fields(solver, pair=pair)
    if fields is None:
        return None
    entry = (solvers.momentum_unsolved(pair=pair) or {}).get(fields.solver)
    return None if entry is None else entry[1]


def _matches(names, templates, phases) -> bool:
    from courant.case.solvers import names_field
    from courant.watcher.parser import REGION_SEPARATOR

    return any(names_field(t, name.split(REGION_SEPARATOR, 1)[0], phases)
               for name in names for t in templates)


def _unplaced(scope) -> str:
    """The residuals the tables do not place, which may be the item's only candidates (APL-7
    (e)): named, never counted as read."""
    return (f" (not placed by the solver's tables: {', '.join(scope.unplaced)})"
            if scope.unplaced else "")


def _solid_only(case_dir: str | None, config) -> bool:
    """Whether a multi-region case's every region is a solid: `constant/regionProperties` read
    whole (`CaseConfig.regions` names its regions) by its one reader
    (`_foam_reader.read_region_properties`), each region under `solid`, as the fingerprint's
    `_fluid_regions` tells a fluid from a solid. False for a one-region case, or a file that
    cannot be read whole (asks more, never less)."""
    if not case_dir or not getattr(config, "regions", None):
        return False
    from courant.case._foam_reader import read_region_properties

    try:
        kinds = read_region_properties(case_dir) or {}
    except (OSError, ValueError):
        return False
    names = [r for listed in kinds.values() for r in listed]
    return bool(names) and set(names) <= set(kinds.get("solid", ()))


def _solved(fields, case_dir: str | None, config) -> tuple[str, ...]:
    """What this run solves, as the solver tables place it (`solvers.solved_fields`), less the
    pressures and velocities when the case's every region is a solid (`_solid_only`): the one
    answer items (b) and (d) both read (the second review of 0.8.0, minor 2)."""
    own = tuple(fields.fields) if fields is not None else ()
    if fields is not None and _solid_only(case_dir, config):
        own = tuple(t for t in own if t not in PRESSURES and t not in VELOCITIES)
    return own


def _computes_courant(fields, own) -> bool:
    """Whether the run computes a Courant number, read off what it solves (`_solved`): a
    velocity among its fields (a Courant number is a face flux over a cell), or a table that
    places its fields incompletely or not at all (asks more, never less). False for a solver
    whose complete table solves no velocity (solidFoam: `{energy}` alone), and for a
    multi-region case with no fluid region (chtMultiRegionFoam computes one only in its loop
    over the fluid regions)."""
    if fields is None or not fields.complete:
        return True
    return any(t in VELOCITIES for t in own)


def prescribed_flow(solver: str | None, *, pair, case_dir: str | None, events,
                    checks: str = "next") -> str | None:
    """TRD VER-30 (T-GATE-READERS-1, `reader.prescribed_flow`, by default from 1.1.0): whether the
    run's flow is
    prescribed, and so solves no momentum, pressure or turbulence equation: the solver's own loop
    skips them on a switch (`solvers.prescribed_flow`, generated from v2406's sources: interIsoFoam
    `if (pimple.frozenFlow()) { continue; }` at interIsoFoam.C:168, ahead of `UEqn.H` and
    `pEqn.H`), the case's `system/fvSolution` writes that switch on in the dictionary the
    control reads (`PIMPLE/frozenFlow yes`; `_foam_reader.loop_switch`), and the log agrees: no
    step of `events` (the parsed log) holds a residual of the solver's own pressure or velocity
    (`solvers.solved_fields`' `PRESSURES` and `VELOCITIES`, any phase). The switch is read at
    every outer loop (`pimpleControl::read`, pimpleControl.C:202, calls `solutionControl::read`,
    which reads it, solutionControl.C:52), so the file as it stands at the end does not show what
    each step ran; a step that solved the flow is the run's own word that it was not prescribed
    there (the review of 3498dc0f, major 1). Not written, the switch is off (`getOrDefault(
    "frozenFlow", false)`, `solvers.FROZEN_FLOW_READ`); written as anything not read as a switch,
    or a file not read, off too: the flow is then owed, which asks more and never less. The
    answer names the switch and the line, for the verdict's sentence; None when the flow is not
    shown prescribed, without a case directory, or with the switch off. `events` empty (the
    pre-run check, before any log) asks the switch alone. Asked once per verdict
    (`courant.verify.pipeline`), which hands the answer to item (b) (`check_reading`), VER-5.5
    (`policy.decide`) and `physics.nu`'s own condition (`applicability.viscosity_used`)."""
    switch = _frozen_switch(solver, pair=pair, case_dir=case_dir, checks=checks)
    if switch is None:
        return None
    _fields, flow, said = switch
    from courant.verification.convergence import residual_names

    if _matches(residual_names(list(events or ())), flow, None):
        return None
    return said


#: The opening words of item (b)'s sentence on a prescribed flow of which no Courant number was
#: read (`prescribed_motion`; the review of aac9e9f1).
UNSHOWN = "the prescribed flow's motion"


def prescribed_motion(solver: str, events, *, log_text: str | None = None,
                      advected: PhaseFraction | None = None) -> str | None:
    """TRD VER-30 as amended 18 Dec 2026 (T-FROZEN-FLOW-MOTION; `reader.prescribed_flow` accepts a
    frozen or prescribed flow only when that flow moves something): item (b) of a run whose flow
    is prescribed (`prescribed_flow` not None; the caller asks only then) when that flow moves
    nothing, or when no Courant number was read, so nothing shows that it moves, in plain words;
    None only when a Courant number read shows it moves something.

    The fact is the solver's own, printed every step: v2406's CourantNo.H
    (src/finiteVolume/cfdTools/incompressible/CourantNo.H:38-50) prints `max:` as
    `0.5*gMax(sumPhi/V)*deltaT`, `sumPhi` the sum of `mag(phi)` over each cell's faces, so a
    maximum of 0 is a flux of zero through every face of the mesh. Every Courant number the parser
    read (`ResidualPayload.courant_max`, one per printed line, the one before the time loop
    included) is 0, and at least one was read: the prescribed flow carries the phase fraction it
    advects nowhere, so the run exercised no equation the gate can judge. RRD RM-45 part A's three
    interFoam runs with `PIMPLE/frozenFlow yes` start from `uniform (0 0 0)` and print
    `Courant Number mean: 0 max: 0` in every step; RM-40 arm A's interIsoFoam prescribed flows
    print one above 0 (discInReversedVortexFlow's first is 0, every later one above 0). One value
    above 0, or not finite, anywhere: the flow moved, and this item is not owed.

    None read is owed too, here, and not left to item (d) (the review of aac9e9f1): item (d)
    owes a Courant number only when one is printed but not read, or when the run adjusts its time
    step on it and does not march to a steady state. A local-time-stepping run does march to one
    (`CaseConfig.marches_to_steady_state` under `case.local_euler`), and v2406's interFoam under
    LTS runs `setRDeltaT.H` in place of `CourantNo.H` (interFoam.C:81-102), so it prints no
    Courant number and item (d) owes none: without this, a frozen flow under `localEuler` would
    be accepted with nothing read that shows it moves. Asks more, never less: a prescribed flow
    that moves but prints no Courant number is insufficient, which VER-30 as amended allows.

    The words name the field the solver's Phase-1 lines advect and, where every step read prints
    one and all print the same domain fraction (`PhaseFraction.fractions`), that fraction: said
    beside the decision, never the decision (a conservative advection that moves the interface
    keeps its volume fraction too). `advected`: the verdict's `phase_fraction` of the log, read
    here from `log_text` when not given. Insufficient, never a reject: a still fluid breaks no
    law, and without a specification the gate does not know whether it was the task's intent."""
    courant = [e.payload.courant_max for e in events or ()
               if e.kind is EventKind.RESIDUAL
               and getattr(getattr(e, "payload", None), "courant_max", None) is not None]
    if courant and any(c != 0 for c in courant):
        return None
    read = advected if advected is not None else phase_fraction(log_text)
    field_ = f" ({', '.join(read.phases)})" if read.phases else ""
    if not courant:
        return (f"{UNSHOWN}: no Courant number {solver} printed was read, so nothing the gate "
                f"read shows that the flow carries the phase fraction it advects{field_} "
                "anywhere; a prescribed flow is accepted only when it moves something")
    kept = (f" (its printed volume fraction is {read.fractions[0]} in each of {read.steps:,} "
            "time steps read)"
            if len(read.fractions) == 1 and read.steps and not read.lacking[PHASE_1] else "")
    return (f"the prescribed flow moves nothing: every Courant number {solver} printed is 0 "
            f"({len(courant):,} of {len(courant):,} read), so the flux through every face is zero "
            f"and the phase fraction it advects{field_} is carried nowhere{kept}; a prescribed "
            "flow that moves nothing exercises no equation the gate can judge, so the run is not "
            "accepted")


#: TRD VER-45 as amended 18 Dec 2026 (T-CHT-SOLID-T): the temperature, in kelvin, above which a
#: region the run declares solid holds no solid's temperature. Above the melting point of every
#: substance measured at the pressures a conjugate heat transfer run models: the highest measured
#: at one atmosphere are the refractory carbides' (hafnium carbide, about 4,230 K), and graphite's
#: melting line peaks near 4,800 K at a few gigapascals. Not a law (solids are hotter at pressures
#: no such run models: the Earth's inner core, about 5,400 K at 330 GPa) and measured on no run, so
#: it holds an accept and never rejects. The committed healthy solids read far below it
#: (cht_plate's plate 314 to 350 K, jouleHeatingSolid's 501 to 679 K); RRD RM-45 part A's
#: multiRegionHeater with its heater started at 1e5 K reads 17,222 K in heater at its endTime.
SOLID_T_MAX = 5000.0
#: The opening words of the item (`solid_temperature`).
SOLID_HOT = "the temperature of the solid regions"


def solid_temperature(regions, solid, time, starts=None) -> str | None:
    """TRD VER-45 as amended 18 Dec 2026 (T-CHT-SOLID-T): the reading check's item on the solid
    regions' temperature, in plain words, or None.

    `regions` is the region reader's `FieldData.regions` ({region: {field: values}}, the fields
    read at `time`, per region, never merged; behind `reader.region_fields`), `solid` the regions
    `courant.verification._fluid_reader.solid_regions` names solid (regionProperties read whole
    lists it under `solid`, and the log prints the solver's `SOLID_MESH` line for it: the one
    reading). `starts` ({region: (the files read, the values)}, `_fluid_reader.region_start`'s,
    for the same regions) is the `T` each solid started from, as its solver read it. Of each such
    region, its written `T` and its start, each the largest finite value: above `SOLID_T_MAX`,
    the region is named with that value, how many values are above it, and the time read or the
    start's files. A region not named solid (a fluid, whose flame or arc may be hotter), a solid
    with no `T` read at either, and a non-finite value (the plausibility law's:
    `bounds.plausibility` rejects it) are not.

    Why the start too (the review of T-CHT-SOLID-T, major): a solid with no source started above
    the bar cools by conduction. RM-45's heater, started at 1e5 K, read 33,943 K at time 50 and
    17,222 K at 100; a longer run, or a smaller fault (2e4 K), writes every time below the bar
    while the start no solid holds stays where the solver read it.

    Why it is the reading check's: where the regions' fields are read, item (e) leaves them only
    when the plausibility check decided on them (`pipeline._regions_unread`), and that check asks a
    temperature only its sign. A solid at 17,000 K passes it, so the check that stood for the
    solid's written fields read nothing that could stand behind an accept. Insufficient, never a
    reject (`SOLID_T_MAX`: a judgement, not a law)."""
    import numpy as np

    def over(values) -> tuple[float, int, int] | None:
        """(the largest finite value, how many are above the bar, how many values) or None."""
        if values is None:
            return None
        arr = np.asarray(values, dtype=float).ravel()
        finite = arr[np.isfinite(arr)]
        if not finite.size or float(finite.max()) <= SOLID_T_MAX:
            return None
        return float(finite.max()), int(np.count_nonzero(finite > SOLID_T_MAX)), int(arr.size)

    def _above_share(above: int, size: int) -> str:
        return (f"{above:,} of {size:,} value{'' if size == 1 else 's'} above "
                f"{SOLID_T_MAX:,.0f} K")

    hot: list[str] = []
    for region in sorted(solid or ()):
        written = over((regions or {}).get(region, {}).get("T"))
        files, values = (starts or {}).get(region) or ((), None)
        began = over(values)
        if written is None and began is None:
            continue
        said: list[str] = []
        if written is not None:
            said.append(f"reads {written[0]:,.0f} K at most ({_above_share(*written[1:])}) at time "
                        f"{time}")
        if began is not None:
            where = (files[0] if len(files) == 1
                     else f"{files[0]} to {files[-1]}, {len(files):,} ranks")
            said.append(f"{'having started' if said else 'started'} from {began[0]:,.0f} K at "
                        f"most ({_above_share(*began[1:])} in {where})")
        hot.append(f"T in region {region} " + ", ".join(said))
    if not hot:
        return None
    return (f"{SOLID_HOT}: {' and '.join(hot)}; no substance is known to be solid above "
            f"{SOLID_T_MAX:,.0f} K at the pressures such a run models, and the plausibility "
            "check judges only a temperature's sign, so it cannot stand for these fields and the "
            "run is not accepted")


def _prescribable(solver: str | None, *, pair, checks: str):
    """(the solver's tables, its own pressure and velocity templates, the prescribed-flow table's
    entry) when `reader.prescribed_flow` is on and the solver's own loop skips its flow on a switch
    (`solvers.prescribed_flow`, generated, for the run's `pair`); None otherwise. Needs no case
    and no switch: which steps a run froze is read from its log (`frozen_phase_fraction`)."""
    from courant.verify import checks as _checks

    if not solver or not _checks.enabled(_checks.READER_PRESCRIBED_FLOW, checks):
        return None
    fields = solvers.solved_fields(solver, pair=pair)
    table = solvers.prescribed_flow(pair=pair)
    if fields is None or not table or fields.solver not in table:
        return None
    flow = tuple(t for t in fields.fields if t in PRESSURES or t in VELOCITIES)
    return fields, flow, table[fields.solver]


def _frozen_switch(solver: str | None, *, pair, case_dir: str | None, checks: str):
    """The case's frozen-flow switch, read for `prescribed_flow`: (the solver's tables, its own
    pressure and velocity templates, the words naming the switch and the line) when
    `_prescribable` and `system/fvSolution` writes the switch on in the dictionary the control
    reads; None otherwise (not written, the source's default, off; written as no switch word, or
    a file not read, off too)."""
    if not case_dir:
        return None
    known = _prescribable(solver, pair=pair, checks=checks)
    if known is None:
        return None
    fields, flow, (dictionary, keyword, cited) = known
    from courant.case._foam_reader import loop_switch

    written = loop_switch(case_dir, dictionary, keyword)
    if not (solvers.FROZEN_FLOW_READ[0] if written is None else written):
        return None
    return fields, flow, (f"{dictionary}/{keyword} is on, and {fields.solver} then skips its "
                          f"momentum and pressure solve ({cited})")


def frozen_phase_fraction(solver: str | None, *, pair, log_text: str | None,
                          checks: str = "next") -> PhaseFraction | None:
    """TRD VER-30 (the reviews of 70e0cadd and bfcff2bb, major 1): on a run whose flow is not
    shown prescribed (`prescribed_flow` None), the reading of the phase fraction lines of the
    steps its log shows frozen, for a solver of the prescribed-flow table (`_prescribable`):
    v2406 re-reads the switch at every outer loop (`pimpleControl::read`, pimpleControl.C:202),
    so `system/fvSolution` as it stands at the end does not show which steps were frozen, and is
    not asked. Each step that holds no residual of the solver's own pressure or velocity ran with
    the flow frozen (the solver's own loop skips both on the switch and on nothing else), and its
    phase fraction, that step's whole solve, is judged exactly as on a prescribed run (the law
    on a number not finite, the reading check on a line not read whole and on a Phase-1 extreme
    outside [0, 1] beyond round-off), whatever the switch reads at the end. A solver of the
    prescribed-flow table whose printed phase fraction its pair's table does not know
    (icoReactingMultiphaseInterFoam) owes the phase fraction of its frozen steps whole
    (`phase_fraction_missing`): the reading check never completes, so the run is never
    accepted, and the law, which asks only the lines the table names, rejects nothing on it.
    None when no step is frozen (every step solved the flow: the run is judged as any flowing
    run, unchanged), or the solver skips its flow on no switch. The caller asks it only when the
    flow is not prescribed (a prescribed run's every step is read by `phase_fraction`, as
    before)."""
    known = _prescribable(solver, pair=pair, checks=checks)
    if known is None:
        return None
    read = phase_fraction(log_text, flow=known[1])
    return replace(read, frozen=True) if read.steps else None


#: `check_reading`'s `prescribed` and `advected` when its caller has not read them.
_ASK = object()


def _solver_unread(solver: str, pair, checks: str) -> str:
    """Item (a)'s sentence for a solver no table read: v2406's words where `forks.v2406_words`
    keeps them (the switch off, or a v2406 run); under `text.version_read` on another run, the
    version whose solver table was read (`forks.cited`), or that the run's version's table was
    not read (TRD ADP-12)."""
    from courant import forks
    from courant.case import solvers
    from courant.verify import checks as _checks
    from courant.verify import sentences

    if forks.v2406_words(pair, on=_checks.enabled(_checks.TEXT_VERSION_READ, checks)):
        return (f"the solver: {solver} is not one of OpenFOAM v2406's solvers whose equations "
                "Courant reads")
    source = forks.answered_by(pair, solvers.solves(pair=pair))
    if source is not None:
        return sentences.VERSION_CITED["reading_unlisted"].format(solver=solver,
                                                                 version=forks.cited(source))
    return sentences.VERSION_CITED["reading_table_unread"].format(
        solver=solver, run=forks.run_label(pair), not_read=forks.cited(None))


def check_reading(*, solver: str | None, pair, events, config=None, log_text: str | None = None,
                  exit_code: int | None = None, case_dir: str | None = None, scope=None,
                  checks: str = "next", regions_unread=(), prescribed=_ASK,
                  advected=_ASK, solid_hot: str | None = None,
                  area_courant_computed: bool = False) -> Reading:
    """The gate's reading of a run, checked (module docstring). `solver` is the one the verdict
    names (the log's `Exec`, else the run's record); `pair` the (fork, version) pair the run was
    read as (`forks.pair_of`), or None, which the solver lookups take (APL-8); `events` the
    parsed log; `config` the case
    reader's `CaseConfig`; `exit_code` the one the verdict was decided with (None: the end is
    unknown); `case_dir` the case directory, for `momentumPredictor`; `scope` APL-9's
    `ResidualScope` when the caller has it; `regions_unread` the region files no reader read
    (`courant.verify.pipeline._regions_unread`), for (e); `prescribed` the verdict's answer of
    `prescribed_flow` (the pipeline asks it once and hands it here), asked of `events` when not
    given; `advected` on a prescribed flow, the verdict's `phase_fraction` of the log (the
    pipeline reads it once, for the law too), read here when not given or None; on a flow not
    prescribed, the verdict's `frozen_phase_fraction` (None: no frozen step), asked here when not
    given. The phase fraction tables are looked up by `pair`. `solid_hot`: the solid regions'
    temperature item, `solid_temperature`'s words (the pipeline asks it where the regions' fields
    were read), owed after (e); None owes nothing.
    `area_courant_computed`: the
    pipeline computed the area Courant number of a finite-area-only solver's run from the case
    (`fa.equations`; `pipeline._area_courant`), so item (d) does not owe its time step; it is not
    set on `events`, so the rest of (d) reads the run as with the switch off."""
    from courant.events.time_markers import no_time_markers
    from courant.verification.convergence import residual_names, residual_scope
    from courant.watcher.parser import REGION_SEPARATOR as _REGION

    phases = getattr(config, "phases", None)
    if scope is None:
        scope = residual_scope(events, solver, pair=pair, phases=phases, checks=checks)
    missing: list[str] = []
    # VER-46 (`reader.library_fields`): the fields the solver's own objects solve in a library
    # are its own here too, so its pressure, velocity and energy are owed from them.
    fields = solvers.solved_fields(solver, checks, pair=pair)
    own = _solved(fields, case_dir, config)
    # (a) the solver
    if fields is None and solvers.is_known(solver, "next", pair=pair):
        # OpenFOAM.org's foamRun and foamMultiRun: known to VER-21's table (they stop on endTime
        # and PIMPLE's residualControl, `solvers.stops_on`), their modules unread by APL-8's. No
        # table places a field, so the pressure is asked by OpenFOAM's own names.
        names = [n.split(_REGION, 1)[0] for n in residual_names(events)]
        if not set(names) & {"p", "p_rgh"}:
            missing.append("the pressure: no residual of p or p_rgh")
    elif fields is None and not solver:
        missing.append("the solver: no Exec line or application names it")
    elif fields is None:
        missing.append(_solver_unread(solver, pair, checks))
    else:
        # A multi-region case with no fluid region (`fluid (); solid (solid);`) solves no
        # pressure or velocity (`_solved`), so the log owes none (the re-judging of RRD RM-40's
        # kept tutorials, chtMultiRegionSimpleFoam/jouleHeatingSolid).
        open_by = ", ".join(fields.open_by)
        # (b) the flow fields a log must show. A prescribed flow (VER-30, `prescribed_flow`:
        # interIsoFoam under `PIMPLE/frozenFlow yes`) solves no pressure and no velocity, so
        # the log owes neither; its energy, where its set has one, is still owed. What it owes
        # instead is the one equation it solves, the advected phase fraction's lines at every
        # step, and a printed Phase-1 extreme outside [0, 1] beyond round-off, which no measured
        # rule judges (`phase_fraction_missing`; the reviews of 3498dc0f and its redos).
        if prescribed is _ASK:
            prescribed = prescribed_flow(solver, pair=pair, case_dir=case_dir, events=events,
                                         checks=checks)
        flowing = prescribed is None
        pressures = [t for t in own if t in PRESSURES]
        if not flowing:
            handed = None if advected is _ASK else advected
            missing.extend(phase_fraction_missing(fields.solver, log_text, pair=pair,
                                                  advected=handed))
            # VER-30 as amended 18 Dec 2026 (T-FROZEN-FLOW-MOTION): a prescribed flow is
            # accepted only when it moves something (`prescribed_motion`): every Courant
            # number read is 0, or none was read (item (d) need not owe one: an LTS run).
            still = prescribed_motion(fields.solver, events, log_text=log_text, advected=handed)
            missing.extend([still] if still is not None else [])
        elif pressures:
            if not _matches(scope.flow, pressures, phases):
                missing.append(f"the pressure: no residual of {' or '.join(pressures)}"
                               + _unplaced(scope))
        elif not fields.complete:
            missing.append(f"the pressure: {fields.solver} solves it in a library Courant does "
                           f"not read ({open_by})")
        elif not scope.flow:
            missing.append(f"a residual of {fields.solver}'s own fields")
        loop = control_dictionary(solver, pair=pair)
        # VER-43 (`reader.explicit_momentum`): a solver whose own sources update the velocity
        # under the switch without solving it (PDRFoam's UEqn.H:17) prints no velocity residual
        # whatever the switch reads, so none is owed; U stays in its fields (`own`), so its
        # Courant number is owed as before.
        if loop is not None and case_dir and flowing and not explicit_momentum(
                solver, pair=pair, checks=checks):
            from courant.case._foam_reader import momentum_predictor

            # False only when written off; not written, the source's default (on); not read as
            # a switch, on (asks more, never less).
            written = momentum_predictor(case_dir, loop)
            if (solvers.MOMENTUM_PREDICTOR_DEFAULT if written is None else written):
                velocities = [t for t in own if t in VELOCITIES]
                if velocities and not _matches(scope.flow, velocities, phases):
                    missing.append(f"the velocity: {loop}/momentumPredictor is on and no "
                                   "velocity component has a residual" + _unplaced(scope))
                elif not velocities and not fields.complete:
                    missing.append(f"the velocity: {fields.solver} solves it in a library "
                                   f"Courant does not read ({open_by})")
        if any(t.startswith("{energy}") for t in own):
            energies = [t for t in own if t in ENERGIES]
            if not _matches(scope.flow, energies, phases):
                missing.append(f"the energy: no residual of {' or '.join(energies)}"
                               + _unplaced(scope))
        if flowing:
            # A run not shown prescribed: the steps its log shows frozen (no residual of the
            # solver's pressure or velocity, whatever the switch reads at the end) owe their
            # phase fraction as a prescribed run's does (`frozen_phase_fraction`; the reviews of
            # 70e0cadd and bfcff2bb). None: no frozen step, or a solver that skips its flow on
            # no switch.
            frozen = (frozen_phase_fraction(solver, pair=pair, log_text=log_text, checks=checks)
                      if advected is _ASK else advected)
            if frozen is not None and frozen.steps:
                missing.extend(phase_fraction_missing(fields.solver, log_text, pair=pair,
                                                      advected=frozen))
    # (c) the time loop and its end
    base = fields.solver if fields is not None else None
    if base not in (solvers.no_time_loop(pair=pair) or ()) and (no_time_markers(events) or not any(
            e.kind is EventKind.RESIDUAL and getattr(e.payload, "iteration", None) is not None
            for e in events)):
        missing.append("the time loop: no time step was read")
    if exit_code is None:
        missing.append("the run's end: no exit code was given and the log does not end in End")
    # (d) the Courant number
    read = any(e.kind is EventKind.RESIDUAL and getattr(e.payload, "courant_max", None)
               is not None for e in events)
    owed_before = len(missing)
    if not read:
        from courant.verify import checks as _checks

        printed = (_COURANT_PRINTED_RM40 if _checks.enabled(_checks.READER_RM40_GAPS, checks)
                   else _COURANT_PRINTED)
        if any(e.kind is EventKind.RESIDUAL and getattr(e.payload, "courant_pre_step", None)
               is not None for e in events):
            # VER-30, part 2 (`log.central_courant`): the line was read; the one value read was
            # printed for a step whose `Time =` the log does not hold (the run stopped before
            # it), so no step taken has a Courant number.
            missing.append(PRE_STEP_ONLY)
        elif printed.search(log_text or ""):
            missing.append("the Courant number the solver printed")
        elif (config is not None and config.adjust_timestep
              and solvers.honours_adjust_time_step(solver, "next", pair=pair)
              and not config.marches_to_steady_state(checks)
              and _computes_courant(fields, own)):
            missing.append("the Courant number: the run adjusts its time step on it "
                           "(adjustTimeStep yes) and none was read")
    # The finite-area time step (TRD APL-17 as amended, `fa.equations`), last in (d): owed
    # wherever the area number was not computed, for a solver that prints no Courant number of
    # its own whatever line the log holds (`area_courant.prints_no_courant`: v2406's
    # surfactantFoam and sphereSurfactantFoam; a printed line is not theirs), and for one that
    # prints its own (liquidFilmFoam) where nothing above in (d) was read or owed.
    if not area_courant_computed and \
            _owes_area_time_step(solver, pair=pair, config=config, checks=checks) and \
            (_prints_no_courant(solver) or (not read and len(missing) == owed_before)):
        missing.append(AREA_TIME_STEP)
    # (e) the fields the run wrote under `<time>/<region>/` that no reader read (S, 25 Nov 2026:
    # such a run is not accepted on a reading that leaves its regions' fields out; reading them
    # is its own node, P-REGION-FIELDS).
    if regions_unread:
        from courant.verify.sentences import regions_unread_missing

        missing.append(regions_unread_missing(regions_unread))
    # VER-45 as amended 18 Dec 2026 (T-CHT-SOLID-T): a solid region whose written T no solid
    # holds, which the plausibility check that left item (e) judged only for its sign.
    if solid_hot:
        missing.append(solid_hot)
    return Reading(complete=not missing, missing=tuple(missing), unplaced=scope.unplaced,
                   apart=scope.apart)


#: TRD APL-17 as amended 18 Dec 2026 (`fa.equations`, behind next), item (d): a transient run of
#: a finite-area-only solver whose Courant number was neither read nor computed from the case
#: (`pipeline._area_courant`) has a time step no check judged.
AREA_TIME_STEP = ("the time step: a finite-area solver's area Courant number was neither printed "
                  "by the solver nor computed from the case, so the time step was not judged")


def _prints_no_courant(solver) -> bool:
    from courant.case.area_courant import prints_no_courant

    return prints_no_courant(solver)


def _owes_area_time_step(solver, *, pair, config, checks: str) -> bool:
    from courant.verify import checks as _checks

    if not _checks.enabled(_checks.FA_EQUATIONS, checks):
        return False
    from courant.case.area_courant import owes_area_time_step

    return owes_area_time_step(solver, pair=pair, config=config)


__all__ = ["AREA_TIME_STEP", "ENERGIES", "PRESSURES", "PRE_STEP_ONLY", "SOLID_T_MAX",
           "VELOCITIES", "Reading", "check_reading", "control_dictionary", "explicit_momentum",
           "solid_temperature"]
