"""y+ per wall patch, judged by the wall treatment the patch itself declares (TRD FLD-8).

Behind `--checks next` (`courant.verify.checks.YPLUS_TREATMENT`). Read as OpenFOAM v2406 reads
it (its sources in the image `packaging/images.lock` pins):

- `functionObjects/field/yPlus/yPlus.C`: on a patch whose `nut` is a wall function, y+ is the
  wall function's own `yPlus()`; on any other wall patch, `y*sqrt(nuEff*mag(snGrad(U)))/nu`.
- `nutkWallFunction::yPlus()` (and `nutkRoughWallFunction`, which derives from it):
  `Cmu^0.25*y*sqrt(k_P)/nu`, and where that is below `yPlusLam`, the gradient form above.
  `nutLowReWallFunction::yPlus()`: the gradient form. The U-based wall functions solve their
  own law for it, so the run's own output is not compared on their patches.
- `wallFunctionCoefficients.C`: `Cmu` 0.09, `kappa` 0.41, `E` 9.8 unless the patch entry says
  otherwise; `yPlusLam` by ten fixed-point steps of `ln(max(E*y+, 1))/kappa` from 11.
- `nearWallDist.C` (what `turbulenceModel::y()` is, for both of the above): for each wall
  face, the smallest distance from its owner cell's centre to any face of the same patch that
  shares a point with it (`cellDistFuncs::getPointNeighbours`, `smallestDist`, each face's
  `nearestPoint` over the triangles from its centre). Courant computes the same
  (`near_wall_dist`), so a concave corner of one patch is measured as the solver measures it.
  The gradient `snGrad(U)` divides by the patch's own normal distance instead
  (`fvPatch::delta()`, `nf*(nf & (Cf - Cn))` on a patch that couples nothing), so at such a
  corner y and the gradient's distance differ, as they do in the solver. The run's own output
  is compared per patch, on its mean, within `AGREEMENT`.
- The mesh is the one the solver read (`courant.case.mesh.solver_polymesh`, the one rule):
  never a moved mesh's `constant/polyMesh` (a time directory carrying its own `polyMesh`), a
  parallel, decomposed or multi-region case, or a mesh past the cost bounds (VER-29).
- Only a type this module knows is computed: a `nut` wall function in `TREATMENTS`, or a
  plain type that is no wall function (`PLAIN_TYPES`), where the solver uses the gradient form.
  Another wall function (`atmNutkWallFunction`, `nutkFilmWallFunction`, an in-house one) has
  its own `yPlus()`, which is not read here: the patch is not computed and the verdict says so.

The band each wall treatment implies is `TREATMENTS`, one table, from each header's own
words (its documented validity): only `nutLowReWallFunction` ("for low-Reynolds number
applications. It sets nut to zero") has one, the viscous sublayer, whose edge the solver's own
coefficients put at `yPlusLam`. The others say "for low- and high-Reynolds number
applications" (or a continuous profile to the wall, or nothing): no band, and the rule
abstains. No fixed 30 to 300 band: it calls the unmodified pitzDaily tutorial MAJOR (VER-7c).
Every number here is uncalibrated until T-YPLUS-CAL (`UNCALIBRATED`).

Deterministic: no clock, no randomness, no network, no model. Nothing here decides a verdict:
`nearwall.yplus` is a rule of practice with no measurement (`courant.verify.kinds`), so it
decides nowhere and caps a provisional accept only in zone 2 (VER-5.19).
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from typing import Any, cast

import numpy as np

from courant.verification.grade import VerificationResult, VSeverity

CODE, NAME = "nearwall.yplus", "Near-wall y+ compatible with wall treatment"
#: Every number below is a choice until it is measured (TRD FLD-8: "calibrated on ESI's
#: flat-plate sweep before promotion").
UNCALIBRATED = "uncalibrated until T-YPLUS-CAL"
#: `wallFunctionCoefficients.C`'s defaults.
CMU, KAPPA, E = 0.09, 0.41, 9.8
#: The share of a banded patch's faces outside its band past which the result is MINOR, and
#: MAJOR (spec-m3 R02's 10% and 30%; uncalibrated).
OUTSIDE_MINOR, OUTSIDE_MAJOR = 0.10, 0.30
#: How far Courant's mean y+ on a patch may be from the run's own (`yPlus` field or
#: `yPlus.dat`), relative to the run's. On the two real v2406 runs this was built on every face
#: agrees to 1e-4 (measured when the check was built), so 5% is room for the 6 digits the solver
#: writes and nothing else; measured on no 3D case yet, so uncalibrated.
AGREEMENT = 0.05

#: How the solver's yPlus function object computes y+ on a patch of the type.
K_FORM, GRADIENT, OWN_LAW = "k", "gradient", "law"
#: Bands: the viscous sublayer, up to the solver's own `yPlusLam`; or none.
VISCOUS, NONE = "viscous sublayer", None


@dataclass(frozen=True)
class Treatment:
    """One `nut` wall type: how the solver computes its y+ and the band its source documents."""

    formula: str
    band: str | None
    documented: str          # the header's own words (v2406)


#: The one band table (TRD FLD-8), uncalibrated until T-YPLUS-CAL.
TREATMENTS: dict[str, Treatment] = {
    "nutkWallFunction": Treatment(K_FORM, NONE, "for low- and high-Reynolds number applications"),
    "nutkRoughWallFunction": Treatment(K_FORM, NONE, "no range of validity stated"),
    "nutUWallFunction": Treatment(OWN_LAW, NONE,
                                  "for low- and high-Reynolds number applications"),
    "nutUBlendedWallFunction": Treatment(OWN_LAW, NONE,
                                         "for low- and high-Reynolds number applications"),
    "nutURoughWallFunction": Treatment(OWN_LAW, NONE,
                                       "for low- and high-Reynolds number applications"),
    "nutUTabulatedWallFunction": Treatment(OWN_LAW, NONE,
                                           "for low- and high-Reynolds number applications"),
    "nutUSpaldingWallFunction": Treatment(OWN_LAW, NONE,
                                          "a continuous nut profile to the wall"),
    "nutLowReWallFunction": Treatment(GRADIENT, VISCOUS,
                                      "for low-Reynolds number applications; it sets nut to "
                                      "zero"),
}
#: A wall patch whose `nut` is no wall function: the solver's gradient form, no band documented.
PLAIN = Treatment(GRADIENT, NONE, "no wall function: no range of validity stated")
#: The `nut` patch types known to be no wall function (`yPlus.C` then takes the gradient form):
#: OpenFOAM's plain types. Any other type, a wall function this table does not hold included,
#: is not computed (`treatment_of`).
PLAIN_TYPES = frozenset({"calculated", "fixedValue", "uniformFixedValue", "zeroGradient"})


def treatment_of(nut_type: str) -> Treatment | None:
    """The treatment of a `nut` patch type: its `TREATMENTS` entry, `PLAIN` for a type in
    `PLAIN_TYPES`, else None (how the solver computes y+ on it is not known here)."""
    if nut_type in TREATMENTS:
        return TREATMENTS[nut_type]
    return PLAIN if nut_type in PLAIN_TYPES else None


def yplus_lam(kappa: float = KAPPA, e: float = E) -> float:
    """The solver's own crossover of the viscous and log sublayers
    (`wallFunctionCoefficients.C`, `calcYPlusLam`): 11.53 at the defaults."""
    ypl = 11.0
    for _ in range(10):
        ypl = math.log(max(e * ypl, 1.0)) / kappa
    return ypl


@dataclass(frozen=True)
class PatchYPlus:
    """One wall patch's y+ as Courant computed it, and what it was held to."""

    patch: str
    nut_type: str
    values: np.ndarray = field(repr=False)
    yplus_lam: float
    #: The band's bounds (low, high), None for a patch with no band.
    band: tuple[float, float] | None
    #: The share of faces outside the band, None with no band.
    outside: float | None
    #: The run's own mean y+ on the patch and where it was read, None when it wrote none (or
    #: computes it by its own law, `OWN_LAW`).
    solver_mean: float | None = None
    solver_source: str | None = None
    #: Why the run's own y+ output was not compared, when it wrote some and it was not.
    solver_note: str | None = None

    @property
    def mean(self) -> float:
        return float(np.mean(self.values))

    @property
    def agrees(self) -> bool | None:
        if self.solver_mean is None:
            return None
        return abs(self.mean - self.solver_mean) <= AGREEMENT * abs(self.solver_mean)


