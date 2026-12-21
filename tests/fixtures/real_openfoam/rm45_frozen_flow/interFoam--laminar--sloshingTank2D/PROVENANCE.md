# multiphase/interFoam/laminar/sloshingTank2D with PIMPLE/frozenFlow yes (RRD RM-45 part A, set frozen_flow)

The v2406 tutorial `multiphase/interFoam/laminar/sloshingTank2D` as RRD RM-45 part A ran it, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`, with one edit: `system/fvSolution` `PIMPLE/frozenFlow yes` (`RM-45-fault-sets.json`, set `frozen_flow`). Cut to what Courant's readers read, for T-FROZEN-FLOW-MOTION (TRD VER-30, amended 18 Dec 2026; `tests/unit/test_frozen_flow.py`). A public tutorial; nothing of the SilentBench hidden split. Held-in (RM-45 part A); seen from 18 Dec 2026.

## Where it came from

- RM-45 kept this run's case (28 MB) on the box and it was not pulled. Re-run by T-FROZEN-FLOW-MOTION on box 3 on 18 Dec 2026 in the pinned image, in its own directory `/home/boxes/fix-t-frozen-flow-motion/`: `docker run --rm --pull never --network none --cpus 1 --user 1002:1002 ... opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`, the tutorial copied from `$FOAM_TUTORIALS`, `PIMPLE/frozenFlow yes` set with `foamDictionary` (RM-45's one edit), its own `Allrun` under a 480 s cap, exit 0. Every file RM-45's verdict read has the SHA-256 RM-45's verdict lists (`run.inputs`) but the three logs of solvers and utilities: `log.interFoam` differs only in its banner (Date, Time, Host, PID) and its ExecutionTime and ClockTime lines, `log.blockMesh` and `log.setFields` in their banners. `0/alpha.water.gz`, `40/U.gz` and `40/p.gz` are the solver's own gzip output, kept as written (their SHA-256 is of the file's bytes, as RM-45's `run.inputs` lists it). `log.interFoam` is gzipped here (level 9, no name, mtime 0). Only the time directories `0` and `40` (the last) are kept.

## RM-45's verdicts on the whole case (courant 1.0.2)

- default: insufficient, VER-5.5 (insufficient.no_residuals)
- `--checks next`: accept, VER-5.6 (no reason)

## Files

SHA-256 and size of each file's bytes (of the decompressed bytes for a `.gz` this note recompressed). "Read by RM-45's gate": yes when RM-45's `--checks next` verdict lists the path (or the path without `.gz`) with the same SHA-256 (`run.inputs`).

| File | Bytes | SHA-256 | Read by RM-45's gate |
|---|---|---|---|
| `0/U` | 1132 | `0c22a087a3d59ba9851c07d6f1eb1faa81c5e60196388d70ca5e52da5322b2f8` | yes |
| `0/alpha.water.gz` | 449 | `1bbd1c10fef2737609115edc028776571eb707e153ae14664c1667d0d476c510` | yes |
| `0/p_rgh` | 1089 | `8ed01900fa89c7ef65a526456070aa4d662c873f253e68c2a1cf67d77d090626` | yes |
| `40/U.gz` | 1935 | `639a4a786f86c609281ce3dcbf2c33bd2474bf57c57f95bbcf66bd47e9a57c31` | yes |
| `40/p.gz` | 757 | `7f53a468da6707fddf35e4b39f1c0fa9ee1b081501c2d65f7f7266a96f65c992` | yes |
| `Allclean` | 261 | `667a8ef26c273ba36372e1aee093bf45bd7cd40e8d3e94e917330ee774f35d99` | yes |
| `Allrun` | 475 | `96009e46f1dc437f825169e7a4468c54f8fd60fefcd68e91699b70c42753a36c` | yes |
| `constant/dynamicMeshDict` | 1194 | `c3bd9259aaf6152762c52b4d7e85460d026de20563b93d2c4d62df8f93039142` | yes |
| `constant/g` | 909 | `01f487d28e6c8fa1d75e6f5991c292320359b17077c1cd80f2db809c871fe627` | yes |
| `constant/polyMesh/boundary` | 1329 | `9c5c5296d3c7142215f90d410caaed20e5569bfe999e5d006653f76373e651ca` | yes |
| `constant/transportProperties` | 1083 | `dbb084741f3b7dcadef200af0ece5a4a93fe9503eb09a77d26530bf29301b175` | yes |
| `constant/turbulenceProperties` | 871 | `39744c30bd3926cbcdf7cbe5440b4029764619b07f0e09885cc819fc40688e8a` | yes |
| `log.Allrun` | 117 | `10b3e2665a47cfcb0043b9009b8e3b3ef85695239b2de90827a3d9762f04d46b` | yes |
| `log.blockMesh` | 2543 | `47952296e689e8047d222892fac00f6b750ae41a196cc6a967b9cd7ff81c8792` |  |
| `log.interFoam.gz` | 790267 | `00333da8152015368828fef009b28398cfdd367a645f12305f1c5cded5bb3b6e` |  |
| `log.setFields` | 1505 | `b463736608705105733fbf4ac1b00dbb282d62150a71f49ca602297fd2f5e3c6` |  |
| `postProcessing/probes/0/p` | 33693 | `7c83117f3d7798ed534a0cf722cfe8e9c665a84af594b21f448a9044a6944ace` | yes |
| `system/controlDict` | 2037 | `37a13e5dc517d983696b51baddd64521d42efd0f8e8dc09e150b6ec4b3a16cfb` | yes |
| `system/fvSchemes` | 1275 | `753bef07338ef986ae3bfbe17403bf2dc9cc15914c247b9d0a71b7baad85a5fb` | yes |
| `system/fvSolution` | 2328 | `8644a6b14d2d9c3430982e2b61eb7746024685a9e6c614ddbcb010cb77c11856` | yes |
