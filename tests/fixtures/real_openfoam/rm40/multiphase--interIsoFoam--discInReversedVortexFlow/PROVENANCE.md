# multiphase/interIsoFoam/discInReversedVortexFlow (RRD RM-40, arm A)

The v2406 tutorial `multiphase/interIsoFoam/discInReversedVortexFlow` as RRD RM-40 ran it: its own `Allrun`, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` (RM-40's header: `image` and `image_id`), `--cpus 2`, a 2700 s cap, `--network none` (`scripts/rm40.py` `run_case`, `scripts/rm39.py` `docker_argv` and `container_script`). Cut to what Courant's readers read, for T-GATE-READERS-1 (TRD VER-30, `tests/unit/test_rm40_reader_gaps.py`). A public tutorial; nothing of the SilentBench hidden split.

## Where it came from

- RM-40's kept logs (`log.<application>`, the utilities' logs, `log.Allrun`): the box's `/home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/`, fetched on 28 Nov 2026 in one tarball, SHA-256 `408042f93b2c65342ce738555600bd60d17e1933d4bf43235edf8e8a62b269aa`, and checked against the box's copies. Each is the kept file's bytes, recompressed.
- `system/`, `constant/` and `0/`: the tutorial as the pinned image ships it (`$FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/`), copied out on the box on 28 Nov 2026 with `docker run --rm --pull never --network none ... tar -C $FOAM_TUTORIALS -czf - <case>` (tarball SHA-256 `d15af685efbc08f838fba664a652430c0b4bf7d3afb2360716ddd3385230928b`): the bytes the run started from (its `Allrun` writes none of these). `0/` holds only the tutorial's `0.orig/` files that `Allrun` restores and that RM-40's gate read with the same SHA-256.
- Rebuilt, because RM-40 did not keep the run's case directory: `constant/polyMesh/boundary` alone of the mesh: the rest is 1,023,979 bytes gzipped, over the 1 MB a fixture may hold, and RM-40's gate read the boundary alone of it (its `run.inputs`; the mesh is over the reader's bound), as the gate reads the boundary alone here (checked on the whole rebuilt mesh, not committed) and `0/alpha.water`, made on the box on 28 Nov 2026 in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` by running only the tutorial's own pre-solver steps after `restore0Dir`, as its `Allrun` runs them (`blockMesh`, `topoSet`, `refineMesh -overwrite`, `topoSet -dict system/topoSetDict2`, `refineMesh -overwrite`, `setAlphaField`; `runApplication` from `$WM_PROJECT_DIR/bin/tools/RunFunctions`), in `docker run --rm --pull never --network none --cpus 2 --user 1002:1002 -v <work>:/work --entrypoint /bin/bash <image> -lc <steps>`, never the solver. Each file's SHA-256 is the one RM-40's gate read (`verify.base.stdout.gz`, `run.inputs`) where it read the file; each was written here with `gzip -9 -n`. Not here, and not rebuilt: the time directories. So the field checks find no time directory with fields later than `0/` here; the readers this node changes read the log, `system/fvSolution` and the mesh.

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
| `0/U` | 1083 | `2430fe94ed6146a858b20de9636958c8827b158253b749e5c4108a03512c522b` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/0.orig/U (restored to 0/ by the tutorial's Allrun) | yes |
| `0/alpha.water.gz` | 168085 | `55986806d714ca1da6ec05518ec6de89e99289b92894deccc3bcdd46e365af81` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by setAlphaField; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `0/p_rgh` | 1057 | `c41344b3b16b5625ab578d11a8b0626c3c1eb59ba6adfb296ddad3ca02b4f452` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/0.orig/p_rgh (restored to 0/ by the tutorial's Allrun) | yes |
| `constant/g` | 939 | `d8ed5c5bd21222c9c2c733663a57ba5fde98ef580ac6b162124ac8c982129ee1` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/constant/g | yes |
| `constant/polyMesh/boundary.gz` | 1333 | `f31ad822899aa5c571e334560ef14bc3706df671f6a9452046a6fcf7dc0cf3d4` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by refineMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/transportProperties` | 1107 | `45eb233d8ea748cc5bcd88576a771e05810515d2cf532130474a97a1fb3a6a76` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/constant/transportProperties | yes |
| `constant/turbulenceProperties` | 899 | `d73c9c11c91ceae7b9c84941413b10fc3b95d5796753dde329a08f0f210ea34f` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/constant/turbulenceProperties | yes |
| `log.Allrun.gz` | 246 | `f0ba028ce89e74b41a0fa84279d61aecc32c018662dad6f6c233e276bd112b7d` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/log.Allrun.gz | yes |
| `log.blockMesh.gz` | 2263 | `b3f7c7d388ed743a4a33d1e9528746ea49477fc903bcd4be4e52fe41f0dfa99b` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/log.blockMesh.gz | yes |
| `log.interIsoFoam.gz` | 2172791 | `1ae5b76713dc8cf39cf0f242a9958904afb1030b2909f0e9409fd049576efb6b` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/log.interIsoFoam.gz | yes |
| `log.refineMesh.1.gz` | 2076 | `440e33cd0168a88550fd19c8ea39f4c8a2f6f81009c9f1f9b197457366d7b5b9` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/log.refineMesh.1.gz | yes |
| `log.refineMesh.2.gz` | 2074 | `dc7b7566642e77cbff3481a2776bc3c04bd71a904a124bc130c065e18cd9414a` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/log.refineMesh.2.gz | yes |
| `log.setAlphaField.gz` | 1350 | `55f32d4f82332cf29389e966d16d9390746ccc3e9445ddc10f87488a2232897d` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/log.setAlphaField.gz | yes |
| `log.topoSet.1.gz` | 1508 | `cb22d311ab4613dd2a7cc487e799acd81df0e468ac244a94edf5063948699fae` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/log.topoSet.1.gz | yes |
| `log.topoSet.2.gz` | 1442 | `246f80fbb43dccc0895957ef806f169438342db9300d492b86e5b3f9a9b99076` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--discInReversedVortexFlow/log.topoSet.2.gz | yes |
| `system/blockMeshDict` | 1529 | `db0a1a12f3e9f7eff98feb73ad075dcf5dcf6aff4f11c2c61d316d9c941841dc` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/blockMeshDict |  |
| `system/controlDict` | 1812 | `cbd3c204e48b526d2a69f1bd90bed2519ba440e554e812d0ee5cad6ae818807e` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/controlDict | yes |
| `system/decomposeParDict` | 925 | `29500b7382f77213e68a40a0940f4907fb926c2666d1d8e64ec18e45be6fa2ff` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/decomposeParDict |  |
| `system/fvSchemes` | 1184 | `dab8b731ced80847cb07aecf0715051c0e0de4601481ed195be9552ff9b353a8` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/fvSchemes | yes |
| `system/fvSolution` | 1352 | `7c4ec1440ef86bb2f24b68d2f66fbe69a477751fcd0fc6d3dbabfedd4566fed7` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/fvSolution | yes |
| `system/refineMeshDict` | 1958 | `5ee2c97427f8d12ec939441fb1b1fb65b9282354a55f3f84bb19f74b053c0f32` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/refineMeshDict |  |
| `system/setAlphaFieldDict` | 982 | `ef0dc553abc912d23f7167e55fd7be28b51afb27fd3c75724909dfbab69ce17f` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/setAlphaFieldDict |  |
| `system/topoSetDict` | 1122 | `cca784ad2c9e1c302889b824a41ea045a3b317f1eb5c339a049bf4dcd7e1e705` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/topoSetDict |  |
| `system/topoSetDict2` | 1034 | `7a9d10bbd58692676a19172205d5026d8fea653777f1e428edb95d7cbd18ebc6` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/discInReversedVortexFlow/system/topoSetDict2 |  |
