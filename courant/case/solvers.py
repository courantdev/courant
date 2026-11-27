"""What each OpenFOAM solver can actually do.

Domain knowledge, kept in one place because getting it wrong is invisible.
`adjustTimeStep` is the case in point: it is read from `controlDict` only by
solvers that include `setDeltaT.H`. Every other solver **silently ignores it** —
no warning, no error, no entry in the log.

That produced a real and embarrassing failure. Given a lid-driven cavity
diverging on the Courant number, Courant proposed "enable adaptive timestepping
capped at maxCo 0.8" to `icoFoam`, which is a fixed-timestep PISO solver. The
edit applied cleanly, `foamDictionary` confirmed the values were written, and the
solve crashed exactly as before. Measured in the container:

    adjustTimeStep yes; maxCo 0.8;  → icoFoam
    "deltaT = " lines in the log:   0        (the timestep never adapted)
    Courant Number max:             66.8, 113.8, …   (against maxCo 0.8)

Two costs. One of a three-attempt budget is spent on a fix that cannot work, and
any CFD engineer reading the report sees us tell icoFoam to do something icoFoam
does not do — which is the kind of error that ends an evaluation.

The lists below are read from OpenFOAM v2406's own sources rather than recalled:

    grep -rl setDeltaT.H $WM_PROJECT_DIR/applications/solvers --include='*.C'

58 solvers include it. Rather than carry all 58, the rule is expressed as the
family it actually tracks — the PIMPLE/multiphase/reacting transient solvers —
with the common fixed-timestep solvers named explicitly, because those are the
ones a wrong answer costs us.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: Solvers that read `adjustTimeStep`, verified against v2406 sources.
ADAPTIVE_TIMESTEP_SOLVERS = frozenset({
    "pimpleFoam", "rhoPimpleFoam", "rhoPimpleAdiabaticFoam", "SRFPimpleFoam",
    "buoyantPimpleFoam", "buoyantBoussinesqPimpleFoam",
    "interFoam", "interIsoFoam", "interMixingFoam", "interPhaseChangeFoam",
    "compressibleInterFoam", "multiphaseInterFoam", "multiphaseEulerFoam",
    "twoPhaseEulerFoam", "twoLiquidMixingFoam", "driftFluxFoam",
    "cavitatingFoam", "potentialFreeSurfaceFoam",
    "reactingFoam", "rhoReactingFoam", "rhoReactingBuoyantFoam",
    "sprayFoam", "engineFoam", "XiFoam", "XiEngineFoam", "fireFoam",
    "PDRFoam", "chemFoam", "DPMFoam", "MPPICInterFoam", "rhoCentralFoam",
    "chtMultiRegionFoam",
    # Overset. `over*DyMFoam` wrap a PIMPLE loop and read `adjustTimeStep` the
    # same way; an unknown solver name defaulted to "no adaptivity", which makes
    # the timestep fix propose the wrong repair on a family that does support it.
    "overPimpleDyMFoam", "overRhoPimpleDyMFoam", "overInterDyMFoam",
    "overBuoyantPimpleDyMFoam", "overPotentialFoam",
    # The OpenFOAM.org fork. v11 replaced the individual solver executables with
    # one `foamRun -solver <module>` binary, so an entire fork of the user base
    # arrives under a name that was in no capability set — and `foamRun` does
    # read `adjustTimeStep`, so the timestep repair was proposing a fixed step
    # to every .org user.
    #
    # Steadiness is NOT decided here for these: a `foamRun` case is steady or
    # transient according to its `ddtSchemes`, and `CaseConfig.is_steady` already
    # prefers the declared scheme over the solver name. That is the correct
    # precedence and it is why this only needed the adaptive half.
    "foamRun", "foamMultiRun",
})

#: Solvers that ignore it. Named explicitly because these are the ones the
#: taxonomy's timestep failures actually show up on, so a wrong answer here is
#: the expensive kind.
FIXED_TIMESTEP_SOLVERS = frozenset({
    "icoFoam", "pisoFoam", "simpleFoam", "potentialFoam", "sonicFoam",
    # Steady compressible. `rhoSimpleFoam` was in neither set, so `is_steady`
    # returned False for it and every steady-only check was silenced — the
    # relaxation finding among them, on the most common compressible steady
    # solver there is. Under-relaxation is the single failure mode a practising
    # CFD consultant named first when asked what breaks most often.
    "rhoSimpleFoam", "rhoPorousSimpleFoam",
    "buoyantSimpleFoam", "laplacianFoam", "scalarTransportFoam",
    "boundaryFoam", "SRFSimpleFoam", "adjointShapeOptimizationFoam",
    "porousSimpleFoam", "shallowWaterFoam", "electrostaticFoam",
})

#: Steady-state solvers. `deltaT` is a relaxation pseudo-step, and the Courant
#: number is not a stability criterion — so a CFL "fix" that shrinks deltaT is
#: not just useless here, it slows convergence.
STEADY_SOLVERS = frozenset({
    "simpleFoam", "potentialFoam", "buoyantSimpleFoam", "porousSimpleFoam",
    "rhoSimpleFoam", "rhoPorousSimpleFoam",
    "SRFSimpleFoam", "adjointShapeOptimizationFoam", "laplacianFoam",
})


# ------------------------------------------------------------------ v2406's own list (GATE-13)
#
# The sets above are v0.5.0's: a hand-picked subset, and an internal evaluation (20 Oct 2026)
# ran a solver in none of them, `buoyantBoussinesqSimpleFoam`, whose `SIMPLE/residualControl`
# VER-16 therefore could not read. The sets below complete them for ESI OpenFOAM v2406, read on
# 20 Oct 2026 from the pinned image's own sources (`courant.config.OPENFOAM_IMAGE`), not
# recalled. The facts are a generated file, `tests/fixtures/solvers/v2406.json`
# (`scripts/v2406_solvers.py`), and `tests/unit/test_solvers_v2406.py` holds every table below
# to it: every executable a `Make/files` under `applications/solvers` builds, and in its main
# `.C` file (or the one it `#include`s whole: MPPICFoam is DPMFoam.C, MPPICDyMFoam is
# DPMDyMFoam.C, reactingHeterogenousParcelFoam is reactingParcelFoam.C, simpleSprayFoam is
# simpleReactingParcelFoam.C) the control it builds and the time-step file it includes:
#
#   simpleControl + `simple.loop()`        the run ends when SIMPLE/residualControl is met
#   setDeltaT.H, setMultiRegionDeltaT.H    reads `adjustTimeStep` (each such file in v2406 does)
#   no fvm::ddt in its equations           steady by construction
#
# Solvers from `modules/` (OpenQBMM's pbeFoam and the like) are not in `applications/solvers` and
# are in no set. Every name ends in "Foam", so `_base` already resolved each one; what changes is
# what the tables say about it, and only under `--checks next` (`solvers.v2406`, TRD VER-21):
# under the default the sets above decide, as in v0.5.0.

#: Steady by construction and missing above. All but two loop on `simple.loop()`
#: (`V2406_SIMPLE_LOOP`): `chtMultiRegionSimpleFoam` reads each region's `SIMPLE` dictionary for
#: its correctors and has no `residualControl` at all, and `overPotentialFoam` has no time loop.
V2406_STEADY = frozenset({
    "buoyantBoussinesqSimpleFoam", "overSimpleFoam", "overRhoSimpleFoam",
    "simpleReactingParcelFoam", "simpleCoalParcelFoam", "simpleSprayFoam",
    "chtMultiRegionSimpleFoam", "overPotentialFoam",
})

#: The steady solvers whose run ends on `SIMPLE/residualControl` (`simpleControl::loop`), beyond
#: `STEADY_SOLVERS`. `residual_control_loop` reads them in either mode: it is consulted only by
#: the bar per field, which is itself behind `--checks next` (`residual.control`, VER-16).
V2406_SIMPLE_LOOP = frozenset({
    "buoyantBoussinesqSimpleFoam", "overSimpleFoam", "overRhoSimpleFoam",
    "simpleReactingParcelFoam", "simpleCoalParcelFoam", "simpleSprayFoam",
})

#: Transient solvers that loop on `simple.loop()` too, so their run also ends when
#: `SIMPLE/residualControl` is met (`residual_control_loop`). Each solves a time derivative.
V2406_TRANSIENT_SIMPLE_LOOP = frozenset({
    "scalarTransportFoam", "thermoFoam", "overLaplacianDyMFoam", "solidFoam",
})

#: In `STEADY_SOLVERS` with no `simple.loop()`: v2406's `potentialFoam.C` has no time loop (it
#: iterates `potentialFlow.correctNonOrthogonal()` once through), so no `residualControl` ends it.
V2406_NO_SIMPLE_LOOP = frozenset({"potentialFoam"})

#: In `STEADY_SOLVERS` and wrong there: v2406's `laplacianFoam.C` solves `fvm::ddt(T)` (its
#: tutorial, flange, marches in time with Euler). Not steady under `--checks next`.
V2406_NOT_STEADY = frozenset({"laplacianFoam"})

#: Read `adjustTimeStep` (their main file includes setDeltaT.H or setMultiRegionDeltaT.H) and are
#: missing from `ADAPTIVE_TIMESTEP_SOLVERS`.
V2406_ADAPTIVE = frozenset({
    "XiDyMFoam", "coldEngineFoam", "sonicDyMFoam", "liquidFilmFoam",
    "chtMultiRegionTwoPhaseEulerFoam", "solidFoam",
    "DPMDyMFoam", "MPPICFoam", "MPPICDyMFoam", "coalChemistryFoam", "kinematicParcelFoam",
    "reactingParcelFoam", "reactingHeterogenousParcelFoam", "sprayDyMFoam",
    "cavitatingDyMFoam", "compressibleInterDyMFoam", "compressibleInterFilmFoam",
    "compressibleInterIsoFoam", "overCompressibleInterDyMFoam",
    "compressibleMultiphaseInterFoam", "icoReactingMultiphaseInterFoam",
    "interCondensatingEvaporatingFoam", "interPhaseChangeDyMFoam",
    "overInterPhaseChangeDyMFoam", "potentialFreeSurfaceDyMFoam",
    "reactingMultiphaseEulerFoam", "reactingTwoPhaseEulerFoam",
})

#: In `ADAPTIVE_TIMESTEP_SOLVERS` and wrong there: v2406's `overPotentialFoam.C` builds a
#: `pisoControl` for its non-orthogonal correctors, has no time loop and includes no setDeltaT.H.
V2406_NOT_ADAPTIVE = frozenset({"overPotentialFoam"})

#: Ignore `adjustTimeStep` (no setDeltaT.H, no setMultiRegionDeltaT.H) and are missing from
#: `FIXED_TIMESTEP_SOLVERS`; named so `is_known` knows them.
V2406_FIXED = frozenset({
    "dnsFoam", "acousticFoam", "overLaplacianDyMFoam", "overPotentialFoam", "overRhoSimpleFoam",
    "sonicLiquidFoam", "dsmcFoam", "mdEquilibrationFoam", "mdFoam", "magneticFoam", "mhdFoam",
    "financialFoam", "sphereSurfactantFoam", "surfactantFoam", "buoyantBoussinesqSimpleFoam",
    "chtMultiRegionSimpleFoam", "thermoFoam", "adjointOptimisationFoam", "nonNewtonianIcoFoam",
    "overSimpleFoam", "icoUncoupledKinematicParcelFoam", "icoUncoupledKinematicParcelDyMFoam",
    "simpleReactingParcelFoam", "simpleCoalParcelFoam", "simpleSprayFoam",
    "uncoupledKinematicParcelFoam", "uncoupledKinematicParcelDyMFoam", "solidDisplacementFoam",
    "solidEquilibriumDisplacementFoam",
})


def _v2406(checks: str) -> bool:
    from courant.verify.checks import enabled

    return enabled("solvers.v2406", checks)


def _steady_set(checks: str) -> frozenset[str]:
    if _v2406(checks):
        return (STEADY_SOLVERS | V2406_STEADY) - V2406_NOT_STEADY
    return STEADY_SOLVERS


def _adaptive_set(checks: str) -> frozenset[str]:
    if _v2406(checks):
        return (ADAPTIVE_TIMESTEP_SOLVERS | V2406_ADAPTIVE) - V2406_NOT_ADAPTIVE
    return ADAPTIVE_TIMESTEP_SOLVERS


def _known_set(checks: str) -> frozenset[str]:
    known = ADAPTIVE_TIMESTEP_SOLVERS | FIXED_TIMESTEP_SOLVERS | STEADY_SOLVERS
    return known | V2406_STEADY | V2406_ADAPTIVE | V2406_FIXED if _v2406(checks) else known


#: Solvers whose volumetric face flux `phi` is divergence-free at every step, steady or
#: transient: each solves a pressure (or `p_rgh`) equation that is continuity for a fluid, or a
#: mixture of phases, of constant density (the Boussinesq solvers' density varies only in the
#: buoyancy term). On a fixed mesh the net flux through the boundary of such a run is zero to
#: the pressure solver's tolerance (TRD VER-18). Not here: a solver whose volumetric flux carries
#: an expansion (compressible phases: `compressibleInterFoam`; phase change: `cavitatingFoam`,
#: `interPhaseChangeFoam`; a dispersed phase's volume fraction: `DPMFoam`, the Euler-Euler
#: solvers), a free surface the mesh does not follow (`potentialFreeSurfaceFoam`), and every
#: solver that writes a mass flux, whose boundary balances only at a steady state. A listed
#: solver's flux is divergence-free only when the case adds no mass or volume itself: from
#: OpenFOAM.org 9 phase change is interFoam with the `VoFCavitation` fvModel, and `massSource`
#: and `volumeSource` add to continuity on any solver. The case's `fvModels` and `fvOptions`
#: decide that, not this table (`courant.verification._fluid_reader`, VER-18).
SOLENOIDAL_SOLVERS = frozenset({
    "icoFoam", "nonNewtonianIcoFoam", "pisoFoam", "pimpleFoam", "SRFPimpleFoam",
    "simpleFoam", "SRFSimpleFoam", "porousSimpleFoam", "adjointShapeOptimizationFoam",
    "buoyantBoussinesqSimpleFoam", "buoyantBoussinesqPimpleFoam",
    "interFoam", "interIsoFoam", "interMixingFoam", "multiphaseInterFoam",
})


def keeps_volume_flux_solenoidal(solver: str | None) -> bool:
    """Whether this solver's volumetric `phi` is divergence-free at every step (VER-18). An
    unknown solver gets False: a balance it need not keep is not judged."""
    return bool(solver) and _base(solver) in SOLENOIDAL_SOLVERS


#: The solvers whose run ends on a `PIMPLE/residualControl` met, OpenFOAM.org's `foamRun` and
#: `foamMultiRun` (v11 on): their PIMPLE `residualControl` holds one scalar per field and is the
#: run's convergence criterion, while the outer loop's is `outerCorrectorResidualControl`.
#: ESI's PIMPLE `residualControl` (a dictionary per field, `tolerance` and `relTol`) only ends
#: the outer-corrector loop inside a time step, so it is no run criterion.
PIMPLE_CONVERGENCE_SOLVERS = frozenset({"foamRun", "foamMultiRun"})


def is_multi_run(solver: str | None) -> bool:
    """Whether this is OpenFOAM.org's `foamMultiRun`, whose log names each line's region in a
    prefix (`courant.watcher.parser`, TRD VER-20)."""
    return bool(solver) and _base(solver) == "foamMultiRun"


#: The solvers that read a case as regions (`constant/regionProperties`) and build no default
#: region: v2406's chtMultiRegionFoam, chtMultiRegionSimpleFoam and
#: chtMultiRegionTwoPhaseEulerFoam (createMeshes.H), and OpenFOAM.org's foamMultiRun.
MULTI_REGION_SOLVERS = frozenset({"chtMultiRegionFoam", "chtMultiRegionSimpleFoam",
                                  "chtMultiRegionTwoPhaseEulerFoam", "foamMultiRun"})


def is_multi_region(solver: str | None) -> bool:
    """Whether `solver` reads its case as regions (`MULTI_REGION_SOLVERS`). The solver half of
    the one multi-region predicate, `courant.case._foam_reader.multi_region` (T-MULTI-REGION)."""
    return bool(solver) and _base(solver) in MULTI_REGION_SOLVERS


def residual_control_loop(solver: str | None) -> str | None:
    """Which `fvSolution` dictionary holds this solver's run-level `residualControl`.

    `"SIMPLE"` for the solvers that loop on `simple.loop()` (`simpleControl::criteriaSatisfied`
    ends the run), the transient ones among them; `"PIMPLE"` for OpenFOAM.org's `foamRun`
    family; None for everything else: a transient ESI solver's PIMPLE `residualControl` is a
    tolerance on the outer loop, potentialFoam has no time loop, and an unknown solver's is not
    known to be read at all. Read by the solver's algorithm, never by which dictionaries the
    file happens to contain: a `PIMPLE` block left in a simpleFoam case is never read, and a
    stale `SIMPLE` block in a foamRun case is not either. Asked only by VER-16's bar per field
    (behind `--checks next`, and only on a run that marches to a steady state), so it takes
    v2406's reading in either mode.
    """
    if not solver:
        return None
    base = _base(solver)
    if ((base in STEADY_SOLVERS and base not in V2406_NO_SIMPLE_LOOP)
            or base in V2406_SIMPLE_LOOP or base in V2406_TRANSIENT_SIMPLE_LOOP):
        return "SIMPLE"
    if base in PIMPLE_CONVERGENCE_SOLVERS:
        return "PIMPLE"
    return None


def honours_adjust_time_step(solver: str | None, checks: str = "default") -> bool:
    """Whether setting `adjustTimeStep` on this solver does anything.

    Unknown solvers get ``False``. That is the conservative direction: proposing
    a fix that silently does nothing wastes an attempt from a small budget and
    misinforms the report, whereas declining to propose it only means the loop
    reaches for the timestep reduction instead — which works on every solver.

    Under `--checks next` (`solvers.v2406`) the table is v2406's own list (`V2406_ADAPTIVE`,
    less `V2406_NOT_ADAPTIVE`); under the default, v0.5.0's.
    """
    if not solver:
        return False
    return _base(solver) in _adaptive_set(checks)


def is_steady(solver: str | None, checks: str = "default") -> bool:
    """Whether this solver is steady by construction (no time derivative in its equations).

    Under `--checks next` (`solvers.v2406`) with v2406's own steady solvers (`V2406_STEADY`);
    under the default, v0.5.0's `STEADY_SOLVERS`. A case's declared `ddtSchemes` comes first
    (`CaseConfig.is_steady`); this is the fallback when it was not read.
    """
    if not solver:
        return False
    return _base(solver) in _steady_set(checks)


#: Parallel launchers. A production OpenFOAM run is never invoked bare — it is
#: `mpirun -np 64 <solver> -parallel`, or the scheduler's equivalent.
_LAUNCHERS = frozenset({
    "mpirun", "mpiexec", "orterun", "srun", "aprun", "ibrun", "jsrun",
    "prun", "poe", "runjob", "lamexec", "oshrun", "mpirun.openmpi",
    "mpirun.mpich", "time", "nohup", "stdbuf",
})


def _base(solver: str) -> str:
    """The solver executable's name, with its decoration removed.

    Decoration means a path, a launcher, the launcher's flags, and the solver's
    own flags: `mpirun --allow-run-as-root -np 8 rhoSimpleFoam -parallel` is a
    `rhoSimpleFoam` run.

    THIS USED TO TAKE THE FIRST TOKEN, while its docstring claimed to strip the
    MPI wrapper. It returned `mpirun` for every parallel command, so on every
    parallel run — which is every industrial run — the solver was unrecognised:
    `is_steady` said False, silencing every steady-only check including
    relaxation, and `honours_adjust_time_step` said False, which makes the
    timestep repair propose a fixed step on a solver that supports adaptivity.

    A known solver name anywhere in the command wins outright, because it is
    exact and survives any flag spelling — `-hostfile hosts` would otherwise
    offer `hosts` as the executable. Only when nothing is recognised does this
    fall back to position: the first token that is not a launcher, not a flag,
    and not a flag's numeric value.
    """
    tokens = [tok.rsplit("/", 1)[-1] for tok in solver.strip().split()]
    if not tokens:
        return ""

    # Every table, v2406's included, in either mode: which token is the solver is a fact about
    # the command line, and each v2406 name ends in "Foam", which the rule below already takes.
    known = _known_set("next")
    for tok in tokens:
        if tok in known:
            return tok

    # Naming convention, for a solver we do not have in the table. Nearly every
    # OpenFOAM solver ends in "Foam", and this is what rescues a custom or
    # in-house solver from being mistaken for a launcher flag's value —
    # `-hostfile hosts myCustomFoam` would otherwise resolve to `hosts`.
    for tok in tokens:
        if tok.endswith("Foam") and tok not in _LAUNCHERS:
            return tok

    for tok in tokens:
        if tok in _LAUNCHERS or tok.startswith("-") or "=" in tok:
            continue  # a launcher, its flag, or `-x VAR=value`
        # `-np 4` — the count trailing a launcher flag, not an executable.
        try:
            float(tok)
        except ValueError:
            return tok
    return tokens[0]


def same_solver(a: str, b: str) -> bool:
    """Whether two commands run the same solver executable, decoration removed (`_base`)."""
    return _base(a) == _base(b)


def is_known(solver: str | None, checks: str = "default") -> bool:
    """Whether the capability table names this solver (after stripping any MPI wrapper); under
    `--checks next` (`solvers.v2406`), v2406's own list included."""
    if not solver:
        return False
    return _base(solver) in _known_set(checks)


