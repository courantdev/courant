# rhoPimpleFoam LES pitzDaily with `simulationType laminar` (RM-45 part A, shortened)

RM-45 part A's run `laminar_compressible--laminar_on_turbulent--compressible--rhoPimpleFoam--LES--pitzDaily`
(held-in; RM-45-fault-sets.json, set `laminar_compressible`): v2406's
`compressible/rhoPimpleFoam/LES/pitzDaily` with `constant/turbulenceProperties` `simulationType`
set to `laminar`. Kept on box 3 as `/home/boxes/rm45a-work/kept/<run>.tar.gz`
(sha256 d900425c45e2001ab45ff524a48757baaab2bca7ab12d68b3aa53ea73dd6cc6b); its whole log
(64,603,894 bytes, 30,000 steps to endTime 0.3) has sha256
2f1454d0245ce775c823240c1b116479e73bcf3f339985029a8aadc952756f58, the record's `app_log_sha256`.

This fixture is that case's `0/`, `constant/` and `system/` (and `log.blockMesh`) as kept, with one
edit, `system/controlDict` `endTime 0.3` -> `0.001` (100 steps), solved again on box 3 on 18 Dec 2026
(T-LAMINAR-RM45) on the pinned image (`opencfd/openfoam-default@sha256:dd5aa206...`, `--cpus 1
--network none`, `rhoPimpleFoam`, 7 s), so the log is the solver's own and small. Its log
(217,020 bytes) has sha256 387b59e5fa35f0fdb9dbf41f8e7e919ba0d5f311b20b621b40e0eb511d6904fe.

Trimmed to what the verdict reads (its manifest): `0.001/` keeps T, U, p, phi and `uniform/`
(the fieldAverage means, `*_0` and rho are dropped: no reader reads them); the mesh, the log and
`0.001/` are gzipped (`gzip -9n`). `0/U` (sha256 b362b6d9...e2c5) and
`constant/turbulenceProperties` (834ea0d4...f43f) are byte for byte RM-45's (its verdict's manifest).

Judged with the worktree's courant at 685700c2 (before T-LAMINAR-RM45), this fixture gives RM-45's
verdicts: accept VER-5.6 in zone 1 (`rhoPimpleFoam_RAS_cavity`) under the default and under
`--checks next`, the same decided checks, no laminar finding; every document field equal to the
whole run's but `run.id`. The Reynolds and inflow readers read the mesh and fields uncompressed, as
v2406 writes them: the tests unpack it (`test_laminar_regime._unpack`).
