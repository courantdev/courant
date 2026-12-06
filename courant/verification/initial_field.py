"""The starting field of a run that adjusts its time step, held to the case's own boundary speeds
(TRD VER-31, P-INITIAL-FIELD-BOUND; T-GATE-INITFIELD).

**Why a bound read from `0/`.** On a run that adjusts its time step the first Courant number the
checks read was computed after the step was cut (the solver's pre-loop line is overwritten before
the first `Time =`, in both modes), so `cfl.absurd_at_start` (NUM.BAD_INITIAL_FIELD) judges the
initial field only on a fixed-step run, and a corrupt `0/U` on an adaptive run is accepted
(`tests/unit/test_rm40_rejudged.py`, the seventh review of 0.8.0). Here the field is read as the
solver read it: the largest |U| of the start time's internal field against the largest speed the
case itself imposes on its boundary. A field far past every boundary speed is an initial field no
run starts from.

**What is read, as the solver read it.** `<start>/U`, `<start>` the time the run read its fields
at by the one rule (`courant.spec.as_run.AsRun.start`: the log's `Create mesh for time`, else
`controlDict`'s `startFrom` and `startTime`; not known for a `latestTime` after a run, and then
said); on a parallel run (`Run.parallel`, the log's signals) each rank's
`processor<N>/<start>/U`, which is what the solver read, else the case's own. Each file through `courant.case._foam_reader._field_file` (foamlib, noted for the
manifest, VER-14; the file OpenFOAM opens, plain or `.gz`, as `case.zero_compressed` reads it),
asked of `reads.may_read` first (MCP-3) and sized before it is parsed: `FIELD_MAX_BYTES` in all
the files one reading reads, on disk or out of a `.gz` (VER-5b's reader budget, the precedent).
The internal field: a uniform vector, or a nonuniform `List<vector>` written in ASCII; a binary
file, or one past the budget, is not checked, and said. The speeds the case imposes (`_IMPOSED`):
a `fixedValue` or `movingWallVelocity` patch's `value`, a `uniformFixedValue`'s `uniformValue` (a
constant or a `table`, inline or in its `uniformValueCoeffs` as `decomposePar` writes it), an
`inletOutlet`'s `inletValue`, an `outletInlet`'s `outletValue`, a `freestream` or
`freestreamVelocity` patch's `freestreamValue`, a `supersonicFreestream`'s `UInf`, a
`surfaceNormalFixedValue`'s `refValue`; `$internalField` is the internal field, as the solver
expands it; a patch with no faces on a rank imposes nothing there. A patch whose type imposes no
speed (`_IMPOSES_NONE`: a wall at rest, a slip or symmetry plane, an outflow, a coupled or empty
patch) adds none. And from `<start>/p`, the largest speed the pressures the case fixes can drive
(`_implied_speed`): sqrt(2 (p_high - p_low) / rho) over every pressure it fixes (a `fixedValue`,
a `totalPressure`'s p0, a uniform internal field), so a `totalPressure` inlet and a static
difference between two held openings alike; rho 1 for a kinematic pressure, else the least
density of the case's one rule (`courant.case.viscosity._density`: `rhoConst`'s rho, or the
perfect gas at p_low and the held wall temperatures, `CaseConfig.fixed_temperature_range`), so the
largest speed that drop can drive. An inflow its pressure sets (`_PRESSURE_SET`) is that speed on
an opening whose pressure is fixed there, and not read on any other (a `calculated` `p` beside a
`p_rgh`, a pressure condition not read).

**Not judged, and why** (INV-3: a speed not read is never zero). A patch whose type is in neither
list (a coded, mapped, flow-rate or table-file inlet), or whose speed cannot be read (a macro, a
function of time), leaves the largest boundary speed unknown, so nothing is judged and the
sentence names the patch (`sentences.INITIAL_FIELD_NOT_READ`, Courant's cause). The run's own setup
sets the bound aside (`sentences.INITIAL_FIELD_SET_ASIDE`, the run's cause) where the boundary does
not bound the field: a start later than 0 (a field a run wrote, not an initial field) or one not
known; gravity read (`regime.solver_read_gravity`); a moving mesh, an MRF zone, an SRF frame or a
source (`reynolds._driven_otherwise`, the one reading); a case that imposes no speed at all, when
its field is not at rest. A multi-region case (its fields are its regions') is said and not
judged. A run on a fixed step is not judged here: `cfl.absurd_at_start` already judges it
(`adapts`).

**The rule** (`initial_field.bound`, a rule of practice with no committed measurement, so it
decides on no kind of case: `courant.verify.kinds`): the largest internal |U| above
`BOUND_MULTIPLE` times the largest boundary speed, WARN; above `CRITICAL_MULTIPLE` times it,
CRITICAL. Behind `--checks next` in 1.0.0 (GATE-13). Measured nowhere, it decides on no kind of
case: on a measured kind (zone 1) it is an advisory, and outside every one (zone 2) it caps a
provisional accept (VER-5.19, D5), as any rule of practice does. With the check off and
`say.limits` on (VER-29, D6), a case directory's run that adapts its step says it was not checked
(`OFF`).
"""

