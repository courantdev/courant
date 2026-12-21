#!/bin/bash
# T-REGION-LAMINAR (TRD VER-37): the `converged` case of make_case.py, solved on two ranks and not
# reconstructed. Runs inside opencfd/openfoam-default:2406 with a directory holding make_case.py's
# `converged` output mounted at /case; it writes /case/parallel. The settings are converged's,
# unchanged; only system/decomposeParDict and each region's copy of it are added (simple,
# 2 x 1 x 1: each rank holds half of each region along x). blockMesh, splitMeshRegions -cellZones -overwrite (with 0/ set aside, as
# run.sh does), decomposePar -allRegions, then chtMultiRegionSimpleFoam -parallel on 2 ranks.
# reconstructPar is not run: the result is in processor0/ and processor1/ only.
#
# As solved (16 Dec 2026, pinned image, --cpus 2, one attempt after the decomposeParDict fix; no
# other setting changed): 3000 iterations to endTime in 121 s, nProcs 2. The last step's initial
# residuals: air Ux 2.21e-10, Uy 1.26e-9, h 1.21e-11, p_rgh 1.18e-8 (GAMG at its 1000-iteration
# cap), plate h 3.19e-12. wallHeatFlux at 3000: plate_to_air -0.1626499276 W, air_to_plate
# 0.1626499276 W (the serial run's to the digits printed).
# Committed in parallel/: the dictionaries, 0/ and each rank's 0/<region>/ as decomposePar wrote
# them, each region's and each rank's region mesh (boundary, faces, neighbour, owner, points),
# each rank's 3000/<region>/ fields but wallHeatFlux, the solver's log and the wallHeatFlux
# tables (gzipped, but 0/ and the dictionaries). Not committed: constant/polyMesh,
# constant/cellToRegion, the zone and addressing files, uniform/, the other logs.
set -e
source /usr/lib/openfoam/openfoam2406/etc/bashrc 2>/dev/null || true
rm -rf /case/parallel
cp -r /case/converged /case/parallel
cd /case/parallel
cat > system/decomposeParDict <<'EOF'
/*--------------------------------*- C++ -*----------------------------------*\
  Courant test fixture: cht_plate solved on two ranks (T-REGION-LAMINAR)
\*---------------------------------------------------------------------------*/
FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      decomposeParDict;
}

numberOfSubdomains 2;
method          simple;
coeffs
{
    n           (2 1 1);
}
EOF
# v2406's decomposePar -allRegions opens system/<region>/decomposeParDict for each region (a
# first attempt without them stopped: cannot find file "system/air/decomposeParDict").
cp system/decomposeParDict system/air/decomposeParDict
cp system/decomposeParDict system/plate/decomposeParDict
mv 0 0.fields
blockMesh > log.blockMesh 2>&1
splitMeshRegions -cellZones -overwrite > log.splitMeshRegions 2>&1
rm -rf 0
mv 0.fields 0
decomposePar -allRegions > log.decomposePar 2>&1
mpirun --allow-run-as-root --oversubscribe -np 2 chtMultiRegionSimpleFoam -parallel \
    > log.chtMultiRegionSimpleFoam 2>&1
echo done
