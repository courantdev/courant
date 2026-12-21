"""One registry of every id a verdict can cite (TRD GATE-20; the 1.0.0 release spec R-CLI-4).

Each entry answers one id with what it means, what to change (GATE-16's action sentence: one
per id a verdict reason or rule can carry, `_ACTIONS`, naming only a step the user can take with
the case as it is) and what is not checked. `courant explain CODE` prints an entry
(`courant.cli.commands.explain`).

The five families, and where each one's facts live (one fact, one implementation: this module
reads those objects and copies no sentence of theirs):
- `finding` and `check`: every id of `kinds.REGISTRY`, keyed by the code a verdict reason
  carries (`cfl.max`, not `cfl.max@own`; a family as written, `bounding.<field>`). A two-bar id
  is one entry holding each bar's `kinds.Entry`. `finding` for an id the checkers or the
  pipeline raise, `check` for a verification check or a field check (`kinds.Entry.raised_by`).
- `insufficient`: every key of `sentences.INSUFFICIENT`, as `insufficient.<name>`. Its meaning is
  the table's own sentence object.
- `rule`: every rule id the policy returns (`POLICY_RULES`, held to `courant/verify/policy.py`
  by G-UNIT-EXPLAIN's scan) and every rule of `sentences.BY_RULE`.
- `taxonomy`: every key of `taxonomy.TAXONOMY`, the failure modes a probable cause names.

`means` and `not_checked` are written here only where the sources hold none: a rule's meaning
that no table states, and what an `insufficient` code leaves unjudged.

Data, and nothing that decides. One verdict path reads it, behind `say.actions` alone
(T-IN-SAY, GATE-16): `courant.verify.pipeline._said_actions` writes a non-accept's next action
from these sentences, so under the default no verdict byte depends on this module
(G-UNIT-EXPLAIN and G-UNIT-SAY hold that). Imports no private package (PKG-9) and opens no file.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass

from courant import forks, taxonomy
from courant.verify import about, kinds, policy, sentences

FINDING, CHECK, INSUFFICIENT, RULE, TAXONOMY = (
    "finding", "check", "insufficient", "rule", "taxonomy")
#: The closed set of families.
FAMILIES = (FINDING, CHECK, INSUFFICIENT, RULE, TAXONOMY)

#: What an entry with no action sentence says in its place: a taxonomy code, which a verdict cites
#: as a probable cause and never as a reason (GATE-16 gives one sentence per reason id).
NO_ACTION_YET = ("A probable cause carries no action sentence of its own (GATE-16 gives one per "
                 "reason id): the verdict's next action, from its reasons, is the one courant "
                 "verify prints.")
#: The ids of a reason family that never reach a non-accept, each with why it has no sentence.
_NO_ACTION: dict[str, str] = {
    "VER-5.6": "An accept needs no action: no rule found anything to change or anything missing.",
}

#: Where to ask for a (fork, version) pair to be measured: the package's issue tracker
#: (`pyproject.toml`'s `Issues`; G-UNIT-SAY holds the two equal). The one place a sentence names
#: anywhere outside the user's case (GATE-16, D3's tier 2 answer).
ASK_FOR_A_PAIR = about.ISSUES          # the issue route, written once in about.py

#: `unsupported_version`'s action, D3's tier 2 answer as recommended (VER-5.10 amended, R-IN-7):
#: what was checked and found (only the laws that were checked: T-REL-REVIEW policy-5, 3 Dec
#: 2026), that accept is withheld because no error rate is measured on the pair read, the measured
#: set, and where to ask for the pair. It never tells the user to change
#: OpenFOAM version. S has not answered H-TIER2-ANSWER: this constant is the one place to change.
UNSUPPORTED_VERSION_ACTION = (
    "Nothing that decides rejects this run: no law of a sound run that was checked is "
    "broken{conform} ('Not checked' names what was not). Accept is "
    "withheld because no error rate of the gate is measured on {read}; the measured set is "
    "{measured}. Review the result by hand, and ask for {read} to be measured at "
    + ASK_FOR_A_PAIR + ".")

#: The values an action sentence may be filled with (INV-1: fixed text, values filled in), each
#: with what `courant explain` shows where no verdict gives one (`Code.say`).
ACTION_VALUES: dict[str, str] = {
    "read": "the OpenFOAM fork and version read",
    "measured": "",                     # always `forks.measured_label()`, the one place
    "conform": "",
}

#: GATE-16: what to change, or what is missing, for each id a verdict reason carries. Each names
#: only a step the user can take with the case as it is (G-UNIT-SAY's word list): never another
#: OpenFOAM version, never a solver to install, never anybody to contact.
_CRASH = ("Read the fatal error the solver printed in its log, correct the case where it points, "
          "and re-run it.")
_DIVERGED = ("Find the step where the residual first became NaN or infinite in the log, correct "
             "the case's time step, schemes or boundary conditions there, and re-run it.")
_CONVERGE = ("Run the case longer (a later endTime) or improve its convergence (relaxation "
             "factors, mesh, linear solver settings) until each field meets its bar, then "
             "re-verify.")
_SPEC_LOCKED = ("Verify against the specification that was locked before the run, or lock this "
                "one and re-run the case.")
_SPEC_IMPOSSIBLE = ("Correct the task specification so that a case can meet it, lock it again, "
                    "and re-verify.")
_BOUNDED = ("Use a bounded convection scheme for the field named in system/fvSchemes, check its "
            "initial and boundary values in 0/, and re-run the case.")
_ACTIONS: dict[str, str] = {
    # ---- finding and check
    "run.crash": _CRASH,
    "run.divergence": _DIVERGED,
    "crash.fatal": _CRASH,
    "crash.missing_dict": ("Add to the case the dictionary, entry or field file the fatal error "
                           "names, and re-run it."),
    "crash.decomp_mismatch": ("Decompose the case again so that system/decomposeParDict's "
                              "numberOfSubdomains and the processor* directories agree, and "
                              "re-run it with as many ranks."),
    "crash.negative_volume": ("Correct the mesh where a cell is inside out (the vertex order of "
                              "the block in system/blockMeshDict, or the mesher's settings), "
                              "check it with checkMesh, and re-run."),
    "residual.nan": _DIVERGED,
    "completion.crash": _CRASH,
    "stability.divergence": _DIVERGED,
    "conservation.continuity": ("Find the step where the log's continuity error stops being "
                                "finite, correct the time step or the pressure solver's settings "
                                "in the case, and re-run it."),
    "bounds.plausibility": ("Find the field that holds NaN, infinity or a negative value where "
                            "it must be positive, correct its initial and boundary values or the "
                            "time step, and re-run the case."),
    "bounds.phase_fraction": ("Find the first step where the log prints the phase fraction "
                              "as nan or inf, correct its initial and boundary values or the "
                              "time step (maxAlphaCo in system/controlDict), and re-run the "
                              "case."),
    "bounds.phase_fraction_overshoot": ("Find the step where the phase fraction overshoots "
                                        "[0, 1] before clipping, lower maxAlphaCo in "
                                        "system/controlDict or raise nAlphaBounds in the "
                                        "alpha entry of system/fvSolution, and re-run the "
                                        "case."),
    "mesh.negative_volume": ("Correct the mesh until checkMesh reports no cell of negative "
                             "volume, then re-run the case."),
    "conservation.mass_flux": ("Check that the case's inlet and outlet conditions carry the flux "
                               "they should, run it until its boundary flux balances, and "
                               "re-verify."),
    "conservation.energy": ("Check the case's thermal boundary conditions, run it until the wall "
                            "heat flux balances the heat in, and re-verify."),
    "field.mass_imbalance": ("Tighten the pressure solver's tolerance or add non-orthogonal "
                             "correctors in system/fvSolution, run until each cell's flux "
                             "balances, and re-verify."),
    "field.bounded.<field>": _BOUNDED,
    "field.wall_no_slip": ("Give the wall named a zero velocity (noSlip) in 0/U, or a patch type "
                           "other than wall if it is not a wall, and re-run the case."),
    "bc.overconstrained": ("Fix only one of pressure and velocity on the patch named in 0/ (a "
                           "fixed velocity with a zeroGradient pressure, or the reverse), and "
                           "re-run the case."),
    "residual.not_converged": _CONVERGE,
    "convergence.residual": _CONVERGE,
    "conformance.<item>": ("Set the value each reason names to the value the specification asks "
                           "for, in the case file it names, and re-run the case."),
    "conformance.qoi.<item>": ("Review the mesh, the model and the convergence of the run "
                               "whose quantity of interest each reason names, never the files "
                               "the run wrote, and re-run the case."),
    "conformance.spec_changed": _SPEC_LOCKED,
    "conformance.spec_invalid": _SPEC_IMPOSSIBLE,
    "cfl.max": ("Lower the Courant number: a smaller deltaT, or adjustTimeStep yes with a maxCo "
                "the case meets, in system/controlDict, then re-run."),
    "cfl.climbing": ("Let the time step fall as the flow speeds up (adjustTimeStep yes with a "
                     "maxCo in system/controlDict), or set a smaller deltaT, then re-run."),
    "cfl.absurd_at_start": ("Start from a smaller deltaT in system/controlDict, or check that the "
                            "start velocity in 0/U is the one intended, and re-run."),
    "initial_field.bound": ("Check the starting velocity in 0/U (or the start time's U) against "
                            "the case's inlet and freestream speeds, correct the internal field "
                            "to the one intended, and re-run."),
    "residual.growth": ("Damp the solve (lower relaxation factors, or a smaller time step) or "
                        "correct the setup of the field whose residual grows, and re-run."),
    "residual.plateau": ("Improve the solve where the residual sits flat (the mesh quality, the "
                         "relaxation factors, the linear solver settings) and re-run until it "
                         "meets its bar."),
    "residual.stalled": ("Relax the case less heavily (relaxationFactors in system/fvSolution), "
                         "re-run, and check that the residuals still fall."),
    "physics.laminar_unstable": ("Check whether the flow is turbulent at its Reynolds number; if "
                                 "it is, model the turbulence (a RAS or LES model in the case) "
                                 "or resolve it on a finer mesh, and re-run."),
    "physics.laminar_regime": ("Model the turbulence (a RAS or LES model in the case), or refine "
                               "the mesh enough to resolve the flow at its Rayleigh number, and "
                               "re-run."),
    "physics.nu": ("Correct the kinematic viscosity in the case's transport or thermophysical "
                   "properties, in m^2/s, and re-run."),
    "bounds.turbulence": ("Use bounded schemes for the turbulence fields in system/fvSchemes, "
                          "check their start and inlet values (k, epsilon, omega, nut) in 0/, "
                          "and re-run the case."),
    "bounding.<field>": _BOUNDED,
    "bounding.<field>.startup": ("Nothing needs to change while the clipping stays at the start; "
                                 "to remove it, start the field named from values closer to the "
                                 "flow's in 0/."),
    "solver.loose_tolerance": ("Tighten the linear solver's tolerance and relTol in "
                               "system/fvSolution to the bars the reason names, and re-run."),
    "scheme.relaxation": ("Set the relaxation factor named below 1 in system/fvSolution, and "
                          "re-run the case."),
    "scheme.unbounded_div": ("Use a bounded convection scheme for the transported field named in "
                             "system/fvSchemes (bounded Gauss with a limited or upwind "
                             "interpolation), and re-run."),
    "scheme.fixed_dt": ("Write adjustTimeStep yes with a maxCo in system/controlDict so the "
                        "solver adapts its step, or keep the fixed step where it is meant."),
    "flow.reversed_outflow": ("Move the outlet further downstream, or give it a condition that "
                              "takes backflow (inletOutlet), and re-run."),
    "mesh.non_orthogonality": ("Improve the mesh where checkMesh reports the high "
                               "non-orthogonality, or add non-orthogonal correctors and a "
                               "limited laplacian scheme, and re-run."),
    "mesh.skewness": "Improve the mesh where checkMesh reports skewed faces, then re-run the case.",
    "mesh.aspect_ratio": ("Grade the mesh so its cells are less stretched where the aspect ratio "
                          "is highest, then re-run the case."),
    "nearwall.yplus": ("Size the cells next to the walls so that y+ suits the wall treatment the "
                       "case uses, and re-run."),
    "regime.reynolds": ("Match the flow model to the flow's Reynolds number (a turbulence model "
                        "above the laminar range, laminar below it), and re-run."),
    "case.unreadable_dict": "Correct the dictionary named until it parses, then re-verify.",
    "case.unread_value": ("Write the value named directly in its dictionary, in place of the "
                          "macro, include or #calc, then re-verify."),
    "fields.unread": ("Leave the field files at the time judged complete and readable (written "
                      "whole, ASCII or binary as written, reconstructed with reconstructPar), "
                      "then re-verify."),
    # ---- insufficient: what is missing. The four the default's next action also says for its
    # rule are that text itself (`sentences.NEXT_ACTION`, read by both; G-UNIT-SAY holds them one).
    **{f"insufficient.{name}": text for name, text in sentences.NEXT_ACTION.items()},
    "insufficient.no_residuals": ("Verify the log of a run whose solver printed its residuals: a "
                                  "run that solved at least one step."),
    "insufficient.no_time_markers": ("Verify the solver's own log, with its 'Time =' lines, not "
                                     "an extract of it."),
    "insufficient.spec_hash_mismatch": _SPEC_LOCKED,
    "insufficient.spec_value_unreadable": ("Write the values 'Not checked' names where the case "
                                           "files the specification names can be read, or "
                                           "correct the specification's locations, then "
                                           "re-verify."),
    "insufficient.unsupported_version": UNSUPPORTED_VERSION_ACTION,
    "insufficient.spec_invalid": _SPEC_IMPOSSIBLE,
    "insufficient.spec_extracted_mismatch": ("Review the extracted specification, confirm it "
                                             "(courant spec confirm --by NAME) and lock its new "
                                             "hash, then re-verify."),
    "insufficient.spec_role_unresolved": ("Name the location in the specification directly (a "
                                          "file and a key) in place of the role, then "
                                          "re-verify."),
    "insufficient.time_scheme_unreadable": ("Write ddtSchemes' default in system/fvSchemes as a "
                                            "plain scheme name, without a macro or include, then "
                                            "re-verify."),
    "insufficient.reading_incomplete": ("Courant did not read this run whole (see 'Not "
                                        "checked'): review it by hand against its own log and "
                                        "fields, or give Courant the files 'Not checked' names, "
                                        "and re-verify."),
    # ---- rule (a rule that gives an insufficient code says that code's sentence: `_from_rules`)
    "VER-5.2": ("Read the fatal error or the first non-finite residual in the solver log, correct "
                "the case there, and re-run it."),
    "VER-5.3": "Correct what each failing check names (see the reasons) and re-run the case.",
    "VER-5.4": "Correct what each finding names (see the reasons) and re-run the case.",
}
_ACTIONS["VER-5.7"] = _ACTIONS["conformance.<item>"]

_PIPELINE = "courant/verify/pipeline.py"
#: The object in courant/verify/pipeline.py that writes the next action of a verdict each rule
#: decides: a `rule ==` branch of `_next_action` (the constant it returns, where it has one) and
#: the rules of `_SPEC_RULES` (`_conformance_action`). A pointer, not a copy of the sentence:
#: G-UNIT-EXPLAIN scans the pipeline and holds this table to it.
_VERDICT_ACTION: dict[str, str] = {
    "VER-5.7": "_conformance_action", "VER-5.8": "_conformance_action",
    "VER-5.9": "_conformance_action", "VER-5.10": "_UNMEASURED_ACTION",
    "VER-5.11": "_conformance_action", "VER-5.12": "_conformance_action",
    "VER-5.13": "_conformance_action", "VER-5.16": "_next_action",
    "VER-5.17": "_next_action", "VER-5.18": "_UNREAD_ACTION",
    "VER-5.19": "_PRACTICE_ACTION", "VER-5.20": "_COLLATED_ACTION",
    "VER-5.21": "_DICTIONARY_ACTION",
}


def _action_source(rule: str | None) -> str | None:
    return f"{_PIPELINE} ({_VERDICT_ACTION[rule]})" if rule in _VERDICT_ACTION else None

_POLICY = "courant/verify/policy.py"
_SENTENCES = "courant/verify/sentences.py"
_DIAGNOSIS = "courant/diagnosis/deterministic.py"


@dataclass(frozen=True)
class Code:
    """One id a verdict can cite."""

    id: str                     # the id as a verdict carries it (a family's as written)
    family: str                 # one of FAMILIES
    means: str
    action: str | None          # GATE-16's sentence (`_ACTIONS`); None: `_NO_ACTION` says why
    not_checked: str
    source: str                 # the module that raises or decides it
    #: finding and check: the `kinds.Entry` of each bar (one for a one-bar id).
    kinds: tuple[kinds.Entry, ...] = ()
    #: insufficient: the rule that decides it; rule: the verdict it gives.
    rule: str | None = None
    verdict: str | None = None
    #: A fact about the entry the reader needs, such as no verdict path reaching it today.
    note: str | None = None
    #: rule and insufficient: where the pipeline writes the next action of a verdict this
    #: code's rule decides, when it writes one of its own (`_VERDICT_ACTION`).
    next_action_source: str | None = None

    def say(self, **values: str) -> str | None:
        """The action sentence with its values filled in (INV-1), or None for an id with none. A
        value not given is `ACTION_VALUES`' wording; the measured set is `forks.measured_label`."""
        if self.action is None:
            return None
        return self.action.format_map({**ACTION_VALUES, "measured": forks.measured_label(),
                                       **values})

    @property
    def action_text(self) -> str:
        if self.action is None:
            return _NO_ACTION.get(self.id, NO_ACTION_YET)
        text = self.say() or ""
        if self.next_action_source is None:
            return text
        # Until `say.actions` is on by default (T-GATE-DEFAULT), a default verdict prints the
        # pipeline's own sentence for this code's rule: said, so explain never contradicts it.
        return (f"{text} Under the default checks a verdict this code's rule decides prints the "
                f"next action written by {self.next_action_source}.")

    def to_dict(self) -> dict:
        out = {"id": self.id, "family": self.family, "means": self.means,
               "action": self.action, "not_checked": self.not_checked, "source": self.source}
        if self.kinds:
            out["kinds"] = [{"id": e.id, "kind": e.kind} for e in self.kinds]
        for key in ("rule", "verdict", "note", "next_action_source"):
            if getattr(self, key) is not None:
                out[key] = getattr(self, key)
        return out