from __future__ import annotations

import gzip
import math
import os
from dataclasses import dataclass
from pathlib import Path

from courant.case.reynolds import _MAX_RANKS, _MAX_READ
from courant.diagnosis.findings import Finding, FindingSeverity
from courant.verify.sentences import (
    INITIAL_FIELD_NOT_READ,
    INITIAL_FIELD_OFF,
    INITIAL_FIELD_SET_ASIDE,
)

#: The id the finding carries (`courant.verify.kinds`, and `courant explain`'s registry); the `--checks next`
#: name it is asked under (`courant.verify.checks.INITIAL_FIELD_BOUND`) is the same.
FINDING_ID = "initial_field.bound"

#: The multiple of the largest boundary speed past which a starting field is no run's (WARN). A
#: sound start is at rest, uniform at the inflow speed, or a potential-flow solution whose
#: largest speed is a small multiple of the inflow's (2 at a cylinder's shoulder in potential
#: flow). Of the 21 committed case directories with a start `0/U`, none raises it and the 15
#: judged are at 1 or below (T-GATE-INITFIELD's work order, Log, 28 Nov 2026), so ten leaves a
#: margin of five over the potential-flow start. Not measured on any run: the rule decides
#: nowhere until it is (GATE-13).
BOUND_MULTIPLE = 10.0
#: Past this multiple of the largest speed the case imposes, CRITICAL.
CRITICAL_MULTIPLE = 100.0
#: The bytes one reading reads at most, in all its files, on disk or out of a `.gz`: VER-5b's
#: reader budget, `courant.case.reynolds._MAX_READ`, the one number.
FIELD_MAX_BYTES = _MAX_READ
#: The ranks one reading reads at most: `courant.case.reynolds._MAX_RANKS`, the one number.
MAX_RANKS = _MAX_RANKS

#: The velocity condition types that impose a speed, and the entry each one's speed is read from.
_IMPOSED = {
    "fixedValue": "value",
    "movingWallVelocity": "value",
    "uniformFixedValue": "uniformValue",
    "inletOutlet": "inletValue",
    "outletInlet": "outletValue",
    "freestream": "freestreamValue",
    "freestreamVelocity": "freestreamValue",
    "supersonicFreestream": "UInf",
    "surfaceNormalFixedValue": "refValue",
}
#: The velocity condition types that impose no speed of their own: a wall at rest, a slip or
#: symmetry plane, an outflow, a coupled or empty patch.
_IMPOSES_NONE = frozenset({
    "noSlip", "slip", "partialSlip", "zeroGradient", "empty", "symmetry", "symmetryPlane",
    "wedge", "cyclic", "cyclicAMI", "cyclicACMI", "cyclicSlip", "nonConformalCyclic",
    "processor", "processorCyclic", "calculated", "advective", "waveTransmissive",
    "fluxCorrectedVelocity",
})
#: The velocity condition types whose inflow their pressure sets: the speed of the pressures the
#: case fixes (`_implied_speed`) on a patch whose pressure is fixed, not read on any other.
_PRESSURE_SET = frozenset({
    "pressureInletOutletVelocity", "pressureInletVelocity", "pressureInletUniformVelocity",
    "pressureDirectedInletVelocity", "pressureDirectedInletOutletVelocity",
})
#: The pressure condition types whose entry is a pressure the case fixes (`_implied_speed`).
_FIXED_PRESSURE = {"fixedValue": "value", "totalPressure": "p0"}

