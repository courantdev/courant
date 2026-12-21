"""The area Courant number of a finite-area-only solver's run, computed from the case (TRD APL-17
as amended 18 Dec 2026, T-FA-EQUATIONS, behind `--checks next`'s `fa.equations`).

v2406's surfactantFoam and sphereSurfactantFoam print no Courant number: their loop prints
`Time =`, the `Cs` solve and the surfactant mass (`surfactantFoam.C`, `sphereSurfactantFoam.C`),
so a run whose time step is ten times the tutorial's was accepted with its time step never
judged (RRD RM-45 part A). Their edge flux is fixed before the loop and never changes
(`createFaFields.H`: `phis = linearEdgeInterpolate(Us) & aMesh.Le()`), and their step is
controlDict's (no `setDeltaT`), so the number each step would print is the flux's over the step:
it can be computed from the case, and is, here.

**The number** is CourantNo.H's, on the area faces: half the sum of a face's edge fluxes'
magnitudes over its area, the largest over the faces, times the step
(`0.5*gMax(sumPhi/V)*deltaT`, with `S` for `V`), and its mean `0.5*gSum(sumPhi)/gSum(S)*deltaT`.
That is the number the volume rule's bar of 1 is a bar on (`cfl.max`, VER-13), so a finite-area
step is judged by the volume run's rule and bar. (liquidFilmFoam's own print,
surfaceCourantNo.H, takes `max(deltaCoeffs*|phis|/magLe)` over the edge field, boundary edges
included at half a cell: 2 on the healthy planeTransport tutorial, whose cell number is 1.)
Each value is rounded as `Info` prints a scalar, to 6 significant digits (`as_printed`), so a
number computed as 1.0000000000000002 is judged as the 1 a solver would print.

**What the solver reads**, each from v2406's sources (identical on v2412, v2512 and v2606):
- the mesh: the one the solver read (`courant.case.mesh.solver_mesh`, the one rule). Only a
  serial run's `constant/polyMesh` is read here: a parallel run read its `processor<N>/` ranks,
  whose area meshes meet at processor edges this reader does not build, and a mesh the rule
  cannot name, or one at a time directory, is not read; the number is then not computed (and
  owed). Every mesh file is held to the mesh reader's cost bounds before anything is parsed
  (`mesh._over_bounds`: `POLYMESH_MAX_BYTES`, the owner header's `POLYMESH_MAX_FACES`; the faces
  list's own count, `read_faces(max_faces=...)`), and every other file it reads to
  `POLYMESH_MAX_BYTES`;
- the area faces: `constant/finite-area/faMesh/faceLabels` (`faMesh.C`, MUST_READ; polyMesh face
  labels). Where the case holds none (a case trimmed after its run), the faces `makeFaMesh`
  selects from `system/finite-area/faMeshDefinition` (`faMesh.C`'s `selectPatchFaces`: every
  face of each polyMesh patch `polyMeshPatches` names, in patch order); a name or pattern that
  matches no patch's name (a patch group, which this reader does not read) leaves the number
  uncomputed;
- the face centres and areas: the polyMesh faces' own (`faMesh::calcFaceCentres` takes the
  polyMesh's; `polymesh.face_geometry`, the one construction);
- `Le`: the edge vector crossed with the edge's area normal, of the edge's length
  (`faMeshDemandDrivenData.C`, `calcLeVector`); the edge's area normal is taken as the mean of
  its two faces' unit normals (v2406 interpolates point normals; on a flat area mesh they agree,
  on a curved one they differ in the second order of the angle between the faces);
- the edge velocity: `linearEdgeInterpolate`, the owner's weight `lEN/(lPE + lEN)`
  (`edgeInterpolation::makeWeights`); on a boundary edge, bounded from above by its own patch:
  the larger of its face's own velocity (a `zeroGradient` patch's value) and each `value` its
  faPatch's `Us` entry writes where v2406 takes `value` as the patch field (fixedValue,
  calculated and the like; `_VALUE_READ` and the sets beside it); a type whose patch value comes
  from other entries (edgeNormalFixedValue, fixedGradient, mixed, ...) leaves the number
  uncomputed. A boundary edge's faPatch is found as v2406's faBoundary names it,
  by the polyMesh patch of the one other boundary face on the edge (`ngbPolyPatchIndex`, or
  faMeshDefinition's `neighbourPolyPatch` where the case holds no faBoundary); two faPatches on
  one polyMesh patch (planeTransport's inlet1 and inlet2) bound its edges by both, which can only
  raise the number. Each polyMesh patch's edges must number what faBoundary's `edgeLabels` say;
  an edge that borders no one other boundary face, or whose patch no faPatch names, leaves the
  number uncomputed;
- `Us`: surfactantFoam reads it `MUST_READ` from the start time's `finite-area/` (`Us`, an
  `areaVectorField` in the faMesh's registry); sphereSurfactantFoam builds it from the area
  centres (`Uinf` 1: `Us.x = 0.25*(3 + x^2/|R|^2) - 1`, `Us.y = 0.25*x*y/|R|^2`,
  `Us.z = 0.25*x*z/|R|^2`, its normal component removed). liquidFilmFoam solves its `Us`, prints
  its own Courant number, and is not computed here. A faPatch's entry is the case reader's one
  reading of it (`_foam_reader.resolved_entries`, v2406's `GeometricBoundaryField::readField`
  order: its own name, its groups (`inGroups` and the one its type puts it in,
  `_foam_reader.type_groups`), `empty` for an empty faPatch, then the patterns;
  `#includeEtc "caseDicts/setConstraintTypes"` as its entries, `SET_CONSTRAINT_TYPES`); where a
  pattern tried before the one found cannot be evaluated, each such pattern's entry bounds the
  patch too, an upper bound. Any other directive or `$name` merge anywhere in the file (at its
  top level, in `boundaryField`, inside a patch's entry: v2406 merges each in order, so it may
  write over a patch's `value`), a `boundaryField` key written twice, a value this reader cannot
  read, or a faPatch no entry reaches leaves the number uncomputed;
- the start time: the codebase's one rule (`spec.as_run.AsRun.start`): the log's first
  `Create mesh for time = <t>` (createMesh.H, `runTime.timeName()`; a later one is another
  application's, foamToVTK's after the run), else controlDict's `startFrom` and `startTime`; the
  directory the solver read `Us` from;
- the mesh files binary or ascii (`binary=True`, FLD-7), as the other solver-mesh readers read
  them; a coupled faPatch (cyclic, processor, ...) leaves the number uncomputed: its edges' flux
  comes from faces on both sides, which this reader does not pair;
- the step: the largest the run records (`run_step`): controlDict's `deltaT`
  (`CaseConfig.delta_t`), every written `<time>/uniform/time`'s `deltaT` (v2406's
  `Time::setControls` takes the start time's on a restart under `adjustTimeStep yes`, and
  controlDict may be edited after the run), and the log's own step (`log_step`: the largest
  of each step less one unit of the coarser printed place of its two times, and the mean of
  its steps less the rounding of the first and last, never more than the largest step taken);
  every step is taken over it (`with_area_courant`).

**Steady.** Whether the area march is declared steady (no time step to judge) is read from
`system/finite-area/faSchemes` by the case reader's own rule for `fvSchemes`
(`_foam_reader.area_march_declared_steady`: `ddtSchemes`' default and every other entry
steadyState, the file read whole), set by the pipeline on `CaseConfig.area_ddt_steady` and
answered by `checkers.declares_steady`, the one question `steady_courant` and the reading check
ask.

**The bar.** `cfl.max` judges the computed series against `courant_limit(fixed_step=True)`,
the stability limit of 1, whatever controlDict's `adjustTimeStep`/`maxCo` and fvSolution's
`nOuterCorrectors` say, where the solver reads none of them (`checkers.area_fixed_step`,
`solvers.honours_adjust_time_step`). Where the log prints a Courant number too (v2406's
surfactantFoam prints none, so a printed line is not the solver's), both series are judged and
the worse `cfl.max` kept.

**Computed, not printed.** The series goes to `cfl.max` alone (`CheckContext.computed_courant`,
`pipeline._area_courant`, which turns any exception of the computation into "not computed"); it
is not set on the run's events, so no other reader of a Courant
number (`physics.laminar_unstable`'s Courant condition, `convergence.residual` and its bar, the
reading check, the coverage) reads anything the switch did not add: the switch can lower a
verdict and never raise one (GATE-26). The series is constant from the first step (the flux is
fixed and so is the step), so it says nothing about the initial field or a climb:
`cfl.absurd_at_start` and `cfl.climbing` do not judge it.

**Unreadable.** A file that is there and cannot be read whole (cut short, corrupt, nested too
deep, not of the shape read: `UNREAD`; a `.gz` that does not inflate is a `ValueError` by the mesh
reader's one rule, `polymesh.inflating`) leaves the number uncomputed, so the time step is owed:
insufficient, never a traceback.

Deterministic and read-only. Each file is noted for the verdict's manifest once read (VER-14).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

#: The finite-area-only solvers whose velocity the case writes and the solver reads at its start
#: time (`createFaFields.H`: `Us` MUST_READ), and those that build it from the area mesh alone
#: (`OWN_VELOCITY`). Any other (liquidFilmFoam, which solves `Us` and prints its own Courant
#: number) is not computed here.
READ_VELOCITY = frozenset({"surfactantFoam"})
OWN_VELOCITY = frozenset({"sphereSurfactantFoam"})
#: The finite-area-only solvers that print no Courant number of their own (v2406's
#: surfactantFoam.C and sphereSurfactantFoam.C: `Time =`, the solve, the surfactant mass), so a
#: Courant line in their log is not theirs and does not stand for the area number
#: (`prints_no_courant`). liquidFilmFoam prints its own (surfaceCourantNo.H).
PRINTS_NO_COURANT = READ_VELOCITY | OWN_VELOCITY

FACE_LABELS = "constant/finite-area/faMesh/faceLabels"
MESH_DEFINITION = "system/finite-area/faMeshDefinition"
FA_BOUNDARY = "constant/finite-area/faMesh/faBoundary"
#: The coupled faPatch types: an edge on one has a face on the far side too (its flux is
#: interpolated from both), which this reader does not pair, so the number is not computed.
_COUPLED = frozenset({"cyclic", "processor", "processorCyclic", "cyclicAMI", "cyclicACMI",
                      "cyclicSlip", "nonConformalCyclic", "nonConformalProcessorCyclic"})
#: How many distinct patch vectors are tried against the boundary edges at once.
_BOUND_CHUNK = 256
#: Above this many distinct vectors in one patch's `value` (a per-face list), the patch is bounded
#: by its largest speed along each edge's normal instead (`_read_velocity`).
_MAX_DISTINCT = 4096
#: How v2406 sets each `Us` boundary condition's patch value as it reads the field (the
#: dictionary constructors of `src/finiteArea/fields/faPatchFields`), the value
#: `linearEdgeInterpolate(Us)` takes on a boundary edge (createFaFields.H builds `phis` once,
#: with no `correctBoundaryConditions` between):
#:
#: - `_VALUE_READ`: the `value` entry is the patch field (`faPatchField(p, iF, dict, MUST_READ)`:
#:   fixedValue, fixedValueOutflow);
#: - `_VALUE_OR_INTERNAL`: `value` where written, else the face's own (`readValueEntry`, else
#:   `extrapolateInternal`: inletOutlet, outletInlet, processor) or zero (calculated, LAZY_READ,
#:   a flux of zero): with none written, bounded by the adjacent faces;
#: - `_VALUE_OR_EVALUATED`: `value` where written, else evaluated from what this reader does not
#:   compute (uniformValue, a time series, uniformGradient): with none written, not computed;
#: - `_INTERNAL`: never `value`; the face's own velocity (zeroGradient, extrapolatedCalculated,
#:   clampedPlate, ignore), the face's own with its normal part removed (symmetry, slip,
#:   `basicSymmetryFaPatchField::evaluate`: no flux through the edge),
#:   nothing (empty), or the coupled ones (never computed, `_COUPLED`): bounded by the adjacent
#:   faces, whatever `value` says.
#:
#: Any other type sets its patch value from entries this reader does not compute
#: (edgeNormalFixedValue `refValue*edgeNormals`, fixedGradient the face's value plus
#: `gradient/deltaCoeffs`, mixed `refValue`/`refGradient`/`valueFraction`, wedge the face's
#: own rotated by `edgeT`, a type v2406 does not hold): `value` is not its patch field, and the
#: number is not computed.
_VALUE_READ = frozenset({"fixedValue", "fixedValueOutflow"})
_VALUE_OR_INTERNAL = frozenset({"calculated", "inletOutlet", "outletInlet", "processor"})
_VALUE_OR_EVALUATED = frozenset({"uniformFixedValue", "timeVaryingUniformFixedValue",
                                 "uniformFixedGradient", "uniformMixed"})
_INTERNAL = frozenset({"zeroGradient", "extrapolatedCalculated", "clampedPlate", "ignore",
                       "symmetry", "slip", "empty", "cyclic", "processorCyclic", "cyclicAMI"})


@dataclass(frozen=True)
class AreaCourant:
    """The area Courant number of a step of one second, its largest (`per_second`) and its mean
    (`mean_per_second`) over the area faces; `faces`, how many; `source`, where the velocity
    came from and the faces were read, in words; `start`, the start time read. `why`: why it was
    not computed (then `per_second` is None)."""

    per_second: float | None = None
    mean_per_second: float | None = None
    faces: int = 0
    source: str = ""
    start: str | None = None
    why: str | None = None


def as_printed(value: float) -> float:
    """`value` as OpenFOAM's `Info` prints a scalar: 6 significant digits (IOstream's default
    precision)."""
    return float(f"{value:.6g}")


def _base(solver: str | None) -> str:
    return os.path.basename(solver or "")


def solves_on_area_alone(solver: str | None, *, pair) -> bool:
    """APL-17's set (`solvers.solves_on_area_only`, generated from the sources), True only."""
    from courant.case.solvers import solves_on_area_only

    return bool(solver) and solves_on_area_only(_base(solver), pair=pair) is True


