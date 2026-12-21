# The codes a Courant verdict cites

Generated from the registry `courant explain CODE` prints, 117 entries. Each says what the code means, what to change and what is not checked. This page is the registry of the release it ships with; `courant explain CODE` prints the entry of the Courant you have installed.

## Findings (reason codes the checkers raise)

### `bc.overconstrained`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A patch fixes both the pressure the solver solves and the velocity, so the pressure-velocity coupling is over-constrained.

**What to change.** Fix only one of pressure and velocity on the patch named in 0/ (a fixed velocity with a zeroGradient pressure, or the reverse), and re-run the case.

**Not checked.** A law: it decides only where it holds, which is an incompressible or subsonic flow (a supersonic inlet rightly fixes both); the checker does not test this condition today.

### `bounding.<field>`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A field was still being clipped late in the solve.

**What to change.** Use a bounded convection scheme for the field named in system/fvSchemes, check its initial and boundary values in 0/, and re-run the case.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `bounding.<field>.startup`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A field was clipped only while the solve settled from its initial field (always INFO).

**What to change.** Nothing needs to change while the clipping stays at the start; to remove it, start the field named from values closer to the flow's in 0/.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured. It enters no verdict today.

### `case.unread_value`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A value the case writes through a macro, an include or a #calc was not read as the solver read it.

**What to change.** Write the value named directly in its dictionary, in place of the macro, include or #calc, then re-verify.

**Not checked.** Courant's own reading, not the run: it names what was not read and never decides the verdict.

### `case.unreadable_dict`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A case dictionary could not be parsed.

**What to change.** Correct the dictionary named until it parses, then re-verify.

**Not checked.** Courant's own reading, not the run: it names what was not read and never decides the verdict.

### `cfl.absurd_at_start`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** The first Courant number the checks read is above 5. On an adaptive run it was computed after the step was cut (setInitialDeltaT.H's pre-loop line is overwritten before the first `Time =`, in both modes, as in 0.7.1), so the initial field is judged only on a fixed-step run: a known gap, P-INITIAL-FIELD-BOUND.

**What to change.** Start from a smaller deltaT in system/controlDict, or check that the start velocity in 0/U is the one intended, and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `cfl.climbing`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** On a step that is not adapted, the Courant number rose past three times its first reading and past the stability limit of 1, and stayed above it over the final fifth of the run (WARN; INFO if it came back down).

