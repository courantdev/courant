"""Deterministic checkers — Layer 1 of the Diagnosis Engine (Tech Arch §5.1).

Pure functions over a ``CheckContext`` = {config, mesh, events, log}. Each returns
typed Findings with evidence pointers. NO LLM. This layer establishes the hard
facts; the LLM (Layer 2) reasons over them and must cite them.

Checkers fire only on clear signals and attach ``suggests`` (taxonomy codes the
fact is evidence for). They deliberately do not try to be a full classifier — the
LLM does final ranking over the whole Evidence Bundle. Being conservative here
keeps the facts trustworthy.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import cached_property
from typing import TYPE_CHECKING, Protocol, cast

from courant.case.config import PRESSURE_FIXING, CaseConfig
from courant.case.schemes import judged_unbounded
from courant.case.mesh import SKEW_THRESHOLD, MeshQuality
from courant.case.viscosity import NU_MAX, NU_MIN, Viscosity, viscosities
from courant.case.regime import (
    DNS_SPACING,
    RA_TRANSITION,
    BuoyantRegime,
    RegimeNumber,
    buoyant_regime,
    regime_numbers,
    solver_read_gravity,
)
from courant.diagnosis.findings import Finding, FindingSet, FindingSeverity
from courant.events import Event, EventKind
from courant.events.core import (
    CrashPayload,
    DivergencePayload,
    ResidualPayload,
    StallPayload,
)
from courant.events.diverged import diverged, is_divergence, is_residual_climb
from courant.verification.convergence import (
    RESIDUAL_TARGET,
    ResidualJudgement,
    courant_limit,
    judge_residuals,
    judged_on_the_bar,
    stall_sentence,
)

if TYPE_CHECKING:
    from courant.forks import Pair
    from courant.watcher.parser import LogParser

CRIT = FindingSeverity.CRITICAL
WARN = FindingSeverity.WARN
INFO = FindingSeverity.INFO


@dataclass
class CheckContext:
    run_id: str
    events: list[Event]
    config: CaseConfig | None = None
    mesh: MeshQuality | None = None
    log_text: str | None = None
    #: `--checks` (TRD GATE-13): "next" also runs what `courant.verify.checks.NEXT` holds back
    #: for one minor release (VER-16's bar per field and stall, VER-17's regime check).
    checks: str = "default"
    #: TRD VER-16b: the velocity components the latest U shows to be zero to machine precision
    #: (`convergence.zero_components`), left out of the residual bar. () without fields.
    zero_components: tuple[str, ...] = ()
    #: TRD APL-9, under `--checks next` (`residual.flow_fields`): the fields whose residuals are
    #: not the flow's (`convergence.ResidualScope.set_aside`), judged by no residual check here:
    #: not the bar, the stall, `residual.growth`, `residual.plateau` nor
    #: `physics.laminar_unstable`. `residual.nan` and VER-5.2 still read every field. () under
    #: the default.
    residual_set_aside: frozenset[str] = frozenset()
    #: TRD VER-5b, under `--checks next` (`LAMINAR_REGIME`): how to read the case's Reynolds
    #: number from the files its solver read (`courant.case.reynolds.reynolds_number`), given by
    #: the run that has its case directory. Called at most once (`reynolds`), and only for a
    #: transient laminar run that `physics.laminar_unstable` would otherwise reject, so no other
    #: run reads, or lists in its manifest, a file more. None without a case directory.
    read_reynolds: Callable[[], object] | None = None
    #: TRD VER-5b, likewise: whether the case's files show that nothing but buoyancy moves its
    #: fluid and nothing but its held walls heat it, within the temperatures given
    #: (`courant.case.reynolds.buoyancy_alone`), which physics.laminar_regime's Rayleigh number
    #: needs before it may set a run aside. Called at most once (`still`), only for a case with
    #: that number. None without a case directory: then it never may.
    read_still: Callable[[tuple[float, float]], bool] | None = None
    #: TRD APL-8 (amended): the (fork, version) pair the run was read as (`courant.forks.pair_of`
    #: of the verdict's `forks.read`), which the solver lookups here take; None when unread. One
    #: value with the configuration's (`CaseConfig.pair`, which its own lookups take,
    #: `marches_to_steady_state`, `_adaptive_is_off`): given none, the context takes the
    #: configuration's; a configuration that carries none takes the context's (a stored view
    #: never carries one); two that differ are refused (`__post_init__`).
    pair: Pair | None = None
    #: TRD VER-32, under `--checks next` (`cfl.first_own`): a new log parser with the verdict's
    #: settings (`courant.verify.pipeline.parser_for`, the one place they are set), with which
    #: `CourantChecker` reads the judged solver's section of a log written by several
    #: applications from its first line (`_own_first_courant`). None outside the verdict: such a
    #: section's first value is then read by 0.8.0's rule.
    new_parser: Callable[[], LogParser] | None = None
    #: TRD VER-42 as amended 18 Dec 2026, under `--checks next` (`LAMINAR_INFLOW`): what feeds
    #: the run's inflow turbulence, as its solver read it (`courant.case.reynolds.
    #: turbulent_inflow`), given by the run that has its case directory. Called at most once, by
    #: `laminar`, only on a time-marching laminar run with the switch on. None without a case
    #: directory.
    read_inflow: Callable[[], str | None] | None = None
    #: TRD APL-17 as amended 18 Dec 2026 (`fa.equations`, behind `--checks next`): the area
    #: Courant number of a finite-area-only solver's run, computed from the case
    #: (`courant.case.area_courant`), as ((number, the step's time), ...); () when none was. It
    #: is not set on `events`, so no other reader of a Courant number sees it: only
    #: `CourantChecker` reads it, beside the log's series where the log printed one (the worse
    #: `cfl.max` of the two is kept, `_worse_cfl_max`). A series constant
    #: from its first step says nothing of the initial field or of a climb, so
    #: `cfl.absurd_at_start` and `cfl.climbing` do not judge it; `cfl.max` does.
    computed_courant: tuple[tuple[float, float | None], ...] = ()
    #: The caller's solver hint (`RunInputs.solver_hint`, a run record's solver), which the
    #: verdict's solver takes after the log's Exec line and before controlDict's `application`
    #: (`solvers.run_solver`, the one rule): `solver` asks it so a check names the verdict's
    #: solver. None outside the verdict.
    solver_hint: str | None = None

    def __post_init__(self) -> None:
        if self.config is None:
            return
        carried = getattr(self.config, "pair", None)
        if self.pair is None:
            self.pair = carried
        elif carried is None:
            self.config = self.config.model_copy(update={"pair": self.pair})
        elif self.pair != carried:
            raise ValueError(f"two (fork, version) pairs for one run: the context's {self.pair} "
                             f"and its configuration's {carried}")

    @property
    def solver(self) -> str | None:
        """The verdict's solver (`run.solver`): the log's Exec line, else `solver_hint`, else
        the configuration's `application` (`solvers.run_solver`, the one rule)."""
        from courant.case.solvers import run_solver

        return run_solver(self.log_text, self.solver_hint, getattr(self.config, "solver", None))

    def events_of(self, kind: EventKind) -> list[Event]:
        return [e for e in self.events if e.kind == kind]

    @cached_property
    def buoyant(self) -> BuoyantRegime | None:
        """VER-17's estimate (`buoyant_regime`), read once per run: `physics.laminar_regime` and
        VER-5b's regime numbers both take it from here. Only under `physics.laminar_regime`
        (behind `--checks next`), on a laminar case whose solver's log says it read `constant/g`;
        None otherwise."""
        from courant.verify.checks import enabled

        c = self.config
        if (c is None or not enabled("physics.laminar_regime", self.checks)
                or not c.is_laminar(self.checks) or not solver_read_gravity(self.log_text)):
            return None
        return buoyant_regime(c, self.mesh)

    @cached_property
    def reynolds(self):
        """The case's Reynolds number (`courant.case.reynolds.Reynolds`), read once, or None."""
        return self.read_reynolds() if self.read_reynolds is not None else None

    @cached_property
    def still(self) -> bool:
        """VER-5b: whether buoyancy alone moves the fluid (`read_still`), asked once and only for
        a case with physics.laminar_regime's estimate (`buoyant`), with the temperatures that
        estimate was taken between. False otherwise."""
        regime = self.buoyant
        if regime is None or self.read_still is None:
            return False
        return bool(self.read_still(regime.temperatures))

    @cached_property
    def laminar(self) -> "LaminarReading | None":
        """What `physics.laminar_unstable` weighs, read once per run (`LaminarReading`): the
        checker raises the finding from it, and the verdict says from it why it did not (VER-5b).
        None for a case that is not laminar or a run with no configuration."""
        from courant.verify.checks import enabled

        c = self.config
        if c is None or not c.is_laminar(self.checks):
            return None
        oscillating = any(is_residual_climb(e) and _flow_event(self, e)
                          for e in self.events_of(EventKind.DIVERGENCE))
        over = _over_the_bar(self)          # the one judgement (`judge_residuals`), once
        stalled_high = over is not None
        died = bool(self.events_of(EventKind.CRASH))
        within = bool((oscillating or stalled_high or died) and _courant_within(self))
        numbers: tuple[RegimeNumber, ...] = ()
        # VER-5b: only on a time-marching run (`judged_on_the_bar`, VER-21's one test) the
        # finding would reject, so no other run reads a file more.
        if within and enabled(LAMINAR_REGIME, self.checks) and \
                not judged_on_the_bar(c, self.checks):
            numbers = regime_numbers(self.buoyant, self.reynolds, still=self.still)
        # VER-42 as amended 18 Dec 2026 (`LAMINAR_INFLOW`, behind --checks next): on a
        # time-marching run, whatever its residuals do, the turbulence its inflow is fed.
        inflow = None
        if self.read_inflow is not None and enabled(LAMINAR_INFLOW, self.checks) and \
                not judged_on_the_bar(c, self.checks):
            inflow = self.read_inflow()
        return LaminarReading(oscillating=oscillating, stalled_high=stalled_high, died=died,
                              courant_within=within, numbers=numbers,
                              spares=not enabled(DECIDE_APPLICABILITY, self.checks),
                              bar=bar_evidence(over) if over is not None else None,
                              inflow=inflow)


#: TRD VER-5b: `physics.laminar_unstable` defers to the case's own regime numbers on a
#: time-marching run, behind `--checks next` (`courant.verify.checks.NEXT`). A behaviour of the
#: finding: under the default it is v0.6.0's on every run.
# Its NEXT name, defined once in checks; and APL-3's (T-APPLIES-1).
from courant.verify.checks import (
    CFL_FIRST_OWN,
    DECIDE_APPLICABILITY,
    LAMINAR_INFLOW,
    LAMINAR_REGIME,
)


@dataclass(frozen=True)
class LaminarReading:
    """`physics.laminar_unstable`'s evidence on one run (`CheckContext.laminar`).

    The three signatures and the Courant condition are v0.6.0's (the comment in
    `PhysicsChecker.run`). `numbers` is VER-5b's: under `--checks next`, on a time-marching run
    the finding would reject, the case's regime numbers (`courant.case.regime.regime_numbers`);
    () otherwise, so under the default the finding is v0.6.0's exactly."""

    oscillating: bool
    stalled_high: bool
    died: bool
    #: Some signature holds and the run kept within its Courant limit (`_courant_within`).
    courant_within: bool
    numbers: tuple[RegimeNumber, ...] = ()
    #: Whether `spared` keeps the finding from being raised (VER-5b's own switch). Under
    #: `decide.applicability` (TRD APL-3) False: the finding is raised and `spared` is its
    #: `applies` (`courant.verify.applicability`), so it does not decide.
    spares: bool = True
    #: TRD VER-33: on a run that finished above its residual bar (`stalled_high`), the deciding
    #: field, its final residual and the bar it was held to (`bar_evidence`); None otherwise.
    bar: tuple[str | None, float, float] | None = None
    #: TRD VER-42 as amended 18 Dec 2026 (`LAMINAR_INFLOW`, behind --checks next): what feeds
    #: the run's inflow turbulence, in words (`courant.case.reynolds.turbulent_inflow`), where
    #: the solver built no turbulence model; None otherwise, and always under the default.
    inflow: str | None = None

    @property
    def spared(self) -> tuple[RegimeNumber, ...]:
        """The numbers that set the residual history aside: every number the case gives is below
        its flow's laminar bound, and the finding would rest on the residual history alone (a
        crash is not residual history, and keeps the finding). () when nothing is set aside."""
        if (not self.numbers or self.died or not (self.oscillating or self.stalled_high)
                or not all(n.below for n in self.numbers)):
            return ()
        return self.numbers

    @property
    def cited(self) -> tuple[RegimeNumber, ...]:
        """The numbers the finding cites: above their flow's turbulent bound."""
        return tuple(n for n in self.numbers if n.above)

    @property
    def raises(self) -> bool:
        """Whether `physics.laminar_unstable` is raised: a signature, the Courant number within
        its limit, and a residual history not set aside (`spared`); or, under `LAMINAR_INFLOW`,
        an inflow that feeds turbulence (`inflow`), whatever the residuals and the Courant
        number do, which no residual history shows (RM-45 part A's pitzDaily: every step's
        residuals within the bar). Raised on the inflow alone it is INFO and rejects nothing:
        a perturbed inflow does not show the flow turbulent (at a low Reynolds number the
        disturbances decay), and whether the mesh resolves it directly (a DNS or implicit LES is
        written `laminar`) is not read. It holds the accept instead (`held`)."""
        return self.inflow is not None or self.signature

    @property
    def held(self) -> str | None:
        """VER-42 as amended 18 Dec 2026 (`LAMINAR_INFLOW`; the review of 1ac5177c): what a run
        whose laminar model is fed a turbulent inflow cannot be accepted without, in words: the
        fact that decides it is not read. The verdict holds a provisional accept on it as
        insufficient (VER-5.17, `policy.apply_noaccept`'s rule), in every zone; a reject on the
        run's own evidence stands. None where no such inflow is read."""
        if self.inflow is None:
            return None
        return ("whether this laminar run resolves the turbulence its inflow feeds it, which takes "
                "a mesh fine enough for a direct simulation or a flow slow enough for the "
                "disturbances to decay; neither the mesh's resolution nor the flow's regime is "
                "read here (VER-42)")

    @property
    def signature(self) -> bool:
        """VER-5a's and VER-5b's raise: a signature, the Courant number within its limit, and a
        residual history not set aside (`spared`)."""
        if not self.courant_within:
            return False
        spared = bool(self.spared) and self.spares
        return self.died or (not spared and (self.oscillating or self.stalled_high))


