"""Read solution fields from a solved case (live verification path).

The fields are parsed with foamlib, the library the case reader already parses `0/`, `constant/`
and `system/` with, and a dependency of every install (pyproject.toml `dependencies`, the release
lock, the binary). Until 11 Oct 2026 they were parsed with fluidfoam, which only the `sandbox`
extra installed and the binary excluded: a development checkout read fields, CI and the shipped
binary never did, and the verdict said "fields not read" there. fluidfoam also read a binary
field wrongly (a byte of the data taken for a delimiter), returned nothing for a `.gz` field and
failed on a one-line header; foamlib reads all three.

Best-effort: reads the internal fields the field-based checks use (p, U, k, epsilon,
omega, T, nut) plus nu, from the latest time directory. Anything missing is simply
absent — the corresponding checks skip rather than fail.

PARALLEL CASES — the reason this file is not three lines shorter.
================================================================
A decomposed run writes its results into `processor0/`, `processor1/`, … and leaves
the case root holding only `0/`, `constant/` and `system/`. `find_time_dirs` looks
at the root, so on every parallel case it returned `["0"]` and this function read
`0/U` — **the initial condition** — and handed it to the verification suite as the
result.

That is worse than failing. Measured on a real 4-rank `icoFoam` run that diverged to
a Courant number of 1580 with a cumulative continuity error of 2.65e+27, the
field-based checks reported *"fields within plausible bounds"*, because the initial
condition is perfectly plausible. The run was graded D only because the log-based
checks caught it. In the silent-error class — a run that completes and converges but
is physically wrong, which is half of what this product claims to find — the log is
clean by definition and these checks are the only thing left. They were reading t=0.

So two rules here, in order:

1. **A decomposed case is read from its `processor*/` directories**, concatenated.
   For the checks that use fields — bounds, plausibility, y+, a velocity scale — the
   union of the subdomains is the domain, and concatenation is exactly right.
2. **If the real result cannot be read, return no fields at all.** Never fall back to
   `0/`. A check that skips is honest; a check that passes on the initial condition
   is a false "physics-OK", and that is the one invariant this product says is
   structurally zero.

THE BOUNDARY FLUX (TRD VER-18), read only when asked (`fluxes=True`, which only
`courant verify --checks next` asks, GATE-13). Until 20 Oct 2026 nothing filled
`FieldData.patch_fluxes`, so `MassFluxCheck` skipped on every case, and a compressible nozzle
run whose boundary mass flux was out of balance was accepted, grade A (one rebuilt run, an
internal evaluation of 20 Oct 2026, not a measurement). It is read from the latest time's
`phi`, the face flux the solver itself computed and wrote, never rebuilt from `U`: rebuilding
it would judge an interpolation the solver never made. Per patch, signed as OpenFOAM signs it
(out of the domain positive), summed over the faces that bound the domain:

  * `empty` patches carry no flux (the direction a 2-D or 1-D case does not solve);
  * coupled patches (`cyclic`, `cyclicAMI`, `cyclicACMI`, `processor`, ... any type whose name
    holds `cyclic` or `processor`) are interior faces split in two: what leaves one side enters
    the other, so neither side is the boundary, and counting their inflow would inflate the
    balance's denominator;
  * `symmetry`, `symmetryPlane` and `wedge` patches are counted. Their faces bound the
    computational domain, the solver's own continuity sums them, and their flux is zero, or
    cancels between a wedge's two sides, when the run is right.

A compressible solver's `phi` is a mass flux (kg/s), an incompressible one's a volume flux
(m^3/s); the check judges net over inflow, so the units cancel, and the kind is kept only to
say which balance holds when (`MassFluxCheck`). An `overset` patch, a moving mesh, a decomposed
run, a binary or unreadable `phi`: not read, and `flux_note` says why. So is a case whose own
`fvModels` or `fvOptions` declares a source not known to act on momentum, energy or turbulence
alone (`_NO_CONTINUITY_SOURCE`): a mass or volume source, or phase change (from OpenFOAM.org 9
interFoam cavitates through the `VoFCavitation` fvModel), puts flux into the domain that its
boundary does not carry. The file is noted for the manifest once read, parsed or not (VER-14).
"""

from __future__ import annotations

import glob
import os
import re
import sys
from typing import Any, cast

import numpy as np

from courant.case.fingerprint import SOURCE_FILES
from courant.case.reads import may_read, plain_or_gz, reading
from courant.verification.fields import FieldData, FluxSource

#: Scalar fields the field-based checks look for.
_SCALARS = ("p", "k", "epsilon", "omega", "T", "nut")

#: `phi`'s dimensions as OpenFOAM writes them, (mass length time temperature moles current
#: luminous intensity), and the flux each one is.
_FLUX_KINDS: dict[tuple[float, ...], str] = {(1, 0, -1, 0, 0, 0, 0): "mass",
                                             (0, 3, -1, 0, 0, 0, 0): "volume"}
#: A patch type holding one of these names couples two sets of interior faces (VER-18).
_COUPLED = ("cyclic", "processor")
#: Where a case declares its own sources, as the solver reads them: the one list,
#: `courant.case.fingerprint.SOURCE_FILES` (OpenFOAM.org's `constant/fvModels`, `fvOptions` in
#: `constant/` or `system/`). `fvConstraints` is not read here (T-APPLIES-1 decides whether it
#: should be: reading it would move verdicts).
_SOURCE_FILES = SOURCE_FILES
#: fvModels and fvOptions types that act on momentum, energy or turbulence alone, in either
#: fork's spelling, so leave the continuity the solver keeps as it was (VER-18). Any other type
#: may not: a mass or volume source (`massSource`, `volumeSource`), phase change
#: (`VoFCavitation`), clouds and films, and a semi-implicit or coded source, which may act on
#: any field, continuity's included. With one declared, the balance is not judged.
_NO_CONTINUITY_SOURCE = frozenset({
    "explicitPorositySource", "interRegionExplicitPorositySource",
    "actuationDiskSource", "radialActuationDiskSource", "rotorDisk", "rotorDiskSource",
    "meanVelocityForce", "pressureGradientExplicitSource",
    "directionalPressureGradientExplicitSource", "accelerationSource",
    "tabulatedAccelerationSource", "buoyancyForce", "buoyancyEnergy", "buoyancyTurbSource",
    "radiation", "heatTransfer", "interRegionHeatTransfer", "heatExchangerSource",
    "effectivenessHeatExchangerSource", "viscousDissipation", "jouleHeatingSource",
    "solidificationMeltingSource", "VoFSolidificationMeltingSource", "VoFTurbulenceDamping",
    "turbulenceDamping", "limitTemperature", "limitVelocity", "fixedTemperatureConstraint",
    "velocityDampingConstraint",
})


