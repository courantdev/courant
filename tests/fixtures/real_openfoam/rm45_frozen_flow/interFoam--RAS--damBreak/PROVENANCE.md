# multiphase/interFoam/RAS/damBreak/damBreak with PIMPLE/frozenFlow yes (RRD RM-45 part A, set frozen_flow)

The v2406 tutorial `multiphase/interFoam/RAS/damBreak/damBreak` as RRD RM-45 part A ran it, serial, in the pinned image `opencfd/openfoam-default@sha256:dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a`, with one edit: `system/fvSolution` `PIMPLE/frozenFlow yes` (`RM-45-fault-sets.json`, set `frozen_flow`). Cut to what Courant's readers read, for T-FROZEN-FLOW-MOTION (TRD VER-30, amended 18 Dec 2026; `tests/unit/test_frozen_flow.py`). A public tutorial; nothing of the SilentBench hidden split. Held-in (RM-45 part A); seen from 18 Dec 2026.

## Where it came from

- RM-45 part A's kept case, `frozen_flow--frozen_flow--multiphase--interFoam--RAS--damBreak--damBreak`, fetched from box 3 on 18 Dec 2026 as one tarball, SHA-256 `a646b457105b3ce8248152293e47515db0f5a471c66ad9952f723ed6fcfd30bc`. Each file here is the kept file's bytes; `log.interFoam`, `0/alpha.water`, `1/p` and the four large `constant/polyMesh` files are recompressed with gzip level 9, no name, mtime 0. Every other time directory (0.05 to 0.95) is left out: no reader reads it (RM-45's `run.inputs` lists none).

## RM-45's verdicts on the whole case (courant 1.0.2)

- default: insufficient, VER-5.17 (insufficient.reading_incomplete)
- `--checks next`: accept, VER-5.6 (no reason)

## Files

SHA-256 and size of each file's bytes (of the decompressed bytes for a `.gz` this note recompressed). "Read by RM-45's gate": yes when RM-45's `--checks next` verdict lists the path (or the path without `.gz`) with the same SHA-256 (`run.inputs`).

| File | Bytes | SHA-256 | Read by RM-45's gate |
|---|---|---|---|
| `0/U` | 1276 | `21d568865e2e58a32cc5de8588ff444f23610b8cb609768b587e2d5314b61e9f` | yes |
| `0/alpha.water.gz` | 5930 | `a7b38a8200ac91fbe264bc00a08b324e97a40fe08dfaba03f6e698a49332f245` | yes |
| `0/epsilon` | 1445 | `78b60bcc3a1c71a9ca62859dbd0543ef8b19e6e108c374f6954fd7616c06e7e1` | yes |
| `0/k` | 1427 | `449b973a04067f7f6207050772d65fccc9b85bbe53e03d9b67c9c895cefd14d5` | yes |
| `0/nuTilda` | 1307 | `c7d0871726e206593d8fb28a2f8c9194b23dbfedc088639d4bc34f61efe2378e` | yes |
| `0/nut` | 1384 | `114c749e3a75f1136ddfaf2d2cfee5d6fbd5ebcbb051dfc349fc05cf0ff4083f` | yes |
| `0/p_rgh` | 1393 | `2b038ed30792ba733b325b18b76c56f5feb0257bfc154d653c675c5832ef210d` | yes |
| `1/U` | 1335 | `63260a03406b10cac95dd3bb064b5e52047330f8704bf24b4e864bf49065faef` | yes |
| `1/epsilon` | 1606 | `663be1ef727a6323d633e30713f54d5dc6a13daa5cb1b3354df7db1df2a9de38` | yes |
| `1/k` | 1486 | `615323d16c67dd32f377decba294bf7d1bd697f7feab0ea7ef70e8dfa3bb6c90` | yes |
| `1/nut` | 1545 | `77b9c939acfce2e83bd7a0140d95616dd294770251c53acbefcc839a77e1dfc4` | yes |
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
| `constant/transportProperties` | 1085 | `f72d9d6f42ef24bf8454e7a64a56232a66c3e47bb29e22259b7fbd786174b7e6` | yes |
| `constant/turbulenceProperties` | 991 | `f88a8e9fe7e384fb522449d297fe8552621d790d58a9f8b06569627bf8356831` | yes |
| `log.Allrun` | 117 | `10b3e2665a47cfcb0043b9009b8e3b3ef85695239b2de90827a3d9762f04d46b` | yes |
| `log.blockMesh` | 3345 | `b63f067a199277decd8627d2779dbd5f3db4909ea0ada4bd8b1ff3ecad8e3f14` | yes |
| `log.interFoam.gz` | 28373 | `2c56b67d454a4a00982b9ed04716cd9244aaf5001000744a514d1731d28d4eb7` | yes |
| `log.setFields` | 1502 | `f5ceb2dfe8632ad7f7ce6ffb66c3579387089cdd11fd09360e5cd1e4b1bbf534` | yes |
| `system/controlDict` | 1272 | `af232604930f03f938530afd4c7316e9d946c35e45a1889d4622d43987b4f21a` | yes |
| `system/fvSchemes` | 1363 | `71e2f4830ed29f3367ddbaa9ff5b67ef330d2ec2772cb49375dc466be2fe3d38` | yes |
| `system/fvSolution` | 2008 | `ba265f2749166b6336df6c1e01f6e664d0743a4992f286c326738c1d787b394f` | yes |