# ------------------------------------------------------------------ APL-8: what each solver solves
#
# TRD APL-8: per v2406 solver, the fields its own equations solve and the criteria its source
# stops on, read from the pinned image's sources by the same scan as VER-21's tables above
# (`scripts/v2406_solvers.py`, `tests/fixtures/solvers/v2406.json`: each solver's `solves`,
# `outer_loop`, `stops_on`, `outer_stops_on`, and the `controls`, `turbulence_fields` and
# `families` sections). `tests/unit/test_solver_tables2.py` holds every table below to that file.
# Nothing here decides a verdict yet: APL-7 and APL-9 (T-READING-1) will ask it, behind
# `--checks next`.
#
# A field is named as a log prints it after `Solving for`, as a template: `{phase}`, `{specie}`
# and `{word}` are words the case decides (a phase in `transportProperties`, a specie in the
# thermophysical model, a film region's name), `{energy}` one of the energy names v2406's thermo
# gives `he` (`h`, `e`, `ha`, `ea`: specie/thermo/{sensible,absolute}{Enthalpy,InternalEnergy}),
# `{n}` a number, `[...]` optional. A region adds no suffix (the log names it in a header or a
# prefix, `courant.watcher.parser`). A vector or tensor field is printed per component, `Ux`
# (`FIELD_TYPES`, `COMPONENTS`).
#
# What static reading cannot give, and the tables say so rather than guess:
# - the turbulence model's fields (k, epsilon, omega, nuTilda...) are the selected model's, not
#   the solver's: `V2406_TURBULENT` names the solvers that correct a model and
#   `TURBULENCE_FIELDS` what v2406's models solve;
# - sixteen solvers solve some of their equations in a library the scan does not read
#   (`V2406_SOLVES_OPEN`: a phase system's `fluid.solve()`, multiphaseMixture's
#   `mixture.solve()`, the optimisationManager's `om.solvePrimalEquations()`, a cloud's
#   `.evolve()`): their set is a floor, not the whole;
# - which listed fields a given log shows depends on the case (`momentumPredictor`, `MULESCorr`:
#   interFoam solves `alpha.<phase>` with a matrix only under `MULESCorr yes`; an isoAdvection
#   solver never does), so the set is what a flow residual can be, not what every log must hold;
# - a field a function object solves (`scalarTransport`, `energyTransport`) is in no table here.
#
# So a name the tables do not place is not known (None), never "not the flow's": a miss in a
# reading must read as a reading incomplete (APL-7), not as a residual set aside (APL-9). False
# is said only of a name no solver's equations use (`UNAMBIGUOUS_FAMILIES`: mesh motion, the
# finite-area film's `<field>_<region>`, radiation, wall distance, pcorr). Pyrolysis and the
# surface film solve flow names (`rho`, `h`, `Uf`, `deltaf`) on a region model's own mesh
# (`REGION_FAMILIES`): they decide only when the case is known to have that region
# (`region_families=`). A function object's `T` on simpleFoam therefore reads None; APL-7 decides
# what None means.
#
# Stopping criteria, read in the image's `src` (`controls` in the generated file):
# `simpleControl::loop` (simpleControl.C) calls `runTime.writeAndEnd()` once `criteriaSatisfied()`
# holds, so `SIMPLE/residualControl` ends the run of every solver that loops on `simple.loop()`;
# `pimpleControl::loop` (pimpleControl.C) checks `PIMPLE/residualControl` (a `tolerance` and a
# `relTol` per field) only to end the outer-corrector loop of the time step (`return false`, never
# `writeAndEnd`), so it ends no run; `Time::run` (Time.C) ends every time loop at `endTime`; no
# file of v2406 reads `outerCorrectorResidualControl` (OpenFOAM.org's keyword).