def _numeric_time_dirs(root: str) -> list[str]:
    """Numeric time directory names directly under `root`, ascending."""
    out: list[str] = []
    if not may_read(root) or not os.path.isdir(root):   # MCP-3: listed, so confined like a read
        return out
    try:
        names = os.listdir(root)
    except OSError:                     # a directory that cannot be listed holds no time read
        return out                      # (T-ZERO-UNLISTABLE: never a traceback)
    for name in names:
        if not os.path.isdir(os.path.join(root, name)):
            continue
        try:
            float(name)
        except ValueError:
            continue
        out.append(name)
    return sorted(out, key=float)


def processor_dirs(case_dir: str) -> list[str]:
    """Where a decomposed run put its results, in rank order.

    Two layouts, because OpenFOAM has two file handlers:

      * `uncollated` (the default) — `processor0/`, `processor1/`, … one per rank.
      * `collated` — a single `processors4/` (or `processors4_0-3/` for grouped
        writing) holding one file per field with every rank's data inside it.
        Increasingly the choice on large runs, because it stops a 4096-rank job
        from creating 4096 directories.

    Both are returned. A collated directory is a *directory of time
    directories* just like a rank directory, so the caller's logic is unchanged;
    whether the field files inside it can be parsed is a separate question, and
    one that fails safely — an unreadable field is simply absent.
    """
    ranked: list[tuple[int, str]] = []
    for path in glob.glob(os.path.join(case_dir, "processor[0-9]*")):
        if not os.path.isdir(path):
            continue
        suffix = os.path.basename(path)[len("processor"):]
        if suffix.isdigit():
            ranked.append((int(suffix), path))
    if ranked:
        return [path for _, path in sorted(ranked)]

    collated = [p for p in glob.glob(os.path.join(case_dir, "processors[0-9]*"))
                if os.path.isdir(p)]
    return sorted(collated)


def _field_file(case: str, time: str, name: str) -> str:
    """The file a field is read from at `time`: the plain file, else its `.gz`."""
    return plain_or_gz(os.path.join(case, time, name))


def _binary_as_read(arch) -> None:
    """Raise unless a binary field's bytes are what foamlib reads: little-endian 64-bit
    scalars, on a little-endian host. foamlib ignores the header's `arch`, reads the host's byte
    order and guesses the scalar size from the byte count, so a big-endian or single-precision
    field would come back as other numbers. Such a field is left unread, never guessed. No
    `arch` is OpenFOAM's native default (LSB, 64-bit scalars on every platform it ships for).
    The label size does not matter here: a field's counts are written in ASCII."""
    if sys.byteorder != "little":
        raise ValueError(f"binary field on a {sys.byteorder}-endian host")
    if arch is None:
        return
    # The one reading of the line, the mesh reader's (FLD-7).
    from courant.case.polymesh import parse_arch

    order, sizes = parse_arch(arch)
    if order != ["LSB"] or sizes.get("scalar", "64") != "64" or not set(sizes) <= {"label", "scalar"}:
        raise ValueError(f"binary field written as {arch!r}; read only as LSB;scalar=64")


def _internal(path: str, shape: str | bool) -> np.ndarray | None:
    """The internal field of one field file, the one reader of a field file's values (the time
    directory's own, `_read_one`; a region's, `_read_regions`). `shape` says which values are
    taken: "scalar", per-cell values of shape (N,); "vector", (N, 3); "any" (a region's file,
    whatever the field's class), (N,) or (N, k), a surface field's per-face values included. A
    `uniform` value is one row (N = 1). None when the file holds no field of that shape (a
    collated `decomposedBlockData`, a tensor where a vector is asked, no internal values).
    Raises when the file holds no field read as OpenFOAM wrote it (not a field, cut mid-write,
    a binary layout `_binary_as_read` refuses). A bool is the older call (`scripts/rm41.py`):
    True for "vector", False for "scalar"."""
    from foamlib import FoamFieldFile

    from courant.case import foamguard

    if isinstance(shape, bool):
        shape = "vector" if shape else "scalar"
    foamguard.check_path(path)          # foamlib in linear time: a cut field fails (VER-23)
    f = FoamFieldFile(path)
    if str(f.format) == "binary":
        # a header that is not a dictionary raises here, which the caller reports as not read
        _binary_as_read(cast(Any, f["FoamFile"]).get("arch"))
    values = np.asarray(f.internal_field, dtype=float)
    if shape == "vector":
        if values.shape == (3,):
            values = values.reshape(1, 3)
        return values if values.ndim == 2 and values.shape[1] == 3 else None
    values = np.atleast_1d(values)
    if shape == "any":
        return values if values.ndim in (1, 2) and values.size else None
    return values if values.ndim == 1 else None


#: A field file that is not there: a missing field. Any other error opening one (no permission,
#: an I/O error, a path outside a confinement) is a file the run wrote that was not read.
_ABSENT = (FileNotFoundError, IsADirectoryError, NotADirectoryError)