**What to change.** Let the time step fall as the flow speeds up (adjustTimeStep yes with a maxCo in system/controlDict), or set a smaller deltaT, then re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `cfl.max`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** @own (the case's own criterion: its residualControl tolerance, or its maxCo with the controller's slack): The Courant number, over the final fifth of the run, stayed above the case's own maxCo times the controller's slack of 1.35.
@default (Courant's own bar where the case declares none it can be held to: the flat residual target 1e-3, or the textbook Courant limit of 1): The Courant number, over the final fifth of the run, stayed above the stability limit of 1, or 1.35 where a declared maxCo above 1 has one outer corrector.

**What to change.** Lower the Courant number: a smaller deltaT, or adjustTimeStep yes with a maxCo the case meets, in system/controlDict, then re-run.

**Not checked.** @own: A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.
@default: A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `conformance.<item>`

*finding*. Source: `courant/verify/pipeline.py`.

**Means.** A value the task specification names does not match the case (VER-5.7).

**What to change.** Set the value each reason names to the value the specification asks for, in the case file it names, and re-run the case.

**Not checked.** A contract: it decides only where it holds, which is a specification is given; one a model extracted and nobody confirmed gives insufficient, never reject (VER-5.12).

### `conformance.qoi.<item>`

*finding*. Source: `courant/verify/pipeline.py`.

**Means.** A quantity of interest the run wrote lies outside the reference the task specification declares (SPEC-14, VER-5.7).

**What to change.** Review the mesh, the model and the convergence of the run whose quantity of interest each reason names, never the files the run wrote, and re-run the case.

**Not checked.** A contract: it decides only where it holds, which is a specification that declares the quantity, locked before the run and matching its lock, under --checks next (`spec.qoi`); the quantity read from this run's postProcessing/ output.

### `conformance.spec_changed`

*finding*. Source: `courant/verify/pipeline.py`.

**Means.** The specification is not the one locked before the run (VER-5.8).

**What to change.** Verify against the specification that was locked before the run, or lock this one and re-run the case.

**Not checked.** A contract: it decides only where it holds, which is a specification and a locked hash are given.

### `conformance.spec_invalid`

*finding*. Source: `courant/verify/pipeline.py`.

**Means.** The specification is impossible in itself (SPEC-9, VER-5.11).

**What to change.** Correct the task specification so that a case can meet it, lock it again, and re-verify.

**Not checked.** A contract: it decides only where it holds, which is a specification is given.

### `crash.decomp_mismatch`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** The solver crashed because the decomposition did not match the processor directories.

**What to change.** Decompose the case again so that system/decomposeParDict's numberOfSubdomains and the processor* directories agree, and re-run it with as many ranks.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

### `crash.fatal`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** The solver crashed and no known fatal signature names why.

**What to change.** Read the fatal error the solver printed in its log, correct the case where it points, and re-run it.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

### `crash.missing_dict`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** The solver crashed on a dictionary entry or file it needed and did not find.

**What to change.** Add to the case the dictionary, entry or field file the fatal error names, and re-run it.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

### `crash.negative_volume`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** The mesher or solver crashed on a cell of zero or negative volume (an inside-out block).

**What to change.** Correct the mesh where a cell is inside out (the vertex order of the block in system/blockMeshDict, or the mesher's settings), check it with checkMesh, and re-run.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

### `flow.reversed_outflow`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** The log reports reverse flow at a boundary 5 times or more.

**What to change.** Move the outlet further downstream, or give it a condition that takes backflow (inletOutlet), and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `initial_field.bound`

*finding*. Source: `courant/verification/initial_field.py`.

**Means.** On a run that adjusts its time step, the largest |U| of the starting field the solver read is above 10 times the largest speed the case imposes on its boundary (its fixed and freestream velocities, the speed its fixed pressures can drive); CRITICAL past 100 times. Behind --checks next (TRD VER-31).

**What to change.** Check the starting velocity in 0/U (or the start time's U) against the case's inlet and freestream speeds, correct the internal field to the one intended, and re-run.

**Not checked.** A rule of practice with no committed measurement of its threshold.

### `mesh.aspect_ratio`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** The maximum cell aspect ratio is above 1000.

**What to change.** Grade the mesh so its cells are less stretched where the aspect ratio is highest, then re-run the case.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `mesh.negative_volume`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** checkMesh found cells of negative volume.

**What to change.** Correct the mesh until checkMesh reports no cell of negative volume, then re-run the case.

**Not checked.** A law: it decides only where it holds, which is every mesh: a finite-volume cell has positive volume.

### `mesh.non_orthogonality`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** checkMesh's maximum non-orthogonality is above 70 degrees.

**What to change.** Improve the mesh where checkMesh reports the high non-orthogonality, or add non-orthogonal correctors and a limited laplacian scheme, and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `mesh.skewness`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** checkMesh's maximum skewness, on faces with an area, is above 4.

**What to change.** Improve the mesh where checkMesh reports skewed faces, then re-run the case.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `physics.laminar_regime`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A laminar model on a flow heated from below whose Rayleigh number is above 1e9, on a mesh too coarse to resolve it directly.

**What to change.** Model the turbulence (a RAS or LES model in the case), or refine the mesh enough to resolve the flow at its Rayleigh number, and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (certification/RESULTS.json); outside that domain its threshold is not measured.

### `physics.laminar_unstable`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A laminar model whose solve terminated, never reached the flat residual target or oscillated, with the Courant number within its limit.

**What to change.** Check whether the flow is turbulent at its Reynolds number; if it is, model the turbulence (a RAS or LES model in the case) or resolve it on a finer mesh, and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `physics.nu`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A kinematic viscosity the solver reads is outside [1e-8, 1e-2] m^2/s.

**What to change.** Correct the kinematic viscosity in the case's transport or thermophysical properties, in m^2/s, and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `residual.growth`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A field's log-residual grew with a positive slope (soft divergence).

**What to change.** Damp the solve (lower relaxation factors, or a smaller time step) or correct the setup of the field whose residual grows, and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `residual.nan`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A field's residual became NaN or infinite.

**What to change.** Find the step where the residual first became NaN or infinite in the log, correct the case's time step, schemes or boundary conditions there, and re-run it.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

### `residual.not_converged`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** @own (the case's own criterion: its residualControl tolerance, or its maxCo with the controller's slack): Some field held to its own residualControl tolerance, certainly read and setting its bar, did not meet it, whichever field decides the sentence.
@default (Courant's own bar where the case declares none it can be held to: the flat residual target 1e-3, or the textbook Courant limit of 1): The worst final residual is above the flat target of 1e-3 on a run that marches to a steady state.
@steady (a steady solve (the fingerprint's time march `steady`) held to the flat residual target: a law there, because an unconverged steady solve has no answer (TRD APL-3, amended by S, 25 Nov 2026)): The worst final residual of a steady solve is above the flat target of 1e-3: an unconverged steady solve has no answer.

**What to change.** Run the case longer (a later endTime) or improve its convergence (relaxation factors, mesh, linear solver settings) until each field meets its bar, then re-verify.

**Not checked.** @own: A contract: it decides only where it holds, which is a solver that stops the run on residualControl: `simpleControl::loop`, or any other solver only where APL-8's generated table (T-SOLVER-TABLES-2) says its residualControl ends the run (a PIMPLE or local-time-stepping run's controls its outer correctors); the field's tolerance read certainly, not through a keyword the matcher does not evaluate; and setting its bar: under next (VER-16c) a tolerance below 1e-3 is floored to the flat 1e-3, and that field is @default, its tolerance a note and never a reason; the bar is capped at 1e-2.
@default: A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.
@steady: A law: it decides only where it holds, which is a steady solve: the fingerprint's `time_marching` is `steady` (APL-2, the fact the coverage prints as "time marching steady"; `applicability._steady`), inside the measured envelope or outside it. Not a pseudo-steady march, local time stepping, a transient run or an unread march, where the flat bar is @default, a rule of practice.

### `residual.plateau`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A monitored residual sat flat above the convergence criterion.

**What to change.** Improve the solve where the residual sits flat (the mesh quality, the relaxation factors, the linear solver settings) and re-run until it meets its bar.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `residual.stalled`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** Every field met its bar but the history stalled under heavy under-relaxation.

**What to change.** Relax the case less heavily (relaxationFactors in system/fvSolution), re-run, and check that the residuals still fall.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `run.crash`

*finding*. Source: `courant/verify/pipeline.py`.

**Means.** The solver did not complete: a fatal error, a signal or a non-zero exit code given with the log.

**What to change.** Read the fatal error the solver printed in its log, correct the case where it points, and re-run it.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

### `run.divergence`

*finding*. Source: `courant/verify/pipeline.py`.

**Means.** A field's residual became NaN or infinite.

**What to change.** Find the step where the residual first became NaN or infinite in the log, correct the case's time step, schemes or boundary conditions there, and re-run it.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

### `scheme.fixed_dt`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A fixed step on a solver that can adapt it, with adjustTimeStep written off (always INFO).

**What to change.** Write adjustTimeStep yes with a maxCo in system/controlDict so the solver adapts its step, or keep the fixed step where it is meant.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured. It enters no verdict today.

### `scheme.relaxation`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A steady run's relaxation factor is 1 or above: no damping left.

**What to change.** Set the relaxation factor named below 1 in system/fvSolution, and re-run the case.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `scheme.unbounded_div`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** An unbounded convection scheme on a transported field, with a symptom in the run.

**What to change.** Use a bounded convection scheme for the transported field named in system/fvSchemes (bounded Gauss with a limited or upwind interpolation), and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `solver.loose_tolerance`

*finding*. Source: `courant/diagnosis/checkers.py`.

**Means.** A linear solver the run used stops at a tolerance above 1e-4 or a relTol above 0.2.

**What to change.** Tighten the linear solver's tolerance and relTol in system/fvSolution to the bars the reason names, and re-run.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

## Checks (verification and field checks)

### `bounds.phase_fraction`

*check*. Source: `courant/verification/checks.py`.

**Means.** No number a prescribed flow's log prints of the phase fraction it advects is NaN or infinite (MAJOR otherwise).

**What to change.** Find the first step where the log prints the phase fraction as nan or inf, correct its initial and boundary values or the time step (maxAlphaCo in system/controlDict), and re-run the case.

**Not checked.** A law: it decides only where it holds, which is a run whose flow is prescribed, so the advection is its whole solve (TRD VER-30, `reading.prescribed_flow`: the solver's own loop skips its momentum and pressure solve on a switch the case writes on, read from the generated solver tables, and no step of the log solves its pressure or velocity), and the steps of any other run of such a solver whose log shows them frozen (no residual of its pressure or velocity, whatever the switch reads at the end: `reading.frozen_phase_fraction`), under reader.prescribed_flow, by default from 1.1.0. A phase fraction is a volume share, finite by its definition: every number on the lines the generated table for the run's pair says the solver prints (`solvers.phase_fraction_printed`: the Phase-1 line's domain fraction, Min and Max; isoAdvection's bounding line's min and max; each such line of every step, one per subcycle where the advection subcycles, but a Phase-1 line the log shows to be an implicit predictor's print, whose nearest earlier line is a linear solver's residual of the field it names: `reading.phase_fraction`), each read by a strict reader (a number it does not read is not read, never finite: the reading check owes its line). Nothing else is this law's: a printed value outside [0, 1] is judged by no measured rule, so the reading check owes it (`reading.phase_fraction_out_of_bounds`: never an accept, never a reject; a law-based reject on a clipped run waits for a measurement).

### `bounds.phase_fraction_overshoot`

*check*. Source: `courant/verification/checks.py`.

**Means.** The phase fraction isoAdvection advects on a prescribed flow strays outside [0, 1] before any clipping (its bounding line, isoAdvectionTemplates.C:457) by more than 1e-2 (MINOR at most: an advisory).

**What to change.** Find the step where the phase fraction overshoots [0, 1] before clipping, lower maxAlphaCo in system/controlDict or raise nAlphaBounds in the alpha entry of system/fvSolution, and re-run the case.

**Not checked.** A rule of practice with no committed measurement of its threshold.

### `bounds.plausibility`

*check*. Source: `courant/verification/checks.py`.

**Means.** No solution field holds NaN or infinity, and k, epsilon, omega and T are not negative.

**What to change.** Find the field that holds NaN, infinity or a negative value where it must be positive, correct its initial and boundary values or the time step, and re-run the case.

**Not checked.** A law: it decides only where it holds, which is every run that wrote these fields; T in kelvin; under next a minimum within round-off of the field's range is not negative (VPA-CHK-2).

### `bounds.turbulence`

*check*. Source: `courant/verification/checks.py`.

**Means.** k, epsilon, omega or nut went negative and was clipped 10 times or more, still late in the solve.

**What to change.** Use bounded schemes for the turbulence fields in system/fvSchemes, check their start and inlet values (k, epsilon, omega, nut) in 0/, and re-run the case.

**Not checked.** A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `completion.crash`

*check*. Source: `courant/verification/checks.py`.

**Means.** The run did not complete without crashing.

**What to change.** Read the fatal error the solver printed in its log, correct the case where it points, and re-run it.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

### `conservation.continuity`

*check*. Source: `courant/verification/checks.py`.

**Means.** The cumulative continuity error the log prints is finite; its size is reported and not graded (dimensional and cumulative).

**What to change.** Find the step where the log's continuity error stops being finite, correct the time step or the pressure solver's settings in the case, and re-run it.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none (it decides only on a non-finite number, which no mass source makes; so it needs no source condition, unlike the balances below).

### `conservation.energy`

*check*. Source: `courant/verification/checks.py`.

**Means.** A steady run's net wall heat flux is within 1e-3 of the heat in (MAJOR past 1e-2).

**What to change.** Check the case's thermal boundary conditions, run it until the wall heat flux balances the heat in, and re-verify.

**Not checked.** A law: it decides only where it holds, which is a steady run whose wallHeatFlux function object wrote its integrals, each judged region closed to flow; with no heat source the walls do not carry: fvOptions or fvModels, an MRF zone or SRF frame, a radiation model (the heat reader skips those, `_heat_reader._source_or_radiation`), or a reaction or combustion heat release, phase change, or a Lagrangian cloud's heat exchange, which the checker does not test today, so T-APPLIES-1 must; behind --checks next (conservation.energy.wallheatflux).

### `conservation.mass_flux`

*check*. Source: `courant/verification/checks.py`.

**Means.** The net flux through the domain's boundary is within 1e-3 of the flux into it (MAJOR past 1e-2).

**What to change.** Check that the case's inlet and outlet conditions carry the flux they should, run it until its boundary flux balances, and re-verify.

**Not checked.** A law: it decides only where it holds, which is a run that must balance: steady, or a solver that keeps the volume flux divergence-free, on a fixed domain whose phi was read (`_balance_not_owed` skips every other run); with no mass source the boundary does not carry: a mass, volume or phase-change source in fvOptions or fvModels (the field reader skips those, `_fluid_reader._flux_sources`), or a solver whose Lagrangian cloud exchanges mass with the flow, which the checker does not test today, so T-APPLIES-1 must; not established across cyclicACMI or a moving mesh.

### `convergence.residual`

*check*. Source: `courant/verification/checks.py`.

**Means.** @own (the case's own criterion: its residualControl tolerance, or its maxCo with the controller's slack): Some field held to its own residualControl tolerance, certainly read and setting its bar, did not meet it (MINOR, MAJOR past 1e-2).
@default (Courant's own bar where the case declares none it can be held to: the flat residual target 1e-3, or the textbook Courant limit of 1): Every field's final residual is within the flat target of 1e-3; MAJOR past 1e-2.
@absurd (a time-accurate run whose peak Courant number is above COURANT_ABSURD (1e4)): The peak Courant number of a time-accurate run is above COURANT_ABSURD (1e4): no solution with a meaning crosses ten thousand cells in a step, whatever its residuals say.
@steady (a steady solve (the fingerprint's time march `steady`) held to the flat residual target: a law there, because an unconverged steady solve has no answer (TRD APL-3, amended by S, 25 Nov 2026)): A steady solve's every field's final residual is within the flat target of 1e-3; MAJOR past 1e-2: an unconverged steady solve has no answer.
@stability (a time-accurate run judged on stability (climbing, or the Courant number settled above its limit) rather than on a residual bar): A time-accurate run's residuals did not climb, and its Courant number settled within its limit (own maxCo with the slack, or 1); a residual gone NaN or infinite is the laws stability.divergence and run.divergence.

**What to change.** Run the case longer (a later endTime) or improve its convergence (relaxation factors, mesh, linear solver settings) until each field meets its bar, then re-verify.

**Not checked.** @own: A contract: it decides only where it holds, which is a solver that stops the run on residualControl: `simpleControl::loop`, or any other solver only where APL-8's generated table (T-SOLVER-TABLES-2) says its residualControl ends the run (a PIMPLE or local-time-stepping run's controls its outer correctors); the field's tolerance read certainly, not through a keyword the matcher does not evaluate; and setting its bar: under next (VER-16c) a tolerance below 1e-3 is floored to the flat 1e-3, and that field is @default, its tolerance a note and never a reason; the bar is capped at 1e-2.
@default: A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.
@absurd: A law: it decides only where it holds, which is a time-accurate run (`judged_on_the_bar` False): not a steady solve, not local time stepping; a pseudo-steady march under outer correctors with residualControl (APL-2's `pseudo_steady`) is held to it unless it reached a steady state, every flow field's last first-solve residual within its steady bar (`applicability._absurd`, `_march_reached_steady`: writing a residualControl it never meets silences nothing; RM-39's angledDuct converged and is outside); and a run with its case read: with none the check takes the residual bar and the number is not asked.
@steady: A law: it decides only where it holds, which is a steady solve: the fingerprint's `time_marching` is `steady` (APL-2, the fact the coverage prints as "time marching steady"; `applicability._steady`), inside the measured envelope or outside it. Not a pseudo-steady march, local time stepping, a transient run or an unread march, where the flat bar is @default, a rule of practice.
@stability: A rule of practice, measured in the seven certification families (RRD RM-35 v2, certification/RESULTS.json); outside that domain its threshold is not measured.

### `field.bounded.<field>`

*check*. Source: `the field checks`.

**Means.** A bounded field stays in its physical bounds: k, epsilon and nut not negative, omega and T positive, a phase fraction in [0, 1].

**What to change.** Use a bounded convection scheme for the field named in system/fvSchemes, check its initial and boundary values in 0/, and re-run the case.

**Not checked.** A law: it decides only where it holds, which is every run that wrote the field. It enters no verdict today: no verdict path calls the field checks.

### `field.mass_imbalance`

*check*. Source: `the field checks`.

**Means.** Per-cell net volume flux, at the 99th percentile, is within 1e-3 of the cell's total flux.

**What to change.** Tighten the pressure solver's tolerance or add non-orthogonal correctors in system/fvSolution, run until each cell's flux balances, and re-verify.

**Not checked.** A law: it decides only where it holds, which is an incompressible flow (a divergence-free velocity) with no mass source (fvOptions, fvModels, phase change, a Lagrangian cloud's evaporation); its thresholds are provisional (RRD RM-04 not run). It enters no verdict today: no verdict path calls the field checks.

### `field.wall_no_slip`

*check*. Source: `the field checks`.

**Means.** The velocity on a wall is zero to within 1% of the reference speed.

**What to change.** Give the wall named a zero velocity (noSlip) in 0/U, or a patch type other than wall if it is not a wall, and re-run the case.

**Not checked.** A law: it decides only where it holds, which is a static no-slip wall; a moving or slip wall does not hold it; thresholds provisional (RRD RM-04 not run). It enters no verdict today: no verdict path calls the field checks.

### `fields.unread`

*check*. Source: `courant/verification/checks.py`.

**Means.** A solution field at the time judged exists and was not read, or was read on some ranks only (MINOR: caps the grade at B, never rejects).

**What to change.** Leave the field files at the time judged complete and readable (written whole, ASCII or binary as written, reconstructed with reconstructPar), then re-verify.

**Not checked.** Courant's own reading, not the run: it names what was not read and never decides the verdict.

### `nearwall.yplus`

*check*. Source: `courant/verification/checks.py`.

**Means.** y+ on each wall patch suits that patch's own wall treatment (a band only where the treatment's source documents one: nutLowReWallFunction's viscous sublayer, up to the solver's yPlusLam) and agrees with the run's own yPlus output.

**What to change.** Size the cells next to the walls so that y+ suits the wall treatment the case uses, and re-run.

**Not checked.** A rule of practice with no committed measurement of its threshold.

### `regime.reynolds`

*check*. Source: `courant/verification/checks.py`.

**Means.** A laminar model is not used above Re 2300, nor a turbulence model below Re 1000.

**What to change.** Match the flow model to the flow's Reynolds number (a turbulence model above the laminar range, laminar below it), and re-run.

**Not checked.** A rule of practice with no committed measurement of its threshold.

### `stability.divergence`

*check*. Source: `courant/verification/checks.py`.

**Means.** No residual became NaN or infinite.

**What to change.** Find the step where the residual first became NaN or infinite in the log, correct the case's time step, schemes or boundary conditions there, and re-run it.

**Not checked.** A law: it decides only where it holds, which is every run: a sound run has none.

## Insufficient codes

### `insufficient.answer_unsettled`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The answer this run monitored is not shown settled, so the run cannot be accepted yet.

**What to change.** The answer this run monitored had not settled (see 'Not checked'): run the case further, or tighten its residualControl, until each quantity named stops moving within its tolerance, then re-verify.

**Not checked.** Whether the answer the run monitored is right once it settles: each criterion named (CONV-15, behind --checks next) found it still moving, or its iterative error above its tolerance. Every sample was read, and the run's own evidence gave no reject. Read: the monitored quantities' series in postProcessing/ the convergence block read, by settling criteria, each its own switch: MSER-5, the trailing window's change, the autocorrelation tests, an Eca-Hoekstra iterative-error estimate against the monitor's own tolerance (CONV-15).

### `insufficient.collated_decomposition`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The case holds a collated decomposition (processors<N>/, written with -fileHandler collated) and no processor<N>/ rank directory, which Courant does not read, so the run would be judged on the case's root alone and is not accepted.

**What to change.** Reconstruct the case (reconstructPar), or decompose it with one processor<N>/ directory per rank, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_COLLATED_ACTION).

**Not checked.** The run's ranks: a collated decomposition is not read, so the run is not judged on the case's root alone. The run's own evidence that was read gave no reject. Read: the case directory's listing, by a collated decomposition (processors<N>/) with no processor<N>/ rank directory beside it (VER-26).

### `insufficient.dictionary_unread`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** A case dictionary the verdict reads exists and could not be read, so the checks that read it were not run and the run is not accepted.

**What to change.** Correct each dictionary 'Not checked' names until it can be opened and parses, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_DICTIONARY_ACTION).

**Not checked.** What the dictionaries named set, and every check that reads them: they exist and could not be read. The run's own evidence that was read gave no reject. Read: the case dictionaries the verdict reads (system/, constant/, 0/), by case reader: each dictionary that exists, opened and parsed; one that could not be is named (VER-27).

### `insufficient.log_over_limit`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The log is longer than the most Courant reads of one log, so its end was not read: whether the run finished, failed or is still running is not judged.

**What to change.** Courant read only the head of this log (see 'Not checked'), so the run's end was not judged: verify the one run again with courant verify --log-read-limit above the log's size and a --timeout to match (the reading takes minutes per GiB), on a machine with the memory for it (the verdict then states the limit it was read with; courant gate and --batch read with the default only), or check the end of the log by hand, or re-run the case writing less to its log.

**Not checked.** The run after the lines read, and its end: the log is longer than the most Courant reads of one log. A fatal signature or a non-finite residual in the lines read, or a nonzero exit code given, would have rejected it first. Read: solver log, by log reader: the log's length against the most Courant reads of one log (ingest.LOG_READ_LIMIT); read to the last whole line within it, and an End, or an exit code of 0, in what was read not taken for the run's end.

### `insufficient.no_output`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** No solver output was recognised in the log.

**What to change.** Point Courant at the solver log (log.<solver>) of a completed or running case.

**Not checked.** Nothing about the run: no rule after VER-5.1 is asked. Read: solver log, by log parser: solver output markers.

### `insufficient.no_residuals`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The log contains no residual history.

**What to change.** Verify the log of a run whose solver printed its residuals: a run that solved at least one step.

**Not checked.** Whether the run converged: it has no residual history. A crash, a non-finite residual, a Trust Grade of C or D or a finding about the run would have rejected it first. Read: solver log, by log parser: numbered steps with initial residuals.

### `insufficient.no_time_markers`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The log's residuals carry no time step: no 'Time =' line was found, so which step the run reached, and that it ended, cannot be shown.

**What to change.** Verify the solver's own log, with its 'Time =' lines, not an extract of it.

**Not checked.** Which step the run reached, and that it ended: its residuals carry no time step. A crash, a non-finite residual, a Trust Grade of C or D or a finding about the run would have rejected it first. Read: solver log, by log parser: a 'Time =' line for each residual step.

### `insufficient.practice_unmeasured`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** No law of a sound run and none of the run's own criteria rejects it, but a rule of practice not measured on this kind of case found something, so the run is not accepted without a review.

**What to change.** A rule of practice not measured on this kind of case found something (see 'Not checked'): review each finding named against this case before using the result. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_PRACTICE_ACTION).

**Not checked.** Whether the rule of practice named is right about this run: its threshold was not measured on this kind of case, so it neither rejects nor accepts it. The laws of a sound run and the run's own criteria were judged and gave no reject. Read: the case's fingerprint and the measured envelope (courant/data/envelope.json), by applicability: a rule of practice outside its measured kinds, its finding named with its value and its bar (APL-3, APL-4).

### `insufficient.reading_incomplete`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** Courant's reading of this run is incomplete, so it cannot be accepted on what was read.

**What to change.** Courant did not read this run whole (see 'Not checked'): review it by hand against its own log and fields, or give Courant the files 'Not checked' names, and re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_next_action).

**Not checked.** What the reading check names as not read: the solver, a flow field's residual history, the time loop or its end, or the Courant number. The run's evidence that was read gave no reject. Read: solver log, the solver tables and system/fvSolution, by reading check: the solver, its pressure, velocity and energy residuals, the time loop and its end, the Courant number (APL-7).

### `insufficient.spec_extracted_mismatch`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** A value in an extracted specification that nobody confirmed does not match the case; an unconfirmed specification can only make the verdict insufficient.

**What to change.** Review the extracted specification, confirm it (courant spec confirm --by NAME) and lock its new hash, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Conformance as binding: a specification nobody confirmed cannot reject. A reject on the run's own evidence stands. Read: task specification (extracted, unconfirmed), by deck-versus-spec conformance (SPEC-7).

### `insufficient.spec_hash_mismatch`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** Conformance to the task specification was not assessed: the specification does not match the hash it was locked at before the run.

**What to change.** Verify against the specification that was locked before the run, or lock this one and re-run the case. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Conformance to the task: the specification is void. A reject on the run's own evidence stands. Read: task specification, by SHA-256 of the specification file against the locked hash.

### `insufficient.spec_invalid`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The task specification is impossible in itself, so nothing can conform to it.

**What to change.** Correct the task specification so that a case can meet it, lock it again, and re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Conformance to the task: no case can conform to an impossible specification. A reject on the run's own evidence stands. Read: task specification, by specification self-consistency (SPEC-9).

### `insufficient.spec_role_unresolved`

*insufficient*. Source: `courant/verify/sentences.py`.

**Means.** A value the task specification names by role resolves to no location, or to more than one, in this case.

**What to change.** Name the location in the specification directly (a file and a key) in place of the role, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** The value the specification names by a role that resolves to no location, or to more than one, in this case. Read: task specification (role), by role resolver for the case's fork (SPEC-11).

**Note.** No verdict path gives this code today; the closed table holds it.

### `insufficient.spec_value_unreadable`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** A value the task specification names could not be read from the case, so the case cannot be confirmed to be the problem that was asked.

**What to change.** Write the values 'Not checked' names where the case files the specification names can be read, or correct the specification's locations, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Whether the case is the problem that was asked, for the value that could not be read. The run's own evidence was judged and gave no reject. Read: case dictionaries the task specification names, by deck reader (courant.spec).

### `insufficient.time_scheme_unreadable`

*insufficient*. Source: `courant/verify/sentences.py`.

**Means.** The time scheme could not be read, so the run cannot be judged steady or transient.

**What to change.** Write ddtSchemes' default in system/fvSchemes as a plain scheme name, without a macro or include, then re-verify.

**Not checked.** Whether the run is steady or transient, and so which bar its residuals are held to. Read: system/fvSchemes, by ddtSchemes reader (ADP-4).

**Note.** No verdict path gives this code today; the closed table holds it.

### `insufficient.truncated_log`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The log stops before the solver's End and shows no fatal error or crash signal, so whether the run finished, failed or is still running cannot be told.

**What to change.** If the run is still going, verify it once it has finished; if it has finished, verify its whole log. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_next_action).

**Not checked.** The Trust Grade and the findings (VER-5.3, VER-5.4): an unconverged residual is what a run cut early looks like. A fatal signature or a non-finite residual in the log would have rejected it first. Read: solver log, by log parser: the solver's End line, fatal-error and signal signatures; no exit code was given.

### `insufficient.unread_version`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The OpenFOAM fork or version this run was solved on could not be read, so it cannot be shown to be one the gate's error rates were measured on.

**What to change.** Courant could not read which OpenFOAM fork and version solved this run (see 'Not checked'): verify the solver log with the banner the solver printed at its start, or review the result by hand. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_UNREAD_ACTION).

**Not checked.** Whether the run's fork and version are ones the gate's error rates were measured on: they could not be read. The run's own evidence was judged and gave no reject. Read: solver log banner, or the header of a file the run wrote, by banner reader: no fork and version read (ADP-1).

### `insufficient.unrecognised_log`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** The log was not read as solver output, so the run was not judged: its banner names a fork whose log Courant does not read, or too little of it was recognised (see 'Not checked').

**What to change.** Courant does not read this log as the output of a solver whose log it reads (see 'Not checked'): if it is not the solver's own log, verify that log, as the solver wrote it; if it is, review the result by hand, as no verdict is read from it.

**Not checked.** Nothing about the run: the log was not read as solver output (a fork whose log is not read, or too little of it recognised), so no later rule is asked. Read: solver log, by banner reader: the fork named against the log grammars the parser reads; under --checks next, the log parser's share of the log recognised.

### `insufficient.unsupported_version`

*insufficient*. Source: `courant/verify/policy.py`.

**Means.** This OpenFOAM fork or version is outside the set the gate's error rates were measured on.

**What to change.** Nothing that decides rejects this run: no law of a sound run that was checked is broken ('Not checked' names what was not). Accept is withheld because no error rate of the gate is measured on the OpenFOAM fork and version read; the measured set is OpenFOAM v2312 (ESI) and OpenFOAM v2406 (ESI) and OpenFOAM v2412 (ESI) and OpenFOAM v2506 (ESI) and OpenFOAM v2512 (ESI) and OpenFOAM v2606 (ESI). Review the result by hand, and ask for the OpenFOAM fork and version read to be measured at https://github.com/courantdev/courant/issues. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_UNMEASURED_ACTION).

**Not checked.** Whether the gate's error rates hold for this fork or version: they were not measured on it. The run's own evidence was judged and gave no reject. Read: solver log banner, or the header of a file the run wrote, by banner reader against the measured set (ADP-1).

## Rules (the policy's rule ids)

### `VER-5.1`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.no_output: No solver output was recognised in the log.

**What to change.** Point Courant at the solver log (log.<solver>) of a completed or running case.

**Not checked.** Nothing about the run: no rule after VER-5.1 is asked. Read: solver log, by log parser: solver output markers.

### `VER-5.10`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.unsupported_version: This OpenFOAM fork or version is outside the set the gate's error rates were measured on.

**What to change.** Nothing that decides rejects this run: no law of a sound run that was checked is broken ('Not checked' names what was not). Accept is withheld because no error rate of the gate is measured on the OpenFOAM fork and version read; the measured set is OpenFOAM v2312 (ESI) and OpenFOAM v2406 (ESI) and OpenFOAM v2412 (ESI) and OpenFOAM v2506 (ESI) and OpenFOAM v2512 (ESI) and OpenFOAM v2606 (ESI). Review the result by hand, and ask for the OpenFOAM fork and version read to be measured at https://github.com/courantdev/courant/issues. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_UNMEASURED_ACTION).

**Not checked.** Whether the gate's error rates hold for this fork or version: they were not measured on it. The run's own evidence was judged and gave no reject. Read: solver log banner, or the header of a file the run wrote, by banner reader against the measured set (ADP-1).

### `VER-5.11`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.spec_invalid: The task specification is impossible in itself, so nothing can conform to it.

**What to change.** Correct the task specification so that a case can meet it, lock it again, and re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Conformance to the task: no case can conform to an impossible specification. A reject on the run's own evidence stands. Read: task specification, by specification self-consistency (SPEC-9).

### `VER-5.12`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.spec_extracted_mismatch: A value in an extracted specification that nobody confirmed does not match the case; an unconfirmed specification can only make the verdict insufficient.

**What to change.** Review the extracted specification, confirm it (courant spec confirm --by NAME) and lock its new hash, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Conformance as binding: a specification nobody confirmed cannot reject. A reject on the run's own evidence stands. Read: task specification (extracted, unconfirmed), by deck-versus-spec conformance (SPEC-7).

### `VER-5.13`

*rule, insufficient*. Source: `courant/verify/sentences.py`.

**Means.** The verdict is insufficient, insufficient.spec_role_unresolved: A value the task specification names by role resolves to no location, or to more than one, in this case.

**What to change.** Name the location in the specification directly (a file and a key) in place of the role, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** The value the specification names by a role that resolves to no location, or to more than one, in this case. Read: task specification (role), by role resolver for the case's fork (SPEC-11).

**Note.** No verdict path gives this code today; the closed table holds it.

### `VER-5.14`

*rule, insufficient*. Source: `courant/verify/sentences.py`.

**Means.** The verdict is insufficient, insufficient.time_scheme_unreadable: The time scheme could not be read, so the run cannot be judged steady or transient.

**What to change.** Write ddtSchemes' default in system/fvSchemes as a plain scheme name, without a macro or include, then re-verify.

**Not checked.** Whether the run is steady or transient, and so which bar its residuals are held to. Read: system/fvSchemes, by ddtSchemes reader (ADP-4).

**Note.** No verdict path gives this code today; the closed table holds it.

### `VER-5.15`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.no_time_markers: The log's residuals carry no time step: no 'Time =' line was found, so which step the run reached, and that it ended, cannot be shown.

**What to change.** Verify the solver's own log, with its 'Time =' lines, not an extract of it.

**Not checked.** Which step the run reached, and that it ended: its residuals carry no time step. A crash, a non-finite residual, a Trust Grade of C or D or a finding about the run would have rejected it first. Read: solver log, by log parser: a 'Time =' line for each residual step.

### `VER-5.16`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.truncated_log: The log stops before the solver's End and shows no fatal error or crash signal, so whether the run finished, failed or is still running cannot be told.

**What to change.** If the run is still going, verify it once it has finished; if it has finished, verify its whole log. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_next_action).

**Not checked.** The Trust Grade and the findings (VER-5.3, VER-5.4): an unconverged residual is what a run cut early looks like. A fatal signature or a non-finite residual in the log would have rejected it first. Read: solver log, by log parser: the solver's End line, fatal-error and signal signatures; no exit code was given.

### `VER-5.17`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.reading_incomplete: Courant's reading of this run is incomplete, so it cannot be accepted on what was read.

**What to change.** Courant did not read this run whole (see 'Not checked'): review it by hand against its own log and fields, or give Courant the files 'Not checked' names, and re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_next_action).

**Not checked.** What the reading check names as not read: the solver, a flow field's residual history, the time loop or its end, or the Courant number. The run's evidence that was read gave no reject. Read: solver log, the solver tables and system/fvSolution, by reading check: the solver, its pressure, velocity and energy residuals, the time loop and its end, the Courant number (APL-7).

### `VER-5.18`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.unread_version: The OpenFOAM fork or version this run was solved on could not be read, so it cannot be shown to be one the gate's error rates were measured on.

**What to change.** Courant could not read which OpenFOAM fork and version solved this run (see 'Not checked'): verify the solver log with the banner the solver printed at its start, or review the result by hand. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_UNREAD_ACTION).

**Not checked.** Whether the run's fork and version are ones the gate's error rates were measured on: they could not be read. The run's own evidence was judged and gave no reject. Read: solver log banner, or the header of a file the run wrote, by banner reader: no fork and version read (ADP-1).

### `VER-5.19`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.practice_unmeasured: No law of a sound run and none of the run's own criteria rejects it, but a rule of practice not measured on this kind of case found something, so the run is not accepted without a review.

**What to change.** A rule of practice not measured on this kind of case found something (see 'Not checked'): review each finding named against this case before using the result. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_PRACTICE_ACTION).

**Not checked.** Whether the rule of practice named is right about this run: its threshold was not measured on this kind of case, so it neither rejects nor accepts it. The laws of a sound run and the run's own criteria were judged and gave no reject. Read: the case's fingerprint and the measured envelope (courant/data/envelope.json), by applicability: a rule of practice outside its measured kinds, its finding named with its value and its bar (APL-3, APL-4).

### `VER-5.2`

*rule, reject*. Source: `courant/verify/policy.py`.

**Means.** The run crashed (a fatal error, a signal or a non-zero exit code) or a residual became NaN or infinite.

**What to change.** Read the fatal error or the first non-finite residual in the solver log, correct the case there, and re-run it.

**Not checked.** The rules after it: once the run crashed or diverged, the Trust Grade, the findings and the residual history do not decide.

### `VER-5.20`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.collated_decomposition: The case holds a collated decomposition (processors<N>/, written with -fileHandler collated) and no processor<N>/ rank directory, which Courant does not read, so the run would be judged on the case's root alone and is not accepted.

**What to change.** Reconstruct the case (reconstructPar), or decompose it with one processor<N>/ directory per rank, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_COLLATED_ACTION).