#: Per v2406 solver, the fields its own equations solve (generated `solves.fields`).
V2406_SOLVES: dict[str, tuple[str, ...]] = {
    "DPMDyMFoam": ("U[.{phase}]", "p"),
    "DPMFoam": ("U[.{phase}]", "p"),
    "MPPICDyMFoam": ("U[.{phase}]", "p"),
    "MPPICFoam": ("U[.{phase}]", "p"),
    "MPPICInterFoam": ("U", "alpha.{phase}", "p_rgh"),
    "PDRFoam": ("U", "b", "ft", "p", "rho", "{energy}", "{energy}u"),
    "SRFPimpleFoam": ("Urel", "p"),
    "SRFSimpleFoam": ("Urel", "p"),
    "XiDyMFoam": ("Su", "U", "Xi", "b", "ft", "p", "{energy}", "{energy}u"),
    "XiEngineFoam": ("Su", "U", "Xi", "b", "ft", "p", "{energy}", "{energy}u"),
    "XiFoam": ("Su", "U", "Xi", "b", "ft", "p", "{energy}", "{energy}u"),
    "acousticFoam": ("pa",),
    "adjointOptimisationFoam": (),
    "adjointShapeOptimizationFoam": ("U", "Ua", "p", "pa"),
    "boundaryFoam": ("U",),
    "buoyantBoussinesqPimpleFoam": ("T", "U", "p_rgh"),
    "buoyantBoussinesqSimpleFoam": ("T", "U", "p_rgh"),
    "buoyantPimpleFoam": ("U", "p_rgh", "{energy}"),
    "buoyantSimpleFoam": ("U", "p_rgh", "{energy}"),
    "cavitatingDyMFoam": ("U", "p", "rho"),
    "cavitatingFoam": ("U", "p", "rho"),
    "chemFoam": ("{specie}",),
    "chtMultiRegionFoam": ("U", "p_rgh", "{energy}", "{specie}"),
    "chtMultiRegionSimpleFoam": ("U", "p_rgh", "{energy}"),
    "chtMultiRegionTwoPhaseEulerFoam": ("p_rgh", "{energy}"),
    "coalChemistryFoam": ("U", "p", "rho", "{energy}", "{specie}"),
    "coldEngineFoam": ("U", "p", "{energy}"),
    "compressibleInterDyMFoam": ("T", "U", "alpha.{phase}", "p_rgh"),
    "compressibleInterFilmFoam": ("T", "U", "alpha.{phase}", "p_rgh"),
    "compressibleInterFoam": ("T", "U", "alpha.{phase}", "p_rgh"),
    "compressibleInterIsoFoam": ("T", "U", "p_rgh"),
    "compressibleMultiphaseInterFoam": ("T", "U", "p_rgh", "rho"),
    "dnsFoam": ("U", "p"),
    "driftFluxFoam": ("U", "alpha.{phase}", "p_rgh"),
    "dsmcFoam": (),
    "electrostaticFoam": ("phi", "rho"),
    "engineFoam": ("U", "p", "rho", "{energy}", "{specie}"),
    "financialFoam": ("V",),
    "fireFoam": ("U", "p_rgh", "ph_rgh", "rho", "{energy}", "{specie}"),
    "icoFoam": ("U", "p"),
    "icoReactingMultiphaseInterFoam": ("T", "U", "p_rgh"),
    "icoUncoupledKinematicParcelDyMFoam": (),
    "icoUncoupledKinematicParcelFoam": (),
    "interCondensatingEvaporatingFoam": ("T", "U", "alpha.{phase}", "p_rgh"),
    "interFoam": ("U", "alpha.{phase}", "p_rgh"),
    "interIsoFoam": ("U", "p_rgh"),
    "interMixingFoam": ("U", "alpha.{phase}", "p_rgh"),
    "interPhaseChangeDyMFoam": ("U", "alpha.{phase}", "p_rgh"),
    "interPhaseChangeFoam": ("U", "alpha.{phase}", "p_rgh"),
    "kinematicParcelFoam": ("U", "p"),
    "laplacianFoam": ("T",),
    "liquidFilmFoam": ("Us", "h"),
    "magneticFoam": ("psi",),
    "mdEquilibrationFoam": (),
    "mdFoam": (),
    "mhdFoam": ("B", "U", "p", "pB"),
    "multiphaseEulerFoam": ("U.{phase}", "p_rgh"),
    "multiphaseInterFoam": ("U", "p_rgh"),
    "nonNewtonianIcoFoam": ("U", "p"),
    "overBuoyantPimpleDyMFoam": ("U", "p_rgh", "{energy}"),
    "overCompressibleInterDyMFoam": ("T", "U", "alpha.{phase}", "p_rgh"),
    "overInterDyMFoam": ("U", "alpha.{phase}", "p_rgh"),
    "overInterPhaseChangeDyMFoam": ("U", "alpha.{phase}", "p_rgh"),
    "overLaplacianDyMFoam": ("T",),
    "overPimpleDyMFoam": ("U", "p"),
    "overPotentialFoam": ("Phi", "p"),
    "overRhoPimpleDyMFoam": ("U", "p", "{energy}"),
    "overRhoSimpleFoam": ("U", "p", "{energy}"),
    "overSimpleFoam": ("U", "p"),
    "pimpleFoam": ("U", "p"),
    "pisoFoam": ("U", "p"),
    "porousSimpleFoam": ("U", "p"),
    "potentialFoam": ("Phi", "p"),
    "potentialFreeSurfaceDyMFoam": ("U", "p_gh"),
    "potentialFreeSurfaceFoam": ("U", "p_gh"),
    "reactingFoam": ("U", "p", "{energy}", "{specie}"),
    "reactingHeterogenousParcelFoam": ("U", "p_rgh", "rho", "{energy}", "{specie}"),
    "reactingMultiphaseEulerFoam": ("p_rgh",),
    "reactingParcelFoam": ("U", "p_rgh", "rho", "{energy}", "{specie}"),
    "reactingTwoPhaseEulerFoam": ("p_rgh",),
    "rhoCentralFoam": ("U", "rho", "rhoE", "rhoU", "{energy}"),
    "rhoPimpleAdiabaticFoam": ("U", "p"),
    "rhoPimpleFoam": ("U", "p", "{energy}"),
    "rhoPorousSimpleFoam": ("U", "p", "{energy}"),
    "rhoReactingBuoyantFoam": ("U", "p_rgh", "{energy}", "{specie}"),
    "rhoReactingFoam": ("U", "p", "{energy}", "{specie}"),
    "rhoSimpleFoam": ("U", "p", "{energy}"),
    "scalarTransportFoam": ("T",),
    "shallowWaterFoam": ("h", "hU"),
    "simpleCoalParcelFoam": ("U", "p", "{energy}", "{specie}"),
    "simpleFoam": ("U", "p"),
    "simpleReactingParcelFoam": ("U", "p", "{energy}", "{specie}"),
    "simpleSprayFoam": ("U", "p", "{energy}", "{specie}"),
    "solidDisplacementFoam": ("D", "T"),
    "solidEquilibriumDisplacementFoam": ("Dcorr",),
    "solidFoam": ("{energy}",),
    "sonicDyMFoam": ("U", "p", "{energy}"),
    "sonicFoam": ("U", "p", "{energy}"),
    "sonicLiquidFoam": ("U", "p", "rho"),
    "sphereSurfactantFoam": ("Cs",),
    "sprayDyMFoam": ("U", "p", "rho", "{energy}", "{specie}"),
    "sprayFoam": ("U", "p", "rho", "{energy}", "{specie}"),
    "surfactantFoam": ("Cs",),
    "thermoFoam": ("{energy}",),
    "twoLiquidMixingFoam": ("U", "alpha.{phase}", "p_rgh"),
    "twoPhaseEulerFoam": ("U.{phase}", "p_rgh", "{energy}[.{phase}]"),
    "uncoupledKinematicParcelDyMFoam": (),
    "uncoupledKinematicParcelFoam": (),
}