def _read_one(case: str, time: str, failed: list[str] | None = None) -> dict[str, np.ndarray]:
    """Every readable field in one case-shaped directory at one time. A field whose file exists
    and was not read (cut mid-write, a collated block, a binary layout not read, a file that
    could not be opened) is appended to `failed` (TRD VER-7b): the run wrote it, and "no fields
    were found" would be false."""
    out: dict[str, np.ndarray] = {}
    # VER-14: `reading` notes a field file once it has been read, parsed or not, and leaves out
    # one that could not be opened (absent, unreadable, purged), which is not listed.
    for name, shape in (*((s, "scalar") for s in _SCALARS), ("U", "vector")):
        path = _field_file(case, time, name)
        try:
            with reading(path):
                values = _internal(path, shape)
        except _ABSENT:          # not there: absent or purged, a missing field
            continue
        except Exception:  # noqa: BLE001 — there and not read: not opened, or not a field
            if failed is not None and name not in failed:
                failed.append(name)
            continue
        if values is not None:
            out[name] = values
        elif failed is not None and name not in failed:     # read: no field of that shape
            failed.append(name)                               # (a collated block)
    return out


def _concat(parts: list[dict[str, np.ndarray]]) -> dict[str, np.ndarray]:
    """Union the per-rank subdomains into one field set."""
    merged: dict[str, np.ndarray] = {}
    for name in set().union(*(p.keys() for p in parts)) if parts else ():
        arrays = [p[name] for p in parts if name in p and np.size(p[name])]
        if not arrays:
            continue
        try:
            merged[name] = np.concatenate(arrays, axis=0)
        except ValueError:  # ragged ranks — a partial write; drop the field
            continue
    return merged


class _NotRead(ValueError):
    """The boundary flux cannot be summed from what was read; the message says why."""


def _moving_mesh(case: str) -> str | None:
    """Why the mesh may move, from `constant/dynamicMeshDict`, or None for a fixed mesh. On a
    moving mesh the solver may write its flux relative to the mesh's motion, and the net flux
    through a moving boundary then balances the change of the domain's volume, which is not
    read, so it is not judged. ESI names the mesh type in `dynamicFvMesh` (`staticFvMesh` is a
    fixed mesh); OpenFOAM.org in `mover`, `topoChanger` and `refiner` sub-dictionaries. The one
    reading of it is `courant.case.motion.read_mesh_motion`, the case reader's too."""
    from courant.case.motion import read_mesh_motion

    motion = read_mesh_motion(case)
    if motion is None:
        return None
    if motion.by == "unreadable":
        return "constant/dynamicMeshDict could not be read, so whether the mesh moves is unknown"
    if motion.by == "dynamicFvMesh":
        return f"the mesh is dynamic (constant/dynamicMeshDict: dynamicFvMesh {motion.kind})"
    return f"the mesh is dynamic (constant/dynamicMeshDict: {motion.by})"


def _flux_sources(case: str) -> str | None:
    """Why the case's own sources may put flux into the domain, from its `fvModels` and
    `fvOptions` (`_SOURCE_FILES`), or None when every source it declares acts on momentum,
    energy or turbulence alone (`_NO_CONTINUITY_SOURCE`). With a mass, volume or phase-change
    source the boundary need not balance, steady or not, so it is not judged. A file that
    cannot be read is not guessed at. Each entry counts as declared: whether a fork honours an
    `active` switch is not read here."""
    from collections.abc import Mapping

    from foamlib import FoamFile

    from courant.case import foamguard

    for where, name in _SOURCE_FILES:
        path = _field_file(case, where, name)
        if not os.path.isfile(path):
            continue
        shown = os.path.relpath(path, case).replace(os.sep, "/")
        try:
            with reading(path):
                foamguard.check_path(path)
                d = FoamFile(path)
                declared = [(str(k), v.get("type")) for k, v in d.items()
                            if isinstance(v, Mapping)]      # `libs (...)` is not an entry
        except Exception:                                   # noqa: BLE001
            return (f"{shown} could not be read, so whether it declares a mass, volume or "
                    f"phase-change source is unknown")
        for key, kind in declared:
            if kind is None or str(kind) not in _NO_CONTINUITY_SOURCE:
                of = f"of type {kind}" if kind is not None else "with no type"
                return (f"{shown} declares {key}, {of}, which is not known to act on momentum, "
                        f"energy or turbulence alone: a mass, volume or phase-change source "
                        f"puts flux into the domain that its boundary does not carry, so the "
                        f"balance is not judged")
    return None


def _face_counts(case: str, time: str, shown: str) -> dict[str, int]:
    """Each patch's face count, from the mesh at `time` (`<time>/polyMesh/boundary`) or else
    `constant/polyMesh/boundary`: what a `uniform` value is multiplied by."""
    from courant.case.polymesh import read_boundary

    rel = f"{time}/polyMesh/boundary"
    if not os.path.isfile(os.path.join(case, rel)):
        rel = "constant/polyMesh/boundary"
    try:
        return {p.name: p.n for p in read_boundary(os.path.join(case, rel))}
    except Exception as exc:
        raise _NotRead(f"{shown} holds a uniform boundary value and {rel}, which says how many "
                       f"faces it covers, could not be read") from exc


