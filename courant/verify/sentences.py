"""Fixed sentences for what could not be checked (TRD VER-7).

These are product surface. They are quoted exactly in reports and in the
MCP output, so changing one is a visible change, not a refactor.
"""

import re
from dataclasses import dataclass

DISCRETISATION = "Discretisation error was not quantified: a single mesh was supplied."
VALIDATION = "Accuracy against a reference was not assessed: no reference data was supplied."
NO_FIELDS = "Solution fields were not read: no time directory with fields was found."
NO_CONFIG = "The case configuration could not be read; setup rules that need it were not run."
NO_MESH = "Mesh quality metrics were not available: no log.checkMesh was found."
MESH_PARTIAL = ("Mesh quality was read from constant/polyMesh for the cell aspect ratio only: "
                "no log.checkMesh was found, so skewness, non-orthogonality and negative "
                "volumes were not checked.")
NO_OUTPUT = "No solver output was recognised in the log."
#: VER-5.1's second code's line (GATE-4 `unrecognised_log`, TRD ADP-3), listed first as
#: `NO_OUTPUT` is (`ORDER`). One sentence for both of its causes, saying only what was done
#: (VER-5.1 as amended 3 Dec 2026, T-REL-REVIEW policy-4): the line after it says which cause
#: (`UNRECOGNISED_FORK`: the banner alone refused it, and no share was computed; or
#: `UNRECOGNISED_SHARE`).
UNRECOGNISED_LOG = ("The log was not read as solver output, so the run was not judged: its banner "
                    "names a fork whose log Courant does not read, or too little of it was "
                    "recognised (see 'Not checked').")
NO_RESIDUALS = "The log contains no residual history."
NO_TIME_MARKERS = ("The log's residuals carry no time step: no 'Time =' line was found, so which "
                   "step the run reached, and that it ended, cannot be shown.")
#: VER-5.16: no exit code was given, the log does not end in the solver's `End`, and it shows no
#: fatal signature (`courant.watcher.exitcode`). A run still writing, a window of a longer log,
#: or a run stopped from outside: none of them is evidence that the solver failed.
TRUNCATED_LOG = ("The log stops before the solver's End and shows no fatal error or crash "
                 "signal, so whether the run finished, failed or is still running cannot be told.")
#: GATE-10 as amended 18 Dec 2026 (T-BIG-PARALLEL-READ): VER-5.16's second code,
#: `log_over_limit`, in place of `TRUNCATED_LOG` on a log longer than the most Courant reads of one
#: log (`ingest.LOG_READ_LIMIT`). Courant stopped reading, not the run: whether the run stopped is
#: not known. Courant's own bound, so GATE-4's `courant`. It marks the code (`SECOND_CODE`).
LOG_OVER_LIMIT = ("The log is longer than the most Courant reads of one log, so its end was not "
                  "read: whether the run finished, failed or is still running is not judged.")

#: TRD VER-20: a multi-region log, ESI's CHT solvers (`Solving for fluid region <name>` headers)
#: or OpenFOAM.org's foamMultiRun (each time-loop line behind a prefix naming its region).
_region_dicts = ("The regions' own dictionaries (system/<region>/, constant/<region>/, "
                 "0/<region>/) were not read.")
#: Under the default an ESI multi-region log's residuals are read as v0.5.0 read them, and the
#: verdict says so. A field one region alone solves was judged on that region's own residual.
MULTI_REGION_MERGED = ("This is a multi-region log, and its residuals were read as one set: a "
                       "field solved in more than one region was judged on the last region's "
                       "residual only (--checks next keys them by region). " + _region_dicts)
#: Under `--checks next` (`log.regions`): each residual under the region the log names for it.
#: The Courant clause only when a region's Courant number was read: a steady CHT solver
#: (chtMultiRegionSimpleFoam) prints none.
MULTI_REGION_KEYED = ("This is a multi-region log: each residual was read under the region the "
                      "log names for it (field@region). " + _region_dicts)
MULTI_REGION_KEYED_COURANT = ("This is a multi-region log: each residual was read under the "
                              "region the log names for it (field@region), and the Courant "
                              "number is the largest region's. " + _region_dicts)
#: Under `--checks next` on a case directory whose regions the case reader read (`case.regions`,
#: TRD VER-3d): what of the regions' own dictionaries was read, and what was not.
_region_dicts_read = ("Each region's fvSchemes and fvSolution (system/<region>/) and the boundary "
                      "conditions of its start fields (0/<region>/) were read, in place of the "
                      "top level's; its constant/<region>/ dictionaries (the thermophysical model, "
                      "turbulence) were not.")
#: The same when each region's thermophysicalProperties was read too (`case.regions.whole`, TRD
#: VER-3e: `CaseConfig.region_thermo` holds every region): an ESI CHT solver's layout.
_region_dicts_thermo_read = ("Each region's fvSchemes and fvSolution (system/<region>/), its "
                             "thermophysical model (constant/<region>/thermophysicalProperties) "
                             "and its start fields (0/<region>/: the boundary conditions, and the "
                             "fields its solver must read) were read, in place of the top "
                             "level's; its turbulence dictionary was not.")
MULTI_REGION_KEYED_READ = ("This is a multi-region log: each residual was read under the region "
                           "the log names for it (field@region). " + _region_dicts_read)
MULTI_REGION_KEYED_COURANT_READ = ("This is a multi-region log: each residual was read under the "
                                   "region the log names for it (field@region), and the Courant "
                                   "number is the largest region's. " + _region_dicts_read)
#: The same when a region's dictionary or `0/<region>/` was missing or could not be read (the
#: review of T-MULTI-REGION, m2: the sentence above claimed every one): which, is said apart.
_region_dicts_part = ("The regions' own fvSchemes, fvSolution (system/<region>/) and start fields "
                      "(0/<region>/) were read in place of the top level's, except those named "
                      "as not found or not read; their constant/<region>/ dictionaries were not.")
_region_dicts_thermo_part = ("The regions' own fvSchemes, fvSolution (system/<region>/), "
                             "thermophysical models (constant/<region>/thermophysicalProperties) "
                             "and start fields (0/<region>/) were read in place of the top "
                             "level's, except those named as not found or not read; their "
                             "turbulence dictionaries were not.")
MULTI_REGION_KEYED_PART = ("This is a multi-region log: each residual was read under the region "
                           "the log names for it (field@region). " + _region_dicts_part)
MULTI_REGION_KEYED_COURANT_PART = ("This is a multi-region log: each residual was read under the "
                                   "region the log names for it (field@region), and the Courant "
                                   "number is the largest region's. " + _region_dicts_part)
MULTI_REGION_KEYED_THERMO_READ = ("This is a multi-region log: each residual was read under "
                                  "the region the log names for it (field@region). "
                                  + _region_dicts_thermo_read)
MULTI_REGION_KEYED_COURANT_THERMO_READ = (
    "This is a multi-region log: each residual was read under the region the log names for it "
    "(field@region), and the Courant number is the largest region's. "
    + _region_dicts_thermo_read)
MULTI_REGION_KEYED_THERMO_PART = ("This is a multi-region log: each residual was read under "
                                  "the region the log names for it (field@region). "
                                  + _region_dicts_thermo_part)
MULTI_REGION_KEYED_COURANT_THERMO_PART = (
    "This is a multi-region log: each residual was read under the region the log names for it "
    "(field@region), and the Courant number is the largest region's. "
    + _region_dicts_thermo_part)
#: Under `case.regions`: some regions have a checkMesh log (`log.checkMesh.<region>`) and not all,
#: so the metrics are those logs' worst and the other regions' meshes were not checked. Names no
#: region.
MESH_REGIONS_PARTIAL = ("Mesh quality was read from the checkMesh logs of some regions only "
                        "(log.checkMesh.<region>): the other regions' meshes were not checked.")
MULTI_REGION_COUPLED = ("Residuals solved after 'Solving energy coupled regions' were not judged: "
                        "the log does not say which region each belongs to.")
#: TRD VER-44 (`log.regions.coupled`, by default from 1.1.0): the coupled solve's energy line
#: judged, and the lines after it left unstored, each said apart (the review of T-CHT-COUPLED,
#: minor 2), so the energy line is never said to be unjudged.
MULTI_REGION_COUPLED_JUDGED = ("The energy residual solved after 'Solving energy coupled regions' "
                               "was judged as one matrix over the coupled regions.")
MULTI_REGION_COUPLED_REST = ("The other residuals solved after 'Solving energy coupled regions' "
                             "were not judged: the log does not say which region each belongs "
                             "to.")
#: Under the default an OpenFOAM.org foamMultiRun log is read as v0.5.0 read it, which reads no
#: line behind its prefix: no `Time =` line, so no numbered step (VER-5.15), and no region. The
#: sentence names neither the fork nor the solver (ARC-14: the decision code names none).
MULTI_REGION_PREFIX_UNREAD = ("This is a multi-region log that writes each line of its time loop "
                              "behind a prefix, the region's name or blanks of the same width. "
                              "The prefix was not read (--checks next reads it), so neither its "
                              "'Time =' lines nor its regions were read.")

#: A run whose log shows the solver finished away from its endTime, not on a criterion of its
#: own (`courant.spec.as_run.end_against`; the hard-proofing audit, 21 Oct 2026: a cavity with
#: `stopAt nextWrite` ended at t = 0.1 of 0.5 and was accepted with no word of it). Reporting:
#: whether the task asked for that stop is the task's to say (TRD SPEC-13).
ENDED_SHORT = ("The run ended at t = {reached} ({log}), {where} its endTime {end}: whether it was "
               "meant to stop there was not checked against what ran.")

# ---------------------------------------------------------------- VER-39: the reason, named
#: TRD VER-39 (`say.why`, by default from 1.1.0): the fact behind a rule's fixed sentence, said
#: beside it where the case holds it. Words only: no verdict moves. Each is the run's (cause
#: `run`): what the run wrote, set or ran, which a re-run changes.
#:
#: VER-5.16: how far a log whose end is unknown got (`as_run.how_far`, which does not ask that
#: the run ended): its last time step against the case's endTime, and the last ExecutionTime it
#: printed.
TRUNCATED_AT = ("How far the log got: its last time step is t = {last} ({log}), {against}, and "
                "the last ExecutionTime it printed is {clock} s.")
