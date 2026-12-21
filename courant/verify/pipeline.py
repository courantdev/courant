"""The verification graph, end to end (TRD §2).

ingest → parse → facts → checks → diagnose → policy → verdict.

Every node here is deterministic, and nothing in this module calls a model
(INV-1). The Courant Test and the verifier's certification call
`verify_inputs`, the same function users call, so there is no second path
that could drift from the product (ARC-4).
"""

from __future__ import annotations

import itertools
import re
from functools import lru_cache
from typing import TYPE_CHECKING, cast

from courant import forks
from courant.case import wordre
from courant.case.reads import Reads, recording
from courant.case.solvers import run_solver  # one solver reading, the case reader's too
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
from courant.verify.verdict2 import Tier, VerdictV2, extracted_unconfirmed, to_v2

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
#: under `--checks next` (its `threshold` is then the flow's turbulent bound; VER-33's residual
#: bar, which names a `field`, is not a cited number).
_REYNOLDS_INPUT = ("the solver log (its start, transport and laminar stress models), "
                   "constant/transportProperties, U at the start and the mesh the solver read "
                   "(wall and inlet faces)")


#: VER-42 as amended 18 Dec 2026: `physics.laminar_unstable`'s input when its inflow alone raised
#: it (`checkers.LAMINAR_INFLOW_TITLE`).
_INFLOW_INPUT = ("the solver log (the turbulence model it selected), U at the start (its inflow "
                 "conditions) and the mesh the solver read (its patches)")


def _cited_input(f) -> str | None:
    """VER-5b: the input of a `physics.laminar_unstable` that cites a regime number (it carries
    that number's turbulent bound as its threshold). A finding raised on a stalled high residual
    carries a threshold too, the residual bar its deciding field was held to (TRD VER-33), and
    names that field: it cites no number, and its input stays the configuration's."""
    from courant.case import regime
    from courant.diagnosis.checkers import LAMINAR_INFLOW_TITLE

    if f.id == "physics.laminar_unstable" and f.title == LAMINAR_INFLOW_TITLE:
        return _INFLOW_INPUT
    if f.id != "physics.laminar_unstable" or f.threshold is None or f.field is not None:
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


def limitations(findings, config=None, mode: str = "default") -> list[str]:
    """The not-checked sentences of the findings that report Courant's own inability to read an
    input (`policy.READER_LIMITATIONS`: a dictionary that could not be reached, opened or
    parsed, a value not read as the solver read it), each in `limitation`'s words. `courant
    verify` and `courant preflight` both say them. Under `case.unread_dict` (`mode`, TRD VER-27)
    the dictionaries not read are said in plain words (`sentences.unread_dictionaries`), with no
    Python exception name."""
    return [limitation(f, config, mode) for f in findings if f.id in policy.READER_LIMITATIONS]


def _unread_named(config) -> dict[str, str]:
    """`CaseConfig.unreadable` with a region's dictionary named by the region's place
    (`region_place_path`), as the `case.unreadable_dict` finding names it."""
    from courant.case.config import region_place_path

    regions = getattr(config, "regions", None) or []
    unreadable = getattr(config, "unreadable", None) or {}
    return {region_place_path(regions, f) if regions else f: why
            for f, why in unreadable.items()}


def _inputs_unread(inputs: RunInputs, config) -> dict:
    """What `policy.apply_input` is handed, each fact under its own switch: VER-5.20's collated
    directory (`case.collated`; `mesh.collated_only`, a listing of the case directory) and
    VER-5.21's dictionaries not read (`case.unread_dict`; the case reader's
    `CaseConfig.unreadable`, never parsed again). VER-5.21 asks only of a case directory this
    verdict read: a corpus sidecar's view was read by another reader when it was captured, and
    its `unreadable` is said under "not checked" as before, not ruled on (the five
    pisoFoam_RAS_cavity sidecars of the committed corpus record a controlDict that capture could
    not parse). A `0/` file no solver opens as a field (`never_a_field`: a dot file, a backup by
    name) is said, and not ruled on."""
    from courant.case._foam_reader import never_a_field

    collated = None
    if inputs.case_dir and checks.enabled(checks.CASE_COLLATED, inputs.checks):
        from courant.case.mesh import collated_only

        collated = collated_only(inputs.case_dir)
    unread = (tuple(sorted(f for f in _unread_named(config)
                           if not (f.startswith("0/") and never_a_field(f.rsplit("/", 1)[-1]))))
              if inputs.source == "case_dir"
              and checks.enabled(checks.CASE_UNREAD_DICT, inputs.checks) else ())
    return {"collated": collated, "unread": unread}


@lru_cache(maxsize=1)
def _kb():
    from courant.diagnosis.kb_data import build_default_kb

    return build_default_kb()


def _fields(case_dir: str | None, last: float | None = None, mode: str = "default",
            config=None, log_text: str | None = None):
    """What the field reader read (TRD VER-7b), or None for no case directory. Under `--checks
    next` (`fields.log_time`) it stops at `last`, the log's last time step, and
    (`conservation.mass_flux.phi`, VER-18) it reads the boundary flux from that time's `phi`.
    Its viscosity is the case reader's (`config`, read in the verify's mode; `fields.case_nu`):
    one reader of nu, so a nu written through a macro is one number to the setup rules and to
    the field checks (TRD VER-3b; T-VER3B-ONE). `log_text` is the run's log, passed to the
    region reader only under `reader.region_solid` (TRD VER-45)."""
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
        # VER-30 (`reader.region_fields`, P-REGION-FIELDS; T-READER-SPLIT): each region's fields
        # read, per region.
        by_region = checks.enabled(checks.READER_REGION_FIELDS, mode)
        # VER-37 (`reader.region_written`, T-REGION-LAMINAR): the regions read as their solvers
        # write them (a laminar region owes no k, epsilon or omega; every rank read).
        as_written = checks.enabled(checks.READER_REGION_WRITTEN, mode)
        # VER-45 (`reader.region_solid`, T-REGION-SOLID): a region regionProperties lists solid
        # and the log names solid owes no k, epsilon or omega. Off, the log is not passed.
        solid_log = (log_text or "") if checks.enabled(checks.READER_REGION_SOLID, mode) \
            else None
        if last is not None and checks.enabled("fields.log_time", mode):
            data = read_fields(case_dir, fluxes=fluxes, until=last, regions=regions,
                               region_fields=by_region, as_written=as_written,
                               solid_log=solid_log)
        else:
            data = read_fields(case_dir, fluxes=fluxes, regions=regions,
                               region_fields=by_region, as_written=as_written,
                               solid_log=solid_log)
        data.nu = case_nu(config)
        return data
    except Exception:                                   # noqa: BLE001
        return None


def parser_for(inputs: RunInputs, config):
    """The log parser the verdict reads `inputs`' log with, its settings from `inputs.checks`:
    the one place (the verdict and the HTML report's chart, `html._series_from_inputs`; the
    fourth review of 0.8.0). VER-20: a multi-region log's residuals keyed by region
    (`log.regions`), foamMultiRun's prefixed lines, a `Region: fluid1 Courant Number` line read as
    its region's whatever the name ends in (`log.regions.courant`; review of 0.7.0, A5-1).
    VER-30: cavitatingFoam's `phi Courant Number` line read as the step's (`reader.rm40_gaps`);
    rhoCentralFoam's `Mean and max Courant Numbers` line read as the Courant number of the step
    whose `Time =` follows it, a value with no `Time =` after it set aside, and a log's
    application sections closed (`log.central_courant`, P-LOG-SECTIONS). The line is read only
    on a run whose (fork, version) print order was read from its sources and seen on a real run
    (the parser decides it from the pair below, `parser.central_order_read`; the reviews of
    156e58a5 and f43006f5): on any other the switch reads it as off, and the reading check owes
    the Courant number printed. VER-36: the log of a solver that prints its step as a word other
    than `Time =` read with that word (`log.step_marker`, `time_markers.log_step_marker`).
    VER-44: a coupled energy solve's line stored apart from every region (`log.regions.coupled`).
    VER-46: a scoped field name (`kinematicCloud:alpha`) read (`log.scoped_names`).

    The (fork, version) pair `is_multi_run` takes (APL-8) is the log's own banner's
    (`forks.read` of the log alone, which reads no file): the parser is built before the log's
    last step, which bounds the reading of the files' headers, is known."""
    from courant.case.solvers import is_multi_run
    from courant.events.time_markers import log_step_marker
    from courant.watcher.parser import LogParser

    pair = forks.pair_of(forks.read(inputs.log_text,
                                    deep=checks.enabled(checks.BANNER_DEPTH, inputs.checks)))
    # VER-20: whether the log's lines carry foamMultiRun's region prefix is a reading of the
    # log's grammar by the program that wrote it, made before any pair's tables decide anything
    # (as `solvers.names_a_solver` is): asked outside `solvers.by_pair`, so a foamMultiRun log of a
    # pair with no table is still read by region (T-VER-TABLES), the same whoever asks.
    with forks.by_pair(False):
        multirun = is_multi_run(_solver(inputs, config), pair=pair)
    return LogParser(run_id=inputs.run_id, regions=checks.enabled("log.regions", inputs.checks),
                     multirun=multirun,
                     region_courant_first=checks.enabled(checks.REGION_COURANT, inputs.checks),
                     phi_courant=checks.enabled(checks.READER_RM40_GAPS, inputs.checks),
                     central_courant=checks.enabled(checks.LOG_CENTRAL_COURANT, inputs.checks),
                     pair=pair, step_marker=log_step_marker(inputs.log_text, inputs.checks),
                     duplicate_entry=checks.enabled(checks.READER_NOACCEPT, inputs.checks),
                     coupled=checks.enabled(checks.REGIONS_COUPLED, inputs.checks),
                     scoped=checks.enabled(checks.LOG_SCOPED_NAMES, inputs.checks))