def _boundary_flux(case: str, time: str) -> tuple[dict[str, float], FluxSource]:
    """The signed flux through each patch that bounds the domain, from `<time>/phi` (VER-18).
    Raises `_NotRead` with the reason when it cannot be summed as written."""
    from foamlib import FoamFieldFile

    from courant.case import foamguard

    path = _field_file(case, time, "phi")
    shown = os.path.relpath(path, case).replace(os.sep, "/")
    if not os.path.isfile(path):
        if os.path.lexists(path):       # there, and not a regular file (a FIFO): never opened
            raise _NotRead(f"{shown} is not a regular file, so the face flux was not read")
        raise _NotRead(f"no {time}/phi (the face flux at the latest time) was found")
    try:
        with reading(path):
            foamguard.check_path(path)
            f = FoamFieldFile(path)
            if str(f.format) != "ascii":
                raise _NotRead(f"{shown} is written {f.format}; only an ASCII phi is read")
            cls = str(cast(Any, f["FoamFile"]).get("class", ""))  # not a dict: `could not be read`
            if cls != "surfaceScalarField":
                raise _NotRead(f"{shown} is a {cls or 'file of no class'}, not a face flux")
            try:
                dims = tuple(float(x) for x in f.dimensions)
            except (TypeError, ValueError):
                dims = ()
            kind = _FLUX_KINDS.get(dims)
            if kind is None:
                raise _NotRead(f"{shown} has dimensions {list(dims) or 'none'}: neither a mass "
                               f"flux nor a volume flux")
            internal = np.abs(np.atleast_1d(np.asarray(f.internal_field, dtype=float)))
            patches: dict[str, dict[str, Any]] = {
                str(k): dict(cast(Any, v)) for k, v in f.boundary_field.items()}
    except _NotRead:
        raise
    except Exception as exc:
        raise _NotRead(f"{shown} could not be read") from exc

    net: dict[str, float] = {}
    inflow = outflow = 0.0
    largest = float(internal.max(initial=0.0))
    counts: dict[str, int] | None = None
    for name, patch in patches.items():
        ptype = str(patch.get("type", ""))
        if ptype == "empty" or any(c in ptype.lower() for c in _COUPLED):
            continue
        if ptype == "overset":
            raise _NotRead(f"patch {name} of {shown} is overset: flux passes between the meshes "
                           f"through interpolated cells, so the boundary is not a balance")
        raw = patch.get("value")
        try:
            if raw is None:                             # asarray(None) would be a nan
                raise ValueError("no value")
            values = np.asarray(raw, dtype=float)
        except (TypeError, ValueError) as exc:
            raise _NotRead(f"patch {name} of {shown} holds no flux values") from exc
        if values.ndim == 0:                            # `uniform v`: v on each of n faces
            v, n = float(values), 0
            if v != 0.0:
                counts = counts if counts is not None else _face_counts(case, time, shown)
                n = counts.get(name, -1)
                if n < 0:
                    raise _NotRead(f"patch {name} of {shown} has no face count in the mesh's "
                                   f"boundary file")
            # Arithmetic, not `np.full(n, v)`: a boundary file's count is text, and a count of
            # 10**12 must not become an allocation.
            total = v * n
            net[name] = total
            inflow += max(-total, 0.0)
            outflow += max(total, 0.0)
            largest = max(largest, abs(v) if n else 0.0)
            continue
        if values.ndim != 1:
            raise _NotRead(f"patch {name} of {shown} does not hold one flux per face")
        net[name] = float(values.sum())
        inflow += float(-values[values < 0].sum())
        outflow += float(values[values > 0].sum())
        largest = max(largest, float(np.abs(values).max(initial=0.0)))
    if not net:
        raise _NotRead(f"every patch of {shown} is empty or coupled: no face of it bounds the "
                       f"domain")
    return net, FluxSource(file=shown, kind=kind, inflow=inflow, outflow=outflow, largest=largest)


def after(time: str | float, last: float) -> bool:
    """Whether a time directory is later than the log's last time step (TRD VER-7b): later, and
    not the same time by the one rule conformance compares times with
    (`courant.spec.as_run._same_time`)."""
    from courant.spec.as_run import _same_time

    t = float(time)
    return t > last and not _same_time(t, last)


def _ranks(procs: list[str], time: str) -> tuple[dict[str, np.ndarray], tuple[str, ...],
                                                 tuple[tuple[str, int, int], ...]]:
    """The fields of every rank at `time`, unioned (`_concat`), with what was not read whole:
    (the fields, the names no rank read and one or more could not, (name, ranks read, ranks)
    for a field some ranks read and others did not). The checks run on the ranks read, so a
    sentence that says they were not run would be false (TRD VER-7b)."""
    parts: list[dict[str, np.ndarray]] = []
    failed: set[str] = set()
    for p in procs:
        failed_here: list[str] = []
        parts.append(_read_one(p, time, failed_here))
        failed.update(failed_here)
    merged = _concat(parts)
    on = {n: sum(1 for part in parts if n in part and np.size(part[n])) for n in merged}
    partial = tuple((n, on[n], len(parts)) for n in sorted(merged) if on[n] < len(parts))
    unread = tuple(n for n in (*_SCALARS, "U") if n in failed and n not in merged)
    return merged, unread, partial


#: The subdirectories of a time directory that are never a region's: what the solver and its
#: function objects write beside the fields of one region (`uniform/`: the time, function-object
#: state; `polyMesh/`: a moving or changing mesh; `lagrangian/`: clouds; `finite-area/` and
#: `faMesh/`: area fields; `expressions/`: the expression function objects' stored results,
#: `exprResultGlobals`).
NOT_REGIONS = frozenset({"uniform", "polyMesh", "lagrangian", "finite-area", "faMesh",
                         "expressions"})
#: The header of a field file: a FoamFile whose class is a volume, surface or point field
#: (`volScalarField`, `surfaceScalarField`, `pointVectorField`, ...).
_FIELD_CLASS = re.compile(rb"\bclass\s+(?:vol|surface|point)\w*Field\s*;")
#: How much of a file is read to see its header.
_HEADER_BYTES = 4096


def _holds_a_field(where: str) -> bool:
    """Whether the directory `where` holds a field file (`_FIELD_CLASS` in the first
    `_HEADER_BYTES` of a file, plain or gzipped, in name order, stopping at the first). Each
    header is read through `reads.reading` (the one way a reader opens a case file: confined,
    MCP-3; a regular file only; noted in the manifest once its bytes are read, VER-14), so the
    files whose bytes decide whether a directory is a region are listed as read (the third
    review of 0.8.0, C3, C4). A file that cannot be read, or does not inflate, holds no field,
    and never costs the run its field reading (every exception caught per file, as
    `_read_one` does; C5)."""
    import gzip

    try:
        names = sorted(e.name for e in os.scandir(where)
                       if e.is_file() and not e.name.startswith("."))
    except OSError:
        return False
    for name in names:
        path = plain_or_gz(os.path.join(where, name))
        try:
            with reading(path):
                opener = gzip.open if path.endswith(".gz") else open
                with opener(path, "rb") as fh:
                    head = fh.read(_HEADER_BYTES)
        except Exception:                               # noqa: BLE001, S112 - holds no field
            continue
        if _FIELD_CLASS.search(head):
            return True
    return False


