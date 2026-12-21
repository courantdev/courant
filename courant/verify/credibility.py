"""A credibility-shaped report section (TRD REP-9; research/notes/cfd-verification-landscape-
2026-12-17.md §3.6).

Under `report.credibility` (`--checks next`) a version 2 verdict carries `credibility`: each item
of NASA-STD-7009B, ASME V&V 20 and V&V 40, EASA CM-S-014 (draft) Appendix B.4 and Sandia PCMM
that `CROSSWALK` lists, against this run's evidence, and a placard when the case lies outside
the measured envelope.

One table, `CROSSWALK`. Each row names Courant's evidence for the item: check codes from the
registry (`courant.verify.kinds`, as patterns), the applicability zone (`ZONE`) or a locked
specification (`SPEC`), or none. The row's status is read from the verdict document alone:

- `measured` when a check it names is among the checks that decided (`coverage.decided`,
  `policy.deciding`'s one list); for `ZONE`, when the run was given a zone (`coverage.zone`);
  for `SPEC`, when the basis is `validity+conformance` (`verdict2.basis_of`), the specification
  is not impossible in itself (`policy.spec_invalid`, SPEC-9) and at least one of its items was
  compared (`conformance.checked`). A check that is a finding only (`mesh.*`, the set-up rules)
  enters `coverage.decided` only when it fires, so a row of them (`Item.reads`) is also measured
  when the input they judge was read (`READS`: the verdict's own `not_assessed` says when it was
  not), clean or not: a clean mesh and a faulted one give the same status. In zone 2 or on a
  tier 2 or 3 pair their rules of practice do not decide, so there only the row's laws count
  for a clean read (`applicability.applies`). `evidence` lists what measured it, each check as
  `code@bar`, the input read as `READS` words it.
- `not measured` otherwise. Its note says why: the specification's state, the input not read,
  or the reason no zone was given (`coverage.not_assessed`).

Every abstention of a row's checks is named in its note, with its reason, measured or not.

Every note ends with the row's `limit`: what Courant does not measure of the item. A row says
measured or not measured, never more: the mapping is Courant's reading of each standard's items,
not its authors', and it grants no level, grade or standing under any of them.

The placard reads the zone (APL-7) and nothing else: zone 2, the envelope's own reason
(`coverage.envelope_reason`); zone 3, what the reading did not read (`coverage.reading.missing`);
none in zone 1 or where no zone was given. No new judgement, and no verdict moves.

Deterministic: no clock, no network, no model (INV-1).
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass

from courant.verify import coverage, sentences

STATUS_MEASURED, STATUS_NOT_MEASURED = "measured", "not measured"
#: Evidence ids that are not check codes: the applicability zone, a locked specification.
ZONE, SPEC = "zone", "spec"

HEADING = "Credibility mapping"
TABLE_LABEL = "Standards' items against Courant's evidence on this run"
MAPPING = ("Each row is Courant's reading of an item of NASA-STD-7009B, ASME V&V 20 or V&V 40, "
           "EASA CM-S-014 (draft) Appendix B.4 or Sandia PCMM, not the reading of the "
           "standard's authors. It says whether Courant measured the item on this run, and with "
           "which checks. It moves no verdict.")
PLACARD_ZONE2 = ("Outside the measured envelope{why}. This kind of case is not one Courant's "
                 "error rates were measured on.")
PLACARD_ZONE3 = "Outside what Courant measured: it did not read this run whole ({missing})."
_ENVELOPE = "outside the measured envelope: "


@dataclass(frozen=True)
class Item:
    """A standard's item: its standard, its name (with the clause where the standard numbers
    it), Courant's evidence ids for it, and what Courant does not measure of it."""

    standard: str
    item: str
    evidence: tuple[str, ...]
    limit: str
    #: The input the row's finding-only checks judge (a key of `READS`), or None.
    reads: str | None = None


