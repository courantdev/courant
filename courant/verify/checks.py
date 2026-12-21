"""Checks behind `--checks next` (TRD GATE-13).

A new check ships here first: it is left out of every verdict unless the run is verified with
`--checks next`, and a verdict that ran it says so (`tool.checks: "next"`). After one minor
release it is promoted: its name leaves `NEXT` and it is on by default, and the release's
changelog counts the verdicts it turned on the corpus (`scripts/release.py`, GATE-13).

`NEXT` maps a name to the minor release it ships in behind the flag. A name is either a finding
id (`courant.diagnosis.checkers`), which `only_enabled` keeps out of a default verdict, or a
behaviour of a check that raises no finding of its own: the code path that has it asks
`enabled(name, mode)`, here, and nowhere decides it again. Under the default mode every name in
`NEXT` gives the released version's behaviour, byte for byte on the committed runs
(`tests/unit/test_checks_next.py`).

`PROMOTED` names what has left `NEXT`: at 0.7.0 every name 0.6.0 shipped behind the flag
(GATE-13) but `cfl.steady` (VER-13a), held for a measurement, so 0.7.0's default gives the
documents 0.6.0 gave under `--checks next` on the committed runs (`tests/unit/test_checks_next.py`,
against `187d6ae`'s documents). VER-18's flux balance from `phi` is promoted with them on RM-37's
result (the pre-registered measurement of 3 Nov 2026); `PROMOTE_MASS_FLUX_PHI`, one line, decides.

At 0.8.0, 29 of the 31 names RRD RM-40 measured under `--checks next` are promoted (S, 25 Nov
2026, on its result). `decide.applicability` stays opt-in (S's decision of the same day), and
`verdict.coverage`, which states its decision and writes nothing without it, stays with it. The
four merged after the freeze (`version.unread`, `version.banner_depth`, `case.foam_linear`,
`spec.baseline`) stay in `NEXT` until they are measured.

At 1.0.0 (GATE-17, S's decisions of 27 Nov and 1 Dec 2026) the default is D5's gate:
`decide.applicability` and `verdict.coverage` (with APL-4's zone 2 rule), three named GATE-13
exceptions (`version.unread`, `version.banner_depth`, `case.foam_linear`) and the 1.0.0 switches
of VER-24 to VER-29, GATE-16, ADP-12, APL-8 and `run.tier` are promoted, 14 names tagged "1.0.0";
six stay in `NEXT`. A third mode, `0.8.0`, gives 0.8.0's default byte for byte: every name
promoted after 0.8.0, and every name still in `NEXT`, is off under it. One exception, not a
name: a log longer than `ingest.LOG_READ_LIMIT` is read to the limit in every mode (GATE-10 as
amended 18 Dec 2026), so under `0.8.0` too it is `insufficient.log_over_limit`, a code 0.8.0
never had.

At 1.1.0 (TRD GATE-26 as amended 17 Dec 2026, T-UNSEEN-PROMOTE) nine names tagged "1.1.0" are
promoted in one commit. Six are readers whose RRD RM-45 fault set gave 0 accepts on the promotion
tree, and three cannot accept. Every other name added after 1.0.0 stays in `NEXT`, and so do the
seven names tagged "1.0.0" that met no fault set, each re-tagged "1.1.0" with its reason in TRD
GATE-13.
"""

from __future__ import annotations

import os
from pathlib import Path

#: `--checks`: the default (this release's), `next` (every check behind the flag on too) and
#: `0.8.0` (0.8.0's default, byte for byte: GATE-17, but for GATE-10's `LOG_READ_LIMIT`).
MODES = ("default", "next", "0.8.0")

#: NEXT names the code asks by a constant rather than its literal: defined once, here, and NEXT is
#: keyed by them (T-FOLLOWUP-MINORS: `pipeline.ENERGY_WALLHEATFLUX` repeated the literal).
LAMINAR_REGIME = "physics.laminar_unstable.regime"
ENERGY_WALLHEATFLUX = "conservation.energy.wallheatflux"
ENERGY_FLOW = "conservation.energy.flow"
MASS_FLUX_PHI = "conservation.mass_flux.phi"
REGIONS_WHOLE = "case.regions.whole"
SPEC_READ_AS_SOLVER = "spec.read_as_solver"
SPEC_READ_WHOLE = "spec.read_whole"
CASE_MERGE_WITH_VALUE = "case.merge_with_value"
SPEC_TURBULENCE_BLOCK = "spec.turbulence_block"
RESIDUAL_NO_TIME_MARKERS = "residual.no_time_markers"
BOUNDS_ROUNDOFF = "bounds.negative_roundoff"
SPEC_LOCK_STRICT = "spec.lock_strict"
CLI_OPTIONS_STRICT = "cli.options_strict"
SPEC_DRAFT_AS_RUN = "spec.draft_as_run"
FOAM_GUARD = "case.foam_guard"
FOAM_LINEAR = "case.foam_linear"
REGION_COURANT = "log.regions.courant"
LOG_BY_APPLICATION = "log.by_application"
DECIDE_APPLICABILITY = "decide.applicability"
RESIDUAL_FLOW_FIELDS = "residual.flow_fields"
READING_CHECK = "reading.check"
SPEC_FINGERPRINT = "spec.fingerprint"
VERDICT_COVERAGE = "verdict.coverage"
VERSION_UNREAD = "version.unread"
BANNER_DEPTH = "version.banner_depth"
SPEC_BASELINE = "spec.baseline"
#: The 1.0.0 switches (the 1.0.0 release spec §7, T-GATE-SCHEMA): registered in wave 0, so
#: no wave 1 squad edits this file before T-GATE-DEFAULT's one promotion commit in wave 2.
VERDICT_TIER = "verdict.tier"
LOG_BY_CONTENT = "log.by_content"
INPUT_ARCHIVE = "input.archive"
CASE_COLLATED = "case.collated"
CASE_UNREAD_DICT = "case.unread_dict"
SAY_ACTIONS = "say.actions"
SAY_LIMITS = "say.limits"
SOLVERS_BY_PAIR = "solvers.by_pair"
TEXT_VERSION_READ = "text.version_read"
READER_RM40_GAPS = "reader.rm40_gaps"
#: TRD VER-30 as amended 16 Dec 2026 (T-READER-SPLIT): `reader.rm40_gaps`'s two parts, each
#: promotable alone after its own GATE-26 fault set: the prescribed-flow path
#: (`reading._prescribable`, which `reading.prescribed_flow`, VER-5.5 and `physics.nu` take from)
#: and the region-field reader (`pipeline._fields`, the plausibility check's region sets).
READER_PRESCRIBED_FLOW = "reader.prescribed_flow"
READER_REGION_FIELDS = "reader.region_fields"
LOG_CENTRAL_COURANT = "log.central_courant"
INITIAL_FIELD_BOUND = "initial_field.bound"
LOG_UNRECOGNISED = "log.unrecognised"
#: TRD VER-32 (T-CFL-FIRST): registered after wave 0, as its node was added after it (30 Nov 2026).
CFL_FIRST_OWN = "cfl.first_own"
#: TRD VER-34 (T-DICT-BRACED): registered after 1.0.1, so tagged "1.1.0".
CASE_BRACED_VALUES = "case.braced_values"
#: TRD VER-35 (T-LINEAR-LAST): a linear one-equation steady solve read at its last corrector.
LINEAR_LAST = "residual.linear_last"
#: TRD VER-36 (T-ITER-MARKER): added after 1.0.0, so tagged "1.1.0" in `NEXT`.
LOG_STEP_MARKER = "log.step_marker"
#: TRD APL-17 (T-FA-MESH): added after 1.0.0, so it ships behind the flag in 1.1.0.
FA_MESH = "mesh.finite_area"
READER_NOACCEPT = "reader.noaccept"
#: TRD VER-41 (T-NEIGHBOUR-PAD): added after 1.0.0, so tagged "1.1.0" in `NEXT`.
NEIGHBOUR_PADDING = "mesh.neighbour_padding"
#: TRD VER-37 (T-REGION-LAMINAR): added after 1.0.0, so tagged "1.1.0" in `NEXT`.
READER_REGION_WRITTEN = "reader.region_written"
#: TRD VER-45 (T-REGION-SOLID): added after 1.0.0, so tagged "1.1.0" in `NEXT`.
READER_REGION_SOLID = "reader.region_solid"
#: TRD VER-39 (T-SAY-WHY): added after 1.0.0, so tagged "1.1.0".
SAY_WHY = "say.why"
#: TRD VER-40 (T-STOP-REASON): added after 1.0.0, so it ships behind the flag in 1.1.0.
STOP_REASON = "run.stop_reason"
#: TRD SPEC-14 (T-REF-QOI): added after 1.0.0, so tagged "1.1.0".
SPEC_QOI = "spec.qoi"
#: TRD CONV-15 (T-SETTLED): the convergence block's settling criteria, each its own switch so each
#: is measured and promoted alone (T-SETTLED-MEASURE); added after 1.0.0, so tagged "1.1.0".
SETTLED_MSER = "settled.mser"
SETTLED_WINDOW_CHANGE = "settled.window_change"
SETTLED_UNCERTAINTY = "settled.uncertainty"
SETTLED_ITERATIVE_ERROR = "settled.iterative_error"
#: TRD FLD-8 (T-YPLUS): y+ per wall patch from the written fields, by the patch's own wall
#: treatment (`courant.verification.yplus`); added after 1.0.0, so tagged "1.1.0".
YPLUS_TREATMENT = "nearwall.yplus.treatment"
#: TRD REP-9 (T-CRED-REPORT): the credibility-shaped report section.
REPORT_CREDIBILITY = "report.credibility"
#: TRD VER-43 (T-MOMENTUM-EXPLICIT): added after 1.0.0, so tagged "1.1.0".
READER_EXPLICIT_MOMENTUM = "reader.explicit_momentum"
#: TRD VER-44 (T-CHT-COUPLED): added after 1.0.0, so tagged "1.1.0" in `NEXT`.
REGIONS_COUPLED = "log.regions.coupled"
#: TRD VER-46 (T-SOLVES-LIBRARY): added after 1.0.0, so each tagged "1.1.0" in `NEXT`.
READER_LIBRARY_FIELDS = "reader.library_fields"
LOG_SCOPED_NAMES = "log.scoped_names"
#: TRD VER-42 (T-LAMINAR-SCOPE): added after 1.0.0, so tagged "1.1.0" in `NEXT`.
LAMINAR_COMPRESSIBLE = "physics.laminar_unstable.compressible"
#: TRD VER-47 (T-REGIME-INPUTS): added after 1.0.0, so tagged "1.1.0" in `NEXT`.
LAMINAR_REGIME_INPUTS = "physics.laminar_unstable.regime_inputs"
#: TRD VER-42 as amended 18 Dec 2026 (T-LAMINAR-RM45): added after 1.0.0, so tagged "1.1.0".
LAMINAR_INFLOW = "physics.laminar_unstable.inflow"
#: TRD APL-17 as amended 18 Dec 2026 (T-FA-EQUATIONS): added after 1.0.0, so tagged "1.1.0".
FA_EQUATIONS = "fa.equations"

