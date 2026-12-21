# Solver logs for `harness.never_ran` (T-FORK-FIX-110)

Cut from the kept pre-freeze ESI v2312 matrix on box 3 (19 Dec 2026,
`/home/boxes/env110-out/prefreeze-esi-v2312`, tree 0b04695e), as the solve left them before
the harness started the solve with `/bin/bash` as its entrypoint:

- `v2312_loader_only.log.icoFoam`: `icoFoam_cavity__negative_volume/case/log.icoFoam`, whole.
  The image's entrypoint (`/openfoam/run`, a POSIX `sh` script on v2312 only) ran the run script
  once under dash before the environment was complete; blockMesh then stopped the real run, so
  this loader line is all the solver log holds. No OpenFOAM application started.
- `v2312_loader_then_banner.log.icoFoam`: the head of
  `icoFoam_cavity__bad_initial_field/case/log.icoFoam`, to `Starting time loop`: the same loader
  line, then the real run's banner. The solver ran.
