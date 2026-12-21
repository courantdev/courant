# PDRFoam pipeLattice with `simulationType laminar` (RM-45 part A)

RM-45 part A's run `explicit_momentum--laminar_on_turbulent--combustion--PDRFoam--pipeLattice`
(RM-43's measured half; RM-45-fault-sets.json, set `explicit_momentum`): v2406's
`combustion/PDRFoam/pipeLattice` with `constant/turbulenceProperties` `simulationType` set to
`laminar`. Kept on box 3 (sha256 bbce10422a1d5299418bbf946241cb589b52a86a8b6b7e766b1fddc904f6d163).

Three files of it, byte for byte: `log.PDRFoam` (455,275 bytes, sha256
f83b9c0d673c28edbe58267201216ee68c4d01ea90f6de868d553ebb33cb6890, the record's `app_log_sha256`;
here gzipped, `gzip -9n`), `constant/turbulenceProperties` (sha256 997322bd...3e44) and `0/U`
(sha256 7f71687d...c8d2). The whole case (its verdict's manifest, 4.8 MB gzipped with the
`5e-06/polyMesh` it read) was judged on the laptop and gave RM-45's two documents byte for byte
(insufficient VER-5.21 under the default, accept VER-5.6 in zone 2 under `--checks next`); it is
not committed (T-LAMINAR-RM45).

What it shows: the file says `laminar`, and the log says `Selecting RAS turbulence model
PDRkEpsilon` and solves `epsilon` and `k` at every step. v2406's PDRFoam builds a
`compressible::RASModel` directly (applications/solvers/combustion/PDRFoam/createFields.H:49), and
`RASModel::New` reads the `RAS` dictionary only (src/TurbulenceModels/turbulenceModels/RAS/RASModel/
RASModel.C:138), never `simulationType`: the edit did not reach the solver.