TRUNCATED_AT_NO_CLOCK = ("How far the log got: its last time step is t = {last} ({log}), "
                         "{against}, and it printed no ExecutionTime.")
#: VER-5.5: the case turns the solves' residual lines off (`_foam_reader.debug_switch`). A solve
#: prints when `solverControls.getOrDefault<int>("log", solverPerformance::debug)` is not 0
#: (fvMatrixSolve.C), and every shipped chemFoam tutorial sets the switch to 0 (5 of 5).
#: It and `CLOUD_ONLY` state the verdict only as the run's own (without a specification): a
#: nonconformant specification turns VER-5.5 into a VER-5.7 reject (`policy.apply_conformance`),
#: and the line stands beside that reject (T-SAY-WHY review).
SOLVER_PERFORMANCE_OFF = ("system/controlDict sets SolverPerformance 0 under DebugSwitches, which "
                          "turns off the residual line of every solve whose fvSolution entry "
                          "sets no log level of its own, so the log holds no residual history to "
                          "judge: without a task specification the run is insufficient however "
                          "it ran.")
#: VER-5.5: a solver that solves no field equation of its own and advances a library's cloud
#: (`solvers.advances_only`). PLAN 16 Dec 2026 section 5, S's decision 3: insufficient by design.
CLOUD_ONLY = ("{solver} solves no field equation of its own: it advances {calls}, so its log "
              "holds no residual history, and without a task specification the run is "
              "insufficient by design. Finite numbers at its end are no evidence that it is "
              "valid; Courant judges such a run only against a task specification (courant "
              "verify <case> --spec <spec.json>), which can reject a value set otherwise than "
              "asked and never accepts it.")
#: VER-5.1: the log judged holds no solver output, and the case's controlDict names an
#: application that did not write it (`_foam_reader.application`, `solvers.exec_lines`).
NO_APPLICATION_OUTPUT = ("system/controlDict names the application {application}, and no output "
                         "of it was judged: {found}.")
#: VER-5.3/5.4: the run reached its endTime (`as_run.end_against`) with its own residualControl,
#: the one its solver stops on, not met at its last iteration (`convergence.control_unmet`).
END_UNMET = ("The run reached its endTime {end} ({log}) with its own residualControl ({loop}) "
             "not met at its last iteration: {unmet}.")

_AGAINST = {"before": "short of its endTime {end}", "reached": "at its endTime {end}",
            "past": "past its endTime {end}"}


def truncated_at(last: float, where: str | None, end: float | None, clock: float | None,
                 log: str) -> str:
    """VER-5.16's line (`TRUNCATED_AT`): `where` is `as_run.how_far`'s ("before", "reached",
    "past", or None when no endTime was read)."""
    from courant.spec.as_run import _fmt

    against = (_AGAINST[where].format(end=_fmt(end)) if where is not None and end is not None
               else "its endTime not read")
    if clock is None:
        return TRUNCATED_AT_NO_CLOCK.format(last=_fmt(last), log=log, against=against)
    return TRUNCATED_AT.format(last=_fmt(last), log=log, against=against, clock=f"{clock:g}")


def cloud_only(solver: str, calls) -> str:
    """VER-5.5's line for a solver that only advances a cloud (`CLOUD_ONLY`)."""
    return CLOUD_ONLY.format(solver=solver, calls=_and(list(calls)))


def no_application_output(application: str, log: str, program: str | None, utilities) -> str:
    """VER-5.1's line (`NO_APPLICATION_OUTPUT`): the program that wrote the log judged (its last
    Exec line's, None for none) and the case's utility logs other than it, by name."""
    found = (f"the log judged, {log}, was written by {program}" if program
             else f"the log judged, {log}, names no program on an Exec line")
    if utilities:
        found += f"; the case's utility logs: {', '.join(utilities)}"
    return NO_APPLICATION_OUTPUT.format(application=application, found=found)


def end_unmet(end: float, log: str, loop: str, unmet) -> str:
    """VER-5.3/5.4's line (`END_UNMET`): `unmet` is `convergence.control_unmet`'s (field,
    residual, tolerance), in the log's order."""
    from courant.spec.as_run import _fmt

    said = "; ".join(f"{name} {residual:.3g} against {tol:g}" for name, residual, tol in unmet)
    return END_UNMET.format(end=_fmt(end), log=log, loop=loop, unmet=said)

#: TRD VER-40 (`run.stop_reason`, behind --checks next): the end condition that stopped the run,
#: and whether the case's own declared stopping criteria were met, on every verdict with a log.
#: Filled by `courant.spec.stop_reason.sentence` alone (one reading, one sentence; VER-39's
#: sentences call it). The run's own record, so GATE-4's `run`.
STOPPED = "Why the run stopped ({log}): {how}; {criteria}."

#: Order in which fixed sentences appear, before per-check sentences.
ORDER = (NO_OUTPUT, UNRECOGNISED_LOG, TRUNCATED_LOG, LOG_OVER_LIMIT, NO_RESIDUALS,
         NO_TIME_MARKERS, NO_CONFIG, NO_MESH, MESH_PARTIAL, NO_FIELDS, DISCRETISATION, VALIDATION)

# ---------------------------------------------------------------- VER-7b: which fields were judged
def fields_unread(time: str, names) -> str:
    """The fields at the time read exist and could not be read, on any rank (in place of
    NO_FIELDS when none could)."""
    return (f"Solution fields at t = {time} were found and could not be read "
            f"({', '.join(names)}): the checks that need them were not run.")


#: A finding its law's own condition set aside under the default
#: (`policy.held_by_own_condition`), GATE-4 cause `run`: the case's own conditions set the law
#: aside (the third review of 0.8.0, minor 4).
FINDING_HELD = "{code} was found and did not decide: {why} (its condition, TRD APL-3)."


def finding_held(code: str, why: str) -> str:
    """`FINDING_HELD`, filled: the finding is reported here and does not decide."""
    return FINDING_HELD.format(code=code, why=why)


def _listed(names, most: int = 8) -> str:
    shown = list(names)[:most]
    more = len(names) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


def fields_in_regions(names) -> str:
    """In NO_FIELDS' place for a case whose fields are under its time's region directories
    (`FieldData.regions_unread`, read off the disk): the files exist, and the field checks read a
    time directory's own fields, not a region's. `names` are those no reader read
    (`pipeline._regions_unread`: the energy-flow balance may read an open region's phi, T and
    U, VER-22 (c)); none left, the sentence says where the fields are without a list."""
    if not names:
        return ("Solution fields were not read by the field checks: the run wrote them under its "
                "regions' time directories, and the field checks read a time directory's own "
                "fields, not a region's.")
    return ("Solution fields were not read: the run wrote them under its regions' time "
            f"directories ({_listed(names)} were read by no check), and the field checks read "
            "a time directory's own fields, not a region's.")


def region_files_unread(names) -> str:
    """Behind `reader.rm40_gaps` (TRD VER-30, P-REGION-FIELDS), where the field checks read the
    regions' fields: the files under the regions' time directories no check that decided judged
    (`pipeline._regions_unread`): one that did not parse as a field, one not written (a region
    or a bounded field named `(not written)`), or one read when the plausibility check did not
    decide. `names` is not empty."""
    return ("Solution fields under the regions' time directories were read, but no check that "
            f"decided judged {_listed(names)}.")


def flow_prescribed(why: str) -> str:
    """Under `reader.prescribed_flow` (TRD VER-30, by default from 1.1.0): a run whose flow is
    prescribed
    (`reading.prescribed_flow`, which gives `why`: the switch and the solver's line) and whose
    log holds no residual history, as such a run's does not."""
    return (f"The flow is prescribed ({why}): no momentum or pressure residual was owed, and "
            "the log holds no residual history.")


def regions_unread_missing(names) -> str:
    """The reading check's item (e) (`courant.verify.reading`): the files a run wrote under its
    time's `<region>/` directories that no reader read (`pipeline._regions_unread`)."""
    return f"the fields the run wrote under its regions, read by no check: {_listed(names)}"


def _on_ranks(partial) -> str:
    return ", ".join(f"{name} on {read} of {ranks}" for name, read, ranks in partial)


def fields_partly_read(time: str, partial) -> str:
    """A decomposed case's field that some ranks read and others did not (absent there, or there
    and not read): the checks ran on the cells of the ranks read. `partial` is
    `FieldData.partial`, (name, ranks read, ranks)."""
    return (f"Solution fields at t = {time} were read on some ranks only ({_on_ranks(partial)}): "
            "the checks that need them judged only those ranks' cells.")


def fields_none_by_log(last: str) -> str:
    """Under `--checks next`, in NO_FIELDS' place when every solved time directory is later than
    the log's last step (`fields_left_after_log` names them): NO_FIELDS would say none was
    found."""
    return ("Solution fields were not read: no time directory with fields was found at or before "
            f"the log's last time step (t = {last}).")


def fields_unread_reason(time: str, unread, partial) -> str:
    """Under `--checks next` (`fields.unread`): the reason a field the run wrote at the time
    judged and that was not read, or was read on some ranks only, gives (a minor check, grade B
    at most). Fixed vocabulary: a time and field names."""
    if unread and partial:
        return (f"Solution fields at t = {time} could not be read ({', '.join(unread)}) or were "
                f"read on some ranks only ({_on_ranks(partial)}): the run's state at the time "
                "judged was not checked whole")
    if unread:
        return (f"Solution fields at t = {time} could not be read ({', '.join(unread)}): the "
                "run's state at the time judged was not checked")
    return (f"Solution fields at t = {time} were read on some ranks only ({_on_ranks(partial)}): "
            "the run's state at the time judged was checked on part of the domain")


def fields_after_log(read: str, last: str) -> str:
    """By default: the fields read are later than the log's last step."""
    return (f"Solution fields were read at t = {read}, later than the log's last time step "
            f"(t = {last}): they may be another run's, and this run's final fields were not "
            "checked.")


def fields_left_after_log(times, last: str) -> str:
    """Under `--checks next`: the time directories later than the log's last step, not read."""
    return (f"Time directories later than the log's last time step (t = {last}) were not read "
            f"({', '.join(times)}): they are not part of the run the log records.")


