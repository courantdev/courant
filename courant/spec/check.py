"""Deck-versus-spec conformance, and a specification drafted from a case (PRD 2.0 P2-SPEC-2).

Conformance answers one question deterministically: is this case the problem that was asked?
RRD RM-18 measured why it matters: on 20 real runs with the right physics and the wrong
input, the reference-free verdict caught 8 (every one a numerical consequence of the fault);
against the task specification, 20 of 20, with 0 of 7 false nonconformances on the untouched
tutorials.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING, cast

from courant.case import wordre
from courant.spec import baseline, deck
from courant.spec.model import SPEC_SCHEMA, Spec, SpecItem

if TYPE_CHECKING:
    from courant.forks import Pair


# ---------------------------------------------------------------- comparison
def _fmt(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)):
        return "(" + " ".join(_num(x) for x in v) + ")"
    return _num(v)


def _num(x: float) -> str:
    x = float(x)
    return str(int(x)) if x.is_integer() and abs(x) < 1e15 else repr(x)


def _close(spec: float, found: float, rel: float, abs_tol: float | None) -> bool:
    tol = max(abs_tol or 0.0, rel * abs(spec))
    if tol == 0.0:
        return found == spec
    return abs(found - spec) <= tol


def bounded_quantity(item: SpecItem, found) -> float | None:
    """SPEC-12: the one number a bound is compared with. A scalar is itself; a vector, its
    magnitude; a blockMeshDict's hex cell counts, the total number of cells. None for text."""
    if found is None or isinstance(found, str):
        return None
    if item.blocks == "cells":
        if isinstance(found, (int, float)):             # the solved mesh's count (SPEC-13)
            return float(found)
        counts = [float(x) for x in found]
        if len(counts) % 3:
            return None
        return float(sum(counts[i] * counts[i + 1] * counts[i + 2]
                         for i in range(0, len(counts), 3)))
    if isinstance(found, (list, tuple)):
        return math.sqrt(sum(float(x) ** 2 for x in found))
    return float(found)


def within(item: SpecItem, found) -> bool | None:
    """SPEC-12: whether the found quantity lies inside the item's bound (inclusive)."""
    q = bounded_quantity(item, found)
    if q is None:
        return None
    return (item.min is None or q >= item.min) and (item.max is None or q <= item.max)


def _bound(item: SpecItem) -> str:
    if item.min is not None and item.max is not None:
        return f"in [{_num(item.min)}, {_num(item.max)}]"
    # bounded: a min or a max, so without a min there is a max
    return f"≥ {_num(item.min)}" if item.min is not None else f"≤ {_num(cast(float, item.max))}"


def conforms(item: SpecItem, found, *, rel: float, angle_deg: float) -> bool | None:
    """Whether `found` meets the item. None when there is nothing to compare."""
    if item.bounded:
        return within(item, found)
    want = item.sha256 if item.sha256 is not None else item.value
    if want is None or found is None:
        return None
    if item.exact:
        if isinstance(want, str) or isinstance(found, str):
            return str(want).lower() == str(found).lower()
        return [float(x) for x in want] == [float(x) for x in found]
    if isinstance(want, str) or isinstance(found, str):
        return str(want) == str(found)
    want_l = list(want) if isinstance(want, (list, tuple)) else None
    found_l = list(found) if isinstance(found, (list, tuple)) else None
    if want_l is None and found_l is None:          # both scalars: neither str nor a sequence
        return _close(float(cast(float, want)), float(cast(float, found)), rel, item.abs_tol)
    if want_l is None or found_l is None or len(want_l) != len(found_l):
        return False
    if len(want_l) == 3:                                # a vector: magnitude, then direction
        ns = math.sqrt(sum(x * x for x in want_l))
        nf = math.sqrt(sum(x * x for x in found_l))
        if not _close(ns, nf, rel, item.abs_tol):
            return False
        if ns == 0.0 or nf == 0.0:
            return ns == nf or nf <= (item.abs_tol or 0.0)
        cos = sum(a * b for a, b in zip(want_l, found_l)) / (ns * nf)
        return math.degrees(math.acos(max(-1.0, min(1.0, cos)))) <= angle_deg
    return all(_close(float(a), float(b), rel, item.abs_tol) for a, b in zip(want_l, found_l))