def _regions_unread(read, judged_on, *, regions_judged: bool = False) -> tuple[str, ...]:
    """The files the run wrote under its time's region directories (`FieldData.regions_unread`,
    `_fluid_reader.region_files`: read off the disk) that no check read: less the files a check
    judged on (`judged_on`: the files each heat balance that was judged names, `Balance.files`,
    the energy-flow balance's `phi`, `T` and `U` of an open region, VER-22 (c)). Not the
    manifest's notes: a file whose bytes were read and did not parse is noted there (VER-14,
    `reads.reading`) and judged by nothing, so it stays named (the second review of 0.8.0,
    minor 3). Behind `reader.rm40_gaps` the files read into the regions' field sets
    (`FieldData.regions_read`) are judged only when the plausibility check, which reads every
    one of them, decided (`regions_judged`); otherwise they are named too (the review of
    T-GATE-READERS-1, major 5: read is not judged)."""
    from courant.verification._fluid_reader import region_order

    listed = tuple(getattr(read, "regions_unread", None) or ())
    held = tuple(getattr(read, "regions_read", None) or ())
    if held and not regions_judged:
        listed = region_order({*listed, *held})
    done = set(judged_on or ())
    return tuple(f for f in listed if f not in done)


def _solid_hot(read, inputs) -> str | None:
    """TRD VER-45 as amended 18 Dec 2026 (T-CHT-SOLID-T): the reading check's item on the solid
    regions' temperature (`reading.solid_temperature`), asked only where the regions' fields were
    read (`FieldData.regions`, filled behind `reader.region_fields`, so never under the default),
    of the regions `_fluid_reader.solid_regions` names solid from the case and the log, whatever
    `reader.region_solid` reads: a solid whose start holds no turbulence field reaches the same
    accept without that switch. Of each such region, its written `T` and the `T` it started
    from as its solver read it (`_fluid_reader.region_start`: each rank's own start on a
    decomposed run): a solid with no source started above the bar cools below it given time (the
    review's major). None: nothing owed."""
    regions = getattr(read, "regions", None)
    if not regions or not inputs.case_dir:
        return None
    from courant.verification._fluid_reader import region_start, solid_regions
    from courant.verify.reading import solid_temperature

    case = str(inputs.case_dir)
    solid = solid_regions(case, inputs.log_text)
    if not solid:
        return None
    starts = {r: got for r in sorted(solid)
              if (got := region_start(case, read.source_time, r, "T")) is not None}
    return solid_temperature(regions, solid, read.source_time, starts=starts)


def _judged(trust, code: str) -> bool:
    """Whether the check `code` decided: among the results that may decide (APL-4 has already
    set the rest aside) and not skipped."""
    return trust is not None and any(
        r.check_code == code and not r.skipped for r in trust.results)


def _shown_time(t: float) -> str:
    return format(t, ".10g")


def _field_sentences(read, last: float | None, config) -> list[str]:
    """What "not assessed" says about the fields (TRD VER-7b): which time was read against the
    log's last step (`Run.last_time`, the one definition), what was left unread or read on some
    ranks only, and NO_FIELDS when there were none to read."""
    from courant.verification._fluid_reader import after

    out: list[str] = []
    # VER-30 (`reader.rm40_gaps`): a region's fields read are fields the checks used; the files
    # of a region that did not parse are said apart (`sentences.region_files_unread`).
    by_region = bool(getattr(read, "regions", None))
    used = bool(getattr(read, "internal", None)) or by_region
    if by_region and read.regions_unread:
        out.append(sentences.region_files_unread(read.regions_unread))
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


def _mesh_limit(inputs: RunInputs) -> list[str]:
    """TRD VER-29 (`say.limits`): when a case directory's mesh metrics were not computed because
    `constant/polyMesh` is above a cost bound (`mesh.polymesh_limit`), the line naming the bound
    and what was read; else nothing."""
    if inputs.source != "case_dir" or not inputs.case_dir or \
            not checks.enabled(checks.SAY_LIMITS, inputs.checks):
        return []
    from courant.case.mesh import polymesh_limit

    hit = polymesh_limit(inputs.case_dir)
    return [sentences.mesh_over_limit(hit)] if hit is not None else []


def _checks_off(decision: Decision | None, seen: forks.SolverVersion) -> list[str]:
    """TRD VER-29 (`say.limits`): each rule of practice the decision kept from deciding, with its
    reason (zone 2: outside the kinds it was measured on); and, on a pair outside the measured
    set (tier 2 or 3, D3), each that found something and so caps nothing there. Nothing
    without a decision (`decide.applicability` off)."""
    if decision is None:
        return []
    from courant.verify import kinds

    out = [sentences.check_off_in_zone(i) for i in decision.abstained
           if i.kind == kinds.PRACTICE and i.reason]
    if seen.measured is False:
        read = seen.label or "this fork and version"
        out += [sentences.check_off_on_pair(a, read) for a in decision.advisories]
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
    from courant.verification.convergence import final_residuals, judged_on_the_bar, zero_components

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


def _residual_scope(events, config, inputs: RunInputs, *, pair):
    """APL-9's `convergence.ResidualScope` of the run, under `residual.flow_fields` (behind
    `--checks next`); None under the default. The solver is the one the verdict names
    (`_solver`), the phases the case reader's (`CaseConfig.phases`). No species are given: no
    reader of `courant` reads the thermophysical model's species (a specie's residual then stays
    unplaced, and is judged). No region family is given: no reader the verdict runs reads a
    pyrolysis or surface-film region model's file, so their names stay unplaced too."""
    if not checks.enabled(checks.RESIDUAL_FLOW_FIELDS, inputs.checks):
        return None
    from courant.verification.convergence import residual_scope

    return residual_scope(events, _solver(inputs, config), pair=pair,
                          phases=getattr(config, "phases", None), checks=inputs.checks)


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
    if judged.unattributed:                     # APL-8, under `solvers.by_pair` only
        out.append(sentences.control_unattributed(
            judged.unattributed, config.solver, getattr(config, "pair", None),
            judged.undetermined))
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

    # TRD VER-42 (`physics.laminar_unstable.compressible`, behind `--checks next`): a run with an
    # equation of state is read from the thermo its solver read; off, it gives no number.
    compressible = checks.enabled(checks.LAMINAR_COMPRESSIBLE, inputs.checks)
    # TRD VER-47 (`physics.laminar_unstable.regime_inputs`, behind `--checks next`): no number
    # where the flow may be fed past its boundary conditions (`reynolds._fed`).
    fed = checks.enabled(checks.LAMINAR_REGIME_INPUTS, inputs.checks)
    return lambda: reynolds_number(inputs.case_dir, config, run, compressible=compressible,
                                   inputs=fed)


def _inflow_reader(inputs: RunInputs, config, run):
    """VER-42 as amended 18 Dec 2026 (`physics.laminar_unstable.inflow`, behind `--checks next`):
    what feeds the run's inflow turbulence (`CheckContext.read_inflow`), read from the case's
    files inside this verdict's recording, so each joins its manifest (VER-14). None under the
    default, or for a log or a sidecar, which hold no `0/` and no mesh."""
    if not inputs.case_dir or run is None or \
            not checks.enabled(checks.LAMINAR_INFLOW, inputs.checks):
        return None
    from courant.case.reynolds import turbulent_inflow

    return lambda: turbulent_inflow(inputs.case_dir, config, run)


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

    # TRD VER-47 (`physics.laminar_unstable.regime_inputs`, behind `--checks next`): every wall's
    # start p_rgh holding its flux, and nothing feeding the flow.
    fed = checks.enabled(checks.LAMINAR_REGIME_INPUTS, inputs.checks)
    return lambda temperatures: buoyancy_alone(inputs.case_dir, config, run, temperatures,
                                               inputs=fed)