def fields_ranks_later(read: str, ranks: str) -> str:
    """By default: the root was read, and the ranks hold a later time."""
    return (f"Solution fields were read from the case root at t = {read}; processor*/ hold a "
            f"later time (t = {ranks}), whose fields were not checked.")


def fields_early(read: str, last: str, *, later_left: bool = False) -> str:
    """The latest fields written are more than one write interval before the log's last step.
    With `later_left` (under `--checks next`, later directories not read), the latest at or
    before that step."""
    if later_left:
        return (f"Solution fields were read at t = {read}, the latest time written at or before "
                f"the log's last time step (t = {last}) and more than one write interval before "
                "it: the run's final fields were not found.")
    return (f"Solution fields were read at t = {read}, the latest time written, more than one "
            f"write interval before the log's last time step (t = {last}): the run's final "
            "fields were not found.")


# ---------------------------------------------------------------- PRE-7: what the setup rules did not read
#: `physics.nu` found no viscosity it reads, in either mode (`courant.case.viscosity`): a case with
#: no top-level `nu` and no Newtonian phase's `nu` or `mu` the reader read (a non-Newtonian model,
#: OpenFOAM.org's `physicalProperties`, a sidecar captured before phases were read).
VISCOSITY_NONE = ("Viscosity was not checked against a fluid's range: no viscosity the check "
                  "reads was found in constant/transportProperties or "
                  "constant/thermophysicalProperties.")
#: By default: `bc.overconstrained` asks `p` and `U` (v0.5.0's rule), and the case has `p_rgh`, which
#: interFoam and the buoyant solvers solve; `bc.solved_pressure` (PRE-5) reads it under next.
PRESSURE_P_RGH = ("Over-constrained pressure-velocity boundaries were checked on p and U only: "
                  "this case's p_rgh, the pressure its solver solves, is read there only under "
                  "--checks next.")


def viscosity_next_only(parts) -> str:
    """By default: the viscosities the case sets that only `physics.nu.solved` (PRE-6) reads,
    each part naming one and its file."""
    return (f"Viscosity was not checked against a fluid's range for {' and '.join(parts)}, which "
            "only --checks next reads.")


NO_MONITORS = ("Convergence of the answer was not assessed: no engineering monitor "
               "(function-object output under postProcessing/) was found.")


# ---------------------------------------------------------------- VER-7d, VER-13a, VER-16b
#: VER-7d: checkMesh's maximum skewness was a zero-area face's, on an `empty` patch, and the
#: faces with an area were judged instead (`MeshQuality.skewness_with_area`). The sentence names
#: no fork or version (ARC-14, `tests/unit/test_architecture_lint.py`): checkMesh is the tool
#: whose arithmetic it describes (v2406's `primitiveMeshTools::faceSkewness`). Nor does it name
#: the patch: a patch name is the case author's, and the pseudonymised support bundle maps only
#: the ones conformance and the reasons cite (`support._names`), so `{where}` counts the `empty`
#: patches, as the moving-mesh line names none (the review of hp6/integrate).
SKEW_ZERO_AREA = ("Mesh skewness was not assessed on {faces} of zero area on {where}: checkMesh "
                  "divides a distance by its floor ROOTVSMALL (1e-150) for a face with no area, "
                  "so checkMesh's maximum, {printed}, measures no face, and the solver does not "
                  "discretise an empty patch. The largest skewness of the other faces, computed "
                  "from constant/polyMesh as checkMesh computes it, is {computed}.")
#: VER-13a: a steady case's log printed a Courant number, which no check judges there.
COURANT_STEADY = ("The Courant number the log prints (largest {co}) was not judged: the case is "
                  "steady ({why}), so its time step is a pseudo-step that enters no equation.")
#: VER-5b, under `--checks next`: `regime.reynolds`' line where physics.laminar_unstable read the
#: case's Reynolds number, which this check is not fed (VER-7c's "not implemented" gives as its
#: reason that Courant derives no length scale from the case, which is then not so).
REYNOLDS_NOT_FED = ("not implemented as a check: the Reynolds number Courant read from this case "
                    "weighs only whether a time-marching laminar run's residual history is "
                    "evidence of turbulence (physics.laminar_unstable), and does not feed it")
#: VER-16b: a velocity component zero to machine precision was left out of the residual bar.
ZERO_COMPONENT = ("{names} not held to the residual bar: in U at t = {time} {which} zero to "
                  "machine precision everywhere ({ratios} of the largest |U|) and the other "
                  "components are not, so {its} normalised residual divides round-off by "
                  "round-off.")
#: VER-16c (`residual.control.floor`, behind --checks next): a `residualControl` tolerance below
#: the residual target that a field's first solve did not reach. The field was judged against
#: the target, at that first solve and at the solve the flat bar reads (`convergence._readings`);
#: the tolerance's value decided nothing of the verdict.
TOLERANCE_UNMET = ("{names} did not reach the residualControl tolerance set below the residual "
                   "target {target} ({values}): a tolerance below the target is not held against "
                   "the run, so {verb} judged against the target.")
#: APL-8 (T-VER-TABLES criterion 2, under `solvers.by_pair`): the case writes a `residualControl`
#: and which `fvSolution` dictionary the run's solver reads its run criterion from is not known
#: for the run's (fork, version) pair (`convergence._unattributed`). No tolerance there loosened
#: or tightened a bar; a field one would judge otherwise than the flat bar is not assessed
#: (`ResidualJudgement.undetermined`), never rejected.
CONTROL_UNATTRIBUTED = ("The residualControl written in fvSolution's {dictionaries} was not "
                        "attributed: which dictionary {solver} reads as its run criterion, if "
                        "any, is not known {on}, so no tolerance written there was held against "
                        "the run, and none would judge a field otherwise than the residual target "
                        "{target}.")
CONTROL_UNATTRIBUTED_FIELDS = ("The residualControl written in fvSolution's {dictionaries} was "
                               "not attributed: which dictionary {solver} reads as its run "
                               "criterion, if any, is not known {on}, so no tolerance written "
                               "there was held against the run, and {names} {verb} not assessed: "
                               "a tolerance written there would judge {them} otherwise than the "
                               "residual target {target}.")
#: APL-9 (`residual.flow_fields`, behind --checks next): residuals the residual checks would have
#: read that are of a non-flow family the solver's own tables name (`convergence.ResidualScope`),
#: judged by no flow bar.
RESIDUAL_NOT_FLOW = ("{names} not judged by a flow residual bar: {families}, not an equation of "
                     "the flow the solver solves.")
#: The families of `courant.case.solvers.NON_FLOW_FAMILIES`, in words (a test holds the keys).
FAMILY_WORDS = {"finiteAreaFilm": "a finite-area film's", "motion": "the mesh motion's",
                "pcorr": "the flux correction's (pcorr)", "pyrolysis": "a pyrolysis region's",
                "radiation": "the radiation model's", "surfaceFilm": "a surface film's",
                "wallDistance": "the wall distance's"}


def skewness_zero_area(mesh) -> str | None:
    """VER-7d's sentence for a mesh whose zero-area faces' skewness was set aside, or None: None
    too for a reading that is not whole (`MeshQuality.zero_area_set_aside`), whose checkMesh
    maximum is then what `mesh.skewness` judges."""
    if mesh is None or not mesh.zero_area_set_aside():
        return None
    n, patches = mesh.n_zero_area_faces, len(mesh.zero_area_patches)
    where = "an empty patch" if patches == 1 else f"{patches} empty patches"
    return SKEW_ZERO_AREA.format(
        faces=f"{n} face" if n == 1 else f"{n} faces", where=where,
        printed=f"{mesh.max_skewness:.3g}", computed=f"{mesh.skewness_with_area:.3g}")


def zero_components(components, time: str) -> str:
    """VER-16b's sentence: `components` are `convergence.ZeroComponent`s, in component order."""
    names = [c.name for c in components]
    one = len(names) == 1
    return ZERO_COMPONENT.format(
        names=(f"{names[0]} was" if one else f"{', '.join(names[:-1])} and {names[-1]} were"),
        time=time, which="it is" if one else "they are",
        ratios=", ".join(f"{c.name} at most {c.ratio:.2g}" for c in components),
        its="its" if one else "their")


def _and(names) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def residuals_not_flow(apart) -> str:
    """APL-9's sentence: `apart` are (residual name, family) pairs, in name order; the names of
    one family are said together, the families in the order they first appear."""
    by_family: dict[str, list[str]] = {}
    for name, family in apart:
        by_family.setdefault(family, []).append(name)
    words = [f"{_and(names)} {'is' if len(names) == 1 else 'are'} "
             f"{FAMILY_WORDS.get(family, family)}" for family, names in by_family.items()]
    return RESIDUAL_NOT_FLOW.format(names=_and([name for name, _ in apart]),
                                    families="; ".join(words))


def tolerances_unmet(unmet) -> str:
    """VER-16c's note: `unmet` are `convergence.UnmetTolerance`s, in the fields' order. Each
    names the field's first solve at the last step and the tolerance, the strictest it may have;
    one only a keyword the reader does not evaluate may set is said so, as the residual reasons
    say it (`ResidualJudgement.bar_words`)."""
    from courant.verification.convergence import RESIDUAL_TARGET

    def value(u) -> str:
        said = f"{u.field} {u.residual:.3g} against {u.tolerance:g}"
        return said if u.certain else (said + ", which a residualControl keyword the reader "
                                       "does not evaluate may set")

    names = [u.field for u in unmet]
    return TOLERANCE_UNMET.format(names=_and(names), target=f"{RESIDUAL_TARGET:.0e}",
                                  values="; ".join(value(u) for u in unmet),
                                  verb="it was" if len(names) == 1 else "they were")


