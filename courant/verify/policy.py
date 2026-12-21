"""The verdict policy: the only place a verdict is decided (TRD VER-5, VER-6, ARC-2).

A pure function of what the deterministic nodes established. No model output
reaches it (INV-1). Diagnosis is attached as explanation and never consulted
here (ARC-3).
"""

from __future__ import annotations

import re

from courant.events import EventKind
from courant.events.diverged import diverged
from courant.events.time_markers import no_time_markers

#: Markers any OpenFOAM solver log carries. Without one of them the text is not
#: a solver log, and inferring "it crashed" from a missing `End` would judge a
#: file we cannot read.
_RECOGNISED = re.compile(
    r"^(?:Exec\s*:|Time = |\S+:\s+Solving for |--> FOAM FATAL|\[\d+\] --> FOAM FATAL)",
    re.MULTILINE)


#: Findings that report Courant's own inability to read an input. They are a
#: gap in what was checked, not evidence about the run (INV-3), so they go under
#: "not assessed" and never decide a verdict. RRD RM-01 v0 found the first one
#: deciding a healthy tutorial's verdict.
READER_LIMITATIONS = frozenset({"case.unreadable_dict", "case.unread_value"})


def evidential(findings):
    """Findings that are evidence about the run, as opposed to about our reader."""
    return [f for f in findings if f.id not in READER_LIMITATIONS]


def recognised(log_text: str) -> bool:
    return bool(_RECOGNISED.search(log_text))


#: TRD ADP-3 (c), VER-5.1 (`log.unrecognised`, behind `--checks next`): the recognised-fraction
#: bar. A log whose time loop's non-blank lines the parser read in a share under it
#: (`LogParser.recognised_share`) is `insufficient`, `unrecognised_log`: never parsed into
#: silence. Registered once, on the committed logs and fixtures: half the lowest share of any
#: committed log that holds a residual step (11 of 51 lines), rounded down to the hundredth.
#: Every committed log under it is a utility's (checkMesh, topoSet, postProcess), insufficient
#: under the default already (G-UNIT-UNRECOGNISED holds it to them).
RECOGNISED_BAR = 0.10


def below_bar(share: float | None) -> bool:
    """VER-5.1's second question: whether a log's recognised share is under `RECOGNISED_BAR`. A
    log with no time loop to count (None) is not: VER-5.15 and VER-5.5 answer for it."""
    return share is not None and share < RECOGNISED_BAR


def counted(findings, trust, decision=None):
    """(findings, trust) as VER-5.3 and VER-5.4 count them: as given, or under
    `decide.applicability` only what `deciding` says may decide (`decision`), the Trust Grade
    computed from those results alone (TRD APL-4)."""
    if decision is None:
        return findings, trust
    if trust is not None:
        from courant.verification.grade import TrustReport

        trust = TrustReport.from_results(trust.run_id, list(decision.results))
    return list(decision.findings), trust


def is_suspect(findings, trust, decision=None) -> bool:
    """Whether a run that finished still needs explaining.

    There are two independent signals, because they catch different mistakes:

    * A checker raised something above INFO: a viscosity outside any
      plausible fluid range, a residual plateau, a bounding storm. The run
      finished, and the setup is still wrong.
    * The Trust Grade is C or D: the deterministic physics suite found a
      conservation or convergence failure.

    It stays silent otherwise. A tool that cries wolf on healthy runs gets
    uninstalled, which is why certification asserts that an unmodified tutorial
    produces no findings. This is the one definition of "suspect". The
    orchestrator and the verifier both call it.
    """
    from courant.diagnosis.findings import FindingSeverity
    from courant.verification.grade import TrustGrade

    findings, trust = counted(findings, trust, decision)    # APL-4, under the switch
    if any(f.severity is not FindingSeverity.INFO for f in evidential(findings)):
        return True
    return trust is not None and trust.grade in (TrustGrade.C, TrustGrade.D)


