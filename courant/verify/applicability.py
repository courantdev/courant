"""Where each check applies, and the decision it feeds (TRD APL-3, APL-4; docs/specs/
spec-applicability.md D3, D4, D6, D10).

Every registry entry of `courant.verify.kinds` gets `applies(subject) -> (bool, why)` here,
attached with `dataclasses.replace` (`REGISTRY`, `BY_ID`), without rewriting an entry:

- `law`: wherever its conditions hold, read from the case's fingerprint
  (`courant.case.fingerprint`) and the solver tables (`courant.case.solvers`). Only a fact that
  was read and breaks a condition silences a law: an `unknown` fact never does, so deleting a
  file cannot turn a law off (D10).
- `contract`: where the criterion is written and the solver's own source stops the run on it
  (`solvers.stops_on_criterion`, APL-8's generated table). The bar that names the criterion
  written (`@own`) is decided from the one judgement (`bar_of`); the specification's items always
  apply where a specification is given.
- `practice`: only on a case whose fingerprint is a measured kind (`in_envelope`, the envelope
  `courant/data/envelope.json`: the seven certification families' membership keys, and, per
  practice entry, the kinds it was measured on). A membership fact that was not read cannot
  place a run outside: a run is outside only when a fact that was read differs from every
  measured kind's. So no deletion of a file silences a rule of practice either, and the
  committed runs whose stored case has no mesh (`constant/polyMesh` not kept) stay members.
- `reader_limitation`: decides what it decided before (INV-3: a finding of it never decides).

Two applicability conditions that were their own switches are, under `decide.applicability`,
the `applies` of their checks and act whether or not the envelope is assessed, as they acted
before (D3): VER-13a's `cfl.steady` (a declared steady solve's Courant number decides nothing:
`checkers.steady_courant`, the one definition) for every `cfl.*` entry, and VER-5b's
`physics.laminar_unstable.regime` (the case's own regime numbers set the residual history aside:
`LaminarReading.spared`) for `physics.laminar_unstable`. The checkers then raise the finding and
it does not decide, where before they did not raise it.

A run with no case directory (a stored configuration view: the Courant Test's 31 runs, a corpus
sidecar, an MCP `case_json`; `Fingerprint.source == "view"`) is not assessed: every check decides
as it does without the switch, and the decision says why (`NOT_ASSESSED_VIEW`). Stricter, never
an escape.

Which bar a two-bar finding or result fired on is re-asked of the one definition its check asked
(`kinds.BAR_EVIDENCE`): `judge_residuals` and its `own` fields, `judged_on_the_bar`,
`peak_courant` against `COURANT_ABSURD`, `courant_bar`. No summary text is parsed.

Deterministic: no clock, no randomness, no network, no model (INV-1). Nothing here decides a
verdict: `courant.verify.policy.deciding` is the one function that says what may decide.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache

from courant.verify import kinds

#: The envelope file's schema id (APL-6, T-COVERAGE-SCHEMA: per measured kind, the rules of
#: practice admitted there and the measurements that admit each).
ENVELOPE_SCHEMA = "courant.envelope/1"
#: Where the packaged envelope lives (written by `scripts/package_data.py` from
#: `tests/fixtures/fingerprint/certification.json` and the registry; never read from `tests/`).
ENVELOPE_FILE = "envelope.json"
#: The decision's sentence when a run has no case directory (D4, the orchestrator's rule).
NOT_ASSESSED_VIEW = "applicability not assessed: no case directory"
#: The decision's sentence when the packaged envelope cannot be read: every check decides.
NOT_ASSESSED_NO_ENVELOPE = "applicability not assessed: the measured envelope could not be read"
UNKNOWN = "unknown"


# ---------------------------------------------------------------- the envelope
@lru_cache(maxsize=1)
def envelope() -> dict | None:
    """The packaged envelope (`courant/data/envelope.json`), or None when it cannot be read."""
    from courant.data import DATA

    try:
        data = json.loads((DATA / ENVELOPE_FILE).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schema") != ENVELOPE_SCHEMA:
        return None
    return data


def envelope_document(certification: dict) -> dict:
    """The envelope `scripts/package_data.py` packages: from the certification fixture's
    families (`tests/fixtures/fingerprint/certification.json`), each family's membership key and
    digest, and every practice entry whose measured domain is the certification families
    (`kinds.CERTIFICATION_FAMILIES`), measured on all seven. One writer: the test holds the
    packaged file equal to this."""
    from courant.case.fingerprint import MEMBERSHIP

    families = certification["families"]
    measured = sorted(families)
    admitted = [e for e in kinds.REGISTRY
                if e.kind == kinds.PRACTICE and e.domain == kinds.CERTIFICATION_FAMILIES]
    # APL-6 (T-COVERAGE-SCHEMA): per measured kind, each rule of practice admitted there and the
    # committed measurement files that admit it (the entry's own `measured_in`: the
    # certification results and RM-35 version 2, both measured on all seven families).
    return {
        "schema": ENVELOPE_SCHEMA,
        "source": "tests/fixtures/fingerprint/certification.json",
        "membership": list(MEMBERSHIP),
        "kinds": {name: {"membership": families[name]["membership"],
                         "membership_digest": families[name]["membership_digest"],
                         "practice": {e.id: sorted(e.measured_in) for e in admitted}}
                  for name in measured},
        "practice": {e.id: measured for e in admitted},
    }


def envelope_json(certification: dict) -> bytes:
    """`envelope_document` as the packaged bytes."""
    return (json.dumps(envelope_document(certification), indent=1, sort_keys=True)
            + "\n").encode()


def _value(v):
    return list(v) if isinstance(v, tuple) else v


def in_envelope(fingerprint, env: dict | None = None) -> tuple[str | None, str]:
    """(the measured kind the fingerprint is a member of, why), or (None, why it is outside).

    A member agrees with a kind's membership key on every fact it read; a fact not read
    (`unknown`) matches any value, since it is no evidence that the case is another kind. Of
    several kinds that agree, the first by name."""
    env = env if env is not None else envelope()
    if env is None:
        return None, NOT_ASSESSED_NO_ENVELOPE
    mine = {k: _value(v) for k, v in fingerprint.membership()}
    for name in sorted(env["kinds"]):
        key = env["kinds"][name]["membership"]
        if all(mine.get(f) == UNKNOWN or mine.get(f) == key.get(f) for f in key):
            unread = membership_unread(fingerprint, name, env)
            return name, (f"a measured kind ({name})"
                          + (f"; not read: {', '.join(unread)}" if unread else ""))
    return _outside(mine, env)


def membership_unread(fingerprint, kind: str | None, env: dict | None = None) -> tuple[str, ...]:
    """The facts of measured `kind`'s membership key that `fingerprint` did not read (each
    matched as a wildcard by `in_envelope`), sorted; () for no kind."""
    env = env if env is not None else envelope()
    if kind is None or fingerprint is None or env is None or kind not in env["kinds"]:
        return ()
    mine = {k: _value(v) for k, v in fingerprint.membership()}
    return tuple(sorted(f for f in env["kinds"][kind]["membership"] if mine.get(f) == UNKNOWN))


def _outside(mine: dict, env: dict) -> tuple[None, str]:
    for f in env.get("membership") or sorted(mine):
        seen = {_json(env["kinds"][n]["membership"].get(f)) for n in env["kinds"]}
        if mine.get(f) != UNKNOWN and _json(mine.get(f)) not in seen:
            return None, f"outside the measured envelope: {f} {_shown(mine.get(f))} is no measured kind's"
    return None, "outside the measured envelope: no measured kind has these facts together"


def _json(v) -> str:
    return json.dumps(v, sort_keys=True)


def _shown(v) -> str:
    if isinstance(v, list):
        return "[" + ", ".join(str(x) for x in v) + "]" if v else "none"
    return str(v)


# ---------------------------------------------------------------- the subject
@dataclass(frozen=True)
class Subject:
    """What `applies` is asked of: the case's fingerprint, and the readings the checks used (the
    same objects, so each bar is re-asked of the one definition its check asked)."""

    fingerprint: object | None
    events: tuple = ()
    config: object | None = None
    solver: str | None = None
    log_text: str | None = None
    checks: str = "default"
    zero_components: tuple[str, ...] = ()
    #: `CheckContext.laminar` (`checkers.LaminarReading`), for VER-5b's condition.
    laminar: object | None = None
    #: APL-9's fields that are not the flow's (`ResidualScope.set_aside`, `CheckContext.
    #: residual_set_aside`): the residual checks judged without them, so their bar is re-asked
    #: without them too.
    residual_set_aside: frozenset[str] = frozenset()
    #: The case directory, for a law's condition read from the case's files; None for a view.
    case_dir: str | None = None
    #: The envelope, when a test gives one; else the packaged one.
    env: dict | None = field(default=None, compare=False)
    #: TRD APL-11 (D10): the fingerprint whose membership places the run in the envelope, when a
    #: binding specification pins membership facts (`courant.spec.fingerprint_items.pinned`: the
    #: reference's value for each fact it pins, the run's for the rest); None: `fingerprint`.
    #: Only the envelope (`kind`) is asked of it; laws and contracts read the run's own facts.
    envelope_fingerprint: object | None = field(default=None, compare=False)

    @cached_property
    def not_assessed(self) -> str | None:
        """Why the envelope and the laws' and contracts' conditions are not asked, or None."""
        fp = self.fingerprint
        if fp is None or getattr(fp, "source", "view") != "case":
            return NOT_ASSESSED_VIEW
        if (self.env if self.env is not None else envelope()) is None:
            return NOT_ASSESSED_NO_ENVELOPE
        return None

    @cached_property
    def kind(self) -> tuple[str | None, str]:
        """`in_envelope`'s answer for this run: of the specification's membership where a
        binding specification pins it (`envelope_fingerprint`), else of the run's fingerprint."""
        fp = self.envelope_fingerprint if self.envelope_fingerprint is not None \
            else self.fingerprint
        return in_envelope(fp, self.env)

    @property
    def application(self) -> str | None:
        """The solver: the fingerprint's application where it was read, else the verdict's."""
        app = getattr(self.fingerprint, "application", None)
        return app if app and app != UNKNOWN else self.solver

    def fact(self, name: str):
        """A fact of the fingerprint, `unknown` when there is none."""
        return getattr(self.fingerprint, name, UNKNOWN) if self.fingerprint is not None \
            else UNKNOWN