**Not checked.** The run's ranks: a collated decomposition is not read, so the run is not judged on the case's root alone. The run's own evidence that was read gave no reject. Read: the case directory's listing, by a collated decomposition (processors<N>/) with no processor<N>/ rank directory beside it (VER-26).

### `VER-5.21`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.dictionary_unread: A case dictionary the verdict reads exists and could not be read, so the checks that read it were not run and the run is not accepted.

**What to change.** Correct each dictionary 'Not checked' names until it can be opened and parses, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_DICTIONARY_ACTION).

**Not checked.** What the dictionaries named set, and every check that reads them: they exist and could not be read. The run's own evidence that was read gave no reject. Read: the case dictionaries the verdict reads (system/, constant/, 0/), by case reader: each dictionary that exists, opened and parsed; one that could not be is named (VER-27).

### `VER-5.3`

*rule, reject*. Source: `courant/verify/policy.py`.

**Means.** The Trust Grade is C or D: the deterministic verification checks found a conservation or convergence failure.

**What to change.** Correct what each failing check names (see the reasons) and re-run the case.

**Not checked.** The rules after it: the findings and the residual history do not decide.

### `VER-5.4`

*rule, reject*. Source: `courant/verify/policy.py`.

**Means.** A finding about the run is above INFO. A finding about Courant's own reading (case.unread_value, case.unreadable_dict) never decides.