#: Whether VER-18's flux balance from `phi` (`MASS_FLUX_PHI`) is promoted with 0.6.0's other names
#: at 0.7.0: on RM-37's result (pre-registered 3 Nov 2026, every hypothesis supported)
#: it is. False keeps it behind `--checks next` for 0.7.0. The one line that decides it; the
#: tests and the preflight's sentence follow it.
PROMOTE_MASS_FLUX_PHI = True

#: {name: the minor release it is on by default from}: GATE-13's promotions. Each tagged
#: "0.7.0" shipped behind `--checks next` in 0.6.0 and is on by default from 0.7.0, the minor
#: after it (S's decision of 15 Oct 2026: the gate changes made after v0.5.0 follow GATE-13);
#: each tagged "0.8.0" shipped behind it in 0.7.0, or was added behind it after 0.7.0, and is on
#: by default from 0.8.0 (S's decision of 25 Nov 2026, on RRD RM-40); each tagged "1.0.0" was
#: behind it in 0.8.0, or was added behind it for 1.0.0, and is on by default from 1.0.0 (TRD
#: GATE-17). A promoted name has left `NEXT`, so `enabled` gives it by default and under `next`,
#: and under `0.8.0` when its tag is 0.8.0 or earlier; it stays named here, with its TRD
#: requirement, for the changelog and for `tests/unit/test_checks_next.py`.
PROMOTED: dict[str, str] = {
    # TRD VER-7a: checkMesh's cell aspect ratio computed from `constant/polyMesh` when the case
    # has no checkMesh log (`courant verify` and `courant preflight`). A behaviour: its finding,
    # `mesh.aspect_ratio`, is the one a checkMesh log has always raised, and stays on.
    "mesh.aspect_ratio.polymesh": "0.7.0",
    # TRD VER-16: each field held to its `residualControl` tolerance on a steady run (the
    # first-solve residual, capped at 1e-2); without it, every field against the flat 1e-3.
    "residual.control": "0.7.0",
    # TRD VER-16: the stalled-residual detector, its finding and the MINOR grade it gives
    # `convergence.residual`.
    "residual.stalled": "0.7.0",
    # TRD VER-17: a laminar run heated from below that its own Rayleigh number calls turbulent,
    # on a mesh too coarse to resolve it; with it, the case reader's `constant/g` (and the wall
    # faces it reads from the mesh files for a case with gravity).
    "physics.laminar_regime": "0.7.0",
    # TRD VER-18: the boundary flux balance (`conservation.mass_flux`), fed from the latest time's
    # `phi` (20 Oct 2026, after a false accept of a nozzle run out of balance: one rebuilt run,
    # an internal evaluation, not a measurement). A behaviour: off, the field reader does not
    # open `phi`, so the check skips as v0.5.0's did (0.6.0's default). Promoted on RM-37's
    # result (`PROMOTE_MASS_FLUX_PHI`; TRD GATE-13).
    MASS_FLUX_PHI: "0.7.0",
    # TRD VER-5.10 (ADP-1): a provisional accept on an OpenFOAM fork or version outside the set
    # judged as measured (`courant.forks.MEASURED`: the pairs the error rates were measured on, and
    # an admitted candidate pair, ADP-13; the published set is `courant.forks.rated()`) is
    # `insufficient`. A behaviour:
    # the policy's rule, asked here by the pipeline. ADP-1's reading (`run.fork`,
    # `run.solver_version`) and its not-checked line are reporting, and on by default.
    "version.unsupported": "0.7.0",
    # TRD VER-3a: only an `End` after the log's last time step is the solver's, so a utility's
    # `End` ahead of a cut solver's output in one file no longer reads as the run's end (VER-5.16
    # then says insufficient where the default judges the cut run as finished). A behaviour.
    "log.end_after_last_step": "0.7.0",
    # TRD VER-21: the solver tables completed from v2406's own sources (`courant.case.solvers`:
    # `V2406_STEADY`, `V2406_ADAPTIVE`, `V2406_FIXED`, `V2406_NOT_ADAPTIVE`, `V2406_NOT_STEADY`;
    # held to the generated `tests/fixtures/solvers/v2406.json`), and an absent
    # `adjustTimeStep` read as v2406 reads it, false (`createTimeControls.H`). A behaviour: it
    # decides `is_steady`'s solver fallback, `honours_adjust_time_step` and `is_known`.
    "solvers.v2406": "0.7.0",
    # TRD VER-19: a local-time-stepping case (`ddtSchemes default localEuler`) judged on where
    # it ended up, as a steady one is (`CaseConfig.marches_to_steady_state`). A behaviour.
    "case.local_euler": "0.7.0",
    # TRD VER-20: a multi-region log's residuals keyed by the region the log names
    # (`field@region`), and its Courant number the largest region's, as the solver takes it. A
    # behaviour of the log parser (`LogParser(regions=True)`).
    "log.regions": "0.7.0",
    # TRD SPEC-13: conformance reads what ran, not only the deck: the solver from the log's
    # `Exec` line, the end time the run reached (and `stopAt`), the RAS/LES `turbulence`
    # switch and the model the log selected, a boundary value through the patch's type (an
    # entry the type does not apply is never compared), foamRun's module, and the mesh items
    # against the mesh the solver read (`courant.case.mesh.solver_mesh`), each block's split
    # counted on it and its scale with its extent; `courant spec init --checks next` drafts for
    # it. A behaviour of `courant.spec.as_run`.
    "conformance.as_run": "0.7.0",
    # TRD VER-17a: a RAS or LES case whose `turbulence` switch is off is laminar-equivalent for
    # the checks that ask `CaseConfig.is_laminar` (no model is solved). A behaviour.
    "case.turbulence_switch": "0.7.0",
    # TRD VER-16a: every field judged on its FIRST solve of the step, as residualControl reads
    # it, by the bar, the stall detector and the convergence block. A behaviour.
    "residual.first_solve": "0.7.0",
    # TRD PRE-5: `bc.overconstrained` asks the pressure the solver solves (`p_rgh` when the case
    # has it), and counts totalPressure, prghPressure and prghTotalPressure as fixing it.
    "bc.solved_pressure": "0.7.0",
    # TRD PRE-6: `physics.nu` on every viscosity the solver reads: each Newtonian phase's `nu`
    # (interFoam's `constant/transportProperties` subdictionaries), and a `mu` from
    # thermophysicalProperties through the density the case's equation of state gives
    # (`courant.case.viscosity`).
    "physics.nu.solved": "0.7.0",
    # TRD VER-3b: the case reader reads a dictionary whose value a `$macro` or an `#include`
    # writes as the solver reads it (`courant.spec.deck.expand`). A behaviour: off (0.6.0's
    # default) such a value is reported unread ("not assessed"), and no verdict moves.
    "case.directives": "0.7.0",
    # TRD VER-7b: the field checks read the fields at the latest time the log reached, not a
    # later directory another run left, and read `processor*/` when the ranks went further than
    # a partly reconstructed root. A behaviour: off (0.6.0's default) the same directory is read
    # as before, and "not assessed" says when it is not the log's.
    "fields.log_time": "0.7.0",
    # TRD VER-7b: a field the run wrote at the time the field reader judged and that was not
    # read (cut mid-write, a collated block, a file that could not be opened), or that a
    # decomposed case's ranks read only in part, caps the grade at B: a minor check,
    # `fields.unread` (`courant.verification.checks.fields_unread`). Off (0.6.0's default) "not
    # assessed" says it, and the grade is v0.5.0's.
    "fields.unread": "0.7.0",
    # 0.8.0 (GATE-13; S, 25 Nov 2026, on RRD RM-40's result): every name 0.7.0 shipped behind
    # `--checks next` (tagged "0.7.0") and every name added behind it after 0.7.0 (tagged
    # "0.8.0") that RM-40 measured, at its frozen commit, is on by default but
    # `decide.applicability` and `verdict.coverage`: 29 names. Those two, and the four merged
    # after the freeze, stay in `NEXT` (below). Each
    # note below was written while its name was behind the flag: "under the default" there
    # means 0.7.x's default, the off branch each code path keeps (`checks_as_070`,
    # tests/conftest.py). `cfl.steady`, held for 0.7.0 until it was measured, is measured
    # by RM-40 with the rest.
    # TRD VER-13a: a declared steady solve's Courant number decides nothing, so its `cfl.*`
    # findings are not raised, `physics.laminar_unstable` holds it against no limit, and "not
    # assessed" says it was printed (`checkers.steady_courant`); with it, the case reader's
    # `ddtSchemes` entries and whether it read them whole (`CaseConfig.ddt_terms`,
    # `ddt_read_whole`). Behind the flag in 0.6.0 by GATE-13's rule for a new behaviour (the
    # orchestrator's decision within S's approval of 25 Oct 2026, 26 Oct 2026): every review of
    # it found a new false accept, and its one measured benefit is one false alarm, the heated
    # pipe's energy run. Held behind the flag for 0.7.0 too, re-tagged (the release preparation
    # of 0.7.0, 4 Nov 2026): it was never measured, so it waits for a measurement. A behaviour:
    # under the default every `cfl.*` check and `physics.laminar_unstable`'s Courant condition
    # are v0.5.0's, and the reader reads nothing for it.
    "cfl.steady": "0.8.0",
    # TRD VER-16c (S's decision on H-VER16-ENDTIME, 26 Oct 2026): a field's residual bar is its
    # `residualControl` tolerance clamped to [1e-3, 1e-2]. A tolerance below 1e-3 no longer
    # tightens the bar: the field is held to 1e-3, met as the flat bar is met, at the solve the
    # tolerance is read and at the solve the flat bar reads (`convergence._clamp`, `_readings`),
    # and the tolerance it did not reach is a note under "not assessed"
    # (`sentences.tolerances_unmet`), never a reason. A behaviour of
    # `residual.control` (`convergence.sets_bar`): under the default no residualControl is read
    # for the bar, and nothing changes.
    "residual.control.floor": "0.8.0",
    # TRD VER-5b (T-LAMINAR-REGIME, S's decision on H-LAMINAR-TRANSIENT, 26 Oct 2026): on a
    # time-marching laminar run `physics.laminar_unstable` defers to the case's own regime numbers
    # (`courant.case.regime.regime_numbers`: physics.laminar_regime's Rayleigh number, and a
    # Reynolds number where the case gives one unambiguously, `courant.case.reynolds`). Every
    # number below its flow's laminar bound sets the residual history aside, and the verdict says
    # why; one above its turbulent bound is cited. A behaviour of the finding: under the default
    # it is 0.6.0's, and the reader reads nothing for it.
    LAMINAR_REGIME: "0.8.0",
    # TRD VER-22 (T-ENERGY-BALANCE): a steady run's heat balance, `conservation.energy`, from the
    # per-patch integrals OpenFOAM's `wallHeatFlux` function object wrote
    # (`courant.verification._heat_reader`, `checks.energy_balance`), held to the boundary
    # balance's bars. A behaviour: under the default the reader is never called, so nothing of it
    # is read, and no result, reason or sentence of it appears.
    ENERGY_WALLHEATFLUX: "0.8.0",
    # TRD VER-22 (c) (T-ENERGY-FLOW): a steady region open to flow is judged on the heat through
    # its walls plus the heat carried through its openings, by the flow (`phi` and the face `T`
    # the solver wrote, the thermo's `Cp`) and by conduction (v2406's boundary gradient), in
    # `courant.verification._flow_heat`. Its own name, so promoting the wall balance does not
    # promote it unmeasured. A behaviour of `_heat_reader`: off, an open region is not judged and
    # says 0.7.0's sentence, byte for byte.
    ENERGY_FLOW: "0.8.0",
    # TRD VER-3b (T-VER3B-ONE): the spec reader reads a dictionary as the solver reads it, as the
    # case reader does under `case.directives` (`courant.spec.deck.expand`, one expansion for
    # both): a `$name` is the definition nearest the entry, looked up outwards, an
    # `#includeIfPresent` is followed, a merged `$name;` read. A behaviour of `deck.read`
    # (`macros`), asked by `check_conformance` and `draft_spec`: under the default the spec
    # reader keeps 0.6.0's lookup (the file's top level, then its `#include`s), byte for byte.
    "spec.directives": "0.8.0",
    # TRD VER-3 (T-ZERO-UNLISTABLE): a `0/` the case reader cannot list or search is recorded as
    # unreadable (`CaseConfig.unreadable["0/"]`, said under "not assessed") and the rest of the
    # configuration is kept, so the setup rules that read `system/` and `constant/` run. A
    # behaviour of the case reader: under the default the listing's exception ends the reading,
    # the configuration is lost, and the verdict is 0.6.0's (an accept its fvSolution rejects).
    "case.zero_unlisted": "0.8.0",
    # TRD VER-3d (T-MULTI-REGION): a multi-region case (`constant/regionProperties`) read as its
    # solver reads it: `CaseConfig.regions` from the one reader of the file, each region's
    # `system/<region>/fvSchemes`, `fvSolution` and `0/<region>/` in place of the top level's
    # (its fvSolution read only for the outer correctors the solver reads there), for a solver
    # that reads regions (`_foam_reader.multi_region`, the one predicate)
    # (a stale copy there is not what ran), each region's checkMesh log (`log.checkMesh.<region>`),
    # and the verdict's multi-region sentence says what was read. A behaviour of the case reader
    # and the mesh reader: under the default a multi-region case is read as 0.6.0 read it.
    "case.regions": "0.8.0",
    # TRD VER-3 (T-MULTI-REGION): `postProcess` (and OpenFOAM.org's `foamPostProcess`) is a known
    # utility to `courant.cli.tail.find_log`, so a postProcess run after the solve, which prints
    # `Time =` and is newer, is not taken for the run's log. A behaviour of the log ranking.
    # Extended by the verdict-path audit (VPA-INGEST-1, 4 Nov 2026), still behind the flag: a
    # solver run with `-postProcess` is a utility's log too, and a log is ranked by every `Exec`
    # line it opens with, so `(blockMesh; simpleFoam) > log.run` is the solve's
    # (`tail._by_exec_lines`).
    "log.post_process": "0.8.0",
    # T-MONITOR-WALLHEATFLUX (TRD VER-22's GATE-13 bullet, GATE-13): monitor discovery
    # (`courant.converge.series.discover`, asked there) lists a table whose rows carry a word
    # second as ignored, never as a monitor (`series.per_patch`): a header naming `patch` second
    # (wallHeatFlux's, `_heat_reader.COLUMNS`; yPlus, wallShearStress), or a word second in every
    # row (a patch name, or solverInfo's solver name). A behaviour, apart from VER-22: it moves
    # runs with no energy equation too. Under the default the discovery is v0.6.0's.
    "monitors.per_patch": "0.8.0",
    # T-EXECUTED-ONE (TRD VER-3, SB-11): SB-11's advisory `executed`
    # (`courant.verify.schema.executed_in_log`, asked there; read by the MCP `score_agent_output`
    # and SilentBench's `grade`, and through it the re-solver's `log_disagreement`) is the
    # verdict's reading of the end: `exitcode.verdict_exit_code` under the verdict's checks is 0
    # and the log parser reads no crash. A behaviour of its own, not VER-3a's 0.6.0 name: it
    # changes a 0.6.0 next output (a utility's End ahead of a solver killed by a signal: executed,
    # now not). Under the default it is v0.6.0's line rule.
    "silentbench.executed.verdict_end": "0.8.0",
    # TRD VER-3e (T-MULTI-REGION-2): the rest of a multi-region case that `case.regions` reads as
    # regions, as its solver reads it: each region's `constant/<region>/thermophysicalProperties`
    # (`physics.nu` on a fluid region's `mu`, the region named by its place), its correctors (no
    # `residualControl`: no ESI CHT solver reads one), the fields its solver must read
    # (`missing`), a `0/<region>/` that cannot be listed said without `case.zero_unlisted`,
    # preflight's `MESH_REGIONS_PARTIAL`, and `mesh.solver_mesh` naming a single-region solver's
    # mesh beside a stray `regionProperties` (`_foam_reader.multi_region`). Its own name: 0.7.0
    # shipped `case.regions` without it, and the default set is fixed. A behaviour of the case
    # reader, the mesh reader and conformance: under the default nothing of it is read.
    REGIONS_WHOLE: "0.8.0",
    # The verdict-path audit (4 Nov 2026, research/notes/verdict-path-audit/FINDINGS.md), each
    # shipped behind the flag in the release after 0.7.0 and on by default no earlier than the
    # minor after it (GATE-13). Each changes a verdict only on an input no committed run holds.
    #
    # VPA-SPEC-1/3/4/6: the specification reader reads a value as the solver reads it
    # (`courant.spec.deck`): a patch reached by a group entry the solver applies before any
    # pattern is not read from the pattern (unread, VER-5.9); an inline Function1 (`table`,
    # `polynomial`, ...) is a function of time the reader does not evaluate (unread), never its
    # last number; a dimension set written in unit names (`[m^2/s]`) is read in SI base
    # exponents, never as its digits; a quoted word (`"kOmegaSST"`) is the word. A behaviour.
    SPEC_READ_AS_SOLVER: "0.8.0",
    # VPA-DRAFT-1: a turbulence model is drafted, and compared, only from the block the case's
    # `simulationType` selects (`courant.spec.check.draft_spec`, `courant.spec.as_run`); a laminar
    # case drafts none, and a model item whose block is not the one that ran is not compared.
    # Under it the model item and the "turbulence regime" item (`simulationType`) read the regime
    # the solver selected, from the log first when their file was read (review 0.7.0, A7-4): a
    # deck saying RAS with a log selecting laminar no longer conforms. A log line is the file's
    # only when no region's or phase's can be it (`AsRun._logged`): not beside a sibling named
    # for a phase constant/phaseProperties lists, or one that cannot be read, nor in a log naming
    # more than one model; a `.bak` beside a one-phase deck is a backup, and the log decides.
    SPEC_TURBULENCE_BLOCK: "0.8.0",
    # VPA-CHK-1: a log with no `Time =` line (VER-5.15's) is not read for a first solve by the
    # declared-tolerance bar either (`courant.verification.convergence.judge_residuals`): its one
    # step's first solve is iteration 1's, not the run's last.
    RESIDUAL_NO_TIME_MARKERS: "0.8.0",
    # VPA-CHK-2: `bounds.plausibility` holds a field that cannot go negative to round-off of its
    # own scale (`courant.verification.bounding.ROUNDOFF`, the one definition), not to a strict
    # `< 0`: a passive scalar's `T` of 0 to 1 that undershoots to -1e-6 is not a negative
    # temperature. A behaviour of the check: under the default it is 0.7.0's.
    BOUNDS_ROUNDOFF: "0.8.0",
    # VPA-ORDER-1, SEC070-18: a `--spec-sha256` that is not 64 hexadecimal digits, the empty string
    # and blanks included (an unset `$LOCK`), is refused, exit 4 and no verdict
    # (`ingest.lock_hash`, asked by `ingest.lock_of`). A behaviour of `courant verify` and
    # `courant spec check`: under the default an empty or blank lock is no lock and a malformed
    # one is VER-5.8, exit 3, as 0.7.0 gave. Constructed inputs, not a measured false accept.
    SPEC_LOCK_STRICT: "0.8.0",
    # VPA-CLI-5: `--report` other than md or html, and `--junit` without `--batch`, are refused,
    # exit 4 and no verdict. A behaviour of `courant verify`: under the default each is one warning
    # on stderr, and the verdict and its exit code are 0.7.0's.
    CLI_OPTIONS_STRICT: "0.8.0",
    # VPA-DRAFT-2: `courant spec init` leaves out an item outside `0/` whose reading as it ran
    # differs from the deck's (an endTime its `stopAt` does not stop at, a model whose `turbulence`
    # switch is off), so a draft conforms to its own case (`check.draft_spec`). A behaviour of the
    # drafter: under the default the draft is 0.7.0's, whose reference may not conform to it.
    SPEC_DRAFT_AS_RUN: "0.8.0",
    # The deck oracle (4 Nov 2026, research/notes/deck-oracle/FINDINGS.md), DO-3 and DO-4: the
    # specification reader reads a word value whole (`default CrankNicolson 0.9;` is "CrankNicolson
    # 0.9", not "0.9": `deck.parse_value`'s `whole`), and system/controlDict with its `#include`s
    # for the entries the end time is judged on (`as_run.control_text`, asked by `AsRun._end_time`
    # and `pipeline._ended_elsewhere`), so a `runTimeControl` behind an include is the case's own
    # stop. Its own name, not `spec.directives`, which 0.7.0 shipped without these and which goes
    # on by default at 0.8.0: each moves a conformance verdict, and was not in a release behind
    # the flag. Constructed inputs and a sweep of OpenFOAM's tutorials, not a measured false
    # alarm. A behaviour: under the default each reads as 0.7.0 reads it.
    SPEC_READ_WHOLE: "0.8.0",
    # The deck oracle, DO-2: a solver entry's `$name` merge written with a value (`"pcorr.*" { $p
    # tolerance 0.02; }`, which foamlib reads as one keyword, so the entry's solver and tolerance
    # are None) is noted as not read (`_Dictionary._inherited`). Reporting: `case.unread_value`
    # decides no verdict, rule or grade. Behind the flag because it changes a default verdict's
    # bytes on four stock tutorials, one of which has a committed verdict record
    # (`research/notes/tutorial-coverage/solves.json`, pimpleFoam_movingCone). Under the default it
    # is 0.7.0's: the merge is taken as read, and nothing says so.
    CASE_MERGE_WITH_VALUE: "0.8.0",
    # TRD VER-3f (the field-oracle sweep, FO-1, 4 Nov 2026): a `0/` field file written compressed
    # (`writeCompression on`: `setFields` leaves `0/T.gz` and no `0/T`) is read as OpenFOAM opens
    # it, `0/T` else `0/T.gz` (`reads.plain_or_gz`): the case reader keys its boundary types
    # under `T` and reads its held temperatures and `0/p`'s pressure from it
    # (`_foam_reader.read_case_config`'s `compressed`), and the spec reader reads `0/T.gz` where
    # it read the stale `0.orig/T` (`deck.read`'s `compressed`). A behaviour of both readers:
    # under the default a `.gz` is keyed `T.gz`, and `0/T` falls back to `0.orig/T`, as v0.7.0.
    "case.zero_compressed": "0.8.0",
    # TRD VER-3g (the field-oracle sweep, FO-2, 4 Nov 2026): `CaseConfig.boundary` keyed by the
    # mesh's patches, each `0/` field's `boundaryField` resolved as v2406's
    # `GeometricBoundaryField::readField` resolves it (`_foam_reader._by_patch`): a patch's own
    # name, then its groups (`wall`, `#includeEtc "caseDicts/setConstraintTypes"`), then `empty`,
    # then the patterns (`".*"`); a key naming no patch dropped. So `bc.overconstrained` sees a
    # patch whose p is fixed by a pattern and whose U by its name. A behaviour of the case reader:
    # under the default the keys are taken for patch names, as v0.7.0 took them.
    "case.boundary_patches": "0.8.0",
    # TRD VER-3h, VER-23 (the invariants at scale, INV6-F1; the guard's review, M6): a `0/` field
    # file that exists and does not parse is said (`CaseConfig.unreadable`, `case.unreadable_dict`)
    # where the default drops it with nothing recorded, as 0.7.0 did; so a `0/T` cut mid-write is
    # not passed over (`_foam_reader._boundary_types`, `foamguard.asked`). The cost model that
    # refused a file before foamlib saw it is retired since T-FOAMGUARD-2: under next foamlib
    # reads in linear time (`courant.case.foamlinear`), so a list cut mid-write gives a verdict
    # under next (review of 0.7.0, A6-1; `case.foam_linear`).
    FOAM_GUARD: "0.8.0",
    # TRD VER-20 (review of 0.7.0, A5-1): under `log.regions` a `Region: <name> Courant Number`
    # line is read as that region's (`_RE_REGION_COURANT`) before the bulk pattern is tried, so a
    # region whose name does not end in a letter (`fluid1`, `fluid_2`, `fluid.`) no longer has
    # its number taken as the bulk one, which reset the step's Courant number to its own. A
    # behaviour of the log parser (`LogParser(region_courant_first=True)`), asked by the
    # pipeline: under the default such a line is read as 0.7.0 read it. It turns a false accept
    # into a reject, so it waits behind the flag (GATE-13).
    REGION_COURANT: "0.8.0",
    # TRD APL-10 (T-SOLVER-LOG-APP): `courant.cli.tail.find_log` puts a solver's run (an `Exec`
    # naming a solver, `solvers.names_a_solver`, or the case's `system/controlDict`
    # `application`, read by `_foam_reader.application`, guarded and noted in the manifest)
    # before a log of equal banner rank that is none; among solver runs the newest wins, and a
    # solve of the application not chosen is recorded (`tail.choose_log`, `tail._best`). RRD
    # RM-39: `incompressible/icoFoam/elbow` was judged on `log.foamDataToFluent`, a converter
    # newer than the solve that prints `Time =`. A behaviour of the log ranking: under the
    # default no `application` is read and the ranking is 0.7.0's.
    LOG_BY_APPLICATION: "0.8.0",
    # TRD APL-9 (T-READING-1): every residual-reading check (the bar per field and its
    # first-solve reading, `residual.not_converged`, `residual.stalled`, `residual.growth`,
    # `residual.plateau`, `convergence.residual`, `physics.laminar_unstable`'s "never reached
    # tolerance" and "oscillates") judges only the fields the solver's own equations or its
    # turbulence model solve (`convergence.residual_scope`, from `solvers.is_flow_residual`, the
    # generated tables of APL-8). A field of a non-flow family (mesh motion, a finite-area film,
    # radiation, wall distance, pcorr) is named apart in "not assessed"; one the tables do not
    # place is judged as before (a miss is never "not the flow's"). A field the case's own
    # `residualControl` names is still held to it (the contract); a non-finite residual on any
    # field still rejects (VER-5.2). RRD RM-39: contactAngleCavity rejected on `cellMotionU`. A
    # behaviour of the residual checks: under the default every field is judged as in 0.7.0.
    RESIDUAL_FLOW_FIELDS: "0.8.0",
    # TRD APL-7, VER-5.17 (T-READING-1): before a provisional accept the gate checks its own
    # reading of the run (`courant.verify.reading.check_reading`): the solver is one of v2406's
    # (APL-8's tables), its pressure, its velocity where `momentumPredictor` is on and its energy
    # have residual history, the time loop and its end were read, and a Courant number the
    # solver printed was read. Incomplete, the accept is `insufficient`, `reading_incomplete`,
    # naming what was not read (`policy.apply_reading`). A behaviour of the policy, asked by the
    # pipeline: under the default nothing is checked.
    READING_CHECK: "0.8.0",
    # TRD APL-11, design D10 (T-FINGERPRINT-SPEC): `courant spec init` records the reference's
    # fingerprint membership facts (`courant.case.fingerprint.MEMBERSHIP`, each one read, never
    # an `unknown`) as specification items (`SpecItem.fingerprint`), and conformance compares
    # the run's fingerprint with them (`courant.spec.fingerprint_items`): a fact that differs is
    # a nonconformance (VER-5.7) citing both values and the file the run's came from; a fact the
    # run's case does not let be read is not checked (VER-5.9). So an idle `dynamicMeshDict` or
    # a second phase cannot take a run out of its envelope (APL-3) when a specification is
    # given. A behaviour of the drafter and of conformance: under the default nothing is drafted
    # and a fingerprint item is not checked (VER-5.9), never passed.
    SPEC_FINGERPRINT: "0.8.0",
    # 1.0.0 (TRD GATE-17; the 1.0.0 release spec R-GATE-1, S's decisions of 27 Nov 2026,
    # and of 30 Nov and 1 Dec 2026 on what stays): D5's gate is the default. 14 names leave
    # `NEXT`; every flip of the default against 0.8.0's is counted on the committed corpora and
    # named in the 1.0.0 notes (CERT-11 B4). `--checks 0.8.0` gives 0.8.0's default: each name
    # below is off under it, as it was behind the flag in 0.8.0.
    # TRD APL-3, APL-4 (T-APPLIES-1; the applicability spec D3, D4, D6, D10), with
    # APL-4's zone 2 rule (D5, VER-5.19, T-APL-ZONE2): every finding and verification result is
    # asked whether it may decide this run (`courant.verify.policy.deciding`, the one
    # definition, over `courant.verify.applicability`'s `applies` for each registry entry of
    # `courant.verify.kinds`): a law where its conditions hold, a contract where its criterion is
    # written and the solver stops on it, a rule of practice only on a case whose fingerprint is
    # in the measured envelope (`courant/data/envelope.json`). In zone 2 a rule of practice that
    # would reject caps a provisional accept at `insufficient` (`practice_unmeasured`) and never
    # rejects. A run with no case directory is not assessed: every check decides as before.
    # Held behind the flag at 0.8.0 (S, 25 Nov 2026); promoted at 1.0.0 (D5).
    DECIDE_APPLICABILITY: "1.0.0",
    # TRD APL-5, APL-6 (T-COVERAGE-SCHEMA; D5, D7): the verdict states its coverage
    # (`advisories`, `coverage`, a two-bar reason's `bar`, a contract reason's criterion), read
    # from `decide.applicability`'s decision; it changes no verdict. Promoted with it.
    VERDICT_COVERAGE: "1.0.0",
    # TRD VER-5.18, VER-28 (P-BANNER-DEPTH; T-IN-VERSION): a provisional accept whose OpenFOAM
    # fork or version could not be read is `insufficient`, `unread_version` (RRD RM-42). A named
    # GATE-13 exception, promoted on its re-judge record (`scripts/version_rejudge.py`).
    VERSION_UNREAD: "1.0.0",
    # TRD ADP-1 as amended, VER-28 (P-BANNER-DEPTH): the banner is looked for in the log's first
    # `forks.BANNER_SCAN` characters, after a cluster's preamble too. A named GATE-13 exception,
    # promoted with `version.unread`.
    BANNER_DEPTH: "1.0.0",
    # TRD VER-23 as amended (T-FOAMGUARD-2; R-IN-1): foamlib reads in linear time and answers as
    # 1.7.10 answers (`courant.case.foamlinear`), so a list cut mid-write gives a verdict. A named
    # GATE-13 exception (a measured hang, the review of 0.7.0's A6-1).
    FOAM_LINEAR: "1.0.0",
    # TRD §32, ARC-15 amended (T-GATE-SCHEMA, T-VER-TIER's D3 tiers): the verdict states
    # `run.tier` and `zone` (`courant.verify.verdict2`).
    VERDICT_TIER: "1.0.0",
    # TRD VER-24 (T-IN-LOGFIND): the solver log found by its content, not its name.
    LOG_BY_CONTENT: "1.0.0",
    # TRD VER-25 (T-IN-REFUSE): an archive given as a path is refused with one line.
    INPUT_ARCHIVE: "1.0.0",
    # TRD VER-26 (T-IN-REFUSE): a collated decomposition is insufficient (VER-5.20).
    CASE_COLLATED: "1.0.0",
    # TRD VER-27 (T-IN-REFUSE): a case whose dictionaries could not be parsed is never accepted
    # (VER-5.21).
    CASE_UNREAD_DICT: "1.0.0",
    # TRD GATE-16 (T-IN-SAY): every non-accept says what to change or what is missing.
    SAY_ACTIONS: "1.0.0",
    # TRD VER-29 (T-IN-SAY): a limit the gate hits is printed.
    SAY_LIMITS: "1.0.0",
    # TRD APL-8, amended (T-VER-TABLES): the solver tables looked up by (fork, version); a pair
    # with no generated table answers unknown, never v2406's.
    SOLVERS_BY_PAIR: "1.0.0",
    # TRD ADP-12 (T-VER-TEXT): user text names the OpenFOAM version read.
    TEXT_VERSION_READ: "1.0.0",
    # 1.1.0 (TRD GATE-26 as amended 17 Dec 2026, T-UNSEEN-PROMOTE; S's rules of 18 Dec 2026):
    # each reader whose RRD RM-45 fault set was met with 0 accepts under `--checks next` on
    # the promotion tree (`courant/` 262bcb8e; parts A and A2 decided against RRD RM-45's
    # promotion record), and each name no set is asked of because it cannot accept (the A2
    # list's `no_set`). Every flip of the default these make is counted on the Courant Test
    # (31), Courant-10K (1,827), RM-36 (264 wrong) and the hold (40) before the promotion (the
    # 1.1.0 set of `scripts/version_rejudge.py`, recorded with T-UNSEEN-PROMOTE). Each is off
    # under `--checks 0.8.0`.
    # TRD VER-44 (T-CHT-COUPLED; research/notes/unseen-nonaccept-2026-12-16/SOLVER-GAPS.md): on a
    # multi-region log read by region (`log.regions`), the one energy line v2406 prints for the
    # coupled solve of every region's energy matrix (`Solving energy coupled regions`) is stored as
    # `<field>@(coupled regions)` (`LogParser(coupled=True)`), judged and read as the run's energy
    # residual, at the smallest relaxation factor and strictest residualControl tolerance any
    # region gives it (`convergence._coupled_keys`). It can turn insufficient (VER-5.17) into
    # accept, so it is promoted only after a coupled-CHT fault set gives 0 accepts (GATE-26). Off,
    # the line is stored nowhere, as before.
    REGIONS_COUPLED: "1.1.0",
    # TRD VER-35 (T-LINEAR-LAST): a steady run of a solver that solves one linear scalar equation
    # per step (laplacianFoam, generated from v2406's sources), relTol 0, no source declared, is
    # read at each step's last corrector (`convergence.reads_last_corrector`). It can turn a
    # reject into an accept on a kind no wrong-run corpus holds, so it is promoted only after its
    # own fault set (GATE-26).
    LINEAR_LAST: "1.1.0",
    # TRD VER-36 (T-ITER-MARKER): the log of a solver whose own loop prints its step as a word
    # other than `Time =` (electrostaticFoam's `Iteration =`, the solid-displacement solvers'
    # `Iteration:`, shallowWaterFoam's ` Time =` behind one blank; `solvers.V2406_STEP_MARKER`),
    # named by its Exec line, is read with that marker: by the parser (`LogParser(step_marker=)`),
    # by VER-3a's end (`exitcode.ends_in_end`) and by the log's ranking (`tail._rank_head`); the
    # one reading is `courant.events.time_markers.log_step_marker`. Off, such a log has no step
    # numbered and is VER-5.15's. It can turn insufficient into accept, so it waits on GATE-26.
    LOG_STEP_MARKER: "1.1.0",
    # TRD VER-46 (T-SOLVES-LIBRARY; research/notes/unseen-nonaccept-2026-12-16/SOLVER-GAPS.md,
    # "scan"): the fields a v2406 solver's own objects solve outside its include closure (a
    # `$(LIB_SRC)` header such as `rhoEqn.H`, the other sources its `Make/files` compiles, the
    # library classes its `<object>.solve...()` calls reach) are its own
    # (`solvers.library_fields`, generated from the pinned image:
    # tests/fixtures/solvers/v2406-library.json), so they are placed in the flow and its
    # pressure, velocity and energy are owed from them (`solvers.solved_fields(checks=)`). A field
    # only a case-selected fvOption, faOption, packing model, function object or run-time-selected
    # model (PDRFoam's XiModel `transport`, its `Xi`) solves is never one. `complete` and
    # `open_by` do not move, and a solver whose reach left a call not followed stays open. It can turn insufficient into accept, so it is
    # promoted only after fault sets give 0 accepts (GATE-26). Off, every answer is
    # v2406-solvers/2's.
    READER_LIBRARY_FIELDS: "1.1.0",
    # TRD VER-46: the log reader reads a residual line's field as `[\w.:]+`
    # (`parser.SCOPED_FIELD_NAME`, `LogParser(scoped=True)`), so a scoped name a library prints
    # (MPPIC's `kinematicCloud:alpha`) is read and judged as an unplaced name: never the flow's,
    # never set aside. The packing model's `<cloud>:alpha` is a volume fraction
    # (`parser.is_volume_fraction`, the one predicate `alpha.<phase>` is read by), so like a
    # phase's it is held to no flow bar or slope fit (the review of T-SOLVES-LIBRARY, major 2:
    # held to the flat 1e-3 bar it raised `physics.laminar_unstable` on a laminar MPPIC run);
    # a NaN in it is a divergence as in any field. Off, such a line is dropped, as before.
    LOG_SCOPED_NAMES: "1.1.0",
    # TRD VER-30 as amended (T-READER-SPLIT): the prescribed-flow path, promoted alone
    # after its GATE-26 fault set (RM-45 part A2's frozen_flow_a2, met on the promotion
    # tree, after part A's frozen_flow set had an accept; T-FROZEN-FLOW-MOTION). Its alias
    # `reader.rm40_gaps` and its other part stay in `NEXT`.
    READER_PRESCRIBED_FLOW: "1.1.0",
    # TRD VER-38 (T-READER-NOACCEPT; PLAN 16 Dec 2026, fix 8, S's decisions of 16 Dec 2026):
    # three reader corrections, none of which can turn a verdict into accept. (a) A JANAF gas's
    # Cp read at each over-constrained patch's own fixed T for `bc.overconstrained`'s Mach test
    # (`applicability._supersonic`, `_foam_reader.janaf_gas`, `regime.janaf_cp`); (b) a
    # `[stack trace]` printed directly after OpenFOAM's "Duplicate entry ... in runtime table"
    # warning is no crash (`LogParser(duplicate_entry=True)`); (c) on a case whose `ddtSchemes`
    # is read whole with `default localEuler`, `cfl.*` neither decides nor caps
    # (`checkers.local_euler_courant`). Where one of them sets aside what would have rejected or
    # capped the run, a provisional accept is `insufficient`, VER-5.17, naming it
    # (`policy.apply_noaccept`). A behaviour: off, nothing of it is read.
    READER_NOACCEPT: "1.1.0",
    # TRD VER-39 (T-SAY-WHY; PLAN 16 Dec 2026, fix 9, S's decision 3 of the same day): the
    # sentences of VER-5.1, 5.3/5.4, 5.5 and 5.16 name the fact behind them where the case holds
    # it (`pipeline._say_why`): how far a truncated log got against its endTime, a
    # `SolverPerformance 0` debug switch, a solver that solves no field equation of its own, the
    # application whose log was not judged, a residualControl not met when the run reached its
    # endTime. Words only: no verdict, rule or exit code moves. Off, nothing of it is read.
    SAY_WHY: "1.1.0",
    # TRD APL-17 as amended 18 Dec 2026 (T-FA-EQUATIONS; RRD RM-45 part A accepted two
    # surfactantFoam faults judged on divergence and crash alone): a run of a solver that solves
    # only on the finite-area mesh (`solvers.solves_on_area_only`, the log's Exec line) is judged
    # on its own equations. (a) `system/finite-area/faSolution`'s solver entries are read with
    # fvSolution's (`_foam_reader._solver_entries`) into `CaseConfig.linear_solvers`, so
    # `solver.loose_tolerance` judges them by its own bar. (b) Unless faSchemes declares the
    # march steady (`checkers.declares_steady`, which answers from faSchemes for such a run), the
    # area Courant number computed from the case (`courant.case.area_courant`: CourantNo.H's
    # number on the area faces, from the edge flux the solver builds, times controlDict's
    # deltaT) is given to `cfl.max` alone, beside any series the log printed, against the
    # stability limit whatever adjustTimeStep and maxCo say (`CheckContext.computed_courant`,
    # `checkers.area_fixed_step`; not set on the events, so no other reader of a Courant number
    # sees it); a transient run whose number can be neither read nor
    # computed owes it in the reading check (`reading.check_reading`, item (d)): insufficient,
    # VER-5.17, "the time step was not judged". It only adds `solver.loose_tolerance`,
    # `cfl.max`, a reading item or a dictionary said unreadable, so it can turn accept into
    # insufficient or reject and never the reverse (`tests/unit/test_fa_equations_lowers.py`);
    # it is promoted with T-UNSEEN-PROMOTE. Off, nothing of it is read.
    FA_EQUATIONS: "1.1.0",
}

