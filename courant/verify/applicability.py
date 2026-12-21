"""Where each check applies, and the decision it feeds (TRD APL-3, APL-4; the applicability
spec D3, D4, D6, D10).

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
  `courant/data/envelope.json`: per (fork, version) pair, the membership keys of the kinds its
  own records made, today ESI v2406's seven certification families, and, per practice entry,
  the kinds it was measured on). A membership fact that was not read cannot
  place a run outside: a run is outside only when a fact that was read differs from every
  measured kind's. So no deletion of a file silences a rule of practice either, and the
  committed runs whose stored case has no mesh (`constant/polyMesh` not kept) stay members.
  Outside them (zone 2), a rule of practice whose own condition holds and whose result would
  reject inside its measured domain caps the verdict instead (`capped`, `Decision.caps`; APL-3
  and APL-4 as amended 27 Nov 2026, S's decision D5): it neither rejects nor abstains, and the
  policy turns a provisional accept into `insufficient`, VER-5.19.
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
an escape. One exception, by pair and not by envelope: on a (fork, version) pair outside the
measured set (`Subject.pair_measured` False, tier 2 or 3) no rule of practice decides, with a case
directory or without (`PAIR_NOT_MEASURED`; TRD VER-5.10 as amended 3 Dec 2026, T-REL-REVIEW).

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

from courant.forks import ENVELOPE_SCHEMA
from courant.verify import kinds

#: The envelope file's schema id (APL-6, T-COVERAGE-SCHEMA: per measured kind, the rules of
#: practice admitted there and the measurements that admit each) is `courant.forks`'s
#: `ENVELOPE_SCHEMA`, the one definition (T-CAND-PAIR), imported above and exported here.
#: Where the packaged envelope lives (written by `scripts/package_data.py` from each pair's
#: committed records and the registry, `envelope_document`; never read from `tests/`).
ENVELOPE_FILE = "envelope.json"
#: The decision's sentence when a run has no case directory (D4, the orchestrator's rule).
NOT_ASSESSED_VIEW = "applicability not assessed: no case directory"
#: The decision's sentence when the packaged envelope cannot be read: every check decides.
NOT_ASSESSED_NO_ENVELOPE = "applicability not assessed: the measured envelope could not be read"
#: Why a rule of practice did not decide on a (fork, version) pair outside the measured set (tier 2
#: or 3, `forks.SolverVersion.measured` False): TRD VER-5.10 as amended 27 Nov 2026 and 3 Dec 2026
#: (T-REL-REVIEW, policy-1), whether or not the envelope was asked.
PAIR_NOT_MEASURED = ("its threshold is not measured on this OpenFOAM fork and version, which is "
                     "outside the measured set")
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


def kind_name(family: str, pair: str) -> str:
    """A measured kind's name: the certification family it was measured as, on its pair (APL-6
    as amended 27 Nov 2026). ESI v2406's kinds keep the family's name, which 0.8.0's verdicts
    under `--checks next` print (`coverage.envelope_kind`); another pair's is
    `<family>@<pair>` (`simpleFoam_pitzDaily@esi-v2412`)."""
    from courant import forks
    from courant.case.fingerprint import pair_id

    return family if pair == pair_id(forks.V2406) else f"{family}@{pair}"


def envelope_document(pairs: dict) -> dict:
    """The envelope `scripts/package_data.py` packages (APL-6 as amended 27 Nov 2026, R-VER-14):
    per (fork, version) pair, keyed as the membership's `fork` writes it
    (`fingerprint.pair_id`), what that pair's own committed records gave:

    - `kinds`: each certification family they made a kind of, its membership key and digest;
    - `rests_on`: the measurements every admitted rule of practice rests on there, or None for
      each registry entry's own `measured_in` (ESI v2406's measurements);
    - `records`: the committed records read; `unmade`: each family they made no kind of, why.

    Admitted are the practice entries whose measured domain is the certification families
    (`kinds.CERTIFICATION_FAMILIES`). A kind whose membership `fork` is not its pair, or whose
    digest is not its membership's (`fingerprint.membership_digest_of`), is refused
    (`ValueError`): a pair's kinds come from its own runs, never from an edited `fork` value.
    One writer: the tests hold the packaged file equal to this."""
    from courant.case.fingerprint import MEMBERSHIP, membership_digest_of

    admitted = [e for e in kinds.REGISTRY
                if e.kind == kinds.PRACTICE and e.domain == kinds.CERTIFICATION_FAMILIES]
    out_kinds: dict[str, dict] = {}
    by_pair: dict[str, dict] = {}
    for pair in sorted(pairs):
        record = pairs[pair]
        rests_on = record.get("rests_on")
        names = []
        for family in sorted(record["kinds"]):
            kind = record["kinds"][family]
            membership = kind["membership"]
            if membership.get("fork") != pair:
                raise ValueError(f"{family}: its membership's fork is "
                                 f"{membership.get('fork')!r}, and its record is {pair}'s")
            if membership_digest_of(membership) != kind["membership_digest"]:
                raise ValueError(f"{family} on {pair}: its digest is not its membership's")
            name = kind_name(family, pair)
            # APL-6 (T-COVERAGE-SCHEMA): each rule of practice admitted on the kind, and the
            # committed measurements that admit it there.
            out_kinds[name] = {
                "membership": membership, "membership_digest": kind["membership_digest"],
                "practice": {e.id: sorted(e.measured_in if rests_on is None else rests_on)
                             for e in admitted}}
            names.append(name)
        by_pair[pair] = {"kinds": sorted(names), "records": list(record["records"]),
                         "unmade": dict(sorted((record.get("unmade") or {}).items()))}
    return {
        "schema": ENVELOPE_SCHEMA,
        "source": "tests/fixtures/fingerprint/certification.json",
        "membership": list(MEMBERSHIP),
        "kinds": out_kinds,
        "practice": {e.id: sorted(n for n, k in out_kinds.items() if e.id in k["practice"])
                     for e in admitted},
        "pairs": by_pair,
    }


def envelope_json(pairs: dict) -> bytes:
    """`envelope_document` as the packaged bytes."""
    return (json.dumps(envelope_document(pairs), indent=1, sort_keys=True) + "\n").encode()


def _value(v):
    return list(v) if isinstance(v, tuple) else v


def measured_kinds(env: dict) -> tuple[str, ...]:
    """TRD ADP-13 (T-ENVELOPE-ZONE-MEASURED): the kinds of `env` a run may be a member of, sorted:
    those whose pair, the membership's `fork` (`envelope_document` holds it equal to the pair the
    kind was made on; `fingerprint.pair_of_fact`), is in the measured set, `courant.forks.MEASURED`
    (the one definition, which holds an admitted candidate). A pair's kinds are packaged before it
    is measured (R-VER-15), and a kind of a pair outside the set is no kind the error rates were
    measured on: zone 1 needs a measured pair. A kind whose pair cannot be told is none."""
    from courant import forks
    from courant.case.fingerprint import pair_of_fact

    return tuple(sorted(n for n, k in env["kinds"].items()
                        if pair_of_fact(k["membership"].get("fork")) in forks.MEASURED))


def in_envelope(fingerprint, env: dict | None = None) -> tuple[str | None, str]:
    """(the measured kind the fingerprint is a member of, why), or (None, why it is outside).

    A member agrees with a kind's membership key on every fact it read; a fact not read
    (`unknown`) matches any value, since it is no evidence that the case is another kind. Of
    several kinds that agree, the first by name. Only the kinds of measured pairs are asked
    (`measured_kinds`): the envelope's other kinds place no run, in or out."""
    env = env if env is not None else envelope()
    if env is None:
        return None, NOT_ASSESSED_NO_ENVELOPE
    mine = {k: _value(v) for k, v in fingerprint.membership()}
    names = measured_kinds(env)
    for name in names:
        key = env["kinds"][name]["membership"]
        if all(mine.get(f) == UNKNOWN or mine.get(f) == key.get(f) for f in key):
            unread = membership_unread(fingerprint, name, env)
            return name, (f"a measured kind ({name})"
                          + (f"; not read: {', '.join(unread)}" if unread else ""))
    return _outside(mine, env, names)


