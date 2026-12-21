# tests/fixtures/momentum_explicit: where each file came from

T-MOMENTUM-EXPLICIT (TRD VER-43). Each file is a v2406 tutorial's own `system/fvSolution`, copied
byte for byte out of the pinned image (`opencfd/openfoam-default:2406`, locked in
`packaging/images.lock` as `openfoam-esi-2406`) on 17 Dec 2026 with

    scripts/heavy docker run --rm --network none --pull never --cpus 1 --entrypoint cat \
        opencfd/openfoam-default:2406 \
        /usr/lib/openfoam/openfoam2406/tutorials/combustion/PDRFoam/<case>/system/fvSolution

| File | Image path | SHA-256 |
|---|---|---|
| `pipeLattice/system/fvSolution` | `tutorials/combustion/PDRFoam/pipeLattice/system/fvSolution` | ae7b9b610a9063e9c5c45f710547ab46fd3542902a3dea976acfaa8956889ccd |
| `flamePropagationWithObstacles/system/fvSolution` | `tutorials/combustion/PDRFoam/flamePropagationWithObstacles/system/fvSolution` | 47b23ebc4159cd09d30d145d0a8f0cabb3c4c74620e4f70bc034b47fdb99c9bd |

pipeLattice writes `PIMPLE { ... momentumPredictor true; ... }` and no `U` solver entry;
flamePropagationWithObstacles writes `momentumPredictor yes;`. Only the reading check's
`momentumPredictor` lookup reads them; no tutorial was run.