# ---------------------------------------------------------------- finding and check (kinds)
def _bar_label(e: kinds.Entry) -> str:
    return f"@{e.bar} ({kinds.BARS[e.bar]})"


def _limits(e: kinds.Entry) -> str:
    """What one kinds entry does not check: where it does not decide, from its own fields."""
    if e.kind in (kinds.LAW, kinds.CONTRACT):
        text = f"A {e.kind}: it decides only where it holds, which is {e.conditions}."
    elif e.kind == kinds.PRACTICE and e.domain:
        text = (f"A rule of practice, measured in {e.domain} ({', '.join(e.measured_in)}); "
                "outside that domain its threshold is not measured.")
    elif e.kind == kinds.PRACTICE:
        text = "A rule of practice with no committed measurement of its threshold."
    else:
        text = ("Courant's own reading, not the run: it names what was not read and never "
                "decides the verdict.")
    if not e.enters_reasons:
        text += " It enters no verdict today" + (f": {e.note}." if e.note else ".")
    return text


def _from_kinds() -> list[Code]:
    by_code: dict[str, list[kinds.Entry]] = {}
    for e in kinds.REGISTRY:
        by_code.setdefault(e.code, []).append(e)
    out = []
    for code, entries in by_code.items():
        sources = {e.raised_by for e in entries}
        if len(sources) != 1:
            raise ValueError(f"{code}: its bars are raised by more than one module: {sources}")
        source = sources.pop()
        if len(entries) == 1 and entries[0].bar is None:
            means, limits = entries[0].states, _limits(entries[0])
        else:
            means = "\n".join(f"{_bar_label(e)}: {e.states}" for e in entries)
            limits = "\n".join(f"@{e.bar}: {_limits(e)}" for e in entries)
        family = CHECK if source in (kinds.CHECK, kinds.FIELD_CHECK) else FINDING
        out.append(Code(code, family, means, _ACTIONS.get(code), limits, source,
                        kinds=tuple(entries)))
    return out


