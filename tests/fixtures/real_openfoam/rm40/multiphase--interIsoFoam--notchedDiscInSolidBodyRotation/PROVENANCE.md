# multiphase/interIsoFoam/notchedDiscInSolidBodyRotation (RRD RM-40, arm A)

The v2406 tutorial `multiphase/interIsoFoam/notchedDiscInSolidBodyRotation` as RRD RM-40 ran it: its own `Allrun`, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` (RM-40's header: `image` and `image_id`), `--cpus 2`, a 2700 s cap, `--network none` (`scripts/rm40.py` `run_case`, `scripts/rm39.py` `docker_argv` and `container_script`). Cut to what Courant's readers read, for T-GATE-READERS-1 (TRD VER-30, `tests/unit/test_rm40_reader_gaps.py`). A public tutorial; nothing of the SilentBench hidden split.

## Where it came from

- RM-40's kept logs (`log.<application>`, the utilities' logs, `log.Allrun`): the box's `/home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--notchedDiscInSolidBodyRotation/`, fetched on 28 Nov 2026 in one tarball, SHA-256 `408042f93b2c65342ce738555600bd60d17e1933d4bf43235edf8e8a62b269aa`, and checked against the box's copies. Each is the kept file's bytes, recompressed.
- `system/`, `constant/` and `0/`: the tutorial as the pinned image ships it (`$FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/`), copied out on the box on 28 Nov 2026 with `docker run --rm --pull never --network none ... tar -C $FOAM_TUTORIALS -czf - <case>` (tarball SHA-256 `d15af685efbc08f838fba664a652430c0b4bf7d3afb2360716ddd3385230928b`): the bytes the run started from (its `Allrun` writes none of these). `0/` holds only the tutorial's `0.orig/` files that `Allrun` restores and that RM-40's gate read with the same SHA-256.
- Rebuilt, because RM-40 did not keep the run's case directory: `constant/polyMesh` (each file the steps wrote) and `0/alpha.water`, made on the box on 28 Nov 2026 in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` by running only the tutorial's own pre-solver steps after `restore0Dir`, as its `Allrun` runs them (`blockMesh`, `setAlphaField`, `setFields`; `runApplication` from `$WM_PROJECT_DIR/bin/tools/RunFunctions`), in `docker run --rm --pull never --network none --cpus 2 --user 1002:1002 -v <work>:/work --entrypoint /bin/bash <image> -lc <steps>`, never the solver. Each file's SHA-256 is the one RM-40's gate read (`verify.base.stdout.gz`, `run.inputs`) where it read the file; each was written here with `gzip -9 -n`. Not here, and not rebuilt: the time directories, and `0/U` and `0/phi` as `interIsoFoam -postProcess -time 0` wrote them (the solver's own binary: not run). So the field checks find no time directory with fields later than `0/` here; the readers this node changes read the log, `system/fvSolution` and the mesh.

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
| `0/alpha.water.gz` | 22750 | `079d847d266bc57ce9a0da4e694d9473b71a6d522fdfd15c29fa563637c68df8` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by setFields; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `0/p_rgh` | 1057 | `c41344b3b16b5625ab578d11a8b0626c3c1eb59ba6adfb296ddad3ca02b4f452` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/0.orig/p_rgh (restored to 0/ by the tutorial's Allrun) | yes |
| `constant/g` | 939 | `d8ed5c5bd21222c9c2c733663a57ba5fde98ef580ac6b162124ac8c982129ee1` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/constant/g | yes |
| `constant/polyMesh/boundary.gz` | 1332 | `d3381aa4f533de644c08a32d34c4fd21be17c35d073fa00b346bdf84414d3c20` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/faces.gz` | 999631 | `14cc38dc99ab8ba7bc202392be4c490c104fd8b2be8b8964f63b238566ca0c08` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/neighbour.gz` | 98009 | `093db63cf6613a9ea5d0949a2385ffc8530f46a20b7a6f4cb14a1c402ef36ad0` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/owner.gz` | 197341 | `958a8962d88159987715a1be14729865c268064bcd44564e6bf7672e979e4ba1` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/polyMesh/points.gz` | 351898 | `ad30261a2f82d5b120b156005048794862f94f19ccca95f6ba73672dfdd968e9` | rebuilt on the box on 28 Nov 2026 in the pinned image by the tutorial's own pre-solver steps (written by blockMesh; no solver run), tarball SHA-256 f64e9bd8...0927 | yes |
| `constant/transportProperties` | 1099 | `cccb4ab8f86deba89fa48269145a6a54899b1bf95a0a25d675718578b6cded1d` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/constant/transportProperties | yes |
| `constant/turbulenceProperties` | 899 | `d73c9c11c91ceae7b9c84941413b10fc3b95d5796753dde329a08f0f210ea34f` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/constant/turbulenceProperties | yes |
| `log.Allrun.gz` | 189 | `b4b78d43539919138f5213ac3479647b7276f19acd4c5924a1903619737824c7` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--notchedDiscInSolidBodyRotation/log.Allrun.gz | yes |
| `log.blockMesh.gz` | 2263 | `bb38f52ce37e8a93fe384808ae87d8601cba7e446dacde74963e54676c43fb86` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--notchedDiscInSolidBodyRotation/log.blockMesh.gz | yes |
| `log.interIsoFoam.gz` | 1056497 | `3c9f7ac68cee4b14cbc89d8afe9c8cfb860da638739d505c5b68424c86c6e2f4` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--notchedDiscInSolidBodyRotation/log.interIsoFoam.gz | yes |
| `log.interIsoFoam.postProcess.gz` | 1878 | `9f0b1001a4b39d3ff38718f0be101eaddf271ccedef48ab343cccfddffcb3946` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--notchedDiscInSolidBodyRotation/log.interIsoFoam.postProcess.gz | yes |
| `log.setAlphaField.gz` | 1350 | `cac149838afffa7bef9e7b290a6878f9ffc8ea4edc95eeba04e8a0072e572da5` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--notchedDiscInSolidBodyRotation/log.setAlphaField.gz | yes |
| `log.setFields.gz` | 1405 | `3bdd8a38c7ac9f9b70e4c1af9ed73f85362c8ba72e59b923b8943447fcf71e13` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--interIsoFoam--notchedDiscInSolidBodyRotation/log.setFields.gz | yes |
| `system/blockMeshDict` | 1529 | `db0a1a12f3e9f7eff98feb73ad075dcf5dcf6aff4f11c2c61d316d9c941841dc` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/system/blockMeshDict |  |
| `system/controlDict` | 1744 | `9ba729062436f1b464f5b7c69c47f81799d39d293c7c1d77fdd18eed2bd054b1` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/system/controlDict | yes |
| `system/fvSchemes` | 1238 | `5f21e3b97a367f0746ded01ac66ab5cb141ae7fc8251ae7a6f66fe58d29f67a2` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/system/fvSchemes | yes |
| `system/fvSolution` | 1352 | `1f0a4d1b6484bae5515c032127fd8cc8924ff774e7facda01cf7bdf98b8655e2` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/system/fvSolution | yes |
| `system/setAlphaFieldDict` | 1000 | `e56a375efecac58459504d9dd79a35bbb1748af9253da639a677956abb3bd446` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/system/setAlphaFieldDict |  |
| `system/setFieldsDict` | 1027 | `4770675e7d66312d29e60f112ca86a201125f6c355ddc13c25955a780f2a1d1e` | the pinned image's $FOAM_TUTORIALS/multiphase/interIsoFoam/notchedDiscInSolidBodyRotation/system/setFieldsDict |  |