@dataclass(frozen=True)
class Reading:
    """Every wall patch's y+ at the time read, the files read, and why anything was not."""

    time: str | None = None
    patches: tuple[PatchYPlus, ...] = ()
    files: tuple[str, ...] = ()
    #: Why a patch, or the whole reading, was not computed: each a clause.
    sentences: tuple[str, ...] = ()


def _say(why: str) -> str:
    return why


def _boundary(path: str) -> dict[str, dict[str, Any]]:
    from foamlib import FoamFieldFile

    from courant.case import foamguard
    from courant.case.reads import reading

    with reading(path):                 # VER-14: the manifest notes what was read
        foamguard.check_path(path)
        f = FoamFieldFile(path)
        return {str(k): dict(cast(Any, v)) for k, v in f.boundary_field.items()}


def _values(path: str, shape: str) -> np.ndarray | None:
    from courant.case.reads import reading
    from courant.verification._fluid_reader import _internal

    with reading(path):
        return _internal(path, shape)


def _per_face(raw, n: int, width: int) -> np.ndarray | None:
    if raw is None:
        return None
    try:
        a = np.asarray(raw, dtype=float)
    except (TypeError, ValueError):
        return None
    if width == 1:
        if a.ndim == 0:
            return np.full(n, float(a))
        return a if a.shape == (n,) else None
    if a.shape == (width,):
        return np.tile(a, (n, 1))
    return a if a.shape == (n, width) else None