#: {name: the minor release it ships in behind `--checks next`}. At 1.0.0 it holds the six
#: names GATE-17 keeps behind the flag until each is measured, each tagged "1.0.0". A name added
#: after 1.0.0 ships behind the flag in 1.1.0, tagged "1.1.0", and is on by default from the
#: minor after it. At 1.1.0 the seven names tagged "1.0.0" that met no GATE-26 fault set are
#: held and re-tagged "1.1.0", each with its reason in TRD GATE-13 (as `cfl.steady` was re-tagged
#: "0.7.0"; the orchestrator's decision of 19 Dec 2026 under S's delegation).
NEXT: dict[str, str] = {
    # Held behind the flag at 1.0.0 (TRD GATE-17; S, 27 Nov and 1 Dec 2026), each tagged "1.0.0",
    # the release it ships in behind the flag, and promoted once measured. Held again at 1.1.0,
    # re-tagged "1.1.0" (TRD GATE-13, 19 Dec 2026): none met a GATE-26 fault set.
    # TRD APL-13, design D11 (T-BASELINE-1): `courant spec init` drafts the reference's numerics
    # as SPEC-12 bounds that say "no looser than the reference" (`courant.spec.baseline`): each
    # solved field's linear-solver `tolerance` and `relTol`, `residualControl` and relaxation
    # factors at most the reference's; the PISO/PIMPLE/SIMPLE correctors at least its;
    # `momentumPredictor`, `adjustTimeStep`, `ddtSchemes` default and each `divSchemes` entry as
    # written; `maxCo`/`maxAlphaCo` (an adaptive step) or `deltaT` (a fixed one) at most its.
    # Conformance reads each as the solver resolves it for that field (a pattern-keyed block or
    # entry, a scheme's `default`): a run looser than its reference is a nonconformance
    # (VER-5.7) citing the key, the reference's bound and the run's value. So a run outside the
    # envelope, where the rules of practice abstain (APL-3), still has its numerics judged when
    # it has a reference. A behaviour of the drafter and of conformance: under the default
    # nothing is drafted and a baseline item is not checked (VER-5.9), never passed. Behind the
    # flag in 0.8.0 (merged after RM-40's freeze) and in 1.0.0 until RRD RM-41 measures it;
    # re-tagged "1.0.0" by the minor-bump rule, and "1.1.0" at 1.1.0: RM-41 has no data.
    SPEC_BASELINE: "1.1.0",
    # TRD VER-30, part 1 (T-GATE-READERS-1): the reader gaps of RRD RM-40's arm A. A reading fix
    # can turn `insufficient` into accept, and D5 names no flip to accept, so it is measured
    # (P-REGION-FIELDS) before it is promoted.
    # Since T-READER-SPLIT (VER-30 as amended 16 Dec 2026) an alias of its two parts below
    # (`PARTS`): on, it turns both on. Its own behaviour is cavitatingFoam's `phi Courant Number`
    # line (`pipeline.parser_for`, `reading._COURANT_PRINTED_RM40`), which neither part holds.
    READER_RM40_GAPS: "1.1.0",
    # TRD VER-30 as amended (T-READER-SPLIT): the prescribed-flow path and the region-field
    # reader, each promoted alone after its own GATE-26 fault set. Tagged "1.0.0", the release
    # their behaviour shipped in behind the flag under `reader.rm40_gaps`: a rename does not
    # restart GATE-13's one-minor clock. Re-tagged "1.1.0" at 1.1.0: its set, `cht_regions_a2`,
    # had 4 of 5 accepted under next (RRD RM-45 part A2).
    READER_REGION_FIELDS: "1.1.0",
    # TRD VER-30, part 2 (T-GATE-READERS-2): rhoCentralFoam's Courant line, a log's sections;
    # measured (P-LOG-SECTIONS) before it is promoted, as part 1.
    LOG_CENTRAL_COURANT: "1.1.0",
    # TRD VER-31 (T-GATE-INITFIELD): the starting field of an adaptive run held to the case's
    # own inlet and freestream speeds. A new check that can lower a verdict.
    INITIAL_FIELD_BOUND: "1.1.0",
    # TRD ADP-3's bar, GATE-4 (T-VER-UNRECOGNISED): the recognised-fraction bar
    # (`unrecognised_log`). A new check that can lower a verdict.
    LOG_UNRECOGNISED: "1.1.0",
    # TRD VER-32 (T-CFL-FIRST): `cfl.absurd_at_start` reads the judged solver's own first Courant
    # number, the first one of the judged section's series (`courant.cli.tail.solver_section`,
    # the one rule), whatever another application or a child process printed before it; a log
    # that does not show the solver's start (a window of a run) is judged by 0.8.0's rule.
    # A behaviour of the checker (`courant.diagnosis.checkers.CourantChecker`). Held at 1.0.0
    # (S, 1 Dec 2026): it rejects a healthy startup spike after a Courant-less first step
    # (T-CFL-FIRST-2 follows).
    CFL_FIRST_OWN: "1.1.0",
    # Added after 1.0.0, so each ships behind the flag in 1.1.0, tagged "1.1.0".
    # TRD VER-34 (T-DICT-BRACED): a dictionary value holding one braced block
    # (`multivariateSelection { ... }` in `divSchemes`) is read whole where foamlib fails, when
    # the scan (`courant.case.dictscan`) and a re-parse agree entry for entry
    # (`courant.case._foam_reader._braced_read`); a multi-variable scheme is bounded only if
    # every scheme in it is (`courant.case.schemes`). A reading fix can turn `insufficient`
    # (VER-5.21) into accept on a kind no wrong-run corpus holds: held until GATE-26's fault set
    # gives 0 accepts (T-UNSEEN-FAULTS).
    CASE_BRACED_VALUES: "1.1.0",
    # Added after 1.0.0, each tagged "1.1.0".
    # TRD APL-17 (T-FA-MESH): `mesh.aspect_ratio`, `mesh.non_orthogonality` and `mesh.skewness`
    # neither decide nor cap when the solver the log's Exec line names solves only on the
    # finite-area mesh (`solvers.solves_on_area_only`). It can turn insufficient into accept, so
    # it stays behind the flag until GATE-26's finite-area fault set gives 0 accepts.
    FA_MESH: "1.1.0",
    # Added after 1.0.0, so tagged "1.1.0", the minor it ships in behind the flag.
    # TRD VER-41 (T-NEIGHBOUR-PAD): a `neighbour` list as long as `owner`, its boundary faces
    # padded with -1 as older writers wrote it, is read as v2406's `polyMesh::initMesh` reads it:
    # cut at its first -1, a negative label left refused (`polymesh.init_mesh_neighbour`, asked
    # by `polymesh.read_neighbour`, the one reader of `neighbour`). It can turn insufficient into
    # accept (sphereTransport's carrier mesh reads checkMesh's aspect ratio of 1.64, not
    # 3.14e100), so it is promoted only after a fault set shows 0 accepts (GATE-26).
    NEIGHBOUR_PADDING: "1.1.0",
    # Added after 1.0.0, so tagged "1.1.0".
    # TRD VER-37 (T-REGION-LAMINAR; PLAN 16 Dec 2026, fixes 6 and 7, S's decisions of 16 Dec
    # 2026): where `reader.region_fields` reads the regions' fields, (a) a region whose own
    # turbulence dictionary is read whole as laminar (`fingerprint.region_is_laminar`) is not
    # held for `k`, `epsilon` or `omega` "(not written)": v2406's laminar models register none
    # of them; (b) an unreconstructed run's region files are read from every rank
    # (`_fluid_reader._read_rank_regions`), and any rank not read stays named; (c) an open
    # region's heat-flow balance (VER-22 (c)) is read on those ranks too
    # (`_flow_heat.read_rank_openings`), so the run is judged on the balance its serial run is
    # judged on (the review of T-REGION-LAMINAR, major 1). It can turn
    # insufficient into accept, so it stays behind the flag until GATE-26's region fault set
    # gives 0 accepts. Off, the regions are read as VER-30 reads them.
    READER_REGION_WRITTEN: "1.1.0",
    # Added after 1.0.0, so tagged "1.1.0".
    # TRD VER-45 (T-REGION-SOLID; research/notes/unseen-nonaccept-2026-12-16/SOLVER-GAPS.md,
    # 2DImplicitCyclic FIX B; S asked for the laptop fixes on 17 Dec 2026): where the regions'
    # fields are read (`reader.region_fields`, and every rank under `reader.region_written`), a
    # region `constant/regionProperties` (read whole) lists under `solid` and the log names with
    # "*** Reading solid mesh thermophysical properties for region <name>"
    # (`_fluid_reader.solid_regions`) is not held for `k`, `epsilon` or `omega` "(not written)":
    # a solid builds no turbulence model (createSolidFields.H). `T` and every file that does not
    # parse stay owed. It can turn insufficient into accept, so it stays behind the flag until
    # GATE-26's region fault set gives 0 accepts. Off, nothing of it is read.
    READER_REGION_SOLID: "1.1.0",
    # TRD VER-40 (T-STOP-REASON): every verdict names the end condition that stopped the run and
    # whether the case's own declared stopping criteria were met (`courant.spec.stop_reason`,
    # one reading, one sentence); a provisional accept stopped by the clock, the launcher or a
    # signal, or ended away from its endTime with a declared criterion not met and no other
    # cause, is `insufficient`, VER-5.17 (`policy.apply_stop`); with a specification, its
    # endTime not reached by a run stopped from outside, or ended on a runTimeControl the log
    # does not show met, is a nonconformance (`AsRun._end_time`). It can lower a verdict and
    # names a fact on every verdict, so it waits for its measurement.
    STOP_REASON: "1.1.0",
    # Added after 1.0.0, so tagged "1.1.0".
    # TRD SPEC-14 (T-REF-QOI): a specification's quantities of interest (`qoi`) read from
    # `postProcessing/` and compared with their declared references, V&V 20's arithmetic
    # (`courant.spec.qoi`). A miss rejects (VER-5.7) only on the basis validity+conformance; a
    # quantity not read, or a miss in a specification not locked, is VER-5.9. Off, each is listed
    # not compared, never passed. No committed specification has a `qoi` block, so no committed
    # document changes. Measured before promotion (T-REF-QOI-MEASURE).
    SPEC_QOI: "1.1.0",
    # Added after 1.0.0, each tagged "1.1.0", the minor it ships in behind the flag.
    # TRD CONV-15 (T-SETTLED): a steady run's monitored answer, or a declared time average, not
    # shown settled holds a provisional accept as `insufficient`, VER-5.17, naming the criterion
    # (`courant.converge.settled`, `policy.apply_settled`); never a reject, never an accept.
    # Each criterion reads the convergence block's own finding (one fact, one implementation):
    # MSER-5's initial transient past the series' half (`CONV.MONOTONE_DRIFT`); the trailing
    # window's change (`CONV.NOT_CONVERGED`, `CONV.ANSWER_MOVED`, `CONV.DIVERGED`); the
    # autocorrelation tests (`CONV.UNSTEADY_STEADY`, `CONV.ITERATION_OSCILLATION`,
    # `CONV.NOT_STATIONARY`, `CONV.CI_TOO_WIDE`); and an Eca-Hoekstra iterative-error estimate
    # above the monitor's own tolerance (`settled.iterative_error`). VER-5.4b refuted once on
    # healthy tutorials (CERT-4), so each waits on its own measurement.
    SETTLED_MSER: "1.1.0",
    SETTLED_WINDOW_CHANGE: "1.1.0",
    SETTLED_UNCERTAINTY: "1.1.0",
    SETTLED_ITERATIVE_ERROR: "1.1.0",
    # TRD FLD-8 (T-YPLUS): `nearwall.yplus` computed per wall patch from the written fields
    # (wall distance from the mesh, k or nuEff and the wall-normal velocity gradient), held to
    # the run's own yPlus output when it wrote one and to the band its `nut` type's v2406 source
    # documents (`yplus.TREATMENTS`, uncalibrated until T-YPLUS-CAL); a specification's y+ target
    # or named wall treatment is conformance. A rule of practice with no measurement: it caps a
    # provisional accept in zone 2 only (VER-5.19), never rejects. Off, the check skips as before.
    YPLUS_TREATMENT: "1.1.0",
    # TRD REP-9 (T-CRED-REPORT): a verdict carries `credibility`, the mapping of its evidence
    # onto NASA-STD-7009B, ASME V&V 20 and V&V 40, EASA CM-S-014 (draft) B.4 and Sandia PCMM
    # (`courant.verify.credibility`), with a placard when the case lies outside the measured
    # envelope. A report section read from the verdict's own coverage: it moves no verdict,
    # and it adds a field to every verdict document, so it ships behind the flag.
    REPORT_CREDIBILITY: "1.1.0",
    # TRD VER-43 (T-MOMENTUM-EXPLICIT): the reading check (APL-7) asks no velocity residual of a
    # v2406 solver whose own sources update the velocity under `<control>.momentumPredictor()`
    # without solving any matrix of it (`solvers.momentum_unsolved`, generated from the pinned
    # image: exactly PDRFoam, UEqn.H:17). Its pressure, energy, time loop and Courant number stay
    # owed. It can turn insufficient into accept, so it is promoted only after a PDRFoam fault set
    # gives 0 accepts (GATE-26). Off, the velocity is asked as before.
    READER_EXPLICIT_MOMENTUM: "1.1.0",
    # Added after 1.0.0, so tagged "1.1.0".
    # TRD VER-42 as amended 17 Dec 2026 (T-LAMINAR-SCOPE): VER-5b's Reynolds reading
    # (`courant.case.reynolds.reynolds_number`) also reads an upper bound on a single-phase
    # compressible, combustion or heat-transfer run, its viscosity and density from the thermo the
    # solver read (`reynolds.thermo_law`): the least mu over the case's temperatures over the
    # greatest density. Below the flow's laminar bound the run is spared as an incompressible one
    # is (`LaminarReading.spared`), so `physics.laminar_unstable` neither rejects nor caps.
    # Anything unread gives no number and keeps the cap. It can turn reject or insufficient into
    # accept, so it is promoted only after a laminar-on-turbulent fault set on transient
    # compressible, combustion and heat-transfer tutorials gives 0 accepts (GATE-26). Off, a run
    # with an equation of state gives no Reynolds number, as before.
    LAMINAR_COMPRESSIBLE: "1.1.0",
    # Added after 1.0.0, so tagged "1.1.0".
    # TRD VER-47 (T-REGIME-INPUTS; research/notes/unseen-nonaccept-2026-12-16/
    # REGIME-DUCT-BUOYANT.md): VER-5b's Reynolds reading and its buoyancy-alone reading
    # (`courant.case.reynolds.reynolds_number`, `buoyancy_alone`) give no number where something
    # other than the case's declared boundary conditions may drive or feed the flow: a buoyant
    # wall whose start p_rgh is not fixedFluxPressure, a `phi`, `<field>_0` or `ddt0(<field>)` in
    # the start time of a root the solver read, `libs` or a function object outside v2406's
    # read-only allowlist in system/controlDict, a "Re-reading object" line, a porosity model
    # (`reynolds._fed`, `_wall_pressure_holds_flux`). It only takes numbers away, so it can turn
    # accept into reject or insufficient and never the reverse; it is promoted with the readers
    # it guards (GATE-26). Off, the readers read as before.
    LAMINAR_REGIME_INPUTS: "1.1.0",
    # Added after 1.0.0, so tagged "1.1.0".
    # TRD VER-42 as amended 18 Dec 2026 (T-LAMINAR-RM45; RM-45 part A): on a time-marching run
    # whose log says the solver built no turbulence model (`Run.selected_type` "laminar", no
    # `Selecting RAS|LES` line), a velocity inflow that injects turbulence every time step, as
    # the solver read it at the start (`courant.case.reynolds.turbulent_inflow`: v2406's
    # `turbulentInlet` with a nonzero fluctuationScale and referenceField, or a synthetic-eddy
    # inlet, `turbulentDFSEMInlet` or `turbulentDigitalFilterInlet`), raises
    # `physics.laminar_unstable` at INFO whatever the residuals do (`LaminarReading.inflow`), and
    # holds a provisional accept as insufficient (VER-5.17, `LaminarReading.held`) in every zone:
    # the case feeds the run turbulence a laminar model represents only on a mesh that resolves
    # it directly or a flow slow enough for it to decay, and neither is read, so it never
    # rejects on it (the review of 1ac5177c). Read in the roots the solver read, a parallel
    # run's ranks too. It only adds an INFO finding and a hold, so it can turn accept into
    # insufficient and never the reverse; it is promoted with the readers it guards (GATE-26).
    # Off, nothing of it is read.
    LAMINAR_INFLOW: "1.1.0",
}