def control_unattributed(dictionaries, solver: str, pair, undetermined=()) -> str:
    """APL-8's sentence (`CONTROL_UNATTRIBUTED`): `dictionaries` are the `fvSolution`
    dictionaries not attributed (`ResidualJudgement.unattributed`), `pair` the run's (fork,
    version) pair or None, `undetermined` the fields not assessed, in name order."""
    from courant import forks
    from courant.verification.convergence import RESIDUAL_TARGET

    label = forks.pair_label(pair)
    on = f"on {label}" if label else "for a run whose OpenFOAM version was not read"
    said = {"dictionaries": _and(list(dictionaries)), "solver": solver, "on": on,
            "target": f"{RESIDUAL_TARGET:.0e}"}
    if not undetermined:
        return CONTROL_UNATTRIBUTED.format(**said)
    names = list(undetermined)
    return CONTROL_UNATTRIBUTED_FIELDS.format(
        **said, names=_and(names), verb="was" if len(names) == 1 else "were",
        them="it" if len(names) == 1 else "them")


#: TRD VER-3b, under `--checks next`: the residualControl and relaxation keywords the matcher did
#: not evaluate (`convergence.ResidualJudgement.unevaluated`), counted per field, never quoted.
KEYWORDS_NOT_EVALUATED = (
    "Case keyword {patterns} not evaluated: {fields}. A quoted keyword the reader does not "
    "evaluate (a lookaround, a backreference, or one past the matcher's bound) may be the entry "
    "OpenFOAM applies, so {which} held to the strictest tolerance or relaxation it may give.")


def keywords_not_evaluated(unevaluated) -> str:
    """VER-3b's sentence for the keywords a residual judgement could not evaluate
    (`ResidualJudgement.unevaluated`): per field, how many of each dictionary's. The keywords are
    the case's own text, and a sentence under "not assessed" reaches the support bundle, so it
    counts them and never quotes one (the review of the 0.6.0 follow-ups, 22 Oct 2026, the rule
    `deck.not_evaluated` keeps)."""
    def count(keywords, dictionary: str) -> str | None:
        n = sum(1 for k in keywords if k.startswith(dictionary + " "))
        return f"{n} {dictionary} keyword{'' if n == 1 else 's'}" if n else None

    parts = []
    for name, keywords in unevaluated:
        said = [c for c in (count(keywords, "residualControl"),
                            count(keywords, "relaxationFactors")) if c]
        parts.append(f"{name}: {' and '.join(said)}")
    total = sum(len(keywords) for _, keywords in unevaluated)
    return KEYWORDS_NOT_EVALUATED.format(
        patterns="pattern was" if total == 1 else "patterns were", fields="; ".join(parts),
        which="the field was" if len(unevaluated) == 1 else "each field was")


def fields_not_found(names) -> str:
    """The start fields a region's solver must read (`_foam_reader.REGION_FIELDS`; TRD VER-3e)
    that its `0/<region>/` does not hold (`CaseConfig.missing`, `0/plate/p`). Fields, not
    dictionaries every solver reads: no setup rule waited on them, and the solver cannot start
    from this directory without them."""
    names = list(names)
    which = f"field {names[0]} was" if len(names) == 1 else f"fields {', '.join(names)} were"
    return (f"A start {which} not found that the case's solver must read: it cannot start from "
            "this directory as it is.")


def is_field(name: str) -> bool:
    """Whether a `CaseConfig.missing` entry is a start field (`0/<region>/<field>`), not a
    dictionary or a directory (`0/<region>/`)."""
    return name.startswith("0/") and not name.endswith("/")


def not_found(names) -> str:
    """The dictionaries every OpenFOAM solver reads that the case directory does not hold
    (`CaseConfig.missing`). A solver cannot start without them, so the directory is not the case
    as it ran, or has lost them since, and the setup rules that read them had nothing to read."""
    names = list(names)
    if len(names) == 1:
        return (f"A case dictionary every OpenFOAM solver reads was not found: {names[0]}. "
                "The setup rules that need it were not run.")
    return (f"Case dictionaries every OpenFOAM solver reads were not found: {', '.join(names)}. "
            "The setup rules that need them were not run.")


def logs_passed_over(names) -> str:
    """TRD VER-24 (`log.by_content`): the other solver logs of the case, which were not judged."""
    return (f"Solver logs passed over: {', '.join(names)}. The log judged is the one that ranks "
            "first by what it holds (a solve, then the newest); the others were not read for "
            "the verdict.")


#: GATE-10 as amended 18 Dec 2026 (T-BIG-PARALLEL-READ): the line that names a log cut at the
#: limit (`log_cut`), on every verdict of a cut log whatever its rule. Courant's bound: `courant`.
LOG_CUT = ("{name} holds more than {limit} characters, the most Courant reads of one log; its "
           "first {lines} lines were read and the rest was not, so the run after them is not "
           "judged, its end is not read and it is not accepted on this log.")
#: GATE-10 as amended 19 Dec 2026 (T-LOG-LIMIT): `LOG_CUT` for a log read with
#: `--log-read-limit`, whose limit is the one it was read with, not the most Courant reads.
LOG_CUT_RAISED = ("{name} holds more than {limit} characters, the limit it was read with "
                  "(--log-read-limit); its first {lines} lines were read and the rest was not, so "
                  "the run after them is not judged, its end is not read and it is not accepted "
                  "on this log.")


def read_with_limit(limit: int) -> str:
    """GATE-10 as amended 19 Dec 2026 (T-LOG-LIMIT): the line a verdict read with
    `--log-read-limit` carries in every report (text, Markdown, HTML), from
    `ToolInfo.log_read_limit`, so it is never taken for the default's. A report's line, not a
    not-checked line, so it carries no GATE-4 cause."""
    from courant.verify.ingest import LOG_READ_LIMIT

    return (f"Read with --log-read-limit: at most {limit:,} characters of the log, where the "
            f"default reads {LOG_READ_LIMIT:,}; this is not the default's verdict.")


def log_cut(name: str, limit: int, lines: int) -> str:
    """GATE-10 as amended 18 Dec 2026 (T-BIG-PARALLEL-READ): a log longer than the most a verdict
    reads (`ingest.LOG_READ_LIMIT`), judged on its first `lines` lines (`LOG_CUT`); read with a
    raised limit (`--log-read-limit`), the limit it was read with (`LOG_CUT_RAISED`)."""
    from courant.verify.ingest import LOG_READ_LIMIT

    template = LOG_CUT_RAISED if limit > LOG_READ_LIMIT else LOG_CUT
    return template.format(name=name, limit=f"{limit:,}", lines=f"{lines:,}")


def log_section(name: str, programs, solver: str, line: int) -> str:
    """TRD VER-24 (`log.by_content`): a log written by several applications, judged on the
    solver's section alone."""
    return (f"{name} holds the output of several applications ({', '.join(programs)}); it was "
            f"judged on {solver}'s section alone, from line {line}, so the other applications' "
            "output was not read and every log offset counts from that line.")

#: Present whenever a task specification was given (PRD 2.0 P2-SPEC-2).
SPEC_SCOPE = ("Conformance covers only the values the task specification names; anything it "
              "leaves open, such as a modelling choice it does not state, was not checked.")
#: GATE-2: the last not-checked sentence of a `courant.verdict/2` given no specification.
NO_SPEC = "No specification given: conformance to the task was not assessed."

SPEC_VOID = ("Conformance to the task specification was not assessed: the specification does "
             "not match the hash it was locked at before the run.")


# ---------------------------------------------------------------- GATE-4: insufficient, closed
#: The cause tags (GATE-4): what a reader must change for the verdict to move. `run` the run's own
#: output, `spec` the task specification, `fork` the solver fork or version (RRD RM-22 counts them).
#: `courant`: what this release of Courant does not read, which `--checks next` or a later release
#: may (`VISCOSITY_NONE`, `PRESSURE_P_RGH`). One insufficient code carries it, `log_over_limit`
#: (GATE-4 as amended 18 Dec 2026, T-BIG-PARALLEL-READ's review): the part of a log past the most
#: Courant reads of one log, which only Courant's own bound left unread.
CAUSES = ("run", "spec", "fork", "courant")

#: VER-5.1's `unrecognised_log` (TRD ADP-3), the line that says why, beside `UNRECOGNISED_LOG`:
#: the banner names a fork whose log grammar Courant does not read (tier 3, on by default), or,
#: under `log.unrecognised`, the time loop's lines read are under the bar.
UNRECOGNISED_FORK = ("Not read as solver output: the log's banner names {fork}, a fork whose log "
                     "grammar Courant does not read, so no line of the log was judged.")
UNRECOGNISED_SHARE = ("Not read as solver output: of the {counted} non-blank lines the log holds "
                      "from its first time step on, {read} of {counted} were recognised, under "
                      "the bar of {bar}.")


def unrecognised_fork(fork: str) -> str:
    """VER-5.1's line for a fork whose log grammar is not read (`forks.label`, as read)."""
    return UNRECOGNISED_FORK.format(fork=fork)


def unrecognised_share(read: int, counted: int, bar: float) -> str:
    """VER-5.1's line for a share under the bar (`policy.RECOGNISED_BAR`)."""
    return UNRECOGNISED_SHARE.format(read=read, counted=counted, bar=f"{bar:.0%}")
SPEC_UNREADABLE = ("A value the task specification names could not be read from the case, so the "
                   "case cannot be confirmed to be the problem that was asked.")
UNSUPPORTED_VERSION = ("This OpenFOAM fork or version is outside the set the gate's error rates "
                       "were measured on.")
SPEC_INVALID = "The task specification is impossible in itself, so nothing can conform to it."
SPEC_EXTRACTED_MISMATCH = ("A value in an extracted specification that nobody confirmed does not "
                           "match the case; an unconfirmed specification can only make the "
                           "verdict insufficient.")
SPEC_ROLE_UNRESOLVED = ("A value the task specification names by role resolves to no location, or "
                        "to more than one, in this case.")
TIME_SCHEME_UNREADABLE = ("The time scheme could not be read, so the run cannot be judged steady "
                          "or transient.")
#: APL-7, VER-5.17 (`reading.check`, behind --checks next): the gate's own reading of the run is
#: incomplete, so a provisional accept is not given. The line that names what was not read is
#: `READING_NOT_READ`.
READING_INCOMPLETE = ("Courant's reading of this run is incomplete, so it cannot be accepted on "
                      "what was read.")