def _coeff(entry: dict, key: str, default: float) -> float:
    v = entry.get(key, default)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


_DAT_ROW = re.compile(r"^\s*(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*$")
#: The function object's log in one start directory: `yPlus.dat`, or, where that file already
#: existed when the function object started, `yPlus_<time>.dat` (ESI's
#: `functionObjects::writeFile::createFile`, which never overwrites a `yPlus.dat`).
_DAT_NAME = re.compile(r"yPlus(?:_[^/]+)?\.dat")


def _dat_rows(path: str, t: float) -> dict[str, float]:
    from courant.case.reads import reading

    out: dict[str, float] = {}
    with reading(path), open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = _DAT_ROW.match(line)
            if m is None or line.lstrip().startswith("#"):
                continue
            row_t, patch, avg = _num(m.group(1)), m.group(2), _num(m.group(5))
            if row_t is not None and avg is not None and math.isclose(row_t, t, rel_tol=1e-9):
                out[patch] = avg
    return out


def _dat_means(case: str, time: str) -> tuple[dict[str, float], str | None, str | None]:
    """({patch: average} at `time`, the file read, None) from the yPlus function object's own
    log (`postProcessing/yPlus/<start>/yPlus.dat` or `yPlus_<t>.dat`: `time patch min max
    average`), when exactly one such file has a row at `time`, or several do and agree. Several
    that differ are an earlier run's log beside this run's, which cannot be told apart:
    ({}, None, why). None of them: ({}, None, None)."""
    root = os.path.join(case, "postProcessing", "yPlus")
    if not os.path.isdir(root):
        return {}, None, None
    t = _num(time)
    if t is None:
        return {}, None, None
    found: list[tuple[str, dict[str, float]]] = []
    for start in sorted(os.listdir(root), key=lambda s: (_num(s) is None, _num(s) or 0.0, s)):
        d = os.path.join(root, start)
        if not os.path.isdir(d):
            continue
        for name in sorted(n for n in os.listdir(d) if _DAT_NAME.fullmatch(n)):
            path = os.path.join(d, name)
            if not os.path.isfile(path):
                continue
            rows = _dat_rows(path, t)
            if rows:
                found.append((os.path.relpath(path, case).replace(os.sep, "/"), rows))
    if not found:
        return {}, None, None
    if all(rows == found[0][1] for _, rows in found):
        return found[-1][1], found[-1][0], None
    return {}, None, (f"{len(found)} yPlus logs have a row at time {time} and differ "
                      f"({', '.join(rel for rel, _ in found)}): an earlier run's log is not told "
                      f"from this run's")