def _dims_match(item: SpecItem, found_dims) -> bool | None:
    if item.dimensions is None or found_dims is None:
        return None

    def pad(d):
        d = [float(x) for x in d]
        return d + [0.0] * (7 - len(d))

    return pad(item.dimensions) == pad(found_dims)


def _specified(item: SpecItem) -> str | None:
    if item.bounded:
        return _bound(item)
    return _fmt(item.sha256 if item.sha256 is not None else item.value)


def _tolerance(item: SpecItem, rel: float, angle_deg: float) -> str:
    if item.bounded:
        return "bound"
    if item.exact:
        return "exact"
    if isinstance(item.value, str):
        return "exact"
    parts = [f"{100 * rel:g}%"]
    if item.abs_tol:
        parts.append(f"or {_num(item.abs_tol)}")
    if isinstance(item.value, (list, tuple)) and len(item.value) == 3:
        parts.append(f"{angle_deg:g}°")
    return ", ".join(parts)


# ---------------------------------------------------------------- the check
@wordre.bounded                                     # the case's keyword patterns (SPEC-2)
def check_conformance(spec: Spec | dict, case_dir: str | Path | None, *, spec_sha256: str,
                      locked_sha256: str | None = None, checks: str = "default",
                      run=None, kind=None, pair: Pair | None = None, yplus=None):
    """The conformance block for one case. Never raises on a case it cannot read.

    `yplus` (TRD FLD-8, `nearwall.yplus.treatment`, behind --checks next): the run's y+ per wall
    patch as the verdict read it (`courant.verification.yplus.Reading`), handed by the pipeline
    under its switch, else None. With it, an item on a patch whose `key` is `yPlus` is a y+
    target, judged on the computed y+ (a bound: every face inside it, SPEC-12; a value: the
    patch's mean at the item's tolerance), and an item naming a patch's `nut` type adds that
    treatment's band as an item of its own (`_yplus_band_items`).

    `checks` is `--checks` (GATE-13). Under `next` each value is also checked against what ran
    (`conformance.as_run`, TRD SPEC-13, `courant.spec.as_run`): `run` is the solver's log
    (`as_run.Run`), when there is one, and the case's own mesh files are read for the mesh
    items. Under the default the deck alone decides, as in v0.5.0. Under `next` too, each file is
    read as the solver reads it, as the case reader reads it (`spec.directives`, TRD VER-3b:
    `deck.read`'s `macros`), and as the solver finds and parses it (`spec.read_as_solver`,
    VPA-SPEC-1/3/4/6: `deck.read`'s `solver`), a word value whole and the end time's controlDict
    with its includes (`spec.read_whole`, deck-oracle DO-3, DO-4); a turbulence model is compared
    only in the block the regime that ran selects (`spec.turbulence_block`, VPA-DRAFT-1).

    `kind` (`fingerprint_items.Kind`): the run's fingerprint as the verdict already read it (the
    pipeline's one reading, TRD APL-11); without it the fingerprint items read the case here.

    `pair` (TRD APL-8): the (fork, version) pair the run was read as (the verdict's), which the
    as-run reader's and the baseline's solver lookups take; None when unread. Every caller in the
    package names it."""
    from courant.spec import qoi as qoi_
    from courant.spec.impossible import impossibilities
    from courant.verify.checks import (
        BANNER_DEPTH,
        SPEC_BASELINE,
        SPEC_FINGERPRINT,
        SPEC_QOI,
        SPEC_READ_AS_SOLVER,
        SPEC_READ_WHOLE,
        SPEC_TURBULENCE_BLOCK,
        STOP_REASON,
        TEXT_VERSION_READ,
        enabled,
    )
    from courant.verify.schema import ConformanceBlock, ConformanceItem

    macros = enabled("spec.directives", checks)
    version_read = enabled(TEXT_VERSION_READ, checks)             # ADP-12, behind next
    by_fingerprint = enabled(SPEC_FINGERPRINT, checks)          # APL-11, behind next
    by_baseline = enabled(SPEC_BASELINE, checks)                # APL-13, behind next
    solver = enabled(SPEC_READ_AS_SOLVER, checks)
    whole = enabled(SPEC_READ_WHOLE, checks)
    compressed = enabled("case.zero_compressed", checks)        # VER-3f, behind next
    as_run = None
    if enabled("conformance.as_run", checks) and case_dir is not None:
        from courant.spec.as_run import AsRun

        as_run = AsRun(case_dir, run, macros=macros, solver=solver, whole=whole,
                       by_solver=enabled("case.regions.whole", checks),     # VER-3e
                       turbulence_block=enabled(SPEC_TURBULENCE_BLOCK, checks),
                       compressed=compressed, pair=pair,
                       stop_reason=enabled(STOP_REASON, checks))           # VER-40
    if isinstance(spec, dict):
        spec = Spec.model_validate(spec)
    invalid = impossibilities(spec)
    if invalid:
        # VER-5.11: no case can conform to an impossible specification, so the case is not
        # compared to it (and not read for it).
        not_compared = tuple(ConformanceItem(
            name=item.name, file=item.file, location=item.location,
            specified=_specified(item), found=None, conforms=None,
            tolerance=_tolerance(item, spec.rel_tol, spec.angle_tol_deg),
            modelling_choice=item.modelling_choice,
            note="not compared: the specification is impossible in itself")
            for item in spec.items) + tuple(
            qoi_.not_compared(q, "not compared: the specification is impossible in itself")
            for q in spec.qoi)
        return ConformanceBlock(
            spec_schema=SPEC_SCHEMA, spec_sha256=spec_sha256, locked_sha256=locked_sha256,
            task=spec.task, items=not_compared, checked=0, nonconformant=0,
            unreadable=len(not_compared),
            invalid=invalid)
    items: list[ConformanceItem] = []
    run_kind = kind                     # the run's fingerprint, read once, when an item asks it
    run_app: str | None = None          # the run's application, read once, for the baseline
    for item in spec.items:
        if item.fingerprint is not None:
            # TRD APL-11 (`spec.fingerprint`, --checks next): the run's fingerprint against the
            # reference's, exactly; an unknown fact is not checked (VER-5.9). Under the default
            # it is not checked at all, never passed.
            from courant.spec import fingerprint_items as fpi

            if not by_fingerprint:
                ok, shown, file, note = None, None, item.file, fpi.not_checked_note()
            else:
                if run_kind is None and case_dir is not None:
                    # the run's log; with none given (`courant spec check`), the case's own,
                    # chosen as `courant verify` chooses it, as the drafter read the reference
                    log_text = run.log_text if run is not None else fpi.case_log(case_dir)
                    # the fork from the banner where the verdict reads it (P-FINGERPRINT-FORK-DEPTH)
                    run_kind = fpi.read(case_dir, log_text or None,
                                        deep=enabled(BANNER_DEPTH, checks))
                ok, shown, file, note = fpi.compare(item, run_kind, case_dir)
            items.append(ConformanceItem(
                name=item.name, file=file, location=item.location, specified=item.value,
                found=shown, conforms=ok, tolerance="exact",
                modelling_choice=item.modelling_choice, note=note))
            continue
        rel = item.rel_tol if item.rel_tol is not None else spec.rel_tol
        angle = item.angle_tol_deg if item.angle_tol_deg is not None else spec.angle_tol_deg
        if by_baseline and case_dir is not None and baseline.is_baseline(item):
            # TRD APL-13 (`spec.baseline`, --checks next): the run's numerics no looser than its
            # reference's, each read as the solver resolves it for its field. Under the default
            # every item, a `numerics` one too, is read as before (review M5).
            if run_app is None:
                run_app = baseline.application(case_dir, macros) or ""
            read = baseline.resolve(case_dir, item, macros=macros, solver=solver, whole=whole,
                                    app=run_app or None, pair=pair, version_read=version_read)
            ok, shown, note, basis = baseline.compare(item, read)
            items.append(ConformanceItem(
                name=item.name, file=read.file, location=item.location,
                specified=_specified(item), found=shown, conforms=ok,
                tolerance=_tolerance(item, rel, angle),
                modelling_choice=item.modelling_choice, note=note, basis=basis))
            continue
        if yplus is not None and item.patch is not None and item.key == YPLUS_KEY:
            items.append(_yplus_target(item, yplus, rel=rel, angle=angle))
            continue
        if case_dir is None:
            found = deck.Found(None, item.file, "only a log was given; the case directory is needed")
        else:
            found = deck.read(case_dir, item, macros=macros, solver=solver, whole=whole,
                              regions=as_run is not None and as_run.regions,
                              compressed=compressed)
            if as_run is not None:
                found = as_run.read(item, found, rel=rel)
        ok = conforms(item, found.value, rel=rel, angle_deg=angle)
        if ok is None and found.missing:                 # absent from a file read in full (VER-15)
            ok = False
        note = found.note
        shown = found.value
        basis = found.basis
        if item.bounded and found.faces is not None:
            # SPEC-12 on a per-face list: every face must lie inside the bound, never the mode.
            qs = [bounded_quantity(item, f) for f in found.faces]
            if any(q is None for q in qs):
                ok, note = None, "a per-face list whose values a bound cannot be applied to"
            else:
                lo, hi = min(cast(list[float], qs)), max(cast(list[float], qs))   # no None
                ok = all(within(item, f) for f in found.faces)
                shown = lo if lo == hi else f"{_num(lo)} to {_num(hi)}"
                basis = f"every one of {len(qs)} face values ({_num(lo)} to {_num(hi)})"
                if not ok:
                    note = f"face values {_num(lo)} to {_num(hi)} in the case, {_bound(item)} specified"
        elif item.bounded and found.value is not None:
            q = bounded_quantity(item, found.value)
            shown = q if q is not None else found.value
            if ok is None:
                note = "a bound applies to a number; the case holds text"
            elif ok is False:
                note = f"{_fmt(q)} in the case, {_bound(item)} specified"
        dims_ok = _dims_match(item, found.dimensions)
        if ok is not None and dims_ok is False:
            ok = False
            note = (f"dimensions {_fmt(found.dimensions)} in the case, "
                    f"{_fmt(item.dimensions)} specified")
        items.append(ConformanceItem(
            name=item.name, file=found.file, location=item.location,
            specified=_specified(item),
            found=_fmt(shown), conforms=ok, tolerance=_tolerance(item, rel, angle),
            modelling_choice=item.modelling_choice, note=note, basis=basis))
    # TRD SPEC-14 (`spec.qoi`, --checks next): each quantity of interest read from what the run
    # wrote and compared with its declared reference (`courant.spec.qoi`); binding, so able to
    # reject, only on the basis validity+conformance (`verdict2.basis_of`'s rule). Under the
    # default each is listed and not compared, never passed.
    if spec.qoi:
        if enabled(SPEC_QOI, checks):
            binding = bool(locked_sha256) and locked_sha256 == spec_sha256
            monitors = qoi_.Monitors(Path(case_dir), checks) if case_dir is not None else None
            end = qoi_.last_step(run)                 # ties what is read to this run
            items.extend(qoi_.compare(q, case_dir, binding=binding, monitors=monitors,
                                      checks=checks, run_end=end) for q in spec.qoi)
        else:
            items.extend(qoi_.not_compared(q, "not compared: quantities of interest are "
                                              "compared under --checks next (spec.qoi)")
                         for q in spec.qoi)
    if yplus is not None:
        items.extend(_yplus_band_items(spec, yplus))
    return ConformanceBlock(
        spec_schema=SPEC_SCHEMA, spec_sha256=spec_sha256, locked_sha256=locked_sha256,
        task=spec.task, items=tuple(items),
        checked=sum(1 for i in items if i.conforms is not None),
        nonconformant=sum(1 for i in items if i.conforms is False),
        unreadable=sum(1 for i in items if i.conforms is None))


