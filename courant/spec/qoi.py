"""Quantities of interest against a declared reference (TRD SPEC-14, `spec.qoi` behind
`--checks next`).

Each quantity a specification names (`courant.spec.model.QoiItem`) is read from what the run
wrote under `postProcessing/` and compared with ASME V&V 20's arithmetic:

    E = S - D                      the comparison error (S the run's value, D the reference)
    u_val = sqrt(u_num^2 + u_input^2 + u_D^2)      each part a standard uncertainty
    consistent when |E| <= k u_val                 k the coverage factor the author states

A band (`rel_tol`, `abs_tol`) is compared as |E| <= max(abs_tol, rel_tol |D|), by the one band
rule of the specification (`check._close`). Where both are stated, both must hold. A profile is
compared point by point at the reference's coordinates, the run's samples linearly interpolated;
L1 (the mean |E|) and Linf (the largest) are reported. A value that is not finite (S, D or E) is
not compared.

What is read is tied to the run being judged. A monitor whose function directory also holds a
`<file>_<time>.dat` beside the named table is not read: OpenFOAM writes that file when the table
already exists, so a second run from the same start time wrote it, and which table is this run's
cannot be told. A monitor whose last row lies past the log's last time step is another run's. A
profile is read at the log's last time step (`as_run.Run.last_time`) and nowhere else; with no
log, it is not read.

Each quantity becomes a `ConformanceItem`, so the policy that folds conformance into the verdict
(`policy.apply_conformance`: VER-5.7, VER-5.9, VER-5.12) decides, unchanged:

- read and inside: conforms;
- read and outside, the specification locked before the run and matching its lock (the basis
  `validity+conformance`, `verdict2.basis_of`'s rule): a nonconformance (VER-5.7 rejects; an
  extracted, unconfirmed specification gives VER-5.12, insufficient);
- read and outside, the specification not locked: not binding, so not compared (VER-5.9,
  insufficient), never a reject;
- not read (the run did not write it, a row that cannot be read, a table or set another run
  left, a reference point outside the sampled range, an uncertainty part or `k` not stated):
  not compared, never accept.

A miss carries its own reason code, `conformance.qoi.<item>`, whose advice is to review the mesh,
the model and the convergence; never the deck-value advice of `conformance.<item>`, since the file
it names is the run's own output (`is_qoi`).

Tables are read by `courant.converge.series.discover`, the one reader of function-object tables
(forces, forceCoeffs, surfaceFieldValue, volFieldValue), which notes each file it reads (VER-14);
a profile's file is read here, noted the same way. Read-only, deterministic, no network.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from courant.spec.model import QoiItem

POST = "postProcessing"
#: How every quantity's `ConformanceItem.location` begins (`is_qoi`).
LOCATION = "quantity of interest: "


def is_qoi(item) -> bool:
    """Whether a `ConformanceItem` is a quantity of interest (and not a value of the deck)."""
    return (getattr(item, "location", None) or "").startswith(LOCATION)


def _num(x: float) -> str:
    return f"{x:.6g}"


def not_compared(item: QoiItem, note: str):
    """The quantity listed and not compared (never passed): under the default (`spec.qoi` off),
    or when the specification is impossible in itself (VER-5.11)."""
    return _result(item, None, None, None, note, None)


def _specified(item: QoiItem) -> str:
    if item.value is not None:
        want = _num(item.value)
    else:
        pts = item.reference or ()
        want = f"{len(pts)} reference points (x, value): " + ", ".join(
            f"({_num(x)}, {_num(y)})" for x, y in pts)
    tail = f"source: {item.source}" + (f"; model: {item.model}" if item.model else "")
    return f"{want} ({tail})"


def _tolerance(item: QoiItem) -> str:
    band = []
    if item.rel_tol is not None:
        band.append(f"{100 * item.rel_tol:g}%")
    if item.abs_tol is not None:
        band.append(f"or {_num(item.abs_tol)}" if band else _num(item.abs_tol))
    parts = [", ".join(band)] if band else []
    if item.uncertainty is not None:
        k = item.uncertainty.k
        parts.append(f"{_num(k)} u_val (ASME V&V 20)" if k is not None
                     else "k u_val (ASME V&V 20)")
    return " and ".join(parts)


def _location(item: QoiItem) -> str:
    if item.monitor is not None:
        how = "last row" if item.statistic == "last" else f"mean of the last {item.window} rows"
        return f"{LOCATION}{item.monitor}, {how}"
    p = item.profile
    assert p is not None
    return (f"{LOCATION}{POST}/{p.function}/<the run's last time>/{p.file}, columns {p.x} "
            f"and {p.y}")


def _result(item: QoiItem, file: str | None, found: str | None, ok: bool | None,
            note: str | None, basis: str | None):
    from courant.verify.schema import ConformanceItem

    return ConformanceItem(name=item.name, file=file or _default_file(item),
                           location=_location(item), specified=_specified(item), found=found,
                           conforms=ok, tolerance=_tolerance(item), note=note, basis=basis)


def _default_file(item: QoiItem) -> str:
    if item.monitor is not None:
        return f"{POST}/{item.monitor.split(':', 1)[0].split('/', 1)[0]}"
    p = item.profile
    assert p is not None
    return f"{POST}/{p.function}"


# ---------------------------------------------------------------- reading
class Monitors:
    """`discover`'s monitors for one case, read once, when a quantity asks."""

    def __init__(self, case_dir: Path, checks: str) -> None:
        self.case_dir, self.checks = case_dir, checks
        self._by_id: dict | None = None

    def get(self, mid: str):
        if self._by_id is None:
            from courant.converge.series import discover

            self._by_id = {m.id: m for m in discover(self.case_dir, self.checks).monitors}
        return self._by_id.get(mid)


