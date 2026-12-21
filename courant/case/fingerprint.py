"""The case fingerprint: what kind of OpenFOAM case a run is, read as its solver reads it (TRD APL-2).

One deterministic reading of the case's kind, from the files the solver read, through the
readers that already read each fact (one fact, one implementation):

- **application**: the solver the log names (`solver`), else `system/controlDict`'s
  `application` (`CaseConfig.from_foam`).
- **fork**: `esi-v2406`, `foundation-12`, ... as `courant.forks` reads the log's banner or the
  files the run wrote (`foundation` for a case only that fork runs); v2406's rules are read only
  on a run not known to be another fork's. The pair is written by `pair_id`, the rule the
  envelope keys each kind on its pair with (APL-6), and read back by `Fingerprint.pair`.
- **time_marching**: `steady`, `transient_fixed`, `transient_controlled`, `lts`, `pseudo_steady`
  (the rule is `_time_marching`'s docstring), from `ddtSchemes`, `adjustTimeStep`, the solver
  tables of `courant.case.solvers` and `residualControl`, as `CaseConfig` reads them.
- **mesh**: `static`, `moving`, `topology_change`, `overset`, from `constant/dynamicMeshDict`'s
  `dynamicFvMesh` type (`courant.case.motion.read_mesh_motion`, the one reader of the file) and
  the v2406 types' own source directories (`MESH_KINDS`); `mesh_type` is that type.
- **phases**: how many phases the solver's phase list names (`constant/phaseProperties`,
  `transportProperties`, `thermophysicalProperties`); 1 for a v2406 solver outside
  `applications/solvers/multiphase`.
- **regions**: how many mesh regions the solver reads (`constant/regionProperties`, read only
  for a solver that reads regions, `_foam_reader.multi_region`); **finite_area**: whether the
  case holds a finite-area mesh or its dictionaries (`finite_area_files`).
- **models**: models that add fields or sources: `radiation` (`radiationProperties`, model not
  `none` and `radiation` not off), `MRF` (an active `MRFProperties` zone), `porosity` (an active
  `porosityProperties` entry), and each active `fvOptions` / `fvModels` entry by its type
  (`fvOptions:explicitPorositySource`).
- **interfaces**: the coupled patch types of the mesh the solver read (`cyclic`, `cyclicAMI`,
  `cyclicACMI`, ...; `processor` patches are a decomposition, not an interface), from the
  boundary of the mesh the run read (`courant.case.mesh.solver_mesh`: the start time's polyMesh,
  or a parallel run's ranks; `courant.case.polymesh.read_boundary`).
- **turbulence**: `laminar`, `RAS`, `LES` as `simulationType` selects it
  (`_foam_reader.turbulence_entries`, the case reader's), `none` for a v2406 solver that builds
  no turbulence model at all (`solvers.builds_no_turbulence_model`), `mixed` when the regions or phases differ;
  **turbulence_model** the RAS or LES model, the laminar stress model (`Stokes` when no `laminar`
  block is written, laminarModel.C), `off` when the model's `turbulence` switch is off.

**A fact not read is `unknown`, never a guess**, and `unknown` names the file it would have come
from: a file absent or unreadable, a value written through a directive the reader did not follow
(`CaseConfig.unread_keys`), a solver the tables do not know. The fingerprint is read-only, uses
no clock, no randomness and no network, and every file it reads goes through the guarded readers
(`courant.case.reads.reading`, `foamguard`), so inside a `recording` each is in the verdict's
manifest (VER-14) and inside a `confined` block none outside the roots is opened (MCP-3).

What it does not read, by design:
- **Interfaces from `blockMeshDict`.** The solver reads `constant/polyMesh/boundary`; the steps
  between blockMesh and the solve (`createPatch`, `createBaffles`, `mergeMeshes`,
  `snappyHexMesh`, `changeDictionary`) change patch types, so a deck with no mesh has interfaces
  `unknown`.
- **Which solver reads which model file.** A model file the case holds is the case's
  declaration; whether the solver opens it is APL-8's generated tables' question.

**Envelope membership** (`Fingerprint.membership`, the orchestrator's decision of 18 Nov 2026)
is the structural facts and a coarse time class (`MEMBERSHIP`, `TIME_CLASS`): not the turbulence
model, not fixed against controlled step, not the mesh type's detail, which the catalogue's faults
act on. `source` is `view` for a fingerprint read from a stored view with no case directory.

Nothing here decides a verdict (TRD APL-3 and APL-4 do, under `--checks next`). The value is
small, frozen, hashable and JSON-serialisable: `to_dict` is stable (`SCHEMA`, `FACTS` in order)
and `digest` hashes it.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, fields

from courant.case import solvers

SCHEMA = "courant.fingerprint/1"
UNKNOWN = "unknown"

#: The facts, in the order `to_dict` writes them.
FACTS = ("application", "fork", "time_marching", "mesh", "mesh_type", "phases", "regions",
         "finite_area", "models", "interfaces", "turbulence", "turbulence_model")

#: Envelope membership (the orchestrator's decision of 18 Nov 2026, within S's go; TRD APL-6):
#: the structural facts and a coarse time class. The catalogue's faults act on the others (the
#: time step, its control, the turbulence model, the schemes, the solvers' tolerances), so a
#: faulted run of a family stays a member and its practice rule keeps catching it.
MEMBERSHIP = ("application", "fork", "mesh", "phases", "regions", "finite_area", "models",
              "interfaces", "time_class")
#: The coarse time class of each time march.
TIME_CLASS = {"steady": "steady", "transient_fixed": "time_accurate",
              "transient_controlled": "time_accurate", "lts": "pseudo_time",
              "pseudo_steady": "pseudo_time", UNKNOWN: UNKNOWN}
#: The time march as `ddtSchemes` alone declares it (`read_march`; TRD APL-11's specification
#: item, review of 18 Nov 2026): `steady`, `time_accurate` (Euler, backward, CrankNicolson
#: whatever the outer loop does), `local` (localEuler, SLTS, CoEuler). Unlike `TIME_CLASS` it does
#: not say whether outer correctors and a `residualControl` drive the march to a steady state:
#: that is tuning a run may change, not the problem.
MARCH = {"steady": "steady", "time_accurate": "time_accurate", "lts": "local"}
#: Where a fingerprint was read from: a case directory, or a stored configuration view alone
#: (`fingerprint_of`), in which the facts only the case's files give are unknown.
SOURCES = ("case", "view")

TIME_MARCHING = ("steady", "transient_fixed", "transient_controlled", "lts", "pseudo_steady",
                 UNKNOWN)
MESH = ("static", "moving", "topology_change", "overset", UNKNOWN)
TURBULENCE = ("laminar", "RAS", "LES", "none", "mixed", UNKNOWN)

#: What each v2406 `dynamicFvMesh` type does to the mesh, by the source directory its `TypeName`
#: is declared in (the pinned image, read 18 Nov 2026): `src/dynamicFvMesh` moves points
#: (`dynamicRefineFvMesh` there refines and unrefines cells, so changes the topology),
#: `src/topoChangerFvMesh` changes the topology (attach and detach, layers, sliding),
#: `src/overset` assembles overset meshes. `interfaceTrackingFvMesh` (src/dynamicFaMesh) moves
#: the points of the free surface. A type not listed (a library's own) is `unknown`.
MESH_KINDS = {
    "staticFvMesh": "static",
    "dynamicMotionSolverFvMesh": "moving",
    "dynamicMotionSolverFvMeshAMI": "moving",
    "dynamicMotionSolverListFvMesh": "moving",
    "dynamicMultiMotionSolverFvMesh": "moving",
    "dynamicInkJetFvMesh": "moving",
    "interfaceTrackingFvMesh": "moving",
    "dynamicRefineFvMesh": "topology_change",
    "dynamicMotionSolverTopoFvMesh": "topology_change",
    "linearValveFvMesh": "topology_change",
    "linearValveLayersFvMesh": "topology_change",
    "mixerFvMesh": "topology_change",
    "movingConeTopoFvMesh": "topology_change",
    "rawTopoChangerFvMesh": "topology_change",
    "topoChangerFvMesh": "topology_change",
    "dynamicOversetFvMesh": "overset",
    "staticOversetFvMesh": "overset",
}
#: OpenFOAM.org's `dynamicMeshDict` sub-dictionaries (`courant.case.motion.ORG_KEYS`).
ORG_MESH_KINDS = {"mover": "moving", "topoChanger": "topology_change",
                  "refiner": "topology_change"}

# The per-solver tables this reader asks (which solvers read a list of phases, whose fluid regions
# are phase systems, which build no turbulence model) are the solver tables' (`courant.case.
# solvers`: `is_multiphase`, `is_multi_region_multiphase`, `builds_no_turbulence_model`), asked
# with the run's (fork, version) pair (APL-8, T-VER-TABLES).

#: Where a finite-area mesh or its dictionaries live: v2406's `system/finite-area/` and
#: `constant/finite-area/` (`faMesh::prefix_`, faMesh.C), the older `system/faSchemes`,
#: `system/faMeshDefinition` and `constant/faMesh`; and start fields under `<zero>/finite-area/`.
#: The one rule (`finite_area_files`); `scripts/tutorial_coverage.py` asks it too.
FINITE_AREA = ("system/finite-area", "constant/finite-area", "system/faSchemes",
               "system/faMeshDefinition", "constant/faMesh")

#: Where a case declares its own sources: OpenFOAM.org's `constant/fvModels` (9 on), and
#: `fvOptions` in `constant/` or `system/` (ESI; OpenFOAM.org to 8). Each is read plain or `.gz`.
#: The one list: `courant.verification._fluid_reader` (VER-18's flux balance) imports it.
SOURCE_FILES = (("constant", "fvModels"), ("constant", "fvOptions"), ("system", "fvOptions"))
#: OpenFOAM.org's constraints (9 on: `limitTemperature`, `fixedTemperatureConstraint`, ...),
#: which act on the solution like an fvOption. Read by the fingerprint only; whether VER-18's
#: flux balance should read them too is T-APPLIES-1's question (it would move verdicts).
CONSTRAINT_FILES = (("system", "fvConstraints"),)

#: The executables that exist in OpenFOAM.org's fork only (11 on: one binary running a solver
#: module), so a case naming one was written for that fork.
FOUNDATION_ONLY = frozenset({"foamRun", "foamMultiRun"})
#: The time schemes this reading classifies (`ddtSchemes/default`, its first word after an
#: optional `bounded`; v2406's `fvSchemes` selection is by exact name): steady, time-accurate
#: (`CrankNicolson` with its off-centring coefficient), and local or pseudo time stepping
#: (`localEuler`, `SLTS`, `CoEuler`, each a per-cell step). Any other is `unknown`.
STEADY_DDT = frozenset({"steadyState"})
TIME_ACCURATE_DDT = frozenset({"Euler", "backward", "CrankNicolson"})
LOCAL_DDT = frozenset({"localEuler", "SLTS", "CoEuler"})

#: A word this reading reports as written: OpenFOAM's type and model names. Anything else (a
#: macro, an expression) is not read.
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_:.+-]{0,127}")
_PROCESSOR = re.compile(r"processor[0-9]+")


@dataclass(frozen=True)
class Fingerprint:
    """The case's kind (module docstring). Every fact is a word of its vocabulary, a count, a
    sorted tuple of words, or `UNKNOWN`; `unknown` pairs each fact not read with the file it
    would have come from, sorted."""

    application: str = UNKNOWN
    fork: str = UNKNOWN
    time_marching: str = UNKNOWN
    mesh: str = UNKNOWN
    mesh_type: str = UNKNOWN
    phases: int | str = UNKNOWN
    regions: int | str = UNKNOWN
    finite_area: bool | str = UNKNOWN
    models: tuple[str, ...] | str = UNKNOWN
    interfaces: tuple[str, ...] | str = UNKNOWN
    turbulence: str = UNKNOWN
    turbulence_model: str = UNKNOWN
    unknown: tuple[tuple[str, str], ...] = ()
    source: str = "case"

    def to_dict(self) -> dict:
        """The fingerprint as JSON-ready data, keys in a fixed order: `schema`, `source`,
        `FACTS`, `unknown` (a list of `{"fact", "file"}`)."""
        out: dict = {"schema": SCHEMA, "source": self.source}
        for name in FACTS:
            value = getattr(self, name)
            out[name] = list(value) if isinstance(value, tuple) else value
        out["unknown"] = [{"fact": fact, "file": file} for fact, file in self.unknown]
        return out

    @classmethod
    def from_dict(cls, data: Mapping) -> Fingerprint:
        """The inverse of `to_dict`. Raises `ValueError` on another schema."""
        if data.get("schema") != SCHEMA:
            raise ValueError(f"not a {SCHEMA} fingerprint")
        values = {}
        for name in FACTS:
            value = data.get(name, UNKNOWN)
            values[name] = tuple(value) if isinstance(value, list) else value
        values["unknown"] = tuple(sorted((str(u["fact"]), str(u["file"]))
                                         for u in data.get("unknown", ())))
        return cls(**values, source=str(data.get("source", "case")))

    def to_json(self) -> str:
        """`to_dict` as canonical JSON: the bytes `digest` hashes."""
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))

    def digest(self) -> str:
        """SHA-256 of `to_json`."""
        return hashlib.sha256(self.to_json().encode()).hexdigest()

    def known(self, fact: str) -> bool:
        """Whether `fact` was read."""
        return getattr(self, fact) != UNKNOWN

    def unknown_files(self, fact: str) -> tuple[str, ...]:
        """The files `fact` would have come from, when it was not read."""
        return tuple(file for f, file in self.unknown if f == fact)

    @property
    def time_class(self) -> str:
        """`steady`, `time_accurate` (a fixed or a controlled step), `pseudo_time` (local time
        stepping, a pseudo-steady march) or `unknown`."""
        return TIME_CLASS[self.time_marching]

    def membership(self) -> tuple[tuple[str, object], ...]:
        """The envelope membership key: (fact, value) for each of `MEMBERSHIP`, in order, a list
        of words as a tuple. Hashable; equal for two runs of one kind whatever their time step,
        its control or their turbulence model."""
        return tuple((name, getattr(self, name)) for name in MEMBERSHIP)

    def membership_dict(self) -> dict:
        """`membership` as JSON-ready data."""
        return {k: list(v) if isinstance(v, tuple) else v for k, v in self.membership()}

    def membership_digest(self) -> str:
        """SHA-256 of `membership_dict` as canonical JSON: the key the envelope stores."""
        return membership_digest_of(self.membership_dict())

    @property
    def pair(self):
        """The (fork, version) pair the `fork` fact names (`pair_of_fact`), or None."""
        return pair_of_fact(self.fork)


assert tuple(f.name for f in fields(Fingerprint)) == (*FACTS, "unknown", "source")


# ---------------------------------------------------------------- the pair in membership
def pair_id(pair) -> str:
    """A (fork, version) pair as the `fork` fact writes it, and as the envelope keys a kind on
    its pair (TRD APL-6 as amended 27 Nov 2026): `esi-v2406`, `foundation-12`; the fork alone
    when the version is unread (`foundation`). The one rule: the fact `_fork` reads and the
    envelope's pairs are both written by it."""
    fork, version = pair
    return f"{fork}-{version}" if version else str(fork)


