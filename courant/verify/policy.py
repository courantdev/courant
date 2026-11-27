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
           truncated: bool = False, decision=None) -> tuple[str, str]:
    """(verdict, rule). Rules are evaluated in order; the first that matches wins.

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
    if not is_recognised or not events:
        return "NOT_ASSESSABLE", "VER-5.1"
    kinds = {e.kind for e in events}
    if EventKind.CRASH in kinds or diverged(events):            # ADP-5: one definition
        return "NOT_TRUSTWORTHY", "VER-5.2"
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
        return "NOT_ASSESSABLE", "VER-5.5"
    return "TRUSTWORTHY", "VER-5.6"


def held_by_own_condition(findings, *, config, solver: str | None, case_dir: str | None,
                          checks: str) -> tuple[list, list[tuple[str, str]]]:
    """Without the applicability decision (`decide.applicability` off: the default): the
    findings that may decide, and `(code, why)` for each one its law's own condition sets aside.
    One law today, `bc.overconstrained`: asked `applicability.overconstrained_holds` (the
    decision's `_overconstrained`, one implementation), it does not decide where what was read
    of every over-constrained patch's own conditions shows the flow through it may be
    supersonic (the re-judging of RRD RM-40's kept tutorials: rhoCentralFoam LadenburgJet60psi).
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
        kept.append(f)
    return kept, held


def deciding(findings, trust_results, fingerprint, *, events=(), config=None,
             solver: str | None = None, log_text: str | None = None, checks: str = "default",
             zero_components: tuple[str, ...] = (), laminar=None, env: dict | None = None,
             residual_set_aside=frozenset(), case_dir: str | None = None,
             envelope_fingerprint=None):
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
    is still what the laws read and what the decision states."""
    from courant.verify import applicability as ap
    from courant.verify import kinds

    subject = ap.Subject(fingerprint=fingerprint, events=tuple(events), config=config,
                         solver=solver, log_text=log_text, checks=checks,
                         zero_components=tuple(zero_components), laminar=laminar, env=env,
                         residual_set_aside=frozenset(residual_set_aside),
                         case_dir=str(case_dir) if case_dir else None,
                         envelope_fingerprint=envelope_fingerprint)
    kept_findings, kept_results, advisories, decided, abstained = [], [], [], [], []

    def judge(code: str, severity: str, quiet: bool, value, threshold) -> bool:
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
        if entry.kind == kinds.PRACTICE and not quiet:
            advisories.append(ap.Advisory(code, bar, severity, value, threshold, why))
        return False

    for f in findings:
        if f.id in READER_LIMITATIONS:
            kept_findings.append(f)
            continue
        sev = f.severity.value
        if judge(f.id, sev, sev == "info", f.value, f.threshold):
            kept_findings.append(f)
    for r in trust_results or ():
        if r.skipped:
            kept_results.append(r)
            continue
        sev = r.severity.value
        if judge(r.check_code, sev, sev == "ok", r.value, r.threshold):
            kept_results.append(r)
    assessed = subject.not_assessed is None
    kind, why = subject.kind if assessed else (None, None)
    asked = envelope_fingerprint if envelope_fingerprint is not None else fingerprint
    return ap.Decision(findings=tuple(kept_findings), results=tuple(kept_results),
                       advisories=tuple(advisories), decided=tuple(decided),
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
                  unread: bool = False) -> tuple[str, str]:
    """VER-5.10 (ADP-1; VER-15 step 5): only a provisional accept changes. A run whose fork or
    version is outside the set the error rates were measured on is `insufficient`; a reject on
    the run's own evidence, and an `insufficient` under its own rule, stand.

    `measured` is the adapter's answer (`courant.forks.SolverVersion.measured`), so this names
    no fork and no version (ARC-14): True inside the set, False outside it, None when the
    version could not be read from the solver log or a file the run wrote (an input's header
    never counts). None leaves the verdict as it is unless `unread` (VER-5.18, `version.unread`,
    behind `--checks next`): then an unread fork or version is not the measured set either, and
    the accept is `insufficient` under VER-5.18."""
    if verdict != "TRUSTWORTHY":
        return verdict, rule
    if measured is False:
        return "NOT_ASSESSABLE", "VER-5.10"
    if measured is None and unread:
        return "NOT_ASSESSABLE", "VER-5.18"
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