#: The solvers whose set is open, by the calls that open it (generated `solves.library`): a
#: library solves some of their equations (`fluid.solve()`, `mixture.solve()`,
#: `om.solvePrimalEquations()`), or, with no field of their own, they advance a library's cloud
#: (`.evolve()`). A residual not in their set may still be theirs.
V2406_SOLVES_OPEN: dict[str, tuple[str, ...]] = {
    "adjointOptimisationFoam": ("om.solveAdjointEquations()", "om.solvePrimalEquations()"),
    "chtMultiRegionTwoPhaseEulerFoam": ("fluid.solve()",),
    "compressibleMultiphaseInterFoam": ("mixture.solve()",),
    "dsmcFoam": ("dsmc.evolve()",),
    "icoReactingMultiphaseInterFoam": ("fluid.solve()", "phase.solveYi()"),
    "icoUncoupledKinematicParcelDyMFoam": ("kinematicCloud.evolve()",),
    "icoUncoupledKinematicParcelFoam": ("kinematicCloud.evolve()",),
    "mdEquilibrationFoam": ("molecules.evolve()",),
    "mdFoam": ("molecules.evolve()",),
    "multiphaseEulerFoam": ("fluid.solve()",),
    "multiphaseInterFoam": ("mixture.solve()",),
    "reactingMultiphaseEulerFoam": ("fluid.solve()",),
    "reactingTwoPhaseEulerFoam": ("fluid.solve()",),
    "twoPhaseEulerFoam": ("fluid.solve()",),
    "uncoupledKinematicParcelDyMFoam": ("kinematicCloud.evolve()",),
    "uncoupledKinematicParcelFoam": ("kinematicCloud.evolve()",),
}

