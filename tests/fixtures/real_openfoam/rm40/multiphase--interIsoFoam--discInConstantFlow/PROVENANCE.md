# multiphase/interIsoFoam/discInConstantFlow (RRD RM-40, arm A)

The v2406 tutorial `multiphase/interIsoFoam/discInConstantFlow` as RRD RM-40 ran it: its own `Allrun`, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` (RM-40's header: `image` and `image_id`), `--cpus 2`, a 2700 s cap, `--network none` (`scripts/rm40.py` `run_case`, `scripts/rm39.py` `docker_argv` and `container_script`). Cut to what Courant's readers read, for T-GATE-READERS-1 (TRD VER-30, `tests/unit/test_rm40_reader_gaps.py`). A public tutorial; nothing of the SilentBench hidden split.

## Where it came from

- RM-40's kept logs (`log.<application>`, the utilities' logs, `log.Allrun`): the box's `/home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlow/`, fetched on 28 Nov 2026 in one tarball, SHA-256 `408042f93b2c65342ce738555600bd60d17e1933d4bf43235edf8e8a62b269aa`, and checked against the box's copies. Each is the kept file's bytes, recompressed.
- `system/`, `constant/` and `0/`: the tutorial as the pinned image ships it (`$FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/`), copied out on the box on 28 Nov 2026 with `docker run --rm --pull never --network none ... tar -C $FOAM_TUTORIALS -czf - <case>` (tarball SHA-256 `d15af685efbc08f838fba664a652430c0b4bf7d3afb2360716ddd3385230928b`): the bytes the run started from (its `Allrun` writes none of these). `0/` holds only the tutorial's `0.orig/` files that `Allrun` restores and that RM-40's gate read with the same SHA-256.
- Rebuilt, because RM-40 did not keep the run's case directory: `constant/polyMesh` (each file the steps wrote) and `0/alpha.water`, made on the box on 28 Nov 2026 in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` by running only the tutorial's own pre-solver steps after `restore0Dir`, as its `Allrun` runs them (`blockMesh`, `setAlphaField`; `runApplication` from `$WM_PROJECT_DIR/bin/tools/RunFunctions`), in `docker run --rm --pull never --network none --cpus 2 --user 1002:1002 -v <work>:/work --entrypoint /bin/bash <image> -lc <steps>`, never the solver. Each file's SHA-256 is the one RM-40's gate read (`verify.base.stdout.gz`, `run.inputs`) where it read the file; each was written here with `gzip -9 -n`. Not here, and not rebuilt: the time directories. So the field checks find no time directory with fields later than `0/` here; the readers this node changes read the log, `system/fvSolution` and the mesh.

## RM-40's verdicts on the whole case

From RM-40's own verdict documents (`verify.<column>.stdout.gz`, kept beside the logs; not committed here):

- `release` (0.7.1, the default): reject, VER-5.4 (physics.nu)
- `base` (0.7.2.dev0, --checks next): reject, VER-5.4 (physics.nu)
- `measuring` (0.7.2.dev0 at e2cadc49, --checks next): insufficient, VER-5.5 (insufficient.no_residuals)

## Notes

- The switch the reading check reads: `system/fvSolution`'s `PIMPLE { frozenFlow yes; }`, which v2406's interIsoFoam reads with `getOrDefault("frozenFlow", false)` (src/finiteVolume/cfdTools/general/solutionControl/solutionControl/solutionControl.C:52) and on which its outer loop skips `UEqn.H` and `pEqn.H` (applications/solvers/multiphase/interIsoFoam/interIsoFoam.C:168, `if (pimple.frozenFlow()) { continue; }`).

## Files

SHA-256 and size of each file's bytes (of the decompressed bytes for a `.gz`; every `.gz` here was written with gzip level 9, no name, mtime 0). "Read by RM-40's gate": yes when RM-40's `verify.base.stdout.gz` lists the path with the same SHA-256 (`run.inputs`), blank when it does not list the path.