def membership_unread(fingerprint, kind: str | None, env: dict | None = None) -> tuple[str, ...]:
    """The facts of measured `kind`'s membership key that `fingerprint` did not read (each
    matched as a wildcard by `in_envelope`), sorted; () for no kind."""
    env = env if env is not None else envelope()
    if kind is None or fingerprint is None or env is None or kind not in env["kinds"]:
        return ()
    mine = {k: _value(v) for k, v in fingerprint.membership()}
    return tuple(sorted(f for f in env["kinds"][kind]["membership"] if mine.get(f) == UNKNOWN))


def _outside(mine: dict, env: dict, names: tuple[str, ...]) -> tuple[None, str]:
    if not names:
        # no kind is asked: say why (no pair measured, as when the supported-versions table is
        # refused, or no kind of a measured pair packaged), not the first fact the run read
        from courant import forks

        if not forks.MEASURED:
            return None, ("outside the measured envelope: no pair is measured"
                          + ("; the supported-versions table is refused (courant doctor says why)"
                             if forks.REFUSED else ""))
        return None, "outside the measured envelope: it holds no kind of a measured pair"
    for f in env.get("membership") or sorted(mine):
        seen = {_json(env["kinds"][n]["membership"].get(f)) for n in names}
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
    #: TRD VER-30 (`reader.prescribed_flow`, by default from 1.1.0): the verdict's one answer of `reading.prescribed_flow`
    #: (the switch and the line; None: not prescribed), asked once by the pipeline of the case
    #: and the log; `...`: not handed (the pre-run check), asked by `viscosity_used`.
    prescribed: object = field(default=..., compare=False)
    #: TRD VER-5.10 as amended (3 Dec 2026, T-REL-REVIEW policy-1): the adapter's answer for the
    #: run's (fork, version) pair (`forks.SolverVersion.measured`). False, a pair outside the
    #: measured set (tier 2 or 3): no rule of practice decides, whether or not the envelope was
    #: asked (a log alone, a case sidecar, an MCP `case_json`). None (not handed, or unread):
    #: nothing changes.
    pair_measured: bool | None = field(default=None, compare=False)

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
    def pair(self):
        """The (fork, version) pair the run was read as (`CaseConfig.pair`), which the solver
        lookups take (APL-8); None without a configuration or a reading. Passed through, never
        inspected here (ARC-14)."""
        return getattr(self.config, "pair", None)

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
def _area_series_alone(subject: Subject) -> bool:
    """TRD APL-17 as amended (`fa.equations`): whether `cfl.max` judged only the area Courant
    number computed from the case (`CheckContext.computed_courant`), on the limit it was judged
    on (`checkers.area_fixed_step`): the switch is on, the verdict's solver solves on the area
    mesh alone and reads no `adjustTimeStep`, and the log printed no Courant number."""
    from courant.verify import checks

    if not checks.enabled(checks.FA_EQUATIONS, subject.checks):
        return False
    from courant.case.area_courant import solves_on_area_alone
    from courant.diagnosis.checkers import area_fixed_step
    from courant.events import EventKind

    if not solves_on_area_alone(subject.solver, pair=subject.pair):
        return False
    if any(getattr(e.payload, "courant_max", None) is not None for e in subject.events
           if e.kind is EventKind.RESIDUAL):
        return False
    return area_fixed_step(subject.solver, pair=subject.pair)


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
        return courant_bar(subject.config, fixed_step=_area_series_alone(subject))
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

    app, pair = subject.application, subject.pair
    loop = solvers.residual_control_loop(app, pair=pair)
    if loop is None:
        return False if app and solvers.stops_on(app, pair=pair) is not None else None
    return solvers.stops_on_criterion(app, f"{loop}/residualControl", pair=pair)