def is_residual_step(event) -> bool:
    """VER-5.5: whether an event is residual evidence. A RESIDUAL event counts only when it is
    a numbered solver step (`iteration` set, from a `Time =` line) that carries at least one
    field's initial residual (a `Solving for` line).

    The parser emits a RESIDUAL event for any step with data, so a step holding only a Courant
    number, continuity errors or a timing line is one too, and so is the single step of a log
    with no time loop (a checkMesh log). None of those is a residual history: counting them
    accepted `tests/fixtures/real_openfoam/cavity_checkmesh.log` as TRUSTWORTHY grade A, and a
    healthy corpus log with every `Solving for` line, or every `Time =` line, removed.
    """
    if event.kind is not EventKind.RESIDUAL:
        return False
    p = getattr(event, "payload", None)
    return p is not None and p.iteration is not None and bool(p.initial_residuals)


def decide(is_recognised: bool, events, findings, trust, *,
           truncated: bool = False, decision=None,
           flow_prescribed: bool = False, unrecognised: bool = False,
           under_bar: bool = False) -> tuple[str, str]:
    """(verdict, rule). Rules are evaluated in order; the first that matches wins.

    `unrecognised` (TRD ADP-3, VER-5.1's `unrecognised_log`, tier 3): the log's banner names a
    fork whose log grammar Courant does not read (`courant.watcher.parser.reads_fork`; on by
    default, with `verdict.tier`, and never under `--checks 0.8.0`). It is asked first, with
    VER-5.1, so no crash read from such a log rejects it and nothing in it is accepted.
    `under_bar` (the same code, under `log.unrecognised`): the log's recognised share is under
    the bar (`below_bar`). It is asked after VER-5.2: a crash or a blow-up the parser read is a
    recognised line and a broken law, and rejects (D3), however many lines of the trace around
    it no pattern reads. The pipeline asks both questions; this names no fork (ARC-14).

    `flow_prescribed` (TRD VER-30, `reader.prescribed_flow`, by default from 1.1.0;
    `reading.prescribed_flow`): the solver's
    own loop skips its momentum and pressure solve on a switch the case writes on (interIsoFoam,
    `PIMPLE/frozenFlow yes`, interIsoFoam.C:168), so the interface advection is the run's whole
    solve and prints no `Solving for` line: VER-5.5 does not decide on the absence of one. Every
    other rule is asked as before (a run with no `Time =` line is still VER-5.15), and the
    reading check (VER-5.17) still asks the time loop, the end and the Courant number, and asks
    the advected phase fraction's lines, read whole, at every step in place of the residuals,
    and a printed Phase-1 Min or Max outside [0, 1] beyond round-off, which no measured rule
    judges (never an accept, in any zone, and never a reject); the law `bounds.phase_fraction`
    rejects a printed number that is not finite (VER-5.3).

    `truncated` (VER-5.16): no exit code was given and the log does not end in `End`
    (`courant.watcher.exitcode.run_exit_code` is None), so the run's end is unknown. What the
    log shows failed still rejects: a CRASH, which then comes only from a fatal signature in the
    log, and a non-finite residual (VER-5.2). VER-5.3 and VER-5.4 judge a run that finished (an
    unconverged residual is what a run cut early looks like), so a log whose end is unknown is
    `NOT_ASSESSABLE` before they are asked.

    `decision` (TRD APL-4, under `decide.applicability`): `deciding`'s answer; VER-5.3 and VER-5.4
    then count only the findings and results it says may decide (`counted`). None: every one.
    """
    findings, trust = counted(findings, trust, decision)
    if not is_recognised or not events or unrecognised:
        return "NOT_ASSESSABLE", "VER-5.1"
    kinds = {e.kind for e in events}
    if EventKind.CRASH in kinds or diverged(events):            # ADP-5: one definition
        return "NOT_TRUSTWORTHY", "VER-5.2"
    if under_bar:
        return "NOT_ASSESSABLE", "VER-5.1"
    if truncated:
        return "NOT_ASSESSABLE", "VER-5.16"
    from courant.verification.grade import TrustGrade

    if trust is not None and trust.grade in (TrustGrade.C, TrustGrade.D):
        return "NOT_TRUSTWORTHY", "VER-5.3"
    from courant.diagnosis.findings import FindingSeverity

    if any(f.severity is not FindingSeverity.INFO for f in evidential(findings)):
        return "NOT_TRUSTWORTHY", "VER-5.4"
    if not any(is_residual_step(e) for e in events):
        if no_time_markers(events):
            return "NOT_ASSESSABLE", "VER-5.15"
        if not flow_prescribed:
            return "NOT_ASSESSABLE", "VER-5.5"
    return "TRUSTWORTHY", "VER-5.6"


