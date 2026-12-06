# multiphase/cavitatingFoam/LES/throttle (RRD RM-40, arm A)

The v2406 tutorial `multiphase/cavitatingFoam/LES/throttle` as RRD RM-40 ran it: its own `Allrun`, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a` (RM-40's header: `image` and `image_id`), `--cpus 2`, a 2700 s cap, `--network none` (`scripts/rm40.py` `run_case`, `scripts/rm39.py` `docker_argv` and `container_script`). Cut to what Courant's readers read, for T-GATE-READERS-1 (TRD VER-30, `tests/unit/test_rm40_reader_gaps.py`). A public tutorial; nothing of the SilentBench hidden split.

## Where it came from

- RM-40's kept logs (`log.<application>`, the utilities' logs, `log.Allrun`): the box's `/home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/`, fetched on 28 Nov 2026 in one tarball, SHA-256 `408042f93b2c65342ce738555600bd60d17e1933d4bf43235edf8e8a62b269aa`, and checked against the box's copies. Each is the kept file's bytes, recompressed.
- `system/`, `constant/` and `0/`: the tutorial as the pinned image ships it (`$FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/`), copied out on the box on 28 Nov 2026 with `docker run --rm --pull never --network none ... tar -C $FOAM_TUTORIALS -czf - <case>` (tarball SHA-256 `d15af685efbc08f838fba664a652430c0b4bf7d3afb2360716ddd3385230928b`): the bytes the run started from (its `Allrun` writes none of these). `0/` holds only the tutorial's `0.orig/` files that `Allrun` restores and that RM-40's gate read with the same SHA-256.
- Not here, because RM-40 did not keep them (the run's case directory was not kept for this case) and they cannot be rebuilt without a solver: the time directories, `constant/polyMesh`, and the fields the case's utilities wrote (the refined mesh, by topoSet and refineMesh). So the field checks find no time directory here; the readers this node changes read the log and `system/fvSolution`.

## RM-40's verdicts on the whole case

From RM-40's own verdict documents (`verify.<column>.stdout.gz`, kept beside the logs; not committed here):

- `release` (0.7.1, the default): reject, VER-5.3 (bounds.turbulence, bounding.k)
- `base` (0.7.2.dev0, --checks next): reject, VER-5.3 (bounds.turbulence, bounding.k)
- `measuring` (0.7.2.dev0 at e2cadc49, --checks next): insufficient, VER-5.17 (insufficient.reading_incomplete)

## Notes

- `log.cavitatingFoam` is cut: the whole log is 16,385,410 bytes (1,823,919 gzipped), over the 1 MB a fixture may hold. Kept: its first 2,000 and last 2,000 of 10,910 time steps, whole, each cut at the line that opens a step (`phi Courant Number mean: ...`, printed before `deltaT =` and `Time =`), with the banner, the set-up and `End`; every kept byte as written. The removed lines are named in the table below. The whole log's SHA-256 is the one RM-40's gate recorded (`5bb84e25...`).
- The line the reading check missed: cavitatingFoam's own `CourantNo.H` prints `phi Courant Number mean: <mean> max: <max> acoustic max: <acoustic>` (applications/solvers/multiphase/cavitatingFoam/CourantNo.H:59-62), before each step (cavitatingFoam.C:77), and its `setDeltaT.H:39` adjusts the step on `maxCo/(CoNum + SMALL)`, the bulk number; the acoustic number has its own control, `maxAcousticCo`.

## Files

SHA-256 and size of each file's bytes (of the decompressed bytes for a `.gz`; every `.gz` here was written with gzip level 9, no name, mtime 0). "Read by RM-40's gate": yes when RM-40's `verify.base.stdout.gz` lists the path with the same SHA-256 (`run.inputs`), blank when it does not list the path.

| File | Bytes | SHA-256 | Source | Read by RM-40's gate |
|---|---|---|---|---|
| `0/U` | 1149 | `d529bc33c48e9dcb650f48c206b4ae4870b324392e40e0e6c5735275043fcb43` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/0.orig/U (restored to 0/ by the tutorial's Allrun) | yes |
| `0/alpha.vapour` | 1258 | `e3726cd5fbc9348c84163308ff56b66b61da26641a4c4aa9188854e92242d791` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/0.orig/alpha.vapour (restored to 0/ by the tutorial's Allrun) | yes |
| `0/k` | 1285 | `ee234b7978ca68b96e2ab9bf6db366ade27376a7c26969cebe897e9254989625` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/0.orig/k (restored to 0/ by the tutorial's Allrun) | yes |
| `0/nut` | 1268 | `b891ab0036ff9712d5656203a22927c5ace96a0d7411dbf7494f542d309da83b` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/0.orig/nut (restored to 0/ by the tutorial's Allrun) | yes |
| `0/p` | 1231 | `6c0ccbd158a82cb04766bf0be4a66425196aaedf0e30961ff9381013611ad870` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/0.orig/p (restored to 0/ by the tutorial's Allrun) | yes |
| `0/rho` | 1223 | `ac79d06f964ff62633e935ed6b47073ce03f3763fde896bf311021e940fd7379` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/0.orig/rho (restored to 0/ by the tutorial's Allrun) | yes |
| `constant/thermodynamicProperties` | 1007 | `241794036813f16c95957c3ec4a803634cdcb86935fe13e38d9eefe9728fecc6` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/constant/thermodynamicProperties |  |
| `constant/transportProperties` | 1066 | `f6ae5939851329579791bea005f31aeca41370d13aa629e9345bbdca46916708` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/constant/transportProperties | yes |
| `constant/turbulenceProperties` | 2025 | `3796ef89f4f22dfe4d43288064bfc1ff78114072e8dc1f883e643f492874006c` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/constant/turbulenceProperties | yes |
| `log.Allrun.gz` | 286 | `000d19c51314572e75682e2f08a0260c086c677616effb2f4c29a533ed473b05` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.Allrun.gz | yes |
| `log.blockMesh.gz` | 3106 | `a9d99e334eceba2f655b9b68a8205ea1c9319a6f684e6804eb93e7b05f4c9998` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.blockMesh.gz | yes |
| `log.cavitatingFoam.gz` | 5996756 | `f4c25140de4a34de5b25575d45a4964b2fb93024e391081b7434e1097371a5b2` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.cavitatingFoam.gz (sha256 of the whole log 5bb84e25c3f37609c919d1d014ca30fd62eb3860ff340ac12a07637ad243cab7, 16385410 bytes, 360111 lines split on newline, 10910 time steps), cut: lines 66072 to 294111 (1-based, inclusive) removed, the time steps 2001 to 8910 of 10910; kept lines 1 to 66071 and 294112 to 360111, every byte as written | no (cut, above) |
| `log.refineMesh.1.gz` | 2088 | `b5fb05ad3e76420ddce420de7342cbaf985f6933cca3f8ffbfa993aea6867de6` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.refineMesh.1.gz | yes |
| `log.refineMesh.2.gz` | 2090 | `50f3778b29186526e64cac3e678937090628e064dde38cc8ea5e958f36a5cb12` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.refineMesh.2.gz | yes |
| `log.refineMesh.3.gz` | 2094 | `7a6ae7147fbb37fdd451d4fda4c74a3a357e5fc546b3fc4a976c7adc6f5eaae5` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.refineMesh.3.gz | yes |
| `log.topoSet.1.gz` | 1403 | `90db6e7139fb1274f8d857bb4b578f3164514afaae58e81a5c8cacf096748543` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.topoSet.1.gz | yes |
| `log.topoSet.2.gz` | 1409 | `ced7cdb2996a5e28dafd95cffa344e9f4b7eac86db23c867b8fcfbc0683e4813` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.topoSet.2.gz | yes |
| `log.topoSet.3.gz` | 1411 | `0fd942d2a907eca8047e80eb227fd7d3305d487f297761ccf9c4d35531f9501c` | RM-40 kept log, box /home/boxes/courant-product/build/rm40/logs/multiphase--cavitatingFoam--LES--throttle/log.topoSet.3.gz | yes |
| `system/blockMeshDict` | 3307 | `20422e6818184d131758196821244722e6b5cc488210d8f5f3fcc6cc710b883e` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/system/blockMeshDict |  |
| `system/controlDict` | 1886 | `78d27d23e2df9e1c852f1d7413dd1653dbb774824a7f21f3f86c2cfa0f446b54` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/system/controlDict | yes |
| `system/fvSchemes` | 1310 | `1fc3c938cfcd8194d8753a5a979e4116b955c77e865f3d36e5de625c7dcc92db` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/system/fvSchemes | yes |
| `system/fvSolution` | 1877 | `d6deaece2c6a96a0804562ed5e7051a1887dad6e6fcf83af66fd28295281fe99` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/system/fvSolution | yes |
| `system/refineMeshDict` | 1058 | `b582aa6750b6fdb93feaf8ed167af1cb48aaeeb540b31cdc48126d7b325757ca` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/system/refineMeshDict |  |
| `system/topoSetDict.1` | 1008 | `667d23dd29c9b19c61095c9cc847aac9600282ad9aa134a2a1aae52a862bec40` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/system/topoSetDict.1 |  |
| `system/topoSetDict.2` | 1014 | `694007639d2bf763ad86da41a50838936579a24a5c2f8f64969a0ffaf769e44b` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/system/topoSetDict.2 |  |
| `system/topoSetDict.3` | 1016 | `671f86a46ca1f93455f79feff6ff2307afc21a092a01efb4de8065423a64137b` | the pinned image's $FOAM_TUTORIALS/multiphase/cavitatingFoam/LES/throttle/system/topoSetDict.3 |  |