#: Under `say.limits` with the check off (VER-29: a check that is off is printed, D6); every
#: sentence is `courant.verify.sentences`'s, with its cause (GATE-4).
OFF = INITIAL_FIELD_OFF
#: What every not-checked sentence starts with.
SUBJECT = INITIAL_FIELD_NOT_READ.partition(": {why}")[0]


@dataclass(frozen=True)
class Bound:
    """What `initial_field_bound` read and found."""

    #: The finding, when the starting field is past the bound; None otherwise.
    finding: Finding | None = None
    #: The not-checked sentence, when the bound was not judged; None when it was.
    not_checked: str | None = None
    #: The largest |U| of the internal field, and the largest boundary speed, where read.
    internal: float | None = None
    boundary: float | None = None


class _NotRead(Exception):
    """A file or an entry the bound needs was not read: why, as the sentence says it."""


class _SetAside(Exception):
    """The run's own setup sets the bound aside: why, as the sentence says it."""


def _q(word) -> str:
    """A case-authored word, cited between backticks (`_heat_reader._q`, the one rule), so the
    support bundle's pseudonymiser maps it."""
    from courant.verification._heat_reader import _q as quote

    return quote(word)


def adapts(config, solver: str | None, mode: str) -> bool:
    """Whether the run adjusts its time step: `adjustTimeStep` written on, on a solver that reads
    it (`courant.case.solvers.honours_adjust_time_step`, VER-21, asked with the run's pair). A
    solver whose answer is not known for the pair is not taken to adapt."""
    from courant.case import solvers

    if config is None or config.adjust_timestep is not True:
        return False
    app = solver or config.solver
    return solvers.honours_adjust_time_step(app, mode, pair=getattr(config, "pair", None)) is True


# ------------------------------------------------------------------------ reading the files
class _Files:
    """The files one reading opens: where the solver read them (the case, or its ranks), and
    what is left of `FIELD_MAX_BYTES`."""

    def __init__(self, case: str, roots: list[str], compressed: bool) -> None:
        self.case, self.roots, self.compressed = case, roots, compressed
        self.left = FIELD_MAX_BYTES

    def _size(self, path: str) -> int:
        size = os.stat(path).st_size
        if path.endswith(".gz") and size <= self.left:
            with gzip.open(path, "rb") as fh:
                size = len(fh.read(self.left + 1))
        return size

    def open(self, rel: str, *, needed: bool = True):
        """Each root's `rel`, parsed: a list of (its path under the case, the file). A file
        missing from every root is [] when not `needed`; any other gap is `_NotRead`."""
        from courant.case._foam_reader import _field_file
        from courant.case.reads import may_read, plain_or_gz

        out, missing = [], []
        for root in self.roots:
            name = f"{root}/{rel}" if root else rel
            path = os.path.join(self.case, name)
            if not may_read(path):
                raise _NotRead(f"{name} is outside the directories Courant may read")
            if self.compressed:
                path = plain_or_gz(path)
            if not os.path.isfile(path):
                missing.append(name)
                continue
            try:
                size = self._size(path)
            except (OSError, EOFError, gzip.BadGzipFile) as exc:
                raise _NotRead(f"{name} could not be read") from exc
            if size > self.left:
                raise _NotRead(f"its start files hold more than {FIELD_MAX_BYTES:,} bytes, the "
                               "most this check reads")
            self.left -= size
            f = _field_file(self.case, name, self.compressed)
            if f is None:
                raise _NotRead(f"{name} could not be read")
            out.append((name, f))
        if missing and (needed or out):
            raise _NotRead(f"no {missing[0]} is in the case directory")
        return out


def _norms(v) -> list[float] | None:
    """The magnitude of each vector in a value as foamlib gives it: one vector, or a list of
    them ([] for a list of none: a patch with no faces); None for anything else (a macro, a
    function, a scalar, a number that is not finite)."""
    import numpy as np

    if isinstance(v, (str, bool, dict)) or v is None:
        return None
    try:
        a = np.asarray(v, dtype=float)
    except (TypeError, ValueError):
        return None
    if a.shape == (3,):
        a = a.reshape(1, 3)
    if a.size == 0 and a.ndim in (1, 2):
        return []
    if a.ndim != 2 or a.shape[1] != 3 or not np.isfinite(a).all():
        return None
    return [float(x) for x in np.sqrt((a * a).sum(axis=1))]