#: The solvers that correct a turbulence model (generated `solves.turbulence`): the
#: model's fields are theirs too, whichever model the case selects.
V2406_TURBULENT = frozenset({
    "DPMDyMFoam", "DPMFoam", "MPPICDyMFoam", "MPPICFoam", "MPPICInterFoam", "PDRFoam",
    "SRFPimpleFoam", "SRFSimpleFoam", "XiDyMFoam", "XiEngineFoam", "XiFoam",
    "adjointShapeOptimizationFoam", "boundaryFoam", "buoyantBoussinesqPimpleFoam",
    "buoyantBoussinesqSimpleFoam", "buoyantPimpleFoam", "buoyantSimpleFoam", "cavitatingDyMFoam",
    "cavitatingFoam", "chtMultiRegionFoam", "chtMultiRegionSimpleFoam",
    "chtMultiRegionTwoPhaseEulerFoam", "coalChemistryFoam", "coldEngineFoam",
    "compressibleInterDyMFoam", "compressibleInterFilmFoam", "compressibleInterFoam",
    "compressibleInterIsoFoam", "compressibleMultiphaseInterFoam", "driftFluxFoam", "engineFoam",
    "fireFoam", "icoReactingMultiphaseInterFoam", "interCondensatingEvaporatingFoam", "interFoam",
    "interIsoFoam", "interMixingFoam", "interPhaseChangeDyMFoam", "interPhaseChangeFoam",
    "kinematicParcelFoam", "multiphaseEulerFoam", "multiphaseInterFoam",
    "overBuoyantPimpleDyMFoam", "overCompressibleInterDyMFoam", "overInterDyMFoam",
    "overInterPhaseChangeDyMFoam", "overPimpleDyMFoam", "overRhoPimpleDyMFoam",
    "overRhoSimpleFoam", "overSimpleFoam", "pimpleFoam", "pisoFoam", "porousSimpleFoam",
    "potentialFreeSurfaceDyMFoam", "potentialFreeSurfaceFoam", "reactingFoam",
    "reactingHeterogenousParcelFoam", "reactingMultiphaseEulerFoam", "reactingParcelFoam",
    "reactingTwoPhaseEulerFoam", "rhoCentralFoam", "rhoPimpleAdiabaticFoam", "rhoPimpleFoam",
    "rhoPorousSimpleFoam", "rhoReactingBuoyantFoam", "rhoReactingFoam", "rhoSimpleFoam",
    "simpleCoalParcelFoam", "simpleFoam", "simpleReactingParcelFoam", "simpleSprayFoam",
    "sonicDyMFoam", "sonicFoam", "sprayDyMFoam", "sprayFoam", "twoLiquidMixingFoam",
    "twoPhaseEulerFoam",
})

#: What v2406's turbulence models solve (`src/TurbulenceModels`; generated
#: `turbulence_fields`). A model built for a phase adds `.<phase>`.
TURBULENCE_FIELDS: tuple[str, ...] = (
    "R[.{phase}]", "ReThetat[.{phase}]", "epsilon", "epsilon[.{phase}]", "epsilonm", "f[.{phase}]",
    "flm[.{phase}]", "fmm[.{phase}]", "gammaInt[.{phase}]", "k", "k[.{phase}]", "kl[.{phase}]",
    "km", "kt[.{phase}]", "nuTilda", "omega[.{phase}]", "phit[.{phase}]", "q[.{phase}]",
    "sigma[.{phase}]", "zeta[.{phase}]",
)

#: Solves a log can report that are no solver's flow, by family (generated `families`):
#: mesh motion (src/fvMotionSolver: cellDisplacement, cellMotionU), the finite-area
#: film and shells (src/regionFaModels: hf_<region>, Uf_<region>), the surface film
#: (src/regionModels/surfaceFilmModels), pyrolysis (src/regionModels/pyrolysisModels),
#: radiation (src/thermophysicalModels/radiation: fvDOM's ILambda_<ray>_<band>, P1's
#: G), wall distance (Poisson's yPsi) and pcorr (src/.../CorrectPhi/CorrectPhi.C, and
#: the over* solvers' own correctPhi.H).
NON_FLOW_FAMILIES: dict[str, tuple[str, ...]] = {
    "finiteAreaFilm": ("Ts_{word}", "Uf_{word}", "hf_{word}", "ws_{word}"),
    "motion": ("cellDisplacement", "cellDisplacement{word}", "cellMotionU", "cellMotionU{word}"),
    "pcorr": ("pcorr",),
    "pyrolysis": ("rho", "{energy}[.{phase}]", "{specie}"),
    "radiation": ("G", "ILambda_{n}_{n}"),
    "surfaceFilm": ("Uf", "deltaf", "hf", "{word}*{word}"),
    "wallDistance": ("yPsi",),
}

#: The templates of the tables above that are not scalar fields, and their type.
FIELD_TYPES: dict[str, str] = {
    "B": "vector",
    "D": "vector",
    "Dcorr": "vector",
    "R[.{phase}]": "symmTensor",
    "U": "vector",
    "U.{phase}": "vector",
    "U[.{phase}]": "vector",
    "Ua": "vector",
    "Uf": "vector",
    "Uf_{word}": "vector",
    "Urel": "vector",
    "Us": "vector",
    "cellDisplacement": "vector",
    "cellMotionU": "vector",
    "hU": "vector",
    "rhoU": "vector",
    "sigma[.{phase}]": "symmTensor",
}

#: v2406 solvers whose main loop ends on a library object's own condition, which is not read
#: (generated `stops_on` null, `loop_unread`): adjointOptimisationFoam's `!om.end()`.
V2406_LOOP_UNREAD = frozenset({"adjointOptimisationFoam"})

#: v2406 solvers with no time loop (generated `time_loop` null): no criterion ends them, but for
#: those in `V2406_LOOP_UNREAD`, whose end is not known.
V2406_NO_TIME_LOOP = frozenset({
    "adjointOptimisationFoam", "magneticFoam", "overPotentialFoam", "potentialFoam",
})

#: v2406 solvers that loop on `pimple.loop()` (generated `outer_loop`): their
#: `PIMPLE/residualControl` ends a time step's outer correctors, not the run.
V2406_PIMPLE_OUTER = frozenset({
    "DPMDyMFoam", "DPMFoam", "MPPICDyMFoam", "MPPICFoam", "MPPICInterFoam", "PDRFoam",
    "SRFPimpleFoam", "XiDyMFoam", "XiEngineFoam", "XiFoam", "buoyantBoussinesqPimpleFoam",
    "buoyantPimpleFoam", "cavitatingDyMFoam", "cavitatingFoam", "coalChemistryFoam",
    "coldEngineFoam", "compressibleInterDyMFoam", "compressibleInterFilmFoam",
    "compressibleInterFoam", "compressibleInterIsoFoam", "compressibleMultiphaseInterFoam",
    "driftFluxFoam", "engineFoam", "fireFoam", "icoReactingMultiphaseInterFoam",
    "interCondensatingEvaporatingFoam", "interFoam", "interIsoFoam", "interMixingFoam",
    "interPhaseChangeDyMFoam", "interPhaseChangeFoam", "kinematicParcelFoam",
    "multiphaseEulerFoam", "multiphaseInterFoam", "overBuoyantPimpleDyMFoam",
    "overCompressibleInterDyMFoam", "overInterDyMFoam", "overInterPhaseChangeDyMFoam",
    "overPimpleDyMFoam", "overRhoPimpleDyMFoam", "pimpleFoam", "potentialFreeSurfaceDyMFoam",
    "potentialFreeSurfaceFoam", "reactingFoam", "reactingHeterogenousParcelFoam",
    "reactingMultiphaseEulerFoam", "reactingParcelFoam", "reactingTwoPhaseEulerFoam",
    "rhoPimpleAdiabaticFoam", "rhoPimpleFoam", "rhoReactingBuoyantFoam", "rhoReactingFoam",
    "shallowWaterFoam", "solidFoam", "sonicDyMFoam", "sonicFoam", "sonicLiquidFoam",
    "sprayDyMFoam", "sprayFoam", "twoLiquidMixingFoam", "twoPhaseEulerFoam",
})

