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

import json
import re
from dataclasses import dataclass
from pathlib import Path

from courant.data import DATA
from courant.forks import Pair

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


def _steady_set(t: Tables, checks: str) -> frozenset[str] | None:
    if not _read(t, "steady_default", "steady", "not_steady"):
        return None
    if _v2406(checks):
        return (t.steady_default | t.steady) - t.not_steady
    return t.steady_default


def _adaptive_set(t: Tables, checks: str) -> frozenset[str] | None:
    if not _read(t, "adaptive_default", "adaptive", "not_adaptive"):
        return None
    if _v2406(checks):
        return (t.adaptive_default | t.adaptive) - t.not_adaptive
    return t.adaptive_default


def _known_set(t: Tables, checks: str) -> frozenset[str] | None:
    if not _read(t, "adaptive_default", "fixed_default", "steady_default", "steady", "adaptive",
                 "fixed"):
        return None
    known = t.adaptive_default | t.fixed_default | t.steady_default
    return known | t.steady | t.adaptive | t.fixed if _v2406(checks) else known


def _member(solver: str | None, table: frozenset[str] | None) -> bool | None:
    """Whether `solver` (decoration removed, `_base`) is in `table`; None when the pair has no
    such table (APL-8: "not known", never False), False for no solver."""
    if table is None:
        return None
    return bool(solver) and _base(solver) in table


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


