"""What a verdict rests on: its advisories and its coverage (TRD APL-5; docs/specs/
spec-applicability.md D5, D7).

Under `verdict.coverage` (`--checks next`) `courant.verdict/2` carries two more top-level fields,
both read from what already decided the run and neither deciding anything:

- `advisories`: each rule of practice that found something and did not decide, with its value,
  its threshold and why it did not decide (`applicability.Decision.advisories`);
- `coverage`: the case's fingerprint (APL-2), the zone, the measured kind it is a member of, the
  checks that decided and those that abstained with their reasons (`policy.deciding`, the one
  definition), what applicability did not assess, and the gate's own reading of the run
  (`reading.check_reading`, APL-7).

The zone (D7; the review of T-COVERAGE-SCHEMA, M1): 3 when the reading is incomplete; else
null where applicability was not assessed (no case directory, or no envelope file: every check
decided, and `not_assessed` says why); else 1 on a measured kind, 2 on one not measured. A kind
matched with membership facts not read says which (`membership_unread`), and whose facts were
asked (`membership_source`: the run's, or a binding specification's pinned ones, APL-11).

Each reason of a two-bar id gains its `bar` (`kinds.BARS`, re-asked of the one definition its
check asked: the decision's own `bar_of`), and a contract reason on the case's own
`residualControl` (`@own`) the criterion it cites with the residual line that misses it:
`criterion` {`file`, `key`, `value`, `log_offset`}, the last the byte offset of the line's start
in the solver log. The reason's own `log_offset` is left as version 1 writes it, so `to_v1` is
version 1's bytes (M3). The field is a field `judge_residuals` found over its own declared
tolerance, which the bar is exactly (`ResidualJudgement.own`, B1); the entry is the one OpenFOAM
applies to it (`convergence.control_entry`); the line is that field's first solve in the step
the judgement read (`convergence.last_residual_event`, `LogParser.first_solve_at`), the solve
residualControl compares, and it is cited only when its residual is not below the tolerance
(OpenFOAM's test is `residual < tolerance`). Nothing is read from a reason's sentence.

`lines(verdict)` says in plain words what the verdict rests on, for every renderer: it never
claims more than the decided list. A zone 2 verdict a rule of practice capped (VER-5.19, APL-4 as
amended, D5) says so first, naming each capping finding with its value and its bar as the
verdict's own `insufficient.practice_unmeasured` reason carries them; the findings stay among the
advisories and the abstained checks, and the block lists them by code and bar under `caps`
(`Decision.caps`), absent where nothing capped.

Deterministic: no clock, no network, no model (INV-1).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from courant.verify import kinds

#: The zones of D7. Named ZONE_*: the measured set itself has one definition,
#: `courant.forks.MEASURED` (tests/unit/test_forks.py), which the zones read: an admitted candidate
#: pair (ADP-13) is in it and is judged as measured. The set the published error rates cover is
#: `courant.forks.rated()`, the measured set without the candidate.
ZONE_MEASURED, ZONE_UNMEASURED, ZONE_UNREAD = 1, 2, 3
#: Where a single-region case's `residualControl` is written (`CaseConfig.residual_control`).
FV_SOLUTION = "system/fvSolution"


@dataclass(frozen=True)
class Annotations:
    """What `verdict.coverage` adds to a version 2 verdict (`annotate`): per reason code, the
    fields its reasons gain; the advisories; the coverage block."""

    reasons: dict[str, dict] = field(default_factory=dict)
    advisories: tuple = ()
    coverage: object | None = None


def zone(reading, decision) -> int | None:
    """D7's zone of a run: 3 when the gate's reading is incomplete; None where applicability was
    not assessed (`decision.not_assessed` says why); 1 on a measured kind; 2 otherwise."""
    if reading is not None and not reading.complete:
        return ZONE_UNREAD
    if decision.not_assessed is not None:
        return None
    return ZONE_MEASURED if decision.envelope_kind is not None else ZONE_UNMEASURED


def fingerprint_doc(fingerprint) -> dict:
    """The coverage's fingerprint: the case's `courant.fingerprint/1` document, or
    `{"source": "view"}` when it was not read from a case directory."""
    if fingerprint is None or getattr(fingerprint, "source", "view") != "case":
        return {"source": "view"}
    return fingerprint.to_dict()


def kind_of(code: str, bar: str | None) -> str | None:
    """The registry's kind of a reason or a coverage item: the one kind every entry of its code
    shares, else its bar's entry's; None for a code with no entry."""
    found = {e.kind for e in kinds.entries_for(code)}
    if len(found) == 1:
        return found.pop()
    entry = kinds.entry_for(code, bar)
    return entry.kind if entry is not None else None


def citation(code: str, bar: str | None, *, events, config, checks: str,
             zero_components=(), residual_set_aside=frozenset(), first_solve_at=None):
    """The `Criterion` a contract reason of `code` on `bar` cites, with the byte offset of the
    residual line that misses it, or None. Only a contract on the case's own `residualControl`
    cites one: `@own`, a field over the tolerance it declared with certainty, which the bar is
    exactly (`ResidualJudgement.own`), and whose first solve in the step read is not below it
    (OpenFOAM's `residual < tolerance`). Of several such fields, one whose keyword is its own
    name first (the entry a reader finds under the field's name), then by name; a field of a
    region (its fvSolution is the region's) or one whose line was not kept is not cited."""
    from courant.verification.convergence import (
        control_entry,
        judge_residuals,
        last_residual_event,
    )
    from courant.verify.schema import Criterion, num
    from courant.watcher.parser import REGION_SEPARATOR

    entry = kinds.entry_for(code, bar)
    if bar != "own" or entry is None or entry.kind != kinds.CONTRACT:
        return None
    judged = judge_residuals(list(events), config, checks, exclude=tuple(zero_components),
                             set_aside=frozenset(residual_set_aside))
    if judged is None:
        return None
    step = last_residual_event(list(events), frozenset(residual_set_aside))
    if step is None:
        return None
    lines = (first_solve_at or {}).get(step.seq, {})
    first = getattr(step.payload, "first_initial_residuals", None) or {}
    found = []
    for name in judged.over:
        if name not in judged.own or REGION_SEPARATOR in name:
            continue
        written = control_entry(config, name)
        if written is None or lines.get(name) is None:
            continue
        residual = first.get(name)
        if residual is None or not residual >= written[2]:     # the line meets it: no citation
            continue
        found.append((written[1] != name, name, written))
    if not found:
        return None
    _, name, (loop, key, tolerance) = min(found)
    return Criterion(file=FV_SOLUTION, key=f"{loop}/residualControl/{key}",
                     value=str(num(tolerance)), log_offset=lines[name])


def build(decision, reading, *, events, config, checks: str, zero_components=(),
          residual_set_aside=frozenset(), first_solve_at=None) -> Annotations:
    """The annotations of one run from its decision (`policy.deciding`) and the gate's reading
    (`reading.check_reading`)."""
    from courant.verify.schema import num
    from courant.verify.verdict2 import (
        AbstainedItem,
        Advisory,
        ApartField,
        CoverageBlock,
        CoverageItem,
        ReadingBlock,
    )

    bars: dict[str, str | None] = {}
    for item in decision.decided:
        bars.setdefault(item.code, item.bar)
    reasons: dict[str, dict] = {}
    for code, bar in bars.items():
        extra: dict = {}
        if bar is not None:
            extra["bar"] = bar
        criterion = citation(code, bar, events=events, config=config, checks=checks,
                             zero_components=zero_components,
                             residual_set_aside=residual_set_aside,
                             first_solve_at=first_solve_at)
        if criterion is not None:
            extra["criterion"] = criterion
        if extra:
            reasons[code] = extra
    advisories = tuple(Advisory(code=a.code, bar=a.bar, severity=a.severity, value=num(a.value),
                                threshold=num(a.threshold), why=a.why)
                       for a in decision.advisories)
    coverage = CoverageBlock(
        fingerprint=fingerprint_doc(decision.fingerprint), zone=zone(reading, decision),
        envelope_kind=decision.envelope_kind, envelope_reason=decision.envelope_reason,
        membership_source=decision.membership_source,
        membership_unread=tuple(decision.membership_unread),
        decided=tuple(CoverageItem(code=i.code, bar=i.bar) for i in decision.decided),
        abstained=tuple(AbstainedItem(code=i.code, bar=i.bar, reason=i.reason or "")
                        for i in decision.abstained),
        not_assessed=decision.not_assessed,
        reading=ReadingBlock(complete=reading.complete, missing=reading.missing,
                             unplaced=reading.unplaced,
                             apart=tuple(ApartField(field=n, family=f)
                                         for n, f in reading.apart)),
        caps=tuple(CoverageItem(code=c.code, bar=c.bar) for c in caps)
        if (caps := getattr(decision, "caps", ())) else None)
    return Annotations(reasons=reasons, advisories=advisories, coverage=coverage)


def annotate(verdict, annotations: Annotations):
    """`verdict` (`courant.verdict/2`) with the annotations: each finding's and check's reason
    gains its code's fields, and the verdict its advisories and coverage."""
    def gains(r):
        extra = annotations.reasons.get(r.code) if r.kind in ("finding", "check") else None
        if not extra:
            return r
        return r.model_copy(update={"bar": extra.get("bar"), "criterion": extra.get("criterion")})

    reasons = tuple(gains(r) for r in verdict.reasons)
    block = annotations.coverage
    if block is not None and block.caps is not None and verdict.rule != "VER-5.19":
        # The caps are listed only on a verdict they capped: beside a reject on a law's or a
        # contract's evidence, or an insufficient under its own rule, they capped nothing.
        block = block.model_copy(update={"caps": None})
    return verdict.model_copy(update={"reasons": reasons, "advisories": annotations.advisories,
                                      "coverage": block})


# ---------------------------------------------------------------- plain words
def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _named(code: str, bar: str | None) -> str:
    return code + (f"@{bar}" if bar else "")


def _joined(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _rests_on(cov, verdict) -> str:
    """What decided, by kind, in words: never more than the decided list."""
    count: dict[str | None, int] = {}
    for item in cov.decided:
        k = kind_of(item.code, item.bar)
        count[k] = count.get(k, 0) + 1
    parts = []
    if count.get(kinds.LAW):
        parts.append(_n(count[kinds.LAW], "law of a sound run", "laws of a sound run"))
    if count.get(kinds.CONTRACT):
        parts.append(f"{count[kinds.CONTRACT]} of the run's own criteria")
    if count.get(kinds.PRACTICE):
        parts.append(_n(count[kinds.PRACTICE], "rule of practice", "rules of practice"))
    other = count.get(None, 0) + count.get(kinds.READER_LIMITATION, 0)
    if other:
        parts.append(_n(other, "other check", "other checks"))
    if getattr(verdict, "basis", None) == "validity+conformance":
        parts.append("the specification")
    return _joined(parts) if parts else "no check that ran"


def _case(fp: dict) -> str:
    if fp.get("source") != "case":
        return "Case: read from a stored view with no case directory, so not fingerprinted."
    facts = [str(fp.get("application")), f"time marching {fp.get('time_marching')}",
             f"mesh {fp.get('mesh')}", f"phases {fp.get('phases')}",
             f"regions {fp.get('regions')}"]
    return f"Case: {', '.join(facts)} ({fp.get('fork')})."


def envelope_abstentions(cov) -> tuple[list, list]:
    """(the abstentions the envelope made: rules of practice whose reason is the envelope's own,
    `envelope_reason`; every other abstention: a law's or a contract's condition, VER-13a's
    steady solve, VER-5b's regime)."""
    out = [i for i in cov.abstained if cov.envelope_reason is not None
           and i.reason == cov.envelope_reason and kind_of(i.code, i.bar) == kinds.PRACTICE]
    return out, [i for i in cov.abstained if i not in out]


def _unread(cov) -> str:
    """"; matched on the facts read; not read: ..." for a kind matched on wildcards (M2)."""
    if not cov.membership_unread:
        return ""
    return f", matched on the facts read; not read: {', '.join(cov.membership_unread)}"


def _source(cov) -> str:
    """"; asked of the specification's pinned membership facts" where a binding specification
    pinned them (APL-11), so a kind the run's own facts would not give is explained."""
    return ("; asked of the specification's pinned membership facts"
            if cov.membership_source == "specification" else "")


def headline(verdict) -> str | None:
    """One sentence: what the verdict rests on (D5), or None for a verdict with no coverage."""
    cov = getattr(verdict, "coverage", None)
    if cov is None:
        return None
    missing = "; ".join(cov.reading.missing) or "what was not read is not named"
    accepted = verdict.verdict in ("accept", "TRUSTWORTHY")
    by_envelope, others = envelope_abstentions(cov)
    if cov.zone == ZONE_UNREAD:
        if accepted:
            return f"Accepted, though Courant did not read this run whole ({missing})."
        if verdict.verdict == "reject":
            return ("Rejected on the evidence above; Courant's own reading of this run was also "
                    f"incomplete ({missing}).")
        return f"Not accepted: Courant did not read this run whole ({missing})."
    if verdict.rule == "VER-5.19":
        # D5: the findings that capped it, as the verdict's own insufficient reason names them.
        from courant.verify.sentences import INSUFFICIENT

        code = INSUFFICIENT["practice_unmeasured"].code
        found = next((r.value for r in verdict.reasons if r.code == code), None)
        return (f"Not accepted (VER-5.19): no law or contract that decided rejects it "
                f"({_n(len(cov.decided), 'check', 'checks')} decided, in zone {cov.zone}); "
                f"rules of practice not measured on this kind of case found: "
                f"{found or 'not named'}; see advisories.")
    if not accepted:
        word = "Rejected" if verdict.verdict == "reject" else "Not accepted"
        where = f"in zone {cov.zone}" if cov.zone is not None else cov.not_assessed
        return (f"{word} ({verdict.rule}): {_n(len(cov.decided), 'check', 'checks')} decided "
                f"and {len(cov.abstained)} abstained, {where}.")
    rests = _rests_on(cov, verdict)
    apart = ""
    if others:
        apart = (" Also not applied: " + "; ".join(f"{_named(i.code, i.bar)} ({i.reason})"
                                                    for i in others) + ".")
    if cov.zone is None:
        return f"Accepted on {rests}, every check that ran deciding; {cov.not_assessed}.{apart}"
    if cov.zone == ZONE_MEASURED:
        return (f"Accepted on {rests}: every check that applies, on a kind of case Courant's "
                f"error rates were measured on ({cov.envelope_kind}{_unread(cov)}"
                f"{_source(cov)}).{apart}")
    if by_envelope:
        why = (cov.envelope_reason or "").removeprefix("outside the measured envelope: ")
        return (f"Accepted on {rests}; {_n(len(by_envelope), 'rule', 'rules')} of practice "
                f"{'was' if len(by_envelope) == 1 else 'were'} not applied because this kind "
                f"of case ({why}{_source(cov)}) is not one Courant's error rates were measured "
                f"on; see advisories.{apart}")
    said = f" ({_source(cov)[2:]})" if _source(cov) else ""
    return (f"Accepted on {rests}; this kind of case{said} is not one Courant's error "
            f"rates were measured on.{apart}")


def lines(verdict) -> list[str]:
    """What every renderer says of a verdict's coverage: the headline, then the zone, the case,
    what decided, what abstained and why, the advisories and what the reading did not place.
    Empty for a verdict with no coverage (a default verdict, or version 1)."""
    cov = getattr(verdict, "coverage", None)
    if cov is None:
        return []
    zone_words = {
        None: f"Zone: none, {cov.not_assessed}.",
        ZONE_MEASURED: (f"Zone 1: a kind of case Courant's error rates were measured on "
                        f"({cov.envelope_kind}{_unread(cov)}{_source(cov)})."),
        ZONE_UNMEASURED: ("Zone 2: Courant read the run whole; its kind of case"
                          + (f" ({_source(cov)[2:]})" if _source(cov) else "")
                          + " is not one the error rates were measured on."),
        ZONE_UNREAD: "Zone 3: Courant did not read the run whole."}
    out = [str(headline(verdict)), zone_words[cov.zone], _case(cov.fingerprint)]
    if cov.decided:
        out.append("Decided: " + ", ".join(_named(i.code, i.bar) for i in cov.decided) + ".")
    out += [f"Abstained: {_named(i.code, i.bar)}: {i.reason}." for i in cov.abstained]
    for a in verdict.advisories or ():
        found = f"value {a.value or '—'}, threshold {a.threshold or '—'}"
        out.append(f"Advisory: {_named(a.code, a.bar)} ({a.severity}), {found}: {a.why}.")
    if cov.reading.unplaced:
        out.append("Residuals the solver's tables do not place: "
                   + ", ".join(cov.reading.unplaced) + ".")
    if cov.reading.apart:
        out.append("Residuals set apart, not the flow's: "
                   + ", ".join(f"{a.field} ({a.family})" for a in cov.reading.apart) + ".")
    return out


__all__ = ["FV_SOLUTION", "ZONE_MEASURED", "ZONE_UNMEASURED", "ZONE_UNREAD", "Annotations",
           "annotate", "build", "citation", "envelope_abstentions", "fingerprint_doc", "headline",
           "kind_of", "lines", "zone"]