def _table(rows) -> float | None:
    """The largest speed of a `table` of (time, vector) rows, or None."""
    try:
        norms = [_norms(row[1]) for row in rows]
    except (TypeError, IndexError, KeyError):
        return None
    if not norms or any(n is None for n in norms):
        return None
    return max((x for n in norms for x in n), default=0.0)


def _largest(norms: list[float] | None) -> float | None:
    return None if norms is None else max(norms, default=0.0)


def _speed(kind: str, spec, internal: float) -> float | None:
    """The largest speed one patch imposes (`_IMPOSED`), or None when it is not read."""
    v = spec.get(_IMPOSED[kind])
    if isinstance(v, str) and v.strip() == "$internalField":
        return internal                     # as the solver expands it
    if kind == "surfaceNormalFixedValue":   # a scalar times the face normal
        from courant.case._foam_reader import _numbers

        nums = _numbers(getattr(v, "value", v))
        return max(abs(x) for x in nums) if nums else None
    if kind == "uniformFixedValue":
        if isinstance(v, tuple) and len(v) == 2 and isinstance(v[0], str):
            word, body = v                  # `uniformValue table (...)`, `constant (...)`
        elif isinstance(v, str):            # `uniformValue table;` + `uniformValueCoeffs`
            coeffs = spec.get("uniformValueCoeffs")
            word = v.strip()
            body = coeffs.get("values" if word == "table" else "value") \
                if hasattr(coeffs, "get") else None
        else:
            return _largest(_norms(v))
        if word == "table":
            return _table(body)
        if word == "constant":
            return _largest(_norms(body))
        return None                         # a function of time Courant does not evaluate
    return _largest(_norms(getattr(v, "value", v)))


def _internal(name: str, f) -> float:
    """The largest |U| of one file's internal field."""
    from courant.case._foam_reader import _get

    if str(getattr(f, "format", "ascii")) == "binary":
        raise _NotRead(f"{name} is written in binary, which this check does not read")
    norms = _norms(_get(f, "internalField"))
    if norms is None:
        raise _NotRead(f"{name}'s internalField is not a uniform vector or a list of vectors "
                       "written out")
    return max(norms, default=0.0)


def _boundary(name: str, f, internal: float, held: set[str]) -> float:
    """The largest speed one velocity file's patches impose; an inflow its pressure sets is the
    pressures' speed (`_implied_speed`) on a patch in `held` (its pressure fixed), else unread."""
    from courant.case._foam_reader import _subdict_items, _tokens

    speeds, unread = [0.0], []
    for patch, spec in _subdict_items(f, "boundaryField"):
        kind = (_tokens(spec.get("type")) if hasattr(spec, "get") else None) or ""
        if kind in _IMPOSES_NONE or (kind in _PRESSURE_SET and patch in held):
            continue
        s = _speed(kind, spec, internal) if kind in _IMPOSED else None
        if s is None:
            unread.append(f"{_q(patch)} ({_q(kind)})" if kind else _q(patch))
        else:
            speeds.append(s)
    if unread:
        raise _NotRead(f"the speed {name} imposes on {', '.join(unread)} was not read")
    return max(speeds)


def _kinematic(f) -> bool | None:
    """Whether a pressure file's dimensions are a kinematic pressure ([0 2 -2 ...]: True), a
    dynamic one ([1 -1 -2 ...]: False), or neither read (None)."""
    from courant.case._foam_reader import _get

    try:
        d = [float(x) for x in _get(f, "dimensions")][:3]
    except (TypeError, ValueError):
        return None
    return True if d == [0, 2, -2] else False if d == [1, -1, -2] else None




def _density(config, p_low: float) -> float | None:
    """The density a dynamic pressure drop drives the flow at: the least of the case's one rule
    (`courant.case.viscosity._density`, at the lowest fixed pressure and the held wall
    temperatures), so the largest speed, and no sound start is held to too small a bound; None
    where that rule reads no density."""
    from courant.case.viscosity import _density as density

    least, _, how = density(getattr(config, "transport", None) or {},
                            getattr(config, "equation_of_state", None), p_low,
                            getattr(config, "fixed_temperature_range", None))
    return None if how.startswith("density not read") else least