#: {alias: its parts} (TRD VER-30 as amended, T-READER-SPLIT): a part still in `NEXT` is on
#: exactly when its alias is, so promoting the alias turns every part on, and a caller that turns
#: the alias off (a patch of `enabled`, `scripts/corpus10k.py --without`) turns every part off; a
#: part moved to `PROMOTED` is on by itself, so each part is promoted alone.
PARTS: dict[str, tuple[str, ...]] = {
    READER_RM40_GAPS: (READER_PRESCRIBED_FLOW, READER_REGION_FIELDS),
}
_ALIAS_OF = {part: alias for alias, parts in PARTS.items() for part in parts}

if not PROMOTE_MASS_FLUX_PHI:                  # RM-37 refuted: VER-18 stays behind the flag
    NEXT[MASS_FLUX_PHI] = "0.7.0"
    del PROMOTED[MASS_FLUX_PHI]


def _release(tag: str) -> tuple[int, ...]:
    return tuple(int(part) for part in tag.split("."))


def enabled(name: str, mode: str = "default") -> bool:
    """Whether a finding enters the verdict, or a behaviour runs, under this mode: under `next`
    everything; by default what is not in `NEXT`; under `0.8.0` (GATE-17) what 0.8.0's default
    ran, so neither a name in `NEXT` nor one promoted after 0.8.0 (its `PROMOTED` tag). A part
    (`PARTS`) still in `NEXT` is on exactly when its alias is, asked through this module's
    `enabled`, so a caller's patch of it holds for the part too."""
    if mode not in MODES:
        raise ValueError(f"--checks is one of {', '.join(MODES)}, not {mode!r}")
    if name in _ALIAS_OF and name in NEXT:
        return enabled(_ALIAS_OF[name], mode)
    if mode == "next":
        return True
    if name in NEXT:
        return False
    return mode == "default" or name not in PROMOTED or _release(PROMOTED[name]) <= _release(mode)