READING_NOT_READ = "Not read, so the run is not accepted: {missing}."
#: CONV-15 (`settled.*`, behind --checks next; T-SETTLED): VER-5.17's second code,
#: `answer_unsettled`. Every sample was read; the answer the run monitored did not settle by a
#: criterion switched on. The line that names each criterion and monitor is `ANSWER_NOT_SETTLED`,
#: which marks the code (`SECOND_CODE`).
ANSWER_UNSETTLED = ("The answer this run monitored is not shown settled, so the run cannot be "
                    "accepted yet.")
ANSWER_NOT_SETTLED = "Not settled, so the run is not accepted: {held}."
#: VER-5.18 (`version.unread`, behind --checks next; P-BANNER-DEPTH): the fork or the version
#: could not be read, so the run cannot be placed inside the set the error rates were measured on.
#: The not-checked line ADP-1 adds says what was read and why the rest was not.
UNREAD_VERSION = ("The OpenFOAM fork or version this run was solved on could not be read, so it "
                  "cannot be shown to be one the gate's error rates were measured on.")


#: VER-5.19 (TRD APL-3, APL-4 as amended 27 Nov 2026; D5; under `decide.applicability`): in zone
#: 2 a rule of practice found what would reject the run on a kind it was measured on. The line
#: that names each finding, its value and its bar is `PRACTICE_NOT_MEASURED`.
PRACTICE_UNMEASURED = ("No law of a sound run and none of the run's own criteria rejects it, but "
                       "a rule of practice not measured on this kind of case found something, so "
                       "the run is not accepted without a review.")
PRACTICE_NOT_MEASURED = "Not measured on this kind of case, so the run is not accepted: {found}."


def _practice_found(cap) -> str:
    """One capping finding as `practice_not_measured` names it: code[@bar], value, bar."""
    from courant.verify.schema import num

    said = [f"value {num(cap.value)}" if cap.value is not None else "",
            f"bar {num(cap.threshold)}" if cap.threshold is not None else ""]
    said = [s for s in said if s] or ["its check states no value or bar"]
    return f"{cap.code}{'@' + cap.bar if cap.bar else ''} ({cap.severity}; {', '.join(said)})"


def practice_not_measured(caps) -> str:
    """VER-5.19's line: each rule of practice that capped the verdict (`Decision.caps`)."""
    return PRACTICE_NOT_MEASURED.format(found="; ".join(_practice_found(c) for c in caps))


def practice_found_in(not_assessed) -> str | None:
    """What `practice_not_measured` named, from a verdict's not-assessed lines; None if none
    says it. The value `insufficient.practice_unmeasured` carries (GATE-4, INV-2)."""
    head, tail = PRACTICE_NOT_MEASURED.split("{found}")
    for line in not_assessed:
        if line.startswith(head) and line.endswith(tail):
            return line[len(head):len(line) - len(tail)]
    return None


# ---------------------------------------------------------------- VER-26, VER-27: inputs not read
#: VER-5.20 (TRD VER-26, `case.collated`; T-IN-REFUSE): a collated decomposition with no rank
#: directory. The line naming the directory is `COLLATED_NOT_READ`.
COLLATED_DECOMPOSITION = ("The case holds a collated decomposition (processors<N>/, written with "
                          "-fileHandler collated) and no processor<N>/ rank directory, which "
                          "Courant does not read, so the run would be judged on the case's root "
                          "alone and is not accepted.")
COLLATED_NOT_READ = ("Not read: {found}, a collated decomposition (-fileHandler collated), with no "
                     "processor<N>/ rank directory beside it, so the run's ranks were not judged.")
#: VER-5.21 (TRD VER-27, `case.unread_dict`; T-IN-REFUSE): a dictionary the verdict reads exists
#: and could not be read. The line naming each file is `DICTIONARIES_NOT_READ`; under the switch
#: it stands where 0.8.0's `case.unreadable_dict` line stood, whose reason names the Python
#: exception (no exception name reaches user text, R-IN-5).
DICTIONARY_UNREAD = ("A case dictionary the verdict reads exists and could not be read, so the "
                     "checks that read it were not run and the run is not accepted.")
DICTIONARIES_NOT_READ = ("Case dictionaries that exist and could not be read, so the checks that "
                         "read them were not run: {found}.")
#: An `OSError` the reader records by its type (`courant.case.reads.reason`) whose class is not a
#: builtin: `reads`' own (a FIFO, a socket, a device or a directory).
_NOT_OPENED = frozenset({"NotRegularFile"})


def _plain(why: str) -> str:
    """A reader's reason (`CaseConfig.unreadable`: an exception's type and its message, or its
    `strerror`) in words with no class name: "could not be opened" with the system's own words
    for an `OSError` (`Permission denied`, `a FIFO, not a regular file`), else "does not parse"
    (a parse failure, bytes that are not text, nesting past Python's recursion limit)."""
    import builtins

    name, _, detail = why.partition(":")
    name, detail = name.strip(), detail.strip()
    cls = getattr(builtins, name, None)
    if name in _NOT_OPENED or (isinstance(cls, type) and issubclass(cls, OSError)):
        return f"could not be opened: {detail}" if detail else "could not be opened"
    return "does not parse"


def _unread_found(unreadable) -> str:
    return "; ".join(f"{f} ({_plain(why)})" for f, why in sorted(unreadable.items()))


def unread_dictionaries(unreadable) -> str:
    """VER-5.21's line: each case dictionary that exists and could not be read (file -> the
    reader's reason, as `CaseConfig.unreadable` keeps it, a region named by its place), in plain
    words (`_plain`)."""
    return DICTIONARIES_NOT_READ.format(found=_unread_found(unreadable))


def collated_not_read(name: str) -> str:
    """VER-5.20's line: the collated decomposition directory (`mesh.collated_only`)."""
    return COLLATED_NOT_READ.format(found=f"{name}/")


def _found_in(template: str, not_assessed) -> str | None:
    """What the one `{found}` of `template` was filled with in a verdict's not-assessed lines;
    None if no line was filled from it."""
    head, tail = template.split("{found}")
    for line in not_assessed:
        if line.startswith(head) and line.endswith(tail):
            return line[len(head):len(line) - len(tail)]
    return None


def input_unread_in(rule: str, not_assessed) -> str | None:
    """The value `insufficient.collated_decomposition` (VER-5.20) or `dictionary_unread`
    (VER-5.21) carries, from the line its rule wrote (GATE-4); None for any other rule."""
    template = {"VER-5.20": COLLATED_NOT_READ, "VER-5.21": DICTIONARIES_NOT_READ}.get(rule)
    return _found_in(template, not_assessed) if template else None


# ---------------------------------------------------------------- VER-29: the limits the gate hits
#: TRD VER-29 (`say.limits`; the 1.0.0 release spec R-IN-8, D6): a limit the gate hits is
#: printed with the limit, never silent. The mesh bounds are cost bounds of Courant's
#: (`courant.case.mesh.POLYMESH_MAX_FACES`, `POLYMESH_MAX_BYTES`), so their cause is `courant`:
#: what this release does not read. A mesh above them is not read for its metrics. The main field
#: reader has no size bound (it reads every field file), so it has none to say; the energy-flow
#: balance says its own (`courant.verification._flow_heat.read_openings`).
MESH_OVER_FACES = ("Mesh quality metrics were not computed from constant/polyMesh: its owner file "
                   "notes {faces} faces, above the {limit} faces the mesh is read under.")
MESH_OVER_BYTES = ("Mesh quality metrics were not computed from constant/polyMesh: its files hold "
                   "more than {limit} MiB, the size the mesh is read under.")
#: A rule of practice that did not decide this run (`Decision.abstained`), with the decision's
#: reason: zone 2, a case outside the kinds it was measured on (APL-3, APL-4).
CHECK_OFF_ZONE = "{check}, a rule of practice, did not decide this run: {why}."
#: A rule of practice that found something and caps nothing, on a pair outside the measured set
#: (`Decision.advisories` where `forks.SolverVersion.measured` is False: tier 2 or 3). The measured
#: set is named in its one form (ADP-12: `the measured set is ...`), now that a log alone on such a
#: pair carries this line too (T-REL-REVIEW policy-1, 3 Dec 2026).
CHECK_OFF_PAIR = ("{check}, a rule of practice that did not decide here, found {severity} and caps "
                  "nothing on {read}: no error rate is measured on that pair (the measured set is "
                  "{measured}).")
#: TRD VER-31 (`initial_field.bound`, T-GATE-INITFIELD; `courant.verification.initial_field`):
#: the starting field of a run that adjusts its step. Off, the limit (VER-29, D6): Courant's.
INITIAL_FIELD_OFF = ("The starting field of an adaptive run was not checked against the case's "
                     "boundary speeds (initial_field.bound is behind --checks next).")
#: On, what Courant did not read (a file, an entry, a patch type, past a budget): Courant's.
INITIAL_FIELD_NOT_READ = ("The starting field of an adaptive run was not checked against the "
                          "case's boundary speeds: {why}.")
#: On, what the run's own setup shows sets the bound aside (a restart, gravity, a source or a
#: moving mesh, no speed imposed, a start time not known): the run's.
INITIAL_FIELD_SET_ASIDE = ("The starting field of an adaptive run was not checked against the "
                           "case's boundary speeds, as the run's own setup sets that bound aside: "
                           "{why}.")


def _mib(n: int) -> str:
    return f"{n // 2**20}"


def mesh_over_limit(hit) -> str:
    """VER-29's mesh line for `courant.case.mesh.MeshLimit` `hit`: the bound and what was read."""
    if hit.what == "faces":
        return MESH_OVER_FACES.format(faces=f"{hit.size:,}", limit=f"{hit.limit:,}")
    return MESH_OVER_BYTES.format(limit=_mib(hit.limit))


def _check(item) -> str:
    return item.code + (f"@{item.bar}" if item.bar else "")


def check_off_in_zone(item) -> str:
    """VER-29's line for a rule of practice that did not decide (`applicability.Item`)."""
    return CHECK_OFF_ZONE.format(check=_check(item), why=item.reason)


def check_off_on_pair(advisory, read: str) -> str:
    """VER-29's line for an advisory (`applicability.Advisory`) on `read`, an unmeasured pair."""
    from courant import forks

    return CHECK_OFF_PAIR.format(check=_check(advisory), severity=advisory.severity, read=read,
                                 measured=forks.measured_label())