def _num(s: str) -> float | None:
    try:
        return float(s)
    except ValueError:
        return None


def read_yplus(case_dir: str, time: str | None, nu: float | None, *,
               log_text: str | None = None, pair=None) -> Reading:
    """Each wall patch's y+ at `time` (the time directory the field reader read,
    `FieldData.source_time`), with `nu` the case reader's (`fields.case_nu`), on the mesh the
    solver read as `log_text` (the run's log) and `pair` (the fork and version it was read as)
    name it (`courant.case.mesh.solver_polymesh`). Never raises: what cannot be computed is said
    (`Reading.sentences`) and decides nothing."""
    try:
        return _read(case_dir, time, nu, log_text, pair)
    except Exception:                                   # noqa: BLE001 - said, never raised
        return Reading(time=time, sentences=(_say("the fields or the mesh it needs could not "
                                                  "be read whole"),))


def _mesh(case: str, log_text: str | None, pair):
    """(the mesh the solver read, None) or (None, why not): `solver_polymesh`, the one rule
    (VER-7a), with its reason said."""
    from pathlib import Path

    from courant.case.mesh import _not_what_the_solver_read, polymesh_limit, solver_polymesh

    why = _not_what_the_solver_read(Path(case), log_text, pair=pair)
    if why:
        return None, f"which mesh the solver read is not taken as constant/polyMesh ({why})"
    mesh = solver_polymesh(case, log_text=log_text, wedge=True, pair=pair)
    if mesh is not None:
        return mesh, None
    limit = polymesh_limit(case)
    if limit is not None:
        return None, f"constant/polyMesh is past the reader's {limit.what} bound (VER-29)"
    return None, "constant/polyMesh could not be read whole (binary, partial or malformed)"