# ---------------------------------------------------------------- the conditions
Answer = tuple[bool, str]


def _steady_courant(s: Subject) -> Answer:
    """VER-13a (`cfl.steady`), as `cfl.*`'s applicability: a declared steady solve's Courant
    number is pseudo-time and decides nothing (`checkers.steady_courant`, the one definition)."""
    from courant.diagnosis.checkers import local_euler_courant, steady_courant

    why = steady_courant(s.config, s.log_text, s.checks)
    if why is not None:
        return False, f"a declared steady solve ({why}): its Courant number decides nothing (VER-13a)"
    # VER-38 (c), under `reader.noaccept`: on local time stepping the printed number is the
    # global step's, and each cell takes its own (`checkers.local_euler_courant`).
    lts = local_euler_courant(s.config, s.log_text, s.checks)
    if lts is not None:
        return False, (f"local time stepping ({lts}): the Courant number printed is the global "
                       "step's, and each cell takes its own (VER-38)")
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


def viscosity_used(*, config, solver: str | None, case_dir: str | None,
                   checks: str, prescribed=..., events=()) -> Answer:
    """`physics.nu`'s own condition: a viscosity the run's equations use. Not on a prescribed
    flow (TRD VER-30, `reader.prescribed_flow`, by default from 1.1.0; `reading.prescribed_flow`,
    the one fact): the
    solver's own loop then skips the rest of each outer iteration after the phase fraction's
    advection (interIsoFoam.C:168, `if (pimple.frozenFlow()) { continue; }`), so `UEqn.H`,
    `pEqn.H` and `turbulence->correct()` (interIsoFoam.C:173, 178 and 183), the only equations a
    viscosity enters, are not solved, and a viscosity out of range says nothing of the run (the
    review of T-GATE-READERS-1, major 3: the tutorials' own `nu 0`). The one implementation the
    decision (`_OWN_CONDITIONS`) and the default path (`policy.held_by_own_condition`) ask.
    `prescribed`: the verdict's one answer, asked once of the switch and the log by the pipeline
    and handed here (None: not prescribed); `...` (not handed: the pre-run check) asks it here
    of the switch and `events`."""
    why = prescribed
    if why is ...:
        from courant.verify.reading import prescribed_flow

        why = prescribed_flow(solver, pair=getattr(config, "pair", None), case_dir=case_dir,
                              events=events, checks=checks)
    if why is not None:
        return False, (f"the flow is prescribed ({why}), so no equation the run solves uses "
                       "a viscosity")
    return True, "a viscosity the run's equations use"