**What to change.** Correct what each finding names (see the reasons) and re-run the case.

**Not checked.** The rules after it: the residual history does not decide.

### `VER-5.5`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.no_residuals: The log contains no residual history.

**What to change.** Verify the log of a run whose solver printed its residuals: a run that solved at least one step.

**Not checked.** Whether the run converged: it has no residual history. A crash, a non-finite residual, a Trust Grade of C or D or a finding about the run would have rejected it first. Read: solver log, by log parser: numbered steps with initial residuals.

### `VER-5.6`

*rule, accept*. Source: `courant/verify/policy.py`.

**Means.** No other rule matched: the log was recognised, the run did not crash or diverge, its end was read, its Trust Grade is A or B, no finding about the run is above INFO, and its residual history was read.

**What to change.** An accept needs no action: no rule found anything to change or anything missing.

**Not checked.** An accept is decided by validity: discretisation error (one run on one mesh), accuracy against reference data, and each line the verdict lists under not assessed were not checked.

### `VER-5.7`

*rule, reject*. Source: `courant/verify/policy.py`.

**Means.** A value the task specification names does not match the case: the run solved a different problem, however well it converged.

**What to change.** Set the value each reason names to the value the specification asks for, in the case file it names, and re-run the case. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Conformance covers only the values the task specification names; anything it leaves open, such as a modelling choice it does not state, was not checked.