def _read(case_dir: str, time: str | None, nu: float | None, log_text: str | None = None,
          pair=None) -> Reading:
    from courant.verification._fluid_reader import _field_file

    if time is None:
        return Reading(sentences=(_say("no solved time was read"),))
    if nu is None or not nu > 0:
        return Reading(time=time, sentences=(_say(
            "no constant kinematic viscosity was read (a compressible or non-Newtonian case)"),))
    case = str(case_dir)
    nut_path = _field_file(case, time, "nut")
    if not os.path.isfile(nut_path):
        return Reading(time=time, sentences=(_say(f"no {time}/nut: no turbulence model's wall "
                                                  f"treatment to judge it by"),))
    mesh, why = _mesh(case, log_text, pair)
    if mesh is None:
        return Reading(time=time, sentences=(_say(cast(str, why)),))
    walls = [p for p in mesh.boundary if p.type == "wall" and p.n > 0]
    if not walls:
        return Reading(time=time, sentences=(_say("the mesh has no wall patch"),))
    files = ["constant/polyMesh", os.path.relpath(nut_path, case).replace(os.sep, "/")]
    nut_bf = _boundary(nut_path)
    u_path = _field_file(case, time, "U")
    u_internal = _values(u_path, "vector")
    u_bf = _boundary(u_path)
    files.append(os.path.relpath(u_path, case).replace(os.sep, "/"))
    k_path = _field_file(case, time, "k")
    k_internal = _values(k_path, "scalar") if os.path.isfile(k_path) else None
    yp_path = _field_file(case, time, "yPlus")
    yp_bf = _boundary(yp_path) if os.path.isfile(yp_path) else {}
    dat, dat_file, dat_why = _dat_means(case, time)
    if u_internal is None or len(u_internal) != mesh.n_cells:
        return Reading(time=time, sentences=(_say(f"{time}/U holds no per-cell velocity on "
                                                  f"this mesh"),))
    if k_internal is not None and len(k_internal) == 1:
        k_internal = np.full(mesh.n_cells, float(k_internal[0]))

    out: list[PatchYPlus] = []
    said: list[str] = []
    for p in walls:
        sl = slice(p.start, p.start + p.n)
        owners = mesh.owner[sl]
        entry = nut_bf.get(p.name, {})
        nut_type = str(entry.get("type", ""))
        treatment = treatment_of(nut_type)
        if treatment is None:
            said.append(f"patch {p.name} ({nut_type or 'no nut entry of its own'}): how the "
                        f"solver computes y+ on this type is not known to Courant")
            continue
        y = near_wall_dist(mesh, p)                                     # nearWallDist
        # `fvPatch::delta()` on a patch that couples nothing: the normal component of
        # `Cf - C_owner`, whose inverse is `deltaCoeffs`, which `snGrad` takes (not `y`)
        fa = mesh.face_areas[sl]
        normal = np.einsum("ij,ij->i", fa, mesh.face_centres[sl] - mesh.cell_centres[owners]) \
            / np.linalg.norm(fa, axis=1)
        lam = yplus_lam(_coeff(entry, "kappa", KAPPA), _coeff(entry, "E", E))
        nut_w = _per_face(entry.get("value"), p.n, 1)
        u_entry = u_bf.get(p.name, {})
        u_w = _per_face(u_entry.get("value"), p.n, 3)
        if u_w is None and str(u_entry.get("type", "")) == "noSlip":
            u_w = np.zeros((p.n, 3))
        grad = None
        if nut_w is not None and u_w is not None:
            sn = np.linalg.norm(u_w - u_internal[owners], axis=1) / normal     # |snGrad U|
            grad = y * np.sqrt((nu + nut_w) * sn) / nu
        if treatment.formula == K_FORM:
            if k_internal is None or len(k_internal) != mesh.n_cells or grad is None:
                said.append(f"patch {p.name} ({nut_type}): k, the wall nut or the wall "
                            f"velocity was not read")
                continue
            cmu25 = _coeff(entry, "Cmu", CMU) ** 0.25
            values = cmu25 * y * np.sqrt(np.maximum(k_internal[owners], 0.0)) / nu
            values = np.where(values < lam, grad, values)
        else:
            if grad is None:
                said.append(f"patch {p.name} ({nut_type or 'no nut type'}): the wall nut or "
                            f"the wall velocity was not read")
                continue
            values = grad
        if not np.all(np.isfinite(values)):
            said.append(f"patch {p.name}: y+ is not finite")
            continue
        band = (0.0, lam) if treatment.band == VISCOUS else None
        outside = (float(np.mean((values < band[0]) | (values > band[1])))
                   if band is not None else None)
        solver_mean = source = note = None
        if treatment.formula != OWN_LAW:
            own = _per_face(yp_bf.get(p.name, {}).get("value"), p.n, 1)
            if own is not None:
                solver_mean, source = float(np.mean(own)), \
                    os.path.relpath(yp_path, case).replace(os.sep, "/")
            elif p.name in dat:
                solver_mean, source = dat[p.name], dat_file
            else:
                note = dat_why
        out.append(PatchYPlus(p.name, nut_type, values, lam, band, outside, solver_mean, source,
                              note))
    if k_internal is not None:
        files.append(os.path.relpath(k_path, case).replace(os.sep, "/"))
    files.extend(sorted({q.solver_source for q in out if q.solver_source}))
    return Reading(time=time, patches=tuple(out), files=tuple(files),
                   sentences=tuple(_say(s) for s in said))