def _viscosity_used(s: Subject) -> Answer:
    return viscosity_used(config=s.config, solver=s.solver or s.application, case_dir=s.case_dir,
                          checks=s.checks, prescribed=s.prescribed, events=s.events)


def volume_mesh_solved(s: Subject) -> Answer:
    """TRD APL-17 (T-FA-MESH, behind `mesh.finite_area`): the volume-mesh rules' own condition, a
    solver that solves on the volume mesh. False only when every Exec line of the log that names
    a solver (`solvers.exec_lines` filtered by `solvers.names_a_solver`, the primitives
    `solvers.solver_exec` reads; never the controlDict's `application`, which a case can rename)
    names one that solves only on the finite-area mesh, by the run's pair's generated table
    (`solvers.solves_on_area_only`): the carrier mesh's aspect ratio, non-orthogonality and
    skewness then say nothing of what was solved. Not the last solver alone: a log written by a
    volume solver and then a finite-area one (`(icoFoam; sphereSurfactantFoam) > log.run`) holds
    a solve on the volume mesh, and the rules apply (the review of a283bf3e). No log, no Exec
    line naming a solver, a solver the table does not hold: the rules apply (D10)."""
    from courant.case import solvers
    from courant.verify.checks import FA_MESH, enabled

    if not enabled(FA_MESH, s.checks):
        return True, "a solver that solves on the volume mesh"
    ran = [e.program for e in solvers.exec_lines(s.log_text) if solvers.names_a_solver(e.program)]
    if ran and all(solvers.solves_on_area_only(p, pair=s.pair) is True for p in ran):
        names = ", ".join(dict.fromkeys(ran))
        return False, (f"the log's solver, {names}, solves only on the finite-area mesh, so "
                       "the volume mesh's quality says nothing of what it solved (APL-17)")
    return True, "a solver that solves on the volume mesh"


def _volume_mesh_solved(s: Subject) -> Answer:
    return volume_mesh_solved(s)


#: TRD VER-30 (T-GATE-READERS-1, requirement (3); the review of 70e0cadd): why an entry marked
#: `kinds.Entry.advisory_only` (`bounds.phase_fraction_overshoot`, a tolerance chosen from four
#: runs of one kind of case, no measured rule) never decides. `applies` answers it before
#: anything else, so the decision lists what it found among the advisories and it decides
#: nothing, caps nothing (`capped`) and marks no grade, in zone 1, in zone 2 and with the envelope
#: unreadable (where every other check decides); without the decision the pipeline does not
#: grade it either. Not one of the former switches (`_OWN_CONDITIONS`, D3).
ADVISORY_ONLY = ("an advisory with no measured rule (a tolerance chosen from four runs of one "
                 "kind of case): it is listed and never decides, in any zone, with the envelope "
                 "read or not")