def duplicate_entry_set_aside(n: int) -> str:
    """TRD VER-38 (b): the item `policy.apply_noaccept` names for the stacks a "Duplicate entry"
    warning printed (`LogParser.duplicate_entry_traces`)."""
    return (f"the stack trace{'s' if n != 1 else ''} printed after OpenFOAM's \"Duplicate entry "
            f"... in runtime table\" warning ({n}), read as no crash by a reader correction not "
            "yet measured (VER-38)")


#: APL-17 as amended 18 Dec 2026 (`fa.equations`, behind next): the area Courant number of a
#: finite-area-only solver, computed from the case (`courant.case.area_courant`) over the largest
#: step the run records (`area_courant.run_step`), and judged against the stability limit of 1
#: because the solver reads no adjustTimeStep (`courant_limit(fixed_step=True)`).
AREA_COURANT_COMPUTED = (
    "The area Courant number was computed from the case: largest {largest} over {steps} steps "
    "of {step} ({step_source}, the largest step the run records), CourantNo.H's number on "
    "{faces} area faces with the edge flux the solver builds from {source}; cfl.max judged it "
    "against the stability limit of 1, because the solver reads no adjustTimeStep (the series "
    "is computed, so it is not read as an initial field or a climb).")
#: The same, where the number could not be computed: the reading check owes the time step.
AREA_TIME_STEP_NOT_JUDGED = (
    "The finite-area time step was not judged: the area Courant number could not be computed "
    "from the case ({why}).")


def area_courant_computed(*, largest: float, steps: int, step: float | None, step_source: str,
                          faces: int, source: str) -> str:
    """APL-17's line where the area Courant number was computed (`AREA_COURANT_COMPUTED`)."""
    return AREA_COURANT_COMPUTED.format(largest=f"{largest:g}", steps=steps,
                                        step=repr(float(step)) if step is not None else "no step",
                                        step_source=step_source, faces=faces, source=source)


def area_time_step_not_judged(why: str) -> str:
    """APL-17's line where it was not (`AREA_TIME_STEP_NOT_JUDGED`)."""
    return AREA_TIME_STEP_NOT_JUDGED.format(why=why)


def reading_not_read(missing) -> str:
    """APL-7's line: what the reading check did not find (`reading.Reading.missing`)."""
    return READING_NOT_READ.format(missing="; ".join(missing))


def answer_not_settled(held) -> str:
    """CONV-15's line: each criterion that found the answer not settled
    (`courant.converge.settled.held`)."""
    return ANSWER_NOT_SETTLED.format(held="; ".join(held))


def answer_unsettled_in(not_assessed) -> str | None:
    """What `answer_not_settled` named, from a verdict's not-checked lines; None if none says it.
    The value `insufficient.answer_unsettled` carries (GATE-4)."""
    return _filled_in(ANSWER_NOT_SETTLED, not_assessed)


def _filled_in(template: str, not_assessed) -> str | None:
    """The value of a one-field template's first line among `not_assessed`, or None."""
    head, tail = _FIELD.split(template)
    for line in not_assessed:
        if line.startswith(head) and line.endswith(tail) and len(line) > len(head) + len(tail):
            return line[len(head):len(line) - len(tail)]
    return None


def reading_missing_in(not_assessed) -> str | None:
    """What `reading_not_read` named, from a verdict's not-assessed lines; None if none says
    it. The value `insufficient.reading_incomplete` carries (GATE-4)."""
    head, tail = READING_NOT_READ.split("{missing}")
    for line in not_assessed:
        if line.startswith(head) and line.endswith(tail):
            return line[len(head):len(line) - len(tail)]
    return None


#: SPEC-7, VER-5.12, VER-15 step 6: the specification was extracted by a model and nobody
#: confirmed it. A not-checked sentence on every verdict judged against one, accept included.
SPEC_EXTRACTED = ("Conformance was checked against an unconfirmed extracted specification and is "
                  "not binding.")


# ---------------------------------------------------------------- ADP-1: the fork and version
#: ADP-1's not-checked lines, templates of cause `fork` (GATE-4). `courant.forks.not_checked`
#: fills them with the OpenFOAM it read and the set the error rates were measured on
#: (`courant.forks.rated()`, through `_against_the_set`: the measured set without an admitted
#: candidate, ADP-13), so none names a fork or a version here (ARC-14). Default-on: reporting,
#: no verdict change.
#: A version outside the measured set, read from the log's banner or a file the run wrote.
VERSION_UNMEASURED = ("The gate's error rates were measured on {measured} only; {where} names "
                      "{label}, which they do not cover.")
#: Nothing the run wrote names the fork, the version, or either.
VERSION_UNREAD = ("The OpenFOAM {what} not read: {why}; the gate's error rates were measured on "
                  "{measured} only.")
#: Only an input names one: `system/controlDict`'s header, never taken for the run's version.
#: `{no_banner}` here and in `VERSION_FROM_RUN_FILE` is "the solver log has no banner", or, for a
#: log longer than `courant.forks.BANNER_SCAN`, how far into it the banner was looked for.
VERSION_GIVEN_ONLY = ("The OpenFOAM fork and version the run was solved on were not read: "
                      "{no_banner}, and no file the run wrote names one; {source}, "
                      "an input that may have been copied from another version's tutorial, "
                      "names {label}. The gate's error rates were measured on {measured} only.")
#: A measured version, read from the header of a file the run wrote: the log has no banner.
VERSION_FROM_RUN_FILE = ("The OpenFOAM fork and version ({label}) were read from {source}, a file "
                         "the run wrote: {no_banner}.")
#: Under `verdict.tier` (D3, T-VER-TIER): a tier 3 pair, said to be not supported in place of
#: `VERSION_UNMEASURED` ("`insufficient`, saying so").
VERSION_NOT_SUPPORTED = ("This release does not support {label}, which {where} names (tier 3): "
                         "a run of it is never accepted, and the gate's error rates were measured "
                         "on {measured} only.")
#: The four lines above that name the measured set, each in its own form for an empty set (a
#: refused supported-versions table, `courant.forks.REFUSED`, or one that names no pair tier 1):
#: no pair is measured, so none is "measured on ... only". `{none}` says why
#: (`MEASURED_NONE`, keyed `refused` or `listed`: fragments, not sentences, so held in one table,
#: as `VERSION_CITED`); `courant.forks.not_checked` picks the form.
MEASURED_NONE: dict[str, str] = {
    "refused": "this installation's supported-versions table could not be read",
    "listed": "this installation's supported-versions table names no pair as measured",
}
VERSION_UNMEASURED_NONE = ("No error rate of the gate is measured on any pair ({none}); {where} "
                           "names {label}, which none covers.")
VERSION_UNREAD_NONE = ("The OpenFOAM {what} not read: {why}; no error rate of the gate is "
                       "measured on any pair ({none}).")
VERSION_GIVEN_ONLY_NONE = ("The OpenFOAM fork and version the run was solved on were not read: "
                           "{no_banner}, and no file the run wrote names one; {source}, "
                           "an input that may have been copied from another version's tutorial, "
                           "names {label}. No error rate of the gate is measured on any pair "
                           "({none}).")
VERSION_NOT_SUPPORTED_NONE = ("This release does not support {label}, which {where} names "
                              "(tier 3): a run of it is never accepted, and no error rate of the "
                              "gate is measured on any pair ({none}).")
VERSION_NONE_MEASURED: dict[str, str] = {
    VERSION_UNMEASURED: VERSION_UNMEASURED_NONE, VERSION_UNREAD: VERSION_UNREAD_NONE,
    VERSION_GIVEN_ONLY: VERSION_GIVEN_ONLY_NONE, VERSION_NOT_SUPPORTED: VERSION_NOT_SUPPORTED_NONE,
}
#: Under `verdict.tier` (ADP-1 as amended, T-VER-TIER): a log cut to its solver section
#: (`log.by_content`) whose banners name more than one pair reads the solver section's banner, and
#: the verdict names them all and the one that decided (`courant.forks.sections_line`).
VERSION_SECTIONS = ("The solver log holds {n} banners, naming {labels}; the fork and version are "
                    "read from the banner of the solver section judged, {program}'s at line "
                    "{line}: {label}.")


# ---------------------------------------------------------------- ADP-12: the version cited
#: TRD ADP-12 (T-VER-TEXT, behind `text.version_read`): the words a citation of a version's
#: sources is said in on a run of a version other than v2406, which keeps v2406's own words
#: (`courant.forks.v2406_words`), byte for byte. `{version}` is the version whose table the fact
#: came from (`forks.cited`, filled with `forks.label`), `{run}` the run's own (`forks.run_label`)
#: and `{not_read}` `table_not_read`. No template names a fork or a version (ARC-14). Fragments of
#: a reason's value or a note, not not-checked sentences, so held in one table, as `FAMILY_WORDS`.
VERSION_CITED: dict[str, str] = {
    # No table of the run's version was read for the fact (`forks.cited(None)`).
    "table_not_read": "this version's table was not read",
    # A run whose fork or version was not read (`forks.run_label(None)`).
    "run_unread": "a run whose OpenFOAM version was not read",
    # A fact read in a version's sources other than the run's (what wallHeatFlux writes).
    "elsewhere": "as read in another version's sources: {not_read}",
    # The reading check's item (a) (`courant.verify.reading`): the solver is not in `{version}`'s
    # table, a table that was read; or no table of the run's own version was read.
    "reading_unlisted": ("the solver: {solver} is not one of {version}'s solvers whose equations "
                         "Courant reads"),
    "reading_table_unread": "the solver: {solver}'s equations are not read on {run}: {not_read}",
    # `spec.baseline`'s unwritten value (`courant.spec.baseline`): at `{version}`'s default, read
    # from its sources; a default not among those read; or no table of the run's version read.
    "baseline_default": "not written: {version}'s default {shown} ({source})",
    "baseline_unlisted": ("'{key}' not written, and the default {app} reads it with is not one the "
                          "reader has read from {version}'s sources"),
    "baseline_table_unread": ("'{key}' not written, and the default {app} reads it with was not "
                              "read on {run}: {not_read}"),
    # The default was read from `{version}`'s sources (`{source}`) and that version's solver
    # table, which says whether `{app}` reads it, was not (Foundation 12's today).
    "baseline_solvers_unread": ("'{key}' not written, and whether {app} reads it with {version}'s "
                                "default ({source}) is not known: {not_read}"),
}