# ---------------------------------------------------------------- insufficient
#: What each `insufficient` code leaves unjudged. The order of the policy is what makes these
#: true: a rule that matches first decides (`policy.decide`), and VER-5.8 to VER-5.21 change only
#: what an earlier rule left (`policy.apply_conformance`, `apply_version`, `apply_input`,
#: `apply_reading`, `apply_practice`).
_INSUFFICIENT_NOT_CHECKED = {
    "no_output": "Nothing about the run: no rule after VER-5.1 is asked.",
    "unrecognised_log": ("Nothing about the run: the log was not read as solver output (a fork "
                         "whose log is not read, or too little of it recognised), so no later "
                         "rule is asked."),
    "no_residuals": ("Whether the run converged: it has no residual history. A crash, a "
                     "non-finite residual, a Trust Grade of C or D or a finding about the run "
                     "would have rejected it first."),
    "no_time_markers": ("Which step the run reached, and that it ended: its residuals carry no "
                        "time step. A crash, a non-finite residual, a Trust Grade of C or D or a "
                        "finding about the run would have rejected it first."),
    "truncated_log": ("The Trust Grade and the findings (VER-5.3, VER-5.4): an unconverged "
                      "residual is what a run cut early looks like. A fatal signature or a "
                      "non-finite residual in the log would have rejected it first."),
    "log_over_limit": ("The run after the lines read, and its end: the log is longer than the "
                       "most Courant reads of one log. A fatal signature or a non-finite "
                       "residual in the lines read, or a nonzero exit code given, would have "
                       "rejected it first."),
    "spec_hash_mismatch": ("Conformance to the task: the specification is void. A reject on the "
                           "run's own evidence stands."),
    "spec_value_unreadable": ("Whether the case is the problem that was asked, for the value "
                              "that could not be read. The run's own evidence was judged and "
                              "gave no reject."),
    "unsupported_version": ("Whether the gate's error rates hold for this fork or version: they "
                            "were not measured on it. The run's own evidence was judged and gave "
                            "no reject."),
    "spec_invalid": ("Conformance to the task: no case can conform to an impossible "
                     "specification. A reject on the run's own evidence stands."),
    "spec_extracted_mismatch": ("Conformance as binding: a specification nobody confirmed cannot "
                                "reject. A reject on the run's own evidence stands."),
    "spec_role_unresolved": ("The value the specification names by a role that resolves to no "
                             "location, or to more than one, in this case."),
    "time_scheme_unreadable": ("Whether the run is steady or transient, and so which bar its "
                               "residuals are held to."),
    "answer_unsettled": ("Whether the answer the run monitored is right once it settles: each "
                         "criterion named (CONV-15, behind --checks next) found it still moving, "
                         "or its iterative error above its tolerance. Every sample was read, and "
                         "the run's own evidence gave no reject."),
    "reading_incomplete": ("What the reading check names as not read: the solver, a flow "
                           "field's residual history, the time loop or its end, or the Courant "
                           "number. The run's evidence that was read gave no reject."),
    "unread_version": ("Whether the run's fork and version are ones the gate's error rates were "
                       "measured on: they could not be read. The run's own evidence was judged "
                       "and gave no reject."),
    "practice_unmeasured": ("Whether the rule of practice named is right about this run: its "
                            "threshold was not measured on this kind of case, so it neither "
                            "rejects nor accepts it. The laws of a sound run and the run's own "
                            "criteria were judged and gave no reject."),
    "collated_decomposition": ("The run's ranks: a collated decomposition is not read, so the run "
                               "is not judged on the case's root alone. The run's own evidence "
                               "that was read gave no reject."),
    "dictionary_unread": ("What the dictionaries named set, and every check that reads them: they "
                          "exist and could not be read. The run's own evidence that was read gave "
                          "no reject."),
}