def keeps_volume_flux_solenoidal(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether this solver's volumetric `phi` is divergence-free at every step (VER-18). An
    unknown solver gets False: a balance it need not keep is not judged. None for a pair with no
    table (`_table`), which every caller reads as it reads an unknown solver."""
    return _member(solver, _table(pair).solenoidal)


#: The solvers whose run ends on a `PIMPLE/residualControl` met, OpenFOAM.org's `foamRun` and
#: `foamMultiRun` (v11 on): their PIMPLE `residualControl` holds one scalar per field and is the
#: run's convergence criterion, while the outer loop's is `outerCorrectorResidualControl`.
#: ESI's PIMPLE `residualControl` (a dictionary per field, `tolerance` and `relTol`) only ends
#: the outer-corrector loop inside a time step, so it is no run criterion.
PIMPLE_CONVERGENCE_SOLVERS = frozenset({"foamRun", "foamMultiRun"})


def is_multi_run(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether this is OpenFOAM.org's `foamMultiRun`, whose log names each line's region in a
    prefix (`courant.watcher.parser`, TRD VER-20); None for a pair with no table."""
    return _member(solver, _table(pair).multi_run)


#: The solvers that read a case as regions (`constant/regionProperties`) and build no default
#: region: v2406's chtMultiRegionFoam, chtMultiRegionSimpleFoam and
#: chtMultiRegionTwoPhaseEulerFoam (createMeshes.H), and OpenFOAM.org's foamMultiRun.
MULTI_REGION_SOLVERS = frozenset({"chtMultiRegionFoam", "chtMultiRegionSimpleFoam",
                                  "chtMultiRegionTwoPhaseEulerFoam", "foamMultiRun"})


def is_multi_region(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether `solver` reads its case as regions (`MULTI_REGION_SOLVERS`). The solver half of
    the one multi-region predicate, `courant.case._foam_reader.multi_region` (T-MULTI-REGION).
    None for a pair with no table: its case is read as one region, as an unknown solver's is."""
    return _member(solver, _table(pair).multi_region)


def residual_control_loop(solver: str | None, *, pair: Pair | None) -> str | None:
    """Which `fvSolution` dictionary holds this solver's run-level `residualControl`.

    `"SIMPLE"` for the solvers that loop on `simple.loop()` (`simpleControl::criteriaSatisfied`
    ends the run), the transient ones among them; `"PIMPLE"` for OpenFOAM.org's `foamRun`
    family; None for everything else: a transient ESI solver's PIMPLE `residualControl` is a
    tolerance on the outer loop, potentialFoam has no time loop, and an unknown solver's is not
    known to be read at all. Read by the solver's algorithm, never by which dictionaries the
    file happens to contain: a `PIMPLE` block left in a simpleFoam case is never read, and a
    stale `SIMPLE` block in a foamRun case is not either. Asked only by VER-16's bar per field
    (behind `--checks next`, and only on a run that marches to a steady state), so it takes
    v2406's reading in either mode. None for every solver of a pair with no table, which is
    "not known", not "none": `residual_control_loops` tells the two apart.
    """
    t = _table(pair)
    if not solver or not _read(t, *_LOOP_TABLES):
        return None
    base = _base(solver)
    if ((base in t.steady_default and base not in t.no_simple_loop)
            or base in t.simple_loop or base in t.transient_simple_loop):
        return "SIMPLE"
    if base in t.pimple_convergence:
        return "PIMPLE"
    return None


#: The tables `residual_control_loop` reads.
_LOOP_TABLES = ("steady_default", "no_simple_loop", "simple_loop", "transient_simple_loop",
                "pimple_convergence")


def residual_control_loops(solver: str | None, *, pair: Pair | None) -> tuple[str, ...] | None:
    """`residual_control_loop`'s answer told apart from "not known": `(dictionary,)`, or `()`
    when the tables give the solver none (no solver named, an unknown solver of a pair with a
    table among them, as before). None, "not known", for a named solver of a pair with no table,
    which happens only under `solvers.by_pair` (APL-8), where `residual_control_loop`'s None is
    not "none". There a case's `residualControl` cannot be attributed to the dictionary the
    solver reads, so a caller may neither hold the run to it nor take it as absent where that
    would decide: an unknown table may only lower a verdict to `insufficient` or leave a check
    not assessed, never raise one to reject (T-VER-TABLES criterion 2;
    `courant.verification.convergence._unattributed`, `courant.case.fingerprint`). Never None
    under the default, for any solver or pair."""
    loop = residual_control_loop(solver, pair=pair)
    if loop is not None:
        return (loop,)
    if solver and not _read(_table(pair), *_LOOP_TABLES):
        return None
    return ()


def honours_adjust_time_step(solver: str | None, checks: str = "default", *,
                             pair: Pair | None) -> bool | None:
    """Whether setting `adjustTimeStep` on this solver does anything.

    Unknown solvers get ``False``. That is the conservative direction: proposing
    a fix that silently does nothing wastes an attempt from a small budget and
    misinforms the report, whereas declining to propose it only means the loop
    reaches for the timestep reduction instead — which works on every solver.

    Under `--checks next` (`solvers.v2406`) the table is v2406's own list (`V2406_ADAPTIVE`,
    less `V2406_NOT_ADAPTIVE`); under the default, v0.5.0's. None for a pair with no table, which
    every caller reads as it reads an unknown solver (no adaptivity proposed or assumed).
    """
    return _member(solver, _adaptive_set(_table(pair), checks))


def is_steady(solver: str | None, checks: str = "default", *,
              pair: Pair | None) -> bool | None:
    """Whether this solver is steady by construction (no time derivative in its equations).

    Under `--checks next` (`solvers.v2406`) with v2406's own steady solvers (`V2406_STEADY`);
    under the default, v0.5.0's `STEADY_SOLVERS`. A case's declared `ddtSchemes` comes first
    (`CaseConfig.is_steady`); this is the fallback when it was not read. None for a pair with no
    table.
    """
    return _member(solver, _steady_set(_table(pair), checks))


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

    # Every known solver name, in either mode (`_solver_names`): which token is the solver is a
    # fact about the command line, read before any pair.
    known = _solver_names()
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


def is_known(solver: str | None, checks: str = "default", *,
             pair: Pair | None) -> bool | None:
    """Whether the capability table names this solver (after stripping any MPI wrapper); under
    `--checks next` (`solvers.v2406`), v2406's own list included. None for a pair with no table:
    no solver is known to it."""
    return _member(solver, _known_set(_table(pair), checks))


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

_SOLUTION_CONTROL = "src/finiteVolume/cfdTools/general/solutionControl/"

#: v2406's solution controls (generated `controls`, APL-16): the three sections of the `controls`
#: section of `tests/fixtures/solvers/v2406.json` the time march is read by, each as the scan
#: writes it without its `source` citation (`pimpleControl`: pimpleControl/pimpleControl.C;
#: `simpleControl`: simpleControl/simpleControl.C, both under
#: src/finiteVolume/cfdTools/general/solutionControl/; `Time`: src/OpenFOAM/db/Time/Time.C),
#: and the facts the march's reading also depends on (T-REL-REVIEW-1-0-1 X4): the fvSolution
#: dictionary each control reads (`dictionaries`), and the files that read
#: `outerCorrectorResidualControl` (none on v2406) and `residualControl`, sorted.
#: A pair whose table records these is read as v2406 is (`controls_as_v2406`).
V2406_CONTROLS: dict[str, object] = {
    "pimpleControl": {"loop_checks_residual_control": True, "loop_ends_outer_correctors": True,
                      "loop_ends_run": False},
    "simpleControl": {"loop_checks_residual_control": True, "loop_ends_run": True},
    "Time": {"run_ends_at_endTime": True},
    "dictionaries": {"pimpleControl": "PIMPLE", "pisoControl": "PISO",
                     "simpleControl": "SIMPLE"},
    "outerCorrectorResidualControl_read_in": (),
    "residualControl_read_in": (
        _SOLUTION_CONTROL + "pimpleControl/pimpleControl.C",
        _SOLUTION_CONTROL + "simpleControl/simpleControl.C",
        _SOLUTION_CONTROL + "solutionControl/solutionControl.C",
        _SOLUTION_CONTROL + "solutionControl/solutionControl.H"),
}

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

#: TRD VER-36 (T-ITER-MARKER): the v2406 solvers whose own loop prints its step as other than a
#: line beginning `Time =`, with the words as printed (`Info<< "<marker>" << ...` at the loop's
#: head): electrostaticFoam.C:60 (`Iteration = `, `runTime.timeName()` after it),
#: solidDisplacementFoam.C:71 and solidEquilibriumDisplacementFoam.C:72 (`Iteration: `,
#: `runTime.value()`), and shallowWaterFoam.C:67 (`"\n Time = "`, so ` Time = <t>` with one
#: leading blank, which `Time =` at a line's start does not read). Read from the pinned image's
#: `applications/solvers`, each `Info<<` of a step word followed by `runTime` grepped: these four
#: and no fifth (PDRFoam's `"\n\nTime = "` starts its line with `Time =`). Hand read, so carried
#: to a pair whose scan lists no solver difference (`_CARRIED`); v2512's and v2606's sources print
#: the same four at the same lines. A log whose Exec line names one is read with its marker under
#: `log.step_marker` (`courant.events.time_markers.log_step_marker`).
V2406_STEP_MARKER: dict[str, str] = {
    "electrostaticFoam": "Iteration = ",
    "shallowWaterFoam": " Time = ",
    "solidDisplacementFoam": "Iteration: ",
    "solidEquilibriumDisplacementFoam": "Iteration: ",
}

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
#: The v2406 solvers whose sources live under `applications/solvers/finiteArea` (generated `dir`):
#: each solves only on the finite-area mesh. Read from the pinned image's sources (17 Dec 2026,
#: T-FA-MESH): every matrix they solve is an `faScalarMatrix` or `faVectorMatrix`, and no `fvm::`
#: term or `fv*Matrix` is in the directory; the volume mesh `createMesh.H` builds only carries the
#: finite-area mesh and receives its fields for output (`createVolFields.H`, `createFvFields.H`).
#: So a volume-mesh quality figure says nothing of what they solve (TRD APL-17).
V2406_FINITE_AREA = frozenset({"liquidFilmFoam", "sphereSurfactantFoam", "surfactantFoam"})


def advances_a_cloud(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether `solver` advances a Lagrangian cloud (`V2406_LAGRANGIAN`); None for a solver v2406
    does not build, whose sources were not read (and for every solver of a pair with no
    table)."""
    t = _table(pair)
    if not solver or not _read(t, "solves", "lagrangian") or _base(solver) not in t.solves:
        return None
    return _base(solver) in t.lagrangian


def advances_only(solver: str | None, *, pair: Pair | None) -> tuple[str, ...] | None:
    """The library calls of a solver whose own sources solve no field equation and only advance
    a library's cloud (`.evolve()`: dsmcFoam's `dsmc.evolve()`, mdFoam's `molecules.evolve()`,
    the uncoupled parcel solvers' `kinematicCloud.evolve()`), read from the pair's generated
    tables (`solved_fields`: no field, every call that opens the set an `.evolve()`); None for any
    other solver, one the pair's table does not hold, and every solver of a pair with no table.
    Such a run owes no residual history (TRD VER-39's sentence, `sentences.CLOUD_ONLY`)."""
    solved = solved_fields(solver, pair=pair)
    if solved is None or solved.fields or not solved.open_by:
        return None
    if not all(call.endswith(".evolve()") for call in solved.open_by):
        return None
    return solved.open_by


def releases_reaction_heat(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether `solver` is a combustion solver (`V2406_COMBUSTION`); None for a solver v2406 does
    not build (and for every solver of a pair with no table)."""
    t = _table(pair)
    if not solver or not _read(t, "solves", "combustion") or _base(solver) not in t.solves:
        return None
    return _base(solver) in t.combustion


def solves_on_area_only(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether `solver` solves only on the finite-area mesh (`V2406_FINITE_AREA`, TRD APL-17);
    None for a solver the pair's table does not hold (and for every solver of a pair with no
    table)."""
    t = _table(pair)
    if not solver or not _read(t, "solves", "finite_area") or _base(solver) not in t.solves:
        return None
    return _base(solver) in t.finite_area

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
#: TRD VER-30 (T-GATE-READERS-1): the v2406 solvers whose own outer-corrector loop skips the
#: momentum and pressure solve when the flow is prescribed (generated `frozen_flow.solvers`,
#: `scripts/v2406_solvers.py`): `if (pimple.frozenFlow()) { continue; }` ahead of `UEqn.H` and
#: `pEqn.H` (interIsoFoam.C:168: the rest of the loop body, its turbulence correction included,
#: is not run). {solver: (the `fvSolution` dictionary its control reads, the keyword, the guard's
#: file and line)}. The keyword is read with `getOrDefault("frozenFlow", false)`
#: (`FROZEN_FLOW_READ`): not written, the flow is solved.
V2406_PRESCRIBED_FLOW: dict[str, tuple[str, str, str]] = {
    "icoReactingMultiphaseInterFoam": (
        "PIMPLE", "frozenFlow", ("applications/solvers/multiphase/icoReactingMultiphaseInterFoam/"
                                 "icoReactingMultiphaseInterFoam.C:137")),
    "interFoam": ("PIMPLE", "frozenFlow",
                  "applications/solvers/multiphase/interFoam/interFoam.C:156"),
    "interIsoFoam": ("PIMPLE", "frozenFlow",
                     "applications/solvers/multiphase/interIsoFoam/interIsoFoam.C:168"),
}
#: TRD VER-35 (T-LINEAR-LAST): the v2406 solvers whose own loop solves one linear scalar equation
#: per step, `fvm::ddt(F) - fvm::laplacian(K, F) == fvOptions(F)` inside
#: `while (simple.correctNonOrthogonal())` and nothing else, on a mesh that does not move, {solver:
#: the field F} (generated, `scripts/v2406_solvers.py --linear-last`:
#: `tests/fixtures/solvers/v2406-linear-last.json`, whose `not` names why each other
#: `simple.loop()` solver is not one: overLaplacianDyMFoam moves its overset mesh, scalarTransportFoam
#: convects T). laplacianFoam.C:91. Kept out of `Tables`, so every generated table keeps its
#: fields; read through `solves_one_linear_equation`, which takes the pair.
V2406_LINEAR_LAST: dict[str, str] = {"laplacianFoam": "T"}
#: TRD VER-43 (T-MOMENTUM-EXPLICIT): the v2406 solvers of `V2406_MOMENTUM_PREDICTOR` whose own
#: sources update the velocity under `<control>.momentumPredictor()` without solving any matrix
#: of it, {solver: (the `fvSolution` dictionary its control reads, the guard's file and line)}
#: (generated `momentum_unsolved`, `scripts/v2406_solvers.py`: a solve read in any whitespace or
#: line layout, `#include`s followed). PDRFoam's UEqn.H:17 is `if (pimple.momentumPredictor())
#: { U = invA & (UEqn.H() - betav*fvc::grad(p)); ... }`, a point-implicit update: its log prints
#: no velocity residual. U stays in its fields (`V2406_SOLVES`). Kept out of `Tables`, so every
#: generated table keeps its fields; read through `momentum_unsolved`, which takes the pair.
V2406_MOMENTUM_UNSOLVED: dict[str, tuple[str, str]] = {
    "PDRFoam": ("PIMPLE", "applications/solvers/combustion/PDRFoam/UEqn.H:17"),
}
#: TRD VER-46 (T-SOLVES-LIBRARY): {v2406 solver: the fields its own objects solve outside its
#: include closure, as templates}, in the generated order (`scripts/v2406_solvers.py --library`:
#: `tests/fixtures/solvers/v2406-library.json`, which cites each with the file and line that solves
#: it): a `$(LIB_SRC)` header its closure includes (`rhoEqn.H`'s `rho`,
#: src/finiteVolume/cfdTools/compressible/rhoEqn.H:45), the other sources its `Make/files` compiles
#: (none in v2406 solves a field of its own), and the library classes its `<object>.solve...()`
#: calls reach (reactingEuler's `twoPhaseSystem::solve`). A field only a case-selected fvOption,
#: faOption, packing model, function object or run-time-selected model solves is never one (the
#: file's `selectable`: PDRFoam's `Xi` is XiModel `transport`'s, its `k` and `epsilon`
#: RASModel `PDRkEpsilon`'s, each solved only in a case that selects it). Kept out of
#: `Tables`, so every generated table keeps its fields; read through `library_fields`, which takes
#: the pair, and joined to the /2 fields only in `solved_fields`, under `reader.library_fields`.
V2406_LIBRARY_FIELDS: dict[str, tuple[str, ...]] = {
    "XiDyMFoam": ("rho",),
    "XiEngineFoam": ("rho",),
    "XiFoam": ("rho",),
    "buoyantPimpleFoam": ("rho",),
    "chtMultiRegionFoam": ("rho",),
    "chtMultiRegionTwoPhaseEulerFoam": ("alpha.{phase}",),
    "coldEngineFoam": ("rho",),
    "icoReactingMultiphaseInterFoam": ("alpha.{phase}",),
    "overBuoyantPimpleDyMFoam": ("rho",),
    "overRhoPimpleDyMFoam": ("rho",),
    "reactingFoam": ("rho",),
    "reactingTwoPhaseEulerFoam": ("alpha.{phase}",),
    "rhoPimpleAdiabaticFoam": ("rho",),
    "rhoPimpleFoam": ("rho",),
    "rhoReactingBuoyantFoam": ("rho",),
    "rhoReactingFoam": ("rho",),
    "sonicDyMFoam": ("rho",),
    "sonicFoam": ("rho",),
    "twoPhaseEulerFoam": ("alpha.{phase}",),
}
#: TRD VER-34 (amended 18 Dec 2026, T-BRACED-SOLVED): the field templates the v2406 library table
#: names as solved only by a case-selected object (the `selectable` section of
#: `tests/fixtures/solvers/v2406-library.json`, its named templates, by kind in sorted order,
#: each once): an fvOption's `{word}:V`, PDRFoam's `PDRkEpsilon` `epsilon` and `k`, XiModel
#: `transport`'s `Xi` (which `transport.H:115` adds to PDRFoam's multivariate field table), a
#: packing model's `{word}:alpha`. A case may select any of them, so none is a field a solver is
#: known never to solve. Kept out of `Tables`; read through `selectable_fields`, which takes the
#: pair.
V2406_SELECTABLE_FIELDS: tuple[str, ...] = ("{word}:V", "epsilon", "k", "Xi", "{word}:alpha")
#: How v2406 reads `frozenFlow` (generated `frozen_flow.read`): its default and the line.
FROZEN_FLOW_READ = (False, _SC + "solutionControl/solutionControl.C:52")
_ISO = "src/transportModels/geometricVoF/advectionSchemes/isoAdvection/"
#: TRD VER-30 (T-GATE-READERS-1; the review of 3498dc0f, minor 3): {solver of
#: `V2406_PRESCRIBED_FLOW`: the lines its own sources print of the phase fraction it advects at
#: every advection, in the order printed, each (the line's opening words, the file and line)}
#: (generated `phase_fraction.solvers`, `scripts/v2406_solvers.py`). interIsoFoam: its
#: `isoAdvection` advector's bounding line (isoAdvectionTemplates.C:457, inside `advect`, called
#: at its alphaEqn.H:10), then its own Phase-1 line (alphaEqn.H:37); interFoam: the Phase-1
#: line VoF/alphaEqn.H prints outside any condition (263; the one at 124 is under `MULESCorr`).
#: A solver not here prints none the scan reads (icoReactingMultiphaseInterFoam).
V2406_PHASE_FRACTION_PRINTED: dict[str, tuple[tuple[str, str], ...]] = {
    "interFoam": (
        ("Phase-1 volume fraction", "applications/solvers/multiphase/VoF/alphaEqn.H:263"),),
    "interIsoFoam": (
        ("isoAdvection: After conservative bounding", _ISO + "isoAdvectionTemplates.C:457"),
        ("Phase-1 volume fraction", "applications/solvers/multiphase/interIsoFoam/alphaEqn.H:37"),
    ),
}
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


# ------------------------------------------------------------------ the tables read elsewhere
#
# Five v2406 per-solver tables that lived outside this module and took no pair (the review of
# T-SOLVERS-PAIR, 9ba0b8f4): moved here so `_table` decides them too (T-VER-TABLES), each read
# through a lookup that takes the pair (`is_multiphase`, `is_multi_region_multiphase`,
# `builds_no_turbulence_model`, `region_fields`, `region_loop`).

#: The v2406 solvers under `applications/solvers/multiphase` (`tests/fixtures/solvers/v2406.json`,
#: each solver's `dir`; `tests/unit/test_fingerprint.py` holds this set to it). Each reads a list
#: of phases; every other v2406 solver solves one continuous phase (a cloud's particles are a
#: model, not a phase). Read by the fingerprint's phase count and by `conservation.energy`'s
#: condition (`courant.verify.applicability`).
V2406_MULTIPHASE = frozenset({
    "MPPICInterFoam", "cavitatingDyMFoam", "cavitatingFoam", "compressibleInterDyMFoam",
    "compressibleInterFilmFoam", "compressibleInterFoam", "compressibleInterIsoFoam",
    "compressibleMultiphaseInterFoam", "driftFluxFoam", "icoReactingMultiphaseInterFoam",
    "interCondensatingEvaporatingFoam", "interFoam", "interIsoFoam", "interMixingFoam",
    "interPhaseChangeDyMFoam", "interPhaseChangeFoam", "multiphaseEulerFoam",
    "multiphaseInterFoam", "overCompressibleInterDyMFoam", "overInterDyMFoam",
    "overInterPhaseChangeDyMFoam", "potentialFreeSurfaceDyMFoam", "potentialFreeSurfaceFoam",
    "reactingMultiphaseEulerFoam", "reactingTwoPhaseEulerFoam", "twoLiquidMixingFoam",
    "twoPhaseEulerFoam",
})
#: A multi-region solver whose fluid regions are Euler phase systems: its phases are its regions'.
V2406_MULTI_REGION_MULTIPHASE = frozenset({"chtMultiRegionTwoPhaseEulerFoam"})

#: The v2406 solvers that build no turbulence model: in the pinned image's `applications/solvers`
#: (read 18 Nov 2026), no source file of the solver's directory names a turbulence or
#: momentum-transport model and its `Make/options` links no turbulence library. They read no
#: `turbulenceProperties`; their flow, where they solve one, has no model. A test holds the set
#: to v2406's solver list.
V2406_NO_TURBULENCE_MODEL = frozenset({
    "acousticFoam", "chemFoam", "dsmcFoam", "electrostaticFoam", "financialFoam", "icoFoam",
    "laplacianFoam", "liquidFilmFoam", "magneticFoam", "mdEquilibrationFoam", "mdFoam",
    "mhdFoam", "nonNewtonianIcoFoam", "overLaplacianDyMFoam", "overPotentialFoam",
    "potentialFoam", "scalarTransportFoam", "shallowWaterFoam", "solidDisplacementFoam",
    "solidEquilibriumDisplacementFoam", "solidFoam", "sonicLiquidFoam", "sphereSurfactantFoam",
    "surfactantFoam",
})

#: The fields a region's solver must read at its start time (`MUST_READ`), by the solver and the
#: region's kind in `regionProperties` (T-MULTI-REGION-2, TRD VER-3e; read in ESI v2412's
#: sources, a third-party copy, 4 Nov 2026): a fluid's `U` and `p_rgh` (`createFluidFields.H`)
#: and its thermo's `p` and `T` (`basicThermo::lookupOrConstruct`, MUST_READ), a solid's thermo's
#: `p` and `T` (`solidThermo::New`). chtMultiRegionTwoPhaseEulerFoam's fluids solve per phase
#: (`U.air`), so only its solids are listed. A solver or kind not listed: nothing is required.
#: Read by `courant.case._foam_reader` (`region_fields`).
V2406_REGION_FIELDS: dict[tuple[str, str], tuple[str, ...]] = {
    **{(s, "fluid"): ("U", "p_rgh", "p", "T")
       for s in ("chtMultiRegionFoam", "chtMultiRegionSimpleFoam")},
    **{(s, "solid"): ("p", "T")
       for s in ("chtMultiRegionFoam", "chtMultiRegionSimpleFoam",
                 "chtMultiRegionTwoPhaseEulerFoam")},
}

#: The dictionary each ESI CHT solver reads a region's correctors from
#: (`readFluidMultiRegionSIMPLEControls.H`, `readSolidMultiRegionSIMPLEControls.H`,
#: `readFluidMultiRegionPIMPLEControls.H`, `readSolidMultiRegionPIMPLEControls.H`, v2412). Read by
#: `courant.case._foam_reader._region_correctors` (`region_loop`).
V2406_REGION_LOOP: dict[str, str] = {"chtMultiRegionSimpleFoam": "SIMPLE",
                                     "chtMultiRegionFoam": "PIMPLE"}


# ------------------------------------------------------------------ Foundation 12's defaults
#
# TRD VER-21 (amended 27 Nov 2026, spec R-VER-4): the Courant bar and `spec.baseline` read an
# unwritten value's default from the run's own version's table. Foundation 12 differs from v2406
# on `maxCo`: OpenFOAM-12's `fluidSolver.C` reads it as
# `runTime.controlDict().lookupOrDefault<scalar>("maxCo", vGreat)`, which bounds nothing, where
# v2406's `readTimeControls.H:39` reads 1 (research/notes/2026-11-27-release-1.0-inputs, read
# 27 Nov 2026). Only what was read is here; the full Foundation tables are T-FORK-TABLES-F's. The
# committed reading is `tests/fixtures/solvers/foundation-12.defaults.json`, and
# `tests/unit/test_tables_by_pair.py` holds this table to it.

#: Foundation 12's unwritten values that were read from its own sources, as `V2406_DEFAULTS`.
FOUNDATION_12_DEFAULTS: dict[str, tuple[object, str]] = {
    "controlDict.maxCo": (UNBOUNDED, "applications/modules/fluidSolver/fluidSolver.C:56 (OpenFOAM-12 0b487fc9)"),
}


# ------------------------------------------------------------------ the tables, by pair
#
# TRD APL-8 and ADP-4 (amended 27 Nov 2026, spec R-VER-2): every lookup above and below takes the
# (fork, version) pair the run was read as (`courant.forks.Pair`, through `forks.pair_of` of
# ADP-1's one reading, `forks.read`), keyword-only and with no default, so none has a
# one-argument path; a caller with no reading passes `pair=None`. Which tables a pair gets is
# decided in one place, `_table`. Under the default it is v2406's for every pair, and None, as
# T-SOLVERS-PAIR left it, so every verdict keeps its bytes. Under `solvers.by_pair` (T-VER-TABLES,
# `--checks next`; `courant.forks.by_pair`, entered where the mode is known) it is the table
# generated for that pair (`_GENERATED`: v2406's today, and Foundation 12's defaults), and for any
# other pair, or None, `UNKNOWN_TABLES`, from which every lookup answers None ("not known"),
# never False and never v2406's. A table a pair's record does not hold (Foundation 12's solver
# tables) is None too. Every caller reads None as it reads a solver the tables do not name (each
# call site was reviewed for it, T-VER-TABLES criterion 2), and VER-5.10 and VER-5.18
# keep any run of a pair outside the measured set, or of an unread one, from an accept. The
# `checks` mode argument (`solvers.v2406`) is orthogonal to the pair.

@dataclass(frozen=True)
class Tables:
    """One pair's solver tables, each named for the constant it holds for v2406. `*_default` are
    v0.5.0's lists, which the default `--checks` reads (`solvers.v2406` adds v2406's own). A
    table the pair's sources were not read for is None, and every lookup that needs it answers
    None (`UNKNOWN_TABLES` holds none)."""

    adaptive_default: frozenset[str] | None = None          # ADAPTIVE_TIMESTEP_SOLVERS
    fixed_default: frozenset[str] | None = None             # FIXED_TIMESTEP_SOLVERS
    steady_default: frozenset[str] | None = None            # STEADY_SOLVERS
    steady: frozenset[str] | None = None                    # V2406_STEADY
    not_steady: frozenset[str] | None = None                # V2406_NOT_STEADY
    adaptive: frozenset[str] | None = None                  # V2406_ADAPTIVE
    not_adaptive: frozenset[str] | None = None              # V2406_NOT_ADAPTIVE
    fixed: frozenset[str] | None = None                     # V2406_FIXED
    simple_loop: frozenset[str] | None = None               # V2406_SIMPLE_LOOP
    transient_simple_loop: frozenset[str] | None = None     # V2406_TRANSIENT_SIMPLE_LOOP
    no_simple_loop: frozenset[str] | None = None            # V2406_NO_SIMPLE_LOOP
    solenoidal: frozenset[str] | None = None                # SOLENOIDAL_SOLVERS
    pimple_convergence: frozenset[str] | None = None        # PIMPLE_CONVERGENCE_SOLVERS
    multi_run: frozenset[str] | None = None                 # foamMultiRun
    multi_region: frozenset[str] | None = None              # MULTI_REGION_SOLVERS
    solves: dict[str, tuple[str, ...]] | None = None        # V2406_SOLVES
    solves_open: dict[str, tuple[str, ...]] | None = None   # V2406_SOLVES_OPEN
    turbulent: frozenset[str] | None = None                 # V2406_TURBULENT
    loop_unread: frozenset[str] | None = None               # V2406_LOOP_UNREAD
    no_time_loop: frozenset[str] | None = None              # V2406_NO_TIME_LOOP
    pimple_outer: frozenset[str] | None = None              # V2406_PIMPLE_OUTER
    lagrangian: frozenset[str] | None = None                # V2406_LAGRANGIAN
    combustion: frozenset[str] | None = None                # V2406_COMBUSTION
    finite_area: frozenset[str] | None = None               # V2406_FINITE_AREA
    momentum_predictor: dict[str, str] | None = None        # V2406_MOMENTUM_PREDICTOR
    defaults: dict[str, tuple[object, str]] | None = None   # V2406_DEFAULTS
    alpha_controls_general: frozenset[str] | None = None    # V2406_ALPHA_CONTROLS_GENERAL
    max_alpha_co: frozenset[str] | None = None              # V2406_MAX_ALPHA_CO
    baseline_citations: dict[str, str] | None = None        # BASELINE_CITATIONS
    multiphase: frozenset[str] | None = None                # V2406_MULTIPHASE
    multi_region_multiphase: frozenset[str] | None = None   # V2406_MULTI_REGION_MULTIPHASE
    no_turbulence_model: frozenset[str] | None = None       # V2406_NO_TURBULENCE_MODEL
    region_fields: dict[tuple[str, str], tuple[str, ...]] | None = None  # V2406_REGION_FIELDS
    region_loop: dict[str, str] | None = None               # V2406_REGION_LOOP
    prescribed_flow: dict[str, tuple[str, str, str]] | None = None  # V2406_PRESCRIBED_FLOW
    #: V2406_PHASE_FRACTION_PRINTED
    phase_fraction_printed: dict[str, tuple[tuple[str, str], ...]] | None = None
    non_flow_families: dict[str, tuple[str, ...]] | None = None  # NON_FLOW_FAMILIES
    controls: dict[str, object] | None = None               # V2406_CONTROLS
    step_marker: dict[str, str] | None = None               # V2406_STEP_MARKER


def _read(t: Tables, *names: str) -> bool:
    """Whether `t` holds every table of `names` (none of them None)."""
    return all(getattr(t, name) is not None for name in names)


#: v2406's tables (`forks.V2406`, the pinned image's pair): the constants above, not a copy.
_V2406_TABLES = Tables(
    adaptive_default=ADAPTIVE_TIMESTEP_SOLVERS, fixed_default=FIXED_TIMESTEP_SOLVERS,
    steady_default=STEADY_SOLVERS, steady=V2406_STEADY, not_steady=V2406_NOT_STEADY,
    adaptive=V2406_ADAPTIVE, not_adaptive=V2406_NOT_ADAPTIVE, fixed=V2406_FIXED,
    simple_loop=V2406_SIMPLE_LOOP, transient_simple_loop=V2406_TRANSIENT_SIMPLE_LOOP,
    no_simple_loop=V2406_NO_SIMPLE_LOOP, solenoidal=SOLENOIDAL_SOLVERS,
    pimple_convergence=PIMPLE_CONVERGENCE_SOLVERS, multi_run=frozenset({"foamMultiRun"}),
    multi_region=MULTI_REGION_SOLVERS, solves=V2406_SOLVES, solves_open=V2406_SOLVES_OPEN,
    turbulent=V2406_TURBULENT, loop_unread=V2406_LOOP_UNREAD, no_time_loop=V2406_NO_TIME_LOOP,
    pimple_outer=V2406_PIMPLE_OUTER, lagrangian=V2406_LAGRANGIAN, combustion=V2406_COMBUSTION,
    finite_area=V2406_FINITE_AREA,
    momentum_predictor=V2406_MOMENTUM_PREDICTOR, defaults=V2406_DEFAULTS,
    alpha_controls_general=V2406_ALPHA_CONTROLS_GENERAL, max_alpha_co=V2406_MAX_ALPHA_CO,
    baseline_citations=BASELINE_CITATIONS, multiphase=V2406_MULTIPHASE,
    multi_region_multiphase=V2406_MULTI_REGION_MULTIPHASE,
    no_turbulence_model=V2406_NO_TURBULENCE_MODEL, region_fields=V2406_REGION_FIELDS,
    region_loop=V2406_REGION_LOOP, prescribed_flow=V2406_PRESCRIBED_FLOW,
    phase_fraction_printed=V2406_PHASE_FRACTION_PRINTED, non_flow_families=NON_FLOW_FAMILIES,
    controls=V2406_CONTROLS, step_marker=V2406_STEP_MARKER,
)

#: What a pair with no generated table gets under `solvers.by_pair`: no table, so every lookup
#: answers None (APL-8: "a pair with no generated table answers 'unknown' for every solver and
#: default, never v2406's").
UNKNOWN_TABLES = Tables()


# ------------------------------------------------------------------ tables from a version's scan
#
# TRD APL-15 (T-VER-TABLES-WIRE): a version's tables are built from its own committed scan
# (`tests/fixtures/solvers/<fork>-<version>.json`, `scripts/esi_solvers.py`, VER-21 as amended),
# packaged under `courant/data/` by `scripts/package_data.py` and read from there, never from
# `tests/`. One builder, `_tables_from`, which `tests/unit/test_solver_tables_pair.py` holds to
# building v2406's tables equal to the typed constants above (production keeps the constants).

#: The pairs whose generated tables are packaged (`courant/data/solvers-<fork>-<version>.json`):
#: the one list, which `scripts/package_data.py` imports. v2512 and v2606 since T-VER-TABLES-WIRE;
#: v2412 since T-VER-TABLES-WIRE-V2412; v2312 and v2506 since T-VER-TABLES-WIRE-1B (v2312, v2412
#: and v2506 read, not measured: VER-5.10 still decides their verdicts).
PACKAGED_TABLES: tuple[Pair, ...] = (Pair("esi", "v2312"), Pair("esi", "v2412"),
                                     Pair("esi", "v2506"), Pair("esi", "v2512"),
                                     Pair("esi", "v2606"))

#: The schema each fork's packaged scan is written in (`scripts/esi_solvers.py`).
_TABLE_SCHEMA = {"esi": "esi-solvers/1"}

#: The `Tables` fields the scan does not read, carried from v2406's constants, each with why. A
#: document carries them only when its `against_v2406` lists no solver difference (`_carries`);
#: otherwise they are None and the pair is not whole.
_CARRIED: tuple[str, ...] = (
    "adaptive_default",         # v0.5.0's hand list, which the default `--checks` reads
    "fixed_default",            # v0.5.0's hand list, which the default `--checks` reads
    "steady_default",           # v0.5.0's hand list, which the default `--checks` reads
    "steady",                   # curated: steady by construction, beyond a loop and a ddt
    "not_steady",               # curated: v0.5.0's steady names the sources contradict
    "solenoidal",               # a judgement on each solver's flux, not scanned
    "pimple_convergence",       # OpenFOAM.org's foamRun family, in no ESI scan
    "multi_run",                # OpenFOAM.org's foamMultiRun, in no ESI scan
    "multi_region",             # read from createMeshes.H by hand, not scanned
    "multi_region_multiphase",  # read by hand, not scanned
    "no_turbulence_model",      # read from each solver's directory by hand, not scanned
    "region_fields",            # each region kind's MUST_READ fields, read by hand
    "region_loop",              # each CHT solver's region control files, read by hand
    "step_marker",              # each solver's step line, read from its loop by hand
)

#: What `against_v2406` lists of a solver that differs; any one of them stops the carry.
_SOLVER_DIFFERENCES = ("solvers_added", "solvers_removed", "solvers_changed", "unknown")

#: The time-step files that read `adjustTimeStep` (`honours_adjust_time_step`).
_DELTA_T_FILES = frozenset({"setDeltaT.H", "setMultiRegionDeltaT.H"})


def _carries(doc: dict) -> bool:
    """Whether `doc` may carry v2406's hand-read facts: it is v2406's own (no `against_v2406`),
    or its `against_v2406` lists no solver added, removed, changed or not read."""
    against = doc.get("against_v2406")
    if against is None:
        return True
    return not any(against.get(key) for key in _SOLVER_DIFFERENCES)


def _names_of(section: dict) -> tuple[str, ...]:
    return tuple(x["name"] for x in section["fields"])


#: The sections of a scan's `controls` the time march is read by (APL-16).
_CONTROL_SECTIONS = ("pimpleControl", "simpleControl", "Time")
#: The further facts of a scan's `controls` the march's reading depends on (T-REL-REVIEW-1-0-1
#: X4): which fvSolution dictionary each control reads, and the files that read each keyword.
_CONTROL_DICTIONARIES = "dictionaries"
_CONTROL_READ_IN = ("outerCorrectorResidualControl_read_in", "residualControl_read_in")


def _controls_of(doc: dict) -> dict[str, object]:
    """What APL-16 compares of `doc["controls"]`, as `V2406_CONTROLS` holds it: the three
    sections, each without its `source`; the `dictionaries` each control reads; and the files
    that read `outerCorrectorResidualControl` and `residualControl`, as a sorted tuple."""
    controls = doc["controls"]
    out: dict[str, object] = {section: {k: v for k, v in controls[section].items()
                                        if k != "source"}
                              for section in _CONTROL_SECTIONS}
    out[_CONTROL_DICTIONARIES] = dict(controls[_CONTROL_DICTIONARIES])
    for key in _CONTROL_READ_IN:
        out[key] = tuple(sorted(controls[key]))
    return out


def _families_of(doc: dict) -> dict[str, tuple[str, ...]]:
    """The non-flow families of `doc` (`Tables.non_flow_families`): each family the scan holds,
    by the names it resolved. A family its `against_v2406.open` lists (names the scan could not
    resolve on the pair: not named, passed in by reference), as opposed to one it removed, is not
    whole, so it keeps v2406's templates for that family (`NON_FLOW_FAMILIES`) after its own:
    a film field placed apart from the flow on v2406 is placed so on the pair too
    (T-REL-REVIEW-1-0-1 X3). A family the scan does not hold is not one of the pair's."""
    opened = (doc.get("against_v2406") or {}).get("open") or {}
    out: dict[str, tuple[str, ...]] = {}
    for family, section in doc["families"].items():
        names = _names_of(section)
        if f"families/{family}" in opened:
            names += tuple(n for n in NON_FLOW_FAMILIES.get(family, ()) if n not in names)
        out[family] = names
    return out


def _tables_from(doc: dict) -> Tables:
    """A version's `Tables` from its scan, the committed output of the source scan (v2406's own,
    or `scripts/esi_solvers.py`'s, which never rescans here). Every field the scan reads is computed
    from it, the v2406-relative sets against the v0.5.0 lists (`ADAPTIVE_TIMESTEP_SOLVERS`,
    `FIXED_TIMESTEP_SOLVERS`, `STEADY_SOLVERS`) as the typed v2406 sets are; the `_CARRIED`
    fields are v2406's when `_carries(doc)`, else None. Pure: one document, equal tables."""
    facts: dict[str, dict] = doc["solvers"]
    names = frozenset(facts)
    reads = frozenset(n for n, f in facts.items() if _DELTA_T_FILES & set(f["delta_t"]))
    simple = frozenset(n for n, f in facts.items() if f["time_loop"] == "simple.loop")
    ddt = frozenset(n for n, f in facts.items() if f["fvm_ddt"])
    top = {n: f["dir"].split("/")[0] for n, f in facts.items()}
    defaults = doc["defaults"]
    built = {
        "adaptive": reads - ADAPTIVE_TIMESTEP_SOLVERS,
        "not_adaptive": (ADAPTIVE_TIMESTEP_SOLVERS & names) - reads,
        "fixed": (names - reads) - FIXED_TIMESTEP_SOLVERS,
        "simple_loop": (simple - ddt) - STEADY_SOLVERS,
        "transient_simple_loop": (simple & ddt) - STEADY_SOLVERS,
        "no_simple_loop": (STEADY_SOLVERS & names) - simple,
        "solves": {n: _names_of(f["solves"]) for n, f in facts.items()},
        "solves_open": {n: tuple(f"{r}()" for r in f["solves"]["library"])
                        + tuple(f["solves"]["unresolved"])
                        for n, f in facts.items() if not f["solves"]["complete"]},
        "turbulent": frozenset(n for n, f in facts.items() if f["solves"]["turbulence"]),
        "loop_unread": frozenset(n for n, f in facts.items() if f["loop_unread"] is not None),
        "no_time_loop": frozenset(n for n, f in facts.items() if f["time_loop"] is None),
        "pimple_outer": frozenset(n for n, f in facts.items()
                                  if f["outer_loop"] == "pimple.loop"),
        "lagrangian": frozenset(n for n, d in top.items() if d == "lagrangian"),
        "combustion": frozenset(n for n, d in top.items() if d == "combustion"),
        "finite_area": frozenset(n for n, d in top.items() if d == "finiteArea"),
        "multiphase": frozenset(n for n, d in top.items() if d == "multiphase"),
        "momentum_predictor": {n: f["momentum_predictor"] for n, f in facts.items()
                               if f["momentum_predictor"]},
        "defaults": {k: (REQUIRED if v["required"] else UNBOUNDED if v["default"] is None
                         else v["default"], v["source"])
                     for k, v in defaults["values"].items()},
        "alpha_controls_general": frozenset(n for n, at in defaults["alpha_controls"].items()
                                            if at == _INC + "alphaControls.H"),
        "max_alpha_co": frozenset(defaults["max_alpha_co"]),
        "baseline_citations": dict(defaults["citations"]),
        "prescribed_flow": {n: (f["dictionary"], "frozenFlow", f["at"])
                            for n, f in doc["frozen_flow"]["solvers"].items()},
        "phase_fraction_printed": {n: tuple((line, at) for line, at in lines)
                                   for n, lines in doc["phase_fraction"]["solvers"].items()},
        "non_flow_families": _families_of(doc),
        "controls": _controls_of(doc),
    }
    carried = ({name: getattr(_V2406_TABLES, name) for name in _CARRIED} if _carries(doc)
               else dict.fromkeys(_CARRIED))
    return Tables(**built, **carried)


def _packaged_tables(data_dir: Path) -> dict[tuple[str, str], Tables]:
    """The tables of each pair of `PACKAGED_TABLES`, built from its packaged scan
    (`<data_dir>/solvers-<fork>-<version>.json`). A scan that is missing, not JSON, of another
    schema than its fork's, of another version than its pair's, or that the builder cannot read
    gives that pair no entry, so it answers "not known" (APL-8), never v2406's. Raises nothing."""
    out: dict[tuple[str, str], Tables] = {}
    for pair in PACKAGED_TABLES:
        path = Path(data_dir) / f"solvers-{pair.fork}-{pair.version}.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            if (not isinstance(doc, dict) or doc.get("schema") != _TABLE_SCHEMA.get(pair.fork)
                    or doc.get("version") != pair.version):
                continue
            out[tuple(pair)] = _tables_from(doc)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            continue
    return out


#: The tables generated for each pair, by (fork, version) as `courant.forks.Pair` holds it: v2406's
#: whole (the typed constants), Foundation 12's defaults alone (its solver tables were not read),
#: and each packaged pair's, built from its own scan (`_packaged_tables`, read once at import).
_GENERATED: dict[tuple[str, str], Tables] = {
    ("esi", "v2406"): _V2406_TABLES,
    ("foundation", "12"): Tables(defaults=FOUNDATION_12_DEFAULTS),
    **_packaged_tables(DATA),
}


def _table(pair: Pair | None) -> Tables:
    """The tables `pair` gets: the one place in this module that decides it. Under the default
    (`courant.forks.by_pair` not entered, or entered off) every pair, and None, gets v2406's,
    exactly as before the pair was taken. Under `solvers.by_pair` a pair gets the table
    generated for it (`_GENERATED`), and any other pair, or None, `UNKNOWN_TABLES`."""
    from courant.forks import tables_by_pair

    if not tables_by_pair():
        return _V2406_TABLES
    return _GENERATED.get(tuple(pair), UNKNOWN_TABLES) if pair is not None else UNKNOWN_TABLES


def controls_as_v2406(*, pair: Pair | None) -> bool:
    """Whether the table generated for `pair` records v2406's solution controls
    (`Tables.controls == V2406_CONTROLS`), so that its time march is read as v2406's (TRD
    APL-16). False for None, for a pair with no generated table, and for a table whose `controls`
    is None or differs.

    Read through `_table` under `forks.by_pair(True)`, whatever the caller's mode, so the answer
    does not depend on who asks: the gate under the default and under `--checks 0.8.0`, and the
    envelope writer (`scripts/package_data.py`), read the same membership (as
    `pipeline.parser_for` asks `is_multi_run` under `by_pair(False)`)."""
    from courant import forks

    with forks.by_pair(True):
        t = _table(pair)
    return t.controls is not None and t.controls == V2406_CONTROLS


def _solver_names() -> frozenset[str]:
    """Every name a table knows as a solver, in either mode: the one reading of which programs
    are solvers by name (`_base`, `names_a_solver`). It takes no pair, because it is read before
    any: the log's solver is found by it, and the pair is read from that program's own banner
    (`courant.forks.read`). Read through `_table` with the pair of the tables there are
    (`forks.V2406`, which has its table in both modes); whichever pair asks, a name stays a
    solver's."""
    from courant.forks import V2406

    return _known_set(_table(V2406), "next") or frozenset()


def defaults(*, pair: Pair | None) -> dict[str, tuple[object, str]] | None:
    """`pair`'s unwritten values and where its sources read them (`V2406_DEFAULTS` for v2406,
    `FOUNDATION_12_DEFAULTS` for Foundation 12 under `solvers.by_pair`); None for a pair with no
    table: a default is then not read."""
    return _table(pair).defaults


def momentum_predictor(*, pair: Pair | None) -> dict[str, str] | None:
    """`pair`'s solvers that ask `momentumPredictor`, and the dictionary each reads it from
    (`V2406_MOMENTUM_PREDICTOR` for v2406); None for a pair with no table."""
    return _table(pair).momentum_predictor


def step_marker(solver: str | None, *, pair: Pair | None) -> str | None:
    """TRD VER-36: the words `solver` prints its step with in place of `Time = `
    (`V2406_STEP_MARKER` for v2406), read from `pair`'s tables under `forks.by_pair(True)`
    whoever asks, so a pair with no table, or None, knows none; None for every other solver."""
    from courant import forks

    if not solver:
        return None
    with forks.by_pair(True):
        table = _table(pair).step_marker
    return (table or {}).get(_base(solver))


def prescribed_flow(*, pair: Pair | None) -> dict[str, tuple[str, str, str]] | None:
    """`pair`'s solvers whose own loop skips the momentum and pressure solve on a switch the case
    writes, each with (dictionary, keyword, the guard's file and line) (`V2406_PRESCRIBED_FLOW`
    for v2406, TRD VER-30); None for a pair with no table."""
    return _table(pair).prescribed_flow


def solves_one_linear_equation(solver: str | None, *, pair: Pair | None) -> str | None:
    """The field `solver` (decoration removed, `_base`) solves as its loop's one linear scalar
    equation (`V2406_LINEAR_LAST`, TRD VER-35), or None: for any other solver, no solver, and a
    pair whose table is not v2406's (under `solvers.by_pair` only v2406's pair has it; under the
    default every pair reads v2406's, as every other lookup here)."""
    if not solver or _table(pair) is not _V2406_TABLES:
        return None
    return V2406_LINEAR_LAST.get(_base(solver))


def momentum_unsolved(*, pair: Pair | None) -> dict[str, tuple[str, str]] | None:
    """`pair`'s solvers that ask `momentumPredictor` and solve no matrix of the velocity under
    it, each with (dictionary, the guard's file and line) (`V2406_MOMENTUM_UNSOLVED`, TRD
    VER-43); None, not read, for a pair whose table is not v2406's (under `solvers.by_pair` only
    v2406's pair has it; under the default every pair reads v2406's, as every other lookup
    here), so every velocity is owed there as before."""
    if _table(pair) is not _V2406_TABLES:
        return None
    return dict(V2406_MOMENTUM_UNSOLVED)


def library_fields(*, pair: Pair | None) -> dict[str, tuple[str, ...]] | None:
    """`pair`'s solvers whose own objects solve fields outside their include closure, with those
    fields (`V2406_LIBRARY_FIELDS`, TRD VER-46); None, not read, for a pair whose table is not
    v2406's (under `solvers.by_pair` only v2406's pair has it; under the default every pair reads
    v2406's, as every other lookup here)."""
    if _table(pair) is not _V2406_TABLES:
        return None
    return dict(V2406_LIBRARY_FIELDS)


def selectable_fields(*, pair: Pair | None) -> tuple[str, ...] | None:
    """The field templates a case-selected fvOption, faOption, packing model or run-time-selected
    model of `pair` can solve (`V2406_SELECTABLE_FIELDS`, the library table's `selectable`, TRD
    VER-34 amended); None, not read, for a pair whose table is not v2406's (as `library_fields`)."""
    if _table(pair) is not _V2406_TABLES:
        return None
    return V2406_SELECTABLE_FIELDS


def phase_fraction_printed(*, pair: Pair | None) -> dict[str, tuple[tuple[str, str], ...]] | None:
    """`pair`'s solvers of `prescribed_flow` with the lines each one's own sources print of the
    phase fraction it advects, in the order printed, each with where
    (`V2406_PHASE_FRACTION_PRINTED` for v2406, TRD VER-30); None for a pair with no table."""
    return _table(pair).phase_fraction_printed


def solves(*, pair: Pair | None) -> dict[str, tuple[str, ...]] | None:
    """`pair`'s solvers and the fields each one's own equations solve (`V2406_SOLVES` for v2406,
    which `solved_fields` reads); None for a pair with no table. What the reading check cites as
    the table it read (ADP-12, `forks.answered_by`)."""
    return _table(pair).solves


def solves_open(*, pair: Pair | None) -> dict[str, tuple[str, ...]] | None:
    """`pair`'s solvers that solve some equations in a library not read, and the calls
    (`V2406_SOLVES_OPEN` for v2406); None for a pair with no table."""
    return _table(pair).solves_open


def no_time_loop(*, pair: Pair | None) -> frozenset[str] | None:
    """`pair`'s solvers with no time loop (`V2406_NO_TIME_LOOP` for v2406); None for a pair with
    no table."""
    return _table(pair).no_time_loop


def alpha_controls_general(*, pair: Pair | None) -> frozenset[str] | None:
    """`pair`'s solvers that read the general `alphaControls.H` (`V2406_ALPHA_CONTROLS_GENERAL`
    for v2406); None for a pair with no table."""
    return _table(pair).alpha_controls_general


def max_alpha_co(*, pair: Pair | None) -> frozenset[str] | None:
    """`pair`'s solvers whose sources read `maxAlphaCo` (`V2406_MAX_ALPHA_CO` for v2406); None for
    a pair with no table."""
    return _table(pair).max_alpha_co


def solenoidal_solvers(*, pair: Pair | None) -> frozenset[str] | None:
    """`pair`'s solvers whose volumetric flux is divergence-free (`SOLENOIDAL_SOLVERS`); None for
    a pair with no table."""
    return _table(pair).solenoidal


def pimple_convergence_solvers(*, pair: Pair | None) -> frozenset[str] | None:
    """`pair`'s solvers whose run ends on `PIMPLE/residualControl`
    (`PIMPLE_CONVERGENCE_SOLVERS` for v2406); None for a pair with no table."""
    return _table(pair).pimple_convergence


def baseline_citations(*, pair: Pair | None) -> dict[str, str] | None:
    """Where `pair`'s sources resolve what the baseline compares (`BASELINE_CITATIONS`); None for
    a pair with no table."""
    return _table(pair).baseline_citations


def is_multiphase(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether `solver` reads a list of phases (`V2406_MULTIPHASE` for v2406); None for a pair
    with no table, which the fingerprint reads as an unknown solver (its phase lists are read)
    and `conservation.energy` as a fact not read (it silences nothing)."""
    return _member(solver, _table(pair).multiphase)


def is_multi_region_multiphase(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether `solver`'s fluid regions are Euler phase systems (`V2406_MULTI_REGION_MULTIPHASE`);
    None for a pair with no table."""
    return _member(solver, _table(pair).multi_region_multiphase)


def builds_no_turbulence_model(solver: str | None, *, pair: Pair | None) -> bool | None:
    """Whether `solver` builds no turbulence model (`V2406_NO_TURBULENCE_MODEL`); None for a pair
    with no table, whose turbulence dictionaries are then read as an unknown solver's are."""
    return _member(solver, _table(pair).no_turbulence_model)


def region_fields(solver: str | None, kind: str | None, *,
                  pair: Pair | None) -> tuple[str, ...] | None:
    """The fields a region of `kind` must hold at its start for `solver` (`V2406_REGION_FIELDS`),
    () when the table lists none; None for a pair with no table."""
    table = _table(pair).region_fields
    if table is None:
        return None
    if not solver or not kind:
        return ()
    return table.get((_base(solver), kind), ())


def region_loop(solver: str | None, *, pair: Pair | None) -> str | None:
    """The dictionary `solver` reads a region's correctors from (`V2406_REGION_LOOP`); None for a
    solver it does not list, and for every solver of a pair with no table."""
    table = _table(pair).region_loop
    if table is None or not solver:
        return None
    return table.get(_base(solver))


#: The functions that take no pair, because they read a log or a name and no pair's table:
#: which program a log's Exec lines ran (`solver_exec`, `exec_lines`, and `run_solver`, which
#: falls back to a hint and the deck's `application`), whether a program is a solver
#: (`names_a_solver`), a command's executable (`_base`, `same_solver`), or a template's match
#: (`names_field`). Each is read before any pair (the log's solver is how the banner the pair
#: comes from is found); those that need the known solver names read them through
#: `_solver_names` alone.
PAIR_FREE = frozenset({"solver_exec", "exec_lines", "same_solver", "_base", "names_field",
                       "names_a_solver", "judged_exec", "run_solver"})

#: The pair-taking predicates that answer the same in every mode (`forks.by_pair` on or off),
#: because each asks whether a pair's own generated table is shown equal to v2406's in one part,
#: and so is not a lookup that falls back to v2406's tables under the default or to "not known"
#: under `by_pair`. Each returns a bool, never None, and answers False, never True, wherever
#: the equality is not shown: for None, a pair with no generated table, and a table that lacks
#: or differs in that part. False there reads no more than today (`controls_as_v2406`: no time
#: march past a steady one, APL-16). The enumeration of lookups in `test_tables_by_pair` and
#: `test_solver_tables_pair` skips these; `test_fingerprint_march_pair` pins the set.
MODE_FREE = frozenset({"controls_as_v2406"})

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


def solved_fields(solver: str | None, checks: str = "default", *,
                  pair: Pair | None) -> SolvedFields | None:
    """The fields `solver` (decoration removed, `_base`) solves; None for a solver v2406 does not
    build (a custom solver, OpenFOAM.org's `foamRun`): its equations were not read; None for
    every solver of a pair with no table. Under `reader.library_fields` (TRD VER-46, behind
    `--checks next`) its fields are the generated ones followed by those its own objects solve
    in a library (`library_fields`) that are not among them already; `complete`, `open_by` and
    `turbulence` are the same either way. The one place the two are joined, so `residual_kind`,
    `convergence.residual_scope` and the reading check read one answer."""
    t = _table(pair)
    if not solver or not _read(t, "solves", "solves_open", "turbulent"):
        return None
    base = _base(solver)
    if base not in t.solves:
        return None
    open_by = t.solves_open.get(base, ())
    fields = t.solves[base]
    if _library_fields_on(checks):
        extra = (library_fields(pair=pair) or {}).get(base, ())
        fields = fields + tuple(f for f in dict.fromkeys(extra) if f not in fields)
    return SolvedFields(base, fields, not open_by, open_by, base in t.turbulent)


def _library_fields_on(checks: str) -> bool:
    from courant.verify.checks import READER_LIBRARY_FIELDS, enabled

    return enabled(READER_LIBRARY_FIELDS, checks)


_PLACEHOLDER = re.compile(r"(\{\w+\}|\[|\])")
#: The names `{energy}` stands for: the thermo's `he()`, v2406's `ha`, `ea`, `h` or `e`, in the
#: order the template's alternation tries them (`_template_regex`). The one list: the coupled
#: energy solve's lookup over every region reads it too (`convergence._coupled_keys`, VER-44).
ENERGY_NAMES = ("ha", "ea", "h", "e")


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
            out.append("(?:" + "|".join(ENERGY_NAMES) + ")")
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


def residual_kind(solver: str | None, name: str, *, pair: Pair | None, phases=None,
                  species=None, region_families=(), checks: str = "default") -> str:
    """What the log's `Solving for <name>` is, for `solver`: `SOLVED` (a field its own equations
    solve), `TURBULENCE` (a field of a turbulence model it corrects), a family of
    `NON_FLOW_FAMILIES` (an `UNAMBIGUOUS_FAMILIES` one on any solver; a `REGION_FAMILIES` one
    only when named in `region_families`, the region models the case is known to hold),
    `UNDETERMINED` (it could be a specie, and the case's species were not given), or `UNKNOWN`
    (none of these, or a solver not read). A name the solver's own set names comes first, so
    `rho` is fireFoam's own and not its pyrolysis region's. `checks` is the `--checks` mode
    `solved_fields` reads the solver's own set in (VER-46)."""
    fields = solved_fields(solver, checks, pair=pair)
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
    for family, templates in (_table(pair).non_flow_families or {}).items():
        if family in REGION_FAMILIES and family not in region_families:
            continue
        for template in templates:
            if "{specie}" in template and species is None:
                continue
            if names_field(template, name, phases, species):
                return family
    return UNDETERMINED if undecided else UNKNOWN


def is_flow_residual(solver: str | None, name: str, *, pair: Pair | None, phases=None,
                     species=None, region_families=(), checks: str = "default") -> bool | None:
    """Whether `Solving for <name>` is a residual of the flow `solver` solves (its own fields, or
    its turbulence model's). True or False only on a positive reading: False for a name of a
    non-flow family (`residual_kind`). None for everything the tables do not place: a solver not
    read, a name not in its set (a set a library leaves open, a function object's field), a name
    that could be a specie. A miss is never "not the flow's" (APL-7 reads None as a reading
    incomplete)."""
    kind = residual_kind(solver, name, pair=pair, phases=phases, species=species,
                         region_families=region_families, checks=checks)
    if kind in (SOLVED, TURBULENCE):
        return True
    if kind in NON_FLOW_FAMILIES:
        return False
    return None


def stops_on(solver: str | None, *, pair: Pair | None) -> frozenset[str] | None:
    """The criteria that end a run of `solver`. For a v2406 solver, as its source has them:
    `END_TIME` for every solver with a time loop (`Time::run`), and `SIMPLE_RESIDUAL_CONTROL` for
    those that loop on `simple.loop()`; the empty set for one with no time loop (potentialFoam
    ends after its own fixed iterations); None for one whose loop ends on a library object's own
    condition (`V2406_LOOP_UNREAD`). For OpenFOAM.org's `foamRun` and `foamMultiRun`
    (`PIMPLE_CONVERGENCE_SOLVERS`), `END_TIME` and `PIMPLE_RESIDUAL_CONTROL`. The residual
    criterion is always `residual_control_loop`'s, the one reading of that fact. None for any
    other solver, and for every solver of a pair with no table.

    For a solver of the pair's own, both rules are read from the pair's own `controls` (APL-16),
    the facts `controls_as_v2406` compares, so that the fingerprint's march and this contract
    never read two different stopping rules: `END_TIME` only where `Time.run_ends_at_endTime`,
    the residual criterion only where `simpleControl.loop_ends_run`; None, "not known", for one
    that loops on `pimple.loop()` where `pimpleControl.loop_ends_run` (a run-level PIMPLE
    criterion `residual_control_loop` does not attribute), and for every solver of a table with
    no `controls`."""
    t = _table(pair)
    if not solver or not _read(t, "solves", "loop_unread", "no_time_loop", "pimple_convergence",
                               "pimple_outer", "controls"):
        return None
    base = _base(solver)
    loop = residual_control_loop(base, pair=pair)
    if base in t.solves:
        if base in t.loop_unread:
            return None
        if base in t.pimple_outer and t.controls["pimpleControl"]["loop_ends_run"]:
            return None
        ends_at_end_time = t.controls["Time"]["run_ends_at_endTime"]
        criteria = set() if base in t.no_time_loop or not ends_at_end_time else {END_TIME}
        if loop == "SIMPLE" and not t.controls["simpleControl"]["loop_ends_run"]:
            loop = None
    elif base in t.pimple_convergence:
        criteria = {END_TIME}
    else:
        return None
    if loop:
        criteria.add(f"{loop}/residualControl")
    return frozenset(criteria)


def outer_stops_on(solver: str | None, *, pair: Pair | None) -> frozenset[str] | None:
    """The criteria that end the outer-corrector loop of a time step of `solver`, and not the
    run: `PIMPLE_RESIDUAL_CONTROL` for a solver that loops on `pimple.loop()`
    (`pimpleControl::loop`), where the pair's own `controls` say that loop ends the outer
    correctors (`pimpleControl.loop_ends_outer_correctors`, APL-16). None for a solver v2406 does
    not build, and for every solver of a pair with no table or a table with no `controls`."""
    t = _table(pair)
    if (not solver or not _read(t, "solves", "pimple_outer", "controls")
            or _base(solver) not in t.solves):
        return None
    ends_outer = t.controls["pimpleControl"]["loop_ends_outer_correctors"]
    return frozenset({PIMPLE_RESIDUAL_CONTROL} if ends_outer and _base(solver) in t.pimple_outer
                     else ())


def stops_on_criterion(solver: str | None, criterion: str, *,
                       pair: Pair | None) -> bool | None:
    """Whether a run of `solver` ends when `criterion` (`END_TIME`, `SIMPLE_RESIDUAL_CONTROL`,
    `PIMPLE_RESIDUAL_CONTROL`) is met: a contract the run is held to (APL-1's `contract`). None
    for a solver v2406 does not build."""
    criteria = stops_on(solver, pair=pair)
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
    """Whether `program` is a solver: one the capability tables name (`_solver_names`) or, by
    OpenFOAM's naming of its solvers, a program whose name ends in `Foam` (a custom or in-house
    solver, as `_base` reads one). A utility (blockMesh, decomposePar, postProcess, setFields)
    is not. Read before any pair (`PAIR_FREE`)."""
    if not program:
        return False
    return program in _solver_names() or (program.endswith("Foam")
                                          and program not in _LAUNCHERS)


def judged_exec(execs: list[Exec]) -> int | None:
    """The index, in `execs` (`exec_lines`), of the solver section judged of a log written by
    several applications: the last `Exec :` line naming a solver (`names_a_solver`) run without
    `-postProcess`. None when none does. The one rule: `log.by_content`'s cut
    (`courant.cli.tail.solver_section`) and the banner that decides a several-banner log's pair
    (`courant.forks.banners`) both read it."""
    return next((k for k in range(len(execs) - 1, -1, -1)
                 if names_a_solver(execs[k].program) and "-postProcess" not in execs[k].args),
                None)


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
    # Which program ran is read before any pair: the banner the pair is read from is that
    # program's own (`courant.forks.read`), so `names_a_solver` takes none.
    ex = next((e for e in reversed(exec_lines(log_text)) if names_a_solver(e.program)), None)
    if log_text is not None:
        _LAST_SOLVER_EXEC = (log_text, ex)
    return ex


def run_solver(log_text: str | None, hint: str | None = None,
               application: str | None = None) -> str | None:
    """The solver a verdict names (`run.solver`): the log's (`solver_exec`), else the caller's
    hint (a run record's solver), else the deck's `application` (`system/controlDict`). The one
    rule: the verdict's (`courant.verify.pipeline._solver`) and the case reader's finite-area
    read (`_foam_reader.read_case_config(area=)`, TRD APL-17 as amended 18 Dec 2026) ask it, so
    a log written with `-noBanner` (no Exec line) is read by the same solver in both."""
    ex = solver_exec(log_text)
    if ex is not None:
        return ex.program
    if hint:
        return hint
    return str(application) if application else None


#: The last log `solver_exec` read, and its answer (perf-070). One verify asks it of the same log
#: string several times (the pipeline's `run.solver`, the mesh and Reynolds readers, conformance),
#: and each asking scanned the whole log (research/notes/perf-070/REPORT.md). The entry holds the
#: string itself, so `is` names that very object and never a new one at a reused address; a
#: string cannot change, and `Exec` is frozen, so the answer is the one a new scan would give. The
#: cost: a long-lived process (the MCP server, `courant watch`) keeps the last log it read alive
#: until it reads another. A test that patches the solver tables must use a new string.
_LAST_SOLVER_EXEC: tuple[str, Exec | None] | None = None