def _number(name: str) -> bool:
    try:
        return math.isfinite(float(name))
    except ValueError:
        return False


def _rerun_sibling(case_dir: Path, source: str, stem: str) -> str | None:
    """The first `<stem>_<time>.dat` beside a table the monitor was read from, or None.

    OpenFOAM's `functionObjects::writeFile` opens `<name>.dat` in `postProcessing/<function>/
    <start time>/`, and when that file already exists it writes `<name>_<time>.dat` there instead
    (v2406 `src/OpenFOAM/db/functionObjects/writeFile/writeFile.C` lines 139 to 146: "Check if
    file already exists", `fName = fName + "_" + timeName`): a second run from the same start
    time, its postProcessing/ not cleared. `discover` reads the
    two as two monitors, so the one the specification names may be the earlier run's."""
    from courant.case.reads import may_read

    pattern = re.compile(re.escape(stem) + r"_(.+)\.dat\Z")
    for rel in (s for s in source.split(";") if s):
        parent = (case_dir / rel).parent
        if not may_read(parent):
            continue
        try:
            names = sorted(p.name for p in parent.iterdir())
        except OSError:
            continue
        for name in names:
            m = pattern.match(name)
            if m and _number(m.group(1)):
                return (parent / name).relative_to(case_dir).as_posix()
    return None


def _same_time(a: float, b: float) -> bool:
    from courant.spec.as_run import _same_time as same

    return same(a, b)


def _read_monitor(item: QoiItem, monitors: Monitors, run_end: float | None):
    """(file, [(x, S)] of one point, how it was read, None) or (file, None, None, note)."""
    mid = item.monitor
    assert mid is not None
    m = monitors.get(mid)
    if m is None:
        return None, None, None, f"{POST}/ holds no monitor {mid} the run wrote"
    stem = mid.split(":", 1)[0].split("/", 1)[1]
    sibling = _rerun_sibling(monitors.case_dir, m.source, stem)
    if sibling is not None:
        return m.source, None, None, (f"{sibling} lies beside the table of {mid}: a second run "
                                      f"from the same start time wrote it, {POST}/ not cleared, "
                                      "so which table is this run's cannot be told")
    if run_end is not None and m.times and m.times[-1] > run_end \
            and not _same_time(m.times[-1], run_end):
        return m.source, None, None, (f"{mid}'s last row is at t = {_num(m.times[-1])}, past the "
                                      f"log's last time step (t = {_num(run_end)}): another "
                                      "run wrote it")
    if m.not_assessable:
        return m.source, None, None, f"{mid} was not read whole ({m.not_assessable})"
    if not m.values:
        return m.source, None, None, f"{mid} has no rows"
    if item.statistic == "last":
        raw, how = m.values[-1], f"last row (t = {_num(m.times[-1])})"
    else:
        n = item.window or 0
        if len(m.values) < n:
            return m.source, None, None, (f"the run wrote {len(m.values)} rows of {mid}; the "
                                          f"mean of the last {n} was asked")
        tail = m.values[-n:]
        raw = math.fsum(tail) / n
        how = (f"mean of the last {n} rows (t = {_num(m.times[-n])} to "
               f"{_num(m.times[-1])})")
    if not math.isfinite(raw):
        return m.source, None, None, f"{mid} is not a finite number ({raw})"
    return m.source, [(math.nan, item.scale * raw)], how, None