#: The v2406 solvers whose sources live under `applications/solvers/lagrangian` (generated
#: `dir`): each advances a Lagrangian cloud, whose parcels may exchange mass, momentum and heat
#: with the flow inside the solver (the steady parcel solvers add evaporated mass to continuity),
#: which no boundary carries. Read by TRD APL-3's conditions of the balances (T-APPLIES-1).
V2406_LAGRANGIAN = frozenset({
    "DPMDyMFoam", "DPMFoam", "MPPICDyMFoam", "MPPICFoam", "coalChemistryFoam", "engineFoam",
    "icoUncoupledKinematicParcelDyMFoam", "icoUncoupledKinematicParcelFoam",
    "kinematicParcelFoam", "reactingHeterogenousParcelFoam", "reactingParcelFoam",
    "simpleCoalParcelFoam", "simpleReactingParcelFoam", "simpleSprayFoam", "sprayDyMFoam",
    "sprayFoam", "uncoupledKinematicParcelDyMFoam", "uncoupledKinematicParcelFoam",
})
#: The v2406 solvers whose sources live under `applications/solvers/combustion` (generated `dir`):
#: a reaction's heat release enters their energy equation inside the solver, which no wall
#: carries (TRD APL-3, `conservation.energy`'s condition).
V2406_COMBUSTION = frozenset({
    "PDRFoam", "XiDyMFoam", "XiEngineFoam", "XiFoam", "chemFoam", "coldEngineFoam", "fireFoam",
    "reactingFoam", "rhoReactingBuoyantFoam", "rhoReactingFoam",
})


def advances_a_cloud(solver: str | None) -> bool | None:
    """Whether `solver` advances a Lagrangian cloud (`V2406_LAGRANGIAN`); None for a solver v2406
    does not build, whose sources were not read."""
    if not solver or _base(solver) not in V2406_SOLVES:
        return None
    return _base(solver) in V2406_LAGRANGIAN


def releases_reaction_heat(solver: str | None) -> bool | None:
    """Whether `solver` is a combustion solver (`V2406_COMBUSTION`); None for a solver v2406 does
    not build."""
    if not solver or _base(solver) not in V2406_SOLVES:
        return None
    return _base(solver) in V2406_COMBUSTION

#: v2406 solvers whose own sources ask `<control>.momentumPredictor()`, which guards their
#: momentum solve (`if (pimple.momentumPredictor()) { solve(UEqn == ...); }`), and the
#: `fvSolution` dictionary that control reads (generated `momentum_predictor`; the dictionaries
#: are each control's constructor default, pisoControl.H "PISO", pimpleControl.H "PIMPLE",
#: simpleControl.H "SIMPLE"). A solver not here never asks it (rhoCentralFoam, the Euler-Euler
#: solvers): whether it solves a velocity is not decided by the entry. APL-7 asks it.
V2406_MOMENTUM_PREDICTOR: dict[str, str] = {
    "DPMDyMFoam": "PIMPLE", "DPMFoam": "PIMPLE", "MPPICDyMFoam": "PIMPLE", "MPPICFoam":
    "PIMPLE", "MPPICInterFoam": "PIMPLE", "PDRFoam": "PIMPLE", "SRFSimpleFoam": "SIMPLE",
    "XiDyMFoam": "PIMPLE", "XiEngineFoam": "PIMPLE", "XiFoam": "PIMPLE",
    "buoyantBoussinesqPimpleFoam": "PIMPLE", "buoyantBoussinesqSimpleFoam": "SIMPLE",
    "buoyantPimpleFoam": "PIMPLE", "buoyantSimpleFoam": "SIMPLE", "cavitatingDyMFoam": "PIMPLE",
    "cavitatingFoam": "PIMPLE", "coalChemistryFoam": "PIMPLE", "coldEngineFoam": "PIMPLE",
    "compressibleInterDyMFoam": "PIMPLE", "compressibleInterFilmFoam": "PIMPLE",
    "compressibleInterFoam": "PIMPLE", "compressibleInterIsoFoam": "PIMPLE",
    "compressibleMultiphaseInterFoam": "PIMPLE", "driftFluxFoam": "PIMPLE", "engineFoam":
    "PIMPLE", "fireFoam": "PIMPLE", "icoFoam": "PISO", "icoReactingMultiphaseInterFoam":
    "PIMPLE", "interCondensatingEvaporatingFoam": "PIMPLE", "interFoam": "PIMPLE",
    "interIsoFoam": "PIMPLE", "interMixingFoam": "PIMPLE", "interPhaseChangeDyMFoam": "PIMPLE",
    "interPhaseChangeFoam": "PIMPLE", "kinematicParcelFoam": "PIMPLE", "mhdFoam": "PISO",
    "multiphaseInterFoam": "PIMPLE", "nonNewtonianIcoFoam": "PISO", "overBuoyantPimpleDyMFoam":
    "PIMPLE", "overCompressibleInterDyMFoam": "PIMPLE", "overInterDyMFoam": "PIMPLE",
    "overInterPhaseChangeDyMFoam": "PIMPLE", "overPimpleDyMFoam": "PIMPLE",
    "overRhoPimpleDyMFoam": "PIMPLE", "overRhoSimpleFoam": "SIMPLE", "overSimpleFoam": "SIMPLE",
    "pimpleFoam": "PIMPLE", "pisoFoam": "PISO", "potentialFreeSurfaceDyMFoam": "PIMPLE",
    "potentialFreeSurfaceFoam": "PIMPLE", "reactingFoam": "PIMPLE",
    "reactingHeterogenousParcelFoam": "PIMPLE", "reactingParcelFoam": "PIMPLE",
    "rhoPimpleAdiabaticFoam": "PIMPLE", "rhoPimpleFoam": "PIMPLE", "rhoReactingBuoyantFoam":
    "PIMPLE", "rhoReactingFoam": "PIMPLE", "shallowWaterFoam": "PIMPLE", "simpleFoam": "SIMPLE",
    "sonicDyMFoam": "PIMPLE", "sonicFoam": "PIMPLE", "sprayDyMFoam": "PIMPLE", "sprayFoam":
    "PIMPLE", "twoLiquidMixingFoam": "PIMPLE"
}
#: The default `solutionControl::read` reads `momentumPredictor` with when the dictionary does not
#: write it (solutionControl.C: `solutionDict.getOrDefault("momentumPredictor", true)`;
#: generated `controls.solutionControl.momentumPredictor_default`).
MOMENTUM_PREDICTOR_DEFAULT = True