def prints_no_courant(solver: str | None) -> bool:
    """Whether `solver` is one of `PRINTS_NO_COURANT`: its time step is owed whenever its area
    number is not computed, whatever Courant line its log holds (`reading.check_reading`, item
    (d); `pipeline._area_courant`)."""
    return _base(solver) in PRINTS_NO_COURANT


def steady_area_march(case_dir: str | None) -> bool:
    """Whether `system/finite-area/faSchemes` declares the area march steady, read whole, by the
    case reader's rule (`_foam_reader.area_march_declared_steady`): then `fam::ddt` is zero and
    there is no time step to judge. Anything else (no case directory, no file, a file not read
    whole or not read at all, a `ddt(Cs)` entry that is not steadyState) is False: a step is
    owed."""
    if not case_dir:
        return False
    from courant.case._foam_reader import FA_SCHEMES, area_march_declared_steady
    from courant.case.polymesh import inflating

    try:
        with inflating(FA_SCHEMES):
            return area_march_declared_steady(case_dir)
    except UNREAD:
        return False


def owes_area_time_step(solver: str | None, *, pair, config) -> bool:
    """Whether a run owes its area time step (TRD APL-17 as amended): its solver solves only on
    the area mesh and its march is not declared steady (`checkers.declares_steady`, the one
    question `steady_courant` asks too: for such a run, faSchemes' answer, which the pipeline
    sets on `CaseConfig.area_ddt_steady` from `steady_area_march`). No configuration: owed."""
    from courant.diagnosis.checkers import declares_steady

    return solves_on_area_alone(solver, pair=pair) and not declares_steady(config)