# ---------------------------------------------------------------- the bars
def bar_of(code: str, subject: Subject) -> str | None:
    """Which bar a finding or result of `code` fired on, for a two-bar id (`kinds.BAR_EVIDENCE`),
    re-asked of the one definition its check asked; None for a one-bar id."""
    if code not in kinds.BAR_EVIDENCE:
        return None
    from courant.verification.convergence import (
        COURANT_ABSURD,
        courant_bar,
        judge_residuals,
        judged_on_the_bar,
        peak_courant,
    )

    if code == "cfl.max":
        return courant_bar(subject.config)
    events = list(subject.events)
    if code == "convergence.residual" and not judged_on_the_bar(subject.config, subject.checks):
        peak = peak_courant(events)
        return "absurd" if peak is not None and peak > COURANT_ABSURD else "stability"
    judged = judge_residuals(events, subject.config, subject.checks,
                             exclude=subject.zero_components,
                             set_aside=subject.residual_set_aside)
    if judged is not None and set(judged.over) & judged.own and stops_on_its_own(subject) is True:
        return "own"
    # TRD APL-3, amended by S (25 Nov 2026): on a steady solve the flat bar is a law (`@steady`,
    # `kinds.REGISTRY`, `STEADY_CONVERGENCE`), on every other march a rule of practice
    # (`@default`).
    steady = f"{code}@steady" in STEADY_CONVERGENCE and _steady(subject)[0]
    return "steady" if steady else "default"