# ---------------------------------------------------------------- y+ (TRD FLD-8)
#: A patch item's key that names the run's y+ on the patch (the yPlus function object's field).
YPLUS_KEY = "yPlus"


def _yplus_target(item: SpecItem, reading, *, rel: float, angle: float):
    """A specification's y+ target on one wall patch, against the y+ the verdict computed."""
    from courant.verification import yplus as yp
    from courant.verify.schema import ConformanceItem

    q = yp.by_patch(reading).get(cast(str, item.patch))
    shown = ", ".join(reading.files) or item.file
    common = {"name": item.name, "file": shown, "location": item.location,
              "specified": _specified(item), "tolerance": _tolerance(item, rel, angle),
              "modelling_choice": item.modelling_choice}
    if q is None:
        return ConformanceItem(**common, found=None, conforms=None,
                               note=f"y+ was not computed on patch {item.patch}")
    lo, hi = float(q.values.min()), float(q.values.max())
    basis = f"every one of {len(q.values)} wall faces ({_num(lo)} to {_num(hi)})"
    if item.bounded:
        ok = all(within(item, float(v)) for v in q.values)
        note = None if ok else f"face values {_num(lo)} to {_num(hi)} in the run, " \
                               f"{_bound(item)} specified"
        return ConformanceItem(**common, found=f"{_num(lo)} to {_num(hi)}", conforms=ok,
                               note=note, basis=basis)
    ok = conforms(item, q.mean, rel=rel, angle_deg=angle)
    return ConformanceItem(**common, found=_fmt(q.mean), conforms=ok,
                           basis=f"the mean over {len(q.values)} wall faces")