#: TRD VER-5a (an internal evaluation on rebuilt runs, 22 Oct 2026): a run on a moving mesh, or one joined
#: by a non-conformal interface (`courant.case.motion`). The flux and the torque that cross a
#: sliding interface are not summed, so whether its interpolation conserved them is not judged;
#: neither is the boundary flux of a mesh whose motion changes the domain (VER-18 skips it under
#: `--checks next`). Reporting, on by default: it moves no verdict. Fixed words: no patch name,
#: no type the case wrote; `{by}` is the keyword `constant/dynamicMeshDict` moves the mesh with.
SLIDING_INTERFACE = ("The balance across a sliding interface (flux and torque) is not assessed: "
                     "the mesh moves (constant/dynamicMeshDict, {by}) and a non-conformal (AMI) "
                     "interface joins it.")
NONCONFORMAL_INTERFACE = ("The balance across a non-conformal (AMI) interface (flux and torque) "
                          "is not assessed: a boundary condition of the case is that "
                          "interface's.")
MOVING_MESH = ("The flux balance of a moving mesh is not assessed: constant/dynamicMeshDict "
               "moves or changes the mesh ({by}).")
MESH_MOTION_UNREAD = ("The balance across a moving or sliding mesh (flux and torque) is not "
                      "assessed: constant/dynamicMeshDict could not be read, so whether the mesh "
                      "moves is unknown.")


#: The keywords `courant.case.motion.read_mesh_motion` says a mesh moves by: the only words `{by}`
#: is filled with.
_MOTION_KEYWORDS = frozenset({"dynamicFvMesh", "mover", "topoChanger", "refiner"})


def moving_mesh(config) -> str | None:
    """The not-assessed line for a run on a moving mesh, or one a non-conformal interface joins
    (TRD VER-5a); None for neither. `config` is the case's `CaseConfig`: `mesh_motion` and
    `interface_patches()`."""
    if config is None:
        return None
    motion = getattr(config, "mesh_motion", None)
    joined = bool(config.interface_patches())
    if motion is not None and motion not in _MOTION_KEYWORDS:    # "unreadable", or a word no
        return MESH_MOTION_UNREAD                                # reader writes: never quoted
    if motion is not None:
        return (SLIDING_INTERFACE if joined else MOVING_MESH).format(by=motion)
    return NONCONFORMAL_INTERFACE if joined else None


@dataclass(frozen=True)
class Insufficient:
    """One entry of the closed vocabulary: a code, its one VER-5.x rule, one sentence, its cause,
    and what a reason with that code says it read and how."""

    name: str
    rule: str
    sentence: str
    cause: str
    input: str
    method: str

    @property
    def code(self) -> str:
        return f"insufficient.{self.name}"


#: GATE-4 / VER-15: every `insufficient` verdict carries exactly one of these, and no other code
#: reaches one. Adding a code is a visible change to the product's surface (a test pins the set).
INSUFFICIENT: dict[str, Insufficient] = {e.name: e for e in (
    Insufficient("no_output", "VER-5.1", NO_OUTPUT, "run",
                 "solver log", "log parser: solver output markers"),
    Insufficient("unrecognised_log", "VER-5.1", UNRECOGNISED_LOG, "fork",
                 "solver log", "banner reader: the fork named against the log grammars the "
                 "parser reads; under --checks next, the log parser's share of the log "
                 "recognised"),
    Insufficient("no_residuals", "VER-5.5", NO_RESIDUALS, "run",
                 "solver log", "log parser: numbered steps with initial residuals"),
    Insufficient("no_time_markers", "VER-5.15", NO_TIME_MARKERS, "run",
                 "solver log", "log parser: a 'Time =' line for each residual step"),
    Insufficient("truncated_log", "VER-5.16", TRUNCATED_LOG, "run",
                 "solver log", "log parser: the solver's End line, fatal-error and signal "
                 "signatures; no exit code was given"),
    Insufficient("spec_hash_mismatch", "VER-5.8", SPEC_VOID, "spec",
                 "task specification", "SHA-256 of the specification file against the locked hash"),
    Insufficient("spec_value_unreadable", "VER-5.9", SPEC_UNREADABLE, "spec",
                 "case dictionaries the task specification names", "deck reader (courant.spec)"),
    Insufficient("unsupported_version", "VER-5.10", UNSUPPORTED_VERSION, "fork",
                 "solver log banner, or the header of a file the run wrote",
                 "banner reader against the measured set (ADP-1)"),
    Insufficient("spec_invalid", "VER-5.11", SPEC_INVALID, "spec",
                 "task specification", "specification self-consistency (SPEC-9)"),
    Insufficient("spec_extracted_mismatch", "VER-5.12", SPEC_EXTRACTED_MISMATCH, "spec",
                 "task specification (extracted, unconfirmed)",
                 "deck-versus-spec conformance (SPEC-7)"),
    Insufficient("spec_role_unresolved", "VER-5.13", SPEC_ROLE_UNRESOLVED, "fork",
                 "task specification (role)", "role resolver for the case's fork (SPEC-11)"),
    Insufficient("time_scheme_unreadable", "VER-5.14", TIME_SCHEME_UNREADABLE, "fork",
                 "system/fvSchemes", "ddtSchemes reader (ADP-4)"),
    Insufficient("reading_incomplete", "VER-5.17", READING_INCOMPLETE, "fork",
                 "solver log, the solver tables and system/fvSolution",
                 "reading check: the solver, its pressure, velocity and energy residuals, the "
                 "time loop and its end, the Courant number (APL-7)"),
    Insufficient("unread_version", "VER-5.18", UNREAD_VERSION, "fork",
                 "solver log banner, or the header of a file the run wrote",
                 "banner reader: no fork and version read (ADP-1)"),
    Insufficient("practice_unmeasured", "VER-5.19", PRACTICE_UNMEASURED, "fork",
                 "the case's fingerprint and the measured envelope (courant/data/envelope.json)",
                 "applicability: a rule of practice outside its measured kinds, its finding "
                 "named with its value and its bar (APL-3, APL-4)"),
    Insufficient("collated_decomposition", "VER-5.20", COLLATED_DECOMPOSITION, "run",
                 "the case directory's listing",
                 "a collated decomposition (processors<N>/) with no processor<N>/ rank "
                 "directory beside it (VER-26)"),
    Insufficient("dictionary_unread", "VER-5.21", DICTIONARY_UNREAD, "run",
                 "the case dictionaries the verdict reads (system/, constant/, 0/)",
                 "case reader: each dictionary that exists, opened and parsed; one that could "
                 "not be is named (VER-27)"),
    # CONV-15 (T-SETTLED, behind --checks next): VER-5.17's second code (`SECOND_CODE`).
    Insufficient("answer_unsettled", "VER-5.17", ANSWER_UNSETTLED, "run",
                 "the monitored quantities' series in postProcessing/ the convergence block read",
                 "settling criteria, each its own switch: MSER-5, the trailing window's change, "
                 "the autocorrelation tests, an Eca-Hoekstra iterative-error estimate against "
                 "the monitor's own tolerance (CONV-15)"),
    # GATE-10 (T-BIG-PARALLEL-READ): VER-5.16's second code (`SECOND_CODE`), a log longer than
    # the most Courant reads of one log, whose end was not read.
    Insufficient("log_over_limit", "VER-5.16", LOG_OVER_LIMIT, "courant",
                 "solver log", "log reader: the log's length against the most Courant reads of "
                 "one log (ingest.LOG_READ_LIMIT); read to the last whole line within it, and "
                 "an End, or an exit code of 0, in what was read not taken for the run's end"),
)}

#: The rule that decided, to the code its reason carries. VER-5.1 gives `no_output`, and its
#: second code (`SECOND_CODE`), `unrecognised_log`, where the verdict's first not-checked line is
#: `UNRECOGNISED_LOG` (TRD ADP-3: a fork whose log grammar is not read, or a share under the bar).
BY_RULE: dict[str, Insufficient] = {
    "VER-5.1": INSUFFICIENT["no_output"], "VER-5.5": INSUFFICIENT["no_residuals"],
    "VER-5.15": INSUFFICIENT["no_time_markers"], "VER-5.16": INSUFFICIENT["truncated_log"],
    "VER-5.8": INSUFFICIENT["spec_hash_mismatch"],
    "VER-5.9": INSUFFICIENT["spec_value_unreadable"],
    "VER-5.10": INSUFFICIENT["unsupported_version"], "VER-5.11": INSUFFICIENT["spec_invalid"],
    "VER-5.12": INSUFFICIENT["spec_extracted_mismatch"],
    "VER-5.13": INSUFFICIENT["spec_role_unresolved"],
    "VER-5.14": INSUFFICIENT["time_scheme_unreadable"],
    "VER-5.17": INSUFFICIENT["reading_incomplete"],
    "VER-5.18": INSUFFICIENT["unread_version"],
    "VER-5.19": INSUFFICIENT["practice_unmeasured"],
    "VER-5.20": INSUFFICIENT["collated_decomposition"],
    "VER-5.21": INSUFFICIENT["dictionary_unread"],
}

#: A rule's second code, and the not-checked line that marks it in the verdict's own bytes (so a
#: version 1 document maps to it again, `verdict2.to_v2`): VER-5.1's `unrecognised_log` (ADP-3).
SECOND_CODE: dict[str, tuple[Insufficient, str]] = {
    "VER-5.1": (INSUFFICIENT["unrecognised_log"], UNRECOGNISED_LOG),
    # CONV-15 (behind --checks next): a line filled from the template marks it.
    "VER-5.17": (INSUFFICIENT["answer_unsettled"], ANSWER_NOT_SETTLED),
    # GATE-10 (T-BIG-PARALLEL-READ): a log cut at the limit, its first not-checked line.
    "VER-5.16": (INSUFFICIENT["log_over_limit"], LOG_OVER_LIMIT),
}