_7009 = "NASA-STD-7009B"
_VV20 = "ASME V&V 20"
_VV40 = "ASME V&V 40"
_EASA = "EASA CM-S-014 (draft) B.4"
_PCMM = "Sandia PCMM"

_RUN_ERRORS = ("run.crash", "run.divergence", "crash.*", "completion.crash",
               "stability.divergence", "residual.nan")
_ITERATIVE = ("convergence.residual", "residual.*")
_CONSERVATION = ("conservation.*", "field.mass_imbalance")
_SOLVER = (*_ITERATIVE, "solver.loose_tolerance", *_CONSERVATION, "bounds.*", "bounding.*",
           "field.bounded.*")
_USE = (SPEC, "bc.overconstrained", "scheme.*", "physics.*", "regime.reynolds",
        "crash.missing_dict", "initial_field.bound", "cfl.*", "flow.reversed_outflow")
_MESH = ("mesh.*", "crash.negative_volume")

#: The inputs a row's finding-only checks judge: how the evidence names each when read, the
#: `not_assessed` sentences that say it was not read (`pipeline._verify`), and the row's laws,
#: which decide in every zone (`kinds`: law), unlike its rules of practice.
READS = {
    "mesh": ("the mesh's quality metrics read", (sentences.NO_MESH,), (sentences.MESH_PARTIAL,),
             ("mesh.negative_volume", "crash.negative_volume")),
    "config": ("the case configuration read", (sentences.NO_CONFIG,), (),
               ("bc.overconstrained", "crash.missing_dict")),
}
_PARTIAL = "the mesh read for the cell aspect ratio only"

_ONE_MESH = "This needs a mesh family; Courant judges one run on one mesh."
_CODE = "Courant does not verify the solver's code; it judges one run of it."

#: The crosswalk (REP-9): 25 items over the five standards, in their order.
CROSSWALK: tuple[Item, ...] = (
    Item(_7009, "[M&S 26] Limits of use: where the case lies against the measured envelope",
         (ZONE,), "The placard names the limit the applicability zone gives, not by how much "
                  "the case lies outside it."),
    Item(_7009, "[M&S 27, M&S 32] Errors and warnings of the run", _RUN_ERRORS,
         "Courant reads the solver log for a crash, a divergence and a NaN residual; it does not "
         "list every warning the solver printed."),
    Item(_7009, "[M&S 33] Uncertainty of the results", (),
         "Courant states no numerical uncertainty: it quantifies neither discretisation error "
         "nor iterative error."),
    Item(_VV20, "Numerical uncertainty: iterative error", (),
         "Courant holds residuals to a bar; it gives no iterative-error estimate."),
    Item(_VV20, "Numerical uncertainty: discretisation error", (), _ONE_MESH),
    Item(_VV20, "Input uncertainty", (),
         "Courant does not propagate the uncertainty of the run's inputs."),
    Item(_VV20, "Validation comparison against data (E = S - D)", (),
         "Courant computes no comparison error against reference data."),
    Item(_VV40, "Code verification", (), _CODE),
    Item(_VV40, "Discretisation error", (), _ONE_MESH),
    Item(_VV40, "Numerical solver error", _SOLVER,
         "Courant holds this run's residuals, conservation and bounds to bars; it estimates no "
         "error."),
    Item(_VV40, "Use error", _USE,
         "Set-up checks on the case and, with a locked specification, the case against the "
         "task; an input the readers do not read is not checked.", "config"),
    Item(_EASA, "Iterative convergence", _ITERATIVE,
         "Courant holds residuals to a bar; monitored quantities are reported beside the "
         "verdict, not in it."),
    Item(_EASA, "First cell height (y+)", ("nearwall.yplus",),
         "Courant judges y+ only where a reader gives it one (VER-7c)."),
    Item(_EASA, "Boundary-layer cells", (),
         "Courant does not count the cells across a boundary layer."),
    Item(_EASA, "Grid convergence", (), _ONE_MESH),
    Item(_EASA, "Mesh quality", _MESH,
         "Courant judges non-orthogonality, skewness, aspect ratio and negative cell volumes "
         "where it reads them.", "mesh"),
    Item(_EASA, "Conservation", _CONSERVATION,
         "Courant judges the continuity error and, where the run wrote what they need, the "
         "boundary mass flux and the energy balance."),
    Item(_EASA, "Time-step convergence", (),
         "This needs runs at two or more time steps; Courant judges one run."),
    Item(_EASA, "Code-to-code comparison", (), "Courant runs no second code."),
    Item(_PCMM, "Representation and geometric fidelity", (),
         "Courant does not judge the geometry against the article it models."),
    Item(_PCMM, "Physics and material model fidelity", (),
         "Courant judges no model form against data."),
    Item(_PCMM, "Code verification", (), _CODE),
    Item(_PCMM, "Solution verification", ("*",),
         "Courant checks this run's inputs and outputs and holds its numerics to bars; it "
         "quantifies no numerical error, and this mapping gives no PCMM level."),
    Item(_PCMM, "Model validation", (), "Courant compares no result with experiment."),
    Item(_PCMM, "Uncertainty quantification", (), "Courant quantifies no uncertainty."),
)