def area_courant(case_dir: str | None, solver: str | None, log_text: str | None, *,
                 pair) -> AreaCourant:
    """The run's area Courant number of a step of one second (module docstring), or why not."""
    base = _base(solver)
    if not case_dir:
        return AreaCourant(why="no case directory was given")
    if not solves_on_area_alone(solver, pair=pair):
        return AreaCourant(why=f"{base or 'the solver'} does not solve on the area mesh alone")
    if base not in READ_VELOCITY | OWN_VELOCITY:
        return AreaCourant(why=f"{base} solves its velocity, which the case does not give")
    from courant.spec.as_run import AsRun, Run

    # The start: the codebase's one rule (`AsRun.start`): the log's first `Create mesh for time`,
    # else controlDict's startFrom and startTime.
    start, how = AsRun(case_dir, Run(log_text or "", "the log", (), exit_code=None),
                       pair=pair).start
    if start is None:
        return AreaCourant(why=f"the time the run started from is not known ({how})")
    try:
        return _compute(case_dir, base, start, log_text, pair)
    except _NotComputed as exc:
        return AreaCourant(start=start, why=str(exc))
    except UNREAD as exc:
        return AreaCourant(start=start, why=f"the case could not be read whole "
                                            f"({exc.__class__.__name__})")


class _NotComputed(Exception):
    pass


#: What reading a case file can raise when the file is there and cannot be read whole: not
#: opened (`OSError`), not parsed or not inflated (`ValueError`: foamlib's `FoamFileDecodeError`,
#: and a `.gz` cut short or corrupt, which `polymesh.inflating` turns into one), nested past
#: Python's recursion limit (`RecursionError`), or not of the shape read (`KeyError`,
#: `TypeError`, `IndexError`, `AttributeError`). Each means the number is not computed, so the
#: time step is owed (`reading.check_reading`, item (d)): never a traceback.
UNREAD = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError)


def _path(case_dir: str, rel: str) -> str:
    """`rel` as OpenFOAM opens it (plain, or its `.gz`), asked of the confinement first (MCP-3),
    and held to `POLYMESH_MAX_BYTES` when it is there (the mesh reader's bound, read on disk or
    decompressed before anything is parsed)."""
    from courant.case.mesh import POLYMESH_MAX_BYTES, polymesh_bytes
    from courant.case.reads import may_read, plain_or_gz

    path = os.path.join(case_dir, rel)
    if not (may_read(path) and may_read(path + ".gz")):
        raise _NotComputed(f"{rel} may not be read")
    path = plain_or_gz(path)
    if os.path.isfile(path) and polymesh_bytes([path]) > POLYMESH_MAX_BYTES:
        raise _NotComputed(f"{rel} is past the {POLYMESH_MAX_BYTES // 2**20} MiB read")
    return path


