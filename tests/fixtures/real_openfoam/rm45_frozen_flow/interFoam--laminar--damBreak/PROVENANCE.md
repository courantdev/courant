# multiphase/interFoam/laminar/damBreak/damBreak with PIMPLE/frozenFlow yes (RRD RM-45 part A, set frozen_flow)

The v2406 tutorial `multiphase/interFoam/laminar/damBreak/damBreak` as RRD RM-45 part A ran it, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`, with one edit: `system/fvSolution` `PIMPLE/frozenFlow yes` (`RM-45-fault-sets.json`, set `frozen_flow`). Cut to what Courant's readers read, for T-FROZEN-FLOW-MOTION (TRD VER-30, amended 18 Dec 2026; `tests/unit/test_frozen_flow.py`). A public tutorial; nothing of the SilentBench hidden split. Held-in (RM-45 part A); seen from 18 Dec 2026.

## Where it came from

- RM-45 part A's kept case, `frozen_flow--frozen_flow--multiphase--interFoam--laminar--damBreak--damBreak`, fetched from box 3 on 18 Dec 2026 as one tarball, SHA-256 `f72759a6c1f7d16efc8ce926a6268ec2aef65ec00e237e0ce6adb34356a43022`. Each file here is the kept file's bytes; `log.interFoam`, `0/alpha.water`, `1/p` and the four large `constant/polyMesh` files are recompressed with gzip level 9, no name, mtime 0. Every other time directory (0.05 to 0.95) is left out: no reader reads it (RM-45's `run.inputs` lists none).

## RM-45's verdicts on the whole case (courant 1.0.2)

- default: insufficient, VER-5.17 (insufficient.reading_incomplete)
- `--checks next`: accept, VER-5.6 (no reason)

## Files

SHA-256 and size of each file's bytes (of the decompressed bytes for a `.gz` this note recompressed). "Read by RM-45's gate": yes when RM-45's `--checks next` verdict lists the path (or the path without `.gz`) with the same SHA-256 (`run.inputs`).

| File | Bytes | SHA-256 | Read by RM-45's gate |
|---|---|---|---|
| `0/U` | 1276 | `21d568865e2e58a32cc5de8588ff444f23610b8cb609768b587e2d5314b61e9f` | yes |
| `0/alpha.water.gz` | 5930 | `a7b38a8200ac91fbe264bc00a08b324e97a40fe08dfaba03f6e698a49332f245` | yes |
| `0/p_rgh` | 1393 | `2b038ed30792ba733b325b18b76c56f5feb0257bfc154d653c675c5832ef210d` | yes |
| `1/U` | 1335 | `63260a03406b10cac95dd3bb064b5e52047330f8704bf24b4e864bf49065faef` | yes |
| `1/p.gz` | 23702 | `6e181ecd83a9d8bd1d16bcf1bb7c24f7e020f0b76d69ac8c91de289c8926355b` | yes |
| `1/phi` | 1456 | `ab7ad7f9c07d11236255e03f05122d99ed5f08459b744143781c947bdcae00a1` | yes |
| `Allclean` | 340 | `b0638622510e7f58eb29f287328f82f1ea320c5c28c2a7cd281f792b0867899c` | yes |
| `Allrun` | 425 | `f0f27b34d26c21c542129984386a8477b5c499080ae9ab1a345da7f314513178` | yes |
| `constant/g` | 909 | `6231a2b1a2d8dce58868cfe88f61e0b79a4c9c0fedc9f6dc88bb273ac406173c` | yes |
| `constant/polyMesh/boundary` | 1634 | `aa8cc2880fe64d5656cb40c211081453bfc22dd77d677cefb4c29f1d1a4f94d1` | yes |
| `constant/polyMesh/faces.gz` | 203706 | `4099e1585edb1851379da7ff1f53e02849c127f0e7e1695a044c05d632614656` | yes |
| `constant/polyMesh/neighbour.gz` | 21068 | `e34a17b9127a8a559335e782c8fb4c6444430e85ea43981c6e31710eafe0b396` | yes |
| `constant/polyMesh/owner.gz` | 42312 | `c805e6d64a4cb87fe324d81e5c493588cd2f5a535d3675669ff70e56468ad4cb` | yes |
| `constant/polyMesh/points.gz` | 149173 | `f81a33152279e1a0d83897fb1a411651b008fa69d434facf4ab2f195a5c8c770` | yes |
| `constant/transportProperties` | 1086 | `e551885d9f56abf48296335a7ab44b48294af95be9d57a360cc86438cc2ac503` | yes |
| `constant/turbulenceProperties` | 871 | `39744c30bd3926cbcdf7cbe5440b4029764619b07f0e09885cc819fc40688e8a` | yes |
| `log.Allrun` | 117 | `10b3e2665a47cfcb0043b9009b8e3b3ef85695239b2de90827a3d9762f04d46b` | yes |
| `log.blockMesh` | 3345 | `8e4a53f98965432313369cf31bd628c4a78e22eca0d5d99c027026cba0853d80` | yes |
| `log.interFoam.gz` | 28192 | `f4e5c420a3fdfdecbc3ce254b0eab26625d88b3e9450c577b9175b588aeb6de7` | yes |
| `log.setFields` | 1502 | `f576a02fa2e310045a467ca648e90cb80e7fff80e5e7d94c7ad7c704529ba4fd` | yes |
| `system/controlDict` | 1315 | `d010b820a721c0d74f265e189aeef8dd429483c728585eb0b13328dcaf30753b` | yes |
| `system/fvSchemes` | 1286 | `13cf30d69d79f0378b0aab47cd7db0b81a716523dfa0cdce5a3cfd418ccecc59` | yes |
| `system/fvSolution` | 1965 | `46eb0b47a515bdc961d6edbe42ab36c092b8073fb9ca1b8aa31999621d0bb058` | yes |
| `system/sampling` | 700 | `e740a9d1dd80e0a6852a85f4a519bb5b8d289757668a953594e30c7ed84ee14f` | yes |