| File | Bytes | SHA-256 | Source | Read by RM-40's gate |
|---|---|---|---|---|
| `0/U` | 1085 | `117335aa476cdbcbef418ad477eb1cefd135394990b417c3868832343b6d28b9` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/0.orig/U (restored to 0/ by the tutorial's Allrun) | yes |
| `0/alpha.water.gz` | 13720 | `c9943f65c4f325d810f08f656c8eede62bf16723109b6a64960c6f923ce0323a` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by setAlphaField; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `0/p_rgh` | 1057 | `c41344b3b16b5625ab578d11a8b0626c3c1eb59ba6adfb296ddad3ca02b4f452` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/0.orig/p_rgh (restored to 0/ by the tutorial's Allrun) | yes |
| `constant/g` | 939 | `d8ed5c5bd21222c9c2c733663a57ba5fde98ef580ac6b162124ac8c982129ee1` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/constant/g | yes |
| `constant/polyMesh/boundary.gz` | 1330 | `fe8d66cdb2614138a59d008d946e7b22b7b398be7848141abf3b3c5598a7052c` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/faces.gz` | 566551 | `4a754cf24b579d9540162874c5cf94f4f3ee3bc91fff03555b3b941806718df0` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/neighbour.gz` | 58208 | `80b68fef8a440f51c8b61a105f3266762b7034bbe1af8b5411336915039d77af` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/owner.gz` | 117140 | `adb91d62a79c16e8a9505660e6a3c6dc941c6b0c9a1e57e55ff33e64f57d22cf` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/points.gz` | 200994 | `ed1fbc809df03874860324ce13891977353067ad8d4ebf3d07a29e4f5a11c6a6` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/transportProperties` | 1099 | `cccb4ab8f86deba89fa48269145a6a54899b1bf95a0a25d675718578b6cded1d` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/constant/transportProperties | yes |
| `constant/turbulenceProperties` | 899 | `d73c9c11c91ceae7b9c84941413b10fc3b95d5796753dde329a08f0f210ea34f` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/constant/turbulenceProperties | yes |
| `log.Allrun.gz` | 124 | `e3d33edeb44e3a111c8643f729e524d883a1418fde9352896985ca68098b0529` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlow/log.Allrun.gz | yes |
| `log.blockMesh.gz` | 2258 | `1eb5f0f149d0021dd6c73c85f438ebfd610005f9301b95824dccb7596530f59e` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlow/log.blockMesh.gz | yes |
| `log.interIsoFoam.gz` | 114804 | `7fd10c71932d3a4d86690cda466f4c83047133b0ca080cc0e5893b2a197b69d2` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlow/log.interIsoFoam.gz | yes |
| `log.setAlphaField.gz` | 1349 | `1a3d55e4f0254a6e0a32703d64781ba2796c2f2add8b48b27d88f55b1dfc6149` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInConstantFlow/log.setAlphaField.gz | yes |
| `system/blockMeshDict` | 1528 | `8d19585dc456cba6d0bc5fd0f05f95fd0a397d650ab491b6a80013748331fcba` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/system/blockMeshDict |  |
| `system/controlDict` | 1351 | `d4c881a8268d662a33170fbd04333006b6a0e2dee656d577bbfb05f891cfad31` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/system/controlDict | yes |
| `system/fvSchemes` | 1314 | `539d4a9d75cda34f2f77168d75879c98c7b51a8afc053334f182b969dd1e9cd2` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/system/fvSchemes | yes |
| `system/fvSolution` | 1354 | `7a0b4bd133285fcee5897805f6fb0eabafe63e324229cac953b2dfb188d69572` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/system/fvSolution | yes |
| `system/setAlphaFieldDict` | 999 | `8405f73174cec2cd8eccb64ea8b4f68b7f79e142d5d6d0dcdddfdbff32942aab` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInConstantFlow/system/setAlphaFieldDict |  |