def _solver_polymesh(case_dir: str, start: str, log_text: str | None, pair) -> dict[str, str]:
    """{file: its path} of the mesh the solver read (`mesh.solver_mesh`, the one rule), when that
    is a serial run's `constant/polyMesh` under the mesh reader's cost bounds; else
    `_NotComputed` (module docstring)."""
    from pathlib import Path

    from courant.case.mesh import _over_bounds, solver_mesh
    from courant.case.polymesh import FILES

    try:
        t0 = float(start)
    except ValueError:
        raise _NotComputed(f"the start time {start} is not a number") from None
    found = solver_mesh(case_dir, log_text, start=t0, pair=pair)
    if found.why:
        raise _NotComputed(f"the mesh the solver read is not named ({found.why})")
    own = Path(case_dir) / "constant" / "polyMesh"
    if not found.dirs:
        raise _NotComputed("the case holds no mesh")
    if found.dirs != (own,):
        raise _NotComputed(f"the solver read {found.where}, and the area mesh is read only "
                           "beside a serial run's constant/polyMesh")
    files = {n: Path(_path(case_dir, f"constant/polyMesh/{n}")) for n in FILES}
    if not all(f.is_file() for f in files.values()):
        raise _NotComputed("constant/polyMesh is not whole")
    over = _over_bounds(files)
    if over is not None:
        raise _NotComputed(f"constant/polyMesh is above the mesh reader's bound of {over.limit} "
                           f"{over.what}")
    return {n: str(f) for n, f in files.items()}


def _compute(case_dir: str, solver: str, start: str, log_text: str | None,
             pair) -> AreaCourant:
    from courant.case.mesh import POLYMESH_MAX_FACES
    from courant.case.polymesh import face_geometry, read_boundary, read_faces, read_points

    mesh = _solver_polymesh(case_dir, start, log_text, pair)
    # Binary or ascii, as the other solver-mesh readers read them (FLD-7, `binary=True`).
    points = read_points(mesh["points"], binary=True)
    faces = read_faces(mesh["faces"], binary=True, max_faces=POLYMESH_MAX_FACES)
    patches = read_boundary(mesh["boundary"], binary=True)
    labels, read_from = _area_faces(case_dir, patches, len(faces))
    if len(labels) == 0:
        raise _NotComputed("the area mesh holds no face")
    if len(np.unique(labels)) != len(labels):
        raise _NotComputed(f"{FACE_LABELS} names a face twice")
    area_faces = [faces[i] for i in labels]
    centres, vectors = face_geometry(points, area_faces)
    s = np.linalg.norm(vectors, axis=1)
    if not np.all(s > 0):
        raise _NotComputed("an area face has no area")
    normals = vectors / s[:, None]
    edges = _Edges.of(points, area_faces, centres, normals)
    if solver in READ_VELOCITY:
        rel = f"{start}/finite-area/Us"
        groups, fa = _edge_groups(case_dir, edges, faces, patches, labels, len(points))
        u, by_group = _read_velocity(case_dir, rel, len(labels), groups, fa)
        bounds = [(groups[k][0], values) for k, values in by_group.items()]
        source = f"{rel} on the area mesh ({read_from})"
    else:
        u = _own_velocity(centres, normals)
        bounds = []
        source = f"{solver}'s own velocity (createFaFields.H, Uinf 1) on the area mesh ({read_from})"
    sum_phi = edges.flux_sums(u, bounds)
    co = 0.5 * sum_phi / s
    if not np.all(np.isfinite(co)):
        # A velocity foamlib read as inf or nan (a 400-digit component), or a geometry that
        # overflows: no number to judge, so none is computed and the time step is owed.
        raise _NotComputed("a velocity or a face of the area mesh gives no finite number")
    return AreaCourant(per_second=float(co.max()),
                       mean_per_second=float(0.5 * sum_phi.sum() / s.sum()),
                       faces=len(labels), source=source, start=start)


def _area_faces(case_dir: str, patches, n_faces: int) -> tuple[np.ndarray, str]:
    """The polyMesh face labels of the area mesh, and from where (module docstring)."""
    from courant.case.polymesh import read_labels

    path = _path(case_dir, FACE_LABELS)
    if os.path.isfile(path):
        labels = np.asarray(read_labels(path, binary=True), dtype=np.int64)
        if labels.size and (labels.min() < 0 or labels.max() >= n_faces):
            raise _NotComputed(f"{FACE_LABELS} names a face the polyMesh does not hold")
        return labels, FACE_LABELS
    names = _poly_mesh_patches(case_dir)
    from courant.case import wordre

    chosen = []
    for name in names:
        quoted = len(name) >= 2 and name[0] == name[-1] == '"'
        hits = [p for p in patches if (wordre.fullmatch(name[1:-1], p.name) is True if quoted
                                       else p.name == name)]
        if not hits:
            raise _NotComputed(f"{MESH_DEFINITION} names {name}, which is no patch's name")
        chosen.extend(hits)
    ordered = [p for p in patches if any(p is c for c in chosen)]
    labels = np.concatenate([np.arange(p.start, p.start + p.n, dtype=np.int64)
                             for p in ordered]) if ordered else np.zeros(0, dtype=np.int64)
    if labels.size and labels.max() >= n_faces:
        raise _NotComputed("a patch of the area mesh runs past the polyMesh's faces")
    return labels, f"{MESH_DEFINITION}'s polyMeshPatches, as makeFaMesh selects them"


def _definition(case_dir: str):
    """`system/finite-area/faMeshDefinition` as foamlib reads it, or `_NotComputed`."""
    from foamlib import FoamFile

    from courant.case.polymesh import inflating
    from courant.case.reads import reading

    path = _path(case_dir, MESH_DEFINITION)
    if not os.path.isfile(path):
        raise _NotComputed(f"neither {FACE_LABELS} nor {MESH_DEFINITION} is in the case")
    with reading(path), inflating(path):
        f = FoamFile(path)
        return {k: f[k] for k in f}


