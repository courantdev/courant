"""Verification checks — deterministic physics audit (Tech Arch §7).

Two tiers:
  * event/residual-based — run offline on the Watcher's history (divergence,
    convergence quality, continuity/mass balance, turbulence bounds),
  * field-based — need solution fields (conservation flux, y+, regime, plausibility);
    they run live and SKIP (not fail) when fields are unavailable. The y+ and regime checks
    have no live input at all (`YPLUS_NOT_IMPLEMENTED`, `REYNOLDS_NOT_IMPLEMENTED`).

Pure functions over {events, config, fields}. No LLM. Each returns a
VerificationResult whose severity feeds the Trust Grade.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Protocol, cast

import numpy as np

from courant.case.config import CaseConfig
from courant.events import Event, EventKind
from courant.events.diverged import divergences
from courant.verification.bounding import is_excursion
from courant.verification.convergence import (
    RESIDUAL_LOOSE,
    RESIDUAL_TARGET,
    judge_residuals,
    judged_on_the_bar,
    solve_converged,
    stall_sentence,
    worst_final_residual,
)
from courant.verification.fields import FieldData
from courant.verification.grade import VerificationResult, VSeverity

if TYPE_CHECKING:
    from courant.events import CrashPayload, DivergencePayload, ResidualPayload
    from courant.verification.fields import FluxSource

OK, MINOR, MAJOR, CRIT = (VSeverity.OK, VSeverity.MINOR, VSeverity.MAJOR,
                          VSeverity.CRITICAL)


@dataclass
class VerifyContext:
    run_id: str
    events: list[Event]
    config: CaseConfig | None = None
    fields: FieldData | None = None
    #: `--checks` (TRD GATE-13): "next" also runs what `courant.verify.checks.NEXT` holds back.
    checks: str = "default"
    #: The solver that ran, as the verdict names it (the log's `Exec` line, else the run's
    #: record; `courant.verify.pipeline._solver`). `config.solver` is controlDict's
    #: `application`, which a copied case may not have run. None: not known beyond `config`.
    solver: str | None = None
    #: TRD VER-16b: the velocity components the latest U shows to be zero to machine precision
    #: (`convergence.zero_components`), left out of the residual bar, as `CheckContext` has them.
    zero_components: tuple[str, ...] = ()
    #: TRD APL-9, under `--checks next` (`residual.flow_fields`): the fields whose residuals are
    #: not the flow's (`convergence.ResidualScope.set_aside`), which `convergence.residual`
    #: judges by no bar, as `CheckContext` has them. () under the default.
    residual_set_aside: frozenset[str] = frozenset()

    def of(self, kind: EventKind) -> list[Event]:
        return [e for e in self.events if e.kind == kind]

    def last_residual(self) -> Event | None:
        residuals = self.of(EventKind.RESIDUAL)
        return residuals[-1] if residuals else None


def _result(code, name, severity, passed, **kw) -> VerificationResult:
    return VerificationResult(check_code=code, check_name=name, severity=severity,
                              passed=passed, **kw)


def _skip(code, name, why) -> VerificationResult:
    return VerificationResult(check_code=code, check_name=name, severity=OK,
                              passed=True, skipped=True, detail=why)


class VerificationCheck(Protocol):
    code: str
    name: str

    def run(self, ctx: VerifyContext) -> VerificationResult:
        ...


# ---------------------------------------------------------------------------
# Event / residual-based checks (offline-capable)
# ---------------------------------------------------------------------------

class StabilityCheck:
    code, name = "stability.divergence", "Solution stability (no NaN/Inf)"

    def run(self, ctx: VerifyContext) -> VerificationResult:
        nan = divergences(ctx.events)
        if nan:
            # a DIVERGENCE event; `Event` validates that its payload's kind is its own
            first = cast("DivergencePayload", nan[0].payload)
            return _result(self.code, self.name, CRIT, False,
                           detail=f"residual reached NaN/Inf on {first.field}",
                           evidence={"field": first.field})
        return _result(self.code, self.name, OK, True, detail="no NaN/Inf residuals")


class CrashCheck:
    code, name = "completion.crash", "Run completed without crashing"

    def run(self, ctx: VerifyContext) -> VerificationResult:
        crashes = ctx.of(EventKind.CRASH)
        if crashes:
            return _result(self.code, self.name, CRIT, False,
                           detail=f"solver crashed "
                                  f"(tag={cast('CrashPayload', crashes[0].payload).tag})")
        return _result(self.code, self.name, OK, True, detail="clean exit")


class ConvergenceCheck:
    code, name = "convergence.residual", "Residuals converged below tolerance"
    # Shared with the fix loop via `courant.verification.convergence`. Two copies
    # of a threshold are two thresholds, and this pair is what decides whether a
    # fix worked — the fix loop used to answer that question with "did the
    # process exit 0", which is how a run that reached Co=4.6e+30 was reported
    # as fixed.
    TARGET, LOOSE = RESIDUAL_TARGET, RESIDUAL_LOOSE

    def run(self, ctx: VerifyContext) -> VerificationResult:
        last = ctx.last_residual()
        if last is None:
            return _skip(self.code, self.name, "no residual history")
        # `worst_final_residual`, not a fourth hand-rolled max().
        #
        # This one dropped NaN and nothing else. `convergence.worst_final_residual`
        # also drops infinities and **phase fractions** — and the omission had a
        # live cost: an unmodified `interFoam/damBreak` was graded **C**, because
        # `alpha.water` sits at 1.08e-02 while `p_rgh` settles to 5.3e-04. The
        # initial residual of a volume fraction measures how far the interface
        # MOVED, not how far the solve is from satisfying its equations, and on
        # a free-surface run the interface moving is the entire point. Every
        # customer doing VOF would have been told their correct run failed.
        #
        # That reasoning was already written down, in the module this now
        # imports from. It just was not called from here.
        worst = worst_final_residual(ctx.events, ctx.residual_set_aside)
        if worst is None:
            return _skip(self.code, self.name, "no residual values")

        # **A transient run is judged on stability, by the same function the fix
        # loop uses.** Sixth instance of one fact with two implementations, and
        # the same fact as the fifth: `solve_converged` learned that a
        # time-marching solve's final residual is a function of its timestep, so
        # a residual bar is a steady-state criterion applied where its
        # assumption does not hold — and this check kept its own copy of the old
        # rule.
        #
        # The cost was Courant disagreeing with itself inside one report. On
        # `pisoFoam/RAS/cavity` a CFL repair brought the Courant number to a
        # stable 0.8, the fix loop called it converged, and this graded it C for
        # a residual of 2.22e-02 — a number that is high only because the
        # repaired timestep is 3.4x coarser than the tutorial's own.
        #
        # So it asks rather than re-deciding. The steady branch below is
        # untouched, and a run with no config still gets the residual bar.
        #
        # "Transient" means time-accurate here: under `--checks next` a local-time-stepping run
        # marches to a steady state and is judged on its residuals (TRD VER-19), and a v2406
        # steady solver whose `ddtSchemes` was not read is steady (VER-21). One function decides
        # it for every asker of the bar (`judged_on_the_bar`: `residual.not_converged` and
        # VER-16b's exclusion too; the review of T-WEDGE-MESH).
        if not judged_on_the_bar(ctx.config, ctx.checks):
            stable, why = solve_converged(ctx.events, config=ctx.config,
                                          set_aside=ctx.residual_set_aside)
            return _result(
                self.code, self.name,
                OK if stable else MAJOR, stable, value=worst,
                detail=(f"transient solve judged on stability rather than a "
                        f"residual threshold — {why} (final worst residual "
                        f"{worst:.2e})"))

        # The steady bar is per field and decided once, in `judge_residuals`, which
        # `ResidualAnalyzer` also asks (TRD VER-16; RRD RM-35, S's decision of 13 Oct 2026):
        # each field against the `residualControl` tolerance its solver reads, the flat TARGET
        # where there is none, and the stall detector beside it. On the flat bar this check and
        # `residual.not_converged` already shared one threshold (OK here exactly when no
        # finding there); asking one function keeps that true per field. MAJOR stays where it
        # was, above LOOSE, because no declared tolerance moves a bar past LOOSE.
        # Not None: `worst` above is read from the same last step with a finite residual.
        judged = judge_residuals(ctx.events, ctx.config, ctx.checks,
                                 exclude=ctx.zero_components, set_aside=ctx.residual_set_aside)
        if judged is None:          # read from the step `worst` was read from: not reached
            return _skip(self.code, self.name, "no residual values")
        # The judgement's own worst: the solve each field is read at is decided there (the
        # first, under VER-16a). Under the default it is `worst_final_residual`'s number.
        worst = judged.worst
        if judged.worst > self.LOOSE:
            sev, passed = MAJOR, False
        elif judged.over or judged.stall is not None:
            sev, passed = MINOR, True
        else:
            sev, passed = OK, True
        if not judged.per_field:
            detail = f"final worst residual {worst:.2e} (target {self.TARGET:.0e})"
            value, threshold = worst, self.TARGET
        else:
            value, threshold = judged.residual, judged.bar
            detail = (f"final residual {judged.residual:.2e} on {judged.field}, "
                      f"{'above' if judged.over else 'within'} {judged.bar_words()}"
                      + ("" if judged.over else "; every field within its own bar"))
        if judged.stall is not None:
            detail += f"; stalled: {stall_sentence(judged.stall)}"
        if judged.undetermined:     # APL-8, under `solvers.by_pair` only: never held either way
            detail += (f"; {', '.join(judged.undetermined)} not assessed: a residualControl "
                       "not attributed to the solver would judge "
                       f"{'it' if len(judged.undetermined) == 1 else 'them'} otherwise")
        return _result(self.code, self.name, sev, passed, value=value,
                       threshold=threshold, detail=detail)


class ContinuityCheck:
    """Reports the cumulative continuity error. Deliberately does not grade on it.

    **IT USED TO, AND IT GRADED TWO OF OPENFOAM'S OWN TUTORIALS DOWN.**
    `simpleFoam/pitzDaily` finishes with a cumulative continuity error of
    **1.51**, which against a 1e-03 threshold is MAJOR — so Courant handed a C
    to a case the OpenFOAM project ships as correct. Worse, the repaired run in
    `pitzDaily::unbounded_scheme` reached 1.14 — *better than the tutorial* —
    and was failed for it.

    The number is dimensional and cumulative. It is a running sum in units of
    volumetric flow, so its scale is set by the geometry and the inlet velocity
    and by how many iterations have been run. Measured across this corpus, the
    final cumulative error on healthy tutorials spans **4e-18 (icoFoam/cavity)
    to 1.5 (pitzDaily)** — eighteen orders of magnitude, with nothing wrong in
    any of them. No constant separates those, and picking one that happens to
    fit the cases we have is fitting the corpus rather than the physics.

    This is the same conclusion already reached for `CONV.MASS_IMBALANCE` in the
    taxonomy, and for the same reason; see `docs/COVERAGE.md`. It simply had not
    been applied here, where it was actively costing grades.

    **What does grade conservation is `MassFluxCheck`**, which divides the net
    boundary flux by the inflow and is therefore dimensionless — a real
    imbalance shows up there as a fraction, on any case, at any scale. It needs
    the solution fields, which is the honest cost: without them Courant reports
    the continuity number and does not pretend to judge it.
    """

    code, name = "conservation.continuity", "Global continuity (mass) balance"

    def run(self, ctx: VerifyContext) -> VerificationResult:
        last = ctx.last_residual()
        payload = cast("ResidualPayload | None", last.payload if last is not None else None)
        if payload is None or payload.continuity is None:
            return _skip(self.code, self.name, "no continuity data")
        cum = payload.continuity.cumulative
        if cum is None:
            return _skip(self.code, self.name, "no cumulative continuity error")
        mag = abs(cum)
        # The one judgement that survives being scale-free: a continuity error
        # that is not a number at all means the solve stopped being arithmetic.
        if math.isnan(mag) or math.isinf(mag):
            return _result(self.code, self.name, MAJOR, False, value=None,
                           detail="cumulative continuity error is not finite")
        return _result(self.code, self.name, OK, True, value=mag,
                       detail=f"cumulative continuity error {cum:.2e} "
                              f"(reported, not graded — see MassFluxCheck)")


class TurbulenceBoundsCheck:
    code, name = "bounds.turbulence", "Turbulence quantities not over-clipped"
    TURB: ClassVar[set[str]] = {"k", "epsilon", "omega", "nut"}
    MANY = 10

    def run(self, ctx: VerifyContext) -> VerificationResult:
        # The one definition (verification/bounding.py): only a field that went negative
        # counts, and startup clipping is not judged as persistent. Counting every bounding
        # line made the unmodified T3A tutorial grade C, for 1,001 floor clips at exactly 0.
        from courant.verification.bounding import bounding_by_field, floor_clips_by_field

        by = {f: v for f, v in bounding_by_field(ctx.events).items() if f in self.TURB}
        n = sum(c for c, _ in by.values())
        floors = sum(c for f, c in floor_clips_by_field(ctx.events).items() if f in self.TURB)
        if n == 0:
            detail = "no turbulence clipping" if not floors else (
                f"no negative excursion ({floors} floor clips at or within round-off of zero)")
            return _result(self.code, self.name, OK, True, detail=detail)
        persistent = sorted(f for f, (_, settled) in by.items() if not settled)
        sev = MAJOR if (persistent and n >= self.MANY) else MINOR
        fields = sorted(by)
        return _result(self.code, self.name, sev, sev is not MAJOR, value=float(n),
                       detail=f"{n} bounding excursions on {fields}"
                              + (f", still clipping late on {persistent}" if persistent else
                                 ", all during startup"),
                       evidence={"fields": fields, "persistent": persistent})


# ---------------------------------------------------------------------------
# Field-based checks (live; skip when fields unavailable)
# ---------------------------------------------------------------------------

def run_as_set_up(config: CaseConfig, ran: str | None,
                  checks: str = "default") -> tuple[bool, bool]:
    """(whether the solver that ran, `ran`, is another than the one system/controlDict's
    `application` names; whether the run is steady, `CaseConfig.is_steady` under `checks`). The
    one test of both for a balance a run owes: the boundary flux's (VER-18, `_balance_not_owed`)
    and the wall heat flux's (VER-22, `courant.verification._heat_reader`). Either solver not
    named: not another."""
    from courant.case.solvers import same_solver

    other = bool(ran and config.solver and not same_solver(ran, config.solver))
    return other, config.is_steady(checks)


def _balance_not_owed(fields: FieldData, config: CaseConfig | None,
                      ran: str | None = None, checks: str = "default") -> str | None:
    """Why this run's boundary flux need not balance, or None when it must (TRD VER-18).

    Net flux out of a fixed domain is minus the rate its contents change. That is zero for a
    divergence-free volume flux at every step (an incompressible solver,
    `courant.case.solvers.SOLENOIDAL_SOLVERS`), and for any flux once the run is steady. A
    transient compressible run's mass flux balances the change of mass inside, which is not
    read. Which solver's run it is comes from `ran`, the solver the verdict names, and else
    from controlDict's `application`; when they name different solvers the case was set up for
    another one, and nothing is judged. Data built without a source (`flux_source` None)
    carries no such facts and is judged as given. Steady is `CaseConfig.is_steady` under
    `checks`, as the residual bar asks it in the same verdict (under `next` the solver fallback
    knows v2406's own steady solvers; the final review of 0.6.0 found this asking the default)."""
    from courant.case.solvers import keeps_volume_flux_solenoidal

    src = fields.flux_source
    if src is None:
        return None
    if config is None:
        return (f"{src.file} was read, and the case configuration was not, so whether the run "
                f"must balance (steady, or a divergence-free volume flux) is unknown")
    other, steady = run_as_set_up(config, ran, checks)
    if other:
        return (f"the solver that ran is {ran} and system/controlDict names {config.solver}: "
                f"on a case set up for another solver, whether {src.file} must balance is not "
                f"judged")
    solver = ran or config.solver
    if steady:
        return None
    if src.kind == "mass":
        return (f"{src.file} holds a mass flux and the run is transient: the flux through its "
                f"boundary balances the change of mass inside the domain, which is not read")
    if not keeps_volume_flux_solenoidal(solver, pair=getattr(config, "pair", None)):
        return (f"{src.file} holds the volume flux of a transient run of "
                f"{solver or 'an unnamed solver'}, which is not known to keep it "
                f"divergence-free")
    return None


class MassFluxCheck:
    """The boundary of a run that must conserve mass carries as much out as in (TRD VER-18).

    The measure is the net flux through the domain's boundary over the flux into it, from the
    `phi` the solver wrote (`courant.verification._fluid_reader`). A compressible solver writes
    a mass flux, an incompressible one a volume flux; the ratio is the same in either unit, so
    the bars hold for both. With no inflow above round-off, the outflow is the denominator: all
    of it is imbalance. A boundary whose flux in and out are both round-off next to the largest
    face flux in the file is a closed domain: nothing crosses it, so nothing is judged. A
    non-finite flux on any face, interior or boundary, is MAJOR.

    It reads only what `courant verify --checks next` reads (GATE-13): under the default the
    reader leaves `patch_fluxes` empty and this check skips with v0.5.0's words.
    """

    code, name = "conservation.mass_flux", "Net boundary mass flux ~ 0"
    TARGET, LOOSE = 1e-3, 1e-2
    #: A boundary whose inflow and outflow are both at most this fraction of the largest face
    #: flux in the file carries none: a wall's flux is zero to about 1e-16 of the flow in double
    #: precision, and a real inlet carries a fraction of the flow far above this.
    ROUND_OFF = 1e-9

    @classmethod
    def round_off(cls, value: float, largest: float) -> bool:
        """Whether |`value`| is round-off next to `largest`: at most `ROUND_OFF` times it. The
        one test, for the boundary flux (VER-18, `denominator`) and the wall heat flux (VER-22,
        `_heat_reader`, which also asks it of a face's heat flux next to the largest face heat
        flux the case wrote). `largest` is a scale the sums judged do not set: VER-18's largest
        face flux in the file, interior faces included; VER-22's largest integral (or face heat
        flux) in every row the case wrote at the time judged, every region's. `ROUND_OFF` is read
        at call time; a non-finite `value` is not round-off."""
        return abs(value) <= cls.ROUND_OFF * largest

    @classmethod
    def denominator(cls, inflow: float, outflow: float,
                    largest: float) -> tuple[float, str] | None:
        """(what the imbalance is a fraction of, "in" or "out"), or None for a closed boundary:
        the inflow, or the outflow when the inflow is round-off next to `largest` (`round_off`: a
        wall's round-off is not inflow); None when both are round-off. The one rule, for the
        boundary flux (VER-18) and the wall heat flux (VER-22, `_heat_reader`), each giving its
        own `largest` (`round_off` says which). `inflow` and `outflow` are each at least 0."""
        if cls.round_off(inflow, largest) and cls.round_off(outflow, largest):
            return None
        return (outflow, "out") if cls.round_off(inflow, largest) else (inflow, "in")

    @classmethod
    def grade(cls, rel: float) -> tuple[VSeverity, bool, float]:
        """(severity, passed, the bar cited) of a balance out by `rel`: OK within `TARGET`, MINOR
        within `LOOSE` (citing `TARGET`), else MAJOR (citing `LOOSE`). The one ladder, for the
        boundary flux (VER-18) and the wall heat flux (VER-22, `energy_balance`); the bars are
        read at call time."""
        if rel <= cls.TARGET:
            return OK, True, cls.TARGET
        if rel <= cls.LOOSE:
            return MINOR, True, cls.TARGET
        return MAJOR, False, cls.LOOSE

    @staticmethod
    def against(rel: float, bar: float) -> str:
        """How a measure stands against the bar `grade` cited: "above 1e-02", "within 1e-03"."""
        return f"{'above' if rel > bar else 'within'} {bar:.0e}"

    def run(self, ctx: VerifyContext) -> VerificationResult:
        f = ctx.fields
        if f is None or not f.patch_fluxes:
            return _skip(self.code, self.name,
                         (f.flux_note if f is not None else None) or "no field flux data")
        why = _balance_not_owed(f, ctx.config, ctx.solver, ctx.checks)
        if why:
            return _skip(self.code, self.name, why)
        src = f.flux_source
        evidence = {"input": f"{src.file} (boundary face fluxes)"} if src is not None else {}
        unit = cast("dict[str | None, str]", {"mass": " kg/s", "volume": " m^3/s"}).get(
            getattr(src, "kind", None), "")
        net = sum(f.patch_fluxes.values())
        if src is not None:
            inflow, outflow, largest = src.inflow, src.outflow, src.largest
        else:
            inflow = sum(-v for v in f.patch_fluxes.values() if v < 0)
            outflow = sum(v for v in f.patch_fluxes.values() if v > 0)
            largest = 0.0
        if not all(math.isfinite(x) for x in (net, inflow, outflow)):
            return _result(self.code, self.name, MAJOR, False, evidence=evidence,
                           detail="the boundary flux is not finite (nan or inf in phi)")
        if not math.isfinite(largest):          # an interior face's: it is the round-off scale
            return _result(self.code, self.name, MAJOR, False, evidence=evidence,
                           # `largest` is 0.0 when `src` is None
                           detail=f"an interior face flux in {cast('FluxSource', src).file} "
                                  f"is not finite "
                                  f"(nan or inf)")
        # Closed only when both directions are round-off; otherwise the denominator is the
        # inflow, or the outflow when no real flux comes in (a wall's round-off is not inflow).
        over = self.denominator(inflow, outflow, largest)
        if over is None:
            where = f" in {src.file}" if src is not None else ""
            return _skip(self.code, self.name,
                         f"no flow crosses the boundary{where} (a closed domain): there is no "
                         f"balance to judge")
        scale, through = over[0], f"{over[1]}flow"
        rel = abs(net) / scale
        sev, passed, bar = self.grade(rel)
        detail = f"net/inflow flux imbalance {rel:.2e}"
        if src is not None:
            detail = (f"net boundary flux {net:.3g}{unit} against an {through} of "
                      f"{scale:.3g}{unit}: out of balance by {rel:.2e} of the {through} "
                      f"({self.against(rel, bar)})")
        return _result(self.code, self.name, sev, passed, value=rel, threshold=bar,
                       detail=detail, evidence=evidence)


#: TRD VER-7c (hard-proofing audit, 21 Oct 2026): no reader in the product sets `FieldData.yplus`
#: or `FieldData.length_scale`; only the unit tests supply them. So these two checks skip on
#: every real case, and their skip lines said "no y+ field" on a pitzDaily run that had written
#: `282/yPlus`, as if the case lacked it. Each now says it is not implemented. Feeding them is a
#: new check behind `--checks next` (GATE-13), pre-registered first: fed that run's 473 wall-face
#: values (0.24 to 26.3), the flat [30, 300] band below calls the unmodified tutorial MAJOR, where
#: docs/specs/spec-m3.md R02/R03 judge each patch by its wall treatment and the solver's yPlusLam.
YPLUS_NOT_IMPLEMENTED = ("not implemented (Courant reads no y+, neither a yPlus field nor the "
                         "yPlus function object's output)")
REYNOLDS_NOT_IMPLEMENTED = ("not implemented (Courant derives no length scale for a Reynolds "
                            "number from the case)")


class YPlusCheck:
    code, name = "nearwall.yplus", "Near-wall y+ compatible with wall treatment"

    def run(self, ctx: VerifyContext) -> VerificationResult:
        if ctx.fields is None or ctx.fields.yplus is None:
            return _skip(self.code, self.name, YPLUS_NOT_IMPLEMENTED)
        yplus = np.asarray(ctx.fields.yplus)
        in_log_layer = float(np.mean((yplus >= 30) & (yplus <= 300)))
        if in_log_layer >= 0.8:
            sev, passed = OK, True
        elif in_log_layer >= 0.5:
            sev, passed = MINOR, True
        else:
            sev, passed = MAJOR, False
        return _result(self.code, self.name, sev, passed, value=in_log_layer,
                       threshold=0.8,
                       detail=f"{in_log_layer:.0%} of wall faces in y+ [30,300]")


class RegimeCheck:
    code, name = "regime.reynolds", "Flow regime matches turbulence modeling"
    RE_TURBULENT = 2300.0

    def run(self, ctx: VerifyContext) -> VerificationResult:
        f = ctx.fields
        if f is None or f.length_scale is None:
            return _skip(self.code, self.name, REYNOLDS_NOT_IMPLEMENTED)
        if None in (f.inlet_speed, f.nu) or f.nu == 0:
            return _skip(self.code, self.name, "insufficient data for Reynolds number")
        # neither is None: skipped above
        re = cast(float, f.inlet_speed) * f.length_scale / cast(float, f.nu)
        laminar = ctx.config is not None and ctx.config.is_laminar(ctx.checks)
        if laminar and re > self.RE_TURBULENT:
            return _result(self.code, self.name, MAJOR, False, value=re,
                           threshold=self.RE_TURBULENT,
                           detail=f"laminar model at Re={re:.0f} (turbulent regime)")
        if not laminar and re < 1000:
            return _result(self.code, self.name, MINOR, True, value=re,
                           detail=f"turbulence model at low Re={re:.0f}")
        return _result(self.code, self.name, OK, True, value=re,
                       detail=f"Re={re:.0f} consistent with modeling")


def _negative_beyond_roundoff(arr: np.ndarray) -> bool:
    """Whether a finite field's minimum is below zero by more than round-off: `bounding.
    is_excursion`'s question (`ROUNDOFF`, the one definition), asked against the field's own range,
    its largest value less its smallest non-negative one. Not against max |value| (the verdict-path
    audit's review): a temperature in kelvin, 300 to 350, with one cell at -0.2 has a max |value| of
    350, whose round-off (0.35) would pass an undershoot of 300 K; its range, 50, does not. A
    passive scalar of 0 to 1 at -1e-6 is within round-off of its range of 1."""
    from types import SimpleNamespace

    above = arr[arr >= 0]
    scale = float(np.max(above) - np.min(above)) if above.size else 0.0
    return is_excursion(SimpleNamespace(minimum=float(np.min(arr)), maximum=scale, average=None))


class PlausibilityCheck:
    code, name = "bounds.plausibility", "Field values physically plausible"

    #: The scalars a solution may not hold below zero (beyond round-off).
    BOUNDED = ("k", "epsilon", "omega", "T")

    @staticmethod
    def _sets(f: FieldData, mode: str) -> list[tuple[str, dict]]:
        """(where, fields) for each field set judged: the time directory's own (`internal`,
        where ""), then, behind `reader.rm40_gaps` (TRD VER-30, P-REGION-FIELDS), each region's
        (`FieldData.regions`, where " in region <name>"), one set per region, never merged:
        each region has its own mesh."""
        from courant.verify import checks

        sets: list[tuple[str, dict]] = [("", f.internal)] if f.internal else []
        if checks.enabled(checks.READER_RM40_GAPS, mode):
            regions = getattr(f, "regions", None) or {}
            sets += [(f" in region {r}", regions[r]) for r in sorted(regions) if regions[r]]
        return sets

    def run(self, ctx: VerifyContext) -> VerificationResult:
        f = ctx.fields
        sets = self._sets(f, ctx.checks) if f is not None else []
        if not sets:
            return _skip(self.code, self.name, "no internal fields")
        # A nan or inf anywhere in a solution field is a blown-up result, as a non-finite
        # residual is (courant.events.diverged). Checked first: `np.min` of an array holding
        # nan is nan, `nan < 0` is False, and a k field of nan read as "k non-negative".
        for where, fields in sets:
            for name in sorted(fields):
                arr = np.asarray(fields[name], dtype=float)
                bad = int(arr.size - np.count_nonzero(np.isfinite(arr)))
                if bad:
                    return _result(self.code, self.name, MAJOR, False,
                                   detail=f"non-finite {name}{where} ({bad} of {arr.size} "
                                          f"values nan or inf)")
        # VPA-CHK-2, behind `--checks next` (`checks.BOUNDS_ROUNDOFF`): a minimum below zero by
        # no more than round-off of the field's own range is not a negative field,
        # judged by the one definition of round-off (`bounding.is_excursion`, `ROUNDOFF`). A
        # passive scalar of 0 to 1 at -1e-6 is not a negative temperature; -0.5 still is.
        from courant.verify import checks

        roundoff = checks.enabled(checks.BOUNDS_ROUNDOFF, ctx.checks)
        for where, fields in sets:
            for name in self.BOUNDED:
                arr = fields.get(name)
                if arr is not None and np.size(arr) and np.min(np.asarray(arr)) < 0:
                    if roundoff and not _negative_beyond_roundoff(np.asarray(arr, dtype=float)):
                        continue
                    return _result(self.code, self.name, MAJOR, False,
                                   value=float(np.min(arr)),
                                   detail=f"negative {name}{where} "
                                          f"(min {float(np.min(arr)):.2e})")
        # THE VELOCITY-SPIKE TEST IS NOT RUN, AND SAYING SO IS THE POINT.
        #
        # It compared `max|U|` against `f.inlet_speed` — which is the 95th
        # percentile of *that same array*. The ratio of a distribution's maximum
        # to its own 95th percentile sits near 1 whatever the values are, so the
        # 10x threshold could not be reached. Measured on a decomposed cavity run
        # that had diverged: max|U| 14.7 against a lid moving at 1 m/s, a true
        # overspeed of 14.7x, and the check computed 1.27 and passed.
        #
        # A real reference scale is a *boundary* condition, not a statistic of
        # the answer, and deriving one is not a one-line change: the obvious
        # source is `0/U`, and on a lid-driven cavity, a dam break or a heated
        # room that field is uniformly zero, so the naive version divides by
        # nothing on three of the seven certified tutorials. That work needs its
        # own evidence and its own certification run.
        #
        # Until then this check verifies what it can actually verify, and its
        # detail line says which. An affirmative "fields within plausible
        # bounds", printed on the strength of a comparison that cannot fail, is
        # exactly the false reassurance this product exists to remove.
        checked = [n + where for where, fields in sets for n in self.BOUNDED
                   if n in fields and np.size(fields[n])]
        if not checked:
            return _skip(self.code, self.name,
                         "no boundable scalar fields; velocity scale needs a "
                         "boundary reference Courant does not read yet")
        held = [n + where for where, fields in sets for n in self.BOUNDED
                if n in fields and np.size(fields[n]) and roundoff
                and np.min(np.asarray(fields[n])) < 0]
        if held:
            return _result(self.code, self.name, OK, True,
                           detail=f"{', '.join(checked)} non-negative "
                                  f"({', '.join(held)} to round-off of its scale; velocity "
                                  f"scale not checked — needs a boundary reference)")
        return _result(self.code, self.name, OK, True,
                       detail=f"{', '.join(checked)} non-negative "
                              f"(velocity scale not checked — needs a boundary "
                              f"reference)")


DEFAULT_CHECKS: list[VerificationCheck] = [
    StabilityCheck(), CrashCheck(), ConvergenceCheck(), ContinuityCheck(),
    TurbulenceBoundsCheck(), MassFluxCheck(), YPlusCheck(), RegimeCheck(),
    PlausibilityCheck(),
]


def run_checks(ctx: VerifyContext,
               checks: list[VerificationCheck] | None = None) -> list[VerificationResult]:
    return [c.run(ctx) for c in (checks or DEFAULT_CHECKS)]


#: TRD VER-7b, behind `--checks next` (`fields.unread`): not one of `DEFAULT_CHECKS`, whose
#: results every caller lists; the gate adds it to its own report under next.
FIELDS_UNREAD = ("fields.unread", "Solution fields at the time judged read")
#: TRD VER-22, behind `--checks next` (`conservation.energy.wallheatflux`): not one of
#: `DEFAULT_CHECKS`; the gate adds its result to its own report under next, as `fields.unread`'s.
ENERGY = ("conservation.energy", "Net wall heat flux ~ 0")


def energy_balance(reading) -> VerificationResult | None:
    """The heat balance of a steady run, from the wall heat flux OpenFOAM wrote (TRD VER-22):
    the worst of the balances `reading` (`courant.verification._heat_reader.HeatReading`) judged,
    each a closed region's |net| over its heat in (or out) or an interface's |q_a + q_b| over the
    larger side, graded by the boundary balance's own ladder, `MassFluxCheck.grade` (its bars
    `TARGET` and `LOOSE`, read at call time), never restated. A non-finite integral in a row read is MAJOR. None
    when no balance was judged: the reading's sentences say why, under "not assessed"."""
    balances = getattr(reading, "balances", ())
    if not balances:
        return None
    bad = [b for b in balances if not math.isfinite(b.measure)]
    if bad:
        b = bad[0]
        return _result(*ENERGY, MAJOR, False, evidence={"input": ", ".join(b.files)},
                       detail=f"a wall heat flux integral of {b.where} read at time "
                              f"{b.time:g} is not finite (nan or inf)")
    b = max(balances, key=lambda x: x.measure)
    rel = b.measure
    sev, passed, bar = MassFluxCheck.grade(rel)
    detail = (f"{b.where} at time {b.time:g}: {b.sums}; out of balance by {rel:.2e} of "
              f"{b.scale_name} ({MassFluxCheck.against(rel, bar)})")
    return _result(*ENERGY, sev, passed, value=rel, threshold=bar, detail=detail,
                   evidence={"input": ", ".join(b.files)})


#: TRD VER-30 (T-GATE-READERS-1, behind `reader.rm40_gaps`): the advected phase fraction of a
#: prescribed flow, judged on its log (`courant.verify.reading.phase_fraction`), where the
#: advection is the run's whole solve. Not among `DEFAULT_CHECKS`: the gate adds each result to
#: its own report, as `fields.unread`'s. Two entries (`courant.verify.kinds` D1), and one rule
#: that is neither:
#: - the law `bounds.phase_fraction`, what holds by definition and nothing else: a phase fraction
#:   is a volume share, so no number the solver prints of it is NaN or infinite. Every number on
#:   every line the generated table says the solver prints (`solvers.phase_fraction_printed`):
#:   the Phase-1 line's domain fraction, Min and Max, isoAdvection's bounding line's min and max,
#:   on each such line of every step (one per subcycle) but a Phase-1 line the log shows to be
#:   the implicit predictor's print (`reading.phase_fraction`);
#: - `bounds.phase_fraction_overshoot`, an advisory (a rule of practice whose domain names no
#:   measurement, graded MINOR at most): isoAdvection's overshoot before clipping past
#:   `PHASE_FRACTION_TOLERANCE`. It never rejects and caps no verdict, in any zone, with the
#:   envelope read or not;
#: - a printed Phase-1 Min or Max outside [0, 1] beyond round-off is no law's: whether the solver
#:   clips the field or not, no committed measurement says how far a sound run's printed value
#:   strays, so the reading check owes it (`reading.phase_fraction_out_of_bounds`): never an
#:   accept, never a reject. A law-based reject on a clipped run waits for a measurement.
PHASE_FRACTION = ("bounds.phase_fraction", "Printed phase fraction finite")
PHASE_FRACTION_OVERSHOOT = ("bounds.phase_fraction_overshoot",
                            "Phase fraction overshoot before clipping")
#: How far isoAdvection's field may stray outside [0, 1] before any clipping (its bounding line,
#: isoAdvectionTemplates.C:457) before the advisory says so: one hundredth of the range, chosen
#: above the largest of RRD RM-40's four healthy interIsoFoam frozen-flow tutorials (3.88e-3,
#: discInReversedVortexFlow). Four runs of one kind of case are not a measurement, so it is an
#: advisory and nothing more.
PHASE_FRACTION_TOLERANCE = 1e-2


def _where(e) -> str:
    return (f"{e.field} {e.number} {e.value:.6g} at time {e.time} (the `{e.line}` line)"
            if e.number else f"{e.field} at {e.value:.6g} at time {e.time} (the `{e.line}` line)")


def phase_fraction_bounds(reading, *, printed) -> VerificationResult | None:
    """The law `bounds.phase_fraction` on `reading` (`courant.verify.reading.PhaseFraction`):
    MAJOR when a number printed on a line of `printed` (the opening words of the lines the
    solver prints, `solvers.phase_fraction_printed`) is not finite, of every such line `reading`
    read (`reading.phase_fraction`: each one of every step, one per subcycle where the advection
    subcycles, but a Phase-1 line the log shows to be the implicit predictor's print, whose
    nearest earlier non-blank line is a linear solver's residual of the field it names); OK
    when every one read is
    finite, its detail saying that and naming each line not read whole in some step (it claims
    nothing of what it did not read; of a run that solved the flow in some steps, the frozen
    steps are the ones counted). None when nothing of those lines was read (the reading check
    then names the phase fraction, VER-5.17). A number the strict reader did not read is not
    finite here or anywhere: it is not read (the reading check owes its line)."""
    lines = tuple(printed or ())
    bad = [e for line in lines if (e := (getattr(reading, "not_finite", None) or {}).get(line))]
    if bad:
        return _result(*PHASE_FRACTION, MAJOR, False, detail=f"{_where(bad[0])}: not finite")
    worst = getattr(reading, "worst_of", None) or {}
    if not any(worst.get(line) is not None for line in lines):
        return None
    # The passing detail says what was read, and no more (the review of 70e0cadd, minor 2):
    # every number the strict reader read is finite; a line not read whole in a step is named.
    lacking = getattr(reading, "lacking", None) or {}
    steps = getattr(reading, "steps", 0)
    frozen = (" frozen" if getattr(reading, "solved", 0) or getattr(reading, "frozen", False)
              else "")
    unread = [f"the `{line}` line in {lacking[line]} of {steps}{frozen} time steps"
              for line in lines if lacking.get(line)]
    return _result(*PHASE_FRACTION, OK, True,
                   detail=("every number read on the "
                           + " and ".join(f"`{line}`" for line in lines)
                           + f" line{'s' if len(lines) > 1 else ''} is finite"
                           + (f"; not read whole: {', '.join(unread)}" if unread else "")))


def phase_fraction_overshoot(reading) -> VerificationResult | None:
    """The advisory `bounds.phase_fraction_overshoot` on `reading`: MINOR (a mark, never a
    reject or a cap) when the worst finite extreme isoAdvection printed before any clipping (its
    bounding line, isoAdvectionTemplates.C:457) is outside [0, 1] by more than
    `PHASE_FRACTION_TOLERANCE`; OK otherwise. None when no such extreme was read, or it is not
    finite (the law's)."""
    from courant.verify.reading import ISO_BOUNDING

    worst = (getattr(reading, "worst_of", None) or {}).get(ISO_BOUNDING)
    if worst is None or not math.isfinite(worst.excursion):
        return None
    passed = worst.excursion <= PHASE_FRACTION_TOLERANCE
    return _result(*PHASE_FRACTION_OVERSHOOT, OK if passed else MINOR, passed,
                   value=worst.excursion, threshold=PHASE_FRACTION_TOLERANCE,
                   detail=(f"{_where(worst)}, before any clipping, "
                           f"{'within' if passed else 'outside'} [0, 1] by "
                           f"{worst.excursion:.3g}, against an advisory tolerance of "
                           f"{PHASE_FRACTION_TOLERANCE:g} (no measured rule: it never rejects)"))


def fields_unread(read: FieldData | None) -> VerificationResult | None:
    """A minor check (grade B at most) when a field the run wrote at the time the field reader
    judged exists and was not read, or a decomposed case's field was read on some ranks only
    (`FieldData.unread`, `FieldData.partial`); None otherwise. The field checks skip, or judge
    part of the domain, so an accept at grade A would say more than was checked (the review of
    21 Oct 2026: a field cut mid-write was accepted at grade A in both modes)."""
    if read is None or read.source_time is None or not (read.unread or read.partial):
        return None
    from courant.verify.sentences import fields_unread_reason

    names = [*read.unread, *(name for name, _, _ in read.partial)]
    return _result(*FIELDS_UNREAD, MINOR, False,
                   detail=fields_unread_reason(read.source_time, read.unread, read.partial),
                   evidence={"input": f"time directory {read.source_time} ({', '.join(names)})"})