#: The next actions 0.8.0's verdict writes for an insufficient code's rule
#: (`courant.verify.pipeline._next_action`) that are also that code's GATE-16 sentence in the
#: registry (`codes.REGISTRY`, which reads this table), keyed by the code's name: one text in one place, read by
#: both, so the default and `say.actions` never say different words for one rule. VER-5.16's
#: default names the log first ("log.<solver> stops before the solver's End."). VER-5.1's is
#: picked by its code (`insufficient_for`): a log given and not read as solver output
#: (`unrecognised_log`, TRD ADP-3) is not told to point Courant at a solver log.
NEXT_ACTION: dict[str, str] = {
    "no_output": ("Point Courant at the solver log (log.<solver>) of a completed or running "
                  "case."),
    "unrecognised_log": ("Courant does not read this log as the output of a solver whose log it "
                         "reads (see 'Not checked'): if it is not the solver's own log, verify "
                         "that log, as the solver wrote it; if it is, review the result by hand, "
                         "as no verdict is read from it."),
    "truncated_log": ("If the run is still going, verify it once it has finished; if it has "
                      "finished, verify its whole log."),
    "log_over_limit": ("Courant read only the head of this log (see 'Not checked'), so the "
                       "run's end was not judged: verify the one run again with courant verify "
                       "--log-read-limit above the log's size and a --timeout to match (the "
                       "reading takes minutes per GiB), on a machine with the memory for it "
                       "(the verdict then states the limit it was read with; courant gate and "
                       "--batch read with the default only), or check the end of the log by "
                       "hand, or re-run the case writing less to its log."),
    "unread_version": ("Courant could not read which OpenFOAM fork and version solved this run "
                       "(see 'Not checked'): verify the solver log with the banner the solver "
                       "printed at its start, or review the result by hand."),
    "practice_unmeasured": ("A rule of practice not measured on this kind of case found "
                            "something (see 'Not checked'): review each finding named against "
                            "this case before using the result."),
    "collated_decomposition": ("Reconstruct the case (reconstructPar), or decompose it with one "
                               "processor<N>/ directory per rank, then re-verify."),
    "answer_unsettled": ("The answer this run monitored had not settled (see 'Not checked'): run "
                         "the case further, or tighten its residualControl, until each quantity "
                         "named stops moving within its tolerance, then re-verify."),
    "dictionary_unread": ("Correct each dictionary 'Not checked' names until it can be opened "
                          "and parses, then re-verify."),
}

#: Every not-checked sentence of a fixed text, and every template one is filled from, with its
#: cause tag (GATE-4). A template (`ENDED_SHORT`) is keyed as written, `{placeholders}` and all,
#: which no sentence a verdict carries equals: `cause_of` reads a sentence's tag, templates too.
NOT_CHECKED_CAUSE: dict[str, str] = {
    NO_OUTPUT: "run", NO_RESIDUALS: "run", NO_TIME_MARKERS: "run", TRUNCATED_LOG: "run",
    NO_CONFIG: "run", NO_MESH: "run", NO_FIELDS: "run",
    ENDED_SHORT: "spec",
    # VER-39 (`say.why`): what the run wrote, set or ran, named beside its rule's sentence.
    TRUNCATED_AT: "run", TRUNCATED_AT_NO_CLOCK: "run", SOLVER_PERFORMANCE_OFF: "run",
    CLOUD_ONLY: "run", NO_APPLICATION_OUTPUT: "run", END_UNMET: "run",
    STOPPED: "run",
    VISCOSITY_NONE: "courant", PRESSURE_P_RGH: "courant",
    MESH_PARTIAL: "run",
    DISCRETISATION: "run", NO_MONITORS: "run",
    VALIDATION: "spec", NO_SPEC: "spec", SPEC_SCOPE: "spec", SPEC_VOID: "spec",
    UNRECOGNISED_LOG: "fork", UNSUPPORTED_VERSION: "fork", TIME_SCHEME_UNREADABLE: "fork",
    UNRECOGNISED_FORK: "fork", UNRECOGNISED_SHARE: "fork",
    READING_INCOMPLETE: "fork", READING_NOT_READ: "fork", UNREAD_VERSION: "fork",
    # CONV-15: the run's own answer had not settled; every sample was read.
    ANSWER_UNSETTLED: "run", ANSWER_NOT_SETTLED: "run",
    PRACTICE_UNMEASURED: "fork", PRACTICE_NOT_MEASURED: "fork",
    # VER-5.20, VER-5.21: what the run's case holds and Courant did not read.
    COLLATED_DECOMPOSITION: "run", COLLATED_NOT_READ: "run",
    DICTIONARY_UNREAD: "run", DICTIONARIES_NOT_READ: "run",
    # VER-29: Courant's cost bounds; a rule of practice off on this kind of case or this pair.
    MESH_OVER_FACES: "courant", MESH_OVER_BYTES: "courant",
    # GATE-10 (T-BIG-PARALLEL-READ): a log longer than the most Courant reads of one log.
    LOG_OVER_LIMIT: "courant", LOG_CUT: "courant", LOG_CUT_RAISED: "courant",
    # APL-17 (`fa.equations`): the area Courant number Courant computed from the case, or could
    # not compute (its reading's reach, as READING_NOT_READ).
    AREA_COURANT_COMPUTED: "courant", AREA_TIME_STEP_NOT_JUDGED: "fork",
    CHECK_OFF_ZONE: "fork", CHECK_OFF_PAIR: "fork",
    # VER-31: the starting-field bound off, or not read (Courant's); set aside by the run's setup.
    INITIAL_FIELD_OFF: "courant", INITIAL_FIELD_NOT_READ: "courant",
    INITIAL_FIELD_SET_ASIDE: "run",
    SPEC_UNREADABLE: "spec", SPEC_INVALID: "spec", SPEC_EXTRACTED_MISMATCH: "spec",
    SPEC_ROLE_UNRESOLVED: "fork", SPEC_EXTRACTED: "spec",
    VERSION_UNMEASURED: "fork", VERSION_UNREAD: "fork", VERSION_GIVEN_ONLY: "fork",
    VERSION_FROM_RUN_FILE: "fork", VERSION_NOT_SUPPORTED: "fork", VERSION_SECTIONS: "fork",
    VERSION_UNMEASURED_NONE: "fork", VERSION_UNREAD_NONE: "fork", VERSION_GIVEN_ONLY_NONE: "fork",
    VERSION_NOT_SUPPORTED_NONE: "fork",
    # A multi-region log is the run's own output; only the prefix the default does not read is a
    # limitation of the fork's reading (RRD RM-22 counts `fork`).
    MULTI_REGION_MERGED: "run", MULTI_REGION_KEYED: "run", MULTI_REGION_KEYED_COURANT: "run",
    MULTI_REGION_KEYED_READ: "run", MULTI_REGION_KEYED_COURANT_READ: "run",
    MULTI_REGION_KEYED_PART: "run", MULTI_REGION_KEYED_COURANT_PART: "run",
    MULTI_REGION_KEYED_THERMO_READ: "run", MULTI_REGION_KEYED_COURANT_THERMO_READ: "run",
    MULTI_REGION_KEYED_THERMO_PART: "run", MULTI_REGION_KEYED_COURANT_THERMO_PART: "run",
    MESH_REGIONS_PARTIAL: "run",
    MULTI_REGION_COUPLED: "run", MULTI_REGION_PREFIX_UNREAD: "fork",
    MULTI_REGION_COUPLED_JUDGED: "run", MULTI_REGION_COUPLED_REST: "run",
    # What the gate does not sum, on a mesh that moves or a non-conformal interface: Courant's.
    SLIDING_INTERFACE: "courant", NONCONFORMAL_INTERFACE: "courant", MOVING_MESH: "courant",
    MESH_MOTION_UNREAD: "courant",
    # VER-5b (under next): a reading of Courant's that no check is fed, as VER-7c's lines.
    REYNOLDS_NOT_FED: "courant",
    # What the run's own mesh, regime and fields show, each set aside on that evidence.
    SKEW_ZERO_AREA: "run", COURANT_STEADY: "run", ZERO_COMPONENT: "run",
    RESIDUAL_NOT_FLOW: "run",
    # The run's own stopping rule, which its residuals did not meet: the run's, not Courant's.
    TOLERANCE_UNMET: "run",
    # A keyword the reader's matcher does not evaluate (VER-3b, T-VER3B-ONE): Courant's.
    KEYWORDS_NOT_EVALUATED: "courant",
    # A residualControl no table of the run's pair attributes (APL-8): the fork's reading.
    CONTROL_UNATTRIBUTED: "fork", CONTROL_UNATTRIBUTED_FIELDS: "fork",
    # A law the case's own conditions set aside under the default (a supersonic inlet's p and U).
    FINDING_HELD: "run",
}

_FIELD = re.compile(r"\{\w+\}")
#: Each template, and the pattern a sentence filled from it matches.
_TEMPLATES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (t, re.compile(".+?".join(re.escape(part) for part in _FIELD.split(t)), re.DOTALL))
    for t in NOT_CHECKED_CAUSE if _FIELD.search(t))


def cause_of(sentence: str) -> str | None:
    """GATE-4: the cause tag of a not-checked sentence, a fixed one or one filled from a template
    here; None for a sentence this module did not write (a check's own detail)."""
    if sentence in NOT_CHECKED_CAUSE:
        return NOT_CHECKED_CAUSE[sentence]
    for template, pattern in _TEMPLATES:
        if pattern.fullmatch(sentence):
            return NOT_CHECKED_CAUSE[template]
    return None


#: The same lookup under the name the conformance tests use (one implementation: `cause_of`).
not_checked_cause = cause_of


def insufficient_for(rule: str, not_assessed=()) -> Insufficient:
    """The closed vocabulary's entry for the rule that made a verdict insufficient: the rule's
    second code (`SECOND_CODE`) where the verdict's not-checked lines (`not_assessed`) hold its
    marking line, else the rule's code. A rule outside the table is a bug, never a new code."""
    second = SECOND_CODE.get(rule)
    if second is not None and (second[1] in not_assessed if not _FIELD.search(second[1])
                               else _filled_in(second[1], not_assessed) is not None):
        return second[0]
    try:
        return BY_RULE[rule]
    except KeyError:
        raise ValueError(f"rule {rule!r} is not in GATE-4's closed list of insufficient rules") from None