#: The conditions that were switches of their own (D3), by entry id; they act on every run.
#: `physics.nu`'s (TRD VER-30, `viscosity_used`) acts only under `reader.prescribed_flow` (by
#: default from 1.1.0); the
#: volume-mesh rules' (TRD APL-17, `volume_mesh_solved`) only behind `mesh.finite_area`.
_OWN_CONDITIONS = {
    "cfl.max@own": _steady_courant,
    "cfl.max@default": _steady_courant,
    "cfl.climbing": _steady_courant,
    "cfl.absurd_at_start": _steady_courant,
    "physics.laminar_unstable": _laminar_regime,
    "physics.nu": _viscosity_used,
    "mesh.aspect_ratio": _volume_mesh_solved,
    "mesh.non_orthogonality": _volume_mesh_solved,
    "mesh.skewness": _volume_mesh_solved,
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

    if solvers.advances_a_cloud(s.application, pair=s.pair):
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
    (`solvers.is_multiphase`); a `phases` entry another solver never reads moves nothing."""
    from courant.case import solvers

    app = s.application
    if solvers.advances_a_cloud(app, pair=s.pair):
        return False, "a Lagrangian cloud exchanges heat with the flow inside the solver"
    if solvers.releases_reaction_heat(app, pair=s.pair):
        return False, "a reaction's heat release enters the energy equation inside the solver"
    phases = s.fact("phases")
    if isinstance(phases, int) and phases > 1 and app and \
            solvers.is_multiphase(app, pair=s.pair):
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
    own_u, own_t = u.get(patch) or {}, t.get(patch) or {}
    vel, temp = own_u.get("value"), own_t.get("value")
    if own_u.get("type") != "fixedValue" or not vel or len(vel) != 3 \
            or own_t.get("type") != "fixedValue" or not temp \
            or len(set(temp)) != 1 or temp[0] <= 0:
        return None
    if callable(gas):                   # VER-38 (a): a JANAF gas, at the patch's own T
        gas = gas(temp[0])
        if gas is None:
            return None
    gamma, r = gas
    return math.sqrt(sum(x * x for x in vel)) / math.sqrt(gamma * r * temp[0])


def _janaf_at(janaf):
    """TRD VER-38 (a): (gamma, R) of a JANAF perfect gas (`_foam_reader.janaf_gas`) at a
    temperature, from its Cp there (`regime.janaf_cp`, None outside [Tlow, Thigh]), or None at
    every temperature where molWeight is not a finite number above zero."""
    import math

    from courant.case.regime import R_UNIVERSAL, janaf_cp

    try:
        mw = float(janaf["molWeight"])
    except (KeyError, TypeError, ValueError):
        mw = math.nan
    # janaf_cp's own condition (finite, above zero): no R where it reads no Cp
    r = R_UNIVERSAL / mw if math.isfinite(mw) and mw > 0 else None

    def at(temp: float):
        cp = janaf_cp(janaf, temp) if r is not None else None
        return (cp / (cp - r), r) if cp is not None and cp > r else None
    return at


def _supersonic(s: Subject) -> str | None:
    return _supersonic_read(s)[0]


def _supersonic_read(s: Subject) -> tuple[str | None, bool]:
    """What was read that shows the flow through every over-constrained patch
    (`CaseConfig.overconstrained_patches`) may be supersonic, in words, or None: each patch's
    own Mach number (`_patch_mach`), at least `SUPERSONIC_MACH`, a = sqrt(gamma R T),
    R = R_universal / molWeight, gamma = Cp / (Cp - R). A supersonic condition elsewhere in the
    case (a `supersonicFreestream` far field) clears no patch, and one patch whose Mach number is
    not read, or is below the bar, keeps the law deciding (the second review of 0.8.0, C1). What
    cannot be read shows nothing.

    `_supersonic_read` gives the words and whether a JANAF gas's Cp was read for them (TRD
    VER-38 (a), under `reader.noaccept`): where no `hConst` Cp is read, the case's own JANAF
    gas (`_foam_reader.janaf_gas`) at each patch's own fixed T (`_janaf_at`)."""
    from courant.case._foam_reader import patch_entries
    from courant.case.regime import R_UNIVERSAL
    from courant.verify import checks

    c, case = s.config, s.case_dir
    if c is None or not case or getattr(c, "regions", None):
        return None, False
    bad = c.overconstrained_patches(s.checks)
    if not bad:
        return None, False
    compressed = checks.enabled("case.zero_compressed", s.checks)
    u = patch_entries(case, "0/U", compressed) or {}
    t = patch_entries(case, "0/T", compressed) or {}
    cp, mw = (c.transport or {}).get("Cp"), (c.transport or {}).get("molWeight")
    gas = None
    if c.equation_of_state == "perfectGas" and cp and mw and mw > 0:
        r = R_UNIVERSAL / mw
        if cp > r:
            gas = (cp / (cp - r), r)
    janaf = False
    if gas is None and checks.enabled(checks.READER_NOACCEPT, s.checks):
        from courant.case._foam_reader import janaf_gas

        read = janaf_gas(case)
        if read is not None:
            gas, janaf = _janaf_at(read), True
    machs = []
    for patch in bad:
        mach = _patch_mach(patch, u, t, gas)
        if mach is None or mach < SUPERSONIC_MACH:
            return None, False
        machs.append(mach)
    return ("an inlet Mach number of " + ", ".join(f"{m:.3g}" for m in machs)
            + f" (at least {SUPERSONIC_MACH:g})"
            + (", from the JANAF gas's Cp at each patch's own T (VER-38)" if janaf else "")), \
        janaf


