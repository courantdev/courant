# Verification: icoFoam_cavity__cfl_blowup

**Verdict:** `reject` (rule VER-5.3)  
**Basis:** `validity`  
**Grade:** C  
**Solver:** icoFoam  
**Verifier:** courant 0.7.1, schema `courant.verdict/2`

## Why

| # | Code | Severity | Finding | Read | Method | Value | Threshold |
|---|---|---|---|---|---|---|---|
| 1 | `cfl.max` | critical | Courant number exceeds stability limit: max Co=9.66 at t=0.15 exceeds limit 1.0; still 8.92 over the final fifth of the run | icoFoam_cavity__cfl_blowup.log.gz (t = 0.15) | checker cfl | 9.66086 | 1.0 |
| 2 | `convergence.residual` | major | final worst residual 3.61e-01 (target 1e-03) | icoFoam_cavity__cfl_blowup.log.gz | check convergence.residual (Residuals converged below tolerance) | 0.361172 | 0.001 |
| 3 | `cfl.climbing` | warn | Courant number climbing on a fixed timestep: Co rose 0 -> 9.66; this solver has no adaptive timestep | icoFoam_cavity__cfl_blowup.log.gz | checker cfl | 0.0 | 1.0 |
| 4 | `residual.not_converged` | warn | Final residual above convergence criterion: final worst residual 0.361 > 0.001 | icoFoam_cavity__cfl_blowup.log.gz | checker residual | 0.361172 | 0.001 |

## Probable causes

1. `NUM.CFL_VIOLATION` — Courant number too high
2. `CONV.RESIDUAL_PLATEAU` — Residual plateau above tolerance
3. `NUM.MISSING_ADJUSTABLE_DT` — Fixed dt without adjustableRunTime

## Not checked

- The case configuration could not be read; setup rules that need it were not run.
- Mesh quality metrics were not available: no log.checkMesh was found.
- Solution fields were not read: no time directory with fields was found.
- Discretisation error was not quantified: a single mesh was supplied.
- Accuracy against a reference was not assessed: no reference data was supplied.
- Field values physically plausible: no internal fields
- Flow regime matches turbulence modeling: not implemented (Courant derives no length scale for a Reynolds number from the case)
- Near-wall y+ compatible with wall treatment: not implemented (Courant reads no y+, neither a yPlus field nor the yPlus function object's output)
- Net boundary mass flux ~ 0: no field flux data
- No specification given: conformance to the task was not assessed.

## Next action

Suggested, not applied: Reduce deltaT in controlDict

## Inputs

| File | Bytes | SHA-256 |
|---|---|---|
| `icoFoam_cavity__cfl_blowup.log.gz` | 1887 | `2e851daab9151dd9aa29cdf76163afcb11e38b5ab1f5feb398d2f4f2ef3737ed` |

Parsed 10 events, 10 residual steps, 0 crash events, 0 divergence events.