def named(code: str, bar: str | None) -> str:
    """A check as the coverage names it: `code`, or `code@bar` (`coverage.lines`)."""
    return coverage._named(code, bar)


def _matches(code: str, patterns: tuple[str, ...]) -> bool:
    return any(p not in (ZONE, SPEC) and fnmatch.fnmatchcase(code, p) for p in patterns)


def placard(cov) -> str | None:
    """The placard of a coverage block: zone 2 or 3 only (APL-7's zone, never recomputed)."""
    if cov.zone == coverage.ZONE_UNMEASURED:
        reason = cov.envelope_reason
        why = f": {reason.removeprefix(_ENVELOPE)}" if reason else ""
        return PLACARD_ZONE2.format(why=why)
    if cov.zone == coverage.ZONE_UNREAD:
        missing = "; ".join(cov.reading.missing) or "what was not read is not named"
        return PLACARD_ZONE3.format(missing=missing)
    return None


def spec_compared(verdict) -> tuple[bool, str]:
    """Whether a locked specification was compared with the run, and if not, why: the basis is
    `validity+conformance` (`verdict2.basis_of`), the specification is not impossible in itself
    (`policy.spec_invalid`, SPEC-9, whose items are then not compared) and it compared at least
    one item (`conformance.checked`)."""
    from courant.verify import policy

    conf = getattr(verdict, "conformance", None)
    if conf is None:
        return False, "No specification was given."
    if verdict.basis != "validity+conformance":
        return False, "The specification was not locked before the run, so it does not count."
    if policy.spec_invalid(conf):
        return False, "The specification is impossible in itself, so nothing was compared with it."
    if not conf.checked:
        return False, "No item of the specification could be compared with the run."
    return True, ""


def _practice_off(verdict) -> bool:
    """Whether rules of practice decide nothing on this run: zone 2, or a pair outside the
    measured set (`run.tier` 2 or 3), as `applicability.applies` holds them."""
    return verdict.coverage.zone == coverage.ZONE_UNMEASURED or \
        getattr(verdict.run, "tier", None) in (2, 3)


def read(item: Item, verdict) -> tuple[str | None, str]:
    """The evidence a clean read gives `item`'s finding-only checks (`READS`), or None and why
    not. Read from the verdict's own `not_assessed`, the sentences `pipeline._verify` writes when
    the input was not read."""
    if item.reads is None:
        return None, ""
    words, unread, partial, laws = READS[item.reads]
    said = set(verdict.not_assessed)
    gone = [s for s in unread if s in said]
    if gone:
        return None, " ".join(gone)
    off = _practice_off(verdict)
    if any(s in said for s in partial):          # the aspect ratio alone: a rule of practice
        if off:
            return None, ("Only the cell aspect ratio was read, a rule of practice, which does "
                          "not decide here.")
        return _PARTIAL, ""
    if off:
        return f"{words} for its laws {' and '.join(laws)} alone", ""
    return words, ""