#: Every rule `courant/verify/policy.py` returns (G-UNIT-EXPLAIN scans the file and holds this
#: to it): the verdict each gives, and the meaning of those no table states.
POLICY_RULES: dict[str, str] = {
    "VER-5.1": "insufficient", "VER-5.2": "reject", "VER-5.3": "reject", "VER-5.4": "reject",
    "VER-5.5": "insufficient", "VER-5.6": "accept", "VER-5.7": "reject",
    "VER-5.8": "insufficient", "VER-5.9": "insufficient", "VER-5.10": "insufficient",
    "VER-5.11": "insufficient", "VER-5.12": "insufficient", "VER-5.15": "insufficient",
    "VER-5.16": "insufficient", "VER-5.17": "insufficient", "VER-5.18": "insufficient",
    "VER-5.19": "insufficient", "VER-5.20": "insufficient", "VER-5.21": "insufficient",
}

_REACHED_BY_NO_PATH = "No verdict path gives this code today; the closed table holds it."


def _unreached(e: sentences.Insufficient) -> str | None:
    if e.rule not in POLICY_RULES:
        return _REACHED_BY_NO_PATH
    second = sentences.SECOND_CODE.get(e.rule)
    if sentences.BY_RULE.get(e.rule) is not e and (second is None or second[0] is not e):
        return (f"No verdict path gives this code today: {e.rule} gives "
                f"{sentences.BY_RULE[e.rule].code}.")
    return None