def stops_on_its_own(subject: Subject) -> bool | None:
    """Whether the run's solver ends the run on its own `residualControl` (APL-8's table,
    `solvers.stops_on_criterion`, under the dictionary `solvers.residual_control_loop` names)."""
    from courant.case import solvers

    app = subject.application
    loop = solvers.residual_control_loop(app)
    if loop is None:
        return False if app and solvers.stops_on(app) is not None else None
    return solvers.stops_on_criterion(app, f"{loop}/residualControl")


# ---------------------------------------------------------------- the conditions
Answer = tuple[bool, str]


def _steady_courant(s: Subject) -> Answer:
    """VER-13a (`cfl.steady`), as `cfl.*`'s applicability: a declared steady solve's Courant
    number is pseudo-time and decides nothing (`checkers.steady_courant`, the one definition)."""
    from courant.diagnosis.checkers import steady_courant

    why = steady_courant(s.config, s.log_text, s.checks)
    if why is not None:
        return False, f"a declared steady solve ({why}): its Courant number decides nothing (VER-13a)"
    return True, "not a declared steady solve"


def _laminar_regime(s: Subject) -> Answer:
    """VER-5b (`physics.laminar_unstable.regime`), as the finding's applicability: every regime
    number the case gives is below its flow's laminar bound, so the residual history is not
    evidence of turbulence (`LaminarReading.spared`, the one definition)."""
    spared = getattr(s.laminar, "spared", ()) if s.laminar is not None else ()
    if spared:
        names = ", ".join(f"{n.name} at most {n.upper:.3g}" for n in spared)
        return False, (f"the case's own regime numbers say its flow is laminar ({names}): the "
                       "residual history is not evidence of turbulence (VER-5b)")
    return True, "no regime number sets the residual history aside"