def _area_courant(inputs: RunInputs, config, pair, events: list, not_assessed: list[str]
                  ) -> tuple[tuple[float, float | None], ...]:
    """The area Courant number of a finite-area-only solver's run, computed from the case for
    each residual step (TRD APL-17 as amended 18 Dec 2026, `fa.equations`, behind `--checks
    next`; `courant.case.area_courant`): ((number, the step's time), ...), and the sentence that
    says so; () where nothing was computed. Computed where the time step is owed
    (`owes_area_time_step`: the march is not declared steady), whether or not the log printed a
    Courant number too (v2406's surfactantFoam prints none: a printed line is not the solver's,
    and `CourantChecker` judges both), over the largest step the run records
    (`area_courant.run_step`: controlDict's `deltaT`, every `<time>/uniform/time`'s, the log's
    own). Where it cannot be computed, the reading check owes the time step
    (`reading.check_reading`, item (d)) and the sentence says it was not judged: printed line or
    not for a solver that prints none of its own (`area_courant.prints_no_courant`), where the
    log printed none for liquidFilmFoam, which prints its own. Off, or for any other run, () and
    nothing is read.

    Any exception the computation raises (a value foamlib reads that numpy or `int` cannot take:
    an `ngbPolyPatchIndex` of 1e999, a 400-digit velocity component, `OverflowError`) is "not
    computed", as an optional reader here guards itself: the time step is then owed, never a
    traceback. The case files' own read failures are `area_courant.UNREAD`, said by name.

    The series goes to `cfl.max` alone (`CheckContext.computed_courant`); `events` are not
    changed. So every other reader of a Courant number (`physics.laminar_unstable`'s Courant
    condition, `convergence.residual`'s `solve_converged` and its bar, the reading check's item
    (d), the coverage) reads the run as it does with the switch off, and the switch can only add
    `cfl.max` and the reading's item: it lowers a verdict and never raises one (GATE-26)."""
    if not (checks.enabled(checks.FA_EQUATIONS, inputs.checks) and events):
        return ()
    from courant.case.area_courant import (
        AreaCourant,
        Step,
        area_courant,
        as_printed,
        owes_area_time_step,
        prints_no_courant,
        run_step,
        with_area_courant,
    )

    case_dir = inputs.case_dir if inputs.source == "case_dir" else None
    solver = _solver(inputs, config)
    if not owes_area_time_step(solver, pair=pair, config=config):
        return ()
    try:
        found = area_courant(case_dir, solver, inputs.log_text, pair=pair)
        step = run_step(case_dir, getattr(config, "delta_t", None), events) \
            if found.per_second is not None else Step()
        # Only a number computed over a step read is a series: with neither, `with_area_courant`
        # gives the events back as they are, and a Courant line the log printed is not the
        # computed number.
        series = tuple((e.payload.courant_max, e.payload.time)
                       for e in with_area_courant(events, found, step)
                       if e.kind is EventKind.RESIDUAL
                       and getattr(e.payload, "courant_max", None) is not None) \
            if found.per_second is not None and step.value is not None else ()
    except Exception as exc:  # noqa: BLE001 - an optional reader: not computed, the step owed
        found, step, series = AreaCourant(why=f"the case could not be read whole "
                                              f"({exc.__class__.__name__})"), Step(), ()
    if series:
        not_assessed.append(sentences.area_courant_computed(
            largest=as_printed(max(co for co, _ in series)), steps=len(series),
            step=step.value, step_source=step.source, faces=found.faces, source=found.source))
        return series
    # Not computed: the reading check owes the time step, whatever Courant line the log holds
    # for a solver that prints none of its own (`prints_no_courant`: such a line is not the
    # solver's), and where the log printed none for one that does (liquidFilmFoam).
    printed = any(e.kind is EventKind.RESIDUAL and getattr(e.payload, "courant_max", None)
                  is not None for e in events)
    if prints_no_courant(solver) or not printed:
        not_assessed.append(sentences.area_time_step_not_judged(
            found.why or step.why or "no step was read"))
    return ()


def _area_march_steady(inputs: RunInputs, config, pair) -> bool | None:
    """`CaseConfig.area_ddt_steady` (TRD APL-17 as amended, `fa.equations`): for a run whose
    solver solves on the area mesh alone, whether `system/finite-area/faSchemes` declares its
    march steady (`area_courant.steady_area_march`, the case reader's rule); None for any other
    run, or with the switch off. Not read (no case directory, any exception): False, not steady,
    so the time step is owed and no Courant number is spared."""
    if not checks.enabled(checks.FA_EQUATIONS, inputs.checks):
        return None
    from courant.case.area_courant import solves_on_area_alone, steady_area_march

    if not solves_on_area_alone(_solver(inputs, config), pair=pair):
        return None
    try:
        return steady_area_march(inputs.case_dir if inputs.source == "case_dir" else None)
    except Exception:  # noqa: BLE001 - an optional reader: not read, not steady
        return False