def _named_regions(case: str) -> frozenset[str] | None:
    """The regions `constant/regionProperties` names, read whole by its one reader
    (`_foam_reader.read_region_properties`), or None when the case has no such file or it
    cannot be read whole (a `#include`, a `$macro`)."""
    from courant.case._foam_reader import read_region_properties

    try:
        kinds = read_region_properties(case)
    except (OSError, ValueError):
        return None
    if not kinds:
        return None
    return frozenset(r for listed in kinds.values() for r in listed)


def _region_dirs(case: str, time: str | None,
                 regions_from: str | None = None) -> list[tuple[str, str, list[str]]]:
    """The one listing of a time's region directories: (region, its directory, the names of the
    files in it, sorted) for each, as `region_files` says which they are. [] for no time, a time
    of 0, a directory that cannot be listed or one a confinement refuses."""
    if time is None:
        return []
    try:
        if float(time) <= 0.0:
            return []
    except ValueError:
        return []
    root = os.path.join(case, time)
    if not may_read(root):
        return []
    try:
        regions = sorted(e.name for e in os.scandir(root)
                         if e.is_dir() and e.name not in NOT_REGIONS
                         and not e.name.startswith("."))
    except OSError:
        return []
    named = _named_regions(regions_from or case)
    out: list[tuple[str, str, list[str]]] = []
    for region in regions:
        where = os.path.join(root, region)
        if not may_read(where):         # MCP-3: a region linked out of the roots is not listed
            continue
        if (region not in named) if named is not None else not _holds_a_field(where):
            continue
        try:
            names = sorted(e.name for e in os.scandir(where)
                           if e.is_file() and not e.name.startswith("."))
        except OSError:
            continue
        out.append((region, where, names))
    return out


#: How a region file not on disk is named (`_read_regions`): a region `constant/regionProperties`
#: names with no directory at the time read, or a field it started with that it did not write.
NOT_WRITTEN = " (not written)"


def region_order(names) -> tuple[str, ...]:
    """Region file names (`<time>/<region>/<name>`) in the one listing's order: by region, then
    by name (`_region_dirs` sorts both)."""
    return tuple(sorted(names, key=lambda n: n.split("/")))


def _started_with(case: str, time: str, region: str) -> str | None:
    """The directory a region's fields started from: `<first time>/<region>/` of `case`, the
    earliest numeric time directory before `time` (`0/` as a case is run). None when there is
    none, or a confinement refuses it (MCP-3)."""
    for t in _numeric_time_dirs(case):
        try:
            if float(t) >= float(time):
                return None
        except ValueError:
            continue
        where = os.path.join(case, t, region)
        return where if may_read(where) and os.path.isdir(where) else None
    return None


def _read_regions(case: str, time: str, *, regions_from: str | None = None,
                  laminar: bool = False, solid: frozenset[str] = frozenset()
                  ) -> tuple[dict[str, dict[str, np.ndarray]], tuple[str, ...], tuple[str, ...]]:
    """TRD VER-30 (P-REGION-FIELDS, behind `reader.rm40_gaps`): every file of each region at
    `time` (`_region_dirs`, the one listing), read per region and never merged with another
    region's, each by the one field-file reader (`_internal`, "any" shape) through
    `reads.reading` (confined, MCP-3; noted in the manifest, VER-14). One file per field, the one
    OpenFOAM opens (its `isFile`, a regular file): a `T.gz` beside a regular `T` is not read, nor
    named; beside a `T` that is not a regular file (a FIFO, a directory) the `T.gz` is read
    (T-REL-REVIEW reader-2).

    Returns ({region: {field: values}}, the files not read, the files read), each as
    `region_files` names them, in its order (`region_order`). Not read: a file that does not
    parse as a field; a region `constant/regionProperties` names (read whole, `_named_regions`)
    with no directory at `time`, named `<time>/<region>/ (not written)`; and a field the
    plausibility check bounds (`PlausibilityCheck.BOUNDED`) which the region started with
    (`_started_with`) and `time` lacks, named `<time>/<region>/<field> (not written)` (the review
    of T-GATE-READERS-1, major 4: a region is read whole only when what it holds was read, and
    the regions the case names are all there). Whether a check judged the files read is the
    pipeline's to say (`pipeline._regions_unread`). Read-only (TST-4).

    With `laminar` (`reader.region_written`, TRD VER-37, behind `--checks next`): a region whose
    own turbulence dictionary is read whole as laminar (`fingerprint.region_is_laminar`, asked of
    `regions_from`'s `constant/<region>/`, and only when one would be named) is not held for
    `LAMINAR_UNWRITTEN`; `T` and every field of a region not read so are held as before. When
    `case` is a rank (`regions_from` the case), a field's start is the rank's own first time
    (`processor<N>/0/<region>/`, what that rank's solver read), else the case's.

    With `solid` (`reader.region_solid`, TRD VER-45, behind `--checks next`; `solid_regions`): a
    region in it is not held for `LAMINAR_UNWRITTEN` either, since a solid builds no turbulence
    model. Only fields not on disk are set aside: a file there that does not parse, and `T`,
    are held as before."""
    from courant.case.fingerprint import region_is_laminar
    from courant.verification.checks import PlausibilityCheck

    read: dict[str, dict[str, np.ndarray]] = {}
    unread: list[str] = []
    done: list[str] = []
    try:
        if time is None or float(time) <= 0.0:
            return read, (), ()
    except ValueError:
        return read, (), ()
    root = regions_from or case
    listed = _region_dirs(case, time, regions_from)
    named = _named_regions(root) or frozenset()
    unread += [f"{time}/{r}/{NOT_WRITTEN}" for r in sorted(named - {r for r, _, _ in listed})]
    for region, where, names in listed:
        fields: dict[str, np.ndarray] = {}
        regular = set(names)            # `_region_dirs` lists regular files only
        for name in names:
            path = os.path.join(where, name)
            if name.endswith(".gz") and name.removesuffix(".gz") in regular:
                continue                # OpenFOAM opens the plain file beside it (T-REL-REVIEW)
            try:
                with reading(path):
                    values = _internal(path, "any")
            except Exception:  # noqa: BLE001 — there and not read: named, never guessed
                values = None
            if values is None:
                unread.append(f"{time}/{region}/{name}")
                continue
            fields[name.removesuffix(".gz")] = values
            done.append(f"{time}/{region}/{name}")
        start = (_started_with(case, time, region) if case != root else None) or \
            _started_with(root, time, region)
        on_disk = {n.removesuffix(".gz") for n in names}
        owed = [n for n in PlausibilityCheck.BOUNDED
                if start is not None and n not in on_disk
                and os.path.exists(plain_or_gz(os.path.join(start, n)))]
        if any(n in LAMINAR_UNWRITTEN for n in owed) and (
                region in solid or (laminar and region_is_laminar(root, region))):
            owed = [n for n in owed if n not in LAMINAR_UNWRITTEN]
        unread += [f"{time}/{region}/{n}{NOT_WRITTEN}" for n in owed]
        if fields:
            read[region] = fields
    return read, region_order(unread), region_order(done)