def only_enabled(finding_set, mode: str = "default"):
    """The findings that enter the verdict under this mode, in their order."""
    from courant.diagnosis.findings import FindingSet

    if mode == "next" or (mode == "default" and not NEXT):
        enabled("", mode)                     # still refuse an unknown mode
        return finding_set
    return FindingSet([f for f in finding_set if enabled(f.id, mode)])


#: The distribution Courant is released as: the wheel the release workflow builds and signs
#: (`pyproject.toml`'s `name`), on PyPI as `courant-dev`.
DISTRIBUTION = "courant-dev"


class NotARelease(ValueError):
    """This build is not a released wheel's code, so it cannot name the check set a SilentBench
    version 2 round pins (TRD SB-27): a development version, or a `courant` whose files are not
    the wheel's (an editable install or a source checkout with no release wheel named, a file
    changed, a file the wheel does not hold)."""


#: The environment variable naming a released wheel (`courant_dev-X.Y.Z-py3-none-any.whl`) whose
#: code a source checkout at that release is: the identity the checkout judges with is then the
#: wheel's, once every file the wheel holds is shown to be the checkout's (`wheel_sha256`). The
#: private SilentBench harness runs from the repository, which the public wheel leaves out, so a
#: round is drawn, judged and scored from a checkout at the release with this set (the review of
#: 0.8.0, C2).
RELEASE_WHEEL = "COURANT_RELEASE_WHEEL"