def _pressures(files) -> tuple[list[float], set[str]]:
    """(every pressure the files fix: each `_FIXED_PRESSURE` patch's entry, `$internalField` as
    the solver expands it, and each file's uniform internal value; the patches whose pressure is
    fixed). A fixed patch whose pressure is not read is `_NotRead`."""
    from courant.case._foam_reader import _get, _numbers, _subdict_items, _tokens, _uniform

    fixed: list[float] = []
    held: set[str] = set()
    for name, f in files:
        inside = _uniform(_get(f, "internalField"))
        for patch, spec in _subdict_items(f, "boundaryField"):
            kind = (_tokens(spec.get("type")) if hasattr(spec, "get") else None) or ""
            if kind not in _FIXED_PRESSURE:
                continue
            raw = spec.get(_FIXED_PRESSURE[kind])
            if isinstance(raw, str) and raw.strip() == "$internalField" and inside is not None:
                nums: list[float] | None = [inside]
            elif not isinstance(raw, str) and hasattr(raw, "__len__") and len(raw) == 0:
                nums = []                   # a patch with no faces on this rank fixes none here
            else:
                nums = _numbers(getattr(raw, "value", raw))
            if nums is None:
                raise _NotRead(f"the {_FIXED_PRESSURE[kind]} of {_q(patch)} in {name} was not "
                               "read")
            fixed.extend(nums)
            held.add(patch)
        if inside is not None:
            fixed.append(inside)
    return fixed, held


def _implied_speed(pressures, at: str, config) -> tuple[float, set[str]]:
    """(the largest speed the pressures the case fixes can drive, 0 when they are one; the
    patches whose pressure is fixed)."""
    fixed, held = _pressures(pressures)
    if not fixed or max(fixed) <= min(fixed):
        return 0.0, held
    p_low = min(fixed)
    kinematic = {_kinematic(f) for _, f in pressures}
    if kinematic == {True}:
        rho: float | None = 1.0
    elif kinematic == {False}:
        rho = _density(config, p_low)
    else:
        rho = None
    if rho is None:
        raise _NotRead(f"the density the pressures {at}/p fixes drive the flow at was not read")
    return math.sqrt(2.0 * (max(fixed) - p_low) / rho), held


def _start(case: str, config, run) -> str:
    """The time the run read its fields at, by the one rule (`AsRun.start`); a start not known,
    or later than 0 (a field a run wrote, not an initial field), sets the bound aside."""
    from courant.spec.as_run import AsRun

    name, how = AsRun(case, run, pair=getattr(config, "pair", None)).start
    if name is None:
        raise _SetAside(f"the time it read its fields at is not known ({how})")
    try:
        later = float(name) != 0.0
    except ValueError:
        later = True
    if later:
        raise _SetAside(f"it started at time {name} ({how}), from a field a run wrote, not an "
                        "initial field")
    return name


def _driven(case: str, roots: list[str], config, run) -> None:
    """Something besides the boundary may move the fluid, so its speeds bound nothing: gravity
    read (`regime.solver_read_gravity`), or a moving mesh, an MRF zone, an SRF frame or a source
    (`reynolds._driven_otherwise`, the one reading, in the case and every root read)."""
    from courant.case.regime import solver_read_gravity
    from courant.case.reynolds import _driven_otherwise

    log = run.log_text if run is not None else None
    if solver_read_gravity(log):
        raise _SetAside("the solver read constant/g, and gravity may move the fluid faster than "
                        "any boundary speed")
    if _driven_otherwise(Path(case), [Path(case, r) for r in roots if r], config, log):
        raise _SetAside("a moving mesh, an MRF zone, an SRF frame or a source may move the fluid "
                        "faster than any boundary speed")


def _roots(case: str, parallel: bool) -> list[str]:
    """Where the solver read its start fields: each rank's directory on a parallel run that has
    them (`mesh.rank_dirs`), else the case's own (`""`)."""
    from courant.case.mesh import rank_dirs

    ranks = rank_dirs(Path(case)) if parallel else []
    if len(ranks) > MAX_RANKS:
        raise _NotRead(f"it has more than {MAX_RANKS} rank directories, the most this check reads")
    return [r.name for r in ranks] or [""]