def _time_dirs(d: Path) -> list[tuple[float, Path]]:
    """The finite numeric time directories directly under `d`, ascending."""
    from courant.case.reads import is_dir

    times = []
    try:
        entries = list(d.iterdir())
    except OSError:
        return []
    for p in entries:
        try:
            t = float(p.name)
        except ValueError:
            continue
        if math.isfinite(t) and is_dir(p):
            times.append((t, p))
    return sorted(times, key=lambda tp: tp[0])


def _read_profile(item: QoiItem, case_dir: Path, run_end: float | None):
    """(file, [(x_i, S_i)] at each reference point, how, None) or (file, None, None, note).
    The set is the one written at the log's last time step: a later directory another run left,
    or an earlier one of this run's, is not this run's answer."""
    from courant.case.reads import is_dir, may_read, reading

    p = item.profile
    assert p is not None and item.reference is not None
    root = case_dir / POST / p.function
    if not may_read(root) or not is_dir(root):
        return None, None, None, f"{POST}/{p.function} was not written"
    if run_end is None:
        return None, None, None, ("the run's last time step is not known (no solver log with "
                                  f"time steps), so no set under {POST}/{p.function} can be "
                                  "tied to the run")
    times = _time_dirs(root)
    at = [d for t, d in times if _same_time(t, run_end)]
    if not at:
        held = ", ".join(d.name for _, d in times) or "none"
        return None, None, None, (f"{POST}/{p.function} holds no set at the log's last time "
                                  f"step (t = {_num(run_end)}); its times: {held}")
    latest = at[0]
    path = latest / p.file
    rel = path.relative_to(case_dir).as_posix()
    if not may_read(path) or not path.is_file():
        return rel, None, None, f"{rel} was not written"
    try:
        with reading(path):
            text = path.read_text(errors="replace")
    except OSError as exc:
        return rel, None, None, f"{rel} could not be read ({exc.strerror or exc})"
    pts: dict[float, float] = {}
    row = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        row += 1
        cols = line.split()
        try:
            x, y = float(cols[p.x]), float(cols[p.y])
        except (IndexError, ValueError):
            return rel, None, None, f"row {row} of {rel} could not be read"
        if not (math.isfinite(x) and math.isfinite(y)):
            return rel, None, None, f"row {row} of {rel} is not finite"
        if x in pts and pts[x] != y:
            return rel, None, None, f"x = {_num(x)} appears twice in {rel} with two values"
        pts[x] = y
    if len(pts) < 2:
        return rel, None, None, f"{rel} holds {len(pts)} sample(s); a profile needs two"
    xs = sorted(pts)
    out = []
    for xr, _ in item.reference:
        if xr < xs[0] or xr > xs[-1]:
            return rel, None, None, (f"reference point x = {_num(xr)} lies outside the sampled "
                                     f"range [{_num(xs[0])}, {_num(xs[-1])}]")
        out.append((xr, item.scale * _interpolate(xs, pts, xr)))
    how = (f"{len(out)} reference points, linearly interpolated, time {latest.name} (the log's "
           "last time step)")
    return rel, out, how, None


def _interpolate(xs: list[float], pts: dict[float, float], x: float) -> float:
    import bisect

    i = bisect.bisect_left(xs, x)
    if xs[i] == x:
        return pts[x]
    x0, x1 = xs[i - 1], xs[i]
    w = (x - x0) / (x1 - x0)
    return pts[x0] + w * (pts[x1] - pts[x0])


# ---------------------------------------------------------------- comparing
def u_val(item: QoiItem) -> float | None:
    """V&V 20's validation uncertainty, or None when a part (or `k`) is not stated."""
    u = item.uncertainty
    if u is None or u.missing:
        return None
    return math.sqrt(sum(float(v) ** 2 for v in (u.numerical, u.input, u.reference)))