def _overconstrained(s: Subject) -> Answer:
    """`bc.overconstrained`: a law where the flow is incompressible or subsonic. It decides
    unless what was read of each over-constrained patch's own conditions shows the flow through
    it may be supersonic (`_supersonic`), where a supersonic inlet rightly fixes both. An incompressible solver (`keeps_volume_flux_solenoidal`)
    has no Mach number to read. Envelope membership is no proxy for a physical condition."""
    from courant.case import solvers

    app = s.application
    if app and solvers.keeps_volume_flux_solenoidal(app, pair=s.pair):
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


def noaccept(code: str, s: Subject) -> str | None:
    """TRD VER-38: when a reader correction that cannot accept (`reader.noaccept`) is what sets
    the finding or result `code` (a registry entry's id, or its code) aside on this subject, the
    words for it, which begin with the code; else None. (a) `bc.overconstrained` set aside on a
    Mach number read from a JANAF gas's Cp (`_supersonic_read`); (c) a `cfl.*` entry set aside on
    local time stepping (`checkers.local_euler_courant`, where VER-13a's steady solve does not
    already set it aside). The policy holds a provisional accept with any of them
    `insufficient` (`policy.apply_noaccept`)."""
    from courant.verify import checks

    if not checks.enabled(checks.READER_NOACCEPT, s.checks):
        return None
    name = code.split("@", 1)[0]
    if name.startswith("cfl."):
        from courant.diagnosis.checkers import local_euler_courant, steady_courant

        if steady_courant(s.config, s.log_text, s.checks) is None:
            lts = local_euler_courant(s.config, s.log_text, s.checks)
            if lts is not None:
                return (f"{name}, set aside on local time stepping ({lts}) by a reader "
                        "correction not yet measured (VER-38)")
    if name == "bc.overconstrained" and _supersonic_read(s)[1]:
        return (f"{name}, set aside on an inlet Mach number read from the JANAF gas's Cp at the "
                "patch's own temperature by a reader correction not yet measured (VER-38)")
    return None


def noaccept_held(code: str, *, config, solver: str | None, case_dir: str | None, checks: str,
                  log_text: str | None = None) -> str | None:
    """`noaccept` asked without the applicability decision, of the subject the default path's
    `held_by_own_condition` asks (`overconstrained_holds`'s)."""
    return noaccept(code, Subject(fingerprint=None, config=config, solver=solver,
                                  case_dir=case_dir, checks=checks, log_text=log_text))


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
    """APL-3: whether `entry` may decide on this subject, and why. An entry marked
    `advisory_only` never may, whatever the subject (`ADVISORY_ONLY`): asked first, before its
    own condition and the envelope, read or not. A rule of practice never decides on a pair
    outside the measured set (`Subject.pair_measured` False; VER-5.10 as amended 3 Dec 2026),
    with the envelope asked or not: where the envelope already keeps it from deciding, its reason
    is the envelope's, as before; else `PAIR_NOT_MEASURED`."""
    if entry.advisory_only:
        return False, ADVISORY_ONLY
    own = _OWN_CONDITIONS.get(entry.id)
    if own is not None:
        ok, why = own(s)
        if not ok:
            return False, why
    unmeasured = entry.kind == kinds.PRACTICE and getattr(s, "pair_measured", None) is False
    if s.not_assessed is not None:
        return (False, PAIR_NOT_MEASURED) if unmeasured else (True, s.not_assessed)
    if entry.kind == kinds.LAW:
        cond = _LAW_CONDITIONS.get(entry.id)
        return cond(s) if cond is not None else (True, "a law: it holds of every sound run")
    if entry.kind == kinds.CONTRACT:
        return _contract(entry, s)
    if entry.kind == kinds.PRACTICE:
        ok, why = _practice(entry, s)
        return (False, PAIR_NOT_MEASURED) if ok and unmeasured else (ok, why)
    return True, "a reader limitation: decides as it did (INV-3)"