#: The conditions that were switches of their own (D3), by entry id; they act on every run.
_OWN_CONDITIONS = {
    "cfl.max@own": _steady_courant,
    "cfl.max@default": _steady_courant,
    "cfl.climbing": _steady_courant,
    "cfl.absurd_at_start": _steady_courant,
    "physics.laminar_unstable": _laminar_regime,
}


def _mass_flux(s: Subject) -> Answer:
    """`conservation.mass_flux`: no mass source the boundary does not carry. The field reader
    already skips a declared fvOptions or fvModels source (`_fluid_reader._flux_sources`); what
    it does not test is a v2406 solver that advances a Lagrangian cloud (`solvers.advances_a_cloud`,
    from the image's source tree), and a `cyclicACMI` pair with faces in the mesh the run read
    (APL-2's `interfaces`, which counts a coupled patch only with `nFaces` above 0). On such a
    pair the two sides' coupled areas are scaled by the overlap mask and their weights need not
    sum to one, so the flux one side's cells send need not be the flux the other side's receive;
    this was not read in v2406's source here, and the balance's tolerance was never measured
    across one (RM-37 holds none; RRD RM-39's TJunctionSwitching left 1.5% across a switching
    pair), so the law is not established there. An `unknown` fact silences nothing."""
    from courant.case import solvers

    if solvers.advances_a_cloud(s.application):
        return False, "a Lagrangian cloud's parcels exchange mass with the flow inside the solver"
    interfaces = s.fact("interfaces")
    if interfaces != UNKNOWN and "cyclicACMI" in interfaces:
        return False, ("the boundary balance is not established across a cyclicACMI interface "
                       "with faces")
    return True, "no mass source the boundary does not carry was read"