def last_step(run) -> float | None:
    """The log's last time step (`as_run.Run.last_time`), or None with no log."""
    return getattr(run, "last_time", None) if run is not None else None


def compare(item: QoiItem, case_dir: str | Path | None, *, binding: bool,
            monitors: Monitors | None = None, checks: str = "next",
            run_end: float | None = None):
    """The quantity's `ConformanceItem`. `binding`: the specification was locked before the run
    and matches its lock (the basis `validity+conformance`); otherwise a miss is not compared.
    `run_end`: the log's last time step (`last_step`), which ties what is read to the run."""
    # The one band rule; imported here because check imports this module.
    from courant.spec.check import _close

    if case_dir is None:
        return _result(item, None, None, None,
                       "only a log was given; the case directory is needed", None)
    case = Path(case_dir)
    if item.monitor is not None:
        file, got, how, note = _read_monitor(item, monitors or Monitors(case, checks), run_end)
    else:
        file, got, how, note = _read_profile(item, case, run_end)
    if got is None:
        return _result(item, file, None, None, f"not read: {note}", None)
    refs = [(math.nan, float(item.value))] if item.value is not None else list(item.reference or ())
    errors = [s - d for (_, s), (_, d) in zip(got, refs)]
    if not all(math.isfinite(v) for (_, s), (_, d), e in zip(got, refs, errors)
               for v in (s, d, e)):
        return _result(item, file, None, None,
                       "not compared: a value read, scaled or compared is not a finite number",
                       None)
    limit = u_val(item)
    k = item.uncertainty.k if item.uncertainty is not None else None
    bound = k * limit if (limit is not None and k is not None) else None
    band_ok = vv_ok = True
    misses: list[str] = []
    for (x, s), (_, d), e in zip(got, refs, errors):
        where = "" if math.isnan(x) else f"x = {_num(x)}: "
        if item.banded and not _close(d, s, item.rel_tol or 0.0, item.abs_tol):
            band_ok = False
            tol = max(item.abs_tol or 0.0, (item.rel_tol or 0.0) * abs(d))
            misses.append(f"{where}S = {_num(s)} outside D = {_num(d)} ± {_num(tol)}")
        if bound is not None and not abs(e) <= bound:
            vv_ok = False
            misses.append(f"{where}|E| = {_num(abs(e))} > k u_val = {_num(bound)}")
    basis = [how or ""]
    if item.scale != 1.0:
        basis.append(f"S = scale {_num(item.scale)} x the value read")
    if item.value is not None:
        basis.append(f"E = S - D = {_num(errors[0])}")
    else:
        l1 = math.fsum(abs(e) for e in errors) / len(errors)
        basis.append(f"E = S - D at each point: L1 {_num(l1)}, Linf "
                     f"{_num(max(abs(e) for e in errors))}")
    if item.uncertainty is not None:
        u = item.uncertainty
        if limit is None or bound is None:
            basis.append(f"u_val not computed: {', '.join(u.missing)} not stated"
                         + (" (u_num not estimated)" if "u_num" in u.missing else ""))
        else:
            basis.append(f"u_val = sqrt(u_num^2 + u_input^2 + u_D^2) = {_num(limit)} (standard "
                         f"uncertainties); k = {_num(k)}, k u_val = {_num(bound)}; "
                         + ("|E| <= k u_val: consistent (V&V 20)" if vv_ok
                            else "|E| > k u_val: not consistent (V&V 20)"))
    found = _num(got[0][1]) if item.value is not None else (
        ", ".join(f"({_num(x)}, {_num(s)})" for x, s in got))
    if not item.banded and bound is None:
        missing = item.uncertainty.missing if item.uncertainty else ()
        note = (f"not compared: {', '.join(missing)} not stated"
                + ("; u_num not estimated" if "u_num" in missing else ""))
        return _result(item, file, found, None, note, "; ".join(basis))
    ok = band_ok and vv_ok
    if ok:
        return _result(item, file, found, True, None, "; ".join(basis))
    if not binding:
        return _result(item, file, found, None,
                       "outside the reference (" + "; ".join(misses) + "); not binding: the "
                       "specification was not locked before the run, so a quantity of interest "
                       "cannot reject it (SPEC-14)", "; ".join(basis))
    return _result(item, file, found, False, "outside the reference: " + "; ".join(misses),
                   "; ".join(basis))