### `VER-5.8`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.spec_hash_mismatch: Conformance to the task specification was not assessed: the specification does not match the hash it was locked at before the run.

**What to change.** Verify against the specification that was locked before the run, or lock this one and re-run the case. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Conformance to the task: the specification is void. A reject on the run's own evidence stands. Read: task specification, by SHA-256 of the specification file against the locked hash.

### `VER-5.9`

*rule, insufficient*. Source: `courant/verify/policy.py`.

**Means.** The verdict is insufficient, insufficient.spec_value_unreadable: A value the task specification names could not be read from the case, so the case cannot be confirmed to be the problem that was asked.

**What to change.** Write the values 'Not checked' names where the case files the specification names can be read, or correct the specification's locations, then re-verify. Under the default checks a verdict this code's rule decides prints the next action written by courant/verify/pipeline.py (_conformance_action).

**Not checked.** Whether the case is the problem that was asked, for the value that could not be read. The run's own evidence was judged and gave no reject. Read: case dictionaries the task specification names, by deck reader (courant.spec).

## Failure modes (probable causes)

### `BC.OVERCONSTRAINED_PU`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Over/under-constrained p-U: Pressure-velocity coupling over/under specified at boundaries.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `BC.REVERSED_OUTFLOW`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Reversed outlet flow (missing inletOutlet): Backflow at an outlet lacking inletOutlet destabilizes the solve.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `BC.TURB_INLET`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Inconsistent turbulence inlet values: k/epsilon/omega inlet values inconsistent with the flow regime.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `BC.WALL_FUNCTION`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Wrong wall functions for the model: Wall-function choice incompatible with turbulence model / y+.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `CONV.MASS_IMBALANCE`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Mass/energy imbalance: Global mass or energy not conserved within tolerance.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** Never named as a probable cause: A symptom, not a cause, and the number is dimensional. OpenFOAM prints `sum local` and `cumulative` continuity errors in units of volumetric flow, so any threshold is case-specific: measured on this corpus a healthy pitzDaily ends at 3.0e-03 and a healthy planarContraction at 2.1e-11, eight orders apart with nothing wrong in either. The fault that produces an imbalance is diagnosed by its cause — the loose pressure tolerance — which is both correct and actionable, where 'mass does not balance' is neither. The same reasoning applies to grading: `ContinuityCheck` in courant/verification/checks.py reports this number and deliberately does not deduct on it, after an absolute threshold gave two unmodified OpenFOAM tutorials a C. A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `CONV.MESH_DEPENDENCE`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Not mesh-independent: Key quantities still change with mesh refinement.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** Never named as a probable cause: Not a property of a run. Mesh independence is a property of a *sequence* of runs on successively refined meshes, and Courant watches one solve. Nothing in a single log, however carefully read, can establish it. Detecting this means running the case again on a finer mesh, which is a different product behaviour and not a checker. A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `CONV.OSCILLATION`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Oscillating quantities of interest: Monitored quantities oscillate rather than settle.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `CONV.RESIDUAL_PLATEAU`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Residual plateau above tolerance: Residuals flatten above the convergence criterion; not converged.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `ENV.DECOMP_MISMATCH`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Decomposition mismatch: nprocs disagrees with decomposeParDict; parallel run fails.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `ENV.MISSING_DICT`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Missing fields / dictionaries: A required field file or dictionary entry is absent.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `MESH.ASPECT_RATIO`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Extreme aspect ratio: Aspect-ratio extremes degrade conditioning and stability.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `MESH.LEAKY_SNAPPY`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Leaky snappyHexMesh: snappyHexMesh failed to close the domain; leaked cells.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `MESH.NEGATIVE_VOLUME`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Negative cell volumes: checkMesh reports negative volumes; mesh is invalid.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `MESH.SKEWNESS`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** High skewness / non-orthogonality: Skewness or non-orthogonality above solver limits without correctors.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `MESH.YPLUS_RESOLUTION`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Poor boundary-layer resolution (y+): Near-wall y+ incompatible with the chosen wall treatment.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `NUM.BAD_INITIAL_FIELD`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Bad initial field (no potentialFoam): Uninitialized/poor initial field; first steps diverge without potentialFoam.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `NUM.CFL_VIOLATION`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Courant number too high: Timestep too large for the mesh/velocity; Co exceeds stability limit.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `NUM.MISSING_ADJUSTABLE_DT`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Fixed dt without adjustableRunTime: No adaptive timestep control; Co spikes on transients.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `NUM.OVER_RELAXATION`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Over-aggressive relaxation factors: Under-relaxation factors too high; SIMPLE loop destabilizes.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `NUM.SOLVER_TOLERANCE`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Linear-solver tolerance mismatch: Linear solver tolerance too loose/tight for the field coupling.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `NUM.UNBOUNDED_SCHEME`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Unbounded divergence scheme: Non-bounded div scheme on a tet-dominant mesh causes oscillation.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `PHYS.CHT_THERMO`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** CHT thermophysical inconsistency: Conjugate heat transfer thermophysical properties inconsistent across regions.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `PHYS.LAMINAR_TURBULENT`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Laminar/turbulent mismatch: Laminar setup for a turbulent regime (or vice versa).

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `PHYS.TRANSPORT_UNITS`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Wrong transport properties / units: Viscosity/density/units wrong, shifting the effective regime.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