def held_by_own_condition(findings, *, config, solver: str | None, case_dir: str | None,
                          checks: str, prescribed=...) -> tuple[list, list[tuple[str, str]]]:
    """Without the applicability decision (`decide.applicability` off: the default): the
    findings that may decide, and `(code, why)` for each one its law's own condition sets aside.
    One law, `bc.overconstrained`: asked `applicability.overconstrained_holds` (the
    decision's `_overconstrained`, one implementation), it does not decide where what was read
    of every over-constrained patch's own conditions shows the flow through it may be
    supersonic (the re-judging of RRD RM-40's kept tutorials: rhoCentralFoam LadenburgJet60psi).
    And `physics.nu` (TRD VER-30, `reader.prescribed_flow`, by default from 1.1.0): asked
    `applicability.viscosity_used` (the decision's own condition of it, one implementation), it
    does not decide on a prescribed flow, whose equations use no viscosity: `prescribed`, the
    verdict's one answer of `reading.prescribed_flow` (asked of the switch and the log by the
    pipeline, which hands it here, None when not prescribed); `...` (not handed: the pre-run
    check, before any log) asks it of the switch alone.
    The finding is not rewritten: its severity stays the checker's, and it leaves what decides
    as an abstained item leaves `deciding`'s findings. The one place both default paths ask,
    `courant verify` (`pipeline._verify`) and the pre-run check (`preflight._views`); under
    `decide.applicability`, `deciding` asks the same condition."""
    from courant.diagnosis.findings import FindingSeverity

    kept: list = []
    held: list[tuple[str, str]] = []
    for f in findings:
        if f.id == "bc.overconstrained" and f.severity is not FindingSeverity.INFO:
            from courant.verify.applicability import overconstrained_holds

            holds, why = overconstrained_holds(config=config, solver=solver, case_dir=case_dir,
                                               checks=checks)
            if not holds:
                held.append((f.id, why))
                continue
        if f.id == "physics.nu" and f.severity is not FindingSeverity.INFO:
            from courant.verify.applicability import viscosity_used

            holds, why = viscosity_used(config=config, solver=solver, case_dir=case_dir,
                                        checks=checks, prescribed=prescribed)
            if not holds:
                held.append((f.id, why))
                continue
        kept.append(f)
    return kept, held