def _energy(s: Subject) -> Answer:
    """`conservation.energy`: no heat source the walls do not carry. The heat reader skips a
    declared fvOptions, fvModels, MRF, SRF or radiation model (`_heat_reader`); what it does not
    test is a cloud's heat exchange, a reaction's heat release and a phase change. Each is read
    from what the solver reads: a v2406 cloud or combustion solver (the image's source tree), and
    more than one phase only for a v2406 multiphase solver, which reads its phase list
    (`fingerprint.MULTIPHASE_SOLVERS`); a `phases` entry another solver never reads moves
    nothing."""
    from courant.case import solvers
    from courant.case.fingerprint import MULTIPHASE_SOLVERS

    app = s.application
    if solvers.advances_a_cloud(app):
        return False, "a Lagrangian cloud exchanges heat with the flow inside the solver"
    if solvers.releases_reaction_heat(app):
        return False, "a reaction's heat release enters the energy equation inside the solver"
    phases = s.fact("phases")
    if isinstance(phases, int) and phases > 1 and app and \
            solvers._base(app) in MULTIPHASE_SOLVERS:
        return False, f"{phases} phases: a phase change the heat balance does not test"
    return True, "no heat source the walls do not carry was read"


#: The Mach number at and above which an inflow is supersonic: every characteristic of the Euler
#: equations then enters the domain through the inlet, so pressure, velocity and temperature are
#: all imposed there, and fixing both p and U is right (Poinsot and Lele, J. Comput. Phys. 101,
#: 1992, table of the characteristic boundary conditions; the sonic condition, Mach 1). Below it,
#: one characteristic leaves through the inlet and fixing both over-constrains the coupling.
SUPERSONIC_MACH = 1.0


def _patch_mach(patch: str, u: dict, t: dict, gas) -> float | None:
    """`patch`'s own Mach number, from its own uniform `fixedValue` U and T and the gas (`gas`:
    (gamma, R) of a `perfectGas` with `hConst`'s Cp and the specie's molWeight), or None when
    any of them is not read. The only evidence read from an over-constrained patch itself: such
    a patch fixes U (`fixedValue`) and its pressure, so neither its U nor its pressure condition
    is a supersonic one (the third review of 0.8.0, minor 4: two branches that asked them could
    never be reached)."""
    import math

    if gas is None:
        return None
    gamma, r = gas
    own_u, own_t = u.get(patch) or {}, t.get(patch) or {}
    vel, temp = own_u.get("value"), own_t.get("value")
    if own_u.get("type") != "fixedValue" or not vel or len(vel) != 3 \
            or own_t.get("type") != "fixedValue" or not temp \
            or len(set(temp)) != 1 or temp[0] <= 0:
        return None
    return math.sqrt(sum(x * x for x in vel)) / math.sqrt(gamma * r * temp[0])


def _supersonic(s: Subject) -> str | None:
    """What was read that shows the flow through every over-constrained patch
    (`CaseConfig.overconstrained_patches`) may be supersonic, in words, or None: each patch's
    own Mach number (`_patch_mach`), at least `SUPERSONIC_MACH`, a = sqrt(gamma R T),
    R = R_universal / molWeight, gamma = Cp / (Cp - R). A supersonic condition elsewhere in the
    case (a `supersonicFreestream` far field) clears no patch, and one patch whose Mach number is
    not read, or is below the bar, keeps the law deciding (the second review of 0.8.0, C1). What
    cannot be read shows nothing."""
    from courant.case._foam_reader import patch_entries
    from courant.case.regime import R_UNIVERSAL
    from courant.verify import checks

    c, case = s.config, s.case_dir
    if c is None or not case or getattr(c, "regions", None):
        return None
    bad = c.overconstrained_patches(s.checks)
    if not bad:
        return None
    compressed = checks.enabled("case.zero_compressed", s.checks)
    u = patch_entries(case, "0/U", compressed) or {}
    t = patch_entries(case, "0/T", compressed) or {}
    cp, mw = (c.transport or {}).get("Cp"), (c.transport or {}).get("molWeight")
    gas = None
    if c.equation_of_state == "perfectGas" and cp and mw and mw > 0:
        r = R_UNIVERSAL / mw
        if cp > r:
            gas = (cp / (cp - r), r)
    machs = []
    for patch in bad:
        mach = _patch_mach(patch, u, t, gas)
        if mach is None or mach < SUPERSONIC_MACH:
            return None
        machs.append(mach)
    return ("an inlet Mach number of " + ", ".join(f"{m:.3g}" for m in machs)
            + f" (at least {SUPERSONIC_MACH:g})")