# ------------------------------------------------------------------------ the check
def initial_field_bound(case_dir: str | os.PathLike[str] | None, config, *,
                        solver: str | None = None, mode: str = "next",
                        run=None) -> Bound | None:
    """VER-31: the starting field of a run that adjusts its time step against the case's own
    boundary speeds. None when it is not judged here at all: no case directory, or a run that
    does not adapt its step (`adapts`; `cfl.absurd_at_start` judges a fixed step). Otherwise a
    `Bound`: its finding when the field is past `BOUND_MULTIPLE` times the largest boundary
    speed, or its not-checked sentence when either side was not read or the run's setup sets the
    bound aside. `run` (`courant.spec.as_run.Run`, None without a log): its start, its ranks,
    whether it read gravity. Read-only; never raises on the case's files."""
    from courant.verify import checks

    if not case_dir or not adapts(config, solver, mode):
        return None
    case = os.fspath(case_dir)
    at = None
    try:
        if getattr(config, "regions", None):
            raise _NotRead("a multi-region case's start fields are its regions', which this "
                           "check does not read")
        at = _start(case, config, run)
        roots = _roots(case, run is not None and run.parallel)
        _driven(case, roots, config, run)
        files = _Files(case, roots, checks.enabled("case.zero_compressed", mode))
        velocities = files.open(f"{at}/U")
        internal = max(_internal(name, f) for name, f in velocities)
        implied, held = _implied_speed(files.open(f"{at}/p", needed=False), at, config)
        boundary = max(_boundary(name, f, internal, held) for name, f in velocities)
        bound = max(boundary, implied)
    except _SetAside as why:
        return Bound(not_checked=INITIAL_FIELD_SET_ASIDE.format(why=why))
    except _NotRead as why:
        return Bound(not_checked=INITIAL_FIELD_NOT_READ.format(why=why))
    except Exception:  # noqa: BLE001 - Courant's own reading after the parse: said, never raised
        what = f"{at}/U" if at is not None else "its start fields"
        return Bound(not_checked=INITIAL_FIELD_NOT_READ.format(why=f"{what} could not be read "
                                                                   "whole"))
    if internal == 0.0:
        return Bound(internal=internal, boundary=bound)
    if bound == 0.0:
        why = (f"the case imposes no speed on its boundary to hold its largest starting speed, "
               f"{internal:.3g}, to")
        return Bound(not_checked=INITIAL_FIELD_SET_ASIDE.format(why=why), internal=internal,
                     boundary=bound)
    ratio = internal / bound
    if ratio <= BOUND_MULTIPLE:
        return Bound(internal=internal, boundary=bound)
    severity = FindingSeverity.CRITICAL if ratio > CRITICAL_MULTIPLE else FindingSeverity.WARN
    where = f"{at}/U" if files.roots == [""] else f"processor*/{at}/U"
    return Bound(finding=Finding(
        id="initial_field.bound", checker="initial_field",
        title="Starting field far past every boundary speed",
        severity=severity, value=ratio, threshold=BOUND_MULTIPLE, field="U", location=where,
        detail=(f"the largest |U| of {where}'s internal field is {internal:.3g}, {ratio:.3g} "
                f"times the largest speed the case imposes on its boundary ({bound:.3g}); a run "
                "that adjusts its time step cuts its first step to that field, so its first "
                "Courant number does not show it"),
        suggests=["NUM.BAD_INITIAL_FIELD"]), internal=internal, boundary=bound)


def for_verdict(case_dir, config, *, solver: str | None, mode: str,
                run) -> tuple[Finding | None, list[str]]:
    """What a verdict takes of VER-31 under `mode`: the finding, and the not-checked lines. The
    check is asked through `checks.enabled(INITIAL_FIELD_BOUND, mode)`; off, a case directory's
    run that adapts its step says so under `say.limits` (VER-29), and nothing otherwise (the
    released default, byte for byte)."""
    from courant.verify import checks

    if checks.enabled(checks.INITIAL_FIELD_BOUND, mode):
        b = initial_field_bound(case_dir, config, solver=solver, mode=mode, run=run)
        if b is None:
            return None, []
        return b.finding, [b.not_checked] if b.not_checked else []
    if case_dir and checks.enabled(checks.SAY_LIMITS, mode) and adapts(config, solver, mode):
        return None, [OFF]
    return None, []