#: TRD APL-13 (T-BASELINE-1): what an unwritten value is when the solver reads it, from v2406's
#: own sources (generated `defaults.values`, `scripts/v2406_solvers.py`): {value: (its default,
#: the file and line that read it)}. `REQUIRED`: read with `get`/`readEntry`, no default (the
#: solver stops without it); `UNBOUNDED`: a default that is a name, never a number (`GREAT`),
#: which bounds nothing. `PISO` reads its correctors in `pimpleControl::read` (`pisoControl::read`
#: returns it); every loop's `nNonOrthogonalCorrectors` and `momentumPredictor` are
#: `solutionControl::read`'s (`loop.`); `solver.` is a linear solver's own dictionary, `alpha.` a
#: VoF solver's phase-fraction dictionary.
REQUIRED, UNBOUNDED = "required", "unbounded"
_SC = "src/finiteVolume/cfdTools/general/solutionControl/"
_INC = "src/finiteVolume/cfdTools/general/include/"
_LDU = "src/OpenFOAM/matrices/lduMatrix/lduMatrix/lduMatrixSolver.C:"
V2406_DEFAULTS: dict[str, tuple[object, str]] = {
    "PIMPLE.nCorrectors": (1, _SC + "pimpleControl/pimpleControl.C:49"),
    "PIMPLE.nOuterCorrectors": (1, _SC + "pimpleControl/pimpleControl.C:48"),
    "PISO.nCorrectors": (1, _SC + "pimpleControl/pimpleControl.C:49"),
    "alpha.MULESCorr": (False, _INC + "alphaControls.H:7"),
    "alpha.cAlpha": (REQUIRED, "src/transportModels/interfaceProperties/interfaceProperties.C:186"),
    "alpha.nAlphaCorr": (REQUIRED, _INC + "alphaControls.H:3"),
    "alpha.nAlphaSubCycles": (REQUIRED, _INC + "alphaControls.H:5"),
    "alpha.nLimiterIter": (3, "src/finiteVolume/fvMatrices/solvers/MULES/MULESTemplates.C:217"),
    "controlDict.adjustTimeStep": (False, _INC + "readTimeControls.H:36"),
    "controlDict.maxAlphaCo": (REQUIRED, "applications/solvers/multiphase/VoF/alphaCourantNo.H:36"),
    "controlDict.maxCo": (1, _INC + "readTimeControls.H:39"),
    "controlDict.maxDeltaT": (UNBOUNDED, _INC + "readTimeControls.H:42"),
    "loop.momentumPredictor": (True, _SC + "solutionControl/solutionControl.C:49"),
    "loop.nNonOrthogonalCorrectors": (0, _SC + "solutionControl/solutionControl.C:47"),
    "solver.maxIter": (1000, _LDU + "205"),
    "solver.minIter": (0, _LDU + "204"),
    "solver.relTol": (0, _LDU + "207"),
    "solver.tolerance": (1e-06, _LDU + "206"),
}
#: The v2406 solvers that read the general `alphaControls.H` (generated `defaults.alpha_controls`;
#: the others read their own copy, whose defaults are not in `V2406_DEFAULTS`).
V2406_ALPHA_CONTROLS_GENERAL = frozenset({
    "MPPICInterFoam", "compressibleInterDyMFoam", "compressibleInterFilmFoam",
    "compressibleInterFoam", "interFoam", "overCompressibleInterDyMFoam", "overInterDyMFoam",
})
#: The v2406 solvers whose sources read `maxAlphaCo` (`alphaCourantNo.H`; generated
#: `defaults.max_alpha_co`).
V2406_MAX_ALPHA_CO = frozenset({
    "MPPICInterFoam", "compressibleInterDyMFoam", "compressibleInterFilmFoam",
    "compressibleInterFoam", "compressibleInterIsoFoam", "compressibleMultiphaseInterFoam",
    "icoReactingMultiphaseInterFoam", "interCondensatingEvaporatingFoam", "interFoam",
    "interMixingFoam", "multiphaseInterFoam", "overCompressibleInterDyMFoam", "overInterDyMFoam",
    "twoLiquidMixingFoam",
})
#: OpenFOAM's `Switch` words and what each switches (Switch.C: its `names`, and the
#: one-character forms `Switch::parse` reads; case-sensitive; generated `defaults.switch`).
SWITCH_WORDS: dict[str, bool] = {
    "0": False, "1": True, "any": True, "f": False, "false": False, "n": False, "no": False,
    "none": False, "off": False, "on": True, "t": True, "true": True, "y": True, "yes": True,
}
#: The interpolation schemes whose constructor from a face flux and a stream reads nothing from
#: the stream (generated `defaults.stream_ignoring_schemes`, e.g. upwind.H:101): in a convection
#: term (`Gauss <scheme>`, given the term's flux) a trailing word after them is never read.
STREAM_IGNORING_SCHEMES = frozenset({
    "cubic", "downwind", "linear", "midPoint", "pointLinear", "reverseLinear", "upwind",
})
#: Where v2406 resolves what the baseline compares (generated `defaults.citations`).
BASELINE_CITATIONS: dict[str, str] = {
    "piso.final": "applications/solvers/incompressible/icoFoam/icoFoam.C:144",
    "piso.read": "src/finiteVolume/cfdTools/general/solutionControl/pisoControl/pisoControl.C:59",
    "relax.compat": "src/OpenFOAM/matrices/solution/solution.C:82",
    "relax.equation": "src/OpenFOAM/matrices/solution/solution.C:333",
    "relax.field": "src/OpenFOAM/matrices/solution/solution.C:326",
    "relax.final": "src/finiteVolume/fvMatrices/fvMatrix/fvMatrix.C:1250",
    "scheme.default": "src/OpenFOAM/matrices/schemes/schemesLookupDetail.C:81",
    "scheme.none": "src/OpenFOAM/matrices/schemes/schemesLookupDetail.C:114",
    "solver.final": "src/finiteVolume/fvMatrices/fvMatrix/fvMatrix.C:1540",
    "time.setDeltaT": "src/finiteVolume/cfdTools/general/include/setDeltaT.H:38",
}

#: How a log names each component of a field of a type: `psi.name() +
#: pTraits<Type>::componentNames[cmpt]` (src/finiteVolume/fvMatrices/fvMatrix/fvMatrixSolve.C).
COMPONENTS: dict[str, tuple[str, ...]] = {
    "scalar": (), "vector": ("x", "y", "z"),
    "symmTensor": ("xx", "xy", "xz", "yy", "yz", "zz"),
    "tensor": ("xx", "xy", "xz", "yx", "yy", "yz", "zx", "zy", "zz"),
    "sphericalTensor": ("ii",),
}

#: The criteria a run can be stopped on, as `stops_on` names them.
END_TIME = "endTime"
SIMPLE_RESIDUAL_CONTROL = "SIMPLE/residualControl"
PIMPLE_RESIDUAL_CONTROL = "PIMPLE/residualControl"

#: What `residual_kind` answers besides a family of `NON_FLOW_FAMILIES`.
SOLVED, TURBULENCE, UNKNOWN, UNDETERMINED = "solved", "turbulence", "unknown", "undetermined"

#: The families whose fields live on a region model's own mesh under names a flow uses too
#: (pyrolysis's `rho` and `h`, the surface film's `Uf`, `hf`, `deltaf`): a name of theirs is
#: theirs only where the case is known to hold that region (`residual_kind(region_families=)`).
REGION_FAMILIES = frozenset({"pyrolysis", "surfaceFilm"})
#: The families whose names no solver's own equations or turbulence model use
#: (`tests/unit/test_solver_tables2.py` holds that): a name of theirs is not the flow's on any
#: solver.
UNAMBIGUOUS_FAMILIES = frozenset(NON_FLOW_FAMILIES) - REGION_FAMILIES


@dataclass(frozen=True)
class SolvedFields:
    """What a v2406 solver's own equations solve (APL-8): `fields`, name templates; `complete`,
    False when a library solves some of its equations (`open_by`, the calls); `turbulence`,
    whether it corrects a turbulence model, whose fields (`TURBULENCE_FIELDS`) are then the
    flow's too."""

    solver: str
    fields: tuple[str, ...]
    complete: bool
    open_by: tuple[str, ...]
    turbulence: bool


def solved_fields(solver: str | None) -> SolvedFields | None:
    """The fields `solver` (decoration removed, `_base`) solves; None for a solver v2406 does not
    build (a custom solver, OpenFOAM.org's `foamRun`): its equations were not read."""
    if not solver:
        return None
    base = _base(solver)
    if base not in V2406_SOLVES:
        return None
    open_by = V2406_SOLVES_OPEN.get(base, ())
    return SolvedFields(base, V2406_SOLVES[base], not open_by, open_by, base in V2406_TURBULENT)


_PLACEHOLDER = re.compile(r"(\{\w+\}|\[|\])")


def _template_regex(template: str, phases, species) -> str:
    """The regular expression a template stands for, its type's components optional."""
    out = []
    for part in _PLACEHOLDER.split(template):
        if part == "[":
            out.append("(?:")
        elif part == "]":
            out.append(")?")
        elif part == "{phase}":
            out.append("(?:" + "|".join(map(re.escape, phases)) + ")" if phases else r"\w+")
        elif part == "{specie}":
            out.append("(?:" + "|".join(map(re.escape, species)) + ")" if species else r"\w+")
        elif part == "{energy}":
            out.append("(?:ha|ea|h|e)")
        elif part == "{word}":
            out.append(r"\w+")
        elif part == "{n}":
            out.append(r"\d+")
        else:
            out.append(re.escape(part))
    components = COMPONENTS[FIELD_TYPES.get(template, "scalar")]
    if components:
        out.append("(?:" + "|".join(components) + ")?")
    return "".join(out)


def names_field(template: str, name: str, phases=None, species=None) -> bool | None:
    """Whether the log name `name` (`Solving for <name>`) is the field `template` names, or one of
    its components. None when only the case's species could tell: a `{specie}` template and no
    `species` given. `phases` and `species`, when given, are the case's own names."""
    if "{specie}" in template and species is None:
        return None if re.fullmatch(_template_regex(template, phases, ()), name) else False
    return re.fullmatch(_template_regex(template, phases, species), name) is not None