def _overconstrained(s: Subject) -> Answer:
    """`bc.overconstrained`: a law where the flow is incompressible or subsonic. It decides
    unless what was read of each over-constrained patch's own conditions shows the flow through
    it may be supersonic (`_supersonic`), where a supersonic inlet rightly fixes both. An incompressible solver (`keeps_volume_flux_solenoidal`)
    has no Mach number to read. Envelope membership is no proxy for a physical condition."""
    from courant.case import solvers

    app = s.application
    if app and solvers.keeps_volume_flux_solenoidal(app):
        return True, "an incompressible solver"
    why = _supersonic(s)
    if why is not None:
        return False, f"the flow may be supersonic ({why}): a supersonic inlet rightly fixes both"
    return True, "nothing read shows a supersonic flow: held"


def overconstrained_holds(*, config, solver: str | None, case_dir: str | None,
                          checks: str) -> Answer:
    """`bc.overconstrained`'s condition (`_overconstrained`, the one implementation) asked
    without the applicability decision, for the default verdict: the subject is the case's own
    configuration and solver, with no fingerprint (the condition reads none). The re-judging of
    RRD RM-40's kept tutorials found rhoCentralFoam/LadenburgJet60psi, whose supersonic inlet
    rightly fixes p, U and T, rejected by the default once `case.zero_compressed` read its
    gzipped `0/` (0.7.1 read none and accepted it): under the default the finding does not
    decide where this condition says the flow may be supersonic
    (`courant.verify.policy.held_by_own_condition`)."""
    return _overconstrained(Subject(fingerprint=None, config=config, solver=solver,
                                    case_dir=case_dir, checks=checks))


def _steady_bars(s: Subject) -> dict[str, float]:
    """The case's own PIMPLE `residualControl` tolerances as written (either fork's form: a
    scalar, or ESI's per-field dictionary's `tolerance`), keys as written, in order; {} when none
    can be read."""
    import os

    from courant.case._foam_reader import _scalar, _subdict_items
    from courant.case.fingerprint import _NotRead, _open

    if not s.case_dir:
        return {}
    rel = "system/fvSolution"
    try:
        f = _open(os.path.join(s.case_dir, *rel.split("/")), rel)
    except (_NotRead, OSError, ValueError):
        return {}
    out: dict[str, float] = {}
    for key, value in _subdict_items(f, ("PIMPLE", "residualControl")):
        tol = _scalar(value.get("tolerance")) if hasattr(value, "get") else _scalar(value)
        if tol is not None:
            out[str(key)] = tol
    return out


def _march_reached_steady(s: Subject) -> tuple[bool, str]:
    """Whether a pseudo-steady march shows it reached a steady state: on the last step with
    residuals, every flow field's first-solve residual (the one `residualControl` reads; the set
    aside fields of APL-9 and phase fractions left out) at or below its steady bar, the case's own
    PIMPLE `residualControl` tolerance where one names the field (the strictest a keyword the
    matcher does not evaluate may give), else `RESIDUAL_LOOSE`."""
    import math

    from courant.verification.convergence import (
        RESIDUAL_LOOSE,
        _first,
        _last_step,
        _openfoam_name,
        final_residuals,
    )

    events = list(s.events)
    finals = final_residuals(events, s.residual_set_aside)
    step = _last_step(events, s.residual_set_aside)
    if not finals or step is None:
        return False, "no residual history was read"
    first = getattr(step, "first_initial_residuals", None) or {}
    control = _steady_bars(s)
    keys = list(control)
    for name, last in sorted(finals.items()):
        value = first.get(name, last)
        if value is None or not math.isfinite(value):
            value = last
        hit, unsure = _first(keys, _openfoam_name(name))
        tols = [control[keys[i]] for i in unsure] + ([control[keys[hit]]] if hit is not None
                                                     else [])
        bar = min(tols) if tols else RESIDUAL_LOOSE
        if not value <= bar:
            return False, f"{name} ended at {value:.3g} against its steady bar {bar:g}"
    return True, "every flow field ended within its steady bar"