def _read_rank_regions(case_dir: str, procs: list[str], time: str, *, laminar: bool = False,
                       solid: frozenset[str] = frozenset()
                       ) -> tuple[dict[str, dict[str, np.ndarray]], tuple[str, ...],
                                  tuple[str, ...]]:
    """TRD VER-37 (`reader.region_written`, behind `--checks next`): an unreconstructed run's
    region files at `time`, read from every rank (`procs`, `processor_dirs`), each rank as
    `_read_regions` reads a case (the regions `case_dir`'s `constant/regionProperties` names,
    `laminar` and `solid` as there), its names labelled with the rank (`_rank_label`: `processor1/3000/air/
    T.gz`). Each region's fields are the ranks' values joined in rank order (`_concat`), never
    another region's. Any rank not read stays named: a file that does not parse, a region or a
    bounded field `_read_regions` names `(not written)`, and, against the other ranks, a region
    another rank holds that this one does not (`<rank><time>/<region>/ (not written)`) or a field
    another rank wrote in a region this one holds (`<rank><time>/<region>/<field> (not
    written)`); a field whose ranks' values cannot be joined is named on every rank. Returns
    what `_read_regions` returns. Read-only (TST-4)."""
    per_rank: list[tuple[str, dict[str, dict[str, np.ndarray]], tuple[str, ...],
                         tuple[str, ...]]] = []
    for proc in procs:
        read, unread, done = _read_regions(proc, time, regions_from=case_dir, laminar=laminar,
                                           solid=solid)
        per_rank.append((_rank_label(case_dir, proc), read, unread, done))

    def held(names) -> dict[str, set[str]]:
        """{region: the fields named} from `<time>/<region>/<name>` names; a region named
        `(not written)` whole holds the empty name."""
        out: dict[str, set[str]] = {}
        for n in names:
            _t, region, name = n.split("/", 2)
            out.setdefault(region, set()).add(name.removesuffix(NOT_WRITTEN).removesuffix(".gz"))
        return out

    seen = [held((*unread, *done)) for _, _, unread, done in per_rank]
    every: dict[str, set[str]] = {}
    for rank in seen:
        for region, names in rank.items():
            every.setdefault(region, set()).update(n for n in names if n)
    unread_all: list[str] = []
    done_all: list[str] = []
    for (label, _read, unread, done), rank in zip(per_rank, seen):
        unread_all += [f"{label}{n}" for n in unread]
        done_all += [f"{label}{n}" for n in done]
        for region in sorted(every):
            if region not in rank:
                unread_all.append(f"{label}{time}/{region}/{NOT_WRITTEN}")
            elif "" not in rank[region]:
                unread_all += [f"{label}{time}/{region}/{n}{NOT_WRITTEN}"
                               for n in sorted(every[region] - rank[region])]
    merged: dict[str, dict[str, np.ndarray]] = {}
    for region in sorted(every):
        parts = [read.get(region, {}) for _, read, _, _ in per_rank]
        fields = _concat(parts)
        dropped = {n for part in parts for n in part} - set(fields)
        if dropped:                     # ragged ranks: read, and not joined, so not judged
            moved = [n for n in done_all if n.split("/")[-2] == region
                     and n.split("/")[-1].removesuffix(".gz") in dropped]
            done_all = [n for n in done_all if n not in moved]
            unread_all += moved
        if fields:
            merged[region] = fields
    return merged, region_order(unread_all), region_order(done_all)


#: The fields a region whose turbulence dictionary is read whole as laminar does not write (TRD
#: VER-37): v2406's laminar models build `k` and `epsilon` as unregistered temporaries
#: (laminarModel.C, `IOobject::NO_REGISTER`) and no `omega` field.
LAMINAR_UNWRITTEN = frozenset({"k", "epsilon", "omega"})

#: The line v2406's chtMultiRegionFoam and chtMultiRegionSimpleFoam print as each solid region's
#: fields are built (solid/createSolidFields.H): `*** Reading solid mesh thermophysical properties
#: for region plate` (cht_plate's real log, line 72). A solid builds solidThermo, radiation,
#: fvOptions and betav there, and no turbulence model (TRD VER-45).
SOLID_MESH = re.compile(
    r"^\*\*\* Reading solid mesh thermophysical properties for region (\S+)[ \t]*\r?$",
    re.MULTILINE)