def _yplus_band_items(spec: Spec, reading) -> list:
    """For each item naming a wall patch's `nut` type (`file` a `nut`, `key: type`) that the
    run's patch has and whose source documents a band (`yplus.TREATMENTS`): an item of its own,
    the band, nonconforming past `yplus.OUTSIDE_MAJOR` of the faces outside (FLD-8: a named
    treatment makes the band conformance)."""
    from courant.verification import yplus as yp
    from courant.verify.schema import ConformanceItem

    out = []
    computed = yp.by_patch(reading)
    for item in spec.items:
        if (item.patch is None or item.key != "type" or not isinstance(item.value, str)
                or Path(item.file).name not in ("nut", "nut.orig")):
            continue
        q = computed.get(item.patch)
        if q is None or q.band is None or q.nut_type != item.value or q.outside is None:
            continue
        ok = q.outside <= yp.OUTSIDE_MAJOR
        out.append(ConformanceItem(
            name=f"{item.name}: y+ in its band", file=", ".join(reading.files),
            location=f"patch {item.patch}",
            specified=f"y+ {_num(q.band[0])} to {_num(q.band[1])} "
                      f"({yp.TREATMENTS[q.nut_type].band} of {q.nut_type})",
            found=f"{q.outside:.0%} of {len(q.values)} faces outside", conforms=ok,
            tolerance=f"at most {yp.OUTSIDE_MAJOR:.0%} of faces outside ({yp.UNCALIBRATED})",
            modelling_choice=item.modelling_choice,
            note=None if ok else (f"y+ {_num(float(q.values.min()))} to "
                                  f"{_num(float(q.values.max()))} on {item.patch}, outside the "
                                  f"band {item.value} is valid in")))
    return out