def _absurd(s: Subject) -> Answer:
    """`convergence.residual@absurd`: a time-accurate run, and a pseudo-steady march that did not
    reach a steady state (`_march_reached_steady`): writing outer correctors and a
    `residualControl` it never meets must not silence the law (the review of T-APPLIES-1, M1).
    Not a steady solve or local time stepping, whose Courant number is pseudo-time; not a
    pseudo-steady march that converged (RRD RM-39's angledDuct: 1 s steps at Co 1.69e4)."""
    marching = s.fact("time_marching")
    if marching in ("steady", "lts"):
        return False, f"not a time-accurate run ({marching}): its Courant number is pseudo-time"
    if marching == "pseudo_steady":
        reached, why = _march_reached_steady(s)
        if reached:
            return False, f"a pseudo-steady march that reached a steady state ({why})"
        return True, f"a pseudo-steady march that did not reach a steady state ({why})"
    return True, "a time-accurate run" if marching != UNKNOWN else "time march not read: held"


#: TRD APL-3, amended by S's decision of 25 Nov 2026: a steady solve's convergence is a law. The
#: flat residual bar, a rule of practice elsewhere (`@default`), is the law `@steady` on a run
#: whose time march is `steady` (the fingerprint's `time_marching`, the fact the coverage prints
#: as "time marching steady"), wherever it runs, inside the measured envelope or not: an
#: unconverged steady solve has no answer. Not a pseudo-steady march, local time stepping or a
#: transient run, where the residual is not the answer's own measure. The registry holds the two
#: law entries (`kinds.REGISTRY`), `bar_of` gives their bar, and their condition is `_steady`.
STEADY_CONVERGENCE = frozenset({"convergence.residual@steady", "residual.not_converged@steady"})
STEADY_CONVERGENCE_WHY = ("a steady solve (time marching steady): an unconverged steady solve "
                          "has no answer, so its convergence decides wherever it runs")


def _steady(s: Subject) -> Answer:
    """The condition of the `@steady` laws (`STEADY_CONVERGENCE`), and the one test `bar_of`
    asks: the fingerprint's time march is `steady`."""
    marching = s.fact("time_marching")
    if marching == "steady":
        return True, STEADY_CONVERGENCE_WHY
    return False, f"not a steady solve (time marching {marching})"


_LAW_CONDITIONS = {
    "conservation.mass_flux": _mass_flux,
    "conservation.energy": _energy,
    "bc.overconstrained": _overconstrained,
    "convergence.residual@absurd": _absurd,
    "convergence.residual@steady": _steady,
    "residual.not_converged@steady": _steady,
}


def _contract(entry: kinds.Entry, s: Subject) -> Answer:
    if entry.id.startswith("conformance."):
        return True, "a specification is given"
    if stops_on_its_own(s) is True:
        return True, "the case's own residualControl, which its solver stops the run on"
    return False, "the solver does not stop the run on its residualControl"


def _practice(entry: kinds.Entry, s: Subject) -> Answer:
    kind, why = s.kind
    if kind is None:
        return False, why
    env = s.env if s.env is not None else envelope()
    measured = ((env or {}).get("practice") or {}).get(entry.id) or ()
    if kind not in measured:
        return False, f"a rule of practice with no committed measurement on {kind}"
    return True, f"measured on {why}"


def applies(entry: kinds.Entry, s: Subject) -> Answer:
    """APL-3: whether `entry` may decide on this subject, and why."""
    own = _OWN_CONDITIONS.get(entry.id)
    if own is not None:
        ok, why = own(s)
        if not ok:
            return False, why
    if s.not_assessed is not None:
        return True, s.not_assessed
    if entry.kind == kinds.LAW:
        cond = _LAW_CONDITIONS.get(entry.id)
        return cond(s) if cond is not None else (True, "a law: it holds of every sound run")
    if entry.kind == kinds.CONTRACT:
        return _contract(entry, s)
    if entry.kind == kinds.PRACTICE:
        return _practice(entry, s)
    return True, "a reader limitation: decides as it did (INV-3)"