def deciding(findings, trust_results, fingerprint, *, events=(), config=None,
             solver: str | None = None, log_text: str | None = None, checks: str = "default",
             zero_components: tuple[str, ...] = (), laminar=None, env: dict | None = None,
             residual_set_aside=frozenset(), case_dir: str | None = None,
             envelope_fingerprint=None, pair_measured: bool | None = None,
             prescribed=...):
    """TRD APL-4: the one definition of which findings and verification results may decide a run
    (`courant.verify.applicability.Decision`). Under `decide.applicability` (`--checks next`)
    VER-5.3, VER-5.4 and the Trust Grade count only what it returns, on every verdict path: the
    pipeline (`courant verify` single, `--batch`, `--pack`, `--record`, `courant precheck`,
    `courant watch`, the MCP tools and the gate command behind the Action) and the pre-run check
    (`SETUP_FAULT`).

    Each finding and each result that ran is matched to its registry entry (`kinds`), its bar
    re-asked of the one definition its check asked (`applicability.bar_of`), and asked whether
    it applies (`applicability.applies`): a law where its conditions hold, a contract where its
    criterion is written and the solver stops on it, a rule of practice only on a measured kind
    of case. A code with no entry decides, as it did. A reader limitation passes through
    (`evidential` keeps it out of VER-5.4, as before), and so does a skipped result, which
    grades nothing. What does not apply is dropped from what decides and listed under
    `abstained` with its reason; a rule of practice above INFO or OK is an advisory too, with its
    value, threshold and why. With no case directory (`fingerprint.source == "view"`, or none)
    the envelope is not assessed and every check decides as it does without the switch. No model
    takes part (INV-1).

    `envelope_fingerprint` (TRD APL-11, `spec.fingerprint`): with a binding specification that
    pins membership facts, the fingerprint whose membership the envelope is asked of (the
    reference's pinned facts, the run's others: `courant.spec.fingerprint_items.pinned`), so an
    inert edit to the run's case cannot take it out of the envelope; the run's own `fingerprint`
    is still what the laws read and what the decision states.

    `caps` (TRD APL-3, APL-4 as amended 27 Nov 2026; D5): of the advisories, each rule of
    practice the envelope alone kept from deciding (`applicability.capped`: zone 2, its own
    condition holding) whose result would reject inside its measured domain, by the rules that
    reject: a finding above INFO (VER-5.4), a result whose grade alone is C or D (VER-5.3). They
    do not decide here either: `apply_practice` turns a provisional accept with any of them into
    `insufficient` (VER-5.19). `pair_measured` is the adapter's answer for the run's (fork,
    version) pair (`forks.SolverVersion.measured`): False, a pair outside the measured set (tier
    2 or 3), and the rules of practice neither decide (`applicability.applies`, with a case
    directory or without: VER-5.10 as amended 3 Dec 2026, T-REL-REVIEW policy-1) nor cap;
    VER-5.10 withholds the accept.

    `prescribed` (TRD VER-30): the verdict's one answer of `reading.prescribed_flow`, which the
    pipeline asks once of the switch and the log and hands here for `physics.nu`'s own
    condition (`applicability.viscosity_used`); None: not prescribed; `...` (not handed: the
    pre-run check, which gives no `events`) asks it of the switch and `events`."""
    from courant.verify import applicability as ap
    from courant.verify import kinds

    subject = ap.Subject(fingerprint=fingerprint, events=tuple(events), config=config,
                         solver=solver, log_text=log_text, checks=checks,
                         zero_components=tuple(zero_components), laminar=laminar, env=env,
                         residual_set_aside=frozenset(residual_set_aside),
                         case_dir=str(case_dir) if case_dir else None,
                         envelope_fingerprint=envelope_fingerprint, prescribed=prescribed,
                         pair_measured=pair_measured)
    from courant.verification.grade import TrustGrade, compute_grade

    kept_findings, kept_results, advisories, decided, abstained = [], [], [], [], []
    caps: list = []
    noaccept: list[str] = []

    def judge(code: str, severity: str, quiet: bool, value, threshold, rejects: bool) -> bool:
        bar = ap.bar_of(code, subject)
        entry = ap.entry_for(code, bar)
        if entry is None:                       # no entry: decides as it did
            decided.append(ap.Item(code, bar, None))
            return True
        ok, why = entry.applies(subject)
        if ok:
            decided.append(ap.Item(code, bar, entry.kind))
            return True
        abstained.append(ap.Item(code, bar, entry.kind, why))
        if not quiet:                           # VER-38: a correction that cannot accept
            held = ap.noaccept(entry.id, subject)
            if held is not None and held not in noaccept:
                noaccept.append(held)
        if entry.kind == kinds.PRACTICE and not quiet:
            advisory = ap.Advisory(code, bar, severity, value, threshold, why)
            advisories.append(advisory)
            if rejects and pair_measured is not False and ap.capped(entry, subject):
                caps.append(advisory)           # APL-4 as amended: it caps (VER-5.19)
        return False

    for f in findings:
        if f.id in READER_LIMITATIONS:
            kept_findings.append(f)
            continue
        sev = f.severity.value
        # VER-5.4: a finding above INFO rejects where it decides.
        if judge(f.id, sev, sev == "info", f.value, f.threshold, sev != "info"):
            kept_findings.append(f)
    for r in trust_results or ():
        if r.skipped:
            kept_results.append(r)
            continue
        sev = r.severity.value
        # VER-5.3: a result whose grade alone is C or D rejects where it decides.
        rejects = compute_grade([r]) in (TrustGrade.C, TrustGrade.D)
        if judge(r.check_code, sev, sev == "ok", r.value, r.threshold, rejects):
            kept_results.append(r)
    assessed = subject.not_assessed is None
    kind, why = subject.kind if assessed else (None, None)
    asked = envelope_fingerprint if envelope_fingerprint is not None else fingerprint
    return ap.Decision(findings=tuple(kept_findings), results=tuple(kept_results),
                       advisories=tuple(advisories), caps=tuple(caps), noaccept=tuple(noaccept),
                       decided=tuple(decided),
                       abstained=tuple(abstained), fingerprint=fingerprint, envelope_kind=kind,
                       not_assessed=subject.not_assessed, envelope_reason=why,
                       membership_source=(None if not assessed else "run"
                                          if envelope_fingerprint is None else "specification"),
                       membership_unread=ap.membership_unread(asked, kind, env)
                       if assessed else ())