def _from_insufficient() -> list[Code]:
    out = []
    for name, e in sentences.INSUFFICIENT.items():
        source = _POLICY if e.rule in POLICY_RULES else _SENTENCES
        out.append(Code(e.code, INSUFFICIENT, e.sentence, _ACTIONS.get(e.code),
                        f"{_INSUFFICIENT_NOT_CHECKED[name]} Read: {e.input}, by {e.method}.",
                        source, rule=e.rule, note=_unreached(e),
                        next_action_source=(_action_source(e.rule)
                                            if sentences.BY_RULE.get(e.rule) is e else None)))
    return out


# ---------------------------------------------------------------- rule
_RULE_MEANS = {
    "VER-5.2": ("The run crashed (a fatal error, a signal or a non-zero exit code) or a residual "
                "became NaN or infinite."),
    "VER-5.3": ("The Trust Grade is C or D: the deterministic verification checks found a "
                "conservation or convergence failure."),
    "VER-5.4": ("A finding about the run is above INFO. A finding about Courant's own reading ("
                + ", ".join(sorted(policy.READER_LIMITATIONS)) + ") never decides."),
    "VER-5.6": ("No other rule matched: the log was recognised, the run did not crash or "
                "diverge, its end was read, its Trust Grade is A or B, no finding about the run "
                "is above INFO, and its residual history was read."),
    "VER-5.7": ("A value the task specification names does not match the case: the run solved "
                "a different problem, however well it converged."),
}
_RULE_NOT_CHECKED = {
    "VER-5.2": ("The rules after it: once the run crashed or diverged, the Trust Grade, the "
                "findings and the residual history do not decide."),
    "VER-5.3": "The rules after it: the findings and the residual history do not decide.",
    "VER-5.4": "The rules after it: the residual history does not decide.",
    "VER-5.6": ("An accept is decided by validity: discretisation error (one run on one mesh), "
                "accuracy against reference data, and each line the verdict lists under not "
                "assessed were not checked."),
    "VER-5.7": sentences.SPEC_SCOPE,
}


