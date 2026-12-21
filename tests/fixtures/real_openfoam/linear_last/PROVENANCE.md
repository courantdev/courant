# basic/laplacianFoam/twoBlocks-processorAgglom and four variants (TRD VER-35, T-LINEAR-LAST)

The v2406 tutorial `basic/laplacianFoam/twoBlocks-processorAgglom` (13 cells, `ddtSchemes default
steadyState`, `nNonOrthogonalCorrectors 2`, T solved with PCG, `tolerance 1e-06`, `relTol 0`, one
step: `endTime 1`, `deltaT 1`). RRD RM-43 judged it reject (VER-5.3, "final worst residual
1.00e+00", in RM-43's re-judgement on 1.0.2). A public tutorial; nothing of the
SilentBench hidden split.

Made on the laptop on 16 Dec 2026 by `run.sh` (in this directory) in the pinned image
`opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`,
`docker run --rm --network none --pull never --cpus 2 -v <dir>:/out --entrypoint bash <image>
/out/run.sh`, through `scripts/heavy`. Each directory is the tutorial as the image ships it
(`$FOAM_TUTORIALS/basic/laplacianFoam/twoBlocks-processorAgglom`, no `Allrun`: blockMesh, then the
application), after the run, with its logs:

| Directory | Change | T's three solves (initial residual) |
|---|---|---|
| `shipped` | none | 1, 7.52087e-08, 7.52087e-08 |
| `one_corrector` | `SIMPLE/nNonOrthogonalCorrectors 0` | 1 (one solve) |
| `reltol` | `solvers/T/relTol 0.5` | 1, 0.0694944, 0.0169357 |
| `fvoptions` | `system/fvOptions`: a `scalarSemiImplicitSource` adding nothing | 1, 7.52087e-08, 7.52087e-08 |
| `transient` | `ddtSchemes/default Euler` | 1, 9.39084e-10, 9.39084e-10 |

`parallel.log.laplacianFoam`: the shipped case decomposed in two (`decomposePar`, its
`decomposeParDict`) and run with `mpirun --allow-run-as-root --oversubscribe -np 2 laplacianFoam
-parallel`: 1, 9.20594e-08, 9.20594e-08. Its processor directories are not kept.

The variants were made with `foamDictionary -set` (the file it rewrites) or one added file, so each
is a run the solver made from what is committed here. The logs' `Host`, `PID` and `Case` lines are
the container's.
