"""Preflight: the checks no timestep can change, before the solver spends anything (TRD PRE-1 to PRE-3).

A viscosity in the wrong units, a solver told to stop at a tolerance of 0.1, relaxation switched
off on a steady loop, a boundary that fixes both pressure and velocity: these are in the case
before the first timestep, and every core-hour the run then spends is spent on a result that
cannot be trusted. Preflight reads the case as it stands and says so. It needs no log.

It runs the existing checkers on the configuration and mesh metrics alone, and keeps only the
findings that are fully determined by them (`SETUP_FINDINGS`). Their thresholds are the
checkers' own, set before this module existed. Everything that needs the run (residuals, the
Courant number, conservation, bounding) is listed under "not checked before the run".

Read-only, deterministic, offline: the same invariants as `courant verify` (INV-1 to INV-8).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from courant.verify.schema import InputFile, Reason, ToolInfo, canonical_json, manifest, num

SCHEMA = "courant.preflight/1"
PreflightValue = Literal["SETUP_FAULT", "NO_SETUP_FAULT_FOUND", "NOT_ASSESSABLE"]

#: PRE-2: the findings a timestep cannot change. Each is computed from the case alone.
SETUP_FINDINGS = frozenset({
    "physics.nu", "solver.loose_tolerance", "scheme.relaxation", "bc.overconstrained",
    "mesh.negative_volume", "mesh.non_orthogonality", "mesh.skewness", "mesh.aspect_ratio",
})

#: The default's sentence. v0.5.0's said "residuals, the Courant number, conservation, bounding"
#: are checked once the run exists, which overstated: under the default no check judges
#: conservation, the log's continuity error is reported and graded only when it is not finite,
#: and the boundary flux balance is not read (TRD VER-18). Corrected in 0.6.0 (S, 22 Oct 2026,
#: H-PREFLIGHT-CONSERVATION): every default preflight document changes in this sentence alone, a
#: named GATE-13 change, and no verdict moves.
NEEDS_THE_RUN = ("Run behaviour (residuals, the Courant number, bounding) is checked once the "
                 "run exists: courant verify or courant watch. Conservation is not judged by "
                 "default: the continuity error the log prints is reported, and graded only when "
                 "it is not finite; the balance of the boundary flux is read only by courant "
                 "verify --checks next.")
#: The sentence under `--checks next` while the boundary flux balance (VER-18) is read only there.
NEEDS_THE_RUN_NEXT = ("Run behaviour (residuals, the Courant number, bounding) is checked once "
                      "the run exists: courant verify or courant watch. Conservation is judged "
                      "only by courant verify --checks next, as the balance of the boundary flux "
                      "in the latest time's phi, on a run that must balance (steady, or an "
                      "incompressible solver's) and whose phi it can read; the continuity error "
                      "the log prints is reported, and graded only when it is not finite.")
#: The sentence once VER-18 is on by default (`checks.PROMOTE_MASS_FLUX_PHI`, 0.7.0), in both modes.
NEEDS_THE_RUN_FLUX = ("Run behaviour (residuals, the Courant number, bounding) is checked once "
                      "the run exists: courant verify or courant watch. Conservation is judged "
                      "by courant verify as the balance of the boundary flux in the latest "
                      "time's phi, on a run that must balance (steady, or an incompressible "
                      "solver's) and whose phi it can read; the continuity error the log prints "
                      "is reported, and graded only when it is not finite.")
NO_MESH = "Mesh quality was not checked: no checkMesh output was found."
#: The mesh files were read for the cell aspect ratio only (TRD VER-7a).
MESH_PARTIAL = ("Mesh quality was read from constant/polyMesh for the cell aspect ratio only: no "
                "checkMesh output was found, so skewness, non-orthogonality and negative volumes "
                "were not checked.")
NO_CONFIG = "No readable case configuration was found (system/, constant/)."
#: Under `decide.applicability` (D5): the next action when a rule of practice not measured on
#: this kind of case found something in the setup (named under "not checked before the run").
PRACTICE_ACTION = ("A rule of practice not measured on this kind of case found something in the "
                   "setup (see what was not checked): review each finding named against this "
                   "case before spending compute on it.")


def needs_the_run(checks: str = "default") -> str:
    """What the run is needed for, in the words true of this `--checks` mode."""
    from courant.verify.checks import MASS_FLUX_PHI, NEXT, enabled

    if not enabled(MASS_FLUX_PHI, checks):
        return NEEDS_THE_RUN
    return NEEDS_THE_RUN_NEXT if MASS_FLUX_PHI in NEXT else NEEDS_THE_RUN_FLUX


class PreflightRun(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str
    solver: str | None
    inputs: tuple[InputFile, ...]


class Preflight(BaseModel):
    model_config = ConfigDict(frozen=True, populate_by_name=True)

    schema_: str = Field(default=SCHEMA, alias="schema")
    tool: ToolInfo
    run: PreflightRun
    verdict: PreflightValue
    reasons: tuple[Reason, ...]
    probable_causes: tuple[str, ...]
    not_checked: tuple[str, ...]
    next_action: str | None

    def to_json(self) -> str:
        return canonical_json(self.model_dump(mode="json", by_alias=True))


def _checkers():
    from courant.diagnosis.checkers import (
        BoundaryConfigChecker,
        CaseIntegrityChecker,
        MeshChecker,
        PhysicsChecker,
        SchemeToleranceChecker,
    )

    # CaseIntegrityChecker says which dictionary could not be read; it is never a setup fault.
    return [MeshChecker(), SchemeToleranceChecker(), BoundaryConfigChecker(), PhysicsChecker(),
            CaseIntegrityChecker()]


def _found(config, mesh, checks: str) -> list:
    from courant.diagnosis.checkers import CheckContext, run_all_checkers

    if config is None:
        return []
    # Before the solve: no log, so no (fork, version) read (APL-8).
    return list(run_all_checkers(CheckContext(run_id="preflight", events=[], config=config,
                                              mesh=mesh, log_text="", checks=checks,
                                              pair=None),
                                 checkers=_checkers()))


def _setup(found: list) -> list:
    return [f for f in found if f.id in SETUP_FINDINGS and f.severity.value != "info"]


def setup_not_checked(config, checks: str = "default") -> list[str]:
    """What the units and boundary rules read none of on this case, in a sentence each (TRD
    PRE-7; the hard-proofing audit, 21 Oct 2026): `courant preflight`'s `not_checked` and `courant
    verify`'s `not_assessed` say it, where they were silent. Reporting, in both modes; no finding.

    - The viscosities `physics.nu` reads are `courant.case.viscosity.viscosities`' (the one
      definition). By default it reads the top-level `nu` only, so the ones only
      `physics.nu.solved` (PRE-6, `--checks next`) reads, a `mu` and each phase's `nu`, are named.
      When even `next` reads none, that is said in both modes.
    - By default `bc.overconstrained` asks `p` (v0.5.0's rule); a case whose solver solves
      `p_rgh`, which `bc.solved_pressure` (PRE-5, `--checks next`) asks, is named. Which
      pressures it asks is `CaseConfig.solved_pressures`, the one definition."""
    from courant.case.viscosity import viscosities
    from courant.verify import sentences

    if config is None:
        return []
    out: list[str] = []
    # A region's viscosity (VER-3e) is said only in the mode that reads it: a view from elsewhere
    # carrying `region_thermo` changes no default sentence (the review of T-MULTI-REGION-2, M1).
    every = tuple(v for v in viscosities(config, "next") if v.region is None or v in
                  viscosities(config, checks))
    if not every:
        out.append(sentences.VISCOSITY_NONE)
    else:
        read = viscosities(config, checks)
        unread = [v for v in every if v not in read]
        parts = []
        if any(v.source == "mu" for v in unread):
            parts.append("mu in constant/thermophysicalProperties")
        phases = [v.phase for v in unread if v.phase is not None]
        if phases:
            parts.append(f"the nu of phases {', '.join(phases)} in constant/transportProperties")
        if parts:
            out.append(sentences.viscosity_next_only(parts))
    if set(config.solved_pressures("next")) - set(config.solved_pressures(checks)):
        out.append(sentences.PRESSURE_P_RGH)
    return out


def setup_findings(config, mesh, checks: str = "default") -> list:
    """The setup-determined findings at WARN or above, for a config and mesh (PRE-2)."""
    return _setup(_found(config, mesh, checks))


def preflight_views(run_id: str, config_view: dict | None, mesh_view: dict | None,
                    inputs: tuple[InputFile, ...] = (), solver: str | None = None, *,
                    checks: str = "default", computed_here: bool = False,
                    regions_partial: bool = False, fingerprint=None) -> Preflight:
    """The preflight on captured views (`_views`); `fingerprint` is the case directory's, under
    `decide.applicability` (TRD APL-4)."""
    return _views(run_id, config_view, mesh_view, inputs, solver, checks=checks,
                  computed_here=computed_here, regions_partial=regions_partial,
                  fingerprint=fingerprint)[0]


def _views(run_id: str, config_view: dict | None, mesh_view: dict | None,
           inputs: tuple[InputFile, ...] = (), solver: str | None = None, *,
           checks: str = "default", computed_here: bool = False,
           regions_partial: bool = False, fingerprint=None, case_dir: str | None = None):
    """The preflight on captured views. `checks` is `--checks` (GATE-13): under the default, a
    mesh view computed from the mesh files (VER-7a) is not read, as v0.5.0 did not compute it.
    `computed_here`: the mesh view is `preflight_path`'s own reading of the case directory, so
    VER-7d's fields computed from `constant/polyMesh` stand; from any other view they are dropped
    (`MeshQuality.from_view`), as `courant verify` drops them; and the configuration view is its
    own reading too, so VER-13a's `ddt_read_whole` stands, where a view from anywhere else (an
    MCP `case_json`, a sidecar) states it and it is dropped (`CaseConfig.from_view`), as
    `courant verify` drops it (the review of hp6/final). `regions_partial`: `preflight_path`
    found checkMesh logs for some regions of a multi-region case and not all
    (`mesh.regions_checkmesh_partial`; VER-3e, `case.regions.whole`), said as verify says it."""
    from courant import __version__
    from courant.case.config import CaseConfig
    from courant.case.mesh import MeshQuality
    from courant.verify import sentences
    from courant.verify.checks import DECIDE_APPLICABILITY, enabled
    from courant.verify.pipeline import _finding_input, _kb, limitations
    from courant.verify.sentences import (
        fields_not_found,
        is_field,
        not_found,
        skewness_zero_area,
    )

    config = CaseConfig.from_view(config_view, read_here=computed_here)
    mesh = MeshQuality.from_view(mesh_view, computed_here=computed_here)
    if mesh is not None and mesh.source is not None and \
            not enabled("mesh.aspect_ratio.polymesh", checks):
        mesh = mesh_view = None
    run = PreflightRun(id=run_id, solver=solver or getattr(config, "solver", None), inputs=inputs)
    from courant.case.foamguard import not_linear
    from courant.verify.checks import FOAM_LINEAR

    tool = ToolInfo(version=__version__, checks="next" if checks == "next" else None,
                    foamlib=not_linear(enabled(FOAM_LINEAR, checks)))
    every = _found(config, mesh, checks)
    unread = limitations(every, config, checks)  # what could not be read, as verify says
    if config is None or config.nothing_read():   # PRE-1: no case dictionary was read at all
        return Preflight(tool=tool, run=run, verdict="NOT_ASSESSABLE", reasons=(),
                         probable_causes=(), not_checked=(NO_CONFIG, *unread, needs_the_run(checks)),
                         next_action="Run preflight on a case directory with system/ and constant/."
                         ), None
    decision = None
    held: list[tuple[str, str]] = []
    if enabled(DECIDE_APPLICABILITY, checks):
        # TRD APL-4: a setup fault is a finding that may decide (`policy.deciding`, the one
        # definition): a rule of practice outside the measured envelope is not one.
        decision = _decision(every, config, solver, checks, fingerprint, case_dir)
        every = list(decision.findings)
    else:
        # Without the decision, a law is still asked its own condition, as `courant verify`
        # asks it (`policy.held_by_own_condition`, the one place): a supersonic inlet's p and U
        # are no setup fault.
        from courant.verify import policy

        every, held = policy.held_by_own_condition(
            every, config=config, solver=solver or getattr(config, "solver", None),
            case_dir=case_dir, checks=checks)
    found = _setup(every)
    reasons = tuple(Reason(
        code=f.id, kind="finding", severity="critical" if f.severity.value == "critical" else "warn",
        summary=f.title + (f": {f.detail}" if f.detail else ""),
        input=_finding_input(f, "case", mesh_view), method=f"checker {f.checker} (setup only)",
        threshold=num(f.threshold), value=num(f.value)) for f in found)
    causes = tuple(dict.fromkeys(code for f in found for code in f.suggests))
    action = None
    for code in causes:
        entry = _kb().get(code)
        if entry is not None and entry.canonical_fixes:
            action = f"Suggested, not applied: {entry.canonical_fixes[0].description}"
            break
    # VER-3e: a start field said apart from the dictionaries under `case.regions.whole` only.
    apart = enabled("case.regions.whole", checks)
    not_checked = ([needs_the_run(checks)]
                   + ([not_found(d)] if (d := [n for n in config.missing
                                                 if not (apart and is_field(n))]) else [])
                   + ([fields_not_found(f)] if (f := [n for n in config.missing
                                                      if apart and is_field(n)]) else [])
                   + unread + ([NO_MESH] if mesh is None else
                               [MESH_PARTIAL] if mesh.source is not None else [])
                   + ([sentences.MESH_REGIONS_PARTIAL] if regions_partial else []))
    skew_set_aside = skewness_zero_area(mesh)       # VER-7d, as verify says it
    if skew_set_aside:
        not_checked.append(skew_set_aside)
    not_checked += setup_not_checked(config, checks)
    not_checked += [sentences.finding_held(code, why) for code, why in held]
    verdict: PreflightValue = "SETUP_FAULT" if reasons else "NO_SETUP_FAULT_FOUND"
    if reasons and action is None:
        action = "Correct the setup above before spending compute on this run."
    # VER-5.19 (APL-3, APL-4 as amended; D5): a setup finding of a rule of practice the envelope
    # kept from deciding (`decision.caps`) is no setup fault: the verdict stays
    # NO_SETUP_FAULT_FOUND (NOT_ASSESSABLE means no readable configuration only, PRE-1), and the
    # finding is named under what was not checked.
    capped = tuple(c for c in (decision.caps if decision is not None else ())
                   if c.code in SETUP_FINDINGS)
    if not reasons and capped:
        not_checked.append(sentences.practice_not_measured(capped))
        action = PRACTICE_ACTION
    return Preflight(tool=tool, run=run, verdict=verdict, reasons=reasons,
                     probable_causes=causes, not_checked=tuple(not_checked),
                     next_action=action), decision


def _decision(findings, config, solver: str | None, checks: str, fingerprint=None,
              case_dir: str | None = None):
    """What may decide among the pre-run findings (TRD APL-4, `policy.deciding`): with the case
    directory's fingerprint, or, with none (a sidecar, an MCP `case_json`), the view's, on which
    applicability is not assessed."""
    from courant.case.fingerprint import fingerprint_of
    from courant.verify import policy

    if fingerprint is None:
        fingerprint = fingerprint_of(config, solver=solver)
    return policy.deciding(findings, (), fingerprint, config=config,
                           solver=solver or getattr(config, "solver", None), checks=checks,
                           case_dir=case_dir)


def preflight_decision(path: str | Path, case_json: str | Path | None = None, *,
                       checks: str = "default"):
    """The pre-run check's decision (TRD APL-4) under `decide.applicability`, else None: what
    decided, what abstained and why, the advisories. `preflight_path`'s verdict rests on it; the
    document does not hold it (T-COVERAGE-SCHEMA emits it)."""
    from courant.verify.checks import DECIDE_APPLICABILITY, enabled

    if not enabled(DECIDE_APPLICABILITY, checks):
        return None
    return _path(path, case_json, checks=checks)[1]


def preflight_path(path: str | Path, case_json: str | Path | None = None, *,
                   checks: str = "default") -> Preflight:
    """A case directory (read with foamlib), or a corpus sidecar's captured views (`_path`)."""
    return _path(path, case_json, checks=checks)[0]


def _path(path: str | Path, case_json: str | Path | None = None, *, checks: str = "default"):
    """A case directory (read with foamlib), or a corpus sidecar's captured views. With
    `checks="next"` (GATE-13) a case with no checkMesh log has its aspect ratio computed from
    `constant/polyMesh` (VER-7a)."""
    from courant.verify.checks import (
        CASE_BRACED_VALUES,
        CASE_MERGE_WITH_VALUE,
        DECIDE_APPLICABILITY,
        FOAM_GUARD,
        FOAM_LINEAR,
        NEIGHBOUR_PADDING,
        enabled,
    )
    from courant.verify.ingest import InputError, read_sidecar, refuse_path

    enabled("", checks)                                 # refuse an unknown mode first

    refuse_path(path, checks)                           # VER-25: a Windows path, an archive
    path = Path(path)
    if case_json is not None:
        meta = read_sidecar(case_json)
        views = (meta.get("config") or meta.get("config_view"),
                 meta.get("mesh") or meta.get("mesh_view"))
        return _views(Path(case_json).name.replace(".case.json", ""), *views,
                      (InputFile.of(Path(case_json), Path(case_json).name),),
                      meta.get("solver"), checks=checks)
    if not path.is_dir():
        raise InputError(f"preflight needs a case directory (or --case-json): {path}")
    from courant.case.config import CaseConfig
    from courant.case.foamguard import guarded
    from courant.case.mesh import read_mesh_quality, regions_checkmesh_partial
    from courant.case.polymesh import as_init_mesh
    from courant.case.reads import recording

    fingerprint = None
    with recording(path) as reads, guarded(enabled(FOAM_GUARD, checks),  # VER-14's recorder
                                           linear=enabled(FOAM_LINEAR, checks)), \
            as_init_mesh(enabled(NEIGHBOUR_PADDING, checks)):   # VER-41: `neighbour` as read
        try:
            config_view = CaseConfig.from_foam(
                str(path), buoyancy=enabled("physics.laminar_regime", checks),
                directives=enabled("case.directives", checks),
                zero_unlisted=enabled("case.zero_unlisted", checks),
                regions=enabled("case.regions", checks),            # VER-3d, behind next
                regions_whole=enabled("case.regions.whole", checks),  # VER-3e, behind next
                merge_values=enabled(CASE_MERGE_WITH_VALUE, checks),  # DO-2, behind next
                compressed=enabled("case.zero_compressed", checks),  # VER-3f, behind next
                patches=enabled("case.boundary_patches", checks),   # VER-3g, behind next
                pair=None,                      # before the solve: no log, no pair read (APL-8)
                braced=enabled(CASE_BRACED_VALUES, checks),         # VER-34, behind next
            ).model_dump(mode="json")
        except Exception:                               # noqa: BLE001
            config_view = None
        # The aspect ratio from the mesh files (VER-7a), behind --checks next until 0.6.0.
        regions = (config_view or {}).get("regions") or None
        mesh = read_mesh_quality(str(path),
                                 polymesh=enabled("mesh.aspect_ratio.polymesh", checks),
                                 regions=regions,
                                 by_solver=enabled("case.regions.whole", checks),  # VER-3e
                                 pair=None)
        if enabled(DECIDE_APPLICABILITY, checks):     # APL-3: the case's kind, as it is read
            from courant.case.fingerprint import read_fingerprint

            fingerprint = read_fingerprint(
                str(path), config=CaseConfig.from_view(config_view, read_here=True))
    # VER-3e (`case.regions.whole`): some regions have a checkMesh log and not all, as verify
    # says it (`mesh.regions_checkmesh_partial`, the one predicate).
    partial = enabled("case.regions.whole", checks) and regions_checkmesh_partial(str(path),
                                                                                    regions)
    return _views(path.name, config_view,
                  mesh.model_dump(mode="json") if mesh is not None else None,
                  manifest(path, reads.paths()), checks=checks, computed_here=True,
                  regions_partial=partial, fingerprint=fingerprint, case_dir=str(path))


def render_text(p: Preflight) -> str:
    out = [f"PREFLIGHT {p.verdict}", f"RUN       {p.run.id}" + (f" · {p.run.solver}" if p.run.solver else "")]
    if p.reasons:
        out += ["", "SETUP FAULTS (found before any timestep)"]
        for i, r in enumerate(p.reasons, 1):
            out.append(f"  {i:<2} {r.code} — {r.summary}")
            out.append(f"     read    {r.input}")
            if r.value is not None or r.threshold is not None:
                out.append(f"     value   {r.value or '—'}   threshold {r.threshold or '—'}")
    if p.probable_causes:
        out += ["", "PROBABLE CAUSES"] + [f"  {c}" for c in p.probable_causes]
    out += ["", "NOT CHECKED BEFORE THE RUN"] + [f"  - {s}" for s in p.not_checked]
    if p.next_action:
        out += ["", f"NEXT  {p.next_action}"]
    return "\n".join(out) + "\n"