def apply_conformance(verdict: str, rule: str, block, *,
                      extracted: bool = False) -> tuple[str, str]:
    """Fold deck-versus-spec conformance into the verdict (PRD 2.0 P2-SPEC-2, P2-SPEC-3).

    - VER-5.8: the specification is not the one locked before the run. Its conformance is
      void; a verdict already rejected on the run's own evidence stays rejected.
    - VER-5.7: a value the specification names does not match the case. The run solved a
      different problem, however well it converged (RRD RM-18).
    - VER-5.11: the specification is impossible in itself (SPEC-9): no case could conform, so
      it says nothing about this one. Never `reject` on its account.
    - VER-5.12: `extracted` (SPEC-7): the specification was drafted by a model and nobody
      confirmed it, so it is not binding. A mismatch gives `insufficient`, never `reject`; with
      no mismatch the verdict is the run's own (an accept is decided by validity, not by the
      specification). It is an input here, before anything is decided, so no later label can
      be the only thing standing between an unconfirmed extraction and a `reject`.
    - VER-5.9: a named value could not be read from the case, so an otherwise clean run
      cannot be accepted as the problem that was asked.
    """
    if block.locked_sha256 and block.locked_sha256 != block.spec_sha256:
        return (verdict, rule) if verdict == "NOT_TRUSTWORTHY" else ("NOT_ASSESSABLE", "VER-5.8")
    if spec_invalid(block):
        return (verdict, rule) if verdict == "NOT_TRUSTWORTHY" else ("NOT_ASSESSABLE", "VER-5.11")
    if block.nonconformant:
        if verdict == "NOT_TRUSTWORTHY":
            return verdict, rule
        return ("NOT_ASSESSABLE", "VER-5.12") if extracted else ("NOT_TRUSTWORTHY", "VER-5.7")
    if block.unreadable and verdict == "TRUSTWORTHY":
        return "NOT_ASSESSABLE", "VER-5.9"
    return verdict, rule