def _closest_on_triangles(p: np.ndarray, a: np.ndarray, b: np.ndarray,
                          c: np.ndarray) -> np.ndarray:
    """The distance from each point `p` to its triangle (`a`, `b`, `c`), each (m, 3): the
    closest point by the regions of the triangle (`triangle::nearestPointClassify`)."""
    def dot(u, v):
        return np.einsum("ij,ij->i", u, v)

    ab, ac = b - a, c - a
    ap, bp, cp = p - a, p - b, p - c
    d1, d2, d3, d4, d5, d6 = dot(ab, ap), dot(ac, ap), dot(ab, bp), dot(ac, bp), dot(ab, cp), \
        dot(ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    with np.errstate(divide="ignore", invalid="ignore"):
        on_ab = a + (d1 / (d1 - d3))[:, None] * ab
        on_ac = a + (d2 / (d2 - d6))[:, None] * ac
        w_bc = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        on_bc = b + w_bc[:, None] * (c - b)
        den = va + vb + vc
        inside = a + (vb / den)[:, None] * ab + (vc / den)[:, None] * ac
    conds = [(d1 <= 0) & (d2 <= 0), (d3 >= 0) & (d4 <= d3), (vc <= 0) & (d1 >= 0) & (d3 <= 0),
             (d6 >= 0) & (d5 <= d6), (vb <= 0) & (d2 >= 0) & (d6 <= 0),
             (va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0)]
    q = np.select([k[:, None] for k in conds], [a, b, on_ab, c, on_ac, on_bc], inside)
    dist = np.linalg.norm(p - q, axis=1)
    # A degenerate triangle (no area): its nearest vertex, never a NaN.
    corner = np.minimum(np.minimum(np.linalg.norm(ap, axis=1), np.linalg.norm(bp, axis=1)),
                        np.linalg.norm(cp, axis=1))
    return np.where(np.isfinite(dist), dist, corner)


#: Wall faces per vectorised step of `near_wall_dist`, so its temporaries stay small.
_NWD_CHUNK = 8192


def near_wall_dist(mesh, patch) -> np.ndarray:
    """The solver's wall distance on each face of a wall `patch` (`nearWallDist::calculate`,
    v2406): the smallest distance from the face's owner cell centre to any face of the same
    patch sharing a point with it, itself included (`cellDistFuncs::getPointNeighbours`,
    `smallestDist`), each face taken as the triangles from its centre to its edges
    (`face::nearestPointClassify`)."""
    n, start = patch.n, patch.start
    faces = [np.asarray(f, dtype=np.int64) for f in mesh.faces[start:start + n]]
    sizes = np.fromiter((len(f) for f in faces), dtype=np.int64, count=n)
    flat = np.concatenate(faces) if n else np.zeros(0, dtype=np.int64)
    face_of = np.repeat(np.arange(n), sizes)
    # the faces at each point of the patch
    order = np.argsort(flat, kind="stable")
    pts, first = np.unique(flat[order], return_index=True)
    bounds = np.append(first, len(order))
    at = {int(pt): face_of[order[bounds[i]:bounds[i + 1]]] for i, pt in enumerate(pts)}
    # each face's triangles: (its point k, point k+1, its centre)
    offsets = np.concatenate(([0], np.cumsum(sizes)))
    nxt = np.concatenate([np.roll(f, -1) for f in faces]) if n else flat
    centres = mesh.face_centres[start:start + n]
    cc = mesh.cell_centres[mesh.owner[start:start + n]]
    pts_xyz = mesh.points
    out = np.empty(n)
    for lo in range(0, n, _NWD_CHUNK):
        hi = min(lo + _NWD_CHUNK, n)
        pair_f, pair_g = [], []
        for f in range(lo, hi):
            nb = np.unique(np.concatenate([at[int(pt)] for pt in faces[f]]))
            pair_f.append(np.full(len(nb), f))
            pair_g.append(nb)
        pf, pg = np.concatenate(pair_f), np.concatenate(pair_g)
        k = sizes[pg]
        tri_f = np.repeat(pf, k)
        tri_g = np.repeat(pg, k)
        within = np.arange(int(k.sum())) - np.repeat(np.cumsum(k) - k, k)
        tri_e = np.repeat(offsets[pg], k) + within
        d = _closest_on_triangles(cc[tri_f], pts_xyz[flat[tri_e]], pts_xyz[nxt[tri_e]],
                                  centres[tri_g])
        best = np.full(n, np.inf)
        np.minimum.at(best, tri_f, d)
        out[lo:hi] = best[lo:hi]
    return out


def _fmt(x: float) -> str:
    return f"{x:.3g}"


def judge(reading: Reading) -> VerificationResult | None:
    """`nearwall.yplus` from a reading: MAJOR when a banded patch has more than
    `OUTSIDE_MAJOR` of its faces outside its band (MINOR past `OUTSIDE_MINOR`), or when the
    run's own y+ output disagrees with its fields on a patch (`AGREEMENT`); OK otherwise. None
    when no patch was computed (the reading's sentences say why)."""
    if not reading.patches:
        return None
    sev, worst = VSeverity.OK, 0.0
    lines, bad = [], []
    for q in reading.patches:
        line = (f"{q.patch} ({q.nut_type or 'no wall function'}): y+ {_fmt(float(q.values.min()))}"
                f" to {_fmt(float(q.values.max()))}, mean {_fmt(q.mean)}")
        if q.band is None:
            line += f"; no band ({cast(Treatment, treatment_of(q.nut_type)).documented})"
        else:
            line += (f"; {q.outside:.0%} of {len(q.values)} faces outside y+ {_fmt(q.band[0])} "
                     f"to {_fmt(q.band[1])} ({TREATMENTS[q.nut_type].band})")
            worst = max(worst, cast(float, q.outside))
            if cast(float, q.outside) > OUTSIDE_MAJOR:
                sev = VSeverity.MAJOR
                bad.append(line)
            elif cast(float, q.outside) > OUTSIDE_MINOR and sev == VSeverity.OK:
                sev = VSeverity.MINOR
        if q.agrees is False:
            sev = VSeverity.MAJOR
            bad.append(f"{q.patch}: the run's own y+ ({q.solver_source}) has mean "
                       f"{_fmt(cast(float, q.solver_mean))}, its fields give {_fmt(q.mean)}, "
                       f"more than {AGREEMENT:.0%} apart")
        elif q.agrees:
            line += f"; agrees with {q.solver_source}"
        elif q.solver_note:
            line += f"; not compared with the run's own y+ ({q.solver_note})"
        lines.append(line)
    detail = "; ".join(bad if bad else lines) + f" (bands and tolerance {UNCALIBRATED})"
    passed = sev != VSeverity.MAJOR
    return VerificationResult(check_code="nearwall.yplus", check_name=NAME, severity=sev,
                              passed=passed, value=worst, threshold=OUTSIDE_MAJOR, detail=detail,
                              evidence={"input": ", ".join(reading.files)})


def for_verdict(reading: Reading) -> tuple[VerificationResult, tuple[str, ...]]:
    """The `nearwall.yplus` result a verdict lists under `--checks next`, and its "not
    assessed" sentences: the judgement, with a sentence for each patch not computed; or, with no
    patch computed, a skipped result that says why (in place of the default's "not
    implemented")."""
    judged = judge(reading)
    if judged is None:
        why = "; ".join(reading.sentences) or "no wall patch was computed"
        return VerificationResult(check_code="nearwall.yplus", check_name=NAME,
                                  severity=VSeverity.OK, passed=True, skipped=True,
                                  detail=f"not judged (FLD-8): {why}"), ()
    return judged, tuple(f"{NAME} (FLD-8), not computed on {s}" for s in reading.sentences)


def by_patch(reading: Reading | None) -> dict[str, PatchYPlus]:
    return {q.patch: q for q in reading.patches} if reading is not None else {}


__all__ = ["AGREEMENT", "CODE", "NAME", "OUTSIDE_MAJOR", "OUTSIDE_MINOR", "PLAIN", "PLAIN_TYPES",
           "TREATMENTS", "UNCALIBRATED", "PatchYPlus", "Reading", "Treatment", "by_patch",
           "for_verdict", "judge", "near_wall_dist", "read_yplus", "treatment_of", "yplus_lam"]