def pair_of_fact(value) -> object:
    """The `courant.forks.Pair` a `fork` fact names (`pair_id`'s inverse), or None: a fork
    alone (`foundation`, a case only that fork runs), `unknown`, or a fork `courant.forks` does
    not name."""
    from courant import forks

    if not isinstance(value, str):
        return None
    for fork in sorted(forks.FORKS, key=len, reverse=True):     # `foam-extend` before a prefix
        if value.startswith(fork + "-") and len(value) > len(fork) + 1:
            return forks.Pair(fork, value[len(fork) + 1:])
    return None


def membership_digest_of(membership: Mapping) -> str:
    """SHA-256 of a membership key (`Fingerprint.membership_dict`'s shape) as canonical JSON:
    the digest the envelope stores beside it, and checks it against (APL-6)."""
    text = json.dumps(dict(membership), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


# ---------------------------------------------------------------- reading
class _NotRead(Exception):
    """A fact that could not be read; `files` names where it would have come from."""

    def __init__(self, *files: str):
        super().__init__(", ".join(files))
        self.files = files


def read_fingerprint(case_dir: str | os.PathLike[str], *, solver: str | None = None,
                     config=None, log_text: str | None = None,
                     deep: bool = False) -> Fingerprint:
    """The fingerprint of the case at `case_dir`, read as its solver reads it. `log_text` is the
    run's log: its banner gives the fork (`courant.forks.read`), its Exec line the solver and
    whether the run was parallel, and its `Create mesh for time` the start (the mesh read,
    `courant.case.mesh.solver_mesh`). `solver` is the program the log's `Exec` names
    (`solvers.solver_exec`; taken from `log_text` when not given): what ran wins over
    `controlDict`'s `application`. `config` is a `CaseConfig` already read from this case
    with `regions=True` (the verifier's own reading under `--checks next`), so the case reader
    is not run twice; without it the case is read here. `deep` is the verdict's
    `version.banner_depth` (behind `--checks next`, P-FINGERPRINT-FORK-DEPTH): the fork is read
    from the banner where `courant.forks.banner(deep=True)` finds it, as the verdict's own version
    line reads it; by default from the log's first `forks.LOG_HEAD` characters, as in 0.7.x.
    Never raises: a fact not read is `UNKNOWN`."""
    return read_kind(case_dir, solver=solver, config=config, log_text=log_text, deep=deep)[0]


def read_kind(case_dir: str | os.PathLike[str], *, solver: str | None = None,
              config=None, log_text: str | None = None, deep: bool = False
              ) -> tuple[Fingerprint, str, tuple[str, ...]]:
    """(`read_fingerprint`, the march `ddtSchemes` declares, the files the march would have come
    from when it is `UNKNOWN`), from one reading of the case. The march (`MARCH`) is the time
    march's first step alone (`_Reading._declared_march`): `steady`, `time_accurate` or `local`;
    never `unknown` for want of a fork, an outer loop or a time-step control. `deep` as
    `read_fingerprint` takes it."""
    from courant.case import foamguard
    from courant.case.config import CaseConfig

    case = os.fspath(case_dir)
    if solver is None and log_text:
        ran = solvers.solver_exec(log_text)
        solver = ran.program if ran is not None else None
    # Always guarded, as before; foamlib as the caller's mode reads it (`case.foam_linear`, TRD
    # VER-23): the pipeline, preflight and `courant spec` set it, so a default caller reads with
    # foamlib as it ships even once the names that read the fingerprint are promoted.
    with foamguard.guarded(True):
        seen = None
        if config is None:
            from courant import forks

            # ADP-1's one reading of the run (`forks.read`), made once: the case reader's solver
            # lookups take its pair (APL-8) and the fingerprint's fork is it (`_Reading._fork`).
            seen = forks.read(log_text or "", case, deep=deep)
            try:
                config = CaseConfig.from_foam(case, buoyancy=False, directives=True,
                                              zero_unlisted=True, regions=True, solver=solver,
                                              pair=forks.pair_of(seen))
            except Exception:  # noqa: BLE001 - the case reader failed: every fact it gives unknown
                config = None
        reading = _Reading(config, solver, case, log_text, deep=deep, seen=seen)
        fp = reading.fingerprint()
        names = list(config.regions) if config is not None and config.regions else []
        try:
            return fp, MARCH[reading._declared_march(names)], ()
        except _NotRead as exc:
            return fp, UNKNOWN, tuple(exc.files)
        except Exception:  # noqa: BLE001 - never raises (read_fingerprint)
            return fp, UNKNOWN, ("system/fvSchemes",)


def fingerprint_of(config, *, solver: str | None = None,
                   log_text: str | None = None, deep: bool = False) -> Fingerprint:
    """The fingerprint a `CaseConfig` alone gives (a stored configuration view: a corpus
    `case.json`, the Courant Test's runs, an MCP `case_json`), with no case directory: the facts
    only the case's files give (the mesh, finite area, models, interfaces, a laminar stress
    model, an ESI per-field PIMPLE `residualControl`) are `UNKNOWN`, and `source` is `"view"`,
    so whoever reads it can tell a run judged without its case directory. `deep` as
    `read_fingerprint` takes it."""
    return _Reading(config, solver, None, log_text, deep=deep).fingerprint()


class _Reading:
    def __init__(self, config, solver: str | None, case: str | None,
                 log_text: str | None = None, *, deep: bool = False, seen=None):
        self.config, self.case, self.log_text = config, case, log_text or None
        self.deep = deep
        #: ADP-1's reading of the run (`forks.SolverVersion`) when the caller made it
        #: (`read_kind`), so `_fork` does not read it again; None: `_fork` reads it.
        self.seen = seen
        app = solver or (config.solver if config is not None else None)
        self.app = str(app) if app else None
        #: The (fork, version) pair the solver lookups take (APL-8): the configuration's
        #: (`CaseConfig.pair`); with none, that of the reading given (`seen`); else None.
        if config is not None or seen is None:
            self.pair = getattr(config, "pair", None)
        else:
            from courant import forks

            self.pair = forks.pair_of(seen)
        self.from_log = bool(solver)
        self.unknown: set[tuple[str, str]] = set()

    # ------------------------------------------------------------ helpers
    def _lost(self, rel: str) -> bool:
        """Whether the case reader could not read `rel` (absent when required, or unreadable)."""
        c = self.config
        return c is None or rel in c.unreadable or rel in c.missing

    def _hidden(self, rel: str, *keys: str) -> bool:
        """Whether one of `keys` (or a key under it) in `rel` is written through a directive the
        case reader did not follow (`CaseConfig.unread_keys`; `unread_values` alone, from an older
        view, hides the whole file)."""
        c = self.config
        if c is None:
            return True
        report = c.unread_keys.get(rel)
        if report is None:
            return rel in c.unread_values
        for group in report.split("; "):
            for path in group.rsplit(" (", 1)[0].split(", "):
                if any(path == k or path.startswith(k + "/") for k in keys):
                    return True
        return False

    def _path(self, rel: str) -> str:
        return os.path.join(str(self.case), *rel.split("/"))

    def _exists(self, rel: str) -> bool | None:
        """Whether `rel` is there (a link followed); None when that cannot be told (`_there`)."""
        return _there(str(self.case), rel)

    def _known_app(self) -> bool:
        return solvers.is_known(self.app, "next", pair=self.pair)

    def _base(self) -> str | None:
        return solvers._base(self.app) if self.app else None

    def fingerprint(self) -> Fingerprint:
        c = self.config
        regions = self._fact(("regions",), self._regions)
        # A case read as regions (`CaseConfig.regions`, only for a solver that reads them) has
        # no default region: its dictionaries are its regions'.
        names = list(c.regions) if c is not None and c.regions else []
        application = self._fact(("application",), self._application)
        self.fork = fork = self._fact(("fork",), self._fork)
        marching = self._fact(("time_marching",), lambda: self._time_marching(names))
        mesh, mesh_type = self._fact(("mesh", "mesh_type"), lambda: self._mesh(names))
        phases = self._fact(("phases",), self._phases)
        finite_area = self._fact(("finite_area",), self._finite_area)
        models = self._fact(("models",), lambda: self._models(names))
        interfaces = self._fact(("interfaces",), lambda: self._interfaces(names))
        turbulence, model = self._fact(("turbulence", "turbulence_model"),
                                       lambda: self._turbulence(names))
        return Fingerprint(application=application, fork=fork, time_marching=marching, mesh=mesh,
                           mesh_type=mesh_type, phases=phases, regions=regions,
                           finite_area=finite_area, models=models, interfaces=interfaces,
                           turbulence=turbulence, turbulence_model=model,
                           unknown=tuple(sorted(self.unknown)),
                           source="case" if self.case is not None else "view")

    def _fact(self, names: tuple[str, ...], read):
        """`read()` for the facts `names` (a tuple of values when there are several), or
        `UNKNOWN` for each with the files `_NotRead` names; any other exception is a fact not read
        from where it was being read, and never escapes."""
        try:
            return read()
        except _NotRead as exc:
            files = exc.files
        except Exception:  # noqa: BLE001 - never raises (module docstring)
            files = (_WHERE[names[0]],)
        self.unknown |= {(name, f) for name in names for f in files}
        return UNKNOWN if len(names) == 1 else (UNKNOWN,) * len(names)

    # ------------------------------------------------------------ the facts
    def _application(self) -> str:
        if self.app is None or (not self.from_log
                                and self._hidden("system/controlDict", "application")):
            raise _NotRead("system/controlDict")
        return self.app

    def _fork(self) -> str:
        """`<fork>-<version>` (`esi-v2406`, `foundation-12`) or the fork alone, as
        `courant.forks.read` reads it from the log's banner, else from the headers of the files
        the run wrote; failing both, `foundation` for a case only that fork can run (an
        application in `FOUNDATION_ONLY`, or a `constant/momentumTransport` and no
        `constant/turbulenceProperties`, which v2406's turbulence models read). Else `unknown`
        (the log's banner is where it would have come from: "log").

        The banner is `forks.banner`'s, the one reading of where it is: with `deep`
        (`version.banner_depth`, behind `--checks next`) in the log's first `forks.BANNER_SCAN`
        characters, past a cluster's preamble too, where the verdict's version line finds it, so
        the two read the same banner within one verdict (P-FINGERPRINT-FORK-DEPTH); by default in
        its first `forks.LOG_HEAD`, as in 0.7.x. A fork read there that is not the measured
        envelope's (`esi-v2406`) places the run outside it (`applicability.in_envelope`), as it
        does for a banner at the log's head. With no banner, the case's file headers are read
        without the log's last time step that bounds the version line's reading of them
        (`fields.log_time`; graph/proposals.yaml P-FINGERPRINT-FORK-UNTIL)."""
        from courant import forks

        seen = self.seen if self.seen is not None else forks.read(
            self.log_text or "", self.case, deep=self.deep)
        if seen.fork is not None:
            return pair_id((seen.fork, seen.version))
        if self._base() in FOUNDATION_ONLY:
            return "foundation"
        if self.case is not None and self._exists("constant/momentumTransport") \
                and self._exists("constant/turbulenceProperties") is False:
            return "foundation"
        raise _NotRead("log")

    def _time_marching(self, region_names: list[str]) -> str:
        """The time march, from `ddtSchemes/default` (`STEADY_DDT`, `TIME_ACCURATE_DDT`,
        `LOCAL_DDT`; any other scheme is `unknown`), or, when the declaration was not read, from
        the solver: steady by construction (v2406's tables, `solvers.is_steady`), else `unknown`.

        A time-accurate march is `pseudo_steady` (D2, as amended by the review of 18 Nov 2026)
        when it is driven toward a steady state:
        - ESI's PIMPLE with more than one outer corrector (`nOuterCorrectors`) and a PIMPLE
          `residualControl`: each step iterated to convergence, at a step chosen large (RM-39's
          angledDuct: deltaT 1, 50 outer correctors). v2406's `pimpleControl::loop`
          (src/finiteVolume/cfdTools/general/solutionControl/pimpleControl/pimpleControl.C)
          uses that `residualControl` in `criteriaSatisfied` only to leave one step's outer
          loop early; `runTime.run()` runs to `endTime` whatever the residuals do. So the class
          names the march, not the stop.
        - a transient solver looping on `simple.loop()` with a SIMPLE `residualControl`
          (`solvers.residual_control_loop`: scalarTransportFoam, thermoFoam, solidFoam,
          overLaplacianDyMFoam), whose `simpleControl::criteriaSatisfied` does end the run.

        Otherwise `transient_controlled` when `adjustTimeStep yes` on a solver that reads it
        (`solvers.honours_adjust_time_step`), `transient_fixed` when not (a known solver that
        ignores it included).

        These are v2406's semantics, read on a run whose `fork` is not read, or names a pair whose
        generated solver table records v2406's solution controls (`pimpleControl`,
        `simpleControl`, `Time`: `solvers.controls_as_v2406`, APL-16). On any other pair
        (OpenFOAM.org's `foamRun` ends the run on PIMPLE's `residualControl`; a pair with no
        table), only a steady march is read; the rest is `unknown`. A multi-region
        case's `ddtSchemes` are its regions' and are not read: steady when its solver is steady
        by construction, `unknown` otherwise.

        Under `solvers.by_pair` a run whose pair has no table (no banner and no file header read)
        does not know whether its solver loops on `simple.loop()` (`solvers.residual_control_loops`
        is None, APL-8): a SIMPLE `residualControl` written leaves the march `unknown` (from the
        log, where the pair would have come from), and a SIMPLE block not read leaves it `unknown`
        as for a solver that does, never transient as for a solver the tables give no SIMPLE loop
        (T-VER-TABLES criterion 2)."""
        c = self.config
        march = self._declared_march(region_names)
        if march == "steady":
            return "steady"
        if self.fork != UNKNOWN and not solvers.controls_as_v2406(pair=pair_of_fact(self.fork)):
            raise _NotRead("log")
        if march == "lts":
            return "lts"
        solution = "system/fvSolution"
        loops = solvers.residual_control_loops(self.app, pair=self.pair)
        if loops is None or loops == ("SIMPLE",):
            if self._lost(solution) or self._hidden(solution, "SIMPLE"):
                raise _NotRead(solution)
            if c.residual_control.get("SIMPLE"):
                if loops is None:
                    raise _NotRead("log")
                return "pseudo_steady"
        if self._hidden(solution, "PIMPLE"):
            raise _NotRead(solution)
        if (c.n_outer_correctors or 1) > 1:
            if c.residual_control.get("PIMPLE"):
                return "pseudo_steady"
            if self.case is None:                     # a view holds no per-field entries
                raise _NotRead(solution)
            if self._pimple_residual_control():
                return "pseudo_steady"
        control = "system/controlDict"
        if self._lost(control) or self._hidden(control, "adjustTimeStep"):
            raise _NotRead(control)
        if not c.adjust_timestep:
            return "transient_fixed"
        if solvers.honours_adjust_time_step(self.app, "next", pair=self.pair):
            return "transient_controlled"
        if self._known_app():
            return "transient_fixed"
        raise _NotRead(control)

    def _declared_march(self, region_names: list[str]) -> str:
        """`steady`, `time_accurate` or `lts`, from `ddtSchemes/default` (`_ddt_class`), or, when
        the declaration was not read, `steady` for a solver steady by construction; else
        `_NotRead`. The first step of `_time_marching`, and the march `read_kind` reports."""
        c = self.config
        if c is None:
            raise _NotRead("system/fvSchemes")
        schemes = "system/fvSchemes"
        declared = (not region_names and not self._lost(schemes)
                    and not self._hidden(schemes, "ddtSchemes") and bool(c.ddt_scheme))
        if not declared:
            if solvers.is_steady(self.app, "next", pair=self.pair):
                return "steady"
            raise _NotRead(*([f"system/{r}/fvSchemes" for r in region_names] or [schemes]))
        march = _ddt_class(c.ddt_scheme)
        if march is None:
            raise _NotRead(schemes)
        return march

    def _pimple_residual_control(self) -> bool:
        """Whether `system/fvSolution`'s PIMPLE block writes a `residualControl` with an entry,
        in either fork's form (ESI's per-field dictionaries, which `CaseConfig` does not keep)."""
        from courant.case._foam_reader import _get

        rel = "system/fvSolution"
        f = _open(self._path(rel), rel)
        block = _get(f, "PIMPLE", "residualControl")
        if block is None:
            return False
        if not isinstance(block, Mapping):
            raise _NotRead(rel)
        return len(block) > 0

    def _mesh(self, region_names: list[str]) -> tuple[str, str]:
        """(mesh, mesh_type) from `constant/dynamicMeshDict` (`read_mesh_motion`). No file, or
        `staticFvMesh`: static. A multi-region case's meshes are its regions'
        (`constant/<region>/dynamicMeshDict`): static when no region and no top level holds one,
        `unknown` otherwise."""
        from courant.case.motion import read_mesh_motion

        if self.case is None:
            raise _NotRead("constant/dynamicMeshDict")
        if region_names:
            rels = ["constant/dynamicMeshDict",
                    *(f"constant/{r}/dynamicMeshDict" for r in region_names)]
            there = [self._exists(rel) for rel in rels]
            if any(t is not False for t in there):
                raise _NotRead(*(rel for rel, t in zip(rels, there, strict=True)
                                 if t is not False))
            return "static", "staticFvMesh"
        rel = "constant/dynamicMeshDict"
        _top_entries(self._path(rel), rel)               # a top-level directive: not read (M3)
        motion = read_mesh_motion(self.case)
        if motion is None:
            return "static", "staticFvMesh"
        if motion.by == "dynamicFvMesh":
            kind = MESH_KINDS.get(str(motion.kind))
            if kind is None:
                raise _NotRead("constant/dynamicMeshDict")
            return kind, str(motion.kind)
        if motion.by in ORG_MESH_KINDS:
            return ORG_MESH_KINDS[motion.by], motion.by
        raise _NotRead("constant/dynamicMeshDict")       # "unreadable"

    def _regions(self) -> int:
        """1 for a known single-region solver (whatever `regionProperties` a case holds, it
        never reads one); the regions `constant/regionProperties` names for a solver that reads
        regions (`CaseConfig.regions`, read under `regions=True`); otherwise `unknown`. With no
        known solver, a case with no `regionProperties` is one region."""
        rel = "constant/regionProperties"
        c = self.config
        if self.app and solvers.is_multi_region(self.app, pair=self.pair):
            if c is not None and c.regions:
                return len(c.regions)
            raise _NotRead(rel)
        if self.app and self._known_app():
            return 1
        if self.case is not None and self._exists(rel) is False:
            return 1
        raise _NotRead("system/controlDict" if not self.app else rel)

    def _phases(self) -> int:
        """How many phases the solver's phase list names. A v2406 solver outside
        `applications/solvers/multiphase` solves one phase (a multi-region one, one per fluid
        region, `solvers.is_multi_region_multiphase` aside). A multiphase or unknown solver (or
        any solver of a pair with no table, `solvers.is_multiphase` None): the first list
        read of `constant/phaseProperties` (Euler phase systems), `transportProperties` (the VoF
        family, `CaseConfig.phases`) and `thermophysicalProperties` (compressibleInterFoam and
        its kin); `unknown` when none is read."""
        base = self._base()
        if solvers.is_multi_region_multiphase(base, pair=self.pair):
            raise _NotRead("constant/regionProperties")
        # OpenFOAM.org's `foamRun` and `foamMultiRun` run a solver module the reader does not
        # read (`solver incompressibleVoF;`), so they say nothing of the phases.
        if self.app and self._known_app() \
                and solvers.is_multiphase(base, pair=self.pair) is False \
                and base not in (solvers.pimple_convergence_solvers(pair=self.pair) or ()):
            return 1
        from courant.case._foam_reader import PHASE_PROPERTIES, read_phase_list

        tried: list[str] = []
        lists = [PHASE_PROPERTIES.replace(os.sep, "/"), "constant/transportProperties",
                 "constant/thermophysicalProperties"]
        for rel in lists:
            if rel == "constant/transportProperties":
                c = self.config
                if c is not None and c.phases and not self._lost(rel) \
                        and not self._hidden(rel, "phases"):
                    return len(c.phases)
                tried.append(rel)
                continue
            if self.case is None:
                tried.append(rel)
                continue
            try:
                names = read_phase_list(self.case, rel)
            except (OSError, ValueError):
                tried.append(rel)
                continue
            if names is not None:
                return len(names)
            tried.append(rel)
        raise _NotRead(*tried)

    def _finite_area(self) -> bool:
        if self.case is None:
            raise _NotRead(*FINITE_AREA)
        found = finite_area_files(self.case, note=True)
        if found is None:
            raise _NotRead(*FINITE_AREA)
        return bool(found)

    def _models(self, region_names: list[str]) -> tuple[str, ...]:
        """The models the case declares that add fields or sources (module docstring), sorted.
        A model file that exists and cannot be read whole makes the list `unknown`, naming it."""
        roots = [f"{r}/" for r in region_names] or [""]
        rels = [f"constant/{root}{name}" for root in roots
                for name in ("radiationProperties", "MRFProperties", "porosityProperties")]
        rels += [f"{where}/{root}{name}" for root in roots
                 for where, name in (*SOURCE_FILES, *CONSTRAINT_FILES)]
        if self.case is None:
            raise _NotRead(*rels)
        found: set[str] = set()
        lost: list[str] = []
        for rel in rels:
            try:
                found |= self._model_file(rel)
            except _NotRead:
                lost.append(rel)
        if lost:
            raise _NotRead(*lost)
        return tuple(sorted(found))

    def _model_file(self, rel: str) -> set[str]:
        from courant.case._foam_reader import _switch
        from courant.case.reads import plain_or_gz

        path = plain_or_gz(self._path(rel))
        entries = _top_entries(path, rel)
        if entries is None:
            return set()
        name = rel.rsplit("/", 1)[-1]
        top = dict(entries)
        if name == "radiationProperties":
            model = top.get("radiationModel", "none")
            if not isinstance(model, str) or not _WORD.fullmatch(model):
                raise _NotRead(rel)
            on = _switch(top.get("radiation", True))
            if on is None:
                raise _NotRead(rel)
            return {"radiation"} if model != "none" and on else set()
        declared = [(k, v) for k, v in entries if isinstance(v, Mapping)]
        out: set[str] = set()
        for _key, body in declared:
            active = _switch(body.get("active", True))
            if active is None:
                raise _NotRead(rel)
            if not active:
                continue
            if name == "MRFProperties":
                out.add("MRF")
            elif name == "porosityProperties":
                out.add("porosity")
            else:
                kind = body.get("type")
                if not isinstance(kind, str) or not _WORD.fullmatch(kind):
                    raise _NotRead(rel)
                out.add(f"{name}:{kind}")
        return out

    def _interfaces(self, region_names: list[str]) -> tuple[str, ...]:
        """The coupled patch types of the mesh the solver read (module docstring), sorted. Which
        mesh that is is `courant.case.mesh.solver_mesh`'s one rule: the case's own at the
        instance its start time reads (a `<time>/polyMesh` at or before the start, else
        `constant/polyMesh`), or a parallel run's ranks, each region's for a multi-region case.
        A case decomposed beside its own mesh with no log to say which ran: the two must agree,
        else `unknown`."""
        from pathlib import Path

        from courant.case.mesh import _instance, ran_parallel, rank_dirs, solver_mesh

        dirs = [f"constant/{r}/polyMesh" for r in region_names] or ["constant/polyMesh"]
        if self.case is None:
            raise _NotRead(*(f"{d}/boundary" for d in dirs))
        start = self._start()
        found: set[str] = set()
        for region, d in zip(region_names or [None], dirs, strict=True):
            mesh = solver_mesh(self.case, self.log_text, start=start, region=region,
                               by_solver=True, pair=self.pair)
            if mesh.why is not None or not mesh.dirs:
                raise _NotRead(f"{mesh.where}/boundary")
            types = _coupled_in(mesh.dirs, f"{mesh.where}/boundary")
            if mesh.decomposed and ran_parallel(self.log_text) is None \
                    and not mesh.where.startswith("processor"):
                ranks = f"processor*/{d}/boundary"
                theirs = []
                for rank in rank_dirs(Path(self.case)):
                    inst, _why = _instance(rank, start, region)
                    if inst is None:
                        raise _NotRead(ranks)
                    theirs.append(inst)
                if not theirs or _coupled_in(theirs, ranks) != types:
                    raise _NotRead(ranks)
            found |= types
        return tuple(sorted(found))

    def _start(self) -> float | None:
        """The time the run started from, as conformance reads it (`AsRun.start`: the log's
        `Create mesh for time`, else `controlDict`'s `startFrom`/`startTime`); None when that is
        not known."""
        from courant.spec.as_run import AsRun, Run

        run = Run(self.log_text, "log", exit_code=None) if self.log_text else None
        try:
            name, _how = AsRun(str(self.case), run, pair=self.pair).start
            return float(name) if name is not None else None
        except Exception:  # noqa: BLE001 - the start not known: solver_mesh says what that means
            return None

    def _turbulence(self, region_names: list[str]) -> tuple[str, str]:
        """(turbulence, turbulence_model): from each fluid region's turbulence dictionary for a
        multi-region case, each phase's (`<file>.<phase>`, `IOobject::groupName`) for a phase
        system whose phases have their own, else the case's (`TURBULENCE_FILES`, the first
        there). `none` for a solver that builds no turbulence model."""
        if solvers.builds_no_turbulence_model(self._base(), pair=self.pair):
            return "none", "none"
        if self.case is None:
            return self._turbulence_of_config()
        from courant.case._foam_reader import TURBULENCE_FILES

        groups: list[tuple[str, ...]]
        if region_names:
            fluid = self._fluid_regions(region_names)
            groups = [tuple(f"constant/{r}/{f.split('/')[-1]}" for f in TURBULENCE_FILES)
                      for r in fluid]
        else:
            groups = self._phase_groups(TURBULENCE_FILES) or [TURBULENCE_FILES]
        if not groups:
            raise _NotRead(*TURBULENCE_FILES)
        seen = {self._turbulence_file(group) for group in groups}
        if len(seen) == 1:
            return next(iter(seen))
        return "mixed", "mixed"

    def _turbulence_of_config(self) -> tuple[str, str]:
        """From a configuration view alone: the regime and the RAS or LES model it holds; a
        laminar stress model is not in a view, so `unknown`."""
        c = self.config
        rel = "constant/turbulenceProperties"
        if c is None or c.regions or self._lost(rel) or self._lost("constant/momentumTransport"):
            raise _NotRead(rel)
        sim = (c.turbulence_type or "").strip()
        if sim not in ("laminar", "RAS", "LES"):
            raise _NotRead(rel)
        if sim == "laminar":
            self.unknown.add(("turbulence_model", rel))
            return sim, UNKNOWN
        if c.turbulence_switch is False:
            return sim, "off"
        if not c.turbulence_model or not _WORD.fullmatch(c.turbulence_model):
            raise _NotRead(rel)
        return sim, c.turbulence_model

    def _fluid_regions(self, region_names: list[str]) -> list[str]:
        from courant.case._foam_reader import read_region_properties

        try:
            kinds = read_region_properties(str(self.case)) or {}
        except (OSError, ValueError) as exc:
            raise _NotRead("constant/regionProperties") from exc
        solid = set(kinds.get("solid", ()))
        return [r for r in region_names if r not in solid]

    def _phase_groups(self, files: tuple[str, ...]) -> list[tuple[str, ...]]:
        """Each phase's turbulence files, when `constant/phaseProperties` lists phases and one of
        them has its own (`turbulenceProperties.<phase>`); [] otherwise."""
        from courant.case._foam_reader import read_phase_properties
        from courant.case.reads import plain_or_gz

        try:
            phases = read_phase_properties(str(self.case))
        except (OSError, ValueError):
            phases = None
        if not phases:
            return []
        groups = [tuple(f"{f}.{p}" for f in files) for p in phases]
        if not any(os.path.exists(plain_or_gz(self._path(rel))) for g in groups for rel in g):
            return []
        return groups

    def _turbulence_file(self, candidates: tuple[str, ...]) -> tuple[str, str]:
        """(turbulence, turbulence_model) from the first of `candidates` that is there
        (`turbulence_in`, the one reading)."""
        return turbulence_in(str(self.case), candidates)


def _there(case: str, rel: str) -> bool | None:
    """Whether `rel` is there in `case` (a link followed); None when that cannot be told (a
    confinement refuses it, MCP-3, or a directory on the way cannot be searched)."""
    from courant.case.reads import may_read, unknown

    p = os.path.join(case, *rel.split("/"))
    if not may_read(p):
        return None
    if unknown(p) is not None:
        return None
    return os.path.exists(p)


def turbulence_in(case: str, candidates: tuple[str, ...]) -> tuple[str, str]:
    """(turbulence, turbulence_model) from the first of `candidates` (case-relative turbulence
    dictionaries) that is there: the one reading of what a turbulence dictionary selects, read
    whole (a top-level directive or macro is not read, M3; `_open`, guarded and noted, VER-14) or
    `_NotRead`. `laminar` with its stress model (`Stokes` when no `laminar` block is written,
    laminarModel.C), `RAS` or `LES` with the model, or `off` when its `turbulence` switch is off.
    The fingerprint's turbulence fact and `region_is_laminar` (TRD VER-37) ask it."""
    from courant.case._foam_reader import _entries_of, _get, turbulence_entries
    from courant.case.reads import plain_or_gz

    for rel in candidates:
        if _there(case, rel) is None:
            raise _NotRead(rel)
        path = plain_or_gz(os.path.join(case, *rel.split("/")))
        if not os.path.lexists(path):
            continue
        f = _open(path, rel)
        _directive_free(_entries_of(f), rel)          # a top-level directive: not read (M3)
        data = turbulence_entries(f)
        sim = str(data.get("turbulence_type", "")).strip()
        if sim not in ("laminar", "RAS", "LES"):
            raise _NotRead(rel)
        if sim == "laminar":
            block = _get(f, "laminar")
            if block is None:
                return "laminar", "Stokes"                # laminarModel.C, no `laminar` block
            model = _get(f, "laminar", "model") or _get(f, "laminar", "laminarModel")
            if not isinstance(model, str) or not _WORD.fullmatch(model):
                raise _NotRead(rel)
            return "laminar", model
        if data.get("turbulence_switch") is False:
            return sim, "off"
        model = data.get("turbulence_model")
        if not isinstance(model, str) or not _WORD.fullmatch(model):
            raise _NotRead(rel)
        return sim, model
    raise _NotRead(candidates[-1])


def region_is_laminar(case: str, region: str) -> bool:
    """TRD VER-37 (T-REGION-LAMINAR): whether `region`'s own turbulence dictionaries
    (`TURBULENCE_FILES` under `constant/<region>/`) are read whole as laminar: at least one is
    there, and every one there reads `laminar` (`turbulence_in`, each asked alone). v2406 opens
    `turbulenceProperties` (`turbulenceModel::propertiesName`), OpenFOAM.org `momentumTransport`;
    both are asked, so a region holding the two is laminar only when both say so. False for
    anything else: a file absent everywhere, one that cannot be told there, read only in part,
    a macro or directive, RAS or LES. Read-only; each file read is noted (VER-14)."""
    from courant.case._foam_reader import TURBULENCE_FILES
    from courant.case.reads import plain_or_gz

    found = False
    for rel in (f"constant/{region}/{f.split('/')[-1]}" for f in TURBULENCE_FILES):
        there = _there(case, rel)
        if there is None:
            return False
        if not os.path.lexists(plain_or_gz(os.path.join(case, *rel.split("/")))):
            continue
        try:
            sim, _model = turbulence_in(case, (rel,))
        except _NotRead:
            return False
        if sim != "laminar":
            return False
        found = True
    return found


#: Where each fact is read from, for a reading that failed in a way no reader named.
_WHERE = {
    "application": "system/controlDict", "fork": "log", "time_marching": "system/fvSchemes",
    "mesh": "constant/dynamicMeshDict", "mesh_type": "constant/dynamicMeshDict",
    "phases": "constant/transportProperties", "regions": "constant/regionProperties",
    "finite_area": "system/finite-area", "models": "constant/fvOptions",
    "interfaces": "constant/polyMesh/boundary", "turbulence": "constant/turbulenceProperties",
    "turbulence_model": "constant/turbulenceProperties",
}


def declared_in(fact: str) -> str:
    """The file a fact of `FACTS`, or of `MEMBERSHIP`, is declared in (`time_class` is the time
    march's): what a specification item recording the fact names as its `file` (TRD APL-11)."""
    return _WHERE["time_marching" if fact == "time_class" else fact]


def is_coupled_type(patch_type: str | None) -> bool:
    """Whether a patch type couples two sets of faces of the domain: a cyclic one (`cyclic`,
    `cyclicAMI`, `cyclicACMI`, `cyclicSlip`, ...) or a non-conformal interface
    (`courant.case.motion.is_interface_type`). A `processor` patch (`processorCyclic` too) joins
    the pieces of a decomposed mesh, not two parts of the domain, and is not one."""
    from courant.case.motion import is_interface_type

    t = str(patch_type or "")
    return not t.startswith("processor") and ("cyclic" in t or is_interface_type(t))


def finite_area_files(case_dir: str | os.PathLike[str], zero_dirs: tuple[str, ...] = ("0",), *,
                      note: bool = False) -> list[str] | None:
    """The finite-area paths the case holds (`FINITE_AREA`, and `<zero>/finite-area/` for each of
    `zero_dirs` that is a directory), case-relative, in that order; None when whether one is
    there cannot be told (a directory on the way that cannot be searched). Nothing is opened.
    With `note`, the regular files found, and those directly inside a directory found, are noted
    for the manifest (VER-14): their presence is what was read. The one rule of a finite-area
    case, the fingerprint's and `scripts/tutorial_coverage.py`'s."""
    import stat

    from courant.case.reads import kind, may_read
    from courant.case.reads import note as note_read

    case = os.fspath(case_dir)
    rels = [*FINITE_AREA]
    for z in zero_dirs:
        there = kind(os.path.join(case, z))
        if there is None:
            return None
        if there:
            rels.append(f"{z}/finite-area")
    found = []
    for rel in rels:
        p = os.path.join(case, *rel.split("/"))
        if not may_read(p):
            return None
        is_dir, is_file = kind(p), kind(p, stat.S_ISREG)
        if is_dir is None or is_file is None:
            return None
        if rel.endswith("/finite-area") and rel.split("/")[0] in zero_dirs and not is_dir:
            continue
        if not (is_dir or os.path.exists(p)):
            continue
        found.append(rel)
        if note and is_file:
            note_read(p)
        elif note and is_dir:
            try:
                names = sorted(os.listdir(p))
            except OSError:
                continue
            for n in names:
                if kind(os.path.join(p, n), stat.S_ISREG):
                    note_read(os.path.join(p, n))
    return found


def _processors(case: str) -> list[str]:
    try:
        names = os.listdir(case)
    except OSError:
        return []
    return sorted((n for n in names if _PROCESSOR.fullmatch(n)), key=lambda n: int(n[9:]))


def _open(path: str, rel: str):
    """`path` parsed by foamlib through the guarded read (`_foam_reader._parse`: noted once read,
    VER-14; `foamguard`), or `_NotRead(rel)` when it cannot be read whole."""
    from foamlib import FoamFile

    from courant.case._foam_reader import _parse
    from courant.case.reads import may_read

    if not may_read(path):
        raise _NotRead(rel)
    f = FoamFile(path)
    try:
        _parse(f, path)
    except Exception as exc:                            # not read whole
        raise _NotRead(rel) from exc
    return f


def _top_entries(path: str, rel: str) -> list[tuple[str, object]] | None:
    """The top-level entries of the dictionary at `path`, in order (`_foam_reader._entries_of`),
    None when there is no such file. `_NotRead(rel)` when it cannot be read, or holds a directive
    or a macro at its top level, which may declare entries this reading does not see."""
    from courant.case._foam_reader import _entries_of
    from courant.case.reads import kind, may_read

    if not may_read(path):
        raise _NotRead(rel)
    there = kind(path)
    if there is None:
        raise _NotRead(rel)
    if not os.path.lexists(path):
        return None
    return _directive_free(_entries_of(_open(path, rel)), rel)


def _directive_free(entries: list[tuple[str, object]], rel: str) -> list[tuple[str, object]]:
    """`entries`, or `_NotRead(rel)` when one at the top level is a directive (`#include`,
    `#includeEtc`, ...) or a macro (`$name`), either of which may write what is read."""
    if any(k.startswith(("#", "$")) for k, _ in entries) or any(
            isinstance(v, str) and "$" in v for _, v in entries):
        raise _NotRead(rel)
    return entries


def _ddt_class(scheme: str | None) -> str | None:
    """`steady`, `time_accurate` or `lts` for a `ddtSchemes/default` as written; None for any
    other (module docstring, `STEADY_DDT`, `TIME_ACCURATE_DDT`, `LOCAL_DDT`)."""
    words = str(scheme or "").split()
    if words[:1] == ["bounded"]:
        words = words[1:]
    if not words:
        return None
    if words == ["steadyState"]:
        return "steady"
    if words[0] in LOCAL_DDT and len(words) == 1:
        return "lts"
    if words[0] == "CrankNicolson":
        try:
            psi = float(words[1]) if len(words) == 2 else None
        except ValueError:
            psi = None
        return "time_accurate" if psi is not None and 0.0 <= psi <= 1.0 else None
    if words[0] in TIME_ACCURATE_DDT and len(words) == 1:
        return "time_accurate"
    return None


def _coupled_in(dirs, where: str) -> set[str]:
    """The coupled patch types of the polyMesh directories `dirs` (`polymesh.read_boundary`,
    plain or `.gz`, noted), or `_NotRead(where)`."""
    from courant.case.polymesh import read_boundary
    from courant.case.reads import plain_or_gz

    found: set[str] = set()
    for d in dirs:
        try:
            patches = read_boundary(plain_or_gz(os.path.join(os.fspath(d), "boundary")),
                                    binary=True)
        except Exception as exc:                        # not read: unknown
            raise _NotRead(where) from exc
        # A coupled patch with no faces couples nothing (T-APPLIES-1's review, B1: an idle
        # `cyclicACMI` with `nFaces 0` is no interface, and must not move the run's kind).
        found |= {p.type for p in patches if is_coupled_type(p.type) and p.n > 0}
    if any(not _WORD.fullmatch(t) for t in found):
        raise _NotRead(where)
    return found