def apply_version(verdict: str, rule: str, measured: bool | None, *,
                  unread: bool = False, tier: int | None = None) -> tuple[str, str]:
    """VER-5.10 (ADP-1; VER-15 step 5): only a provisional accept changes. A run whose fork or
    version is outside the set the error rates were measured on is `insufficient`; a reject on
    the run's own evidence, a nonconformance (VER-5.7), and an `insufficient` under its own rule,
    stand.

    `measured` is the adapter's answer (`courant.forks.SolverVersion.measured`), so this names
    no fork and no version (ARC-14): True inside the set, False outside it, None when the
    version could not be read from the solver log or a file the run wrote (an input's header
    never counts). None leaves the verdict as it is unless `unread` (VER-5.18, `version.unread`,
    behind `--checks next`): then an unread fork or version is not the measured set either, and
    the accept is `insufficient` under VER-5.18.

    `tier` is the adapter's D3 tier of the pair read (`courant.forks.SolverVersion.tier`), handed
    under `verdict.tier` (behind `--checks next`; None otherwise): on tier 2 (read, not measured)
    or tier 3 (not supported) the accept is `insufficient` under VER-5.10 (VER-5.10 as amended
    27 Nov 2026); tier 1 and None leave the rule above to `measured`."""
    if verdict != "TRUSTWORTHY":
        return verdict, rule
    if measured is False or tier in (2, 3):
        return "NOT_ASSESSABLE", "VER-5.10"
    if measured is None and unread:
        return "NOT_ASSESSABLE", "VER-5.18"
    return verdict, rule


def apply_input(verdict: str, rule: str, *, collated: str | None = None,
                unread=()) -> tuple[str, str]:
    """VER-5.20 and VER-5.21 (TRD VER-26, VER-27; VER-15 step 5, after VER-5.10 and VER-5.18):
    only a provisional accept changes; a reject on the run's own evidence, and an `insufficient`
    under its own rule, stand.

    - VER-5.20 (`case.collated`): `collated` names a collated decomposition (`processors<N>/`)
      the case holds with no rank directory (`courant.case.mesh.collated_only`), so the run
      would be judged on the root alone: `insufficient`, `collated_decomposition`.
    - VER-5.21 (`case.unread_dict`): `unread` names the case dictionaries the verdict reads that
      exist and could not be read (`CaseConfig.unreadable`, the case reader's; nothing is parsed
      again here): `insufficient`, `dictionary_unread`. Nothing unread is waved through (D5).

    The pipeline hands each only under its switch; None and () leave the verdict as it is."""
    if verdict != "TRUSTWORTHY":
        return verdict, rule
    if collated:
        return "NOT_ASSESSABLE", "VER-5.20"
    if unread:
        return "NOT_ASSESSABLE", "VER-5.21"
    return verdict, rule


def apply_reading(verdict: str, rule: str, reading) -> tuple[str, str]:
    """VER-5.17 (TRD APL-7; VER-15 step 5, after VER-5.10): only a provisional accept changes. A
    run whose reading by the gate is incomplete (`courant.verify.reading.Reading`: the solver
    not one whose equations the gate reads, a flow field with no residual history, the time loop
    or its end not read, a Courant number printed and not read) is `insufficient`,
    `reading_incomplete`; a reject on the run's own evidence, and an `insufficient` under its
    own rule, stand. `reading` None (not checked) leaves the verdict as it is."""
    if reading is not None and not reading.complete and verdict == "TRUSTWORTHY":
        return "NOT_ASSESSABLE", "VER-5.17"
    return verdict, rule


def apply_practice(verdict: str, rule: str, decision) -> tuple[str, str]:
    """VER-5.19 (TRD APL-3, APL-4 as amended 27 Nov 2026; S's decision D5; VER-15 step 5, after
    VER-5.17): only a provisional accept changes. A run in zone 2 (its reading complete, its kind
    not measured) against which a rule of practice found what would reject it inside its measured
    domain (`decision.caps`, `deciding`'s) is `insufficient`, `practice_unmeasured`: the rule is
    not measured on this kind of case, so it neither rejects the run nor lets it be accepted. A
    reject on a law's or a contract's evidence, and an `insufficient` under its own rule, stand.
    `decision` None (`decide.applicability` off: the default) leaves the verdict as it is."""
    if decision is not None and decision.caps and verdict == "TRUSTWORTHY":
        return "NOT_ASSESSABLE", "VER-5.19"
    return verdict, rule