def _solver(inputs: RunInputs, config) -> str | None:
    """`run.solver`: the log's solver (`solvers.solver_exec`, conformance's one reading: the last
    Exec line that names a solver, not a log's first, which may be a mesher's), else the
    caller's hint, else the deck's `application` (`solvers.run_solver`, the one rule, which the
    case reader's finite-area read asks too)."""
    return run_solver(inputs.log_text, inputs.solver_hint,
                      getattr(config, "solver", None) if config is not None else None)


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
    cited criterion (`courant.verify.coverage`), which version 1 never carries. Under
    `verdict.tier` (§32) it states `run.tier` (`forks.SolverVersion.tier`, of what ADP-1 read) and the
    zone, the coverage block's own value (`coverage.zone`), never recomputed. Under
    `report.credibility` (REP-9) it carries the credibility section, read from itself
    (`courant.verify.credibility`)."""
    from courant.verify import coverage, credibility

    v1, seen, decision, annotations = _decided(inputs)
    tiered = checks.enabled(checks.VERDICT_TIER, inputs.checks)
    cov = annotations.coverage if annotations is not None else None
    v2 = to_v2(v1, extracted=extracted_unconfirmed(inputs.spec), fork=seen.fork,
               solver_version=seen.version,
               tier=cast("Tier | None", seen.tier) if tiered else None,
               zone=getattr(cov, "zone", None) if tiered else None)
    if annotations is not None:
        v2 = coverage.annotate(v2, annotations)
    if checks.enabled(checks.REPORT_CREDIBILITY, inputs.checks):
        # TRD REP-9 (T-CRED-REPORT): read from the verdict's own coverage and basis; no verdict
        # moves.
        v2 = credibility.attach(v2)
    return v2, decision


def verify_inputs_v1(inputs: RunInputs) -> Verdict:
    """The decision as `courant.verdict/1`. Callers want `verify_inputs`; this is its first half."""
    return _decided(inputs)[0]


@wordre.bounded                                     # the case's keyword patterns (SPEC-2)
def _decided(inputs: RunInputs) -> tuple[Verdict, forks.SolverVersion, Decision | None,
                                         Annotations | None]:
    from courant.case.foamguard import guarded
    from courant.case.polymesh import as_init_mesh

    # APL-8, VER-21 (amended): under `solvers.by_pair` the solver lookups within read the tables
    # of the pair they are asked with (`forks.by_pair`); off, v2406's for every pair, as before.
    # VER-41: every mesh read within reads `neighbour` as the solver did under
    # `mesh.neighbour_padding` (`polymesh.as_init_mesh`).
    with forks.by_pair(checks.enabled(checks.SOLVERS_BY_PAIR, inputs.checks)), \
            as_init_mesh(checks.enabled(checks.NEIGHBOUR_PADDING, inputs.checks)):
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


def _seen(inputs: RunInputs, last: float | None) -> forks.SolverVersion:
    """ADP-1: the run's fork and version as the verdict reads them (`forks.read`), from the log's
    banner or the header of a file the run wrote, in no time directory later than `last`, the
    log's last step, under next (`fields.log_time`); the one reading (`_verify`, `run_pair`).
    Under `verdict.tier` (ADP-1 as amended, T-VER-TIER) a log text whose banners name more than
    one pair is judged on no one install's output, so its fork and version are unread (VER-5.18);
    a case directory's log cut to its solver section (`log.by_content`) reads that section's."""
    return forks.read(inputs.log_text, inputs.case_dir,
                      until=last if checks.enabled("fields.log_time", inputs.checks) else None,
                      deep=checks.enabled(checks.BANNER_DEPTH, inputs.checks),
                      section=checks.enabled(checks.VERDICT_TIER, inputs.checks))


def _unrecognised_fork(inputs: RunInputs, seen: forks.SolverVersion) -> str | None:
    """TRD ADP-3, VER-5.1's `unrecognised_log`, tier 3 (on by default, asked with `verdict.tier`,
    so never under `--checks 0.8.0`: never a verdict from another fork's reader): the not-checked
    line saying the log's banner names a fork whose log grammar the parser does not read
    (`parser.reads_fork`), or None. Where the verdict's own reading (`seen`) found no banner, the
    banner is looked for in the log's first `forks.BANNER_SCAN` characters
    (`forks.banner(deep=True)`, the one reading), for this question only: a cluster log's banner
    sits behind a preamble longer than `forks.LOG_HEAD`."""
    from courant.watcher.parser import reads_fork

    if not reads_fork(seen.fork):
        return sentences.unrecognised_fork(seen.label or str(seen.fork))
    if seen.source == forks.LOG_BANNER:
        return None
    fork, version = forks.from_banner(forks.banner(inputs.log_text, deep=True).text)
    if not reads_fork(fork):
        return sentences.unrecognised_fork(forks.label(fork, version) or str(fork))
    return None


def _unrecognised_share(counted: tuple[int, int], mode: str) -> str | None:
    """TRD ADP-3, VER-5.1's `unrecognised_log` under `log.unrecognised`: the not-checked line
    saying the parser read the time loop's lines (`counted`: read, of counted) in a share under
    the bar (`policy.below_bar`), or None. `policy.decide` asks it after VER-5.2."""
    read, of = counted
    if checks.enabled(checks.LOG_UNRECOGNISED, mode) and of and policy.below_bar(read / of):
        return sentences.unrecognised_share(read, of, policy.RECOGNISED_BAR)
    return None


def run_pair(inputs: RunInputs) -> forks.Pair | None:
    """APL-8: the (fork, version) pair the verdict will read `inputs`' run as (`_seen`), its log
    parsed as the verdict parses it (`parser_for`) for the last step that bounds the headers read.
    For `ingest.from_case_dir`, whose case reader's solver lookups must take the verdict's pair
    under `solvers.by_pair` when the log shows no banner (the review of T-VER-TABLES, finding 1):
    the parse does not depend on the pair (`parser_for` asks it outside the switch)."""
    last = None
    if policy.recognised(inputs.log_text):
        parsed = parsed_run(inputs)
        last = parsed[1].last_time if parsed is not None else None
    return forks.pair_of(_seen(inputs, last))


def _has_text(text: str) -> bool:
    """Whether `text` holds anything but white space: `bool(text.strip())`, without the copy of
    the whole log `strip` makes to say so (T-LOG-LIMIT, GATE-10 as amended 19 Dec 2026; `strip`
    and `isspace` share one definition of white space)."""
    return bool(text) and not text.isspace()


def parsed_run(inputs: RunInputs):
    """`inputs`' configuration and run (`as_run.Run`) as the verdict reads them, for a caller
    outside a verdict: the exit code as the verdict reads it (`verdict_exit_code`), the
    configuration from its view, the log parsed by the verdict's parser (`parser_for`). None for
    an empty log. The one copy of that sequence outside `_verify` (`run_pair`,
    `stop_reason.of_inputs` through `courant.verify.run_stop`)."""
    from courant.case.config import CaseConfig
    from courant.spec.as_run import Run

    if not _has_text(inputs.log_text):
        return None
    exit_code = inputs.exit_code_read()                 # GATE-10: a cut log's end is unknown
    config = CaseConfig.from_view(inputs.config_view, read_here=inputs.source == "case_dir")
    events = parser_for(inputs, config).parse_text(inputs.log_text, return_code=exit_code)
    return config, Run(inputs.log_text, inputs.log_name, tuple(events), exit_code=exit_code)


def run_stop(inputs: RunInputs):
    """Why `inputs`' run stopped (`stop_reason.Stop`, TRD VER-40), read from the run and the
    configuration the verdict reads (`parsed_run`), for a caller outside a verdict; None for an
    empty log. The verdict itself reads it from its own run (`stop_reason.of_run`)."""
    from courant.spec import stop_reason

    parsed = parsed_run(inputs)
    return None if parsed is None else stop_reason.of_run(inputs, *parsed)


def _verify(inputs: RunInputs, reads: Reads | None
            ) -> tuple[Verdict, forks.SolverVersion, Decision | None, Annotations | None]:
    from courant import __version__

    not_assessed: list[str] = [sentences.DISCRETISATION, sentences.VALIDATION]
    not_assessed.extend(inputs.log_notes)               # VER-24, `log.by_content`; else none
    is_recognised = policy.recognised(inputs.log_text)
    # The caller's exit code, as read; else 0 for a log that ends in End; else None, unknown,
    # never a nonzero code nobody returned (VER-3, VER-5.16). Whose End: VER-3a, behind
    # --checks next, counts only an End after the last time step. The parse below is the same
    # either way (0 and None emit no crash); VER-5.16 reads the difference, and so do the
    # endTime item and the ended-short line, through `Run.exit_code` (one reading).
    exit_code = inputs.exit_code_read()                 # GATE-10: a cut log's end is unknown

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
        not_assessed.extend(_mesh_limit(inputs))                       # VER-29, `say.limits`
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
    #: TRD FLD-8 (`nearwall.yplus.treatment`, behind --checks next): each wall patch's y+, for
    #: the check and for a specification's y+ items. None when not read.
    yplus_reading = None
    #: TRD ADP-3: (lines read, lines counted) of the log's time loop, as the parser counted them.
    counted = (0, 0)
    #: TRD VER-38 (`reader.noaccept`): what a reader correction that cannot accept set aside, in
    #: words (`policy.apply_noaccept`); and VER-42's (18 Dec 2026, `LAMINAR_INFLOW`) fact not
    #: read that a laminar run fed a turbulent inflow would be accepted on
    #: (`LaminarReading.held`).
    noaccept: list[str] = []
    if is_recognised:
        # VER-20: a multi-region log's residuals keyed by region under `--checks next`; under
        # the default read as v0.5.0 read them, and the verdict says which.
        parser = parser_for(inputs, config)                 # its settings, the one place
        keyed, multirun = parser.keyed, parser.multirun_solver
        events = list(parser.parse_text(inputs.log_text, return_code=exit_code))
        first_solve_at = parser.first_solve_at
        counted = (parser.lines_read, parser.lines_read + parser.lines_unread)
        if parser.duplicate_entry_traces:               # VER-38 (b)
            noaccept.append(sentences.duplicate_entry_set_aside(parser.duplicate_entry_traces))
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
        if _has_text(inputs.log_text) else None
    # VER-7b: the fields are judged against the log's last step, so they are read after it.
    last = run.last_time if run is not None else None
    # ADP-1: the fork and version, from the log's banner or the header of a file the run wrote
    # (system/controlDict's, an input, is reported only), under next (`fields.log_time`) in no
    # time directory later than the log's last step, as the fields are read. Reporting, on by
    # default; the policy reads only whether they are in the measured set (VER-5.10).
    # Under next (`version.banner_depth`, P-BANNER-DEPTH) the banner is looked for past a
    # cluster's preamble, in the log's first `forks.BANNER_SCAN` characters.
    seen = _seen(inputs, last)
    # APL-8: the pair the solver lookups take from here on, ADP-1's reading reshaped
    # (`forks.pair_of`); the configuration carries it to every reader it is given to
    # (`CaseConfig.pair`, never dumped, so no view or document changes).
    pair = forks.pair_of(seen)
    if config is not None:
        config = config.model_copy(update={"pair": pair})
        # VER-35 (`residual.linear_last`, behind next): the case's side of the last-corrector
        # reading, asked once and carried to every reader of `reads_first_solve` (never dumped).
        from courant.verification.convergence import linear_solver_of

        linear = linear_solver_of(_solver(inputs, config), pair=pair, case_dir=(
            inputs.case_dir if inputs.source == "case_dir" else None), checks=inputs.checks)
        if linear is not None:
            config = config.model_copy(update={"linear_solver": linear})
        # APL-17 as amended (`fa.equations`, behind next): a finite-area-only run's march is
        # declared steady or not by faSchemes, carried to `checkers.declares_steady` (never
        # dumped).
        area_steady = _area_march_steady(inputs, config, pair)
        if area_steady is not None:
            config = config.model_copy(update={"area_ddt_steady": area_steady})
    # APL-17 as amended 18 Dec 2026 (`fa.equations`, behind next): a finite-area-only solver's
    # area Courant number is computed from the case, for `cfl.max` alone; the events are not
    # changed (`_area_courant`).
    computed_courant = _area_courant(inputs, config, pair, events, not_assessed)
    # D3 (`verdict.tier`, T-VER-TIER): a tier 3 pair is said to be not supported. A log cut to
    # its solver section names its banners where the cut is made (`ingest`, `log_notes`).
    tiered = checks.enabled(checks.VERDICT_TIER, inputs.checks)
    version_line = forks.not_checked(seen, tiered=tiered)
    if version_line:
        not_assessed.insert(version_at, version_line)
    read = _fields(inputs.case_dir, last, inputs.checks, config, log_text=inputs.log_text)
    # VER-30 (`reader.rm40_gaps`): a case whose fields are its regions' alone is judged on them.
    fields = read if (getattr(read, "internal", None)
                      or getattr(read, "regions", None)) else None
    not_assessed.extend(_field_sentences(read, last, config))
    # VER-30 (`reader.rm40_gaps`): a prescribed flow solves no momentum or pressure equation, so
    # its log owes no residual history (VER-5.5) and the reading check no pressure or velocity;
    # its phase fraction, the one equation it solves, is read and judged instead. Asked once,
    # here, of the switch and of the log (a step that solved the flow says it was not
    # prescribed); the answer is handed to every reader that asks (the review of 3498dc0f).
    from courant.verify.reading import frozen_phase_fraction, phase_fraction, prescribed_flow

    prescribed = prescribed_flow(_solver(inputs, config), pair=pair, case_dir=inputs.case_dir,
                                 events=events, checks=inputs.checks)
    # On a prescribed flow, the log's phase fraction lines (`reading.phase_fraction`: every one
    # but the implicit predictor's, which the log itself shows), read once for the law, the
    # advisory and the reading check alike. On a flow not prescribed, those
    # of the steps the log shows frozen (no residual of the solver's pressure or velocity: v2406
    # re-reads the switch at every outer loop, so the switch as the file ends is not asked),
    # judged as a prescribed run's; None when no step was (the reviews of 70e0cadd and bfcff2bb).
    advected = (phase_fraction(inputs.log_text) if prescribed is not None else
                frozen_phase_fraction(_solver(inputs, config), pair=pair,
                                      log_text=inputs.log_text, checks=inputs.checks))
    if is_recognised and events:
        from courant.diagnosis.bundle import assemble_bundle
        from courant.diagnosis.checkers import CheckContext, run_all_checkers
        from courant.diagnosis.deterministic import DeterministicDiagnoser
        from courant.verification.checks import VerifyContext
        from courant.verification.suite import verify

        # VER-16b: the velocity components the latest U shows to be zero to machine precision,
        # left out of the residual bar by both its askers, and named below.
        zero = _zero_components(fields, events, config, inputs.checks, last)
        not_assessed.extend(_zero_sentence(zero, read))
        names = tuple(c.name for c in zero)
        # APL-9 (`residual.flow_fields`, behind --checks next): the residuals that are not the
        # flow's are judged by no residual check, and those a check would have read are named.
        scope = _residual_scope(events, config, inputs, pair=pair)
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
            read_still=_still_reader(inputs, config, run), pair=pair,
            read_inflow=_inflow_reader(inputs, config, run),
            # VER-32 (`cfl.first_own`): the judged section of a log written by several
            # applications is read by a parser with these settings, asked only then.
            new_parser=lambda: parser_for(inputs, config),
            # APL-17 (`fa.equations`): a computed area Courant number, for cfl.max alone.
            computed_courant=computed_courant,
            # The verdict's solver rule (`_solver`): the checks ask the same hint.
            solver_hint=inputs.solver_hint)
        finding_set = run_all_checkers(ctx)
        finding_set = checks.only_enabled(finding_set, inputs.checks)
        # VER-31 (`initial_field.bound`, behind --checks next): the starting field of a run
        # that adjusts its time step, held to the case's own boundary speeds; off, the limit
        # under `say.limits` (VER-29). A case directory's alone: a view holds no `0/`.
        from courant.verification.initial_field import for_verdict

        bound, said = for_verdict(
            inputs.case_dir if inputs.source == "case_dir" else None, config,
            solver=_solver(inputs, config), mode=inputs.checks, run=run)
        if bound is not None:
            finding_set.add(bound)
        not_assessed.extend(said)
        if not checks.enabled(checks.DECIDE_APPLICABILITY, inputs.checks):
            # Without the decision, a law is still asked its own condition, the decision's (one
            # implementation, `policy.held_by_own_condition`): a supersonic inlet decides nothing.
            from courant.diagnosis.findings import FindingSet

            kept, held = policy.held_by_own_condition(
                list(finding_set), config=config, solver=_solver(inputs, config),
                case_dir=inputs.case_dir, checks=inputs.checks, prescribed=prescribed)
            finding_set = FindingSet(kept)
            not_assessed.extend(sentences.finding_held(code, why) for code, why in held)
            from courant.verify.applicability import noaccept_held

            for code, _ in held:                        # VER-38 (a), without the decision
                said = noaccept_held(code, config=config, solver=_solver(inputs, config),
                                     case_dir=inputs.case_dir, checks=inputs.checks,
                                     log_text=inputs.log_text)
                if said is not None and said not in noaccept:
                    noaccept.append(said)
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
        # VER-42 as amended 18 Dec 2026, under `--checks next`: the inflow that raised it.
        from courant.diagnosis.checkers import laminar_inflow_sentence

        fed = laminar_inflow_sentence(ctx.laminar)
        if fed is not None:
            not_assessed.append(fed)
        # ...and what an accept would rest on that is not read (`LaminarReading.held`): held
        # with VER-38's, so a provisional accept is insufficient (VER-5.17) in every zone.
        if ctx.laminar is not None and ctx.laminar.held is not None \
                and ctx.laminar.held not in noaccept:
            noaccept.append(ctx.laminar.held)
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
        if advected is not None:    # VER-30: the law and the advisory on the phase fraction
            from courant.verification.checks import (
                phase_fraction_bounds,
                phase_fraction_overshoot,
            )
            from courant.verification.grade import TrustReport
            from courant.verify.reading import ISO_BOUNDING, printed_phase_fraction

            printed = printed_phase_fraction(_solver(inputs, config), pair=pair)
            overshoot = phase_fraction_overshoot(advected) if ISO_BOUNDING in printed else None
            judged = [phase_fraction_bounds(advected, printed=printed)]
            from courant.verify import kinds

            entry = kinds.entry_for(overshoot.check_code, None) if overshoot is not None else None
            if (checks.enabled(checks.DECIDE_APPLICABILITY, inputs.checks)
                    or not (entry is not None and entry.advisory_only)):
                # Under the decision, `applicability.applies` answers an advisory-only entry
                # first: listed among the advisories, it never decides.
                judged.append(overshoot)
            elif not overshoot.passed:
                # Without the decision, an advisory-only entry still: said, never graded or a
                # reason (`kinds.Entry.advisory_only`, `applicability.ADVISORY_ONLY`; the review
                # of 70e0cadd).
                from courant.verify.applicability import ADVISORY_ONLY, Item

                not_assessed.append(sentences.check_off_in_zone(Item(
                    overshoot.check_code, None, kinds.PRACTICE,
                    f"{ADVISORY_ONLY}; it found {overshoot.severity.value}: {overshoot.detail}")))
            judged = [r for r in judged if r is not None]
            if judged:
                trust = TrustReport.from_results(trust.run_id, [*trust.results, *judged])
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
        # FLD-8, behind next: y+ per wall patch from the fields read, by each patch's own wall
        # treatment; it replaces the default's skipped `nearwall.yplus` (VER-7c).
        if (inputs.case_dir and fields is not None
                and checks.enabled(checks.YPLUS_TREATMENT, inputs.checks)):
            from courant.verification import yplus
            from courant.verification.grade import TrustReport

            yplus_reading = yplus.read_yplus(inputs.case_dir, getattr(read, "source_time", None),
                                             getattr(read, "nu", None),
                                             log_text=inputs.log_text, pair=pair)
            judged, said = yplus.for_verdict(yplus_reading)
            not_assessed.extend(said)
            trust = TrustReport.from_results(trust.run_id, [
                judged if r.check_code == yplus.CODE else r for r in trust.results])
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
                envelope_fingerprint=_envelope_fingerprint(inputs, kind()),
                pair_measured=seen.measured, prescribed=prescribed)
            findings = list(decision.findings)
            finding_set = FindingSet(findings)
            trust = TrustReport.from_results(trust.run_id, list(decision.results))
        bundle = assemble_bundle(run_id=inputs.run_id, events=events, findings=finding_set,
                                 kb=_kb(), config=config, mesh=mesh, log_text=inputs.log_text,
                                 checks=inputs.checks)
        diagnosis = DeterministicDiagnoser(_kb()).diagnose(bundle)

    convergence = None
    unsettled: list[str] = []
    if inputs.case_dir and is_recognised and events:
        convergence, unsettled = _convergence(inputs, events, config, exit_code)
        if convergence.status == "NOT_ASSESSABLE" and not convergence.monitors_found:
            not_assessed.append(sentences.NO_MONITORS)

    if decision is None and checks.enabled(checks.DECIDE_APPLICABILITY, inputs.checks):
        decision = policy.deciding([], None, kind().fp, events=events,
                                   config=config, solver=_solver(inputs, config),
                                   log_text=inputs.log_text, checks=inputs.checks,
                                   case_dir=inputs.case_dir,
                                   envelope_fingerprint=_envelope_fingerprint(inputs, kind()),
                                   pair_measured=seen.measured, prescribed=prescribed)
    # VER-5.1's `unrecognised_log` (TRD ADP-3), the lines that say why, or None: a fork whose
    # log grammar the parser does not read (tier 3: on by default, on its banner alone, asked
    # before VER-5.2), or, under `log.unrecognised`, a time loop read in a share under the bar
    # (asked after VER-5.2: a crash the parser read rejects). The fork refusal is D3's tier 3,
    # asked with `verdict.tier` (1.0.0), so `--checks 0.8.0` judges such a log as 0.8.0 did
    # (VER-5.1 as amended 3 Dec 2026, T-REL-REVIEW policy-3).
    fork_unread = _unrecognised_fork(inputs, seen) if tiered else None
    share_unread = _unrecognised_share(counted, inputs.checks)
    # `findings` and `trust` are already what `decision` says may decide (APL-4).
    verdict, rule = policy.decide(is_recognised, events, findings, trust,
                                  truncated=exit_code is None,
                                  flow_prescribed=prescribed is not None,
                                  unrecognised=fork_unread is not None,
                                  under_bar=share_unread is not None)
    unrecognised = (fork_unread or share_unread) if rule == "VER-5.1" else None
    own_rule = rule                     # the run's own rule, before a specification's (VER-39)
    if prescribed is not None and not any(policy.is_residual_step(e) for e in events):
        not_assessed.append(sentences.flow_prescribed(prescribed))
    # Whether there is a grade is the run's own rule's to say, before any specification rule
    # replaces it: a specification can say the case is the wrong problem, not that a run whose
    # end is unknown is over (VER-5.16).
    graded = trust is not None and rule not in _UNGRADED
    if rule == "VER-5.1" and unrecognised is not None:
        not_assessed[0:0] = [sentences.UNRECOGNISED_LOG, unrecognised]
    elif rule == "VER-5.1":
        not_assessed.insert(0, sentences.NO_OUTPUT)
    elif rule == "VER-5.16":
        # GATE-10 (T-BIG-PARALLEL-READ): a log cut at the limit did not stop there; Courant
        # stopped reading it (`log_over_limit`, VER-5.16's second code, cause `courant`).
        not_assessed.insert(0, sentences.LOG_OVER_LIMIT if inputs.log_cut
                            else sentences.TRUNCATED_LOG)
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
                                        kind=run_kind if inputs.case_dir else None, pair=pair,
                                        yplus=yplus_reading)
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
    if checks.enabled(checks.SAY_WHY, inputs.checks):                  # VER-39, words only
        not_assessed.extend(_say_why(inputs, own_rule, config, run, events, pair,
                                     unrecognised=unrecognised is not None))
    # VER-40 (`run.stop_reason`, behind --checks next): the end condition that stopped the run
    # and whether the case's own stopping criteria were met, named on every verdict with a log
    # (`stop_reason`: one reading, one sentence).
    # None on a log cut at the limit (GATE-10): where its reading stopped is not where the run did.
    stopped = None
    if run is not None and checks.enabled(checks.STOP_REASON, inputs.checks):
        from courant.spec import stop_reason

        stopped = stop_reason.of_run(inputs, config, run)
        if stopped is not None:
            not_assessed.append(stop_reason.sentence(stopped))
    if checks.enabled("version.unsupported", inputs.checks):     # VER-5.10 (on from 0.7.0)
        # VER-5.18 (`version.unread`, behind --checks next): an unread version is not measured.
        # D3 (`verdict.tier`): a tier 2 or tier 3 pair is not measured either.
        verdict, rule = policy.apply_version(
            verdict, rule, seen.measured,
            unread=checks.enabled(checks.VERSION_UNREAD, inputs.checks),
            tier=seen.tier if tiered else None)
    # VER-5.20 and VER-5.21 (TRD VER-26, VER-27), VER-15 step 5 after VER-5.10: a collated
    # decomposition with no rank directory, a case dictionary that exists and could not be read.
    unread_inputs = _inputs_unread(inputs, config)
    verdict, rule = policy.apply_input(verdict, rule, **unread_inputs)
    if rule == "VER-5.20":
        not_assessed.append(sentences.collated_not_read(unread_inputs["collated"]))
    # The region files no check read: those the run wrote under `<time>/<region>/` less those a
    # judged check read (the energy-flow balance's phi, T and U of an open region), so "not
    # checked" and the reading check's item (e) name the same set (the reviews of 0.8.0: C4,
    # then minor 3).
    regions_unread = _regions_unread(read, judged_on,
                                     regions_judged=_judged(trust, "bounds.plausibility"))
    if read is not None and regions_unread != read.regions_unread:
        said = sentences.fields_in_regions(read.regions_unread)
        if said in not_assessed:
            not_assessed[not_assessed.index(said)] = sentences.fields_in_regions(regions_unread)
        # VER-30 (`reader.rm40_gaps`): the regions' files no check that decided judged.
        said = sentences.region_files_unread(read.regions_unread) if read.regions_unread else None
        now = sentences.region_files_unread(regions_unread) if regions_unread else None
        if said is not None and said in not_assessed:
            if now is not None:
                not_assessed[not_assessed.index(said)] = now
            else:
                not_assessed.remove(said)
        elif now is not None and getattr(read, "regions", None):
            not_assessed.append(now)
    # VER-5.17 (APL-7, `reading.check`, on by default from 0.8.0), VER-15 step 5 after VER-5.10:
    # a provisional accept stands only on a complete reading of the run; zone 3 is insufficient.
    # VER-30: the verdict's one answer of `prescribed_flow`, and the phase fraction read once
    # (on a flow not prescribed, its frozen steps', None when no step was frozen).
    phase = {"advected": advected}
    if checks.enabled(checks.READING_CHECK, inputs.checks) and verdict == "TRUSTWORTHY":
        from courant.verify.reading import check_reading

        reading = check_reading(solver=_solver(inputs, config), pair=pair, events=events,
                                config=config, log_text=inputs.log_text, exit_code=exit_code,
                                case_dir=inputs.case_dir, scope=scope, checks=inputs.checks,
                                regions_unread=regions_unread, prescribed=prescribed,
                                solid_hot=_solid_hot(read, inputs),
                                area_courant_computed=bool(computed_courant), **phase)
        verdict, rule = policy.apply_reading(verdict, rule, reading)
        if rule == "VER-5.17":
            not_assessed.append(sentences.reading_not_read(reading.missing))
    # VER-38 (`reader.noaccept`, behind --checks next), after VER-5.17's reading check: a reader
    # correction not yet measured that set aside what would have rejected or capped the run
    # (`Decision.noaccept`, a "Duplicate entry" stack read as no crash) never makes an accept;
    # nor does a laminar run fed a turbulent inflow (VER-42, `LaminarReading.held`).
    if decision is not None:
        noaccept.extend(n for n in decision.noaccept if n not in noaccept)
    held_back = verdict == "TRUSTWORTHY" and bool(noaccept)
    verdict, rule = policy.apply_noaccept(verdict, rule, noaccept)
    if held_back:
        not_assessed.append(sentences.reading_not_read(noaccept))
    # VER-40 (`run.stop_reason`, behind --checks next), after VER-38: a run stopped by the clock,
    # the launcher or a signal, or ended away from its endTime with a declared criterion not met
    # and no cause stated, is never accepted as converged.
    if verdict == "TRUSTWORTHY" and stopped is not None:
        from courant.spec.stop_reason import held

        verdict, rule = policy.apply_stop(verdict, rule, stopped)
        said = held(stopped)
        if rule == "VER-5.17" and said is not None:
            not_assessed.append(sentences.reading_not_read([said]))
    # CONV-15 (`settled.*`, behind --checks next), after VER-38: a monitored answer the
    # convergence block did not show settled, by a criterion switched on, holds an accept.
    held_unsettled = verdict == "TRUSTWORTHY" and bool(unsettled)
    verdict, rule = policy.apply_settled(verdict, rule, unsettled)
    if held_unsettled:
        not_assessed.append(sentences.answer_not_settled(unsettled))
    # VER-5.19 (APL-3, APL-4 as amended; D5), after VER-5.17: in zone 2 a rule of practice that
    # would reject inside its measured domain caps a provisional accept (`decision.caps`).
    verdict, rule = policy.apply_practice(verdict, rule, decision)
    if rule == "VER-5.19":
        not_assessed.append(sentences.practice_not_measured(cast("Decision", decision).caps))
    if checks.enabled(checks.SAY_LIMITS, inputs.checks):
        not_assessed.extend(_checks_off(decision, seen))               # VER-29
    annotations = None
    if decision is not None and checks.enabled(checks.VERDICT_COVERAGE, inputs.checks):
        # APL-5: what the verdict rests on, stated; it decides nothing. The zone of a verdict
        # that was not a provisional accept needs the reading too (zone 3 is any run's).
        from courant.verify import coverage
        from courant.verify.reading import check_reading

        if reading is None:
            reading = check_reading(solver=_solver(inputs, config), pair=pair, events=events,
                                    config=config, log_text=inputs.log_text,
                                    exit_code=exit_code, case_dir=inputs.case_dir, scope=scope,
                                    checks=inputs.checks,
                                    regions_unread=regions_unread, prescribed=prescribed,
                                    area_courant_computed=bool(computed_courant), **phase)
        annotations = coverage.build(decision, reading, events=events, config=config,
                                     checks=inputs.checks, zero_components=names,
                                     residual_set_aside=set_aside,
                                     first_solve_at=first_solve_at)
    if trust is not None:
        not_assessed.extend(f"{r.check_name}: {_skip_detail(r, reynolds_read)}"
                            for r in trust.results if r.skipped and r.detail)
    not_assessed.extend(limitations(findings, config, inputs.checks))

    extracted = conformance is not None and extracted_unconfirmed(inputs.spec)
    # D3 tier 3, ADP-3: a log not read as solver output (`unrecognised`) gives no reason from
    # any reader of it, only the specification's (and, in version 2, its one insufficient
    # reason), so no probable cause is listed from it either.
    reasons = policy.order_reasons(
        ([] if unrecognised is not None else _reasons(inputs, events, findings, trust))
        + _conformance_reasons(conformance, extracted=extracted))
    causes = tuple(_cause(i + 1, code)
                   for i, code in enumerate(_listed_causes(diagnosis, reasons)))
    grade = cast("_TrustReport", trust).grade.value if graded else None   # graded => trust

    return (Verdict(
        tool=ToolInfo(version=__version__, checks="next" if inputs.checks == "next" else None,
                      foamlib=_not_linear(inputs.checks),
                      log_read_limit=inputs.log_read_limit),   # GATE-10: `--log-read-limit`
        run=RunInfo(id=inputs.run_id, source=inputs.source,
                    solver=_solver(inputs, config), inputs=_manifest(inputs, reads)),
        verdict=cast("VerdictValue", verdict), rule=rule, grade=grade,   # policy's own words
        reasons=reasons, probable_causes=causes,
        not_assessed=_dedupe(not_assessed),
        # GATE-16 (`say.actions`): one registry sentence per reason; else 0.8.0's next action.
        next_action=((_said_actions(verdict, rule, reasons, conformance, seen, extracted,
                                    not_assessed)
                      if checks.enabled(checks.SAY_ACTIONS, inputs.checks) else None)
                     or (_conformance_action(conformance, extracted=extracted)
                         if rule in _SPEC_RULES else None)
                     or _next_action(verdict, rule, causes, events, inputs.log_name,
                                     not_assessed)),
        # D3 tier 3, ADP-3: nor any count a reader of a log not read made of it.
        stats=_stats((), ()) if unrecognised is not None else _stats(events, findings),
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


def limitation(finding, config=None, mode: str = "default") -> str:
    """The not-assessed sentence of a finding that reports Courant's own inability to read an
    input (`policy.READER_LIMITATIONS`), in `courant verify` and `courant preflight` alike. For
    `case.unread_value`, the local sentence that quotes what the case wrote (TRD VER-3b); its
    finding says it in fixed vocabulary. For `case.unreadable_dict` under `case.unread_dict`
    (`mode`, TRD VER-27), VER-5.21's line, which names each file and why in plain words."""
    if finding.id == "case.unreadable_dict" and checks.enabled(checks.CASE_UNREAD_DICT, mode):
        named = _unread_named(config)
        if named:
            return sentences.unread_dictionaries(named)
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
    from courant.spec.qoi import is_qoi

    out = []
    for item in block.items:
        if item.conforms is not False:
            continue
        what = item.note or f"{item.found} in the case, {item.specified} specified"
        whose = "the unconfirmed extracted specification" if extracted else \
            "the task specification"
        # SPEC-14 (`spec.qoi`, next): a quantity of interest is the run's answer, not a value of
        # the deck, so its miss has its own code and advice: the file it names is the run's own
        # output, never one to set a value in.
        qoi = is_qoi(item)
        out.append(Reason(
            code=(f"conformance.qoi.{_slug(item.name)}" if qoi
                  else f"conformance.{_slug(item.name)}"),
            kind="conformance",
            severity="major" if extracted else "critical",
            summary=(f"{item.name} is outside the reference {whose} declares: {what}" if qoi
                     else f"{item.name} does not match {whose}: {what}"),
            input=f"{item.file} ({item.location})",
            method=("quantity of interest against its declared reference (SPEC-14, ASME V&V 20)"
                    if qoi else "deck-versus-spec conformance (courant.spec/1)"),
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
    from courant.spec.qoi import is_qoi

    wrong = [i for i in block.items if i.conforms is False]
    if wrong and extracted:
        return ("The case differs from a specification a model extracted and nobody confirmed: "
                "review it, confirm it (courant spec confirm --by NAME) and lock its new hash, "
                "then re-verify.")
    # SPEC-14: a quantity of interest's miss is never advice to set a value in the file it was
    # read from (the run's own output); the deck's values are said first, as before.
    deck = [i for i in wrong if not is_qoi(i)]
    answers = [i for i in wrong if is_qoi(i)]
    said = []
    if deck:
        first = deck[0]
        more = f" (and {len(deck) - 1} more)" if len(deck) > 1 else ""
        said.append(f"The case does not set up the problem that was asked: set {first.name} to "
                    f"{first.specified} in {first.file}{more}, then re-run.")
    if answers:
        first = answers[0]
        more = f" (and {len(answers) - 1} more)" if len(answers) > 1 else ""
        said.append(f"The run's {first.name} is outside the reference the specification "
                    f"declares{more}: review the mesh, the model and the convergence, never the "
                    "files the run wrote, then re-run.")
    if said:
        return " ".join(said)
    if block.unreadable:
        return ("Some values the specification names could not be read from the case; see "
                "'Not checked'.")
    return None


def _convergence(inputs: RunInputs, events, config, exit_code: int | None):
    """CONV-12: the convergence block, and CONV-15's held lines (`converge.settled.held`, each
    criterion under its own switch; none under the default; `sentences.answer_not_settled` says
    them). The block sits beside the verdict;
    VER-5.4b is off. The exit
    code is the one the log was parsed with: None, an unknown end, reports no waste (VER-5.16)."""
    from courant.converge import settled, summary
    from courant.converge.series import assess_case
    from courant.verify.schema import ConvergenceBlock, num

    conv = assess_case(inputs.case_dir, log_text=inputs.log_text, events=events, config=config,
                       solver=inputs.solver_hint, exit_code=exit_code, checks=inputs.checks,
                       log_cut=inputs.log_cut)
    s = summary(conv)
    # each switch asked by its own constant (one name, written once: test_followup_minors E2)
    on = [name for name, yes in (
        (checks.SETTLED_MSER, checks.enabled(checks.SETTLED_MSER, inputs.checks)),
        (checks.SETTLED_WINDOW_CHANGE, checks.enabled(checks.SETTLED_WINDOW_CHANGE, inputs.checks)),
        (checks.SETTLED_UNCERTAINTY, checks.enabled(checks.SETTLED_UNCERTAINTY, inputs.checks)),
        (checks.SETTLED_ITERATIVE_ERROR,
         checks.enabled(checks.SETTLED_ITERATIVE_ERROR, inputs.checks)),
    ) if yes]
    unsettled = settled.held(settled.unsettled(conv, on)) if on else []
    return ConvergenceBlock(
        status=s["status"], regime=s["regime"], enters_verdict=s["enters_verdict"],
        converged_at_step=s["converged_at_step"], binding_monitor=s["binding_monitor"],
        change_after_stop=num(s["change_after_stop"]), change_counts=num(s["change_counts"]),
        change_fraction=num(s["change_fraction"]), wasted_steps=s["wasted_steps"],
        steps_total=s["steps_total"], wasted_fraction=num(s["wasted_fraction"]),
        wasted_wall_clock_s=num(s["wasted_wall_clock_s"]),
        wasted_core_hours=num(s["wasted_core_hours"]),
        monitors_assessed=s["monitors_assessed"], monitors_found=s["monitors_found"],
        messages=tuple(f.message for f in conv.findings if f.severity in ("WARN", "FAIL") and f.message)
    ), unsettled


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
        # VER-40 (`run.stop_reason`, behind --checks next): only a stop the log shows is the
        # case's own, as the endTime item and `stop_reason.read` read it (`logged_only`).
        how, reached, _ = as_run.end_against(
            run, end, rel=DEFAULT_REL_TOL, control_text=text,
            logged_only=checks.enabled(checks.STOP_REASON, inputs.checks))
    if how not in ("before", "past"):
        return None
    return sentences.ENDED_SHORT.format(reached=as_run._fmt(reached), log=run.log_name,
                                        where=how, end=as_run._fmt(end))


def _say_why(inputs: RunInputs, rule: str, config, run, events, pair, *,
             unrecognised: bool = False) -> list[str]:
    """TRD VER-39 (`say.why`, behind --checks next): the fact behind the run's own rule's
    sentence, where the case holds it; [] otherwise. Words only: it decides nothing, and it reads
    a case file only when its rule holds (VER-14: no other verdict's manifest changes).

    - VER-5.16: how far the log got (`as_run.how_far`): its last step against endTime, and the
      last ExecutionTime it printed.
    - VER-5.5: a solver that only advances a cloud (`solvers.advances_only`); a case that turns
      the residual lines off (`DebugSwitches/SolverPerformance 0`, `_foam_reader.debug_switch`).
    - VER-5.1 (`no_output`, not `unrecognised_log`), a case directory: controlDict's application,
      when it did not write the log judged, the program that did, and the case's utility logs.
    - VER-5.3, VER-5.4: a run that reached its endTime (`as_run.end_against`) with the
      residualControl its solver stops on (`solvers.stops_on_criterion`) not met at its last
      iteration (`convergence.control_unmet`)."""
    from courant.case import solvers
    from courant.spec import as_run
    from courant.spec.model import DEFAULT_REL_TOL

    end = getattr(config, "end_time", None)
    case_dir = inputs.case_dir if inputs.source == "case_dir" else None
    if rule == "VER-5.16" and inputs.log_cut:
        return []                   # GATE-10: the last step read is where Courant stopped reading
    if rule == "VER-5.16":
        last, where, clock = as_run.how_far(run, end, rel=DEFAULT_REL_TOL)
        return [] if last is None else [
            sentences.truncated_at(last, where, end, clock, inputs.log_name)]
    if rule == "VER-5.5":
        out: list[str] = []
        solver = _solver(inputs, config)
        calls = solvers.advances_only(solver, pair=pair)
        if solver and calls:
            out.append(sentences.cloud_only(solver, calls))
        if case_dir:
            from courant.case._foam_reader import debug_switch

            if debug_switch(case_dir, "SolverPerformance") == 0:
                out.append(sentences.SOLVER_PERFORMANCE_OFF)
        return out
    if rule == "VER-5.1" and not unrecognised and case_dir:
        from courant.case._foam_reader import application
        from courant.cli.tail import utility_logs

        app = application(case_dir)
        programs = [e.program for e in solvers.exec_lines(inputs.log_text)]
        program = programs[-1] if programs else None
        if app is None or program == app:
            return []
        others = [n for n in utility_logs(case_dir, checks=inputs.checks, finished=True)
                  if n != inputs.log_name]
        return [sentences.no_application_output(app, inputs.log_name, program, others)]
    if rule in ("VER-5.3", "VER-5.4") and run is not None and end is not None:
        how, _, _ = as_run.end_against(run, end, rel=DEFAULT_REL_TOL)
        solver = _solver(inputs, config)
        loop = solvers.residual_control_loop(solver, pair=pair)
        if how != "reached" or loop is None or not solvers.stops_on_criterion(
                solver, f"{loop}/residualControl", pair=pair):
            return []
        from courant.verification.convergence import control_unmet

        unmet = control_unmet(list(events), config)
        return [sentences.end_unmet(end, inputs.log_name, loop, unmet)] if unmet else []
    return []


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
    # VER-44 (`log.regions.coupled`): with the coupled solve's energy line taken, the verdict says
    # it was judged as one matrix over the coupled regions, and says a line was not judged only of
    # those left unstored. With none taken, or without the switch, the sentence as before.
    if has_coupled_solve(text):
        if parser.coupled_energy and parser.coupled_stored:
            out.append(sentences.MULTI_REGION_COUPLED_JUDGED)
            if parser.unattributed:
                out.append(sentences.MULTI_REGION_COUPLED_REST)
        elif parser.unattributed or not parser.coupled_energy:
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
#: VER-5.18's next action: the version was not read (the not-checked line says why). The text is
#: also the registry's sentence for its code (`sentences.NEXT_ACTION`, one place).
_UNREAD_ACTION = sentences.NEXT_ACTION["unread_version"]
#: VER-5.19's next action (D5): the findings are named in the reason and under 'Not checked'.
_PRACTICE_ACTION = sentences.NEXT_ACTION["practice_unmeasured"]
#: VER-5.20's and VER-5.21's (TRD VER-26, VER-27): the directory and the dictionaries are named in
#: the reason and under 'Not checked'.
_COLLATED_ACTION = sentences.NEXT_ACTION["collated_decomposition"]
_DICTIONARY_ACTION = sentences.NEXT_ACTION["dictionary_unread"]


def _next_action(verdict: str, rule: str, causes, events, log_name: str,
                 not_assessed=()) -> str | None:
    """0.8.0's next action of a non-accept. VER-5.1's follows its code (`sentences.
    insufficient_for`, read from the not-checked lines as the reason's code is): a log given and
    not read as solver output (`unrecognised_log`, TRD ADP-3) has its own sentence."""
    if verdict == "TRUSTWORTHY":
        return None
    if rule == "VER-5.10":
        return _UNMEASURED_ACTION
    if rule == "VER-5.19":
        return _PRACTICE_ACTION
    if rule == "VER-5.18":
        return _UNREAD_ACTION
    if rule == "VER-5.20":
        return _COLLATED_ACTION
    if rule == "VER-5.21":
        return _DICTIONARY_ACTION
    if rule == "VER-5.17" and sentences.insufficient_for(rule, not_assessed).name == \
            "answer_unsettled":
        return sentences.NEXT_ACTION["answer_unsettled"]      # CONV-15, VER-5.17's second code
    if rule == "VER-5.17":
        return ("Courant did not read this run whole (see what was not checked); judge it by "
                "its own log and fields, or verify a run of a solver Courant reads.")
    if rule == "VER-5.16" and sentences.insufficient_for(rule, not_assessed).name == \
            "log_over_limit":
        return sentences.NEXT_ACTION["log_over_limit"]        # GATE-10, VER-5.16's second code
    if rule == "VER-5.16":
        return f"{log_name} stops before the solver's End. {sentences.NEXT_ACTION['truncated_log']}"
    if verdict == "NOT_ASSESSABLE" and rule == "VER-5.1" \
            and sentences.insufficient_for(rule, not_assessed).name == "unrecognised_log":
        return sentences.NEXT_ACTION["unrecognised_log"]
    if verdict == "NOT_ASSESSABLE":
        return sentences.NEXT_ACTION["no_output"]
    if causes:
        entry = _kb().get(causes[0].code)
        if entry is not None and entry.canonical_fixes:
            return f"Suggested, not applied: {entry.canonical_fixes[0].description}"
    if any(e.kind is EventKind.CRASH for e in events):
        return (f"The run did not complete. Read the fatal error in {log_name} and correct "
                "the setup before re-running.")
    return "Review the reasons above before using this result."


def _cited_codes(verdict: str, rule: str, reasons, not_assessed=()) -> list[str]:
    """The distinct codes a verdict cites, in the order `courant.verdict/2` lists its reasons
    (`verdict2.to_v2`): the conformance reasons, then an insufficient verdict's one closed code
    (GATE-4), then the rest."""
    lead = sum(1 for _ in itertools.takewhile(lambda r: r.kind == "conformance", reasons))
    cited = [r.code for r in reasons[:lead]]
    if verdict == "NOT_ASSESSABLE":
        cited.append(sentences.insufficient_for(rule, not_assessed).code)
    cited += [r.code for r in reasons[lead:]]
    return list(dict.fromkeys(cited))


def _tier2_conform(conformance) -> str:
    """The tier 2 answer's count of the specification (D3: "N of N named values conform"), or
    nothing without one."""
    if conformance is None:
        return ""
    good = sum(1 for i in conformance.items if i.conforms is True)
    return f"; with the specification, {good} of {len(conformance.items)} named values conform"


def _said_actions(verdict: str, rule: str, reasons, conformance,
                  seen: forks.SolverVersion, extracted: bool = False,
                  not_assessed=()) -> str | None:
    """GATE-16 (`say.actions`): a non-accept's next action, one sentence per distinct code it
    cites, from the one registry (`courant.verify.codes`), each said once, in the reasons'
    order; None for an accept, or when no code cited has a sentence (the caller then gives
    0.8.0's next action). `unsupported_version`'s is D3's tier 2 answer, filled with the pair
    read and the measured set. The only verdict path that reads the registry.

    With `extracted` (a specification a model extracted and nobody confirmed, SPEC-7) a
    mismatch's `conformance.<item>` (or `conformance.qoi.<item>`) sentence is not said: that specification binds nothing, so
    it never asks the case to change; `spec_extracted_mismatch`'s asks to review and confirm it,
    as `_conformance_action` does."""
    if verdict == "TRUSTWORTHY":
        return None
    from courant.verify import codes

    values = {"read": seen.label or codes.ACTION_VALUES["read"],
              "measured": forks.measured_label(), "conform": _tier2_conform(conformance)}
    said: list[str] = []
    for code in _cited_codes(verdict, rule, reasons, not_assessed):
        entry = codes.lookup(code)
        if extracted and entry is not None and entry.id in ("conformance.<item>",
                                                            "conformance.qoi.<item>"):
            continue
        text = entry.say(**values) if entry is not None else None
        if text and text not in said:
            said.append(text)
    return " ".join(said) or None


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