def _poly_mesh_patches(case_dir: str) -> list[str]:
    raw = _definition(case_dir).get("polyMeshPatches")
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)) or not raw or \
            not all(isinstance(n, str) for n in raw):
        raise _NotComputed(f"{MESH_DEFINITION}'s polyMeshPatches is not a list of names")
    return [n.strip() for n in raw]


@dataclass(frozen=True)
class _FaPatch:
    """One faPatch as the solver's faMesh holds it: its name, type, groups, the polyMesh patch
    its edges border (`ngbPolyPatchIndex`), and how many edges it holds (None: not written)."""

    name: str
    kind: str
    groups: tuple[str, ...]
    neighbour: int
    n_edges: int | None


def _fa_patches(case_dir: str, patches) -> tuple[list[_FaPatch], str]:
    """The area mesh's faPatches: `constant/finite-area/faMesh/faBoundary` (faMesh.C reads it,
    MUST_READ), else faMeshDefinition's `boundary` (what makeFaMesh writes it from)."""
    from foamlib import FoamFile

    from courant.case.polymesh import inflating
    from courant.case.reads import reading

    path = _path(case_dir, FA_BOUNDARY)
    out: list[_FaPatch] = []
    if os.path.isfile(path):
        with reading(path), inflating(path):
            listed = FoamFile(path)[None]
        for name, entry in listed:
            labels = entry.get("edgeLabels")
            if isinstance(labels, tuple) and len(labels) == 2 and isinstance(labels[0], str):
                labels = labels[1]
            groups = entry.get("inGroups") or ()
            out.append(_FaPatch(name=str(name), kind=str(entry.get("type")),
                                groups=tuple(str(g) for g in groups),
                                neighbour=int(entry["ngbPolyPatchIndex"]),
                                n_edges=len(labels) if labels is not None else 0))
        return out, FA_BOUNDARY
    index = {p.name: k for k, p in enumerate(patches)}
    boundary = _definition(case_dir).get("boundary")
    if not hasattr(boundary, "keys"):
        raise _NotComputed(f"{MESH_DEFINITION} writes no boundary")
    for name in boundary:
        entry = boundary[name]
        if str(name).startswith("#") or not hasattr(entry, "get"):
            raise _NotComputed(f"{MESH_DEFINITION}'s boundary is not read whole")
        ngb = entry.get("neighbourPolyPatch")
        if not isinstance(ngb, str) or ngb not in index:
            raise _NotComputed(f"{MESH_DEFINITION}'s {name} names no polyMesh patch it borders")
        groups = entry.get("inGroups") or ()
        out.append(_FaPatch(name=str(name), kind=str(entry.get("type")),
                            groups=tuple(str(g) for g in groups), neighbour=index[ngb],
                            n_edges=None))
    return out, MESH_DEFINITION


def _edge_groups(case_dir: str, edges: _Edges, faces, patches, labels: np.ndarray,
                 n_points: int) -> tuple[list[tuple[np.ndarray, list[_FaPatch]]], list[_FaPatch]]:
    """([(the boundary edges bordering one polyMesh patch, as indices into `edges`, the faPatches
    that own them)], every faPatch): each boundary edge's polyMesh patch is that of the one other
    boundary face on it (module docstring). Every boundary edge is in one group, or
    `_NotComputed`."""
    one = np.nonzero(~edges.two)[0]
    if one.size == 0:
        return [], []
    fa, from_where = _fa_patches(case_dir, patches)
    coupled = [p.name for p in fa if p.kind in _COUPLED and p.n_edges != 0]
    if coupled:
        raise _NotComputed(f"the area patch {coupled[0]} is coupled ({from_where}), and its "
                           "edges' flux, which both sides' faces give, is not read here")
    # The boundary faces off the area mesh that hold a point of a boundary edge of it.
    want = np.zeros(n_points, dtype=bool)
    want[edges.a[one]] = True
    want[edges.b[one]] = True
    on_area = np.zeros(len(faces), dtype=bool)
    on_area[labels] = True
    patch_of = np.full(len(faces), -1, dtype=np.int64)
    for k, p in enumerate(patches):
        if p.start < 0 or p.start + p.n > len(faces):
            raise _NotComputed("a polyMesh patch runs past the polyMesh's faces")
        patch_of[p.start:p.start + p.n] = k
    idx = [i for i in np.nonzero((patch_of >= 0) & ~on_area)[0] if want[faces[i]].sum() >= 2]
    if idx:
        sizes = np.fromiter((len(faces[i]) for i in idx), dtype=np.int64, count=len(idx))
        a = np.concatenate([np.asarray(faces[i], dtype=np.int64) for i in idx])
        b = np.concatenate([np.roll(np.asarray(faces[i], dtype=np.int64), -1) for i in idx])
        of = np.repeat(patch_of[np.asarray(idx)], sizes)
        key = np.minimum(a, b) * n_points + np.maximum(a, b)
        order = np.argsort(key, kind="stable")
        key, of = key[order], of[order]
    else:
        key, of = np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    mine = np.minimum(edges.a[one], edges.b[one]) * n_points + np.maximum(edges.a[one],
                                                                          edges.b[one])
    lo = np.searchsorted(key, mine, side="left")
    hi = np.searchsorted(key, mine, side="right")
    if np.any(hi - lo != 1):
        raise _NotComputed("a boundary edge of the area mesh does not border exactly one other "
                           "boundary face of the polyMesh")
    border = of[lo]
    groups = []
    for k in np.unique(border):
        owners = [p for p in fa if p.neighbour == k]
        at = one[border == k]
        if not owners:
            raise _NotComputed(f"no faPatch of {from_where} owns the area mesh's edges on "
                               f"polyMesh patch {patches[k].name}")
        if all(p.n_edges is not None for p in owners) and \
                sum(p.n_edges for p in owners) != len(at):
            raise _NotComputed(f"{from_where}'s faPatches on polyMesh patch {patches[k].name} "
                               f"hold {sum(p.n_edges for p in owners)} edges, and the area mesh "
                               f"has {len(at)} there")
        groups.append((at, owners))
    if any(p.n_edges and p.neighbour not in set(border.tolist()) for p in fa):
        raise _NotComputed(f"a faPatch of {from_where} holds edges the area mesh does not "
                           "border")
    return groups, fa