def row(item: Item, verdict):
    """`item` against `verdict`'s own coverage, basis, conformance and `not_assessed`
    (`CredibilityRow`)."""
    from courant.verify.verdict2 import CredibilityRow

    cov = verdict.coverage
    evidence: list[str] = []
    said: list[str] = []
    if ZONE in item.evidence and cov.zone is not None:
        evidence.append(f"applicability zone {cov.zone}")
    if SPEC in item.evidence:
        ok, why = spec_compared(verdict)
        if ok:
            evidence.append("the locked specification")
        else:
            said.append(why)
    found, unread = read(item, verdict)
    if found is not None:
        evidence.append(found)
    for i in cov.decided:
        name = named(i.code, i.bar)
        if _matches(i.code, item.evidence) and name not in evidence:
            evidence.append(name)
    said += [f"{named(i.code, i.bar)} abstained: {i.reason}." for i in cov.abstained
             if _matches(i.code, item.evidence)]
    if not evidence:
        if unread:
            said.append(unread)
        if ZONE in item.evidence:
            said.append(f"No zone: {cov.not_assessed or 'applicability was not assessed'}.")
        elif [p for p in item.evidence if p != SPEC] and not said:
            said.append("No check it names decided on this run.")
    return CredibilityRow(standard=item.standard, item=item.item,
                          status=STATUS_MEASURED if evidence else STATUS_NOT_MEASURED,
                          evidence=tuple(evidence), note=" ".join([*said, item.limit]))


def block(verdict):
    """The credibility section of a version 2 verdict (`CredibilityBlock`), or None for one with
    no coverage (the section reads nothing else)."""
    from courant.verify.verdict2 import CredibilityBlock

    cov = getattr(verdict, "coverage", None)
    if cov is None:
        return None
    return CredibilityBlock(placard=placard(cov),
                            rows=tuple(row(item, verdict) for item in CROSSWALK))


def attach(verdict):
    """`verdict` with its credibility section (`block`), or unchanged where it has none."""
    found = block(verdict)
    return verdict if found is None else verdict.model_copy(update={"credibility": found})


def count(cred) -> str:
    """The section's first sentence: how many of the items Courant measured on this run."""
    measured = sum(1 for r in cred.rows if r.status == STATUS_MEASURED)
    return f"{HEADING}: {measured} of {len(cred.rows)} items measured by Courant on this run."


def row_line(r) -> str:
    """One row in words, for the text and Markdown renderers."""
    by = f" ({', '.join(r.evidence)})" if r.evidence else ""
    return f"{r.standard}, {r.item}: {r.status}{by}. {r.note}"


def lines(verdict) -> list[str]:
    """What every renderer says of the section: the count, the placard, the mapping sentence,
    then one line per row. Empty for a verdict with none."""
    cred = getattr(verdict, "credibility", None)
    if cred is None:
        return []
    out = [count(cred)]
    if cred.placard:
        out.append(cred.placard)
    out.append(MAPPING)
    return out + [row_line(r) for r in cred.rows]


__all__ = [
    "CROSSWALK",
    "HEADING",
    "MAPPING",
    "PLACARD_ZONE2",
    "PLACARD_ZONE3",
    "READS",
    "SPEC",
    "STATUS_MEASURED",
    "STATUS_NOT_MEASURED",
    "TABLE_LABEL",
    "ZONE",
    "Item",
    "attach",
    "block",
    "count",
    "lines",
    "named",
    "placard",
    "read",
    "row",
    "row_line",
    "spec_compared",
]