def _from_rules() -> list[Code]:
    out = []
    for rule in sorted(set(POLICY_RULES) | set(sentences.BY_RULE),
                       key=lambda r: int(r.rsplit(".", 1)[1])):
        source = _POLICY if rule in POLICY_RULES else _SENTENCES
        action = _ACTIONS.get(rule)
        if rule in sentences.BY_RULE:
            e = sentences.BY_RULE[rule]
            action = _ACTIONS.get(e.code)       # the code's sentence, in one place
            means = f"The verdict is insufficient, {e.code}: {e.sentence}"
            limits = f"{_INSUFFICIENT_NOT_CHECKED[e.name]} Read: {e.input}, by {e.method}."
            verdict = "insufficient"
            note = None if rule in POLICY_RULES else _REACHED_BY_NO_PATH
        else:
            means, limits, verdict, note = (_RULE_MEANS[rule], _RULE_NOT_CHECKED[rule],
                                            POLICY_RULES[rule], None)
        if rule in POLICY_RULES and POLICY_RULES[rule] != verdict:
            raise ValueError(f"{rule}: POLICY_RULES says {POLICY_RULES[rule]}, the table {verdict}")
        out.append(Code(rule, RULE, means, action, limits, source, verdict=verdict, note=note,
                        next_action_source=_action_source(rule)))
    return out