def _attached(entry: kinds.Entry) -> kinds.Entry:
    return replace(entry, applies=lambda subject, _e=entry: applies(_e, subject))


#: The registry with `applies` attached to every entry (APL-3).
REGISTRY: tuple[kinds.Entry, ...] = tuple(_attached(e) for e in kinds.REGISTRY)
BY_ID: dict[str, kinds.Entry] = {e.id: e for e in REGISTRY}


def entry_for(code: str, bar: str | None) -> kinds.Entry | None:
    """The attached entry of a reason code and its bar (`kinds.entry_for`)."""
    e = kinds.entry_for(code, bar)
    return BY_ID.get(e.id) if e is not None else None


# ---------------------------------------------------------------- the decision
@dataclass(frozen=True)
class Item:
    """One finding or check result, as the decision lists it: {code, bar[, reason]}."""

    code: str
    bar: str | None
    kind: str | None
    reason: str | None = None

    def to_dict(self) -> dict:
        out: dict = {"code": self.code, "bar": self.bar}
        if self.reason is not None:
            out["reason"] = self.reason
        return out


@dataclass(frozen=True)
class Advisory:
    """A rule of practice whose result did not decide (APL-5): what it found and why not."""

    code: str
    bar: str | None
    severity: str
    value: float | None
    threshold: float | None
    why: str

    def to_dict(self) -> dict:
        return {"code": self.code, "bar": self.bar, "severity": self.severity,
                "value": self.value, "threshold": self.threshold, "why": self.why}


@dataclass(frozen=True)
class Decision:
    """What may decide one run (`courant.verify.policy.deciding`, the one definition).

    `findings` and `results` are the findings and verification results that may decide, in
    their order (a reader limitation, a skipped result, and every item that applies); VER-5.3,
    VER-5.4 and the Trust Grade count these alone under `decide.applicability`. `advisories` are
    the rules of practice above INFO or OK that did not decide. `decided` and `abstained` list
    every finding and non-skipped result, an abstention with its reason. `not_assessed` says why
    the envelope was not asked (no case directory), or None.

    Where it was asked (T-COVERAGE-SCHEMA's review, M2, M4 and its merge hazard 4):
    `envelope_reason` is `in_envelope`'s answer, the reason every rule of practice the envelope
    kept from deciding gives; `membership_source` says whose membership facts it was asked of,
    the run's (`run`) or a binding specification's pinned ones (`specification`, APL-11); and
    `membership_unread` the facts of the matched kind's key that were not read, which matched it
    as wildcards."""

    findings: tuple = ()
    results: tuple = ()
    advisories: tuple[Advisory, ...] = ()
    decided: tuple[Item, ...] = ()
    abstained: tuple[Item, ...] = ()
    fingerprint: object | None = None
    envelope_kind: str | None = None
    not_assessed: str | None = None
    envelope_reason: str | None = None
    membership_source: str | None = None
    membership_unread: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        fp = self.fingerprint
        return {"fingerprint": fp.to_dict() if fp is not None else None,
                "envelope_kind": self.envelope_kind, "not_assessed": self.not_assessed,
                "envelope_reason": self.envelope_reason,
                "membership_source": self.membership_source,
                "membership_unread": list(self.membership_unread),
                "decided": [i.to_dict() for i in self.decided],
                "abstained": [i.to_dict() for i in self.abstained],
                "advisories": [a.to_dict() for a in self.advisories]}


__all__ = [
    "BY_ID", "ENVELOPE_FILE", "ENVELOPE_SCHEMA", "NOT_ASSESSED_NO_ENVELOPE", "NOT_ASSESSED_VIEW",
    "REGISTRY", "Advisory", "Decision", "Item", "Subject", "applies", "bar_of", "entry_for",
    "envelope", "envelope_document", "envelope_json", "in_envelope", "stops_on_its_own",
]