def solid_regions(case: str, log_text: str | None) -> frozenset[str]:
    """TRD VER-45 (`reader.region_solid`, behind `--checks next`): the regions that owe no
    turbulence field because they are solids, each named so by two facts: `constant/
    regionProperties`, read whole by its one reader (`_foam_reader.read_region_properties`),
    lists it under `solid`, and the log prints `SOLID_MESH` for it (the solver built it as a
    solid). Empty when either is missing: no log or no such line, no such file, or one that
    cannot be read whole (a `#include`, a `$macro`). regionProperties is opened only when the log
    names a solid, so a log naming none reads nothing more. Read-only (TST-4)."""
    from courant.case._foam_reader import read_region_properties

    logged = frozenset(SOLID_MESH.findall(log_text or ""))
    if not logged:
        return frozenset()
    try:
        kinds = read_region_properties(case) or {}
    except (OSError, ValueError):
        return frozenset()
    return logged & frozenset(kinds.get("solid", ()))


def region_start(case: str, time: str | None, region: str, name: str
                 ) -> tuple[tuple[str, ...], np.ndarray] | None:
    """TRD VER-45 as amended 18 Dec 2026 (T-CHT-SOLID-T, the review's major): the values of
    the field `name` a region's solver started from, as it read them. On a decomposed run, each
    rank's own start (`_started_with` of `processor<N>`: `processor<N>/0/<region>/<name>`), every
    value of the ranks read, flattened in rank order; when no rank holds one (a serial run, or ranks
    cut away), the case's (`_started_with` of the case: `0/<region>/<name>`). The start is the
    earliest time directory before `time`, as `_read_regions` finds it.

    Returns (the files read, named from the case: `0/heater/T`, `processor1/0/heater/T`; the
    values, one row for a `uniform` field), or None when none was read: no `time`, no start
    before it, no such file, a file that does not parse as a field. Each file is read by the
    one field-file reader (`_internal`, "any") through `reads.reading` (confined, MCP-3; noted in
    the manifest, VER-14). Read-only (TST-4)."""
    if time is None:
        return None

    def one(root: str) -> tuple[str, np.ndarray] | None:
        start = _started_with(root, time, region)
        if start is None:
            return None
        path = plain_or_gz(os.path.join(start, name))
        try:
            with reading(path):
                values = _internal(path, "any")
        except Exception:  # noqa: BLE001 — absent, or there and not read: no start read
            return None
        if values is None:
            return None
        return os.path.relpath(path, case).replace(os.sep, "/"), values

    ranks = [got for got in (one(p) for p in processor_dirs(case)) if got is not None]
    if ranks:                           # every value of every rank read, flattened: the values
        return (tuple(f for f, _ in ranks),     # are judged one by one, never joined as a field
                np.concatenate([np.ravel(values) for _, values in ranks]))
    got = one(case)
    return ((got[0],), got[1]) if got is not None else None


def region_files(case: str, time: str | None, *, label: str = "",
                 regions_from: str | None = None) -> tuple[str, ...]:
    """The files the run wrote under `<time>/<region>/`, as `<label><time>/<region>/<name>`,
    sorted, for each region's subdirectory of the time directory, never one `NOT_REGIONS` names
    (or a dot name). Which subdirectories are regions' is read off the case, not off
    `CaseConfig.regions` (the review of 0.8.0, C1: that is empty when the solver is not on the
    multi-region list, or the file is not read whole): those `constant/regionProperties` names
    when its one reader reads it whole (`_named_regions`), whatever the solver; otherwise (no
    such file, or a `#include` or `$macro` in it) each subdirectory that holds a field file
    (`_holds_a_field`: a vol, surface or point field's header), so a function object's storage
    (`expressions/exprResultGlobals`) is no region (the re-judging of RRD RM-40's kept tutorials:
    rhoSimpleFoam/squareBend). `label` is the directory's path from the case (`processor0/`
    when the ranks are read); `case` holds the time directory, and `regions_from` the
    `constant/` that names the regions (the case itself, also for a rank's time).

    The internal-field reader (`_read_one`) reads a time directory's own files, never a
    region's; behind `reader.rm40_gaps` `_read_regions` reads them (VER-30), from the same
    listing (`_region_dirs`). Another check may judge on some of these (`conservation.energy.
    flow`, an open region's `phi`, `T` and `U`, VER-22 (c)), so this is what the run wrote there,
    not what was left unread: `courant.verify.pipeline._regions_unread` subtracts the files a
    judged heat balance names (`Balance.files`), not the manifest's notes, before the reading
    check's item (e) names the rest. Nothing for a time of 0 (rule 2: `0/` is not the result), a
    directory that cannot be listed, or one a confinement refuses (MCP-3: listed, so confined
    like a read, as `_numeric_time_dirs`)."""
    return tuple(f"{label}{time}/{region}/{name}"
                 for region, _, names in _region_dirs(case, time, regions_from)
                 for name in names)


def _rank_label(case_dir: str, rank: str) -> str:
    """`processor0/` (or the collated directory's name): where the ranks' files are, from the
    case, so a rank's region file is named as the manifest names a read (VER-14)."""
    return os.path.relpath(rank, case_dir).replace(os.sep, "/") + "/"


