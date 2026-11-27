"""The verification graph, end to end (TRD §2).

ingest → parse → facts → checks → diagnose → policy → verdict.

Every node here is deterministic, and nothing in this module calls a model
(INV-1). The Courant Test and the verifier's certification call
`verify_inputs`, the same function users call, so there is no second path
that could drift from the product (ARC-4).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import TYPE_CHECKING, cast

from courant import forks
from courant.case import wordre
from courant.case.reads import Reads, recording
from courant.events import EventKind
from courant.events.diverged import divergences, is_divergence
from courant.verify import checks, policy, sentences
from courant.verify.outcome import SPEC_INTEGRITY_RULES
from courant.verify.schema import (
    InputFile,
    ProbableCause,
    Reason,
    RunInfo,
    RunInputs,
    Stats,
    ToolInfo,
    Verdict,
    manifest,
    merge,
    num,
)
from courant.verify.verdict2 import VerdictV2, extracted_unconfirmed, to_v2

from courant.case.solvers import solver_exec  # noqa: E402 - one Exec reading, conformance's too

if TYPE_CHECKING:
    from courant.verification.grade import TrustReport as _TrustReport
    from courant.verify.applicability import Decision
    from courant.verify.coverage import Annotations
    from courant.verify.schema import VerdictValue

#: What each checker reads when it is not the log (INV-2: a reason names its input).
_CHECKER_INPUT = {
    "mesh": "log.checkMesh (mesh quality metrics)",
    "scheme": "system/fvSchemes",
    "bc": "0/ boundary conditions",
    "physics": "constant/transportProperties or constant/thermophysicalProperties",
    "case": "case dictionaries",
}
_ID_INPUT = {"solver.": "system/fvSolution",
             "physics.laminar_regime": ("the solver log (Reading g), constant/g, 0/T, 0/p, "
                                        "constant/thermophysicalProperties or "
                                        "constant/transportProperties, constant/polyMesh "
                                        "(wall faces), and the mesh extent (log.checkMesh or "
                                        "constant/polyMesh)")}


#: A mesh finding's input when the metric was computed from the mesh files (VER-7a).
_POLYMESH_INPUT = "constant/polyMesh (cell aspect ratio)"
#: TRD VER-22's name in `checks.NEXT`: the heat balance from the wall heat flux the run wrote.
ENERGY_WALLHEATFLUX = checks.ENERGY_WALLHEATFLUX     # its NEXT name, defined once
#: VER-5b: `physics.laminar_unstable`'s input when it cites a Reynolds number, which it does only
#: under `--checks next` (its `threshold` is then the flow's turbulent bound).
_REYNOLDS_INPUT = ("the solver log (its start, transport and laminar stress models), "
                   "constant/transportProperties, U at the start and the mesh the solver read "
                   "(wall and inlet faces)")


def _cited_input(f) -> str | None:
    """VER-5b: the input of a `physics.laminar_unstable` that cites a regime number (it carries
    that number's turbulent bound as its threshold; under the default it never does)."""
    from courant.case import regime

    if f.id != "physics.laminar_unstable" or f.threshold is None:
        return None
    if f.threshold == regime.RE_EXTERNAL_TURBULENT:
        return _REYNOLDS_INPUT
    if f.threshold == regime.RA_TRANSITION:
        return _ID_INPUT["physics.laminar_regime"]
    return None


def _finding_input(f, log_name: str, mesh_view: dict | None = None) -> str:
    from courant.case.mesh import POLYMESH_SOURCE

    base = _cited_input(f) or next((v for k, v in _ID_INPUT.items() if f.id.startswith(k)), None)
    if f.checker == "mesh" and (mesh_view or {}).get("source") == POLYMESH_SOURCE:
        base = _POLYMESH_INPUT
    base = base or _CHECKER_INPUT.get(f.checker) or log_name
    if f.location and f.location not in base:
        where = f"t = {f.location}" if f.location.replace(".", "", 1).isdigit() else f.location
        return f"{base} ({where})"
    return base


def limitations(findings, config=None) -> list[str]:
    """The not-checked sentences of the findings that report Courant's own inability to read an
    input (`policy.READER_LIMITATIONS`: a dictionary that could not be reached, opened or
    parsed, a value not read as the solver read it), each in `limitation`'s words. `courant
    verify` and `courant preflight` both say them."""
    return [limitation(f, config) for f in findings if f.id in policy.READER_LIMITATIONS]


@lru_cache(maxsize=1)
def _kb():
    from courant.diagnosis.kb_data import build_default_kb

    return build_default_kb()


def _fields(case_dir: str | None, last: float | None = None, mode: str = "default",
            config=None):
    """What the field reader read (TRD VER-7b), or None for no case directory. Under `--checks
    next` (`fields.log_time`) it stops at `last`, the log's last time step, and
    (`conservation.mass_flux.phi`, VER-18) it reads the boundary flux from that time's `phi`.
    Its viscosity is the case reader's (`config`, read in the verify's mode; `fields.case_nu`):
    one reader of nu, so a nu written through a macro is one number to the setup rules and to
    the field checks (TRD VER-3b; T-VER3B-ONE)."""
    if not case_dir:
        return None
    try:
        from courant.verification._fluid_reader import read_fields
        from courant.verification.fields import case_nu

        # VER-18: the boundary flux from the `phi` of the time read (on by default from 0.7.0,
        # on RM-37's result: `checks.PROMOTE_MASS_FLUX_PHI`).
        fluxes = checks.enabled(checks.MASS_FLUX_PHI, mode)
        # The region files are the reading check's item (e) and its "not checked" line: a mode
        # without the check (0.7.x's default) lists none and reads nothing for them, so it keeps
        # 0.7.x's document, manifest included, byte for byte.
        regions = checks.enabled(checks.READING_CHECK, mode)
        if last is not None and checks.enabled("fields.log_time", mode):
            data = read_fields(case_dir, fluxes=fluxes, until=last, regions=regions)
        else:
            data = read_fields(case_dir, fluxes=fluxes, regions=regions)
        data.nu = case_nu(config)
        return data
    except Exception:                                   # noqa: BLE001
        return None


def parser_for(inputs: RunInputs, config):
    """The log parser the verdict reads `inputs`' log with, its settings from `inputs.checks`:
    the one place (the verdict and the HTML report's chart, `html._series_from_inputs`; the
    fourth review of 0.8.0). VER-20: a multi-region log's residuals keyed by region
    (`log.regions`), foamMultiRun's prefixed lines, a `Region: fluid1 Courant Number` line read as
    its region's whatever the name ends in (`log.regions.courant`; review of 0.7.0, A5-1)."""
    from courant.case.solvers import is_multi_run
    from courant.watcher.parser import LogParser

    return LogParser(run_id=inputs.run_id, regions=checks.enabled("log.regions", inputs.checks),
                     multirun=is_multi_run(_solver(inputs, config)),
                     region_courant_first=checks.enabled(checks.REGION_COURANT, inputs.checks))


def _regions_unread(read, judged_on) -> tuple[str, ...]:
    """The files the run wrote under its time's region directories (`FieldData.regions_unread`,
    `_fluid_reader.region_files`: read off the disk) that no check read: less the files a check
    judged on (`judged_on`: the files each heat balance that was judged names, `Balance.files`,
    the energy-flow balance's `phi`, `T` and `U` of an open region, VER-22 (c)). Not the
    manifest's notes: a file whose bytes were read and did not parse is noted there (VER-14,
    `reads.reading`) and judged by nothing, so it stays named (the second review of 0.8.0,
    minor 3)."""
    listed = tuple(getattr(read, "regions_unread", None) or ())
    done = set(judged_on or ())
    return tuple(f for f in listed if f not in done)


def _shown_time(t: float) -> str:
    return format(t, ".10g")


def _field_sentences(read, last: float | None, config) -> list[str]:
    """What "not assessed" says about the fields (TRD VER-7b): which time was read against the
    log's last step (`Run.last_time`, the one definition), what was left unread or read on some
    ranks only, and NO_FIELDS when there were none to read."""
    from courant.verification._fluid_reader import after

    out: list[str] = []
    used = bool(getattr(read, "internal", None))
    if read is not None and read.unread:
        out.append(sentences.fields_unread(read.source_time, read.unread))
    elif not used and read is not None and read.regions_unread:
        out.append(sentences.fields_in_regions(read.regions_unread))
    elif not used:
        out.append(sentences.fields_none_by_log(_shown_time(last))
                   if read is not None and read.after_log and last is not None
                   else sentences.NO_FIELDS)
    if read is None:
        return out
    if read.partial and read.source_time is not None:
        out.append(sentences.fields_partly_read(read.source_time, read.partial))
    if read.after_log and last is not None:
        out.append(sentences.fields_left_after_log(read.after_log, _shown_time(last)))
    if read.later_ranks is not None and read.source_time is not None:
        out.append(sentences.fields_ranks_later(read.source_time, read.later_ranks))
    if used and last is not None and read.source_time is not None:
        period = config.write_period() if config is not None else None
        if after(read.source_time, last):
            out.append(sentences.fields_after_log(read.source_time, _shown_time(last)))
        elif period is not None and read.later_ranks is None and \
                last - float(read.source_time) > period * (1 + 1e-6):   # the ranks hold them
            out.append(sentences.fields_early(read.source_time, _shown_time(last),
                                              later_left=bool(read.after_log)))
    return out


def _zero_components(fields, events, config, mode: str, last: float | None):
    """VER-16b: the velocity components the latest U shows to be zero to machine precision
    (`convergence.zero_components`) that the residual bar would judge: solved in the log's last
    step with residuals, on a run held to the bar (`convergence.judged_on_the_bar`), and only in
    a U read at that step, `last` (`Run.last_time`), by the one rule conformance compares times
    with (`as_run._same_time`). () else, so a transient run, a log with no U solve and a case
    whose U was not read change nothing, and neither does a U from another time: under the
    default the field reader reads the latest time directory whatever the log's last step
    (`fields.log_time` is behind `--checks next`), and a U another run left after it, or the
    run's own from before its end, says nothing of the components this run's last step solved
    (the review of hp6/integrate: a no-swirl run's later U set aside the stalled Uz of a rerun
    with swirl). Such a U can only add a reject, as in v0.5.0, never remove one."""
    from courant.spec.as_run import _same_time
    from courant.verification.convergence import (
        final_residuals, judged_on_the_bar, zero_components)

    if fields is None or last is None or not judged_on_the_bar(config, mode):
        return ()
    at = getattr(fields, "source_time", None)
    try:
        if not _same_time(float(at if at is not None else fields.time), last):
            return ()
    except (TypeError, ValueError):
        return ()
    solved = final_residuals(events)
    return tuple(c for c in zero_components(fields) if c.name in solved)


def _zero_sentence(zero, read) -> list[str]:
    if not zero:
        return []
    time = getattr(read, "source_time", None) or format(getattr(read, "time", 0.0), "g")
    return [sentences.zero_components(zero, time)]


def _residual_scope(events, config, inputs: RunInputs):
    """APL-9's `convergence.ResidualScope` of the run, under `residual.flow_fields` (behind
    `--checks next`); None under the default. The solver is the one the verdict names
    (`_solver`), the phases the case reader's (`CaseConfig.phases`). No species are given: no
    reader of `courant` reads the thermophysical model's species (a specie's residual then stays
    unplaced, and is judged). No region family is given: no reader the verdict runs reads a
    pyrolysis or surface-film region model's file, so their names stay unplaced too."""
    if not checks.enabled(checks.RESIDUAL_FLOW_FIELDS, inputs.checks):
        return None
    from courant.verification.convergence import residual_scope

    return residual_scope(events, _solver(inputs, config),
                          phases=getattr(config, "phases", None))


def _not_flow_sentence(scope, events) -> list[str]:
    """APL-9's line: the residuals of a non-flow family a residual check would have read
    (`convergence.read_by_the_residual_checks`), set aside. None said for a field the log
    reported only where no check reads it (a VoF solver's pcorr before its first step)."""
    if scope is None or not scope.apart:
        return []
    from courant.verification.convergence import read_by_the_residual_checks

    read = read_by_the_residual_checks(events)
    apart = [(name, family) for name, family in scope.apart if name in read]
    return [sentences.residuals_not_flow(apart)] if apart else []


def _judgement_sentences(events, config, mode: str, zero: tuple[str, ...],
                         set_aside=frozenset()) -> list[str]:
    """What the residual judgement read and did not hold against the run, from the judgement the
    residual checks make (`convergence.judge_residuals`, the same exclusions), under `--checks
    next` only: VER-16c's note (`residual.control.floor`), the `residualControl` tolerances below
    the residual target the run's fields did not reach; and VER-3b's (`residual.control`, where
    the keywords are read at all), the keywords the matcher did not evaluate that may set a
    field's bar or relaxation (`ResidualJudgement.unevaluated`). Under the default nothing is
    asked, and nothing is said."""
    if not checks.enabled("residual.control", mode):
        return []
    from courant.verification.convergence import judge_residuals

    judged = judge_residuals(events, config, mode, exclude=zero, set_aside=set_aside)
    if judged is None:
        return []
    out = []
    if judged.unmet and checks.enabled("residual.control.floor", mode):
        out.append(sentences.tolerances_unmet(judged.unmet))
    if judged.unevaluated:
        out.append(sentences.keywords_not_evaluated(judged.unevaluated))
    return out


def _steady_courant_sentence(events, config, log_text: str | None,
                             mode: str = "default") -> list[str]:
    """VER-13a's sentence, when the log printed a Courant number on a declared steady case:
    under `--checks next` only (`cfl.steady`); under the default, none."""
    from courant.diagnosis.checkers import steady_courant
    from courant.verification.convergence import peak_courant

    why = steady_courant(config, log_text, mode)
    peak = peak_courant(events) if why else None
    return [] if peak is None else [sentences.COURANT_STEADY.format(co=f"{peak:.3g}", why=why)]


def _skip_detail(result, reynolds_read: bool) -> str:
    """A skipped check's line. `regime.reynolds` says it is not implemented because nothing feeds
    it a length scale (VER-7c); where VER-5b read the case's Reynolds number (under `--checks
    next`, for physics.laminar_unstable alone) that reason is not true, so the line says what is:
    the check is not fed from it (`sentences.REYNOLDS_NOT_FED`)."""
    from courant.verification.checks import REYNOLDS_NOT_IMPLEMENTED

    if reynolds_read and result.check_code == "regime.reynolds" and \
            result.detail == REYNOLDS_NOT_IMPLEMENTED:
        return sentences.REYNOLDS_NOT_FED
    return result.detail


def _reynolds_reader(inputs: RunInputs, config, run):
    """VER-5b's Reynolds reading for the checks (`CheckContext.read_reynolds`), under `--checks
    next` (`physics.laminar_unstable.regime`) and for a case directory only: the case's files
    the solver read, read inside this verdict's recording, so each joins its manifest (VER-14).
    None under the default, or for a log or a sidecar, which hold no mesh."""
    from courant.diagnosis.checkers import LAMINAR_REGIME

    if not inputs.case_dir or run is None or not checks.enabled(LAMINAR_REGIME, inputs.checks):
        return None
    from courant.case.reynolds import reynolds_number

    return lambda: reynolds_number(inputs.case_dir, config, run)


def _still_reader(inputs: RunInputs, config, run):
    """VER-5b's other reading (`CheckContext.read_still`), on the same terms: whether the case's
    files show that buoyancy alone moves its fluid (`courant.case.reynolds.buoyancy_alone`),
    without which physics.laminar_regime's Rayleigh number sets nothing aside. None under the
    default, or for a log or a sidecar, which hold no mesh and no fields: their Rayleigh number,
    if they state one, never sets a run aside."""
    from courant.diagnosis.checkers import LAMINAR_REGIME

    if not inputs.case_dir or run is None or not checks.enabled(LAMINAR_REGIME, inputs.checks):
        return None
    from courant.case.reynolds import buoyancy_alone

    return lambda temperatures: buoyancy_alone(inputs.case_dir, config, run, temperatures)


def _solver(inputs: RunInputs, config) -> str | None:
    """`run.solver`: the log's solver (`solvers.solver_exec`, conformance's one reading: the last
    Exec line that names a solver, not a log's first, which may be a mesher's), else the
    caller's hint, else the deck's `application`."""
    ex = solver_exec(inputs.log_text)
    if ex is not None:
        return ex.program
    if inputs.solver_hint:
        return inputs.solver_hint
    return getattr(config, "solver", None) if config is not None else None


def verify_inputs(inputs: RunInputs) -> VerdictV2:
    """The verdict on `inputs`, as `courant.verdict/2` (GATE-1..GATE-3). `.to_v1()` gives the
    same decision as `courant.verdict/1`, byte for byte (ARC-16).

    The policy decides once, in version 1's words (`verify_inputs_v1`), and `to_v2` maps it.
    For a case directory, the graph runs inside one recording, so every case file it reads
    (field files, monitors, every location conformance compares) is noted by the reader that
    read it and joins the ingest's manifest (VER-14). For a log, the manifest is the ingest's.

    `run.fork` and `run.solver_version` are what ADP-1 read (`courant.forks`); version 1 has
    no field for them.
    """
    return decide_inputs(inputs)[0]


def decide_inputs(inputs: RunInputs) -> tuple[VerdictV2, Decision | None]:
    """`verify_inputs`' verdict and, under `decide.applicability` (TRD APL-4, `--checks next`),
    the decision it rests on (`policy.deciding`: what decided, what abstained and why, the
    advisories, the fingerprint); None under the default. Under `verdict.coverage` (TRD APL-5)
    the verdict states it too: its `advisories`, its `coverage` and each reason's `bar` and
    cited criterion (`courant.verify.coverage`), which version 1 never carries."""
    from courant.verify import coverage

    v1, seen, decision, annotations = _decided(inputs)
    v2 = to_v2(v1, extracted=extracted_unconfirmed(inputs.spec), fork=seen.fork,
               solver_version=seen.version)
    return (coverage.annotate(v2, annotations) if annotations is not None else v2), decision


def verify_inputs_v1(inputs: RunInputs) -> Verdict:
    """The decision as `courant.verdict/1`. Callers want `verify_inputs`; this is its first half."""
    return _decided(inputs)[0]


@wordre.bounded                                     # the case's keyword patterns (SPEC-2)
def _decided(inputs: RunInputs) -> tuple[Verdict, forks.SolverVersion, Decision | None,
                                         Annotations | None]:
    from courant.case.foamguard import guarded

    if not inputs.case_dir:
        return _verify(inputs, None)
    with recording(inputs.case_dir) as reads, guarded(
            checks.enabled(checks.FOAM_GUARD, inputs.checks),
            linear=checks.enabled(checks.FOAM_LINEAR, inputs.checks)):
        return _verify(inputs, reads)


def _manifest(inputs: RunInputs, reads: Reads | None) -> tuple[InputFile, ...]:
    if reads is None:
        return inputs.inputs
    # reads is recorded only for a case directory (_decided), so case_dir is set here.
    return merge(inputs.inputs, manifest(cast(str, inputs.case_dir), reads.paths()))


def _verify(inputs: RunInputs, reads: Reads | None
            ) -> tuple[Verdict, forks.SolverVersion, Decision | None, Annotations | None]:
    from courant import __version__
    from courant.watcher.exitcode import verdict_exit_code

    not_assessed: list[str] = [sentences.DISCRETISATION, sentences.VALIDATION]
    is_recognised = policy.recognised(inputs.log_text)
    # The caller's exit code, as read; else 0 for a log that ends in End; else None, unknown,
    # never a nonzero code nobody returned (VER-3, VER-5.16). Whose End: VER-3a, behind
    # --checks next, counts only an End after the last time step. The parse below is the same
    # either way (0 and None emit no crash); VER-5.16 reads the difference, and so do the
    # endTime item and the ended-short line, through `Run.exit_code` (one reading).
    exit_code = verdict_exit_code(inputs.log_text, inputs.exit_code, inputs.checks)

    from courant.case.config import CaseConfig
    from courant.case.mesh import MeshQuality

    # VER-13a's `ddt_read_whole` is the case reader's own reading of `system/fvSchemes`, so it is
    # kept only for `ingest.from_case_dir`'s view (`CaseConfig.from_view`), as VER-7d's below.
    config = CaseConfig.from_view(inputs.config_view, read_here=inputs.source == "case_dir")
    # VER-7d's reading is computed from the mesh files by `ingest.from_case_dir` alone; a view
    # from anywhere else (a corpus sidecar, an MCP `case_json`) states it, which is no evidence.
    mesh = MeshQuality.from_view(inputs.mesh_view, computed_here=inputs.source == "case_dir")
    if mesh is not None and mesh.source is not None and \
            not checks.enabled("mesh.aspect_ratio.polymesh", inputs.checks):
        mesh = None             # computed from the mesh files: behind --checks next (VER-7a)
    if config is None or config.nothing_read():         # a directory with no dictionary in it
        not_assessed.append(sentences.NO_CONFIG)
    elif config.missing:
        # A start field a region's solver must read (VER-3e) is not a dictionary every solver
        # reads: said apart (the review of T-MULTI-REGION-2, M3).
        # Under `case.regions.whole` only: a view's `missing` keeps 0.7.0's words by default.
        apart = checks.enabled(checks.REGIONS_WHOLE, inputs.checks)
        dicts = [n for n in config.missing if not (apart and sentences.is_field(n))]
        fields = [n for n in config.missing if apart and sentences.is_field(n)]
        if dicts:
            not_assessed.append(sentences.not_found(dicts))
        if fields:
            not_assessed.append(sentences.fields_not_found(fields))
    if mesh is None:
        not_assessed.append(sentences.NO_MESH)
    elif mesh.source is not None:                       # the aspect ratio only (RM-35 dev)
        not_assessed.append(sentences.MESH_PARTIAL)
    if _regions_checkmesh_partial(inputs, config):      # VER-3d, under `case.regions`
        not_assessed.append(sentences.MESH_REGIONS_PARTIAL)
    skew_set_aside = sentences.skewness_zero_area(mesh)  # VER-7d, as preflight says it
    if skew_set_aside:
        not_assessed.append(skew_set_aside)
    from courant.verify.preflight import setup_not_checked

    not_assessed.extend(setup_not_checked(config, inputs.checks))     # PRE-7, as preflight says
    # VER-5a: a moving or sliding mesh, whose balance across the interface is not judged.
    # Reporting, on by default.
    moving = sentences.moving_mesh(config)
    if moving is not None:
        not_assessed.append(moving)
    #: Where ADP-1's line goes, once the run's last step is known (below).
    version_at = len(not_assessed)

    events, findings, trust, diagnosis = [], [], None, None
    #: TRD APL-4 (`decide.applicability`, behind `--checks next`): what may decide, or None.
    decision: Decision | None = None
    run_kind = None                 # the case's fingerprint, read once (TRD APL-2, APL-11)

    def kind():
        nonlocal run_kind
        if run_kind is None:
            run_kind = _kind(inputs, config)
        return run_kind
    #: APL-9, under `--checks next` (`residual.flow_fields`): whose residuals the log reports
    #: (`convergence.ResidualScope`); None under the default.
    scope = None
    #: VER-5b, under `--checks next`: whether physics.laminar_unstable read a Reynolds number of
    #: this case, which `regime.reynolds`' line then says it does not take (`_skip_detail`).
    reynolds_read = False
    #: TRD APL-5 (`verdict.coverage`): each residual step's first-solve line offsets, the
    #: residual judgement's inputs as the checks were given them, and the gate's reading.
    first_solve_at: dict[int, dict[str, int]] = {}
    names: tuple[str, ...] = ()
    set_aside: frozenset[str] = frozenset()
    reading = None
    #: The case files a check judged on, for `_regions_unread` (the heat balances' `files`).
    judged_on: set[str] = set()
    if is_recognised:
        # VER-20: a multi-region log's residuals keyed by region under `--checks next`; under
        # the default read as v0.5.0 read them, and the verdict says which.
        parser = parser_for(inputs, config)                 # its settings, the one place
        keyed, multirun = parser.keyed, parser.multirun_solver
        events = list(parser.parse_text(inputs.log_text, return_code=exit_code))
        first_solve_at = parser.first_solve_at
        # VER-3d (`case.regions`): the regions' own dictionaries were read from this directory.
        # "whole" when no region dictionary or 0/<region>/ was missing or unread (the review, m2).
        read = None
        if (inputs.source == "case_dir" and config is not None and config.regions
                and checks.enabled("case.regions", inputs.checks)):
            read = "whole" if config.regions_read_whole() else "part"
            # VER-3e: each region's thermophysicalProperties read (`case.regions.whole`), so the
            # sentence claims it; a region in another layout keeps 0.7.0's clause.
            if (checks.enabled(checks.REGIONS_WHOLE, inputs.checks)
                    and len(config.region_thermo) == len(config.regions)):
                read += "+thermo"
        not_assessed.extend(_region_sentences(inputs.log_text, parser, keyed=keyed,
                                              multirun=multirun, read=read))
    from courant.spec.as_run import Run

    #: The solver's own record of the run, for what conformance, the end time and the field read
    #: read of it: one last time step (`Run.last_time`) for all three, and the exit code VER-5.16
    #: is decided on, so the endTime item and `ENDED_SHORT` read the End the verdict read.
    run = Run(inputs.log_text, inputs.log_name, tuple(events), exit_code=exit_code) \
        if inputs.log_text.strip() else None
    # VER-7b: the fields are judged against the log's last step, so they are read after it.
    last = run.last_time if run is not None else None
    # ADP-1: the fork and version, from the log's banner or the header of a file the run wrote
    # (system/controlDict's, an input, is reported only), under next (`fields.log_time`) in no
    # time directory later than the log's last step, as the fields are read. Reporting, on by
    # default; the policy reads only whether they are in the measured set (VER-5.10).
    # Under next (`version.banner_depth`, P-BANNER-DEPTH) the banner is looked for past a
    # cluster's preamble, in the log's first `forks.BANNER_SCAN` characters.
    seen = forks.read(inputs.log_text, inputs.case_dir,
                      until=last if checks.enabled("fields.log_time", inputs.checks) else None,
                      deep=checks.enabled(checks.BANNER_DEPTH, inputs.checks))
    version_line = forks.not_checked(seen)
    if version_line:
        not_assessed.insert(version_at, version_line)
    read = _fields(inputs.case_dir, last, inputs.checks, config)
    fields = read if getattr(read, "internal", None) else None
    not_assessed.extend(_field_sentences(read, last, config))
    if is_recognised and events:
        from courant.diagnosis.deterministic import DeterministicDiagnoser
        from courant.diagnosis.bundle import assemble_bundle
        from courant.diagnosis.checkers import CheckContext, run_all_checkers
        from courant.verification.checks import VerifyContext
        from courant.verification.suite import verify

        # VER-16b: the velocity components the latest U shows to be zero to machine precision,
        # left out of the residual bar by both its askers, and named below.
        zero = _zero_components(fields, events, config, inputs.checks, last)
        not_assessed.extend(_zero_sentence(zero, read))
        names = tuple(c.name for c in zero)
        # APL-9 (`residual.flow_fields`, behind --checks next): the residuals that are not the
        # flow's are judged by no residual check, and those a check would have read are named.
        scope = _residual_scope(events, config, inputs)
        set_aside = scope.set_aside if scope is not None else frozenset()
        not_assessed.extend(_not_flow_sentence(scope, events))
        # Under `--checks next`: a residualControl tolerance below the target that a field did
        # not reach, which the bar no longer holds it to (VER-16c), and a keyword the matcher did
        # not evaluate that may set a field's bar or relaxation (VER-3b).
        not_assessed.extend(_judgement_sentences(events, config, inputs.checks, names,
                                                 set_aside))
        ctx = CheckContext(
            run_id=inputs.run_id, events=events, config=config, mesh=mesh,
            log_text=inputs.log_text, checks=inputs.checks, zero_components=names,
            residual_set_aside=set_aside,
            read_reynolds=_reynolds_reader(inputs, config, run),
            read_still=_still_reader(inputs, config, run))
        finding_set = run_all_checkers(ctx)
        finding_set = checks.only_enabled(finding_set, inputs.checks)
        if not checks.enabled(checks.DECIDE_APPLICABILITY, inputs.checks):
            # Without the decision, a law is still asked its own condition, the decision's (one
            # implementation, `policy.held_by_own_condition`): a supersonic inlet decides nothing.
            from courant.diagnosis.findings import FindingSet

            kept, held = policy.held_by_own_condition(
                list(finding_set), config=config, solver=_solver(inputs, config),
                case_dir=inputs.case_dir, checks=inputs.checks)
            finding_set = FindingSet(kept)
            not_assessed.extend(sentences.finding_held(code, why) for code, why in held)
        findings = list(finding_set)
        # VER-13a, under `--checks next`: a steady run's Courant number is judged by no check,
        # and the verdict says so.
        not_assessed.extend(_steady_courant_sentence(events, config, inputs.log_text,
                                                     inputs.checks))
        # VER-5b, under `--checks next`: a transient laminar run's residual history the case's
        # own numbers set aside, and why (`CheckContext.laminar`, read once by the checker).
        from courant.diagnosis.checkers import laminar_spared_sentence

        spared = laminar_spared_sentence(ctx.laminar)
        if spared is not None:
            not_assessed.append(spared)
        reynolds_read = ctx.laminar is not None and any(
            n.name == "Reynolds" for n in ctx.laminar.numbers)
        # The solver the verdict names (the log's Exec line), not only controlDict's
        # `application`: the flux balance a run owes is the solver's that ran (VER-18).
        trust = verify(VerifyContext(run_id=inputs.run_id, events=events,
                                     config=config, fields=fields, checks=inputs.checks,
                                     solver=_solver(inputs, config), zero_components=names,
                                     residual_set_aside=set_aside))
        if checks.enabled("fields.unread", inputs.checks):          # VER-7b, behind next
            from courant.verification.checks import fields_unread
            from courant.verification.grade import TrustReport

            unread = fields_unread(read)
            if unread is not None:
                trust = TrustReport.from_results(trust.run_id, [*trust.results, unread])
        # VER-22, behind next: a case directory's own wallHeatFlux output (a log holds none).
        if inputs.case_dir and checks.enabled(ENERGY_WALLHEATFLUX, inputs.checks):
            from courant.verification._heat_reader import read_heat
            from courant.verification.checks import energy_balance
            from courant.verification.grade import TrustReport

            try:
                heat = read_heat(inputs.case_dir, last, config, _solver(inputs, config),
                                 inputs.checks, log_text=inputs.log_text)
            except Exception:                           # noqa: BLE001 - said, never raised
                from courant.verification._heat_reader import HeatReading, _say

                heat = HeatReading(sentences=(_say(
                    "the run's wallHeatFlux output could not be read whole, so the heat balance "
                    "is not judged"),))
            not_assessed.extend(heat.sentences)
            judged_on.update(f for b in heat.balances for f in b.files)
            energy = energy_balance(heat)
            if energy is not None:
                trust = TrustReport.from_results(trust.run_id, [*trust.results, energy])
        if checks.enabled(checks.DECIDE_APPLICABILITY, inputs.checks):
            # APL-4: only what may decide is counted, graded, reported and diagnosed; the rest
            # is the decision's (advisories, abstentions), kept for T-COVERAGE-SCHEMA.
            from courant.diagnosis.findings import FindingSet
            from courant.verification.grade import TrustReport

            decision = policy.deciding(
                findings, trust.results, kind().fp, events=events,
                config=config, solver=_solver(inputs, config), log_text=inputs.log_text,
                checks=inputs.checks, zero_components=names, laminar=ctx.laminar,
                residual_set_aside=set_aside, case_dir=inputs.case_dir,
                envelope_fingerprint=_envelope_fingerprint(inputs, kind()))
            findings = list(decision.findings)
            finding_set = FindingSet(findings)
            trust = TrustReport.from_results(trust.run_id, list(decision.results))
        bundle = assemble_bundle(run_id=inputs.run_id, events=events, findings=finding_set,
                                 kb=_kb(), config=config, mesh=mesh, log_text=inputs.log_text,
                                 checks=inputs.checks)
        diagnosis = DeterministicDiagnoser(_kb()).diagnose(bundle)

    convergence = None
    if inputs.case_dir and is_recognised and events:
        convergence = _convergence(inputs, events, config, exit_code)
        if convergence.status == "NOT_ASSESSABLE" and not convergence.monitors_found:
            not_assessed.append(sentences.NO_MONITORS)

    if decision is None and checks.enabled(checks.DECIDE_APPLICABILITY, inputs.checks):
        decision = policy.deciding([], None, kind().fp, events=events,
                                   config=config, solver=_solver(inputs, config),
                                   log_text=inputs.log_text, checks=inputs.checks,
                                   case_dir=inputs.case_dir,
                                   envelope_fingerprint=_envelope_fingerprint(inputs, kind()))
    # `findings` and `trust` are already what `decision` says may decide (APL-4).
    verdict, rule = policy.decide(is_recognised, events, findings, trust,
                                  truncated=exit_code is None)
    # Whether there is a grade is the run's own rule's to say, before any specification rule
    # replaces it: a specification can say the case is the wrong problem, not that a run whose
    # end is unknown is over (VER-5.16).
    graded = trust is not None and rule not in _UNGRADED
    if rule == "VER-5.1":
        not_assessed.insert(0, sentences.NO_OUTPUT)
    elif rule == "VER-5.16":
        not_assessed.insert(0, sentences.TRUNCATED_LOG)
    elif rule == "VER-5.5":
        not_assessed.insert(0, sentences.NO_RESIDUALS)
    elif rule == "VER-5.15":
        not_assessed.insert(0, sentences.NO_TIME_MARKERS)

    conformance = None
    if inputs.spec is not None:
        from courant.spec import check_conformance

        # SPEC-13 (`conformance.as_run`, behind --checks next): the values are also checked
        # against what ran, the solver's log and the mesh it read.
        conformance = check_conformance(inputs.spec, inputs.case_dir,
                                        spec_sha256=inputs.spec_sha256 or "",
                                        locked_sha256=inputs.spec_locked_sha256,
                                        checks=inputs.checks, run=run,
                                        kind=run_kind if inputs.case_dir else None)
        # SPEC-7: whether the specification binds is an input to the policy (VER-5.12), read
        # from the specification's own hashed provenance, not a label added afterwards.
        extracted = extracted_unconfirmed(inputs.spec)
        verdict, rule = policy.apply_conformance(verdict, rule, conformance,
                                                 extracted=extracted)
        if extracted:
            not_assessed.append(sentences.SPEC_EXTRACTED)
        if policy.spec_void(conformance):
            not_assessed.append(sentences.SPEC_VOID)
        elif policy.spec_invalid(conformance):
            not_assessed.append(sentences.SPEC_INVALID)
        else:
            not_assessed.append(sentences.SPEC_SCOPE)
            not_assessed.extend(f"Specification item '{i.name}' was not checked: {i.note}"
                                for i in conformance.items if i.conforms is None)
    ended = _ended_elsewhere(inputs, config, run, conformance)
    if ended is not None:
        not_assessed.append(ended)
    if checks.enabled("version.unsupported", inputs.checks):     # VER-5.10 (on from 0.7.0)
        # VER-5.18 (`version.unread`, behind --checks next): an unread version is not measured.
        verdict, rule = policy.apply_version(
            verdict, rule, seen.measured,
            unread=checks.enabled(checks.VERSION_UNREAD, inputs.checks))
    # The region files no check read: those the run wrote under `<time>/<region>/` less those a
    # judged check read (the energy-flow balance's phi, T and U of an open region), so "not
    # checked" and the reading check's item (e) name the same set (the reviews of 0.8.0: C4,
    # then minor 3).
    regions_unread = _regions_unread(read, judged_on)
    if read is not None and regions_unread != read.regions_unread:
        said = sentences.fields_in_regions(read.regions_unread)
        if said in not_assessed:
            not_assessed[not_assessed.index(said)] = sentences.fields_in_regions(regions_unread)
    # VER-5.17 (APL-7, `reading.check`, on by default from 0.8.0), VER-15 step 5 after VER-5.10:
    # a provisional accept stands only on a complete reading of the run; zone 3 is insufficient.
    if checks.enabled(checks.READING_CHECK, inputs.checks) and verdict == "TRUSTWORTHY":
        from courant.verify.reading import check_reading

        reading = check_reading(solver=_solver(inputs, config), events=events, config=config,
                                log_text=inputs.log_text, exit_code=exit_code,
                                case_dir=inputs.case_dir, scope=scope, checks=inputs.checks,
                                regions_unread=regions_unread)
        verdict, rule = policy.apply_reading(verdict, rule, reading)
        if rule == "VER-5.17":
            not_assessed.append(sentences.reading_not_read(reading.missing))
    annotations = None
    if decision is not None and checks.enabled(checks.VERDICT_COVERAGE, inputs.checks):
        # APL-5: what the verdict rests on, stated; it decides nothing. The zone of a verdict
        # that was not a provisional accept needs the reading too (zone 3 is any run's).
        from courant.verify import coverage
        from courant.verify.reading import check_reading

        if reading is None:
            reading = check_reading(solver=_solver(inputs, config), events=events,
                                    config=config, log_text=inputs.log_text,
                                    exit_code=exit_code, case_dir=inputs.case_dir, scope=scope,
                                    checks=inputs.checks,
                                    regions_unread=regions_unread)
        annotations = coverage.build(decision, reading, events=events, config=config,
                                     checks=inputs.checks, zero_components=names,
                                     residual_set_aside=set_aside,
                                     first_solve_at=first_solve_at)
    if trust is not None:
        not_assessed.extend(f"{r.check_name}: {_skip_detail(r, reynolds_read)}"
                            for r in trust.results if r.skipped and r.detail)
    not_assessed.extend(limitations(findings, config))

    extracted = conformance is not None and extracted_unconfirmed(inputs.spec)
    reasons = policy.order_reasons(_reasons(inputs, events, findings, trust)
                                   + _conformance_reasons(conformance, extracted=extracted))
    causes = tuple(_cause(i + 1, code)
                   for i, code in enumerate(_listed_causes(diagnosis, reasons)))
    grade = cast("_TrustReport", trust).grade.value if graded else None   # graded => trust

    return (Verdict(
        tool=ToolInfo(version=__version__, checks="next" if inputs.checks == "next" else None,
                      foamlib=_not_linear(inputs.checks)),
        run=RunInfo(id=inputs.run_id, source=inputs.source,
                    solver=_solver(inputs, config), inputs=_manifest(inputs, reads)),
        verdict=cast("VerdictValue", verdict), rule=rule, grade=grade,   # policy's own words
        reasons=reasons, probable_causes=causes,
        not_assessed=_dedupe(not_assessed),
        next_action=((_conformance_action(conformance, extracted=extracted)
                      if rule in _SPEC_RULES else None)
                     or _next_action(verdict, rule, causes, events, inputs.log_name)),
        stats=_stats(events, findings),
        convergence=convergence,
        conformance=conformance,
    ), seen, decision, annotations)


def _kind(inputs: RunInputs, config):
    """The case's fingerprint for the deciding function (TRD APL-2, APL-3) and the
    specification's fingerprint items (APL-11), read once (`fingerprint_items.Kind`): from the
    case directory, as its solver read it, inside this verdict's recording (each file it reads
    joins the manifest, VER-14), with the configuration this verdict read; with no case
    directory, the view's (`source: view`), on which applicability is not assessed. The fork is
    read from the banner where this verdict's version line reads it (`version.banner_depth`,
    P-FINGERPRINT-FORK-DEPTH: one reading, `forks.banner`)."""
    from courant.case.fingerprint import UNKNOWN, fingerprint_of
    from courant.spec import fingerprint_items

    solver = _solver(inputs, config)
    log_text = inputs.log_text or None
    deep = checks.enabled(checks.BANNER_DEPTH, inputs.checks)
    if inputs.case_dir:
        return fingerprint_items.read(inputs.case_dir, log_text, solver=solver, config=config,
                                      deep=deep)
    return fingerprint_items.Kind(fingerprint_of(config, solver=solver, log_text=log_text,
                                                 deep=deep),
                                  UNKNOWN, (), log_text)


def _envelope_fingerprint(inputs: RunInputs, kind):
    """TRD APL-11 (`spec.fingerprint`, behind --checks next): with a specification that binds
    (locked as given, not an unconfirmed extraction, possible in itself), the fingerprint whose
    membership the envelope is asked of: the facts its fingerprint items pin, the run's others
    (`fingerprint_items.pinned`). None otherwise, and the run's own decides."""
    if inputs.spec is None or not checks.enabled(checks.SPEC_FINGERPRINT, inputs.checks):
        return None
    if inputs.spec_locked_sha256 and inputs.spec_locked_sha256 != inputs.spec_sha256:
        return None                                     # VER-5.8: the specification is void
    if extracted_unconfirmed(inputs.spec):
        return None                                     # VER-5.12: it binds nothing
    from courant.spec import fingerprint_items
    from courant.spec.impossible import impossibilities

    try:
        if impossibilities(inputs.spec):
            return None                                 # VER-5.11: it says nothing of the case
        return fingerprint_items.pinned(kind.fp, inputs.spec)
    except ValueError:                                  # not valid courant.spec/1: judged elsewhere
        return None


#: Rules whose verdict has nothing to grade: no output, no residual history, no time markers, and
#: a log whose end is unknown (VER-5.16), where a grade would judge a run that may not be over.
_UNGRADED = frozenset({"VER-5.1", "VER-5.5", "VER-5.15", "VER-5.16"})


def limitation(finding, config=None) -> str:
    """The not-assessed sentence of a finding that reports Courant's own inability to read an
    input (`policy.READER_LIMITATIONS`), in `courant verify` and `courant preflight` alike. For
    `case.unread_value`, the local sentence that quotes what the case wrote (TRD VER-3b); its
    finding says it in fixed vocabulary."""
    if finding.id == "case.unread_value":
        from courant.diagnosis.checkers import unread_values_sentence

        local = unread_values_sentence(config)
        if local is not None:
            return local
    return f"{finding.title}: {finding.detail}" if finding.detail else finding.title


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "item"


def _conformance_reasons(block, *, extracted: bool = False) -> list[Reason]:
    if block is None:
        return []
    if policy.spec_void(block):
        return [Reason(
            code="conformance.spec_changed", kind="conformance", severity="critical",
            summary="The task specification is not the one locked before the run",
            input="task specification", method="SHA-256 of the specification file",
            threshold=block.locked_sha256, value=block.spec_sha256)]
    if policy.spec_invalid(block):
        return [Reason(
            code="conformance.spec_invalid", kind="conformance", severity="critical",
            summary=f"The task specification is impossible in itself: {why}",
            input="task specification", method="SPEC-9 (courant.spec.impossible)")
            for why in block.invalid]
    out = []
    for item in block.items:
        if item.conforms is not False:
            continue
        what = item.note or f"{item.found} in the case, {item.specified} specified"
        whose = "the unconfirmed extracted specification" if extracted else \
            "the task specification"
        out.append(Reason(
            code=f"conformance.{_slug(item.name)}", kind="conformance",
            severity="major" if extracted else "critical",
            summary=f"{item.name} does not match {whose}: {what}",
            input=f"{item.file} ({item.location})",
            method="deck-versus-spec conformance (courant.spec/1)",
            threshold=f"{item.specified} ({item.tolerance})", value=item.found))
    return out


#: The rules a specification decides (VPA-ORDER-3): GATE-4's integrity rules, a hash mismatch
#: (VER-5.8) and a mismatch (VER-5.7). Only a verdict one of them decided is given the
#: specification's advice; a crash (VER-5.2) or a log whose end is unknown (VER-5.16) keeps its
#: own, whatever the specification had to say.
_SPEC_RULES = SPEC_INTEGRITY_RULES | {"VER-5.7", "VER-5.8"}


def _conformance_action(block, *, extracted: bool = False) -> str | None:
    if block is None:
        return None
    if policy.spec_void(block):
        return ("Verify against the specification that was locked before the run, or lock this "
                "one and re-run.")
    if policy.spec_invalid(block):
        return ("Correct the task specification (no case can meet it as written), lock it again "
                "and re-verify.")
    wrong = [i for i in block.items if i.conforms is False]
    if wrong and extracted:
        return ("The case differs from a specification a model extracted and nobody confirmed: "
                "review it, confirm it (courant spec confirm --by NAME) and lock its new hash, "
                "then re-verify.")
    if wrong:
        first = wrong[0]
        more = f" (and {len(wrong) - 1} more)" if len(wrong) > 1 else ""
        return (f"The case does not set up the problem that was asked: set {first.name} to "
                f"{first.specified} in {first.file}{more}, then re-run.")
    if block.unreadable:
        return ("Some values the specification names could not be read from the case; see "
                "'Not checked'.")
    return None


def _convergence(inputs: RunInputs, events, config, exit_code: int | None):
    """CONV-12: the convergence block. It sits beside the verdict; VER-5.4b is off. The exit
    code is the one the log was parsed with: None, an unknown end, reports no waste (VER-5.16)."""
    from courant.converge import summary
    from courant.converge.series import assess_case
    from courant.verify.schema import ConvergenceBlock, num

    conv = assess_case(inputs.case_dir, log_text=inputs.log_text, events=events, config=config,
                       solver=inputs.solver_hint, exit_code=exit_code, checks=inputs.checks)
    s = summary(conv)
    return ConvergenceBlock(
        status=s["status"], regime=s["regime"], enters_verdict=s["enters_verdict"],
        converged_at_step=s["converged_at_step"], binding_monitor=s["binding_monitor"],
        change_after_stop=num(s["change_after_stop"]), change_counts=num(s["change_counts"]),
        change_fraction=num(s["change_fraction"]), wasted_steps=s["wasted_steps"],
        steps_total=s["steps_total"], wasted_fraction=num(s["wasted_fraction"]),
        wasted_wall_clock_s=num(s["wasted_wall_clock_s"]),
        wasted_core_hours=num(s["wasted_core_hours"]),
        monitors_assessed=s["monitors_assessed"], monitors_found=s["monitors_found"],
        messages=tuple(f.message for f in conv.findings if f.severity in ("WARN", "FAIL") and f.message))


def _ended_elsewhere(inputs: RunInputs, config, run, conformance=None) -> str | None:
    """`sentences.ENDED_SHORT` for a run whose log shows it finished away from its endTime, not
    on a criterion of its own (`as_run.end_against`, the endTime item's one definition). Reporting,
    on by default: whether the task asked for that stop is the task's to say. Not said when a
    specification's endTime item was compared with the log (SPEC-13, under --checks next): that
    item says it, and decides. A specification that does not bind (void, SPEC-8; impossible,
    SPEC-9) compares no item, so the line is said then too."""
    end = getattr(config, "end_time", None)
    if run is None or end is None:
        return None
    if (conformance is not None and inputs.spec is not None
            and not policy.spec_void(conformance) and not policy.spec_invalid(conformance)
            and checks.enabled("conformance.as_run", inputs.checks) and any(
                isinstance(i, dict) and i.get("file") == "system/controlDict"
                and i.get("key") == "endTime" and not i.get("path")
                for i in (inputs.spec.get("items") or ()))):
        return None
    from pathlib import Path

    from courant.spec import as_run
    from courant.spec.model import DEFAULT_REL_TOL

    how, reached, _ = as_run.end_against(run, end, rel=DEFAULT_REL_TOL)
    if how in ("before", "past") and inputs.case_dir:     # a runTimeControl may have ended it
        text = as_run.control_text(Path(inputs.case_dir),
                                   checks.enabled(checks.SPEC_READ_WHOLE, inputs.checks))
        how, reached, _ = as_run.end_against(run, end, rel=DEFAULT_REL_TOL, control_text=text)
    if how not in ("before", "past"):
        return None
    return sentences.ENDED_SHORT.format(reached=as_run._fmt(reached), log=run.log_name,
                                        where=how, end=as_run._fmt(end))


def _dedupe(items: list[str]) -> tuple[str, ...]:
    fixed = [s for s in sentences.ORDER if s in items]
    rest = sorted({s for s in items if s not in sentences.ORDER})
    return tuple(fixed + rest)


def _reasons(inputs: RunInputs, events, findings, trust) -> list[Reason]:
    out: list[Reason] = []
    log = inputs.log_name
    seen_div: set = set()
    for e in events:
        if e.kind is EventKind.CRASH:
            p = e.payload
            # A nonzero exit is only ever an exit code the caller gave (VER-1): the log never
            # yields one (VER-3), so its reason names that input, not the log.
            given = p.tag == "nonzero_exit"
            what = p.signal or (f"return code {p.return_code}" if p.return_code is not None else None)
            out.append(Reason(
                code="run.crash", kind="event", severity="critical",
                summary="The solver did not complete" + (f" ({p.tag})" if p.tag else ""),
                input=_GIVEN_EXIT if given else log,
                method=(_GIVEN_EXIT_METHOD if given
                        else "log parser: fatal-error and exit signatures"),
                value=what or ("FOAM FATAL ERROR" if p.foam_fatal else None),
                log_offset=e.log_offset))
        elif is_divergence(e):
            p = e.payload
            if p.field in seen_div:
                continue
            seen_div.add(p.field)
            state = "NaN" if p.is_nan else "infinity" if p.is_inf else num(p.residual)
            out.append(Reason(
                code="run.divergence", kind="event", severity="critical",
                summary=f"Residual of {p.field or 'a field'} diverged",
                input=log, method="log parser: divergence detector",
                value=state, log_offset=e.log_offset))
    for f in policy.evidential(findings):
        if f.severity.value == "info":
            continue
        out.append(Reason(
            code=f.id, kind="finding",
            severity="critical" if f.severity.value == "critical" else "warn",
            summary=f.title + (f": {f.detail}" if f.detail else ""),
            input=_finding_input(f, log, inputs.mesh_view), method=f"checker {f.checker}",
            threshold=num(f.threshold), value=num(f.value), log_offset=f.log_offset))
    if trust is not None:
        for r in trust.results:
            if r.skipped or r.severity.value == "ok":
                continue
            out.append(Reason(
                code=r.check_code, kind="check", severity=r.severity.value,
                summary=r.detail or r.check_name,
                input=str(r.evidence.get("input") or log),
                method=f"check {r.check_code} ({r.check_name})",
                threshold=num(r.threshold), value=num(r.value)))
    return out


def _regions_checkmesh_partial(inputs, config) -> bool:
    """Whether some regions of a multi-region case have a checkMesh log and not all, so the
    mesh reader read those alone (`mesh.read_mesh_quality`; VER-3d, `case.regions`, a case
    directory only)."""
    if not (inputs.source == "case_dir" and inputs.case_dir and config is not None
            and config.regions and checks.enabled("case.regions", inputs.checks)):
        return False
    from courant.case.mesh import regions_checkmesh_partial

    return regions_checkmesh_partial(inputs.case_dir, config.regions)


def _region_sentences(text: str, parser, *, keyed: bool, multirun: bool,
                      read: str | None = None) -> list[str]:
    """What a verdict says of a multi-region log (TRD VER-20): how its residuals were read. ESI's
    CHT solvers name a region in a header (`regions_in`), OpenFOAM.org's foamMultiRun in a prefix
    on each line, read under `next` once its width is (`LogParser.prefix_width`). `read`: the
    case reader read the regions' own dictionaries (VER-3d, `case.regions`), "whole" when each
    was read (`CaseConfig.regions_read_whole`), "part" when one was missing or not read; the
    sentence says which."""
    from courant.watcher.parser import has_coupled_solve, regions_in

    if not (regions_in(text) or parser.prefix_width is not None):
        return [sentences.MULTI_REGION_PREFIX_UNREAD] if multirun and not keyed else []
    if not keyed:
        return [sentences.MULTI_REGION_MERGED]
    if read == "whole+thermo":
        out = [sentences.MULTI_REGION_KEYED_COURANT_THERMO_READ if parser.region_courant
               else sentences.MULTI_REGION_KEYED_THERMO_READ]
    elif read == "part+thermo":
        out = [sentences.MULTI_REGION_KEYED_COURANT_THERMO_PART if parser.region_courant
               else sentences.MULTI_REGION_KEYED_THERMO_PART]
    elif read == "whole":
        out = [sentences.MULTI_REGION_KEYED_COURANT_READ if parser.region_courant
               else sentences.MULTI_REGION_KEYED_READ]
    elif read == "part":
        out = [sentences.MULTI_REGION_KEYED_COURANT_PART if parser.region_courant
               else sentences.MULTI_REGION_KEYED_PART]
    else:
        out = [sentences.MULTI_REGION_KEYED_COURANT if parser.region_courant
               else sentences.MULTI_REGION_KEYED]
    if has_coupled_solve(text):
        out.append(sentences.MULTI_REGION_COUPLED)
    return out


def _listed_causes(diagnosis, reasons) -> list[str]:
    """The probable causes a verdict lists (TRD VER-8a): the deterministic ranking's top three
    among the hypotheses that cite a finding the verdict reports as a reason.

    A probable cause explains what the reasons report, so it must cite one of them. The ranking
    also scores configuration predicates and INFO findings, which no verdict reports, and keeps a
    hypothesis with nothing else behind it (scaled down, `deterministic.UNCITED_SCALE`). v0.5.0
    listed the top three whatever stood behind them: every laminar run carried
    `PHYS.LAMINAR_TURBULENT` (`simulationType laminar` alone), on its accept and on every verdict
    that was not one (a conformance reject, VER-5.7, and the `insufficient` verdicts a
    specification gives included: VER-5.8, VER-5.9, VER-5.11, VER-5.12), and a missing
    dictionary carried `NUM.MISSING_ADJUSTABLE_DT` from the INFO `scheme.fixed_dt` (an internal
    evaluation and its review, 20 and 21 Oct 2026). An accept (VER-5.6) reports no finding
    above INFO by its own rule, so it lists none.

    The ranking is the diagnosis's own, so a listed cause keeps its place; only the uncited are
    left out. The text and HTML reports show no cause on an accept either way.
    """
    if diagnosis is None:
        return []
    reported = {r.code for r in reasons if r.kind == "finding"}
    return [h.root_cause_code for h in diagnosis.ranked()
            if reported.intersection(h.evidence_refs)][:3]


#: A crash reason's input and method when the exit code came with the run (VER-1).
_GIVEN_EXIT = "exit code given with the run"
_GIVEN_EXIT_METHOD = "the run's exit code as the caller gave it, not inferred from the log"


def _cause(rank: int, code: str) -> ProbableCause:
    from courant.taxonomy import TAXONOMY

    entry = TAXONOMY.get(code)
    return ProbableCause(rank=rank, code=code, name=entry.title if entry else code)


#: VER-5.10's next action. It names no version (ARC-14): the not-checked line does.
_UNMEASURED_ACTION = ("The gate's error rates were not measured on this run's OpenFOAM fork or "
                      "version (see 'Not checked'): review the result by hand, or re-run the case "
                      "on a measured version.")
#: VER-5.18's next action: the version was not read (the not-checked line says why).
_UNREAD_ACTION = ("Courant could not read which OpenFOAM fork and version solved this run (see "
                  "'Not checked'): verify the solver log with the banner the solver printed at "
                  "its start, or review the result by hand.")


def _next_action(verdict: str, rule: str, causes, events, log_name: str) -> str | None:
    if verdict == "TRUSTWORTHY":
        return None
    if rule == "VER-5.10":
        return _UNMEASURED_ACTION
    if rule == "VER-5.18":
        return _UNREAD_ACTION
    if rule == "VER-5.17":
        return ("Courant did not read this run whole (see what was not checked); judge it by "
                "its own log and fields, or verify a run of a solver Courant reads.")
    if rule == "VER-5.16":
        return (f"{log_name} stops before the solver's End. If the run is still going, verify it "
                "once it has finished; if it has finished, verify its whole log.")
    if verdict == "NOT_ASSESSABLE":
        return ("Point Courant at the solver log (log.<solver>) of a completed or "
                "running case.")
    if causes:
        entry = _kb().get(causes[0].code)
        if entry is not None and entry.canonical_fixes:
            return f"Suggested, not applied: {entry.canonical_fixes[0].description}"
    if any(e.kind is EventKind.CRASH for e in events):
        return (f"The run did not complete. Read the fatal error in {log_name} and correct "
                "the setup before re-running.")
    return "Review the reasons above before using this result."


def _stats(events, findings) -> Stats:
    by_sev: dict[str, int] = {"critical": 0, "info": 0, "warn": 0}
    for f in findings:
        by_sev[f.severity.value] = by_sev.get(f.severity.value, 0) + 1
    return Stats(
        events=len(events),
        residual_steps=sum(1 for e in events if e.kind is EventKind.RESIDUAL),
        crashes=sum(1 for e in events if e.kind is EventKind.CRASH),
        divergences=len(divergences(events)),
        findings_by_severity=by_sev,
    )


def _not_linear(mode: str) -> str | None:
    """`ToolInfo.foamlib`: why the linear foamlib reader is not installed, under
    `case.foam_linear` only (TRD VER-23)."""
    from courant.case.foamguard import not_linear

    return not_linear(checks.enabled(checks.FOAM_LINEAR, mode))