def apply_noaccept(verdict: str, rule: str, held) -> tuple[str, str]:
    """TRD VER-38 (`reader.noaccept`, behind `--checks next`; VER-15 step 5, after VER-5.17):
    only a provisional accept changes. A run on which a reader correction that cannot accept set
    aside what would have rejected or capped it (`held`: each in words, `Decision.noaccept`, a
    "Duplicate entry" stack read as no crash) is `insufficient`, VER-5.17 (`reading_incomplete`):
    the correction is not yet measured, so it may lower a reject and never makes an accept. TRD
    VER-42 as amended 18 Dec 2026 (`LAMINAR_INFLOW`) holds on the same terms a laminar run fed a
    turbulent inflow, whose deciding fact is not read (`LaminarReading.held`). A reject on the
    run's own evidence, and an `insufficient` under its own rule, stand."""
    if held and verdict == "TRUSTWORTHY":
        return "NOT_ASSESSABLE", "VER-5.17"
    return verdict, rule


def apply_stop(verdict: str, rule: str, stop) -> tuple[str, str]:
    """TRD VER-40 (`run.stop_reason`, behind `--checks next`; VER-15 step 5, after VER-38's
    `apply_noaccept`): only a provisional accept changes. A run stopped by the clock, the
    launcher or a signal (`stop.from_outside`) is never accepted as converged; a run that ended
    away from its endTime with no cause stated and a declared stopping criterion not shown met
    (`stop.unexplained_unmet`) is not either. Each is `insufficient`, VER-5.17
    (`reading_incomplete`): the run's own end is not read as its own. A reject on the run's own
    evidence, and an `insufficient` under its own rule, stand. `stop` None (the switch off, or
    no log) leaves the verdict as it is."""
    if verdict == "TRUSTWORTHY" and stop is not None and (stop.from_outside
                                                          or stop.unexplained_unmet):
        return "NOT_ASSESSABLE", "VER-5.17"
    return verdict, rule


def apply_settled(verdict: str, rule: str, held) -> tuple[str, str]:
    """TRD CONV-15 (`settled.*`, behind `--checks next`; VER-15 step 5, after VER-38's
    `apply_noaccept`): only a provisional accept changes. A run whose monitored answer the
    convergence block did not show settled, by a criterion switched on (`held`: each in words,
    `courant.converge.settled.held`), is `insufficient`, VER-5.17, under its second code
    `answer_unsettled` (cause `run`; `sentences.SECOND_CODE`, marked by the line
    `sentences.answer_not_settled` writes): the criterion is not yet measured, so it holds an
    accept and never rejects (VER-5.4b stays off).
    A reject on the run's own evidence, and an `insufficient` under its own rule, stand."""
    if held and verdict == "TRUSTWORTHY":
        return "NOT_ASSESSABLE", "VER-5.17"
    return verdict, rule


def spec_void(block) -> bool:
    return bool(block.locked_sha256 and block.locked_sha256 != block.spec_sha256)


def spec_invalid(block) -> bool:
    """SPEC-9: the specification is impossible in itself (and not void, which comes first)."""
    return bool(getattr(block, "invalid", ())) and not spec_void(block)


_GROUP = {
    ("conformance", "critical"): 0,
    ("event", "critical"): 0,
    ("finding", "critical"): 1,
    ("check", "critical"): 2,
    ("check", "major"): 2,
    ("finding", "warn"): 3,
    ("check", "minor"): 4,
}


def order_reasons(reasons):
    """VER-6: by group, then code, then log offset."""
    return tuple(sorted(reasons, key=lambda r: (
        _GROUP.get((r.kind, r.severity), 5), r.code,
        r.log_offset if r.log_offset is not None else -1)))