def check_set_sha256(mode: str, courant: str, names, wheel: str, harness: str) -> str:
    """SHA-256 of a check set's identity: the canonical JSON (sorted keys, no spaces) of
    `{courant, harness, mode, names, wheel}`. The one hash `check_set` gives and a pinned check
    set is held to."""
    import hashlib
    import json

    body = {"courant": courant, "harness": harness, "mode": mode, "names": list(names),
            "wheel": wheel}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"))
                          .encode()).hexdigest()


def _record_digest(path: Path) -> str:
    """A file's SHA-256 as a wheel's RECORD writes it: `sha256=` and the urlsafe base64 of the
    digest, unpadded (PEP 376, PEP 427)."""
    import base64
    import hashlib

    digest = hashlib.sha256(path.read_bytes()).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _normal(name: str) -> str:
    import re

    return re.sub(r"[-_.]+", "-", name).lower()


def _wheel_file(wheel: str | os.PathLike[str]) -> tuple[dict[str, str], str]:
    """The `courant/` lines of a wheel file's RECORD ({path: `sha256=` digest}, compiled files
    and `__pycache__` left out) and the version its METADATA names, once it names
    `courant-dev`. NotARelease when the wheel cannot be read or is not courant-dev's."""
    import csv
    import io
    import zipfile
    from email.parser import Parser

    name = os.path.basename(os.fspath(wheel))
    try:
        with zipfile.ZipFile(wheel) as z:
            records = [n for n in z.namelist()
                       if n.count("/") == 1 and n.endswith(".dist-info/RECORD")]
            if len(records) != 1:
                raise NotARelease(f"the wheel {name} holds {len(records)} RECORD files, not 1")
            info = records[0][: -len("RECORD")]
            record = z.read(records[0]).decode()
            meta = Parser().parsestr(z.read(info + "METADATA").decode())
    except (OSError, KeyError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        raise NotARelease(f"the wheel {name} cannot be read ({type(exc).__name__})") from None
    if _normal(str(meta.get("Name", ""))) != DISTRIBUTION:
        raise NotARelease(f"the wheel {name} is not a {DISTRIBUTION} wheel")
    entries: dict[str, str] = {}
    for row in csv.reader(io.StringIO(record)):
        if not row or not row[0].startswith("courant/"):
            continue
        parts = row[0].split("/")
        if "__pycache__" in parts or row[0].endswith(".pyc"):
            continue
        if len(row) < 2 or not row[1].startswith("sha256="):
            raise NotARelease(f"the wheel {name}'s RECORD gives {row[0]} no SHA-256")
        entries[row[0]] = row[1]
    return entries, str(meta.get("Version", ""))


def _installed(package: Path) -> tuple[dict[str, str], str, Path, str]:
    """The installed `courant-dev`'s `courant/` RECORD lines, its version, the directory its
    paths are relative to, and how to name it; NotARelease when none is installed or the
    `courant` imported is not the one it installed (a source checkout, an editable install: its
    RECORD lists a path hook, not the package)."""
    import importlib.metadata as md

    try:
        dist = md.distribution(DISTRIBUTION)
    except md.PackageNotFoundError:
        raise NotARelease(f"no {DISTRIBUTION} distribution is installed and {RELEASE_WHEEL} "
                          f"names no wheel: `courant` is imported from {package}, not from a "
                          "released wheel") from None
    entries = {}
    for f in dist.files or ():
        parts = f.parts
        if not parts or parts[0] != "courant" or "__pycache__" in parts or f.suffix == ".pyc":
            continue
        if f.hash is None or f.hash.mode != "sha256":
            raise NotARelease(f"{DISTRIBUTION}'s RECORD gives {f.as_posix()} no SHA-256")
        entries[f.as_posix()] = f"sha256={f.hash.value}"
    installed = Path(dist.locate_file("courant")).resolve()
    if not entries or installed != package:
        raise NotARelease(f"`courant` is imported from {package}, not from the files the "
                          f"installed {DISTRIBUTION} {dist.version} wheel holds (a source "
                          f"checkout or an editable install; from a checkout at a release, "
                          f"{RELEASE_WHEEL} names that release's wheel)")
    return (entries, str(dist.version), Path(dist.locate_file("")).resolve(),
            f"the installed {DISTRIBUTION} {dist.version} wheel")


def wheel_sha256(wheel: str | os.PathLike[str] | None = None) -> str:
    """The identity of the released wheel whose code this `courant` package is: SHA-256 of the
    `courant/` lines of the wheel's RECORD (PEP 376, PEP 427), each as its path, a NUL, its
    `sha256=` digest and a newline, in sorted path order.

    The wheel is `wheel`, else the one `COURANT_RELEASE_WHEEL` names (`RELEASE_WHEEL`), else
    the installed `courant-dev` distribution the `courant` imported came from. Those lines are
    the wheel's own: an installer copies each file and records the digest the wheel's RECORD
    gives it (pip checks it when installing), so a wheel file and every installation of it give
    the same identity, and a wheel with any file of the package changed gives another. The
    RECORD file's own bytes are not used: an installer adds lines of its own to it (the console
    scripts, whose first line names the installing interpreter's path; compiled `.pyc` files
    with no digest; `INSTALLER`, `REQUESTED`, `direct_url.json`), so two installations of one
    wheel differ there. Compiled files are left out for the same reason.

    It is the identity of the code that judges, the `courant` imported, only while its files are
    the wheel's: each `courant/` file the RECORD lists is read from the imported package and held
    to its digest, and any other file in a directory the wheel ships is refused, whatever its
    suffix (a sourceless `.pyc` or an extension module beside a module would be imported in its
    place; `__pycache__` and dot names aside). A top-level package of `courant/` the wheel does
    not ship at all (the private SilentBench harness and the other
    packages `pyproject.toml` leaves out) is not part of the identity and is allowed beside it,
    unless it has the name of a module the wheel ships. So a source checkout at a release,
    with that release's wheel named, judges with the wheel's identity, and can import the
    harness the public wheel leaves out (the review of 0.8.0, C2). NotARelease when no wheel
    is named or installed, the wheel names another version than this `courant`, the `courant`
    imported is not the installed one's (a source checkout, an editable install), or a file is
    not the wheel's."""
    import hashlib

    import courant

    package, entries, version, root, label = _record_of(wheel)
    if not entries:
        raise NotARelease(f"{label} lists no file of the `courant` package")
    if version != courant.__version__:
        raise NotARelease(f"{label} is {DISTRIBUTION} {version}, and the `courant` imported "
                          f"is {courant.__version__}")
    for rel, digest in entries.items():
        path = root / rel
        if not path.is_file() or _record_digest(path) != digest:
            raise NotARelease(f"{rel} is not the file {label} holds")
    shipped = _shipped(entries)
    for path in sorted(package.rglob("*")):
        parts = path.relative_to(package).parts
        if "__pycache__" in parts or any(p.startswith(".") for p in parts) or path.is_dir():
            continue
        rel = "courant/" + "/".join(parts)
        if rel in entries or (len(parts) > 1 and parts[0] not in shipped):
            continue
        raise NotARelease(f"{rel} is not in {label}'s RECORD")
    h = hashlib.sha256()
    for rel in sorted(entries):
        h.update(rel.encode() + b"\0" + entries[rel].encode() + b"\n")
    return h.hexdigest()


def _record_of(wheel):
    """(the imported `courant` package's directory, the wheel's `courant/` RECORD lines, its
    version, the directory its paths are relative to, how to name it): the wheel `wheel`, else
    the one `COURANT_RELEASE_WHEEL` names, else the installed `courant-dev`."""
    import courant

    package = Path(courant.__file__).resolve().parent
    wheel = wheel if wheel is not None else (os.environ.get(RELEASE_WHEEL) or None)
    if wheel is not None:
        entries, version = _wheel_file(wheel)
        return (package, entries, version, package.parent,
                f"the wheel {os.path.basename(os.fspath(wheel))}")
    entries, version, root, label = _installed(package)
    return package, entries, version, root, label


def _shipped(entries) -> set[str]:
    """The top-level names the wheel ships under `courant/`: its subpackages, and its modules by
    name, so a directory the wheel does not ship cannot stand in for a module it does."""
    return {rel.split("/")[1] if rel.count("/") > 1 else Path(rel).stem for rel in entries}


def harness_sha256(wheel: str | os.PathLike[str] | None = None) -> str:
    """The identity of the code beside the wheel's: SHA-256 of every file under each top-level
    package of the imported `courant/` that the wheel does not ship (the private SilentBench
    harness, the re-solver, the certification harness, an `extensions` package the CLI imports,
    whichever are present), each as its path, a NUL, the SHA-256 of its bytes and a newline, in
    sorted path order; `__pycache__` and dot names aside. Of an installed public wheel, which
    holds none, the hash of nothing. `wheel_sha256` refuses any unlisted file inside what the
    wheel ships; this pins what lies outside it, so editing the harness that draws, judges and
    scores a round, or adding a package beside it, changes the check set a round pins (the
    second review of 0.8.0, C3, C4). The wheel is found as `wheel_sha256` finds it."""
    import hashlib

    package, entries, _, _, _ = _record_of(wheel)
    shipped = _shipped(entries)
    h = hashlib.sha256()
    for path in sorted(package.rglob("*")):
        parts = path.relative_to(package).parts
        if (len(parts) < 2 or parts[0] in shipped or "__pycache__" in parts
                or any(p.startswith(".") for p in parts) or not path.is_file()):
            continue
        rel = "courant/" + "/".join(parts)
        h.update(rel.encode() + b"\0" + hashlib.sha256(path.read_bytes()).hexdigest().encode()
                 + b"\n")
    return h.hexdigest()


def check_set(mode: str) -> dict:
    """The identity of the check set `mode` runs on this build: the mode, the released Courant
    version, the names in `NEXT` the mode turns on, sorted (none under the default), and the
    released wheel whose code the `courant` imported is (`wheel_sha256`: the installed wheel, or
    the wheel `COURANT_RELEASE_WHEEL` names for a checkout at that release), the code beside
    it that the wheel does not ship (`harness_sha256`: the private harness), with their SHA-256
    (`check_set_sha256`). A SilentBench version 2 round's commitment pins it, so neither a later
    release, which may move a name into or out of `NEXT` or change what a check does, nor
    another build of the same version can judge a committed round again unseen; judging or
    scoring it later means running that wheel's code (S, 25 Nov 2026; TRD SB-27). An unknown
    mode is refused (ValueError); a development version, or a `courant` whose files are not a
    released wheel's, is refused (NotARelease): it names no release a round can be pinned to."""
    from courant import __version__
    from courant.release import ReleaseError, is_release

    enabled("", mode)                         # refuse an unknown mode, whatever NEXT holds
    names = sorted(n for n in NEXT if enabled(n, mode))
    try:
        released = is_release(__version__)
    except ReleaseError:
        released = False
    if not released:
        raise NotARelease(f"Courant {__version__} is a development build, not a release: a "
                          "SilentBench version 2 round is drawn, judged and scored only by a "
                          "released wheel, installed")
    wheel = wheel_sha256()
    harness = harness_sha256()
    return {"mode": mode, "courant": __version__, "names": names, "wheel": wheel,
            "harness": harness,
            "sha256": check_set_sha256(mode, __version__, names, wheel, harness)}


__all__ = ["DISTRIBUTION", "MODES", "NEXT", "PROMOTED", "REGIONS_WHOLE", "RELEASE_WHEEL",
           "NotARelease", "check_set", "check_set_sha256", "enabled", "harness_sha256",
           "only_enabled", "wheel_sha256"]