### `PHYS.TURB_REGIME`

*taxonomy*. Source: `courant/diagnosis/deterministic.py`.

**Means.** Turbulence model unsuited to regime: Turbulence model inappropriate for the actual Reynolds regime.

**What to change.** A probable cause carries no action sentence of its own (GATE-16 gives one per reason id): the verdict's next action, from its reasons, is the one courant verify prints.

**Not checked.** Never named as a probable cause: Whether kEpsilon or kOmegaSST suits a flow is a modelling judgement about a regime the log does not report. It needs a Reynolds number, which needs a length scale, which is a property of the geometry rather than of anything the solver prints. PHYS.LAMINAR_TURBULENT covers what the case and the log can show: a laminar setup on a run that will not settle (physics.laminar_unstable), and a buoyant laminar case whose own numbers make it turbulent (TRD VER-17, on by default from 0.7.0). A laminar run of a turbulent flow that converges is not judged on its regime (the Reynolds-number check is not implemented, TRD VER-7c), and this entry is what is left over. A probable cause is diagnosis, attached as explanation, and never decides the verdict (ARC-3): that the cause is the right one, and that its fix would work, are not checked.

## Exit codes

```
(a) Commands that judge one run

  verify            0  accept
  verify            2  reject
  verify            3  insufficient
  verify            4  the inputs could not be read, or an option was refused (one line says why)
  verify            5  --check-pack or --check-record: the pack or record does not re-derive
  convergence       0  the answer converged (PASS, or WARN)
  convergence       2  it did not reach a fixed point (FAIL)
  convergence       3  not assessable (NOT_ASSESSABLE)
  convergence       4  the inputs could not be read, or an option was refused (one line says why)
  watch             0  at its end the verdict is accept
  watch             2  at its end the verdict is reject; with --exit-on-fail, the first FAILING state
  watch             3  at its end the verdict is insufficient, or the log went idle without the solver's End; with --once, a run still going (no End, not FAILING)
  watch             4  no such case or log, or no solver log in it

(b) Commands that judge many runs or apply a rule, and the other commands

  gate              0  the check passes under fail-on (also the Action's exit-code output)
  gate              1  a judged run fails the check
  gate              4  something could not be judged: a configuration error, a pattern that matches no run, a run with no output, an unreadable input (one line on stderr says why or how many)
  verify --batch    0  every run is accepted
  verify --batch    2  a run is rejected: the worst of the runs' codes under table (a), in the order reject, insufficient, unreadable, accept
  verify --batch    3  no run is rejected, and one is insufficient
  verify --batch    4  no run is rejected or insufficient, and one could not be read; or no run was found (one line on stderr says how many)
  audit             0  every run is accepted
  audit             2  a run is rejected: the worst of the runs' codes under table (a), in the order reject, insufficient, unreadable, accept
  audit             3  no run is rejected, and one is insufficient
  audit             4  no run is rejected or insufficient, and one could not be read; or no run was found (one line on stderr says how many)
  precheck          0  the archive was written, whatever the verdicts in it, with the counts on its last line; with --check, it is intact
  precheck          4  no run was found, an option was refused, or the archive is not a readable zip
  precheck          5  --check: the archive does not re-derive
  preflight         0  no setup fault found (NO_SETUP_FAULT_FOUND)
  preflight         2  a setup fault (SETUP_FAULT)
  preflight         3  not assessable: no readable configuration
  preflight         4  the inputs could not be read, or an option was refused (one line says why)
  spec check        0  every value the specification names matches
  spec check        2  a value does not match
  spec check        3  a value could not be read, the specification is impossible in itself, it is not the one --spec-sha256 locked, or a value does not match an extracted specification nobody confirmed
  spec check        4  the inputs could not be read, or an option was refused (one line says why)
  spec init         0  the draft was written
  spec init         4  the inputs could not be read, or an option was refused (one line says why)
  spec hash         0  the hash was printed
  spec hash         4  the inputs could not be read, or an option was refused (one line says why)
  spec extract      0  the draft was printed (and written with -o)
  spec extract      4  no task file, a refused option, or no model may extract it
  spec confirm      0  the review was recorded and the new hash printed
  spec confirm      4  the inputs could not be read, or an option was refused (one line says why)
  spec lock         0  the hash was printed
  spec lock         4  the inputs could not be read, or an option was refused (one line says why)
  report            0  the report was written
  report            4  not an archive or a pack this build reads, or an option was refused
  report            5  the evidence failed its own check
  pack check        0  the pack's signature verifies and its verdict re-derives byte for byte
  pack check        4  the public key is not 32 bytes of hex, this install has no cryptography package, or another courant version made the pack (one line says which)
  pack check        5  the pack is not signed, a byte of it or of its signature changed, it was signed with another key, or its verdict does not re-derive
  history           0  the recorded verdicts were listed (none found is still 0, and says so), and with --html the page was written
  history           4  a path does not exist, or the page would be written over a record or report it lists or through a link, or could not be written
  explain           0  the entry (or, for `exit`, these tables) was printed
  explain           4  no entry has this id
  mcp               0  the server ended, or --print-config printed the configuration
  mcp               4  a start-up refusal: no --root where the default would be /, the home directory or one that holds it, or the MCP extra is missing
  doctor            0  the installation was described, with the case's version, tier and zone when one is named (or the support bundle written)
  doctor            4  the support bundle could not be written, or the case named does not exist or could not be read
  update            0  updated, a pip installation (pip owns it), or --check
  update            1  could not update: no binary for this platform, a refused version, a failed download or signature, or no permission; nothing was replaced
  test build        0  the judge's tasks and labels were written
  test run          0  the judge was scored
  test run          3  stopped before scoring: the model door refused the judge, or a quota stop; nothing was scored or written
  demo              0  the four runs were shown
  version           0  the version was printed
  usage status      0  whether usage is on or off, the deciding switch, the install id and the count of spooled events were printed
  usage show        0  the spooled events were printed as stored (none: nothing)
  usage off         0  usage was turned off and the spooled events were deleted
  usage on          0  `courant usage off` was undone (an environment switch still wins, and it says so)
  usage reset       0  the install id, the notice day and the spooled events were deleted; an `off` stays off
  usage flush       0  the spooled events were sent, kept or dropped as the line says; or usage is off and nothing was contacted

Every command

  every command    64  a usage error: an unknown option or command, a missing argument, a value of the wrong type
  every command     4  an internal error: one line naming the command and the version (--debug prints the traceback)
  every command   130  interrupted (Ctrl-C)

Frozen for 1.x (TRD VER-10). Every exit 4 prints one reason line on stderr; a command that judges many runs prints it beside its report on stdout.
```