def _vectors(value, n: int, what: str) -> np.ndarray:
    """A vector field value as foamlib gives it: one vector (uniform), or `n` of them."""
    arr = np.asarray(value, dtype=float)
    if arr.shape == (3,):
        return np.tile(arr, (n, 1))
    if arr.ndim == 2 and arr.shape[1] == 3 and (n is None or arr.shape[0] == n):
        return arr
    raise _NotComputed(f"{what} is not a uniform vector or one vector per area face")


def _merges(d, where: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], str, object]]:
    """[(the scope, the key, its value)] of every directive (`#include`, `#includeEtc`,
    `#inputMode`, ...) and every `$name` merge in a dictionary as foamlib reads it, at any depth:
    v2406 merges each in order where it stands, so a later one may write over a patch's `value`
    (or anything else) that foamlib keeps apart. `_read_velocity` takes those directly in
    `boundaryField` to the case reader's resolver, which follows one only."""
    out = []
    for key in d:
        name = str(key)
        value = d[key]
        if name.startswith(("#", "$")):
            out.append((where, name, value))
        if hasattr(value, "keys"):
            out.extend(_merges(value, (*where, name)))
    return out


def _read_velocity(case_dir: str, rel: str, n: int, groups,
                   fa: list[_FaPatch]) -> tuple[np.ndarray, dict]:
    """(each area face's velocity, {group's position in `groups`: the `value`s its faPatches
    write, each as its distinct vectors, or as its largest speed when it writes more than
    `_MAX_DISTINCT` of them}).

    Which entry a faPatch takes is the case reader's one reading of it
    (`_foam_reader.resolved_entries`, v2406's `GeometricBoundaryField::readField` order: its
    own name, its groups, `empty` for an empty patch, then the patterns, with `#includeEtc
    "caseDicts/setConstraintTypes"` as its entries), its groups its `inGroups` and the one its
    type puts it in (`_foam_reader.type_groups`). Where a pattern tried before the one found
    cannot be evaluated, every such pattern's entry bounds the patch too (`union`): an upper
    bound. A `boundaryField` key written twice (`_foam_reader._written_twice`), a directive or
    merge the resolver does not follow, or a faPatch no entry reaches: not computed."""
    from foamlib import FoamFile

    from courant.case._foam_reader import (
        _entries_of,
        _written_twice,
        resolved_entries,
        type_groups,
    )
    from courant.case.polymesh import inflating
    from courant.case.reads import reading

    path = _path(case_dir, rel)
    if not os.path.isfile(path):
        raise _NotComputed(f"{rel}, the velocity the solver reads at its start, is not in the "
                           "case")
    with reading(path), inflating(path):
        f = FoamFile(path)
        merged = _merges(f)
        internal = _vectors(f["internalField"], n, f"{rel}'s internalField")
        boundary = f.get("boundaryField")
        entries = _entries_of(boundary) if hasattr(boundary, "keys") else []
    for where, key, _ in merged:
        if where != ("boundaryField",):         # the resolver reads those in boundaryField
            at = "/".join(where) or "its top level"
            raise _NotComputed(f"{rel} holds {key} at {at}, which this reader does not follow")
    if _written_twice(path):
        raise _NotComputed(f"{rel} writes a boundaryField key twice, which v2406 merges in an "
                           "order this reader does not follow")
    mesh = [(p.name, p.kind, frozenset(p.groups) | type_groups(p.kind)) for p in fa]
    got = resolved_entries(entries, mesh, union=True)
    if got is None:
        said = ", ".join(dict.fromkeys(str(k) for k, _ in entries
                                       if str(k).startswith(("#", "$")))) or "a directive"
        raise _NotComputed(f"{rel} holds {said} at boundaryField, which this reader does not "
                           "follow (of the directives it follows #includeEtc "
                           '"caseDicts/setConstraintTypes" alone)')
    bounds: dict[int, list] = {}
    for at, (_, owners) in enumerate(groups):
        for patch in owners:
            found = got.get(patch.name)
            if not found:
                raise _NotComputed(f"{rel} writes no entry for the area patch {patch.name}")
            for _, entry in found:
                if entry is None:               # an empty faPatch: no entry, no value
                    continue
                bounds.setdefault(at, []).extend(_bound(entry, internal, rel, patch.name))
    return internal, bounds


def _bound(entry, internal: np.ndarray, rel: str, name: str) -> list:
    """One `boundaryField` entry's bound on its edges' velocity (`_read_velocity`): its `value`
    where v2406 takes that as the patch field, nothing more than the adjacent faces where it
    takes the face's own (the boundary edge's own face already bounds it, `_Edges.flux_sums`),
    and not computed where it takes neither (`_VALUE_READ` and the sets beside it)."""
    if not hasattr(entry, "get"):
        raise _NotComputed(f"{rel}'s {name} entry is not a dictionary")
    kind = str(entry.get("type"))
    if kind in _INTERNAL:
        return []
    if kind not in _VALUE_READ | _VALUE_OR_INTERNAL | _VALUE_OR_EVALUATED:
        raise _NotComputed(f"{rel}'s {name} ({kind}) sets its velocity from entries this reader "
                           "does not compute, not from its value")
    value = entry.get("value")
    if isinstance(value, str) and value.strip() == "$internalField":
        arr = internal
    elif value is not None:
        try:
            arr = np.asarray(value, dtype=float).reshape(-1, 3)
        except (TypeError, ValueError):
            raise _NotComputed(f"{rel}'s {name} value is not read") from None
    elif kind in _VALUE_OR_INTERNAL:
        return []
    else:
        raise _NotComputed(f"{rel}'s {name} ({kind}) writes no value to bound its velocity")
    distinct = np.unique(arr, axis=0) if arr.size else np.zeros((0, 3))
    if len(distinct) > _MAX_DISTINCT:
        # A long per-face list: its largest speed times the edge's length (an upper bound).
        return [float(np.linalg.norm(distinct, axis=1).max())]
    return [distinct]