def capped(entry: kinds.Entry, s: Subject) -> bool:
    """TRD APL-3 as amended (27 Nov 2026, D5): whether a rule of practice that does not apply
    here was kept from deciding by the envelope alone, so that what it found caps a provisional
    accept (VER-5.19) instead of being an advisory only. True only for a practice entry whose own
    condition holds (VER-13a's steady solve, VER-5b's regime numbers set it aside everywhere, so
    they cap nothing) on a run whose envelope was asked (a case directory and an envelope file)
    and which is no measured kind (zone 2; a run in zone 1 has no cap). Never for an entry marked
    `advisory_only` (`ADVISORY_ONLY`)."""
    if entry.advisory_only or entry.kind != kinds.PRACTICE or s.not_assessed is not None:
        return False
    own = _OWN_CONDITIONS.get(entry.id)
    if own is not None and not own(s)[0]:
        return False
    return s.kind[0] is None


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
    as wildcards.

    `caps` (APL-4 as amended, 27 Nov 2026, D5): the advisories that cap a zone 2 verdict, each a
    rule of practice the envelope alone kept from deciding (`capped`) whose result would reject
    inside its measured domain (a finding above INFO, VER-5.4; a result at MAJOR or CRITICAL,
    VER-5.3), in the order of `advisories`, of which they are a subset. Empty in zone 1, where
    the envelope was not asked, and on a pair outside the measured set (`deciding`'s
    `pair_measured` False: tier 2, where VER-5.10 already withholds the accept). The policy turns
    a provisional accept with any of them into `insufficient`, VER-5.19
    (`policy.apply_practice`)."""

    findings: tuple = ()
    results: tuple = ()
    advisories: tuple[Advisory, ...] = ()
    caps: tuple[Advisory, ...] = ()
    decided: tuple[Item, ...] = ()
    abstained: tuple[Item, ...] = ()
    fingerprint: object | None = None
    envelope_kind: str | None = None
    not_assessed: str | None = None
    envelope_reason: str | None = None
    membership_source: str | None = None
    membership_unread: tuple[str, ...] = ()
    #: TRD VER-38 (`reader.noaccept`): for each finding or result above INFO or OK that a reader
    #: correction which cannot accept set aside (`noaccept`), the words for it. Not serialised:
    #: the policy holds a provisional accept with any of them `insufficient`
    #: (`policy.apply_noaccept`), and the verdict names them.
    noaccept: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        fp = self.fingerprint
        return {"fingerprint": fp.to_dict() if fp is not None else None,
                "envelope_kind": self.envelope_kind, "not_assessed": self.not_assessed,
                "envelope_reason": self.envelope_reason,
                "membership_source": self.membership_source,
                "membership_unread": list(self.membership_unread),
                "decided": [i.to_dict() for i in self.decided],
                "abstained": [i.to_dict() for i in self.abstained],
                "advisories": [a.to_dict() for a in self.advisories],
                "caps": [a.to_dict() for a in self.caps]}


__all__ = [
    "BY_ID", "ENVELOPE_FILE", "ENVELOPE_SCHEMA", "NOT_ASSESSED_NO_ENVELOPE", "NOT_ASSESSED_VIEW",
    "PAIR_NOT_MEASURED", "REGISTRY", "Advisory", "Decision", "Item", "Subject", "applies",
    "bar_of", "capped", "entry_for",
    "envelope", "envelope_document", "envelope_json", "in_envelope", "kind_name",
    "measured_kinds", "stops_on_its_own",
]