# ---------------------------------------------------------------- drafting a spec
#: Boundary conditions whose parameters are part of the problem, and the entry that holds
#: each. A wall function's `value`, or a `calculated` patch's, is an initial guess, not a
#: boundary condition anyone asked for, and is left out. The one table of which entry a type
#: applies: the drafter drafts these, and `courant.spec.as_run` (SPEC-13, under --checks next)
#: compares a patch item only on an entry its type applies.
BC_PARAMETERS = {
    "fixedValue": ("value",),
    "movingWallVelocity": ("value",),
    "inletOutlet": ("inletValue",),
    "outletInlet": ("outletValue",),
    "totalPressure": ("p0",),
    "prghPressure": ("p",),
    "prghTotalPressure": ("p0",),
    "fixedGradient": ("gradient",),
    "flowRateInletVelocity": ("volumetricFlowRate", "massFlowRate"),
    "turbulentIntensityKineticEnergyInlet": ("intensity",),
    "turbulentMixingLengthDissipationRateInlet": ("mixingLength",),
    "turbulentMixingLengthFrequencyInlet": ("mixingLength",),
}

#: (file, block path, key, name, modelling choice) for the properties a task names.
_PROPERTIES = (
    ("constant/transportProperties", (), "nu", "nu", False),
    ("constant/physicalProperties", (), "nu", "nu", False),
    ("constant/thermophysicalProperties", ("mixture", "transport"), "mu", "mu", False),
    ("constant/thermophysicalProperties", ("mixture", "thermodynamics"), "Cp", "Cp", False),
    ("constant/thermophysicalProperties", ("mixture", "specie"), "molWeight", "molWeight", False),
    ("constant/transportProperties", (), "sigma", "surface tension", False),
    ("constant/g", (), "value", "gravity", False),
    ("system/controlDict", (), "application", "solver", True),
    ("system/controlDict", (), "endTime", "endTime", False),
    ("system/blockMeshDict", (), "scale", "mesh scale", False),
    ("system/blockMeshDict", (), "convertToMeters", "mesh scale", False),
    ("constant/turbulenceProperties", (), "simulationType", "turbulence regime", True),
    ("constant/turbulenceProperties", ("RAS",), "RASModel", "turbulence model", True),
    ("constant/turbulenceProperties", ("LES",), "LESModel", "turbulence model", True),
    ("constant/momentumTransport", (), "simulationType", "turbulence regime", True),
    ("constant/momentumTransport", ("RAS",), "model", "turbulence model", True),
    ("constant/momentumTransport", ("LES",), "model", "turbulence model", True),
)