def _own_velocity(centres: np.ndarray, normals: np.ndarray) -> np.ndarray:
    """sphereSurfactantFoam's `Us` (createFaFields.H, v2406), Uinf 1, its normal part removed."""
    r2 = np.einsum("ij,ij->i", centres, centres)
    if not np.all(r2 > 0):
        raise _NotComputed("an area face centre lies at the origin")
    x, y, z = centres[:, 0], centres[:, 1], centres[:, 2]
    u = np.stack([0.25 * (3.0 + x * x / r2) - 1.0, 0.25 * x * y / r2, 0.25 * x * z / r2], axis=1)
    return u - normals * np.einsum("ij,ij->i", normals, u)[:, None]


@dataclass(frozen=True)
class _Edges:
    """The area mesh's edges: their points (`a`, `b`), their faces (`o`, and `nb`, -1 on a
    boundary edge; `two`, whether it has two), `Le` and length (module docstring), the
    interpolation weight `w` of an internal edge's owner, and the face centres and count."""

    a: np.ndarray
    b: np.ndarray
    o: np.ndarray
    nb: np.ndarray
    two: np.ndarray
    le: np.ndarray
    length: np.ndarray
    w: np.ndarray
    n_faces: int

    @classmethod
    def of(cls, points, faces, centres, normals) -> _Edges:
        n_of = np.fromiter((len(f) for f in faces), dtype=np.int64, count=len(faces))
        owner = np.repeat(np.arange(len(faces)), n_of)
        a = np.concatenate([np.asarray(f, dtype=np.int64) for f in faces])
        b = np.concatenate([np.roll(np.asarray(f, dtype=np.int64), -1) for f in faces])
        key = np.stack([np.minimum(a, b), np.maximum(a, b)], axis=1)
        _, edge, count = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        edge = edge.reshape(-1)
        if np.any(count > 2):
            raise _NotComputed("an edge of the area mesh is shared by more than two faces")
        # The (one or two) faces of each edge, in the order met.
        order = np.argsort(edge, kind="stable")
        second = np.full(len(count), -1, dtype=np.int64)
        starts = np.concatenate([[0], np.cumsum(count)[:-1]])
        first = owner[order[starts]]
        two = count == 2
        second[two] = owner[order[starts[two] + 1]]
        ea = a[order[starts]]
        eb = b[order[starts]]
        vec = points[eb] - points[ea]
        length = np.linalg.norm(vec, axis=1)
        centre = 0.5 * (points[ea] + points[eb])
        nrm = normals[first].copy()
        nrm[two] = normals[first[two]] + normals[second[two]]
        nrm /= np.linalg.norm(nrm, axis=1)[:, None]
        le = np.cross(vec, nrm)
        mag = np.linalg.norm(le, axis=1)
        if not np.all(mag > 0):
            raise _NotComputed("an edge of the area mesh has no length")
        le *= (length / mag)[:, None]
        l_pe = np.linalg.norm(centre[two] - centres[first[two]], axis=1)
        l_en = np.linalg.norm(centres[second[two]] - centre[two], axis=1)
        return cls(a=ea, b=eb, o=first, nb=second, two=two, le=le, length=length,
                   w=l_en / (l_pe + l_en), n_faces=len(faces))

    def flux_sums(self, u: np.ndarray, bounds) -> np.ndarray:
        """Each area face's sum of its edges' |phis| (module docstring); `bounds`, [(indices of
        boundary edges bordering one polyMesh patch (`_edge_groups`), the values its faPatches
        write (`_read_velocity`))]."""
        two = self.two
        ue = u[self.o].copy()
        ue[two] = (self.w[:, None] * u[self.o[two]]
                   + (1.0 - self.w)[:, None] * u[self.nb[two]])
        phi = np.abs(np.einsum("ij,ij->i", ue, self.le))
        for at, values in bounds:               # a boundary edge group's patch values
            for item in values:
                if isinstance(item, float):
                    phi[at] = np.maximum(phi[at], item * self.length[at])
                    continue
                for chunk in range(0, len(item), _BOUND_CHUNK):
                    v = item[chunk:chunk + _BOUND_CHUNK]
                    phi[at] = np.maximum(phi[at],
                                         np.abs(self.le[at] @ v.T).max(axis=1, initial=0.0))
        sums = np.zeros(self.n_faces)
        np.add.at(sums, self.o, phi)
        np.add.at(sums, self.nb[two], phi[two])
        return sums


@dataclass(frozen=True)
class Step:
    """The step each computed number is taken over (`run_step`): `value`, the largest the run
    records, and `source`, where it was read, in words; `why`, why none was (then `value` is
    None)."""

    value: float | None = None
    source: str = ""
    why: str | None = None


#: Above this many time directories the run's `uniform/time` files are not all read, so the
#: step is not known and the number is not computed (the time step owed).
MAX_TIMES = 10_000


def run_step(case_dir: str | None, delta_t: float | None, events) -> Step:
    """The largest step the run itself records (TRD APL-17 as amended, `fa.equations`): the
    `deltaT` of `system/controlDict` (`CaseConfig.delta_t`, the case reader's reading), of every
    written `<time>/uniform/time` (`_recorded_steps`), and the log's own step where it can be
    told from the log alone (`log_step`). A larger step is a larger Courant number, so taking
    the largest can only raise the number judged, never lower it.

    Why each: v2406's `Time::setControls` (Time.C) takes `deltaT` from the start time's
    `uniform/time` on a restart when controlDict says `adjustTimeStep yes` (a word
    surfactantFoam and sphereSurfactantFoam never act on, but `Time` does), and `runTime
    Modifiable` re-reads controlDict while the run goes on, so controlDict as it stands after
    the run may not be the step the run took; each `uniform/time` records the step in force when
    that time was written, in full precision. None of them: no step, nothing computed. A
    `uniform/time` that is there and cannot be read, or more than `MAX_TIMES` time directories:
    the step is not known, nothing computed (the time step owed)."""
    found: list[tuple[float, str]] = []
    if _positive(delta_t):
        found.append((float(delta_t), "system/controlDict's deltaT"))
    if case_dir:
        try:
            found += _recorded_steps(case_dir)
        except _NotComputed as exc:
            return Step(why=str(exc))
        except UNREAD as exc:
            return Step(why=f"a uniform/time could not be read whole ({exc.__class__.__name__})")
    logged = log_step(events)
    if logged is not None:
        found.append((logged, "the log's Time = values"))
    if not found:
        return Step(why="no step was read: system/controlDict's deltaT, a uniform/time or the "
                        "log's Time = values")
    value, source = max(found, key=lambda f: f[0])
    return Step(value=value, source=source)


