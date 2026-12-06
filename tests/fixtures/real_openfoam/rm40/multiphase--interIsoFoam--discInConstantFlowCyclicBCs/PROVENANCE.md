# multiphase/interIsoFoam/discInConstantFlowCyclicBCs (RRD RM-40, arm A)

The v2406 tutorial `multiphase/interIsoFoam/discInConstantFlowCyclicBCs` as RRD RM-40 ran it: its own `Allrun`, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` (RM-40's header: `image` and `image_id`), `--cpus 2`, a 2700 s cap, `--network none` (`scripts/rm40.py` `run_case`, `scripts/rm39.py` `docker_argv` and `container_script`). Cut to what Courant's readers read, for T-GATE-READERS-1 (TRD VER-30, `tests/unit/test_rm40_reader_gaps.py`). A public tutorial; nothing of the SilentBench hidden split.

## Where it came from

- RM-40's kept logs (`log.<application>`, the utilities' logs, `log.Allrun`): the box's `/home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlowCyclicBCs/`, fetched on 28 Nov 2026 in one tarball, SHA-256 `408042f93b2c65342ce738555600bd60d17e1933d4bf43235edf8e8a62b269aa`, and checked against the box's copies. Each is the kept file's bytes, recompressed.
- `system/`, `constant/` and `0/`: the tutorial as the pinned image ships it (`$FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/`), copied out on the box on 28 Nov 2026 with `docker run --rm --pull never --network none ... tar -C $FOAM_TUTORIALS -czf - <case>` (tarball SHA-256 `d15af685efbc08f838fba664a652430c0b4bf7d3afb2360716ddd3385230928b`): the bytes the run started from (its `Allrun` writes none of these). `0/` holds only the tutorial's `0.orig/` files that `Allrun` restores and that RM-40's gate read with the same SHA-256.
- Rebuilt, because RM-40 did not keep the run's case directory: `constant/polyMesh` (each file the steps wrote) and `0/alpha.water`, made on the box on 28 Nov 2026 in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` by running only the tutorial's own pre-solver steps after `restore0Dir`, as its `Allrun` runs them (`blockMesh`, `setAlphaField`; `runApplication` from `$WM_PROJECT_DIR/bin/tools/RunFunctions`), in `docker run --rm --pull never --network none --cpus 2 --user 1002:1002 -v <work>:/work --entrypoint /bin/bash <image> -lc <steps>`, never the solver. Each file's SHA-256 is the one RM-40's gate read (`verify.base.stdout.gz`, `run.inputs`) where it read the file; each was written here with `gzip -9 -n`. Not here, and not rebuilt: the time directories. So the field checks find no time directory with fields later than `0/` here; the readers this node changes read the log, `system/fvSolution` and the mesh.

## RM-40's verdicts on the whole case

From RM-40's own verdict documents (`verify.<column>.stdout.gz`, kept beside the logs; not committed here):

- `release` (0.7.1, the default): insufficient, VER-5.5 (insufficient.no_residuals)
- `base` (0.7.2.dev0, --checks next): insufficient, VER-5.5 (insufficient.no_residuals)
- `measuring` (0.7.2.dev0 at e2cadc49, --checks next): insufficient, VER-5.5 (insufficient.no_residuals)

## Notes

- The switch the reading check reads: `system/fvSolution`'s `PIMPLE { frozenFlow yes; }`, which v2406's interIsoFoam reads with `getOrDefault("frozenFlow", false)` (src/finiteVolume/cfdTools/general/solutionControl/solutionControl/solutionControl.C:52) and on which its outer loop skips `UEqn.H` and `pEqn.H` (applications/solvers/multiphase/interIsoFoam/interIsoFoam.C:168, `if (pimple.frozenFlow()) { continue; }`).

## Files

SHA-256 and size of each file's bytes (of the decompressed bytes for a `.gz`; every `.gz` here was written with gzip level 9, no name, mtime 0). "Read by RM-40's gate": yes when RM-40's `verify.base.stdout.gz` lists the path with the same SHA-256 (`run.inputs`), blank when it does not list the path.