#: Drafted under `--checks next` only (SPEC-13; the default drafts as v0.5.0 did, GATE-13), and
#: only for a case whose `application` is OpenFOAM.org's foamRun: every such case runs the same
#: program, and what solves is its module (`solver`, or `-solver` on the Exec line).
_MODULE = ("system/controlDict", (), "solver", "solver module", True)

_PHASES_FILE = "constant/transportProperties"
_TEXT_KEYS = {"application", "simulationType", "RASModel", "LESModel", "model", "solver"}


def _probe(case: Path, item: SpecItem, macros: bool = False, solver: bool = False,
           regions: bool = False, whole: bool = False, compressed: bool = False):
    found = deck.read(case, item, macros=macros, solver=solver, regions=regions, whole=whole,
                      compressed=compressed)
    return found.value


@wordre.bounded                                     # the case's keyword patterns (SPEC-2)
def case_pair(case_dir: str | Path, checks: str = "default") -> Pair | None:
    """The (fork, version) pair a case with no run given was read as (TRD APL-8): ADP-1's
    `forks.read` of the case's own solver log (`fingerprint_items.case_log`, the log the drafter
    and `courant spec check` read it with) and, failing a banner, of its files' headers, through
    `forks.pair_of`; None when unread. The one reading `courant spec init` and `courant spec
    check` share, so a draft is checked against its own case with the pair it was drafted with."""
    from courant import forks
    from courant.spec.fingerprint_items import case_log
    from courant.verify.checks import BANNER_DEPTH, enabled

    case = str(case_dir)
    return forks.pair_of(forks.read(case_log(case) or "", case,
                                    deep=enabled(BANNER_DEPTH, checks)))


