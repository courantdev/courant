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
      no `fvSolution`) it is not asked;
    - the **energy**, where the solver's own set solves the thermo's energy (`{energy}`, the
      template for `thermo.he()`: h, e, ha or ea), as `{energy}`, `{energy}u` or `rhoE`. A case
      whose energy equation the solver can switch off is not told apart: such a run reads
      incomplete, never accepted on a reading that may be short.
    A field the tables do not place (None) never satisfies an item: where it is the only
    candidate the reading is incomplete (it is listed as such).
(c) **The time loop and its end were read**: a `Time =` line for a solver with a time loop
    (VER-5.15's `no_time_markers`), and an exit code or the solver's `End` (VER-3, VER-5.16's
    `run_exit_code`).
(d) **A Courant number the solver printed was read**: a line CourantNo.H, compressibleCourantNo.H
    or a region's form writes (`Courant Number mean: ... max: ...`), or centralCourantNo.H's
    `Mean and max Courant Numbers`, with no Courant number in any step the parser read. And a run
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
    answer, were not looked at.

Deterministic, read-only: it reads one entry of `system/fvSolution` and, for a multi-region
case, `constant/regionProperties` (which regions are solids), files the case reader already
read (noted in the manifest, VER-14), and only for a case directory. Asked of a provisional
accept, under `reading.check` (on by default from 0.8.0).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from courant.events import EventKind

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

#: The `fvSolution` dictionaries a v2406 solver's control reads `momentumPredictor` from.
SIMPLE, PIMPLE, PISO = "SIMPLE", "PIMPLE", "PISO"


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


def control_dictionary(solver: str | None) -> str | None:
    """The `fvSolution` dictionary whose `momentumPredictor` `solver`'s own sources ask
    (`solvers.V2406_MOMENTUM_PREDICTOR`, generated from the pinned image); None for a solver that
    never asks it, or one the tables do not read."""
    from courant.case import solvers

    fields = solvers.solved_fields(solver)
    return None if fields is None else solvers.V2406_MOMENTUM_PREDICTOR.get(fields.solver)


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


def check_reading(*, solver: str | None, events, config=None, log_text: str | None = None,
                  exit_code: int | None = None, case_dir: str | None = None, scope=None,
                  checks: str = "next", regions_unread=()) -> Reading:
    """The gate's reading of a run, checked (module docstring). `solver` is the one the verdict
    names (the log's `Exec`, else the run's record); `events` the parsed log; `config` the case
    reader's `CaseConfig`; `exit_code` the one the verdict was decided with (None: the end is
    unknown); `case_dir` the case directory, for `momentumPredictor`; `scope` APL-9's
    `ResidualScope` when the caller has it; `regions_unread` the region files no reader read
    (`courant.verify.pipeline._regions_unread`), for (e)."""
    from courant.case import solvers
    from courant.events.time_markers import no_time_markers
    from courant.verification.convergence import residual_names, residual_scope
    from courant.watcher.parser import REGION_SEPARATOR as _REGION

    phases = getattr(config, "phases", None)
    if scope is None:
        scope = residual_scope(events, solver, phases=phases)
    missing: list[str] = []
    fields = solvers.solved_fields(solver)
    own = _solved(fields, case_dir, config)
    # (a) the solver
    if fields is None and solvers.is_known(solver, "next"):
        # OpenFOAM.org's foamRun and foamMultiRun: known to VER-21's table (they stop on endTime
        # and PIMPLE's residualControl, `solvers.stops_on`), their modules unread by APL-8's. No
        # table places a field, so the pressure is asked by OpenFOAM's own names.
        names = [n.split(_REGION, 1)[0] for n in residual_names(events)]
        if not set(names) & {"p", "p_rgh"}:
            missing.append("the pressure: no residual of p or p_rgh")
    elif fields is None:
        missing.append(f"the solver: {solver} is not one of OpenFOAM v2406's solvers whose "
                       "equations Courant reads" if solver else
                       "the solver: no Exec line or application names it")
    else:
        # A multi-region case with no fluid region (`fluid (); solid (solid);`) solves no
        # pressure or velocity (`_solved`), so the log owes none (the re-judging of RRD RM-40's
        # kept tutorials, chtMultiRegionSimpleFoam/jouleHeatingSolid).
        open_by = ", ".join(fields.open_by)
        # (b) the flow fields a log must show
        pressures = [t for t in own if t in PRESSURES]
        if pressures:
            if not _matches(scope.flow, pressures, phases):
                missing.append(f"the pressure: no residual of {' or '.join(pressures)}"
                               + _unplaced(scope))
        elif not fields.complete:
            missing.append(f"the pressure: {fields.solver} solves it in a library Courant does "
                           f"not read ({open_by})")
        elif not scope.flow:
            missing.append(f"a residual of {fields.solver}'s own fields")
        loop = control_dictionary(solver)
        if loop is not None and case_dir:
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
    # (c) the time loop and its end
    base = fields.solver if fields is not None else None
    if base not in solvers.V2406_NO_TIME_LOOP and (no_time_markers(events) or not any(
            e.kind is EventKind.RESIDUAL and getattr(e.payload, "iteration", None) is not None
            for e in events)):
        missing.append("the time loop: no time step was read")
    if exit_code is None:
        missing.append("the run's end: no exit code was given and the log does not end in End")
    # (d) the Courant number
    read = any(e.kind is EventKind.RESIDUAL and getattr(e.payload, "courant_max", None)
               is not None for e in events)
    if not read:
        if _COURANT_PRINTED.search(log_text or ""):
            missing.append("the Courant number the solver printed")
        elif (config is not None and config.adjust_timestep
              and solvers.honours_adjust_time_step(solver, "next")
              and not config.marches_to_steady_state(checks)
              and _computes_courant(fields, own)):
            missing.append("the Courant number: the run adjusts its time step on it "
                           "(adjustTimeStep yes) and none was read")
    # (e) the fields the run wrote under `<time>/<region>/` that no reader read (S, 25 Nov 2026:
    # such a run is not accepted on a reading that leaves its regions' fields out; reading them
    # is its own node, P-REGION-FIELDS).
    if regions_unread:
        from courant.verify.sentences import regions_unread_missing

        missing.append(regions_unread_missing(regions_unread))
    return Reading(complete=not missing, missing=tuple(missing), unplaced=scope.unplaced,
                   apart=scope.apart)


__all__ = ["ENERGIES", "PRESSURES", "VELOCITIES", "Reading", "check_reading",
           "control_dictionary"]