def _positive(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and \
        bool(np.isfinite(value)) and value > 0


def _recorded_steps(case_dir: str) -> list[tuple[float, str]]:
    """[(the `deltaT` of `<time>/uniform/time`, where)] for every time directory of the case
    that holds one (`mesh.time_dirs`, plain or `.gz`, `reads.plain_or_gz`), read as written.
    One that is there and has no positive `deltaT`, or cannot be read: `_NotComputed` or
    `UNREAD`."""
    from pathlib import Path

    from foamlib import FoamFile

    from courant.case.mesh import time_dirs
    from courant.case.polymesh import inflating
    from courant.case.reads import reading

    times = time_dirs(Path(case_dir))
    if len(times) > MAX_TIMES:
        raise _NotComputed(f"the case holds {len(times)} time directories, past the "
                           f"{MAX_TIMES} whose uniform/time is read")
    out = []
    for name in times:
        rel = f"{name}/uniform/time"
        path = _path(case_dir, rel)
        if not os.path.isfile(path):
            continue
        with reading(path), inflating(path):
            f = FoamFile(path)
            value = f.get("deltaT")
        if value is None:
            continue
        if not _positive(value):
            raise _NotComputed(f"{rel}'s deltaT is not a positive number")
        out.append((float(value), f"{rel}'s deltaT"))
    return out


def log_step(events) -> float | None:
    """A step the log proves the run took at least once: the larger of two lower bounds of its
    largest step.

    - Each step: for each two consecutive times the parser read, their difference less one
      unit of the coarser last printed place of the two (each printed time lies within half a
      unit of its own place of the time itself), the largest over the pairs. A step that
      `runTimeModifiable` made smaller later in the run does not hide a larger one before it.
    - The mean: `(t_last - t_first)/(n - 1)` over the `n` times, less half a unit of each of the
      two printed places, at most the mean step and so at most the largest. Where every time
      prints to the same place as its step (1, 2, ... 6), each step's own bound is nothing and
      this one still holds.

    The printed place: `Info` prints `runTime.value()` to the stream's precision, the same for
    every line, at least the fewest significant digits that give each printed value back
    (`_digits`), read over the first `MAX_TIMES` times (fewer digits only coarsen each place,
    so each bound only falls). Not rounded pairwise differences alone, which on a run restarted
    late alternate (1000.01, 1000.03: 0.01 and 0.02 for a step of 0.015). None with fewer than
    two steps, times that do not increase, or no bound that is positive."""
    from courant.events import EventKind

    times = [float(e.payload.time) for e in events if e.kind is EventKind.RESIDUAL
             and getattr(e.payload, "time", None) is not None]
    if len(times) < 2:
        return None
    t = np.asarray(times, dtype=float)
    if not np.all(np.isfinite(t)) or np.any(np.diff(t) <= 0):
        return None
    digits = max(_digits(x) for x in times[:MAX_TIMES])
    unit = _units(t, digits)
    each = np.diff(t) - np.maximum(unit[:-1], unit[1:])
    mean = (t[-1] - t[0] - 0.5 * unit[0] - 0.5 * unit[-1]) / (len(t) - 1)
    low = float(max(each.max(), mean))
    return low if low > 0 else None


def _digits(t: float) -> int:
    """The fewest significant digits (1 to 17) that print `t` back as itself (`%.<p>g`): the
    precision a printed time was shown to is at least this."""
    for p in range(1, 18):
        if float(f"{t:.{p}g}") == t:
            return p
    return 17


def _units(t: np.ndarray, digits: int) -> np.ndarray:
    """One unit in the `digits`-th significant place of each time in `t` (0 for a time of 0):
    a time printed to that many significant digits lies within half of it of the time itself."""
    mag = np.abs(t)
    out = np.zeros_like(t)
    nz = mag > 0
    out[nz] = 10.0 ** (np.floor(np.log10(mag[nz])) - digits + 1)
    return out


def with_area_courant(events, reading: AreaCourant, step: Step):
    """`events` with each residual step's Courant number set from `reading` (its per-second
    number times `step.value`, the largest step the run records, `run_step`; `as_printed`).
    surfactantFoam and sphereSurfactantFoam never change their step (no `setDeltaT`), so every
    step is taken over that one. With no step, or no number computed, no step is given one. A
    step whose time is not read keeps no number. Only a series the caller asks for is given one;
    every other event is the same object."""
    from courant.events import EventKind

    if reading.per_second is None or not _positive(step.value):
        return list(events)
    co_max = as_printed(reading.per_second * step.value)
    co_mean = as_printed((reading.mean_per_second or 0.0) * step.value)
    out = []
    for e in events:
        if e.kind is not EventKind.RESIDUAL or getattr(e.payload, "time", None) is None:
            out.append(e)
            continue
        payload = e.payload.model_copy(update={"courant_max": co_max, "courant_mean": co_mean})
        out.append(e.model_copy(update={"payload": payload}))
    return out


__all__ = ["MAX_TIMES", "PRINTS_NO_COURANT", "UNREAD", "AreaCourant", "Step", "area_courant",
           "as_printed", "log_step", "owes_area_time_step", "prints_no_courant", "run_step",
           "solves_on_area_alone", "steady_area_march", "with_area_courant"]