def read_fields(case_dir: str, time: str | None = None, *, fluxes: bool = False,
                until: float | None = None, regions: bool = True,
                region_fields: bool = False, as_written: bool = False,
                solid_log: str | None = None) -> FieldData:
    """The solution at the latest time (or `time`). With `until`, the log's last time step (TRD
    VER-7b; only `courant verify --checks next` passes it, GATE-13): a time directory later than
    it is not the run the log records, so it is not read (`after_log` names it), and the ranks
    are read when they went further than a root reconstructed partway (`reconstructPar -time`).
    Without it the choice is v0.5.0's, and `later_ranks` says when the ranks went further.

    With `fluxes`, also the boundary flux from the `phi` of the time read (TRD VER-18): only
    `courant verify --checks next` asks for it (GATE-13), so under the default `phi` is not
    opened and the manifest is v0.5.0's.

    `regions_unread` lists the files the run wrote under the time read's region directories
    (`region_files`), which the internal-field reader here does not read; with `regions` False
    nothing is listed and nothing is opened for it (`constant/regionProperties` is not read, so
    a mode with no reading check keeps its manifest).

    With `region_fields` (`reader.rm40_gaps`, TRD VER-30, P-REGION-FIELDS; behind `--checks
    next`), and `regions`, each region's files at the time read are read too (`_read_regions`),
    per region, into `regions` (the files in `regions_read`), and `regions_unread` lists those
    that did not parse and those not written (`_read_regions`). Only a
    serial or reconstructed case: a decomposed run's region files are listed as before (asks
    more, never less).

    With `as_written` too (`reader.region_written`, TRD VER-37; behind `--checks next`), the
    regions are read as their solvers write them: a laminar region owes no `k`, `epsilon` or
    `omega` (`_read_regions(laminar=True)`), and a decomposed run's region files are read from
    every rank (`_read_rank_regions`), any rank not read named.

    With `solid_log`, the run's log (`reader.region_solid`, TRD VER-45; behind `--checks next`),
    wherever the regions' fields are read a region `solid_regions` names solid owes no `k`,
    `epsilon` or `omega`. None (the default) reads nothing for it."""
    procs = processor_dirs(case_dir)
    root_times = _numeric_time_dirs(case_dir)
    # Rank 0's clock: every rank writes the same times.
    proc_times = _numeric_time_dirs(procs[0]) if procs else []
    after_log: tuple[str, ...] = ()
    if until is not None:
        after_log = tuple(sorted({t for t in (*root_times, *proc_times) if after(t, until)},
                                 key=float))
        root_times = [t for t in root_times if not after(t, until)]
        proc_times = [t for t in proc_times if not after(t, until)]
    solved_at_root = [t for t in root_times if float(t) > 0.0]
    ranks_ahead = bool(solved_at_root and proc_times
                       and float(proc_times[-1]) > float(solved_at_root[-1]))

    internal: dict[str, np.ndarray] = {}
    unread: list[str] | tuple[str, ...] = []
    partial: tuple[tuple[str, int, int], ...] = ()
    latest = time
    later_ranks = None
    from_ranks = False

    if (solved_at_root or not procs) and not (until is not None and ranks_ahead):
        # Serial, or a parallel case the engineer has already reconstructed.
        latest = time or (root_times[-1] if root_times else None)
        if latest is not None and (solved_at_root or not procs):
            internal = _read_one(case_dir, latest, unread)
        if ranks_ahead and time is None:
            later_ranks = proc_times[-1]
    else:
        # Decomposed and not reconstructed (or, with `until`, reconstructed short of where the
        # ranks went): the answer is in the ranks.
        from_ranks = True
        latest = time or (proc_times[-1] if proc_times else None)
        if latest is not None and float(latest) > 0.0:
            internal, unread, partial = _ranks(procs, latest)

    # Rule 2. Reading `0/` and calling it the result is how a diverged run gets
    # told its fields are plausible.
    if latest is None or float(latest) <= 0.0:
        return FieldData(time=0.0, internal={}, nu=None, inlet_speed=None, after_log=after_log)

    # nu is not read here: it is the case reader's (`CaseConfig.transport`, `fields.case_nu`),
    # which the caller that holds the configuration sets (`courant.verify.pipeline._fields`,
    # `FieldData.from_case`). A second reader of it, `FoamFile(...)["nu"]`, read a nu written as
    # `$nuVal` as None where the case reader read 0.5 under --checks next (T-VER3B-ONE).
    nu = None

    inlet_speed = None
    if "U" in internal:
        u = internal["U"]
        mag = np.linalg.norm(u, axis=1) if u.ndim == 2 else np.abs(u)
        if mag.size:
            inlet_speed = float(np.percentile(mag, 95))

    patch_fluxes: dict[str, float] = {}
    source = note = None
    if fluxes:
        if from_ranks:                  # the fields were read from processor*/
            done = ("was not reconstructed" if not solved_at_root
                    else "was reconstructed only partway")
            note = (f"the run is decomposed and {done}: its face flux is split "
                    "across processor*/, and is not read")
        else:
            note = _moving_mesh(case_dir) or _flux_sources(case_dir)
            if note is None:
                try:
                    patch_fluxes, source = _boundary_flux(case_dir, latest)
                except _NotRead as exc:
                    note = str(exc)

    try:
        t = float(latest)
    except ValueError:
        t = 0.0
    by_region: dict[str, dict[str, np.ndarray]] = {}
    regions_read: tuple[str, ...] = ()
    if not regions:
        regions_unread: tuple[str, ...] = ()
    elif region_fields and not from_ranks:
        by_region, regions_unread, regions_read = _read_regions(
            case_dir, latest, regions_from=case_dir, laminar=as_written,
            solid=solid_regions(case_dir, solid_log) if solid_log is not None else frozenset())
    elif region_fields and as_written:
        by_region, regions_unread, regions_read = _read_rank_regions(
            case_dir, procs, latest, laminar=True,
            solid=solid_regions(case_dir, solid_log) if solid_log is not None else frozenset())
    else:
        regions_unread = region_files(
            procs[0] if from_ranks else case_dir, latest,
            label=_rank_label(case_dir, procs[0]) if from_ranks else "", regions_from=case_dir)
    return FieldData(time=t, internal=internal, nu=nu, inlet_speed=inlet_speed,
                     patch_fluxes=patch_fluxes, flux_source=source, flux_note=note,
                     source_time=latest, unread=tuple(unread), partial=partial,
                     later_ranks=later_ranks, after_log=after_log,
                     regions_unread=regions_unread, regions=by_region,
                     regions_read=regions_read)
