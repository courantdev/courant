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
NO_RESIDUALS = "The log contains no residual history."
NO_TIME_MARKERS = ("The log's residuals carry no time step: no 'Time =' line was found, so which "
                   "step the run reached, and that it ended, cannot be shown.")
#: VER-5.16: no exit code was given, the log does not end in the solver's `End`, and it shows no
#: fatal signature (`courant.watcher.exitcode`). A run still writing, a window of a longer log,
#: or a run stopped from outside: none of them is evidence that the solver failed.
TRUNCATED_LOG = ("The log stops before the solver's End and shows no fatal error or crash "
                 "signal, so whether the run finished, failed or is still running cannot be told.")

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

#: Order in which fixed sentences appear, before per-check sentences.
ORDER = (NO_OUTPUT, TRUNCATED_LOG, NO_RESIDUALS, NO_TIME_MARKERS, NO_CONFIG, NO_MESH, MESH_PARTIAL,
         NO_FIELDS, DISCRETISATION, VALIDATION)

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
#: `courant`, on a not-checked sentence only: what this release of Courant does not read, which
#: `--checks next` or a later release may (`VISCOSITY_NONE`, `PRESSURE_P_RGH`); no insufficient
#: code carries it.
CAUSES = ("run", "spec", "fork", "courant")

UNRECOGNISED_LOG = "Too little of the log was recognised as solver output to judge the run."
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
#: VER-5.18 (`version.unread`, behind --checks next; P-BANNER-DEPTH): the fork or the version
#: could not be read, so the run cannot be placed inside the set the error rates were measured on.
#: The not-checked line ADP-1 adds says what was read and why the rest was not.
UNREAD_VERSION = ("The OpenFOAM fork or version this run was solved on could not be read, so it "
                  "cannot be shown to be one the gate's error rates were measured on.")


def reading_not_read(missing) -> str:
    """APL-7's line: what the reading check did not find (`reading.Reading.missing`)."""
    return READING_NOT_READ.format(missing="; ".join(missing))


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
#: fills them with the OpenFOAM it read and the measured set (`courant.forks.MEASURED`), so
#: none names a fork or a version here (ARC-14). Default-on: reporting, no verdict change.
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
                 "solver log", "log parser: share of the log recognised"),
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
)}

#: The rule that decided, to the code its reason carries. VER-5.1 gives `no_output` until ADP-3's
#: recognised-fraction bar exists; `unrecognised_log` is then the same rule's second code.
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
}

#: Every not-checked sentence of a fixed text, and every template one is filled from, with its
#: cause tag (GATE-4). A template (`ENDED_SHORT`) is keyed as written, `{placeholders}` and all,
#: which no sentence a verdict carries equals: `cause_of` reads a sentence's tag, templates too.
NOT_CHECKED_CAUSE: dict[str, str] = {
    NO_OUTPUT: "run", NO_RESIDUALS: "run", NO_TIME_MARKERS: "run", TRUNCATED_LOG: "run",
    NO_CONFIG: "run", NO_MESH: "run", NO_FIELDS: "run",
    ENDED_SHORT: "spec",
    VISCOSITY_NONE: "courant", PRESSURE_P_RGH: "courant",
    MESH_PARTIAL: "run",
    DISCRETISATION: "run", NO_MONITORS: "run",
    VALIDATION: "spec", NO_SPEC: "spec", SPEC_SCOPE: "spec", SPEC_VOID: "spec",
    UNRECOGNISED_LOG: "fork", UNSUPPORTED_VERSION: "fork", TIME_SCHEME_UNREADABLE: "fork",
    READING_INCOMPLETE: "fork", READING_NOT_READ: "fork", UNREAD_VERSION: "fork",
    SPEC_UNREADABLE: "spec", SPEC_INVALID: "spec", SPEC_EXTRACTED_MISMATCH: "spec",
    SPEC_ROLE_UNRESOLVED: "fork", SPEC_EXTRACTED: "spec",
    VERSION_UNMEASURED: "fork", VERSION_UNREAD: "fork", VERSION_GIVEN_ONLY: "fork",
    VERSION_FROM_RUN_FILE: "fork",
    # A multi-region log is the run's own output; only the prefix the default does not read is a
    # limitation of the fork's reading (RRD RM-22 counts `fork`).
    MULTI_REGION_MERGED: "run", MULTI_REGION_KEYED: "run", MULTI_REGION_KEYED_COURANT: "run",
    MULTI_REGION_KEYED_READ: "run", MULTI_REGION_KEYED_COURANT_READ: "run",
    MULTI_REGION_KEYED_PART: "run", MULTI_REGION_KEYED_COURANT_PART: "run",
    MULTI_REGION_KEYED_THERMO_READ: "run", MULTI_REGION_KEYED_COURANT_THERMO_READ: "run",
    MULTI_REGION_KEYED_THERMO_PART: "run", MULTI_REGION_KEYED_COURANT_THERMO_PART: "run",
    MESH_REGIONS_PARTIAL: "run",
    MULTI_REGION_COUPLED: "run", MULTI_REGION_PREFIX_UNREAD: "fork",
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


def insufficient_for(rule: str) -> Insufficient:
    """The closed vocabulary's entry for the rule that made a verdict insufficient. A rule
    outside the table is a bug, never a new code."""
    try:
        return BY_RULE[rule]
    except KeyError:
        raise ValueError(f"rule {rule!r} is not in GATE-4's closed list of insufficient rules") from None