def draft_spec(case_dir: str | Path, *, task: str | None = None,
               include_mesh: bool = True, checks: str = "default") -> Spec:
    """A specification of the problem this case sets up: its boundary-condition parameters,
    material properties, body forces, run length, geometry scale and modelling choices.

    Meant to be generated from the *reference* case a task is written against, reviewed, and
    then locked before any agent runs (`courant spec hash`). Only values the reader can
    actually read are included, so a draft checked against its own case, in the mode it was
    drafted for (`checks`, GATE-13), conforms, with one exception under `next`: a value under
    `0/` read at a start time `courant spec check` cannot know. A run reference with
    `startFrom latestTime` and several time directories (pisoFoam/RAS/cavity ships it) has no log
    there to say where it started, so its `0/` items are not checked (VER-5.9) until a log is
    given.
    """
    from courant.spec.as_run import _TURBULENCE_FILES, AsRun, names_the_mesh
    from courant.verify.checks import (
        SPEC_BASELINE,
        SPEC_DRAFT_AS_RUN,
        SPEC_FINGERPRINT,
        SPEC_READ_AS_SOLVER,
        SPEC_READ_WHOLE,
        SPEC_TURBULENCE_BLOCK,
        enabled,
    )

    case = Path(case_dir)
    items: list[SpecItem] = []
    names: set[str] = set()
    #: TRD VER-3b (`spec.directives`, --checks next): each value read as the solver reads it, as
    #: `check_conformance` reads it in the same mode, so the draft conforms to its own case.
    macros = enabled("spec.directives", checks)
    #: VPA-SPEC-1/3/4/6 (`spec.read_as_solver`, --checks next): each value found and parsed as
    #: the solver does, as `check_conformance` reads it in the same mode.
    solver = enabled(SPEC_READ_AS_SOLVER, checks)
    #: deck-oracle DO-3 (`spec.read_whole`, --checks next): a word value read whole, as
    #: `check_conformance` reads it in the same mode.
    whole = enabled(SPEC_READ_WHOLE, checks)
    #: VPA-DRAFT-1 (`spec.turbulence_block`, --checks next): a turbulence model is drafted only
    #: from the block the case's `simulationType` selects, none for a laminar case.
    block_only = enabled(SPEC_TURBULENCE_BLOCK, checks)
    #: VPA-DRAFT-2 (`spec.draft_as_run`, --checks next): every item read outside `0/` is drafted
    #: only when what ran is what the deck says (an endTime its `stopAt` does not stop at, a model
    #: whose `turbulence` switch is off, are left out), so the draft conforms to its own case. A
    #: value under `0/` is left to conformance: its start time may be one `courant spec check`
    #: cannot know (the exception above). Under the default the draft is 0.7.0's.
    as_ran = enabled(SPEC_DRAFT_AS_RUN, checks)
    #: VER-3f (`case.zero_compressed`, --checks next): a compressed `0/` field read as OpenFOAM
    #: opens it, as `check_conformance` reads it in the same mode; the field named by its field
    #: (`T at floor`, file `0/T`), never by its file (`0/T.gz`).
    compressed = enabled("case.zero_compressed", checks)
    #: TRD APL-8: the (fork, version) pair the reference was read as (`case_pair`), read once
    #: for the solver lookups of the as-run reader and the baseline, and only when either is
    #: asked (`--checks next`). None when unread.
    pair = case_pair(case, checks) if (enabled("conformance.as_run", checks)
                                       or enabled(SPEC_BASELINE, checks)) else None
    #: SPEC-13, under `conformance.as_run` (--checks next): blockMeshDict's cells and scale are
    #: drafted only when the case's own mesh is the one blockMeshDict describes; on a mesh
    #: refined, scaled or snapped after blockMesh they name a mesh nobody solved on, and the draft
    #: would not conform to its own case under next. The default drafts as v0.5.0 did.
    solved = AsRun(case, macros=macros, solver=solver, whole=whole, turbulence_block=block_only,
                   by_solver=enabled("case.regions.whole", checks), compressed=compressed,
                   pair=pair) if enabled("conformance.as_run", checks) else None
    regions = solved is not None and solved.regions     # decided once (`AsRun.regions`)

    def read(item: SpecItem) -> deck.Found:
        return deck.read(case, item, macros=macros, solver=solver, regions=regions, whole=whole,
                         compressed=compressed)

    def add(**kw) -> None:
        if kw["name"] in names:
            return
        try:
            item = SpecItem(**kw)
        except ValueError:
            return
        if _probe(case, item, macros, solver, regions, whole, compressed) is None:
            return
        if solved is not None and (names_the_mesh(item)
                                   or (as_ran and not item.file.startswith("0/"))):
            written = read(item)
            if solved.read(item, written, rel=0.0).value != written.value:
                return
        names.add(item.name)
        items.append(item)

    # Boundary-condition parameters. Fields are listed from 0/ and 0.orig/; each value is read
    # the way conformance will read it, so one rewritten by the run (setFields) comes from
    # 0.orig/ and one that cannot be read at all is left out of the draft.
    fields = sorted({p.name.removesuffix(".gz") if compressed else p.name
                     for d in ("0", "0.orig") if (case / d).is_dir()
                     for p in (case / d).iterdir()
                     if p.is_file() and not p.name.startswith(".") and not p.name.endswith(".orig")
                     and not (compressed and p.name.endswith(".orig.gz"))})
    for name in fields:
        zero = deck.opened(case, f"0/{name}") if compressed else f"0/{name}"
        rel = zero if (case / zero).is_file() else f"0.orig/{name}"
        text, _ = deck._read_text(case, rel, gunzip=compressed)
        try:
            bf = deck.block(text or "", "boundaryField")
        except deck.KeywordNotEvaluated:
            bf = None                       # no draft item from a block that cannot be told
        if bf is None:
            continue
        for patch, body in deck.blocks(bf):
            bc_type = deck.entry(body, "type")
            if solver and bc_type is not None:
                bc_type = deck.word(bc_type)             # `type "fixedValue";` (VPA-SPEC-6)
            for key in BC_PARAMETERS.get(bc_type or "", ()):
                if deck.entry(body, key) is None:
                    continue
                label = patch if not any(c in patch for c in "()|*.[") else f'"{patch}"'
                item_kw = {"name": f"{name} at {label}" + ("" if key == "value" else f" ({key})"),
                           "file": f"0/{name}", "patch": patch,
                           "key": None if key == "value" else key}
                found = read(SpecItem(**item_kw, value=0.0))
                if found.value is None:
                    continue
                add(**item_kw, value=found.value)

    # Properties, forces, run control, modelling choices.
    properties = _PROPERTIES
    if solved is not None and _probe(case, SpecItem(name="a", file=_MODULE[0], key="application",
                                                    value="x"), macros, solver, regions, whole) == "foamRun":
        properties = (*_PROPERTIES, _MODULE)
    for file, path, key, name, choice in properties:
        if not (case / file).is_file():
            continue
        if block_only and file in _TURBULENCE_FILES and path in (("RAS",), ("LES",)):
            regime = _probe(case, SpecItem(name="r", file=file, key="simulationType", value="x"),
                            macros, solver, regions, whole)
            if regime != path[0]:
                continue                                # not the block the case runs
        is_text = key in _TEXT_KEYS
        probe = SpecItem(name=name, file=file, path=path, key=key,
                         value="x" if is_text else 0.0)
        found = read(probe)
        if found.value is None:
            continue
        dims = found.dimensions if found.dimensions else None
        add(name=name, file=file, path=path, key=key, value=found.value,
            dimensions=dims, modelling_choice=choice)

    # Per-phase properties (multiphase cases name their phases).
    phases_raw = deck.entry(deck._read_text(case, _PHASES_FILE)[0] or "", "phases")
    if phases_raw:
        for phase in phases_raw.strip("() ").split():
            for key in ("nu", "rho"):
                probe = SpecItem(name=f"{phase} {key}", file=_PHASES_FILE, path=(phase,),
                                 key=key, value=0.0)
                found = read(probe)
                if found.value is not None:
                    add(name=f"{phase} {key}", file=_PHASES_FILE, path=(phase,), key=key,
                        value=found.value, dimensions=found.dimensions or None)

    # The mesh: cell counts are a modelling choice; surface geometry is identity.
    if include_mesh and (case / "system/blockMeshDict").is_file():
        cells = _probe(case, SpecItem(name="c", file="system/blockMeshDict", blocks="cells",
                                      value=(0.0,)), macros, solver, regions, whole)
        if cells:
            add(name="mesh cells", file="system/blockMeshDict", blocks="cells",
                value=tuple(cast(list[float], cells)), modelling_choice=True)   # a cells read
    tri = case / "constant" / "triSurface"
    if tri.is_dir():
        for surf in sorted(p for p in tri.iterdir()
                           if p.suffix.lower() in (".stl", ".obj", ".vtk", ".ftr", ".gz")):
            rel = f"constant/triSurface/{surf.name}"
            add(name=f"geometry {surf.name}", file=rel,
                sha256=deck.read(case, SpecItem(name="g", file=rel, sha256="0")).value)

    if not items:
        raise ValueError(f"nothing in {case} could be read into a specification")
    # TRD APL-13 (`spec.baseline`, --checks next): the reference's numerics, each no looser in a
    # run (`courant.spec.baseline`), before the fingerprint's items. Under the default, none.
    if enabled(SPEC_BASELINE, checks):
        items.extend(baseline.draft_items(case, names, macros=macros, solver=solver,
                                          whole=whole, pair=pair))
    # TRD APL-11 (`spec.fingerprint`, --checks next): the reference's fingerprint membership,
    # each fact that was read (an unknown one is never pinned), so a run cannot leave the
    # envelope its practice rules decide in by an inert edit. Under the default, 0.7.0's draft.
    if enabled(SPEC_FINGERPRINT, checks):
        from courant.spec.fingerprint_items import draft_items

        items.extend(draft_items(case, names))
    return Spec(schema=SPEC_SCHEMA, task=task, items=tuple(items))