class Checker(Protocol):
    name: str

    def run(self, ctx: CheckContext) -> list[Finding]:
        ...


#: The checkers whose findings quote the log's own words (a residual key, `h@air` under VER-20's
#: `log.regions`), and never a key the case reader wrote by place (`U@region1`): the event-based
#: checkers below. The trust boundary writes every region name as its place in their findings,
#: and in any other finding only a name that is not itself shaped like a place
#: (`redact.place_bundle_regions`, T-REGION-KEYS-BUNDLE).
LOG_CHECKERS = frozenset({"cfl", "residual", "bounding", "crash"})


# ---------------------------------------------------------------------------
# Event-based checkers
# ---------------------------------------------------------------------------


class CourantChecker:
    name = "cfl"
    #: Kept for callers that name it. The limit a run is judged against comes from
    #: `courant_limit(config)` (VER-13), which returns this for a fixed timestep.
    STABILITY_LIMIT = 1.0
    #: A first-step Courant number above this is the initial field, not the
    #: timestep. Five times the stability limit; the corpus separates 0.003 from
    #: 500, so the exact value is not load-bearing and is deliberately not tuned.
    ABSURD_AT_START = 5.0

    def run(self, ctx: CheckContext) -> list[Finding]:
        residuals = ctx.events_of(EventKind.RESIDUAL)
        # `events_of(kind)` keeps only that kind, and `Event` rejects a payload of another kind.
        # The filter keeps a Courant number, so each pair's first member is a float.
        cos = cast("list[tuple[float, float | None]]",
                   [(cast(ResidualPayload, r.payload).courant_max,
                     cast(ResidualPayload, r.payload).time)
                    for r in residuals if cast(ResidualPayload, r.payload).courant_max is not None])
        # Did the Courant series start with the run? "The first number we saw"
        # and "the number on the first step" are the same thing for every real
        # transient solver, which prints it every step — but not for a log that
        # begins reporting it late, and reading the two as equivalent made
        # `cfl.absurd_at_start` fire on a run whose Courant number climbed
        # normally from a section of log that simply had no Courant lines in it.
        starts_at_run_start = first_step_holds_courant(residuals)
        out = self._judge(ctx, cos, starts_at_run_start, computed=False) if cos else []
        # APL-17 as amended (`fa.equations`): the area Courant number computed from the case,
        # for `cfl.max` alone (`CheckContext.computed_courant`). Judged beside the log's series
        # where the log printed one too (a surfactantFoam log prints none, so a printed line is
        # not the solver's), and the worse `cfl.max` of the two is kept: it can only add.
        if ctx.computed_courant:
            out = _worse_cfl_max(out, self._judge(ctx, list(ctx.computed_courant),
                                                  starts_at_run_start, computed=True))
        return out

    def _judge(self, ctx: CheckContext, cos: list[tuple[float, float | None]],
               starts_at_run_start: bool, *, computed: bool) -> list[Finding]:
        """The `cfl.*` findings of one Courant series (`run`). `computed`: the area series
        `CheckContext.computed_courant` holds, judged by `cfl.max` alone, against the stability
        limit whatever the decks say where the solver reads no `adjustTimeStep`
        (`area_fixed_step`)."""
        # **Not on a declared steady solve, under `--checks next`** (TRD VER-13a, `cfl.steady`):
        # its Courant number is pseudo-time. The one number scalarTransportFoam prints before a
        # steadyState loop gave a healthy heated pipe two CRITICALs (an internal evaluation, 22
        # Oct 2026; the committed fixture's is 95.2, `tests/fixtures/real_openfoam/wedge_pipe/
        # energy`). Under the default every run is judged as v0.5.0 judged it; under next so are
        # local time stepping, every transient run, a case whose `ddtSchemes` was not read whole
        # by the case reader, a run whose log does not show the default region from its start
        # and one whose log says the solver read `fvSchemes` again. The file is read as it is
        # when verified: an edit after the run leaves nothing in the log, and is not checked.
        # Under `decide.applicability` (TRD APL-3) this is the `applies` of every `cfl.*` entry
        # (`courant.verify.applicability`), not a suppression here: the finding is raised and
        # does not decide, and the policy says why.
        from courant.verify.checks import enabled

        if steady_courant(ctx.config, ctx.log_text, ctx.checks) is not None \
                and not enabled(DECIDE_APPLICABILITY, ctx.checks):
            return []
        max_co, at_time = max(cos, key=lambda t: t[0])
        # VER-13: the limit that applies to *this* run, from the one definition. APL-17 as
        # amended: a computed area series of a solver that reads no adjustTimeStep is held to
        # the stability limit whatever controlDict and fvSolution say (`area_fixed_step`).
        limit, basis = courant_limit(ctx.config, fixed_step=computed and area_fixed_step(
            ctx.solver, pair=ctx.pair))
        if max_co <= limit:
            return []

        # **Did it recover?** The peak alone is not the question.
        #
        # `buoyantPimpleFoam/hotRoom` — an unmodified OpenFOAM tutorial — spikes
        # to Co 25.7 on its second timestep as a 600 K floor patch relaxes into
        # a 300 K room, then decays monotonically to 0.63 and sits there for the
        # remaining 990 steps, converging cleanly. Scored on the bare maximum
        # that is a CRITICAL finding on a case the OpenFOAM project ships as
        # correct — the most expensive mistake this product can make, and it
        # fires on a customer who did nothing wrong.
        #
        # A startup transient that decays is not a stability failure: the solve
        # demonstrably survived it. What matters is whether the run is *still*
        # over the limit once it has settled, which is also exactly what a real
        # blow-up looks like — on the real diverged cavity the tail is where the
        # Courant number is worst, not the head.
        #
        # So severity comes from the tail and the peak is reported alongside it.
        # Deliberately not a smaller change: raising the CRITICAL threshold or
        # ignoring the first N steps would both have silenced this case and both
        # would be arbitrary, where "did it come back down" is the physical
        # question.
        sustained = max(c for c, _ in cos[-max(1, len(cos) // 5):])
        recovered = sustained <= limit
        out = [Finding(
            id="cfl.max", checker=self.name, title="Courant number exceeds stability limit",
            severity=(INFO if recovered else CRIT if max_co > 5 * limit else WARN),
            detail=(f"max Co={max_co:.3g} at t={at_time} exceeds "
                    + (f"limit {limit}" if limit == self.STABILITY_LIMIT else
                       f"{limit:.3g}, {basis} with the controller's slack")
                    + (f", but the run settled back to {sustained:.3g} — a "
                       "startup transient, not a sustained violation"
                       if recovered else
                       f"; still {sustained:.3g} over the final fifth of the run")),
            value=max_co, threshold=limit, location=str(at_time),
            # A transient that recovered explains nothing about a run that then
            # went wrong for another reason, so it stops pointing at a cause.
            suggests=[] if recovered else ["NUM.CFL_VIOLATION"],
        )]

        # **Absurd on the very first step — the initial field, not the timestep.**
        #
        # This is what `icoFoam/cavity` with a corrupted `0/U` actually does:
        # `Courant Number mean: 475 max: 500` on step one, then a floating-point
        # exception inside the linear solver, 58 lines of log, no residuals at
        # all. The knowledge base looked for `residual.nan` and the pattern
        # `Initial residual = (?:inf|nan)`, neither of which OpenFOAM ever
        # prints here — the signature was written from imagination rather than
        # from output, so the scenario was diagnosed NUM.CFL_VIOLATION and the
        # real cause was unreachable.
        #
        # The distinction is physical and the corpus separates on it completely.
        # A CFL violation starts from a sane initial condition and climbs as the
        # solution develops: every other case in the corpus, healthy and blown-up
        # alike, opens at Co 0 (planarContraction at 0.003). A bad initial field
        # is already absurd before the timestep has had any opportunity to
        # matter. 500 against 0.003.
        #
        # Deliberately the FIRST reading and not a maximum over the first few:
        # `buoyantPimpleFoam/hotRoom` opens at 0 and spikes to 25.7 on step two
        # as a 600 K patch relaxes into the room, and that tutorial is correct.
        # Reading "was it wrong before we started" is the only formulation that
        # separates the two.
        #
        # **Whose first number** (TRD VER-32, `cfl.first_own`, behind `--checks next`): the
        # judged solver's own, the first of its section's series (`_own_first_courant`), whatever
        # another application (potentialFoam's `Phi` solves, decomposePar over several times) or
        # a child process (postProcess's `Time =` lines and solves) left before it in the
        # series. A log that does not show the solver's start (a window of a run) and the
        # default keep 0.8.0's rule: the series' first residual step holds the number read.
        first_co = cos[0][0]
        judged_first, absurd_co = starts_at_run_start, first_co
        own = _own_first_courant(ctx) if enabled(CFL_FIRST_OWN, ctx.checks) else None
        if own is not None:
            judged_first = own is not _NOT_JUDGED
            absurd_co = own if judged_first else first_co
        if judged_first and absurd_co > self.ABSURD_AT_START and not computed:
            out.append(Finding(
                id="cfl.absurd_at_start", checker=self.name,
                title="Courant number already absurd on the first step",
                severity=CRIT, value=absurd_co, threshold=self.ABSURD_AT_START,
                detail=(f"the first reported Courant number is {absurd_co:.3g}, "
                        "before the timestep has advanced the solution at all — "
                        "the initial field is already unphysical"),
                suggests=["NUM.BAD_INITIAL_FIELD"],
            ))

        # Courant climbing over time without adaptive dt -> also a control problem
        climbing = max_co > first_co * 3
        adaptive_off = _adaptive_is_off(ctx.config, ctx.checks)
        if climbing and (adaptive_off or ctx.config is None) and not computed:
            # *Which* cause this points at depends on the solver. Only a solver
            # that reads `adjustTimeStep` can be missing it; on icoFoam,
            # pisoFoam or simpleFoam a climbing Courant number means the fixed
            # timestep is simply too large.
            #
            # Getting this wrong ranked NUM.MISSING_ADJUSTABLE_DT (score 9)
            # above NUM.CFL_VIOLATION (score 6) on a real pisoFoam blow-up — a
            # diagnosis the solver cannot have, whose canonical fix is the
            # invalid `adjustTimeStep` advice already removed from the proposer.
            # The same solver-awareness, one layer up.
            #
            # And only a case that switched it off: `adjustTimeStep no` written. An absent entry
            # is v2406's default, a fixed step (VER-21), as the case's author shipped it
            # (planarContraction's own controlDict has none): there the climb is the fixed
            # step's, and the step is too large, NUM.CFL_VIOLATION. Before, with VER-21 on by
            # default (0.7.0's release preparation), the catalogue's `cfl_blowup` on
            # planarContraction (deltaT x10, adjustTimeStep left absent) ranked the missing
            # switch first, and its `fixed_dt_on_adaptive_solver` twin, which writes `no`, is
            # the one fault whose repair is to turn it on (the fault catalogue).
            #
            # With no case configuration (a log given alone), the solver is the one the log's own
            # `Exec` line names, the reading `run.solver` already uses (TRD VER-13b).
            solver = (ctx.config.solver if ctx.config is not None
                      else _log_solver(ctx.log_text))
            adaptive_possible = _honours_adaptive_dt(solver, ctx.checks, pair=ctx.pair)
            # With no case configuration, the log itself can show the step adapted: v2406's
            # setDeltaT.H prints `deltaT = <value>` only inside `if (adjustTimeStep)`, and the
            # parser already reads it into each step's `delta_t` (one reading, not a second
            # regex). Then adjustTimeStep was on and the climb is past its maxCo (T-CFL-LOG-SOLVER
            # round 2).
            adapted = (ctx.config is None and adaptive_possible
                       and any(e.payload.delta_t is not None
                               for e in ctx.events_of(EventKind.RESIDUAL)))
            switched_off = (ctx.config is None and not adapted) or \
                (ctx.config is not None and ctx.config.adjust_timestep is False)
            climbing_suggests = (["NUM.MISSING_ADJUSTABLE_DT"]
                                 if adaptive_possible and switched_off
                                 else ["NUM.CFL_VIOLATION"])
            if ctx.config is None:
                title, why = _unconfigured_climbing_words(solver, adaptive_possible, ctx.checks,
                                                          adapted=adapted, pair=ctx.pair)
            elif adaptive_possible is None:
                # A pair with no table (APL-8): whether the solver reads adjustTimeStep is not
                # known for this version, never "it has none" (the review of T-VER-TABLES,
                # finding 3); the cause suggested is the one that holds either way.
                title = "Courant number climbing, whether its timestep adapts not known"
                why = (f"whether {solver or 'this solver'} reads adjustTimeStep is not known "
                       "for this version")
            else:
                title = ("Courant number climbing without adaptive timestep"
                         if adaptive_possible
                         else "Courant number climbing on a fixed timestep")
                why = ("adjustTimeStep off/unknown" if adaptive_possible
                       else f"{solver or 'this solver'} has no adaptive timestep")
            out.append(Finding(
                id="cfl.climbing", checker=self.name,
                title=title,
                # Severity from the tail, like `cfl.max` above. A climb that came
                # back down is the startup transient `cfl.max` already calls INFO.
                # Warning on it here while calling it recovered there was one
                # fact with two answers inside one checker. It raised a WARN on
                # the unmodified hotRoom tutorial (RRD RM-01 v1).
                severity=INFO if recovered else WARN,
                detail=f"Co rose {first_co:.3g} -> {max_co:.3g}; {why}",
                # `value` is the *first* reading, not the peak — cfl.max already
                # carries the peak, and the early one is the more useful number:
                # it describes the flow before divergence corrupted it, so it is
                # what a timestep reduction should be computed from. The fix
                # proposer reads it. Structured rather than left in `detail`,
                # because a consumer that has to parse prose is a consumer that
                # will one day parse it wrongly.
                value=first_co, threshold=limit,
                suggests=[] if recovered else climbing_suggests,
            ))
        return out


#: The one `ddtSchemes` entry VER-13a takes as no time derivative, as v2406 writes it.
STEADY_DDT = "steadyState"

#: `_own_first_courant`'s answer for a section whose series holds no Courant number.
_NOT_JUDGED = object()
#: How much of a cut section the parser is fed at a time while looking for its first value.
_SECTION_CHUNK = 1 << 16


def first_step_holds_courant(residuals) -> bool:
    """0.8.0's reading for `cfl.absurd_at_start`, the default's: whether the series' first
    residual step holds a Courant number, the one value that rule judges. T-CFL-FIRST's re-judge
    record writes it for each verdict, so a flip is traced to a first value 0.8.0 missed."""
    return bool(residuals) and residuals[0].payload.courant_max is not None


def _solver_start_read(section: str) -> bool:
    """TRD VER-32: whether `section` (the judged solver's section of a log) shows the solver's
    start before its first `Time =` line: the judged solver's `Exec :` line (`solvers.judged_exec`,
    the one rule); a `Starting time loop`, which only a solver prints (no utility, no child; the
    parser's section rule reads it as an application's start, `parser.starts_section`), so a
    `-noBanner` solver after a bannered utility (`blockMesh`, then `icoFoam -noBanner`) shows its
    start; or, before any `Exec :` line there, a `Create time` (a `-noBanner` log). A window of a
    run, its head cut away, holds none of them; a child's banner (`postProcess`, `foamListTimes`)
    names no solver, and its `Create time` comes after its own `Exec :` line."""
    from courant.case.solvers import exec_lines, judged_exec
    from courant.watcher import parser as p

    first_time = re.compile(p._RE_TIME.pattern, re.MULTILINE).search(section)
    head = section[:first_time.start()] if first_time else section
    if judged_exec(exec_lines(head)) is not None or p._RE_LOOP_START_IN_TEXT.search(head):
        return True
    first_exec = p._RE_EXEC.search(head)
    before = head[:first_exec.start()] if first_exec else head
    return bool(p._RE_CREATE_TIME.search(before))


def _first_courant(events) -> float | None:
    """The Courant number of the first residual step in `events` that holds one."""
    return next((e.payload.courant_max for e in events
                 if e.kind == EventKind.RESIDUAL and e.payload.courant_max is not None), None)


def _own_first_courant(ctx: CheckContext):
    """TRD VER-32 (`cfl.first_own`): the judged solver's own first Courant number, the first of
    its section's series, as a float; `_NOT_JUDGED` when its series holds none; None where
    0.8.0's rule reads it: no log text, a cut section and no parser to read it with, or a
    section that does not show the solver's start (`_solver_start_read`: a window of a run, whose
    first value is judged as 0.8.0 judges it, so no window's verdict moves).

    The section is the one rule's (`courant.cli.tail.solver_section`: from the banner of the last
    `Exec :` line naming a solver run without `-postProcess` to the next banner that starts an
    application, so a child's banner mid-run ends nothing); the whole log when that rule cuts
    nothing (a log of one application, a `-noBanner` log, a log `log.by_content` already cut).
    A whole log's series is the verdict's own (`ctx.events`); a cut section's is read by a parser
    with the verdict's settings (`ctx.new_parser`) from the section's first line, and only up to
    its first step holding a Courant number. No step another application or a child leaves in
    the series (potentialFoam's `Phi` step, a postProcess `Time =` step with its solves) holds a
    Courant number, so none stands in the solver's place."""
    from courant.cli.tail import solver_section

    text = ctx.log_text
    if text is None:
        return None
    cut = solver_section(text)
    section = text if cut is None else text[cut[0]:cut[1]]
    if not _solver_start_read(section):
        return None
    if cut is None:
        first = _first_courant(ctx.events)
    elif ctx.new_parser is None:
        return None
    else:
        parser = ctx.new_parser()
        first = None
        for at in range(0, len(section), _SECTION_CHUNK):
            first = _first_courant(parser.feed(section[at:at + _SECTION_CHUNK]))
            if first is not None:
                break
        else:
            first = _first_courant(parser.close())
    return _NOT_JUDGED if first is None else first


def declares_steady(config) -> bool:
    """Whether the case declares itself steady, read whole (TRD VER-13a): the case reader read
    its own `system/fvSchemes` as the solver does (`CaseConfig.ddt_read_whole`), `ddtSchemes
    default steadyState`, and every other entry of `ddtSchemes` steadyState too (v2406 looks a
    field's own `ddt(T)` up before the default). The one test, for `steady_courant` and the
    last-corrector reading (`convergence.reads_last_corrector`, VER-35).

    **A finite-area-only solver** (TRD APL-17 as amended 18 Dec 2026, `fa.equations`, behind
    `--checks next`): surfactantFoam, sphereSurfactantFoam and liquidFilmFoam march on the area
    mesh, whose `ddtSchemes` are `system/finite-area/faSchemes`' (facDdt.C), never the volume
    `fvSchemes`'. For such a run the pipeline sets `CaseConfig.area_ddt_steady` from faSchemes
    (`_foam_reader.area_march_declared_steady`, by `steady_entries`, the same rule), and that is
    the answer here. Unset (any other run, or the switch off), the volume declaration's."""
    if config is None:
        return False
    area = getattr(config, "area_ddt_steady", None)
    if area is not None:
        return bool(area)
    return _volume_declares_steady(config)


def _volume_declares_steady(config) -> bool:
    """`declares_steady`'s reading of the case's own `system/fvSchemes` (VER-13a)."""
    if not getattr(config, "ddt_read_whole", None):
        return False
    return steady_entries(config.ddt_scheme, getattr(config, "ddt_terms", None) or {})


def area_fixed_step(solver: str | None, *, pair: Pair | None) -> bool:
    """TRD APL-17 as amended 18 Dec 2026 with VER-13 (`fa.equations`): whether a computed area
    Courant series is held to `COURANT_STABILITY` whatever `controlDict`'s `adjustTimeStep` and
    `maxCo` and `fvSolution`'s `nOuterCorrectors` say (`courant_limit(fixed_step=True)`): the
    solver does not read `adjustTimeStep` (`solvers.honours_adjust_time_step` not True, asked as
    the reading check's item (d) asks it). surfactantFoam, sphereSurfactantFoam and
    liquidFilmFoam read none of the three: their step is controlDict's `deltaT`."""
    from courant.case.solvers import honours_adjust_time_step

    return honours_adjust_time_step(solver, "next", pair=pair) is not True


#: How far a finding's severity is from none, for `_worse_cfl_max`.
_SEVERITY_RANK = {INFO: 0, WARN: 1, CRIT: 2}


def _worse_cfl_max(out: list[Finding], extra: list[Finding]) -> list[Finding]:
    """`out` with the computed area series' `cfl.max` (in `extra`) where `out` has none, or in
    place of `out`'s where it is the more severe (APL-17 as amended, `CourantChecker.run`): a
    finding is only added or made more severe, never removed."""
    new = next((f for f in extra if f.id == "cfl.max"), None)
    if new is None:
        return out
    at = next((i for i, f in enumerate(out) if f.id == "cfl.max"), None)
    if at is None:
        return [new, *out]
    if _SEVERITY_RANK.get(new.severity, 0) > _SEVERITY_RANK.get(out[at].severity, 0):
        return [*out[:at], new, *out[at + 1:]]
    return out


def steady_entries(default: str | None, terms: dict) -> bool:
    """Whether a `ddtSchemes` read whole declares no time derivative: its `default` and every
    other entry (`terms`, {keyword: scheme}) steadyState. The one rule, for `declares_steady`
    (fvSchemes) and the finite-area march (`_foam_reader.area_march_declared_steady`, faSchemes,
    TRD APL-17 as amended)."""
    if (default or "").split() != [STEADY_DDT]:
        return False
    return not any((scheme or "").split() != [STEADY_DDT] for scheme in terms.values())


def steady_courant(config, log_text: str | None = None, checks: str = "default") -> str | None:
    """Why a Courant number the log prints decides nothing on this run, or None (TRD VER-13a).

    **Under `--checks next` only** (`cfl.steady` in `courant.verify.checks.NEXT`): under the
    default this is None for every run, so every `cfl.*` check and `physics.laminar_unstable`'s
    Courant condition are v0.5.0's (GATE-13; every review of VER-13a found a new false accept,
    and its one measured benefit is one false alarm).

    Only the case's own declaration, read from its own `system/fvSchemes` by the case reader,
    every entry of `ddtSchemes`, where foamlib's reading of the file is the solver's
    (`CaseConfig.ddt_read_whole`, `_foam_reader._ddt_read_whole`: no directive, macro,
    slash-scoped keyword or `select` in the file, no `constant/regionProperties`, `ddtSchemes`
    and each of its keywords written once); not a configuration a sidecar, a benchmark's
    `case_facts.json` or an MCP `case_json` states (`CaseConfig.from_view`).

    The file as it is when verified: nothing shows that the solver read this content, since
    v2406 prints no scheme it reads. All a log can show of it is the solver reading a `fvSchemes`
    again during the run (`watcher.parser.reread_fvschemes`, v2406's `Re-reading object
    fvSchemes`), and such a log is judged: its steps before that line ran on the file as it was
    then (the review of 5e2a8d5, a pimpleFoam log of Euler steps at a sustained Co 8 beside a
    steady file). A file edited after the run, or after the last step the log holds, leaves no
    line in it, and is read as edited: that is not checked (TRD VER-13a).

    And only on a run whose log shows the case's default region from its start
    (`watcher.parser.default_region_run`): the log holds the run's command line and its start, and
    neither names a region. A solver run with
    `-region <name>` reads `system/<name>/fvSchemes` (schemesLookup.C's `IOobject(dictName,
    obr.time().system(), obr, ...)`, whose path is `instance()/db_.dbDir()`, IOobject.C, and a
    region's `dbDir()` is its name, polyMesh.C), and pimpleFoam prints "Create mesh for time"
    whatever its region (createDynamicFvMesh.H), so the command line is what shows it (the review
    of hp6/final: `pimpleFoam -region fluid` beside a stale steady top-level `fvSchemes` was
    spared). Nor on a multi-region run: chtMultiRegionFoam builds its regions' meshes alone
    (createMeshes.H, fluid/createFluidMeshes.H), so a case that names regions
    (`CaseConfig.regions`, which only a view sets) or a log that shows them
    (`watcher.parser.names_regions`: its region headers, its `Region: <name> Courant Number`
    lines, which are the only Courant numbers a CHT log prints) is judged; the case reader
    answers no to a case holding `constant/regionProperties`.

    The declaration: `ddtSchemes default steadyState`, with every other entry of
    `ddtSchemes` it writes steadyState too, since v2406 looks a field's own `ddt(T)` up before
    the default (`schemesLookup::lookupDetail::lookup`, src/OpenFOAM/matrices/schemes/
    schemesLookupDetail.C). `steadyStateDdtScheme::fvmDdt` then returns an empty matrix (src/
    finiteVolume/finiteVolume/ddtSchemes/steadyStateDdtScheme/steadyStateDdtScheme.C), so no
    equation holds the time step, and the number `CourantNo.H` prints, 0.5 sum|phi|/V deltaT
    (src/finiteVolume/cfdTools/incompressible/CourantNo.H), is the flux against a pseudo-step.

    Not the solver tables, which `CaseConfig.is_steady` falls back on when `fvSchemes` was not
    read: they name controlDict's `application`, which a copied case may not have run, and no
    solver in them prints a Courant number in v2406 (no file in the directory of any solver in
    `STEADY_SOLVERS` or `V2406_STEADY` under applications/solvers names `CourantNo`, read in the
    pinned image on 25 Oct 2026, but chtMultiRegionSimpleFoam's own
    `fluid/compressibleMultiRegionCourantNo.H`, which none of its files includes; pimpleFoam.C
    and scalarTransportFoam.C include `CourantNo.H`). A log that prints one on such a case was
    written by another solver, so its number is judged: sparing it was a false accept (the review
    of T-WEDGE-MESH, a pimpleFoam log on a case copied from simpleFoam). A local-time-stepping
    case (`localEuler`), every transient case, a case whose `ddtSchemes` was not read or not read
    whole and a run with no configuration are judged as before.
    """
    from courant.verify.checks import enabled

    if not enabled("cfl.steady", checks):
        return None
    if not declares_steady(config):
        return None
    # APL-17 as amended (`fa.equations`): a finite-area-only run's march is declared steady by
    # faSchemes (`declares_steady`); the spare it gives is never wider than the one the switch
    # off gives (the volume declaration's), so the switch only lowers (GATE-26).
    if getattr(config, "area_ddt_steady", None) is not None and \
            not _volume_declares_steady(config):
        return None
    if not _read_as_it_ran(config, log_text):
        return None
    return f"ddtSchemes default {STEADY_DDT}"


def _read_as_it_ran(config, log_text: str | None) -> bool:
    """Whether the case's own top-level `system/fvSchemes`, as read when verified, is the one the
    logged run read (`steady_courant`'s reasons): no region named by the case or the log, a log
    showing the default region from its start, and no `fvSchemes` read again during the run."""
    from courant.watcher.parser import default_region_run, names_regions, reread_fvschemes

    return not (getattr(config, "regions", None) or names_regions(log_text)
                or not default_region_run(log_text) or reread_fvschemes(log_text))


def local_euler_courant(config, log_text: str | None = None,
                        checks: str = "default") -> str | None:
    """Why a Courant number the log prints decides nothing on a local-time-stepping run, or None
    (TRD VER-38 (c); under `reader.noaccept`, behind `--checks next`).

    Local time stepping (`CaseConfig.is_local_euler`, `fv::localEulerDdt::enabled`) gives each
    cell its own step (rhoCentralFoam's `setRDeltaT.H`: `rDeltaT` from each cell's own wave
    speeds and `maxCo`), while the Courant number printed is computed with the global step
    (`centralCourantNo.H`: `CoNum = 0.5*gMax(sumAmaxSf/V)*runTime.deltaTValue()`, printed before
    `setRDeltaT.H` on every step, rhoCentralFoam.C:184-188, v2406). So `cfl.*` neither decides
    nor caps there (`applicability._steady_courant`). Only on the case's own declaration, read
    whole (`CaseConfig.ddt_read_whole`), and a log of the run that read it (`_read_as_it_ran`,
    as VER-13a asks). An LTS run is still held to the residual bar (`case.local_euler`), and a
    provisional accept a set-aside finding would have rejected or capped is `insufficient`
    (`policy.apply_noaccept`)."""
    from courant.verify.checks import READER_NOACCEPT, enabled

    if not enabled(READER_NOACCEPT, checks):
        return None
    if config is None or not getattr(config, "ddt_read_whole", None) \
            or not config.is_local_euler():
        return None
    if not _read_as_it_ran(config, log_text):
        return None
    return "ddtSchemes default localEuler"


def _flow_event(ctx: CheckContext, event: Event) -> bool:
    """Whether a residual climb or plateau is of a field a flow bar may judge (TRD APL-9): not one
    the run's `residual_set_aside` names. An event naming no field is kept."""
    return getattr(event.payload, "field", None) not in ctx.residual_set_aside


class ResidualAnalyzer:
    name = "residual"
    #: Imported, not restated. This was a literal `1e-3` sitting beside
    #: `RESIDUAL_TARGET = 1e-3` in `courant/verification/convergence.py`, which
    #: is the module that exists specifically so this number has one home.
    NOT_CONVERGED = RESIDUAL_TARGET

    def run(self, ctx: CheckContext) -> list[Finding]:
        out: list[Finding] = []
        divs = ctx.events_of(EventKind.DIVERGENCE)
        stalls = ctx.events_of(EventKind.STALL)
        residuals = ctx.events_of(EventKind.RESIDUAL)

        nan_divs = [d for d in divs if is_divergence(d)]
        if nan_divs:
            d = nan_divs[0]
            dp = cast(DivergencePayload, d.payload)   # `events_of` kept DIVERGENCE only
            out.append(Finding(
                id="residual.nan", checker=self.name, title="Residual reached NaN/Inf",
                severity=CRIT, field=dp.field, log_offset=d.log_offset,
                detail=f"field {dp.field} residual became "
                       f"{'NaN' if dp.is_nan else 'Inf'}",
            ))
        slope_divs = [d for d in divs if cast(DivergencePayload, d.payload).slope is not None
                      and _flow_event(ctx, d)]
        if slope_divs:
            d = max(slope_divs, key=lambda e: cast(float, cast(DivergencePayload, e.payload).slope))
            dp = cast(DivergencePayload, d.payload)
            out.append(Finding(
                id="residual.growth", checker=self.name, title="Residuals growing monotonically",
                severity=WARN, field=dp.field, value=dp.slope,
                detail=f"log10-residual slope {dp.slope:.2f}/step on {dp.field}",
                # Only where over-relaxation is actually a candidate.
                #
                # Growing residuals *are* divergence — naming a cause for them
                # unconditionally makes that cause the default answer for every
                # blow-up. `NUM.OVER_RELAXATION` topped three unrelated
                # pitzDaily faults on this suggestion alone, on a case whose
                # relaxation factors are OpenFOAM's own 0.7.
                #
                # Under-relaxation is what damps the outer loop of a *steady*
                # solver, so it is a real candidate when the loop exists and the
                # factors are high — and not otherwise.
                suggests=_growth_suggests(ctx.config, ctx.checks),
            ))
        if any(cast(StallPayload, s.payload).reason == "residual_plateau" and _flow_event(ctx, s)
               for s in stalls):
            out.append(Finding(
                id="residual.plateau", checker=self.name,
                title="Residuals plateaued above tolerance", severity=WARN,
                detail="monitored residual flat while above convergence criterion",
                suggests=["CONV.RESIDUAL_PLATEAU"],
            ))
        elif residuals and not nan_divs and not ctx.events_of(EventKind.CRASH):   # ADP-5
            # A completed-ish run whose final residual is still high — silent
            # non-convergence.
            #
            # **Not on a run that crashed.** "The residuals were above tolerance"
            # is true of every crash ever, and saying it there is restating the
            # failure rather than explaining it. Reported unconditionally it put
            # `CONV.RESIDUAL_PLATEAU` at the top of a missing dictionary, a
            # negative-volume mesh and a wrong turbulence model in one
            # certification run — beating, in the mesh case, a CRITICAL
            # `mesh.negative_volume` that says precisely what is wrong.
            # `worst_final_residual`, not a fourth hand-rolled max().
            #
            # Three places computed this and all three excluded different
            # things. The one in `convergence.py` drops NaN, infinity and phase
            # fractions; this one dropped nothing. On a multiphase run that
            # meant reading `alpha.water` — whose initial residual measures how
            # far the interface MOVED, not how far the solve is from converging,
            # and which never settles because the interface moving is the entire
            # point of the simulation. Every healthy VOF run would have been
            # told its residuals were above tolerance.
            judged = judge_residuals(ctx.events, ctx.config, ctx.checks,
                                     exclude=ctx.zero_components,
                                     set_aside=ctx.residual_set_aside)
            # **Not on a transient run whose case we can read.** A time-marching
            # solve is judged on stability, not on a residual bar: its final
            # initial-residual is a function of the timestep. That is the single
            # definition in `courant/verification/convergence.py::solve_converged`,
            # and the Courant checks above already cover stability. Applying the
            # 1e-3 bar here anyway was the eighth instance of one fact with two
            # implementations. It raised a WARN on 4 of the 7 unmodified
            # tutorials, all transient, and the verifier's first certification
            # (RRD RM-01 v0) is what found it.
            #
            # **The bar is per field** (RRD RM-35, S's decision of 13 Oct 2026): each field
            # against its declared `residualControl` tolerance on a steady run, the flat
            # NOT_CONVERGED where the case declares none. `judge_residuals` decides it, and
            # `ConvergenceCheck` asks the same function, so this finding fires exactly when
            # that check is not OK.
            # Time-accurate, as `ConvergenceCheck` and VER-16b's exclusion ask it: one function,
            # `judged_on_the_bar` (TRD VER-21, VER-19 under `next`; the review of T-WEDGE-MESH).
            transient = not judged_on_the_bar(ctx.config, ctx.checks)
            if judged is not None and judged.over and not transient:
                _, value, threshold = bar_evidence(judged)
                if judged.per_field:
                    detail = (f"final residual {judged.residual:.3g} on {judged.field} > "
                              f"{judged.bar_words()}")
                else:
                    detail = f"final worst residual {judged.worst:.3g} > {self.NOT_CONVERGED}"
                out.append(Finding(
                    id="residual.not_converged", checker=self.name,
                    title="Final residual above convergence criterion", severity=WARN,
                    field=judged.field if judged.per_field else None,
                    value=value, threshold=threshold, detail=detail,
                    suggests=_stall_suggests(ctx.config, ctx.log_text),
                ))
            # **A stalled history under heavy under-relaxation** (`convergence.Stall`): the
            # solver's own "converged" can be spurious when relaxation deflates the residual
            # it compares. Its own finding, so the reason says what was seen, and it is
            # evidence for a plateau, which is what it is.
            if judged is not None and judged.stall is not None and not transient:
                s = judged.stall
                out.append(Finding(
                    id="residual.stalled", checker=self.name,
                    title="Residual history stalled", severity=WARN,
                    field=s.field, value=s.residual, threshold=s.bar,
                    detail=stall_sentence(s),
                    suggests=["CONV.RESIDUAL_PLATEAU"],
                ))
        return out


#: A linear solver told to stop this far from solved is not solving the
#: equation. OpenFOAM's own tutorials sit at 1e-06/0.05 for pressure; the
#: loosest anything ships with is 1e-04.
LOOSE_TOLERANCE = 1e-4
LOOSE_REL_TOL = 0.2

#: A solve as v2406 prints it (`SolverPerformance::print`, LduMatrix/SolverPerformance.C):
#: `<solver>:  Solving for <name>`, then `, Initial residual = ...` or, for a singular matrix,
#: `:  solution singularity`. <name> is a `word`, the field's (with a component's name after it
#: on each component of a vector or tensor), and a word may hold a ':' (a cloud's fields are
#: `IOobject::scopedName(cloud, ...)`, `kinematicCloud:alpha`, MPPIC's Implicit.C, the separator
#: IOobject.C's `scopeSeparator`) or a ',', so the name runs to what follows it. A region header
#: (`Solving for fluid region <name>`) and MULES' `MULES: Solving for <name>` have neither after
#: the word, so they are not read as solves.
_SOLVED = re.compile(r"Solving for (\S+?)(?:, Initial residual = |:  solution singularity)")
#: The line every v2406 solver prints before it reads its case (createTime.H: `Info<< "Create
#: time\n"`): a log that holds it holds the run from its start, and so any solve made before the
#: time loop (interFoam's pcorr, initCorrectPhi.H).
_CREATE_TIME = re.compile(r"^Create time[ \t\r]*$", re.MULTILINE)
#: Solves a log shows whatever SolverPerformance's switch is: viewFactor.C prints its `qr` solve
#: unconditionally (`solverPerf.print(...)`, no log level).
_PRINTED_ANYWAY = frozenset({"qr"})
#: GAMG's coarsest level, which GAMGSolverSolve.C prints under GAMG's own debug switch
#: (`(log_ >= 2) || debug`), and at 2 that switch prints GAMG's every cycle of a field
#: (`(log_ >= 2) || (debug >= 2)`) whatever SolverPerformance's is: its line says the log's
#: solves need not have printed at SolverPerformance's level.
_GAMG_DEBUG = "coarsestLevelCorr"


def _solved_names(log_text: str | None) -> set[str] | None:
    """The names the log shows solved, as printed (`_SOLVED`), or None when it shows no solve at
    all (no log, as in `courant preflight`, a log whose solves are silenced, a window of output
    with none in it): nothing can then be said not to have been solved."""
    names = {m.group(1) for m in _SOLVED.finditer(log_text or "")}
    return names or None


def _solves_print(solvers: dict, printed: set[str]) -> bool:
    """Whether the log proves that a solve under a solver entry with no `log` of its own prints a
    line: SolverPerformance's debug switch is on. A solve prints when
    `solverControls.getOrDefault<int>("log", solverPerformance::debug)` is not 0
    (fvScalarMatrix.C, fvMatrixSolve.C, faMatrixSolve.C), and the switch is one for every type
    (SolverPerformance.H: `ClassName("SolverPerformance")`, etc/controlDict: `SolverPerformance
    1`), which a case can turn off (`DebugSwitches`). It is on when the log shows a solve made at
    its level: no entry declares a non-zero `log` (its own level), the log shows a solve other
    than one printed whatever the switch (`_PRINTED_ANYWAY`), and GAMG's debug switch, which
    prints GAMG's cycles whatever SolverPerformance's is, is not raised (`_GAMG_DEBUG`). The
    review of 25 Oct 2026: with `SolverPerformance 0` and `log 1` on p alone the log shows p
    alone, and that says nothing of what else was solved."""
    if _GAMG_DEBUG in printed:
        return False
    if any(getattr(s, "log", None) not in (None, 0) for s in solvers.values()):
        return False
    return bool(printed - _PRINTED_ANYWAY)


def _unsolved_pcorr(solvers: dict, log_text: str | None) -> set[str]:
    """The solver entries of a `pcorr` the run never solved, by their keys.

    v2406 solves pcorr only in `CorrectPhi` (CorrectPhi.C, and the overset and cavitating
    solvers' own correctPhi.H, every file of its source and solvers that names pcorr), on a field
    named `pcorr` looked up as `pcorr` or `pcorrFinal` (`pcorr.select(...)`); pimpleFoam calls it
    only when the mesh moved or changed and `correctPhi` is on (pimpleFoam.C: `if
    (mesh.changing()) { ... if (correctPhi) { #include "correctPhi.H"`; createDyMControls.H:
    `correctPhi` defaults to `mesh.dynamic()`), interFoam once before its time loop on any mesh
    (initCorrectPhi.H). An entry is left out only when all of these hold:
    - only a pcorr lookup reads it: every name its key matches begins with `pcorr`
      (`wordre.literal_prefix`; v2406 looks no other such name up). An entry any other name may
      read (`".*"`, `"(p|pcorr)"`, `"rho.*|pcorr.*"`) is judged, whatever the log shows: a
      solver may look an entry up by a name no line prints (reactingFoam's species, solved as
      `YiEqn.solve("Yi")` and printed as `Solving for CH4`, YEqn.H; the review of 25 Oct 2026);
    - the log holds the run from its start (`_CREATE_TIME`) and shows solves, none of a name
      beginning `pcorr`;
    - a pcorr solve under the entry would have printed: its own `log` is not 0 and is set, or it
      is unset and the log proves SolverPerformance's switch on (`_solves_print`)."""
    from courant.case import wordre

    printed = _solved_names(log_text)
    if printed is None or not _CREATE_TIME.search(log_text or ""):
        return set()
    if any(name.startswith("pcorr") for name in printed):
        return set()
    level_on = _solves_print(solvers, printed)
    out = set()
    for key, spec in solvers.items():
        pattern = len(key) >= 2 and key[0] == key[-1] == '"'
        if not (wordre.literal_prefix(key[1:-1]) if pattern else key).startswith("pcorr"):
            continue
        log = getattr(spec, "log", None)
        if log == 0 or (log is None and not level_on):
            continue
        out.add(key)
    return out


def used_solvers(config, log_text: str | None) -> dict:
    """The `fvSolution` solver entries this run used, by their keys: every entry but those of a
    `pcorr` the log shows the run never solved (`_unsolved_pcorr`). One definition, for
    `solver.loose_tolerance` and the cause a residual left above its bar suggests
    (`_stall_suggests`).

    A linear solver's tolerance says how far a field is solved only where the field is solved,
    and pcorr is solved only when the mesh moves (or once, at interFoam's start): on a static
    mesh its entry, written in many tutorials, is never read (an internal evaluation on rebuilt runs, 22
    Oct 2026, rejected four healthy conformal Couette controls on it). Where it is solved its
    tolerance is judged as before, and so is every other entry, as in v0.5.0: which entry a
    solve read is not in its line (a lookup by another name, a solve silenced), so the log
    proves an entry unused only where the one field that reads it is never solved."""
    solvers = getattr(config, "linear_solvers", None) or {}
    unsolved = _unsolved_pcorr(solvers, log_text)
    return {k: s for k, s in solvers.items() if k not in unsolved}


def loose_solvers(config, log_text: str | None) -> dict:
    """The used solver entries (`used_solvers`) told to stop far from solved."""
    return {field: s for field, s in used_solvers(config, log_text).items()
            if (s.tolerance is not None and s.tolerance > LOOSE_TOLERANCE)
            or (s.rel_tol is not None and s.rel_tol > LOOSE_REL_TOL)}


#: Above this a relaxation factor is doing little to damp the outer loop. Below
#: it, blaming one for a divergence is blaming a number the engineer took from
#: OpenFOAM's own tutorials.
RELAXATION_SUSPECT = 0.8

#: A relaxation factor of 1.0 applies the full correction every iteration —
#: there is no under-relaxation left. Anything below it is a choice OpenFOAM's
#: own tutorials make routinely (`pitzDaily` ships 0.9), so it is not evidence
#: of anything.
RELAXATION_UNDAMPED = 1.0
#: Relaxed and never damping an equation: v2406's steady solvers relax `rho`, the thermo's
#: density, after the energy and pressure equations (`rho.relax()`), each of those damped by its
#: own factor; at 1 the new density is taken. Its own tutorials ship `rho 1` in 16 steady
#: fvSolution files (all 5 buoyantSimpleFoam ones, 8 chtMultiRegionSimpleFoam regions,
#: overRhoSimpleFoam hotCylinder, rhoPorousSimpleFoam angledDuct implicit and
#: simpleReactingParcelFoam verticalChannel; tests/fixtures/v2406_rho_relaxation.txt), so it is
#: no over-relaxation (T-RELAX-RHO: a measured false alarm, fixed on by default in 0.7.0).
RELAXATION_NOT_DAMPING = frozenset({"rho"})


def _damps_nothing(name: str) -> bool:
    """Whether a factor's field damps no equation (`RELAXATION_NOT_DAMPING`), a multi-region
    case's key (`rho@region1`, VER-3d) by its field."""
    return name.partition("@")[0] in RELAXATION_NOT_DAMPING


def undamped_relaxation(factors: Mapping[str, float | None]) -> dict[str, float]:
    """The factors that leave nothing to damp: at `RELAXATION_UNDAMPED` or above, less those
    that damp no equation (`RELAXATION_NOT_DAMPING`). The one test, for `scheme.relaxation`
    and the knowledge base's `relaxation_high` predicate."""
    return {f: v for f, v in (factors or {}).items()
            if v is not None and v >= RELAXATION_UNDAMPED and not _damps_nothing(f)}


def _growth_suggests(config, checks: str = "default") -> list[str]:
    """Whether over-relaxation is a candidate for these growing residuals: on a steady case, as
    `scheme.relaxation` asks it (`is_steady` under `checks`; v2406's solver tables under `next`,
    TRD VER-21)."""
    if config is None or not config.is_steady(checks):
        return []
    factors = config.relaxation_factors or {}
    hot = any(v is not None and v >= RELAXATION_SUSPECT and not _damps_nothing(f)
              for f, v in factors.items())
    return ["NUM.OVER_RELAXATION"] if hot else []


def _stall_suggests(config, log_text: str | None = None) -> list[str]:
    """What a run that finished above tolerance most likely means.

    Both `NUM.SOLVER_TOLERANCE` and `CONV.RESIDUAL_PLATEAU` list
    `residual.not_converged` in their signatures, so they scored identically and
    the `suggests` tiebreak decided every one of them — always for the plateau,
    including on a case whose pressure solver had been told to stop at 0.1.

    We can do better than a constant, because the case says which it is. A
    linear solver that stops far from solved *is* the explanation; a properly
    converged inner solve that still leaves the outer residual flat is a
    plateau. Reading the tolerance is the difference between guessing and
    knowing, and it is right there in `fvSolution`, for a solver entry the run used
    (`used_solvers`).
    """
    return ["NUM.SOLVER_TOLERANCE"] if loose_solvers(config, log_text) else \
        ["CONV.RESIDUAL_PLATEAU"]


from courant.verification.bounding import (  # noqa: E402 - the one definition (bounding.py)
    bounding_by_field,
)


def _bounding_by_field(ctx: CheckContext) -> dict[str, tuple[int, bool]]:
    """Per field: excursions, and whether they all happened during startup.

    Delegates to `courant.verification.bounding`, the one place this is answered. The grade's
    `TurbulenceBoundsCheck` asks the same function, so they cannot disagree.
    """
    return bounding_by_field(ctx.events)


class BoundingChecker:
    name = "bounding"
    TURB_FIELDS = {"k", "epsilon", "omega", "nut"}

    def run(self, ctx: CheckContext) -> list[Finding]:
        by_field = _bounding_by_field(ctx)
        if not by_field:
            return []
        out: list[Finding] = []
        for f, (c, settled) in sorted(by_field.items(),
                                      key=lambda kv: kv[1][0], reverse=True):
            out.append(Finding(
                # THE ID CARRIES THE DISTINCTION, because a knowledge base that
                # keys on `bounding.k` is a third place this question gets
                # answered, and it answered it differently. Startup relaxation
                # and a field still being clipped at the end are different facts
                # and do not get to share a name.
                id=f"bounding.{f}.startup" if settled else f"bounding.{f}",
                checker=self.name, title=f"Field {f} bounded {c}x",
                severity=INFO if settled else (WARN if c >= 3 else INFO),
                field=f, value=float(c),
                detail=(f"{f} clipped {c} times, all while the solve was still "
                        "settling from its initial field — normal startup "
                        "relaxation, not a fault"
                        if settled else
                        f"{f} still being clipped late in the solve ({c} times "
                        "in total)"),
                # Startup relaxation is evidence for nothing. A finding that
                # explains a healthy run explains nothing at all.
                suggests=[] if settled else self._suggests_for(f, ctx.config, ctx.checks),
            ))
        return out

    def _suggests_for(self, field: str, config, checks: str = "default") -> list[str]:
        """What clipping *this* field, on *this* case, is evidence for.

        `["BC.TURB_INLET", "NUM.OVER_RELAXATION"]` for every turbulence field
        regardless of the case was the standing weakness in this file, and it
        cost real rankings: two INFO bounding findings put `BC.TURB_INLET` at
        the top of three unrelated pitzDaily faults, including one whose fault
        was *literally* an unbounded scheme on `div(phi,k)`.

        The case answers the question. If the field's own convection term is
        discretised without bounding, that is the mechanism — central
        differencing on a positive-definite quantity overshoots below zero and
        OpenFOAM clips it. Only when the discretisation is already bounded does
        the inlet condition become the interesting hypothesis, because then
        something else put the field out of range.

        Unbounded as `scheme.unbounded_div` reads it, in the run's mode (`judged_unbounded`).
        """
        if field not in self.TURB_FIELDS:
            return []
        unbounded = judged_unbounded(config, checks)
        if any(term.lower().endswith(f"{field.lower()})") for term in unbounded):
            return ["NUM.UNBOUNDED_SCHEME"]
        return ["BC.TURB_INLET", "NUM.OVER_RELAXATION"]


#: The scheme vocabulary now lives in `courant/case/schemes.py`.
#:
#: It used to live here, and a second, older copy of the same rule lived in the
#: knowledge base's `unbounded_div` config predicate. When this one was corrected
#: to read `limitedLinear` as bounded, that one was not — so the KB went on
#: scoring `NUM.UNBOUNDED_SCHEME` on every RAS case and put it in the wrong
#: answer of eight of twelve failing certification scenarios. One definition now.


def _adaptive_is_off(config, checks: str = "default") -> bool:
    """Whether this case is running on a fixed timestep.

    `adjust_timestep is False` is not the same question, and using it cost a
    whole certification run. A solver that cannot adapt has no reason to carry
    an `adjustTimeStep` entry, so `pisoFoam/RAS/cavity` — and most real
    fixed-timestep cases — simply omit it and parse as **None**. The gate never
    fired on exactly the population it was written for.

    The symptom was baffling until the config was printed: making these findings
    solver-aware moved The Bench's top-1 from 67% to 73% and changed nothing at
    all on real cases, because the synthetic fixtures *do* write
    `adjustTimeStep no` explicitly. A fixture diverging from the world.

    So: explicitly off, or absent on a solver that could never have honoured it.
    Absent on a solver that *does* read it is left alone — there the default
    matters and guessing would be a different bug.

    **Under `--checks next` (`solvers.v2406`, TRD VER-21) the default is read, not
    guessed:** v2406 reads it as `getOrDefault("adjustTimeStep", false)`
    (`createTimeControls.H`, `readTimeControls.H`), so absent is off on every solver, as
    `courant_limit` already takes it. Without that, completing the adaptive table would have
    silenced `cfl.climbing` on every newly listed solver whose case omits the entry, which is
    a fixed timestep.
    """
    if config is None:
        return False
    if config.adjust_timestep is False:
        return True
    from courant.verify.checks import enabled

    if config.adjust_timestep is None and enabled("solvers.v2406", checks):
        return True
    return (config.adjust_timestep is None
            and not _honours_adaptive_dt(config.solver, checks,
                                         pair=getattr(config, "pair", None)))


def _honours_adaptive_dt(solver: str | None, checks: str = "default", *,
                         pair: Pair | None) -> bool:
    """Whether this solver reads `adjustTimeStep` at all (v2406's own table under `next`).

    Imported lazily to keep `courant.case` out of this module's import graph.
    """
    from courant.case.solvers import honours_adjust_time_step

    return honours_adjust_time_step(solver, checks, pair=pair)


def _log_solver(log_text: str | None) -> str | None:
    """The solver the log's own `Exec` line names (`solvers.solver_exec`, the reading
    `run.solver` uses), or None when none does. Imported lazily, as `_honours_adaptive_dt`."""
    from courant.case.solvers import solver_exec

    ex = solver_exec(log_text)
    return ex.program if ex is not None else None


#: `cfl.climbing`'s title when the run's timestep control was not read (TRD VER-13b).
_CONTROL_NOT_READ = "Courant number climbing, its timestep control not read"


def _unconfigured_climbing_words(solver: str | None, adaptive_possible: bool,
                                 checks: str = "default", *,
                                 adapted: bool = False, pair: Pair | None) -> tuple[str, str]:
    """`cfl.climbing`'s title and the clause after "Co rose a -> b; " for a run judged with no
    case configuration (TRD VER-13b). It says a solver has no adaptive timestep only when the
    capability table says the solver does not read `adjustTimeStep`; that the step adapted when
    the log printed an adapted `deltaT` (`adapted`); and otherwise that whether the step adapts
    is not known."""
    from courant.case.solvers import is_known

    if adaptive_possible and adapted:
        return ("Courant number climbing with an adaptive timestep",
                (f"{solver} printed an adapted deltaT, so adjustTimeStep was on; with no case "
                 "configuration given its maxCo was not read"))
    if adaptive_possible:
        return (_CONTROL_NOT_READ,
                (f"{solver} reads adjustTimeStep, and with no case configuration given and no "
                 "adapted deltaT in the log, whether it was on is not known"))
    if is_known(solver, checks, pair=pair):
        return ("Courant number climbing on a fixed timestep",
                f"{solver} has no adaptive timestep")
    if solver:
        return (_CONTROL_NOT_READ,
                (f"{solver} is not in Courant's solver table, and with no case "
                 "configuration given whether its timestep adapts is not known"))
    return (_CONTROL_NOT_READ,
            ("the log names no solver, and with no case configuration given whether the "
             "timestep adapts is not known"))


def _unbounded_scheme_symptom(ctx: CheckContext) -> str | None:
    """What in *this run* an unbounded convection scheme could actually explain.

    An unbounded scheme is a **predisposition**, not a fault. `div(phi,U) Gauss
    linear` is what the OpenFOAM project itself ships for `icoFoam/cavity`, and
    it is the right choice there: pure central differencing on a laminar Re=10
    lid-driven cavity. Reported unconditionally, the finding scored
    `NUM.UNBOUNDED_SCHEME` at 6.0 on every case that had one — enough to
    displace the true cause in eight of the twelve scenarios that failed the
    first full certification matrix, including a Courant blow-up, three mesh
    faults and a wrong turbulence model.

    So it is reported only alongside the symptom it actually produces: a
    transported field being **bounded** (clipped) during the solve. That is the
    textbook consequence of an unbounded discretisation overshooting, and it is
    specific — OpenFOAM prints `bounding k, min: -0.003 max: 0.4` precisely when
    a scheme has driven a quantity outside its physical range.

    Two things are deliberately *not* symptoms:

    * **A climbing Courant number.** That is a timestep problem at any
      discretisation, and treating it as scheme evidence is exactly how the
      false ranking arose in the first place.
    * **A residual going non-finite.** This was tried, and it is too weak:
      *every* blow-up ends with a NaN somewhere, so it re-admitted the finding
      on three mesh faults and a bad initial field, where the scheme is
      blameless. Being the last thing to break is not being the cause.

    Same precedent as `scheme.fixed_dt` below — say it only where it is
    actionable. Returns the evidence, so the finding can quote it.
    """
    bounded_fields = sorted(f for f, (_, settled) in _bounding_by_field(ctx).items()
                            if not settled and f != "?")
    if bounded_fields:
        return f"fields still being bounded late in the solve: {', '.join(bounded_fields)}"
    return None


_FATAL_SIGNATURES = [
    # `Entry 'method' not found in dictionary "system/fvSchemes/wallDist"` is one
    # of the most common errors OpenFOAM emits and Courant read nothing from it.
    # It is what a real case does when a chosen model needs configuration the
    # case does not carry — swapping kEpsilon for kOmegaSST asks for a wall
    # distance method, and the run dies naming the exact missing entry. The
    # diagnosis was *empty*: `crash.fatal` fired, no KB entry references it, and
    # the answer to "what went wrong" was nothing at all, on a log that says
    # precisely what went wrong.
    (re.compile(r"Entry '[^']+' not found in dictionary", re.I),
     "ENV.MISSING_DICT", "a required dictionary entry is missing"),
    (re.compile(r"cannot find file|No such file|Cannot open file", re.I),
     "ENV.MISSING_DICT", "missing file/dictionary"),
    (re.compile(r"numberOfSubdomains|processor directories", re.I),
     "ENV.DECOMP_MISMATCH", "decomposition mismatch"),
    # Read from what `blockMesh` and `checkMesh` actually print in v2406, not
    # from what "negative volume" sounds like it should be. On the inverted
    # hexahedron the certification pipeline injects, the real output is
    #
    #     zero or negative pyramid volume: -0.0166667 for face 4
    #     --> FOAM FATAL IO ERROR: (openfoam-2406)
    #     Block hex (0 1 2 3 4 5 6 7) ... is inside-out
    #
    # and the pattern `negative volume` matches neither line — "negative
    # *pyramid* volume" has a word in between, and the fatal error says
    # "inside-out". So the one signature that names this fault could not fire on
    # the fault. `tests/fixtures/real_openfoam/blockMesh_negative_volume.log` is
    # that log, committed, so the next edit here is checked against the solver
    # rather than against a memory of it.
    (re.compile(r"negative (?:cell |pyramid )?volume|inside-out", re.I),
     "MESH.NEGATIVE_VOLUME", "negative cell volume"),
]

#: Reverse flow is **not** a fatal signature and was removed from the list above.
#:
#: OpenFOAM says "reverse flow" in routine places. `pisoFoam/RAS/cavity` — a
#: healthy tutorial — contains
#:
#:     setFlow1:
#:         operating mode: function
#:         reverse flow direction at time: 1
#:
#: which is the `setFlow` function object *announcing its own configuration*.
#: Matching it produced `crash.reversed_outflow` at CRITICAL on a perfectly good
#: run, and because it is critical it then outranked the true cause: a CFL
#: blow-up on that case was diagnosed as a boundary-condition problem.
#:
#: Genuine reverse flow at an outlet is still worth reporting — it is a real
#: taxonomy entry — but it is a *recurring* condition, not a one-line
#: announcement, and it is a warning rather than a crash. Hence the count.
_RE_REVERSE_FLOW = re.compile(r"reverse flow", re.I)

#: Below this, reverse flow is noise: a function-object banner, or a single
#: transient at startup that the solver rode out.
REVERSE_FLOW_MIN_OCCURRENCES = 5


class CrashSignatureChecker:
    name = "crash"

    def run(self, ctx: CheckContext) -> list[Finding]:
        crashes = ctx.events_of(EventKind.CRASH)
        log = ctx.log_text or ""
        out: list[Finding] = []

        # Only look for *why it crashed* when it actually crashed. These patterns
        # name fatal conditions, and scanning the whole log unconditionally meant
        # a healthy run could be handed a CRITICAL crash finding — which is both
        # wrong and, being critical, loud enough to outrank the real cause.
        if crashes:
            for rx, code, label in _FATAL_SIGNATURES:
                if rx.search(log):
                    out.append(Finding(
                        id=f"crash.{code.split('.')[-1].lower()}", checker=self.name,
                        title=f"Fatal signature: {label}", severity=CRIT,
                        detail=f"log matched {label!r}", suggests=[code],
                    ))

        # Reverse flow, counted rather than matched once — see the note above.
        reversals = len(_RE_REVERSE_FLOW.findall(log))
        if reversals >= REVERSE_FLOW_MIN_OCCURRENCES:
            out.append(Finding(
                id="flow.reversed_outflow", checker=self.name,
                title="Persistent reverse flow at a boundary", severity=WARN,
                value=float(reversals),
                detail=f"reverse flow reported {reversals} times",
                suggests=["BC.REVERSED_OUTFLOW"],
            ))
        if crashes and not out:
            c = crashes[0]
            out.append(Finding(
                id="crash.fatal", checker=self.name, title="Solver crashed",
                severity=CRIT, log_offset=c.log_offset,
                detail=f"solver exited abnormally (tag={cast(CrashPayload, c.payload).tag})",
            ))
        # dedupe by id (a signature may match twice)
        seen: dict[str, Finding] = {}
        for f in out:
            seen.setdefault(f.id, f)
        return list(seen.values())


# ---------------------------------------------------------------------------
# Static (config / mesh) checkers
# ---------------------------------------------------------------------------


class MeshChecker:
    name = "mesh"

    def run(self, ctx: CheckContext) -> list[Finding]:
        m = ctx.mesh
        if m is None:
            return []
        out: list[Finding] = []
        if m.n_negative_volume_cells and m.n_negative_volume_cells > 0:
            out.append(Finding(
                id="mesh.negative_volume", checker=self.name, title="Negative cell volumes",
                severity=CRIT, value=float(m.n_negative_volume_cells),
                detail=f"{m.n_negative_volume_cells} cell(s) with negative volume",
                suggests=["MESH.NEGATIVE_VOLUME"],
            ))
        if m.max_non_orthogonality is not None and m.max_non_orthogonality > 70:
            corr = ctx.config.n_non_orthogonal_correctors if ctx.config else None
            # A multi-region case's correctors are its regions' (TRD VER-3e, read under
            # `case.regions.whole`), each named by its place.
            from courant.case.config import region_place
            from courant.verify.checks import REGIONS_WHOLE, enabled

            per = {region_place(ctx.config.regions, t): c.get("n_non_orthogonal_correctors")
                   for t, c in ctx.config.region_correctors.items()} \
                if ctx.config is not None and enabled(REGIONS_WHOLE, ctx.checks) else {}
            said = ("nNonOrthogonalCorrectors " + ", ".join(
                f"{t} {c if c is not None else 'not set (0)'}" for t, c in per.items())
                if per else f"nNonOrthogonalCorrectors={corr}")
            out.append(Finding(
                id="mesh.non_orthogonality", checker=self.name,
                title="High mesh non-orthogonality", severity=WARN,
                value=m.max_non_orthogonality, threshold=70.0,
                detail=f"max non-orthogonality {shown(m.max_non_orthogonality, 1)} deg, {said}",
                suggests=["MESH.SKEWNESS"],
            ))
        # VER-7d: on faces with an area, when checkMesh's maximum is a zero-area face's quotient
        # by ROOTVSMALL on an `empty` patch (`MeshQuality.skewness`); "not assessed" names them.
        skew = m.skewness()
        if skew is not None and skew > SKEW_THRESHOLD:
            out.append(Finding(
                id="mesh.skewness", checker=self.name, title="High mesh skewness",
                severity=WARN, value=skew, threshold=SKEW_THRESHOLD,
                detail=f"max skewness {shown(skew, 2)}", suggests=["MESH.SKEWNESS"],
            ))
        if m.max_aspect_ratio is not None and m.max_aspect_ratio > 1000:
            out.append(Finding(
                id="mesh.aspect_ratio", checker=self.name, title="Extreme aspect ratio",
                severity=WARN, value=m.max_aspect_ratio, threshold=1000.0,
                detail=f"max aspect ratio {shown(m.max_aspect_ratio, 0)}",
                suggests=["MESH.ASPECT_RATIO"],
            ))
        return out


#: Up to this magnitude a metric prints in fixed notation with its own places, as it always has;
#: past it, in three significant figures. A zero-area face gave checkMesh a skewness of
#: 2.5475503e+146 on the committed wedge pipe, which `:.2f` printed as a number of 147 digits
#: (TRD VER-7d).
FIXED_BELOW = 1e4


def shown(value: float, places: int) -> str:
    """A metric for a finding's sentence, in a few significant figures whatever its size."""
    return f"{value:.{places}f}" if abs(value) < FIXED_BELOW else f"{value:.3g}"


class SchemeToleranceChecker:
    name = "scheme"

    def run(self, ctx: CheckContext) -> list[Finding]:
        c = ctx.config
        if c is None:
            return []
        out: list[Finding] = []

        # A linear solver told to stop far from solved — read from the case,
        # not from the log.
        #
        # **This is the silent-error class, and nothing else covered it.** On
        # `pisoFoam/RAS/cavity` with the pressure solver set to `tolerance 0.1`
        # the run completes, reaches a final residual of 8.55e-03 and is graded
        # A. Every log-based checker is therefore quiet and correct to be quiet
        # — the run really did converge — so the orchestrator's
        # `_physics_is_suspect` gate returned before diagnosing and Courant said
        # nothing at all about a pressure equation being solved to one part in
        # ten. The product claims it finds "failures *and* physically wrong
        # results"; a wrong result that converges is exactly the second half.
        #
        # Safe against the tutorials by a clear margin, measured rather than
        # assumed: across all seven healthy cases in the corpus the loosest
        # tolerance anyone ships is **1e-05** and the loosest relTol is **0.1**,
        # against thresholds of 1e-04 and 0.2. The two faulted cases sit at 0.1
        # and 0.01.
        #
        # **Only a solver entry the run used** (`used_solvers`, TRD VER-5a): a tolerance says how
        # far a field is solved where the field is solved, and the log says which were. A
        # `pcorr` entry on a static mesh is never read (pimpleFoam solves pcorr only after the
        # mesh moved, with `correctPhi` on), and it rejected four healthy Couette controls of
        # an internal evaluation on rebuilt runs. With no solve in the log (`courant preflight`, which has
        # no run) every entry counts, as before.
        slack = loose_solvers(c, ctx.log_text)
        if slack:
            worst_field, worst = max(
                slack.items(), key=lambda kv: kv[1].tolerance or 0.0)
            out.append(Finding(
                id="solver.loose_tolerance", checker=self.name,
                title="Linear solver tolerance far looser than any tutorial ships",
                severity=WARN, field=worst_field, value=worst.tolerance,
                threshold=LOOSE_TOLERANCE,
                detail=(f"{', '.join(sorted(slack))} solved to "
                        f"tolerance {worst.tolerance!r} / relTol "
                        f"{worst.rel_tol!r}; OpenFOAM's own tutorials use "
                        f"1e-06 to 1e-05"),
                suggests=["NUM.SOLVER_TOLERANCE"],
            ))
        # Relaxation with nothing left to damp — and **only on a steady solver**.
        #
        # The threshold was 0.9 with no solver gate, and both halves were wrong
        # against OpenFOAM's own tutorials. `simpleFoam/pitzDaily` ships
        # `equations { U 0.9; ".*" 0.9; }` and converges perfectly well;
        # `interFoam/damBreak` ships `".*" 1.0`, which is harmless because a
        # transient PIMPLE loop with `nOuterCorrectors 1` has no outer iteration
        # to relax. So this fired on two unmodified tutorials, and because
        # `NUM.OVER_RELAXATION` then scored 6.0 — finding, config predicate and
        # suggestion together — it topped three unrelated pitzDaily faults whose
        # relaxation was exactly what the tutorial shipped.
        #
        # 0.9 is a number OpenFOAM's own authors choose. **1.0 is the one that
        # means something**: it removes the damping entirely, which is precisely
        # what the `over_relaxation` fault injects and what an engineer does by
        # accident. And on a transient solve the setting is inert, so saying
        # anything about it there is noise.
        # Steady by construction only: a local-time-stepping case has a pseudo time derivative
        # to damp it, and v2406's LTS tutorials ship `".*" 1` (TRD VER-19).
        hot = undamped_relaxation(c.relaxation_factors) if c.is_steady(ctx.checks) else {}
        if hot:
            worst_f, worst_v = max(hot.items(), key=lambda kv: kv[1])
            out.append(Finding(
                id="scheme.relaxation", checker=self.name,
                title="Relaxation factor(s) too high", severity=WARN,
                field=worst_f, value=worst_v, threshold=0.9,
                detail=f"relaxationFactors { {k: round(v,3) for k,v in hot.items()} }",
                suggests=["NUM.OVER_RELAXATION"],
            ))
        # unbounded divergence scheme on a convection term
        # In the run's mode: under `case.braced_values` a `multivariateSelection` entry of a field
        # the solver never solves is not judged (TRD VER-34, amended 18 Dec 2026).
        unbounded = judged_unbounded(c, ctx.checks)
        symptom = _unbounded_scheme_symptom(ctx)
        if unbounded and symptom:
            out.append(Finding(
                id="scheme.unbounded_div", checker=self.name,
                title="Unbounded divergence scheme on transported field", severity=WARN,
                detail=f"div schemes without bounding: {unbounded}; {symptom}",
                suggests=["NUM.UNBOUNDED_SCHEME"],
            ))
        # Fixed timestep with no adaptivity — but only worth saying for a solver
        # that *could* have adapted. icoFoam, pisoFoam and simpleFoam have no
        # other mode, so reporting it there is noise that also mis-suggests
        # NUM.MISSING_ADJUSTABLE_DT, a cause those solvers cannot have.
        # Not on a local-time-stepping case under `next` (VER-19): its step is per cell, set from
        # maxCo, whatever `adjustTimeStep` says.
        # And only where the case switched adaptivity off (`adjustTimeStep no` written), the
        # knowledge base's `fixed_dt_no_adaptivity`: an absent entry is v2406's default fixed step
        # (VER-21), the step the case's author chose, as planarContraction's tutorial ships it;
        # saying "without adjustTimeStep" there cites NUM.MISSING_ADJUSTABLE_DT on a run whose
        # step was simply too large (0.7.0's release preparation: the catalogue's `cfl_blowup`).
        if (c.adjust_timestep is False and not c.marches_to_steady_state(ctx.checks)
                and c.delta_t is not None
                and _honours_adaptive_dt(c.solver, ctx.checks, pair=ctx.pair)):
            out.append(Finding(
                id="scheme.fixed_dt", checker=self.name,
                title="Fixed timestep without adjustTimeStep", severity=INFO,
                value=c.delta_t, detail=f"deltaT={c.delta_t}, adjustTimeStep off",
                suggests=["NUM.MISSING_ADJUSTABLE_DT"],
            ))
        return out


class BoundaryConfigChecker:
    name = "bc"

    def run(self, ctx: CheckContext) -> list[Finding]:
        c = ctx.config
        if c is None:
            return []
        # over-constrained p-U: patches fixing both p and U (aggregated into one finding). The
        # pressure is the one the solver solves, p_rgh included, under `--checks next` (PRE-5).
        bad = c.overconstrained_patches(ctx.checks)
        if not bad:
            return []
        if bad == c.overconstrained_patches():          # v0.5.0's finding, word for word
            detail = f"patches fix both p and U (fixedValue/fixedValue): {bad}"
        else:
            pairs = {patch: next(f"{p} {c.boundary[patch][p]}" for p in ("p_rgh", "p")
                                 if c.boundary[patch].get(p) in PRESSURE_FIXING)
                     for patch in bad}
            detail = ("patches fix both the solved pressure and U: "
                      + ", ".join(f"{patch} ({pair}, U fixedValue)"
                                  for patch, pair in pairs.items()))
        return [Finding(
            id="bc.overconstrained", checker=self.name,
            title="Over-constrained pressure-velocity coupling", severity=WARN,
            location=",".join(bad),
            detail=detail,
            suggests=["BC.OVERCONSTRAINED_PU"],
        )]


class PhysicsChecker:
    name = "physics"

    def run(self, ctx: CheckContext) -> list[Finding]:
        c = ctx.config
        if c is None:
            return []
        out: list[Finding] = []
        # The top-level `nu` as written; under `--checks next` also each phase's `nu`, and a
        # `mu` divided by the density the case's equation of state gives (PRE-6,
        # `courant.case.viscosity`, the one definition). One finding, naming each out of range.
        bad = [v for v in viscosities(c, ctx.checks) if v.out_of_range]
        if bad:
            out.append(Finding(
                id="physics.nu", checker=self.name, title="Suspicious viscosity value",
                severity=WARN, value=_nu_value(bad[0]),
                detail="; ".join(_nu_words(v) for v in bad),
                suggests=["PHYS.TRANSPORT_UNITS"],
            ))
        # A laminar model on a run that will not settle.
        #
        # Two signatures, because turbulence modelled as laminar fails in two
        # ways and the checker only knew one. It can blow up — residuals growing
        # with a slope — and that was covered. Far more often it simply *never
        # converges*: the flow is genuinely turbulent, the laminar equations have
        # no steady solution for it, and the residuals sit above tolerance
        # forever without ever misbehaving badly enough to look like divergence.
        #
        # Missing the second one had a specific cost. `PHYS.LAMINAR_TURBULENT`
        # was left scoring on its config predicate alone, with no Finding behind
        # it — so on the one fixture where it ranked first it cited no evidence,
        # which is the Phase-1 definition of done ("every diagnosis cites at
        # least one real Finding") failing quietly rather than loudly.
        # ...and the discriminator that stops it firing on every laminar case
        # that ever failed: **there is no Courant violation**.
        #
        # A laminar solve that went unstable and a laminar solve whose timestep
        # was too large look identical in the residuals — both grow, both may
        # crash. What separates them is whether the flow outran the timestep.
        # If the Courant number breached its stability limit, the timestep is
        # the explanation and the turbulence model is a bystander. If it did
        # not, then the numerics were fine and the physics is the remaining
        # candidate.
        #
        # That is what makes this a finding rather than an observation about
        # `simulationType`, and without it the check would fire on every
        # `icoFoam` blow-up in the corpus.
        #
        # **The Courant condition is v0.5.0's** (`_courant_within`): no step above the run's
        # limit, a Courant number read or not. Asking a steady case for one read on a time step
        # (VER-5a's first form, 25 Oct 2026) changed no verdict on any measured run, only reasons,
        # and took the finding from the legacy bench's laminar case, so it was not kept; on a
        # time-marching run it accepted a laminar LTS run that never settled (the review of 25
        # Oct 2026). Under `--checks next` (VER-13a, `cfl.steady`), on a case whose own
        # `fvSchemes` declares `ddtSchemes default steadyState` (`steady_courant`), the number
        # read is not held against the limit: it decides nothing of the run, so it does not rule
        # the laminar model out either, and the finding says it was not judged.
        #
        # By default unchanged (H-LAMINAR-TRANSIENT, decided by S on 26 Oct 2026): on a
        # time-marching run "never reached tolerance" is the flat bar the gate's own convergence
        # check does not apply to such a run (`residual.not_converged`'s transient exclusion, TRD
        # VER-21), and a periodic laminar
        # flow ends above it at a large enough step (the second look's cylinder at Re 100,
        # rejected on this finding alone). Excluding it as `residual.not_converged` does would
        # accept the certification corpus's hotRoom `laminar_on_turbulent` fault and 28
        # Courant-10K hotRoom twins this finding alone rejects, and no reading of the residual
        # history separates them from the cylinder (TRD VER-5a, the record of 25 Oct 2026).
        #
        # **The case's own regime numbers, under `--checks next`** (VER-5b, S's decision on
        # H-LAMINAR-TRANSIENT, 26 Oct 2026; `LAMINAR_REGIME`): on a time-marching run, where the
        # flat bar is not the gate's convergence test (VER-21), the residual history is weighed
        # against what the case's numbers say of its regime (`CheckContext.laminar`). Every
        # number the case gives below its flow's laminar bound: the residual history is not
        # evidence of turbulence, so the finding is not raised on it, and the verdict says why
        # (`laminar_spared_sentence`). A number above its flow's turbulent bound: the finding
        # cites it. Otherwise, or with no number, nothing changes. A crash keeps the finding.
        # No number bounds a flow something else drives (the review of 26 Oct 2026): neither
        # reading gives one with a moving mesh or a source, and the Rayleigh number has an upper
        # bound only where buoyancy alone moves the fluid (`CheckContext.still`).
        reading = ctx.laminar
        if reading is not None and reading.raises:
            died, stalled_high = reading.died, reading.stalled_high
            cited = reading.cited
            # TRD VER-33: a finding raised on a stalled high residual with no regime number cited
            # names the deciding field, its final residual and its bar (`_laminar_bar`); one
            # that cites a number keeps that number's value and bound; a crash or oscillation
            # alone carries no bar.
            evidence = _laminar_bar(reading, ctx.checks) \
                if stalled_high and not died and not cited else None
            if evidence is not None:
                field, value, threshold = evidence
            else:
                field = None
                value = cited[0].lower if cited else None
                threshold = cited[0].turbulent if cited else None
            signature = reading.signature
            if signature:
                detail = (_laminar_words(c) + ", " + _courant_words(c, ctx.log_text, ctx.checks)
                          + ", and the solve "
                          + ("terminated abnormally" if died
                             else "never reached tolerance" if stalled_high
                             else "oscillates/grows")
                          + "".join(f"; {_cited_words(n)}" for n in cited))
                if reading.inflow is not None:
                    detail += f"; {_inflow_words(reading.inflow)}"
            else:                               # VER-42 (18 Dec): the inflow alone raises it
                detail = (_laminar_words(c) + ", the solver's log selected no turbulence model, "
                          f"and {_inflow_words(reading.inflow)}")
                field = value = threshold = None
            out.append(Finding(
                id="physics.laminar_unstable", checker=self.name,
                title=("Laminar model with unstable residuals" if signature
                       else LAMINAR_INFLOW_TITLE),
                # WARN when the run failed outright with the timestep in range:
                # a laminar model on a turbulent flow is then the likely reason,
                # not a footnote. INFO when it is only oscillating, which many
                # things cause. Raised on the inflow alone (VER-42, 18 Dec): INFO, since it
                # does not show the flow turbulent; the verdict holds the accept (`held`).
                severity=WARN if signature and (stalled_high or died) else INFO,
                detail=detail,
                field=field, value=value, threshold=threshold,
                suggests=["PHYS.LAMINAR_TURBULENT"],
            ))
        # A laminar model on a case heated from below that its own numbers call turbulent, on a
        # mesh that cannot resolve that turbulence directly (TRD VER-17): neither modelled nor
        # resolved, whatever the residuals do. The estimate is `courant.case.regime`'s, and both
        # of its numbers are bounds that understate the case against the run. It does not reach
        # the 3 hotRoom `laminar_on_turbulent` twins RM-35 version 2 accepted blind (044, 083,
        # 092): their heater and their cold floor share a level, so no length is provable.
        # Behind `--checks next` until 0.6.0 (GATE-13).
        from courant.verify.checks import enabled

        if enabled("physics.laminar_regime", ctx.checks):
            regime = ctx.buoyant                # read once: VER-5b's Rayleigh number is this one
            if regime is not None and regime.turbulent and regime.unresolved:
                t_cold, t_hot = regime.temperatures
                out.append(Finding(
                    id="physics.laminar_regime", checker=self.name,
                    title="Laminar model on a turbulent buoyant flow the mesh cannot resolve",
                    severity=WARN, value=regime.rayleigh, threshold=RA_TRANSITION,
                    detail=(f"laminar turbulence type; walls held at {t_hot:g} K lie at least "
                            f"{regime.height:.3g} m below walls held at {t_cold:g} K, so the "
                            f"Rayleigh number is at least {regime.rayleigh:.2g}, above the "
                            f"{RA_TRANSITION:.0e} at which natural "
                            f"convection turns turbulent; and the mean cell, "
                            f"{regime.cell:.3g} m, is {regime.cell / regime.kolmogorov:.3g} "
                            f"times the largest the Kolmogorov scale can be "
                            f"({regime.kolmogorov:.2g} m), where a direct simulation needs at "
                            f"most {DNS_SPACING:.3g} times"),
                    suggests=["PHYS.LAMINAR_TURBULENT"],
                ))
        return out


def _bound(x: float) -> str:
    return f"{x:g}"


#: TRD VER-42 as amended 18 Dec 2026: the title of a `physics.laminar_unstable` raised on the
#: inflow alone (`LaminarReading.inflow`), with no residual signature.
LAMINAR_INFLOW_TITLE = "Laminar model on a turbulent inflow"


def _inflow_words(inflow: str | None) -> str:
    """The inflow clause of `physics.laminar_unstable` (VER-42, 18 Dec 2026)."""
    return f"its inflow feeds turbulence into the flow ({inflow})"


def laminar_inflow_sentence(reading: LaminarReading | None) -> str | None:
    """What the verdict says when VER-42's inflow reading (18 Dec 2026, `LAMINAR_INFLOW`) raised
    `physics.laminar_unstable` or added to it: the regime fact read, in every zone, whatever the
    verdict. None otherwise."""
    if reading is None or reading.inflow is None:
        return None
    return ("Laminar model on a turbulent inflow: the solver's log selected no turbulence model, "
            f"and {_inflow_words(reading.inflow)}. A laminar model represents that turbulence "
            "only where the mesh resolves it directly or the flow is slow enough for it to "
            "decay, and neither is read, so the run is not accepted on this evidence.")


def _basis(n: RegimeNumber, on: str) -> str:
    return f"{n.flow}, {on}" if on else n.flow


def _cited_words(n: RegimeNumber) -> str:
    """A regime number above its flow's turbulent bound, as `physics.laminar_unstable` cites it
    (VER-5b): its lower bound, which is what the claim rests on."""
    return (f"the case's {n.name} number is at least {n.lower:.3g} ({_basis(n, n.lower_on)}), "
            f"above {_bound(n.turbulent)}, {n.turbulent_words}")


def laminar_spared_sentence(reading: LaminarReading | None) -> str | None:
    """What the verdict says when VER-5b set a transient laminar run's residual history aside
    (`LaminarReading.spared`), so `physics.laminar_unstable` was not raised; None otherwise. The
    numbers are upper bounds, each below its flow's laminar bound. Numbers and fixed words only:
    no name the case wrote."""
    spared = reading.spared if reading is not None else ()
    if not spared:
        return None
    # `spared` is non-empty, so `reading` is not None.
    what = ("residuals that end above the flat 1e-3 bar"
            if cast(LaminarReading, reading).stalled_high
            else "residuals that oscillate or grow")
    numbers = "; ".join(f"its {n.name} number is at most {n.upper:.3g} "
                        f"({_basis(n, n.upper_on)}), below {_bound(n.laminar)}, "
                        f"{n.laminar_words}" for n in spared)
    return (f"Laminar model with unstable residuals: not raised. The case's own numbers say its "
            f"flow is laminar: {numbers}. So this time-marching run's {what} are not evidence "
            "of turbulence, and it is judged on stability, as the convergence check judges a "
            "time-marching run.")


def _nu_value(v: Viscosity) -> float:
    """The `nu` a `physics.nu` finding carries: the bound nearer the range, as it understates."""
    return v.lo if v.source == "nu" or v.hi >= NU_MIN else v.hi


def _nu_words(v: Viscosity) -> str:
    """One viscosity out of range, for `physics.nu`'s sentence. The top-level `nu`'s words are
    v0.5.0's exactly. A phase is named by its pseudonym (`Viscosity.alias`, `phase1`): its name
    is the case author's, and a finding reaches the Evidence Bundle."""
    if v.source == "mu":
        spread = f"{v.lo:.3g}" if v.lo == v.hi else f"{v.lo:.3g} to {v.hi:.3g}"
        where = (f"{v.region} mu (constant/{v.region}/thermophysicalProperties, {v.region} by "
                 "its place in constant/regionProperties)" if v.region is not None else "mu")
        return (f"{where}={v.mu:g} Pa s gives nu {spread} m^2/s ({v.basis}), "
                f"outside typical fluid range [{NU_MIN:g}, {NU_MAX:g}]")
    if v.phase is not None:
        alias = v.alias or "a phase"
        return (f"{alias} nu={v.lo:g} m^2/s (constant/transportProperties, {alias} by its "
                "place in `phases`) is outside typical fluid range [1e-8, 1e-2]")
    return f"nu={v.lo:g} m^2/s is outside typical fluid range [1e-8, 1e-2]"


def _laminar_words(c: CaseConfig) -> str:
    """What made the run laminar, for a finding's sentence: `simulationType laminar` (v0.5.0's
    words), or a model whose `turbulence` switch is off (VER-17a, under `--checks next`)."""
    if (c.turbulence_type or "").strip().lower() == "laminar":
        return "laminar turbulence type"
    return (f"{c.turbulence_type} {c.turbulence_model or 'model'} with its turbulence switch "
            "off (no model equation solved)")


def _courant_words(c: CaseConfig, log_text: str | None = None, checks: str = "default") -> str:
    """What `physics.laminar_unstable` says of the Courant number, as `_courant_within` judged it:
    v0.5.0's words, or, under `--checks next` where VER-13a holds no number against the limit
    (`steady_courant`), that it was not judged, which is what the verdict's "not assessed" line
    says of it too. Under the default, v0.5.0's words on every run."""
    spared = steady_courant(c, log_text, checks)
    return ("Courant number within its stability limit" if spared is None
            else f"Courant number not judged ({spared})")


def _laminar_bar(reading: LaminarReading, checks: str) -> tuple[str | None, float, float] | None:
    """TRD VER-33 (T-UNSEEN-CAPS): the field, final residual and bar a `physics.laminar_unstable`
    raised on a stalled high residual names, under `decide.applicability` (the default since
    1.0.0; off under `--checks 0.8.0`, so 0.8.0's bytes hold). None where it names none. The
    named change's one switch."""
    from courant.verify.checks import enabled

    if reading.bar is None or not enabled(DECIDE_APPLICABILITY, checks):
        return None
    return reading.bar


def bar_evidence(judged: ResidualJudgement) -> tuple[str | None, float, float]:
    """The deciding field, its value and the bar a "finished above its bar" finding names: the
    field's own final residual and bar where a field is held to a bar other than the flat target
    (`per_field`), else the worst final residual against the flat target. One selection, for
    `residual.not_converged` and `physics.laminar_unstable` (TRD VER-33). Under the flat target
    the worst residual is taken over every reading of every field, so the field is named only when
    that residual is the deciding field's own final one; otherwise None, never another field's
    name beside it (T-UNSEEN-CAPS review, 17 Dec 2026)."""
    if judged.per_field:
        return judged.field, judged.residual, judged.bar
    own = judged.final.get(judged.field) == judged.worst
    return (judged.field if own else None), judged.worst, RESIDUAL_TARGET


def _over_the_bar(ctx: CheckContext) -> ResidualJudgement | None:
    """The residual judgement of a run that ran to the end with its residuals still above
    tolerance (`_finished_above_tolerance`), or None."""
    if ctx.events_of(EventKind.CRASH) or diverged(ctx.events):         # ADP-5: one definition
        return None
    residuals = ctx.events_of(EventKind.RESIDUAL)
    if not residuals:
        return None
    judged = judge_residuals(ctx.events, ctx.config, ctx.checks,  # the same bar
                             exclude=ctx.zero_components, set_aside=ctx.residual_set_aside)
    return judged if judged is not None and judged.over else None


def _finished_above_tolerance(ctx: CheckContext) -> bool:
    """Whether the run ran to the end with its residuals still above tolerance.

    The bar `residual.not_converged` uses (`judge_residuals`), read from the events directly
    because checkers do not see each other's findings, but without its transient exclusion: on a
    time-marching run this is the evidence the hotRoom `laminar_on_turbulent` fault is rejected
    on. S decided it stays evidence by default (H-LAMINAR-TRANSIENT, 26 Oct 2026); under
    `--checks next` the case's own regime numbers may set it aside (VER-5b, `LaminarReading`).
    """
    return _over_the_bar(ctx) is not None


def _courant_within(ctx: CheckContext) -> bool:
    """Whether the run's Courant number stayed within the limit that applies to this run
    (VER-13), as `physics.laminar_unstable` says it did.

    Under the default checks v0.5.0's test, exactly, on every run (its `not
    _courant_breached(ctx)`: no step above the limit).
    Under `--checks next` (VER-13a, `cfl.steady`; T-WEDGE-MESH): on a case that declares
    `ddtSchemes default steadyState` (`steady_courant`), the number is a pseudo-step's and
    decides nothing, so it is not held against the limit here either: a number that decides
    nothing of the run explains nothing of it, and does not silence the finding (one fact, one
    answer; the review of T-WEDGE-MESH).

    Elsewhere v0.5.0's test stands: no step above the limit, a line before the loop included,
    and a Courant number need not have been read. A steady run with no Courant number keeps the
    finding too: asking for one there (VER-5a's first form, 25 Oct 2026) changed no verdict on any
    measured run, only reasons, and took the finding from the legacy bench's laminar case, so
    v0.5.0's test was kept, which can only add a finding. A local-time-stepping solver prints none
    inside its loop (rhoPimpleFoam.C, interFoam.C: `if (LTS) { #include "setRDeltaT.H" } else
    { #include "CourantNo.H" ...`), and the default parser does not read every solver's line
    (rhoCentralFoam's `Mean and max Courant Numbers`, centralCourantNo.H). Under the default
    such a run is transient, so no residual bar holds it, and this finding is what rejects one
    that never settled (the review of 25 Oct 2026: asking for a Courant number there accepted a
    laminar LTS run stopped far from steady, and decided H-LAMINAR-TRANSIENT, which is S's)."""
    residuals = ctx.events_of(EventKind.RESIDUAL)
    if steady_courant(ctx.config, ctx.log_text, ctx.checks) is None:   # VER-13a, under next
        limit, _ = courant_limit(ctx.config)
        if any(cast(ResidualPayload, e.payload).courant_max is not None
               and cast(float, cast(ResidualPayload, e.payload).courant_max) > limit
               for e in residuals):
            return False
    return True


class CaseIntegrityChecker:
    """Say when we could not read the case, rather than reasoning as if we had.

    Every other config checker starts `if c is None: return []` or reads a field
    that is `None`, so a case whose `controlDict` failed to parse produces
    *silence* — indistinguishable from a case that is fine. That is the worst
    available outcome: the engineer gets a diagnosis built on a config we never
    actually read, with nothing anywhere saying so.

    Reachable on real cases. `foamDictionary -set` rewrites a dictionary with
    its `#include` directives expanded, and OpenFOAM's own `pisoFoam/RAS/cavity`
    expands into `fields ( U { mean on; ... } );` — a list containing an inline
    dictionary, which foamlib cannot parse. Any case an engineer has edited with
    OpenFOAM's own tool can arrive in this state.

    WARN, not CRITICAL: the run itself may be perfectly healthy, and a healthy
    tutorial must never produce a CRITICAL finding. What is wrong is our reading
    of it, and that is what the finding says.
    """

    name = "case"

    def run(self, ctx: CheckContext) -> list[Finding]:
        from courant.case.config import region_place_path

        out: list[Finding] = []
        # A region's dictionary is named by the region's place (`system/region2/fvSolution`,
        # T-MULTI-REGION): a region's name is the case author's word, and a finding reaches the
        # Evidence Bundle. No region, no change: every other path is as v0.6.0 named it.
        regions = (getattr(ctx.config, "regions", None) or []) if ctx.config else []

        def named(f: str) -> str:
            return region_place_path(regions, f) if regions else f

        unreadable = getattr(ctx.config, "unreadable", None) if ctx.config else None
        if unreadable:
            out.append(Finding(
                id="case.unreadable_dict", checker=self.name,
                title="Case dictionary could not be parsed", severity=WARN,
                value=float(len(unreadable)),
                detail="; ".join(f"{named(f)}: {why}" for f, why in sorted(unreadable.items()))
                       + " — findings that depend on these files are unavailable, "
                         "not absent",
            ))
        # TRD VER-3b: a value the dictionary writes through a `$macro`, an `#include` or `#calc`
        # that the reader did not follow. Parsed, so not `case.unreadable_dict`; not read, so
        # not absent either. The detail names the file, the key path (a phase by its place in
        # `phases`) and how the value is written, never the value written
        # (`CaseConfig.unread_keys`): a Finding reaches the Evidence Bundle a model and the cloud
        # see. What the case wrote is said locally only (`unread_values_sentence`). A reader
        # limitation (`policy.READER_LIMITATIONS`): it decides no verdict, in either mode.
        unread = getattr(ctx.config, "unread_values", None) if ctx.config else None
        if unread:
            keys = getattr(ctx.config, "unread_keys", None) or {}
            out.append(Finding(
                id="case.unread_value", checker=self.name,
                title=UNREAD_VALUES_TITLE, severity=WARN,
                value=float(len(unread)),
                detail="; ".join(f"{named(f)}: {keys.get(f) or 'a value'}" for f in sorted(unread))
                       + UNREAD_VALUES_TAIL,
            ))
        return out


UNREAD_VALUES_TITLE = "Case values were not read as the solver read them"
UNREAD_VALUES_TAIL = " — findings that depend on them are unavailable, not absent"


def unread_values_sentence(config) -> str | None:
    """`courant verify`'s "not assessed" and `courant preflight`'s "not checked" sentence for the
    values the case reader did not read as the solver read them (TRD VER-3b), quoting what the
    case wrote (`CaseConfig.unread_values`). Local output only: the finding `case.unread_value`
    says the same in fixed vocabulary."""
    unread = getattr(config, "unread_values", None) if config is not None else None
    if not unread:
        return None
    return (UNREAD_VALUES_TITLE + ": "
            + "; ".join(f"{f}: {why}" for f, why in sorted(unread.items())) + UNREAD_VALUES_TAIL)


DEFAULT_CHECKERS: list[Checker] = [
    CourantChecker(), ResidualAnalyzer(), BoundingChecker(), CrashSignatureChecker(),
    MeshChecker(), SchemeToleranceChecker(), BoundaryConfigChecker(), PhysicsChecker(),
    CaseIntegrityChecker(),
]


def run_all_checkers(ctx: CheckContext,
                     checkers: list[Checker] | None = None) -> FindingSet:
    """Run every checker in deterministic order; collect id-unique Findings."""
    fs = FindingSet()
    for checker in (checkers or DEFAULT_CHECKERS):
        for finding in checker.run(ctx):
            if finding.id not in fs.ids:
                fs.add(finding)
    return fs