def residual_kind(solver: str | None, name: str, *, phases=None, species=None,
                  region_families=()) -> str:
    """What the log's `Solving for <name>` is, for `solver`: `SOLVED` (a field its own equations
    solve), `TURBULENCE` (a field of a turbulence model it corrects), a family of
    `NON_FLOW_FAMILIES` (an `UNAMBIGUOUS_FAMILIES` one on any solver; a `REGION_FAMILIES` one
    only when named in `region_families`, the region models the case is known to hold),
    `UNDETERMINED` (it could be a specie, and the case's species were not given), or `UNKNOWN`
    (none of these, or a solver not read). A name the solver's own set names comes first, so
    `rho` is fireFoam's own and not its pyrolysis region's."""
    fields = solved_fields(solver)
    if fields is None:
        return UNKNOWN
    undecided = False
    for template in fields.fields:
        if "{specie}" in template and species is None:
            undecided = undecided or names_field(template, name, phases) is None
            continue
        if names_field(template, name, phases, species):
            return SOLVED
    if fields.turbulence and any(names_field(t, name, phases) for t in TURBULENCE_FIELDS):
        return TURBULENCE
    for family, templates in NON_FLOW_FAMILIES.items():
        if family in REGION_FAMILIES and family not in region_families:
            continue
        for template in templates:
            if "{specie}" in template and species is None:
                continue
            if names_field(template, name, phases, species):
                return family
    return UNDETERMINED if undecided else UNKNOWN


def is_flow_residual(solver: str | None, name: str, *, phases=None, species=None,
                     region_families=()) -> bool | None:
    """Whether `Solving for <name>` is a residual of the flow `solver` solves (its own fields, or
    its turbulence model's). True or False only on a positive reading: False for a name of a
    non-flow family (`residual_kind`). None for everything the tables do not place: a solver not
    read, a name not in its set (a set a library leaves open, a function object's field), a name
    that could be a specie. A miss is never "not the flow's" (APL-7 reads None as a reading
    incomplete)."""
    kind = residual_kind(solver, name, phases=phases, species=species,
                         region_families=region_families)
    if kind in (SOLVED, TURBULENCE):
        return True
    if kind in NON_FLOW_FAMILIES:
        return False
    return None


def stops_on(solver: str | None) -> frozenset[str] | None:
    """The criteria that end a run of `solver`. For a v2406 solver, as its source has them:
    `END_TIME` for every solver with a time loop (`Time::run`), and `SIMPLE_RESIDUAL_CONTROL` for
    those that loop on `simple.loop()`; the empty set for one with no time loop (potentialFoam
    ends after its own fixed iterations); None for one whose loop ends on a library object's own
    condition (`V2406_LOOP_UNREAD`). For OpenFOAM.org's `foamRun` and `foamMultiRun`
    (`PIMPLE_CONVERGENCE_SOLVERS`), `END_TIME` and `PIMPLE_RESIDUAL_CONTROL`. The residual
    criterion is always `residual_control_loop`'s, the one reading of that fact. None for any
    other solver."""
    if not solver:
        return None
    base = _base(solver)
    loop = residual_control_loop(base)
    if base in V2406_SOLVES:
        if base in V2406_LOOP_UNREAD:
            return None
        criteria = set() if base in V2406_NO_TIME_LOOP else {END_TIME}
    elif base in PIMPLE_CONVERGENCE_SOLVERS:
        criteria = {END_TIME}
    else:
        return None
    if loop:
        criteria.add(f"{loop}/residualControl")
    return frozenset(criteria)


def outer_stops_on(solver: str | None) -> frozenset[str] | None:
    """The criteria that end the outer-corrector loop of a time step of `solver`, and not the
    run: `PIMPLE_RESIDUAL_CONTROL` for a solver that loops on `pimple.loop()`
    (`pimpleControl::loop`). None for a solver v2406 does not build."""
    if not solver or _base(solver) not in V2406_SOLVES:
        return None
    return frozenset({PIMPLE_RESIDUAL_CONTROL} if _base(solver) in V2406_PIMPLE_OUTER else ())


def stops_on_criterion(solver: str | None, criterion: str) -> bool | None:
    """Whether a run of `solver` ends when `criterion` (`END_TIME`, `SIMPLE_RESIDUAL_CONTROL`,
    `PIMPLE_RESIDUAL_CONTROL`) is met: a contract the run is held to (APL-1's `contract`). None
    for a solver v2406 does not build."""
    criteria = stops_on(solver)
    return None if criteria is None else criterion in criteria


# ---------------------------------------------------------------- the log's Exec lines
#: An OpenFOAM banner's `Exec   : <program> <arguments>` line.
_EXEC_LINE = re.compile(r"^Exec[ \t]*:[ \t]*(\S+)([^\n]*)$", re.MULTILINE)
#: `nProcs : N` in a banner: printed by a parallel run only.
_NPROCS = re.compile(r"^nProcs[ \t]*:[ \t]*(\d{1,9})", re.MULTILINE)
#: How far past its Exec line a banner's `nProcs` is looked for (a banner is about 12 lines).
_BANNER = 2000


@dataclass(frozen=True)
class Exec:
    """One `Exec :` line of a log: the program, without its directory, its arguments, and the
    `nProcs` its own banner printed (None when the banner prints none, as a serial run's)."""

    program: str
    args: tuple[str, ...] = ()
    nprocs: int | None = None

    @property
    def parallel(self) -> bool:
        """`-parallel` among its arguments, or its banner's `nProcs` above 1."""
        return "-parallel" in self.args or (self.nprocs or 0) > 1

    def option(self, name: str) -> str | None:
        """The value after `-<name>` among its arguments (`foamRun -solver incompressibleFluid`)."""
        for i, a in enumerate(self.args[:-1]):
            if a == f"-{name}":
                return self.args[i + 1]
        return None


def exec_lines(log_text: str | None) -> list[Exec]:
    """Every `Exec :` line of the log, in order. A log written by several applications
    (`(blockMesh; icoFoam) > log.run`) has one per application."""
    text = log_text or ""
    found = list(_EXEC_LINE.finditer(text))
    out = []
    for i, m in enumerate(found):
        stop = found[i + 1].start() if i + 1 < len(found) else len(text)
        banner = _NPROCS.search(text, m.end(), min(stop, m.end() + _BANNER))
        out.append(Exec(m.group(1).rsplit("/", 1)[-1], tuple(m.group(2).split()),
                        int(banner.group(1)) if banner else None))
    return out


def names_a_solver(program: str | None) -> bool:
    """Whether `program` is a solver: one the capability tables name or, by OpenFOAM's naming of
    its solvers, a program whose name ends in `Foam` (a custom or in-house solver, as `_base`
    reads one). A utility (blockMesh, decomposePar, postProcess, setFields) is not."""
    if not program:
        return False
    known = ADAPTIVE_TIMESTEP_SOLVERS | FIXED_TIMESTEP_SOLVERS | STEADY_SOLVERS
    return program in known or (program.endswith("Foam") and program not in _LAUNCHERS)


def solver_exec(log_text: str | None) -> Exec | None:
    """The log's solver: its last `Exec :` line that names a solver (`names_a_solver`). A log
    written by several applications names each (`(blockMesh; icoFoam) > log.run`): its first is
    blockMesh, and the solver is the last solver among them. None when no Exec line names one (a
    utility's log, a log cut at its head, `-noBanner`): which solver ran is then not known.

    The one reading of which program ran: conformance's solver item and the verdict's
    `run.solver` (`courant.spec.as_run`, `courant.verify.pipeline`), and the log's parallel
    signal (`courant.case.mesh.ran_parallel`)."""
    global _LAST_SOLVER_EXEC
    last = _LAST_SOLVER_EXEC
    if last is not None and log_text is not None and last[0] is log_text:
        return last[1]
    ex = next((e for e in reversed(exec_lines(log_text)) if names_a_solver(e.program)), None)
    if log_text is not None:
        _LAST_SOLVER_EXEC = (log_text, ex)
    return ex


#: The last log `solver_exec` read, and its answer (perf-070). One verify asks it of the same log
#: string several times (the pipeline's `run.solver`, the mesh and Reynolds readers, conformance),
#: and each asking scanned the whole log (research/notes/perf-070/REPORT.md). The entry holds the
#: string itself, so `is` names that very object and never a new one at a reused address; a
#: string cannot change, and `Exec` is frozen, so the answer is the one a new scan would give. The
#: cost: a long-lived process (the MCP server, `courant watch`) keeps the last log it read alive
#: until it reads another. A test that patches the solver tables must use a new string.
_LAST_SOLVER_EXEC: tuple[str, Exec | None] | None = None
