"""Every check that can enter a verdict, with its kind (TRD APL-1; the applicability spec
D1 and §4).

Data, and nothing that decides. Building this registry changes no verdict: no module of the gate
reads it yet. T-APPLIES-1 (APL-3, APL-4) attaches `applies(fingerprint)` to each entry and makes
VER-5.3 and VER-5.4 count only what may decide.

The four kinds (D1):
- `law`: holds of every sound run under the conditions it names. It decides wherever they hold.
- `contract`: the run against a criterion that binds it: a stopping criterion the solver's own
  source stops on (`residualControl` under `simpleControl::loop`, v2406
  `src/finiteVolume/cfdTools/general/solutionControl/simpleControl/simpleControl.C` lines 136
  to 161, as `courant.verification.convergence.sets_bar` cites it), and the specification
  (VER-5.7 to 5.9). It decides wherever the criterion is written and read.
- `practice`: everything else, a threshold from experience or a target the solver does not
  guarantee (a `maxCo` is the time-step controller's target, not a contract). It decides only
  inside a measured domain, so each names the committed measurement that covers it, or None.
- `reader_limitation`: Courant's own inability to read an input. It decides nothing
  (`policy.READER_LIMITATIONS`, INV-3).

An entry's id is the code a verdict reason carries. Three forms:
- `cfl.max`: one id, one kind.
- `bounding.<field>`: a family of ids, one per name a checker writes in place of `<field>`
  (`entry_for` matches it). A specification's items are one family, `conformance.<item>`.
- `residual.not_converged@own`: one id judged against more than one bar in one check. Each bar is
  its own entry, because the kinds differ. `BAR_EVIDENCE` says, for each such id, how the
  pipeline will know which bar a given result used; nothing reads it yet.

`applies` is a field with a default, so T-APPLIES-1 can attach a predicate to every entry
(`dataclasses.replace`) without rewriting one. G-UNIT-KINDS (`tests/unit/test_kinds.py`) scans
`courant/` for every id a check can raise and fails on one with no entry, on an entry naming no
id that is raised, and on a practice entry whose domain names no committed measurement.

Imports the standard library only, and does nothing on import.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

LAW, CONTRACT, PRACTICE, READER_LIMITATION = "law", "contract", "practice", "reader_limitation"
#: The closed set of kinds (D1).
KINDS = (LAW, CONTRACT, PRACTICE, READER_LIMITATION)

#: Where a code is raised: the module, and the kind of verdict reason it becomes
#: (`courant.verify.schema.Reason.kind`).
FINDING = "courant/diagnosis/checkers.py"          # Reason.kind "finding"
CHECK = "courant/verification/checks.py"           # Reason.kind "check"
PIPELINE = "courant/verify/pipeline.py"            # Reason.kind "event" and "conformance"
#: The field checks: no Reason (see `enters_reasons`). Their module is not part of the
#: open-source gate, so it is named here and not given by path (G-UNIT-KINDS holds the name to
#: the module that raises their ids).
FIELD_CHECK = "the field checks"

#: The bars of a check judged against more than one in one id (the suffix after `@`).
BARS = {
    "own": "the case's own criterion: its residualControl tolerance, or its maxCo with the "
           "controller's slack",
    "default": "Courant's own bar where the case declares none it can be held to: the flat "
               "residual target 1e-3, or the textbook Courant limit of 1",
    "stability": "a time-accurate run judged on stability (climbing, or the Courant number "
                 "settled above its limit) rather than on a residual bar",
    "absurd": "a time-accurate run whose peak Courant number is above COURANT_ABSURD (1e4)",
    "steady": "a steady solve (the fingerprint's time march `steady`) held to the flat residual "
              "target: a law there, because an unconverged steady solve has no answer (TRD "
              "APL-3, amended by S, 25 Nov 2026)",
}

#: The domain every practice check that ran on RM-35 version 2's healthy runs was measured in:
#: the seven certification families (`certification/corpus`; RM-35 v2's `by_family`). APL-6
#: replaces this name with their fingerprints (`courant/data/envelope.json`).
CERTIFICATION_FAMILIES = "the seven certification families"

#: Committed measurements. A study is cited by its pre-registered id (RRD), not by the path of
#: its result file, which is not part of the open-source gate; G-UNIT-KINDS holds each id to its
#: committed result. RM-35 v2's and RM-39's numbers are published in RESULTS.md ("At scale:
#: Courant-10K", "Shipped tutorials Courant was never built on").
RM35 = "RRD RM-35 v2"                              # 609 healthy runs, 7 families, 14 Oct 2026
CERT = "certification/RESULTS.json"                # 36 scenarios, 8 healthy, 17 Nov 2026
RM37 = "RRD RM-37"                                 # VER-18's boundary mass balance
RM38 = "RRD RM-38"                                 # VER-22's wall heat balance
RM39 = "RRD RM-39"                                 # 40 unseen tutorials (not a domain)
#: The studies above, by id.
STUDIES = (RM35, RM37, RM38, RM39)
#: B3's runs (R-VER-14): what a rule of practice rests on, besides its own matrix, on a pair
#: other than ESI v2406, cited in the envelope only for a pair whose block the study's
#: committed record holds (T-VER-ENVELOPE holds each citation to that record). Not in STUDIES
#: until that record is committed.
RM21 = "RRD RM-21 v2"
#: The pre-run scan of the shipped tutorial decks, RM-40's held-out decks left out (the counts
#: are spec-applicability.md §1's).
SCAN = "research/notes/tutorial-coverage/scan.json"

_SEEN = (RM35, CERT)

#: The kinds of verdict reason that come from no check, and why they have no entry.
NOT_CHECKS = {
    "insufficient.<rule>": "GATE-4: an insufficient verdict's reason restates the rule that "
                           "decided it (`sentences.INSUFFICIENT`, `verdict2.insufficient_reason`); "
                           "no check raises it",
    "CONV.<code>": "the convergence block's findings (`courant.converge`) are reported beside the "
                   "verdict and become no reason (CONV-12; VER-5.4b is off)",
}


@dataclass(frozen=True)
class Entry:
    """One check, or one bar of one check, that can become a verdict reason."""

    id: str                     # the reason code; `<name>` a family, `@bar` a bar
    kind: str                   # one of KINDS
    states: str                 # what it states, in one sentence
    raised_by: str              # the module that raises it
    #: law and contract: the conditions under which it holds. None for the other two kinds.
    conditions: str | None = None
    #: practice: the domain it was measured in (`CERTIFICATION_FAMILIES`), or None if none.
    domain: str | None = None
    #: The committed measurements that measured it (a practice entry's domain, a law's
    #: tolerance): a study by its id (`STUDIES`) or a committed results file.
    measured_in: tuple[str, ...] = ()
    #: Known false alarms on record, each with its source.
    false_alarms: tuple[str, ...] = ()
    #: Whether a result of it can be a verdict reason today. False for a check that is always
    #: INFO, or that no verdict path calls.
    enters_reasons: bool = True
    #: An advisory only: it is listed and never decides (TRD VER-30; the review of 70e0cadd).
    #: `applicability.applies` honours it before anything else (before the entry's own condition,
    #: the envelope, an envelope not read and its kind), so a result of it never rejects, caps
    #: no verdict (`applicability.capped`), marks no grade and is no reason, in zone 1, in zone 2,
    #: with the envelope unreadable and, in the pipeline, without the applicability decision. Its
    #: why is `applicability.ADVISORY_ONLY`. True only for an entry with no measured rule.
    advisory_only: bool = False
    note: str | None = None
    #: APL-3, attached by T-APPLIES-1: fingerprint -> (applies, why). None until then.
    applies: Callable[[object], tuple[bool, str]] | None = field(
        default=None, compare=False, repr=False)

    @property
    def code(self) -> str:
        """The reason code without its bar: `residual.not_converged@own` -> `residual.not_converged`."""
        return self.id.split("@", 1)[0]

    @property
    def bar(self) -> str | None:
        return self.id.split("@", 1)[1] if "@" in self.id else None

    @property
    def is_family(self) -> bool:
        return "<" in self.id


def _law(id, states, raised_by, conditions, **kw) -> Entry:
    return Entry(id, LAW, states, raised_by, conditions=conditions, **kw)


def _contract(id, states, raised_by, conditions, **kw) -> Entry:
    return Entry(id, CONTRACT, states, raised_by, conditions=conditions, **kw)


def _practice(id, states, raised_by, *, measured=_SEEN, **kw) -> Entry:
    return Entry(id, PRACTICE, states, raised_by,
                 domain=CERTIFICATION_FAMILIES if measured else None, measured_in=measured, **kw)


def _reader(id, states, raised_by, **kw) -> Entry:
    return Entry(id, READER_LIMITATION, states, raised_by, **kw)


_ALWAYS = "every run: a sound run has none"
#: TRD APL-3, amended by S, 25 Nov 2026: where the flat residual bar is a law.
_STEADY_LAW = ("a steady solve: the fingerprint's `time_marching` is `steady` (APL-2, the fact the "
               "coverage prints as \"time marching steady\"; `applicability._steady`), inside "
               "the measured envelope or outside it. Not a pseudo-steady march, local time "
               "stepping, a transient run or an unread march, where the flat bar is "
               "@default, a rule of practice")
_RM35_HOTROOM = (f"{RM35}: 4 of 87 healthy hotRoom draws rejected on VER-13's limit (cfl.max, "
                 "cfl.climbing and convergence.residual together)")
_RM35_PITZ = (f"{RM35}: 30 of 87 healthy pitzDaily draws rejected on late epsilon clipping "
              "(bounds.turbulence and bounding.epsilon together)")
#: Why the Courant number checks other than the absurd number stay practice (review B1).
_NOT_ABSURD = ("practice, not the absurd-number law, at either severity: CRITICAL is 5 times "
               "the run's limit, and implicit transient runs sit at 5 to 50 on purpose (RM-39's "
               "healthy sloshingCylinder 45.7, waterChannel 13.4, electrostaticDeposition 8.11 "
               "were CRITICAL); a peak above COURANT_ABSURD is convergence.residual@absurd, one "
               "definition (`solve_converged`), not a second entry here")
#: The case's own residual bar, as a contract (review B2, M3).
_OWN_RESIDUAL = ("a solver that stops the run on residualControl: `simpleControl::loop`, or "
                 "any other solver only where APL-8's generated table (T-SOLVER-TABLES-2) says "
                 "its residualControl ends the run (a PIMPLE or local-time-stepping run's "
                 "controls its outer correctors); the field's tolerance read certainly, not "
                 "through a keyword the matcher does not evaluate; and setting its bar: under "
                 "next (VER-16c) a tolerance below 1e-3 is floored to the flat 1e-3, and that "
                 "field is @default, its tolerance a note and never a reason; the bar is "
                 "capped at 1e-2")
_RM39_DEFAULT_CO = (f"{RM39}: 7 runs (sloshingCylinder, TJunctionAverage, waterChannel, "
                    "TJunctionFan, electrostaticDeposition with a maxCo of 2 to 10 and one outer "
                    "corrector; hotRoomWithThermalShell and squareBendLiq on a fixed step), and "
                    "angledDuct, a pseudo-steady march read as time-accurate")

REGISTRY: tuple[Entry, ...] = (
    # ---- the run did not complete, or went non-finite --------------------------------------
    _law("run.crash", "The solver did not complete: a fatal error, a signal or a non-zero exit "
         "code given with the log.", PIPELINE, _ALWAYS),
    _law("run.divergence", "A field's residual became NaN or infinite.", PIPELINE, _ALWAYS),
    _law("crash.fatal", "The solver crashed and no known fatal signature names why.", FINDING,
         _ALWAYS),
    _law("crash.missing_dict", "The solver crashed on a dictionary entry or file it needed and "
         "did not find.", FINDING, _ALWAYS),
    _law("crash.decomp_mismatch", "The solver crashed because the decomposition did not match "
         "the processor directories.", FINDING, _ALWAYS),
    _law("crash.negative_volume", "The mesher or solver crashed on a cell of zero or negative "
         "volume (an inside-out block).", FINDING, _ALWAYS),
    _law("residual.nan", "A field's residual became NaN or infinite.", FINDING, _ALWAYS),
    _law("completion.crash", "The run did not complete without crashing.", CHECK, _ALWAYS),
    _law("stability.divergence", "No residual became NaN or infinite.", CHECK, _ALWAYS),
    _law("conservation.continuity", "The cumulative continuity error the log prints is finite; "
         "its size is reported and not graded (dimensional and cumulative).", CHECK,
         _ALWAYS + " (it decides only on a non-finite number, which no mass source makes; "
         "so it needs no source condition, unlike the balances below)"),
    _law("bounds.plausibility", "No solution field holds NaN or infinity, and k, epsilon, omega "
         "and T are not negative.", CHECK,
         "every run that wrote these fields; T in kelvin; under next a minimum within round-off "
         "of the field's range is not negative (VPA-CHK-2)"),
    _law("bounds.phase_fraction", "No number a prescribed flow's log prints of the phase "
         "fraction it advects is NaN or infinite (MAJOR otherwise).", CHECK,
         "a run whose flow is prescribed, so the advection is its whole solve (TRD VER-30, "
         "`reading.prescribed_flow`: the solver's own loop skips its momentum and pressure "
         "solve on a switch the case writes on, read from the generated solver tables, and no "
         "step of the log solves its pressure or velocity), and the steps of any other run of "
         "such a solver whose log shows them frozen (no residual of its pressure or velocity, "
         "whatever the switch reads at the end: `reading.frozen_phase_fraction`), under "
         "reader.prescribed_flow, by default from 1.1.0. A phase "
         "fraction is a volume share, finite by its definition: every number on the lines the "
         "generated table for the run's pair says the solver prints "
         "(`solvers.phase_fraction_printed`: the "
         "Phase-1 line's domain fraction, Min and Max; isoAdvection's bounding line's min and "
         "max; each such line of every step, one per subcycle where the advection "
         "subcycles, but a Phase-1 line the log shows to be an implicit predictor's print, "
         "whose nearest earlier line is a linear solver's residual of the field it names: "
         "`reading.phase_fraction`), "
         "each read by a strict reader (a number it does not read is not read, never "
         "finite: the reading check owes its line). Nothing else is this law's: a printed "
         "value outside [0, 1] is judged by no measured rule, so the reading check owes it "
         "(`reading.phase_fraction_out_of_bounds`: never an accept, never a reject; a "
         "law-based reject on a clipped run waits for a measurement)"),
    _practice("bounds.phase_fraction_overshoot", "The phase fraction isoAdvection advects on a "
              "prescribed flow strays outside [0, 1] before any clipping (its bounding line, "
              "isoAdvectionTemplates.C:457) by more than 1e-2 (MINOR at most: an advisory).",
              CHECK, measured=(), advisory_only=True,
              note=("an advisory, not a measurement: one hundredth of the range, chosen above "
                    "the largest overshoot of RRD RM-40's four healthy frozen-flow "
                    "disc-advection tutorials (3.88e-3), four runs of one kind of case. It "
                    "names no measured domain and is graded MINOR at most, so it never rejects "
                    "and caps no verdict, in zone 1, in zone 2, without the applicability "
                    "decision, and with the envelope unreadable (where every other check "
                    "decides): it is advisory_only (applicability.ADVISORY_ONLY), so it is "
                    "listed and marks no grade; under reader.prescribed_flow, by default from "
                    "1.1.0")),
    _law("mesh.negative_volume", "checkMesh found cells of negative volume.", FINDING,
         "every mesh: a finite-volume cell has positive volume"),
    # ---- balances --------------------------------------------------------------------------
    _law("conservation.mass_flux", "The net flux through the domain's boundary is within 1e-3 "
         "of the flux into it (MAJOR past 1e-2).", CHECK,
         "a run that must balance: steady, or a solver that keeps the volume flux "
         "divergence-free, on a fixed domain whose phi was read (`_balance_not_owed` skips "
         "every other run); with no mass source the boundary does not carry: a mass, volume or "
         "phase-change source in fvOptions or fvModels (the field reader skips those, "
         "`_fluid_reader._flux_sources`), or a solver whose Lagrangian cloud exchanges mass "
         "with the flow, which the checker does not test today, so T-APPLIES-1 must; not "
         "established across cyclicACMI or a moving mesh",
         measured_in=(RM37,),
         false_alarms=((f"{RM39}: TJunctionSwitching, 1.5% out across switching cyclicACMI "
                       "interfaces, not decided (its phi was not kept)"),)),
    _law("conservation.energy", "A steady run's net wall heat flux is within 1e-3 of the heat "
         "in (MAJOR past 1e-2).", CHECK,
         "a steady run whose wallHeatFlux function object wrote its integrals, each judged "
         "region closed to flow; with no heat source the walls do not carry: fvOptions or "
         "fvModels, an MRF zone or SRF frame, a radiation model (the heat reader skips those, "
         "`_heat_reader._source_or_radiation`), or a reaction or combustion heat release, "
         "phase change, or a Lagrangian cloud's heat exchange, which the checker does not test "
         "today, so T-APPLIES-1 must; behind --checks next (conservation.energy.wallheatflux)",
         measured_in=(RM38,)),
    _law("field.mass_imbalance", "Per-cell net volume flux, at the 99th percentile, is within "
         "1e-3 of the cell's total flux.", FIELD_CHECK,
         "an incompressible flow (a divergence-free velocity) with no mass source (fvOptions, "
         "fvModels, phase change, a Lagrangian cloud's evaporation); its thresholds are "
         "provisional (RRD RM-04 not run)", enters_reasons=False,
         note=f"no verdict path calls {FIELD_CHECK}"),
    _law("field.bounded.<field>", "A bounded field stays in its physical bounds: k, epsilon and "
         "nut not negative, omega and T positive, a phase fraction in [0, 1].", FIELD_CHECK,
         "every run that wrote the field", enters_reasons=False,
         note=f"no verdict path calls {FIELD_CHECK}"),
    _law("field.wall_no_slip", "The velocity on a wall is zero to within 1% of the reference "
         "speed.", FIELD_CHECK,
         "a static no-slip wall; a moving or slip wall does not hold it; thresholds "
         "provisional (RRD RM-04 not run)", enters_reasons=False,
         note=f"no verdict path calls {FIELD_CHECK}"),
    # ---- a self-contradictory deck ----------------------------------------------------------
    _law("bc.overconstrained", "A patch fixes both the pressure the solver solves and the "
         "velocity, so the pressure-velocity coupling is over-constrained.", FINDING,
         "an incompressible or subsonic flow (a supersonic inlet rightly fixes both); the "
         "checker does not test this condition today",
         false_alarms=((f"{SCAN}: 1 of 444 shipped decks before a run "
                       "(spec-applicability.md §1)"),)),
    # ---- contracts: the case's own stopping criterion ---------------------------------------
    _contract("residual.not_converged@own", "Some field held to its own residualControl "
              "tolerance, certainly read and setting its bar, did not meet it, whichever field "
              "decides the sentence.", FINDING,
              _OWN_RESIDUAL,
              note=(f"{RM39}: windAroundBuildings, p 1.3e-2 against its own 1e-4: a catch under "
                    "the default; under next the floor holds p to 1e-3, so it is @default there")),
    _contract("convergence.residual@own", "Some field held to its own residualControl "
              "tolerance, certainly read and setting its bar, did not meet it (MINOR, MAJOR "
              "past 1e-2).", CHECK,
              _OWN_RESIDUAL,
              note=(f"{RM39}: windAroundBuildings, MAJOR: a catch under the default; @default "
                    "under next, as residual.not_converged@own")),
    # ---- contracts: the specification (VER-5.7 to 5.9) ---------------------------------------
    _contract("conformance.<item>", "A value the task specification names does not match the "
              "case (VER-5.7).", PIPELINE,
              "a specification is given; one a model extracted and nobody confirmed gives "
              "insufficient, never reject (VER-5.12)"),
    _contract("conformance.qoi.<item>", "A quantity of interest the run wrote lies outside the "
              "reference the task specification declares (SPEC-14, VER-5.7).", PIPELINE,
              "a specification that declares the quantity, locked before the run and matching "
              "its lock, under --checks next (`spec.qoi`); the quantity read from this run's "
              "postProcessing/ output"),
    _contract("conformance.spec_changed", "The specification is not the one locked before the "
              "run (VER-5.8).", PIPELINE, "a specification and a locked hash are given"),
    _contract("conformance.spec_invalid", "The specification is impossible in itself (SPEC-9, "
              "VER-5.11).", PIPELINE, "a specification is given"),
    # ---- practice: the Courant number --------------------------------------------------------
    _practice("cfl.max@own", "The Courant number, over the final fifth of the run, stayed above "
              "the case's own maxCo times the controller's slack of 1.35.", FINDING,
              false_alarms=(f"{RM39}: sloshingTank2D3DoF, 0.692 against 0.675 on a moving mesh",),
              note=_NOT_ABSURD),
    _practice("cfl.max@default", "The Courant number, over the final fifth of the run, stayed "
              "above the stability limit of 1, or 1.35 where a declared maxCo above 1 has one "
              "outer corrector.", FINDING,
              false_alarms=(_RM35_HOTROOM, _RM39_DEFAULT_CO), note=_NOT_ABSURD),
    # One bar: it is raised only when the step is not adapted (`_adaptive_is_off`, or no case
    # read), and then `courant_limit` gives the stability limit of 1, never a maxCo.
    _practice("cfl.climbing", "On a step that is not adapted, the Courant number rose past three "
              "times its first reading and past the stability limit of 1, and stayed above it "
              "over the final fifth of the run (WARN; INFO if it came back down).", FINDING,
              false_alarms=(_RM35_HOTROOM, (f"{RM39}: hotRoomWithThermalShell, squareBendLiq, "
                            "angledDuct"))),
    _practice("cfl.absurd_at_start", "The first Courant number the checks read is above 5. On "
              "an adaptive run it was computed after the step was cut (setInitialDeltaT.H's "
              "pre-loop line is overwritten before the first `Time =`, in both modes, as in "
              "0.7.1), so the initial field is judged only on a fixed-step run: a known gap, "
              "P-INITIAL-FIELD-BOUND.",
              FINDING, false_alarms=((f"{RM39}: angledDuct, 5.37e3 on 1 s steps of a "
                                     "pseudo-steady march"),),
              note=("practice, not the absurd-number law: its bar is 5, five times the "
                    "stability limit, which implicit transient runs exceed on purpose; a first "
                    "step above COURANT_ABSURD is a peak above it, which "
                    "convergence.residual@absurd carries on a time-accurate run")),
    _practice("initial_field.bound", "On a run that adjusts its time step, the largest |U| of "
              "the starting field the solver read is above 10 times the largest speed the case "
              "imposes on its boundary (its fixed and freestream velocities, the speed its fixed "
              "pressures can drive); CRITICAL past 100 times. Behind --checks next (TRD VER-31).",
              "courant/verification/initial_field.py", measured=(),
              note=("not measured: the multiple is set from the committed case directories (none "
                    "of 21 raises it, the 15 judged at 1 or below; T-GATE-INITFIELD's "
                    "work order), so it decides on no kind of case: an advisory in zone "
                    "1, a cap on a provisional accept in zone 2 (D5); a run that adapts its step "
                    "is the gap cfl.absurd_at_start leaves (P-INITIAL-FIELD-BOUND)")),
    # ---- practice: residuals -----------------------------------------------------------------
    _practice("convergence.residual@default", "Every field's final residual is within the flat "
              "target of 1e-3; MAJOR past 1e-2.", CHECK,
              false_alarms=((f"{RM39}: angledDuctLTS, 7.9e-3, MINOR (defensible by the reading of "
                            "RM-39)"),)),
    _law("convergence.residual@absurd", "The peak Courant number of a time-accurate run is "
         "above COURANT_ABSURD (1e4): no solution with a meaning crosses ten thousand cells in "
         "a step, whatever its residuals say.", CHECK,
         "a time-accurate run (`judged_on_the_bar` False): not a steady solve, not local time "
         "stepping; a pseudo-steady march under outer correctors with residualControl (APL-2's "
         "`pseudo_steady`) is held to it unless it reached a steady state, every flow field's "
         "last first-solve residual within its steady bar (`applicability._absurd`, "
         "`_march_reached_steady`: writing a residualControl it never meets silences nothing; "
         "RM-39's angledDuct converged and is outside); and a run with its case read: with "
         "none the check takes the residual bar and the number is not asked",
         false_alarms=((f"{RM39}: angledDuct, 1.69e4 on 1 s steps of a pseudo-steady march, "
                        "outside the condition"),),
         note=("the deltaT x100 cavity of convergence.py's docstring (Co 4.6e30, residuals "
               "finite, exit 0) breaks no other law: no crash or NaN, the continuity error "
               "finite, no k, epsilon, omega or T for bounds.plausibility, a closed domain for "
               "conservation.mass_flux")),
    _law("convergence.residual@steady", "A steady solve's every field's final residual is "
         "within the flat target of 1e-3; MAJOR past 1e-2: an unconverged steady solve has no "
         "answer.", CHECK, _STEADY_LAW),
    _practice("convergence.residual@stability", "A time-accurate run's residuals did not climb, "
              "and its Courant number settled within its limit (own maxCo with the slack, or "
              "1); a residual gone NaN or infinite is the laws stability.divergence and "
              "run.divergence.", CHECK,
              false_alarms=(_RM35_HOTROOM, (f"{RM39}: 8 runs, the cfl.max runs but angledDuct "
                            "(7 against the default limit, sloshingTank2D3DoF against its own "
                            "maxCo)"))),
    _practice("residual.not_converged@default", "The worst final residual is above the flat "
              "target of 1e-3 on a run that marches to a steady state.", FINDING,
              false_alarms=((f"{RM39}: angledDuctLTS, 7.85e-3 (defensible by the reading of "
                            "RM-39)"),)),
    _law("residual.not_converged@steady", "The worst final residual of a steady solve is above "
         "the flat target of 1e-3: an unconverged steady solve has no answer.", FINDING,
         _STEADY_LAW),
    _practice("residual.growth", "A field's log-residual grew with a positive slope (soft "
              "divergence).", FINDING),
    _practice("residual.plateau", "A monitored residual sat flat above the convergence "
              "criterion.", FINDING),
    _practice("residual.stalled", "Every field met its bar but the history stalled under heavy "
              "under-relaxation.", FINDING),
    _practice("physics.laminar_unstable", "A laminar model whose solve terminated, never reached "
              "the flat residual target or oscillated, with the Courant number within its "
              "limit.", FINDING,
              false_alarms=((f"{RM39}: 7 time-marching laminar runs (testTubeMixer, "
                            "mixerVessel2D, sloshing2D, contactAngleCavity, "
                            "contaminatedDroplet2D, inclinedPlaneFilm, thermocoupleTestCase)"),)),
    _practice("physics.laminar_regime", "A laminar model on a flow heated from below whose "
              "Rayleigh number is above 1e9, on a mesh too coarse to resolve it directly.",
              FINDING, measured=(CERT,),
              note=f"not in {RM35}: it did not exist at the gate RM-35 v2 measured"),
    _practice("physics.nu", "A kinematic viscosity the solver reads is outside [1e-8, 1e-2] "
              "m^2/s.", FINDING,
              false_alarms=((f"{RM39}: rotatingCylinders (nu 1) and sloshing2D (nu 0), each set on "
                            "purpose"), (f"{SCAN}: 11 of 444 shipped decks before a run "
                            "(spec-applicability.md §1)"))),
    # ---- practice: bounding ------------------------------------------------------------------
    _practice("bounds.turbulence", "k, epsilon, omega or nut went negative and was clipped 10 "
              "times or more, still late in the solve.", CHECK, false_alarms=(_RM35_PITZ,)),
    _practice("bounding.<field>", "A field was still being clipped late in the solve.", FINDING,
              false_alarms=(_RM35_PITZ,)),
    _practice("bounding.<field>.startup", "A field was clipped only while the solve settled from "
              "its initial field (always INFO).", FINDING, enters_reasons=False),
    # ---- practice: the deck ------------------------------------------------------------------
    _practice("solver.loose_tolerance", "A linear solver the run used stops at a tolerance "
              "above 1e-4 or a relTol above 0.2.", FINDING,
              false_alarms=(f"{RM39}: electrostaticDeposition, pcorr.* at 1e-3",
                            (f"{SCAN}: 24 of 444 shipped decks before a run "
                            "(spec-applicability.md §1)"))),
    _practice("scheme.relaxation", "A steady run's relaxation factor is 1 or above: no damping "
              "left.", FINDING,
              false_alarms=((f"{SCAN}: 3 of 444 shipped decks before a run "
                            "(spec-applicability.md §1)"),)),
    _practice("scheme.unbounded_div", "An unbounded convection scheme on a transported field, "
              "with a symptom in the run.", FINDING),
    _practice("scheme.fixed_dt", "A fixed step on a solver that can adapt it, with "
              "adjustTimeStep written off (always INFO).", FINDING, enters_reasons=False),
    _practice("flow.reversed_outflow", "The log reports reverse flow at a boundary 5 times or "
              "more.", FINDING),
    # ---- practice: the mesh ------------------------------------------------------------------
    _practice("mesh.non_orthogonality", "checkMesh's maximum non-orthogonality is above 70 "
              "degrees.", FINDING),
    _practice("mesh.skewness", "checkMesh's maximum skewness, on faces with an area, is above "
              "4.", FINDING),
    _practice("mesh.aspect_ratio", "The maximum cell aspect ratio is above 1000.", FINDING),
    # ---- practice, never fed on a real case ----------------------------------------------------
    _practice("nearwall.yplus", "y+ on each wall patch suits that patch's own wall treatment "
              "(a band only where the treatment's source documents one: nutLowReWallFunction's "
              "viscous sublayer, up to the solver's yPlusLam) and agrees with the run's own "
              "yPlus output.", CHECK,
              measured=(), note="not computed by default: no reader feeds it, so it skips on "
                                "every real case (VER-7c), and its flat band "
                                "(`checks.YPlusCheck`) is never reached; that band goes at "
                                "promotion (T-YPLUS-CAL). Under --checks next "
                                "(nearwall.yplus.treatment, TRD FLD-8) it is computed per wall "
                                "patch from the written fields and held to the run's own yPlus "
                                "output and to the band its nut type's own source documents "
                                "(courant.verification.yplus.TREATMENTS, uncalibrated until "
                                "T-YPLUS-CAL); still no measurement, so it caps in zone 2 only"),
    _practice("regime.reynolds", "A laminar model is not used above Re 2300, nor a turbulence "
              "model below Re 1000.", CHECK,
              measured=(), note="not implemented: no reader feeds it a length scale, so it "
                                "skips on every real case (VER-7c)"),
    # ---- reader limitations ------------------------------------------------------------------
    _reader("case.unreadable_dict", "A case dictionary could not be parsed.", FINDING),
    _reader("case.unread_value", "A value the case writes through a macro, an include or a "
            "#calc was not read as the solver read it.", FINDING),
    _reader("fields.unread", "A solution field at the time judged exists and was not read, or "
            "was read on some ranks only (MINOR: caps the grade at B, never rejects).", CHECK,
            note="not in policy.READER_LIMITATIONS, which lists findings; a MINOR check "
                 "cannot reach VER-5.3"),
)

BY_ID: dict[str, Entry] = {e.id: e for e in REGISTRY}

#: How the pipeline will know which bar a result of a two-bar id used: {code: {bar: how}}.
#: Written down for T-APPLIES-1, not implemented. It re-asks the one definition the check asked,
#: never parses the sentence, and never reads the bar off the deciding field alone: the
#: judgement's deciding field is the one furthest over its bar by ratio (convergence.py lines 861
#: to 864), and `field_declared` describes that field only (review B2).
#:
#: The requirement on `judge_residuals` (for T-APPLIES-1; not changed in T-KINDS-1): expose the
#: set of fields whose bar is their own declared tolerance, certainly read and setting the bar.
#: That set exists inside it as `named` (convergence.py line 854: a field goes there when its
#: tolerance is certain and `_clamp` keeps it as the bar) and is not returned; `field_declared`
#: is `field in named`. Call it `judged.own` below.
_OWN_TEST = ("@own (the contract broken) exactly when some field of `judged.over` is in "
             "`judged.own` (the fields held to their own declared tolerance, certainly read and "
             "setting the bar: `named` inside `judge_residuals`, convergence.py line 854, to be "
             "exposed) and the case's solver stops the run on that criterion by APL-8's "
             "generated table (T-SOLVER-TABLES-2; `simpleControl::loop`). Whichever field the "
             "sentence names: a steady run with residualControl {p 1e-4;} ending at p 2e-4 and "
             "U 5e-3 decides on U against the flat bar, and has still broken its own criterion "
             "on p")
_DEFAULT_TEST = ("@default otherwise: no field over its own tolerance, or the solver does not "
                 "stop on residualControl (a PIMPLE or local-time-stepping run whose declared "
                 "field met its tolerance and whose last solve trips the flat bar is @default, "
                 "not @own); a field held to the flat bar because its tolerance is below 1e-3 "
                 "under the floor (`residual.control.floor`, VER-16c, `sets_bar`) is @default, "
                 "its unmet tolerance a note, never a reason (S's H-VER16-ENDTIME decision); "
                 "`field_unsure` (a keyword not evaluated) is not a criterion read, so @default")
_STEADY_TEST = ("@steady exactly when the bar would be @default and the run's fingerprint's "
                "`time_marching` is `steady` (`applicability.bar_of`, asking "
                "`applicability._steady`): the same judgement, held as a law (TRD APL-3, amended "
                "by S, 25 Nov 2026).")
BAR_EVIDENCE = {
    "residual.not_converged": {
        "own": ("checkers.py lines 567 to 582 raise it when `judged.over` on a run judged on the "
                "bar. Re-ask `judge_residuals(events, config, checks, "
                "exclude=zero_components)`. " + _OWN_TEST + "."),
        "default": _DEFAULT_TEST + ".",
        "steady": _STEADY_TEST,
    },
    "convergence.residual": {
        "absurd": ("checks.py line 171: `judged_on_the_bar(config, checks)` False sends it to "
                   "`solve_converged`. @absurd exactly when `peak_courant(events) > "
                   "COURANT_ABSURD` (convergence.py lines 1017 to 1020, the one definition), "
                   "whatever reason the detail names first: `solve_converged` asks `diverged` "
                   "and a residual climb before it (lines 1004 to 1016)."),
        "stability": ("checks.py line 171, `judged_on_the_bar` False, and the peak Courant "
                      "number at or below COURANT_ABSURD: every other non-OK result of "
                      "`solve_converged` (a climb, or the settled Courant number above "
                      "`courant_limit`)."),
        "own": ("checks.py lines 179 to 210, `judge_residuals` as residual.not_converged. "
                + _OWN_TEST + ", at either severity."),
        "default": (_DEFAULT_TEST + ". MAJOR here is `judged.worst` past RESIDUAL_LOOSE (line "
                    "193), the flat bar: practice, unless a field of `judged.own` is over, "
                    "which makes it @own."),
        "steady": _STEADY_TEST,
    },
    "cfl.max": {
        "own": ("checkers.py line 245: `limit, basis = courant_limit(config)` (convergence.py "
                "lines 81 to 107); the finding's `threshold` is that limit. @own when `basis` "
                "is the case's own maxCo ('its own maxCo of ...', threshold maxCo * "
                "COURANT_ADAPTIVE_SLACK). Re-ask `courant_limit`."),
        "default": ("the same `courant_limit`: a fixed step (threshold COURANT_STABILITY), or a "
                    "declared maxCo above 1 with one outer corrector (COURANT_STABILITY * "
                    "slack)."),
    },
}

_PLACEHOLDER = re.compile(r"<[a-z_]+>")


def _pattern(entry_id: str) -> re.Pattern[str]:
    parts = _PLACEHOLDER.split(entry_id)
    return re.compile("(.+)".join(re.escape(p) for p in parts) + r"\Z")


def entries_for(code: str) -> tuple[Entry, ...]:
    """The entries of a reason code: one, or one per bar for a two-bar id. A family's code
    (`bounding.k`, `conformance.inlet_u`) is matched to its entry, the most specific family
    first (`bounding.k.startup` to `bounding.<field>.startup`). Empty for a code with no entry."""
    exact = tuple(e for e in REGISTRY if e.code == code and not e.is_family)
    if exact:
        return exact
    families = sorted((e for e in REGISTRY if e.is_family and _pattern(e.code).match(code)),
                      key=lambda e: -len(_PLACEHOLDER.sub("", e.code)))
    if not families:
        return ()
    best = len(_PLACEHOLDER.sub("", families[0].code))
    return tuple(e for e in families if len(_PLACEHOLDER.sub("", e.code)) == best)


def entry_for(code: str, bar: str | None = None) -> Entry | None:
    """The one entry of a reason code and, for a two-bar id, its bar; None if there is none."""
    found = [e for e in entries_for(code) if e.bar == bar]
    return found[0] if len(found) == 1 else None


__all__ = [
    "BARS",
    "BAR_EVIDENCE",
    "BY_ID",
    "CERTIFICATION_FAMILIES",
    "CONTRACT",
    "KINDS",
    "LAW",
    "NOT_CHECKS",
    "PRACTICE",
    "READER_LIMITATION",
    "REGISTRY",
    "Entry",
    "entries_for",
    "entry_for",
]
