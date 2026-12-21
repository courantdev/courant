# y+ fixtures (T-YPLUS, TRD FLD-8), 16 Dec 2026

Both written by `opencfd/openfoam-default:2406`, one core, through `scripts/heavy`.

- `pitzDaily/`: the shipped tutorial `$FOAM_TUTORIALS/incompressible/simpleFoam/pitzDaily`,
  unmodified: `blockMesh`, `simpleFoam` (converged at step 282), then
  `simpleFoam -postProcess -func yPlus -latestTime`. Kept: the initial `0/`, the solved
  `282/` fields (U, k, nut, p, epsilon, and the yPlus the function object wrote), gzipped;
  `postProcessing/yPlus/0/yPlus.dat`; `log.simpleFoam.gz` and `log.yPlus`; `constant/` and
  `system/` dictionaries. Its mesh is byte for byte
  `tests/fixtures/real_openfoam/polymesh/simpleFoam_pitzDaily/constant/polyMesh` (points, faces,
  owner, neighbour, boundary compared), so the tests copy that one rather than a second copy.
  The function object's log: upperWall y+ 4.41787 to 14.4656 (average 9.38561), lowerWall
  0.238235 to 26.3172 (average 15.1876), 223 and 250 faces.
- `cavity_ras/`: the solver's own y+ for `tests/fixtures/field_oracle/piso-ras-cavity/case`
  (pisoFoam RAS cavity, v2406, time 0.1): `pisoFoam -postProcess -func yPlus -time 0.1`. Kept:
  `0.1/yPlus`, `postProcessing/yPlus/0/yPlus.dat` and `log.yPlus`. The tests overlay them on a
  copy of that case. movingWall y+ 11.6438 to 15.5361 (average 13.7042), fixedWalls 0.184788 to
  11.6438 (average 1.15489), 20 and 60 faces.