# ---------------------------------------------------------------- taxonomy
_CAUSE_ONLY = ("A probable cause is diagnosis, attached as explanation, and never decides the "
               "verdict (ARC-3): that the cause is the right one, and that its fix would work, "
               "are not checked.")


def _from_taxonomy() -> list[Code]:
    out = []
    for code, t in taxonomy.TAXONOMY.items():
        limits = _CAUSE_ONLY if t.detectable else (
            f"Never named as a probable cause: {t.why_undetectable} {_CAUSE_ONLY}")
        out.append(Code(code, TAXONOMY, f"{t.title}: {t.summary}", None, limits, _DIAGNOSIS))
    return out


def _build() -> dict[str, Code]:
    out: dict[str, Code] = {}
    for c in _from_kinds() + _from_insufficient() + _from_rules() + _from_taxonomy():
        if c.id in out:
            raise ValueError(f"{c.id} has two entries ({out[c.id].family}, {c.family})")
        out[c.id] = c
    return out


#: Every id a verdict can cite, by id.
REGISTRY: dict[str, Code] = _build()


def lookup(code: str) -> Code | None:
    """The entry of an id as a verdict carries it: exact, a two-bar id with its bar
    (`cfl.max@own`), a family's concrete id (`bounding.k`), or a unique match ignoring case.
    None for an id with no entry."""
    if not code:
        return None
    if code in REGISTRY:
        return REGISTRY[code]
    bare = code.split("@", 1)[0]
    if bare in REGISTRY:
        return REGISTRY[bare]
    found = {e.code for e in kinds.entries_for(bare)}
    if len(found) == 1:
        return REGISTRY[found.pop()]
    folded = [c for c in REGISTRY.values() if c.id.casefold() == code.casefold()]
    return folded[0] if len(folded) == 1 else None


def nearest(code: str, n: int = 3) -> list[str]:
    """The `n` ids closest to `code` by spelling, closest first (deterministic)."""
    return difflib.get_close_matches(code, sorted(REGISTRY), n=n, cutoff=0.0)


__all__ = [
    "ACTION_VALUES",
    "ASK_FOR_A_PAIR",
    "CHECK",
    "FAMILIES",
    "FINDING",
    "INSUFFICIENT",
    "NO_ACTION_YET",
    "POLICY_RULES",
    "REGISTRY",
    "RULE",
    "TAXONOMY",
    "UNSUPPORTED_VERSION_ACTION",
    "Code",
    "lookup",
    "nearest",
]