| File | Bytes | SHA-256 | Source | Read by RM-40's gate |
|---|---|---|---|---|
| `0/U` | 1062 | `65af1a9708522ac4e6e6537fab21a5f9fa4e166790eeb51dbf7843da379dcac8` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/0.orig/U (restored to 0/ by the tutorial's Allrun) | yes |
| `0/alpha.water.gz` | 7362 | `b1aba03c0aa24b72ca99f90eab908e50c39aee4e0ebb7adf27f0d00ef148250a` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by setAlphaField; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `0/p_rgh` | 1053 | `df85b00b4cc513f6ccdf343f35d951a2a3e1c66e446c4e40d30a1af7dba5be02` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/0.orig/p_rgh (restored to 0/ by the tutorial's Allrun) | yes |
| `constant/dynamicMeshDict` | 899 | `5494e4a34489aa872f6753b037f2ccc57969abab2fc0c10216afd5c867ef3d75` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/constant/dynamicMeshDict | yes |
| `constant/g` | 939 | `17d49b5887b92a0ca663fae59775bd7ef6ba2f9a273fea06bb9800e1b07bdb8e` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/constant/g | yes |
| `constant/polyMesh/boundary.gz` | 2185 | `afcb21e2ba4249be4f591503f1177847f6a7afc8fa0fae4d7483687886174499` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/cellZones.gz` | 918 | `900030ea3304574fc8e94872da292b7c26d44d7c5b8f3fd9d63b5d4ff888378f` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 |  |
| `constant/polyMesh/faceZones.gz` | 918 | `06073d721171d2b0bfcfa686c20e74f0efd0f16fb6ddb255b4a5f69ed076624e` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 |  |
| `constant/polyMesh/faces.gz` | 225096 | `ea4d5d5ca3f78ff25b99e75f66ee03062c5e621aeb1dc6f140a4d0e4cba0f8e9` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/neighbour.gz` | 23416 | `a5080ae73541537244fb2fa8aa446b2ff74663065dde4597aa201ca71ea55248` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/owner.gz` | 46927 | `dda460b40de2991a07fd57ea949f165f06d04dcd362544cc9c412fe45b3f2d62` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/pointZones.gz` | 919 | `849694afaa1164737a25b807976353b1171e8cecb02b7cfc39222c3d30189235` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 |  |
| `constant/polyMesh/points.gz` | 88897 | `caba408ae2189951ba66050aea6cde6b6929d786ddb4fd903b6f879d572257db` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/transportProperties` | 1104 | `c43ce1022df6a377d2cd5a64a545e540862e27d14cb7b5fdf47fd53fd9291365` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/constant/transportProperties | yes |
| `constant/turbulenceProperties` | 899 | `d73c9c11c91ceae7b9c84941413b10fc3b95d5796753dde329a08f0f210ea34f` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/constant/turbulenceProperties | yes |
| `log.Allrun.gz` | 124 | `e3d33edeb44e3a111c8643f729e524d883a1418fde9352896985ca68098b0529` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlowCyclicBCs/log.Allrun.gz | yes |
| `log.blockMesh.gz` | 2437 | `839f8594780e512ecc60b6851d2dd5ae600526870fb8bb19926ca4c1d647cbf2` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlowCyclicBCs/log.blockMesh.gz | yes |
| `log.interIsoFoam.gz` | 194030 | `e9c2a68ff6ef84801df5267e5038788f3f657dfef556c4b09a89d739575ec7b5` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlowCyclicBCs/log.interIsoFoam.gz | yes |
| `log.setAlphaField.gz` | 1342 | `95882661dce327851da8c970a693084135cd10d37072a143a9638bf921761a42` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlowCyclicBCs/log.setAlphaField.gz | yes |
| `system/blockMeshDict` | 1907 | `180a78213fc36bbf358ce41cd4b2dad50dbe386fc38e36ca69b98645cd26230c` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/system/blockMeshDict |  |
| `system/controlDict` | 1306 | `49cee73051e7896dd282015cae798c04f3735d7519633a935f4f7918df40de63` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/system/controlDict | yes |
| `system/decomposeParDict` | 938 | `4e079c939d1239df7d45b7ddfb944c97c07609013c77a7c1376500f67120c081` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/system/decomposeParDict |  |
| `system/fvSchemes` | 1248 | `acaaa8161d527394e9ecbf071d9e19fa5689763da4aff8c7a3a9d566a48958ea` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/system/fvSchemes | yes |
| `system/fvSolution` | 1920 | `148543a393e11fb7666e519de2d39bea149f3cf5b68d651e06b3ae807ebe5ac5` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/system/fvSolution | yes |
| `system/setAlphaFieldDict` | 972 | `b7b073168915221f3a59f47b8eed7b29db5eaa51e7786aebfc140ce2f8a9fb3e` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlowCyclicBCs/system/setAlphaFieldDict |  |
