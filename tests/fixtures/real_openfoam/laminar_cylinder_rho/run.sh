#!/bin/bash
# Runs inside opencfd/openfoam-default:2406 with the scratch case directory mounted at /case:
# blockMesh, checkMesh and rhoPimpleFoam on one core. The logs keep OpenFOAM's names
# (log.<application>), as Courant reads them.
set -e
source /usr/lib/openfoam/openfoam2406/etc/bashrc 2>/dev/null || true
cd /case
blockMesh > log.blockMesh 2>&1
checkMesh > log.checkMesh.out 2>&1 || true
rhoPimpleFoam > log.rhoPimpleFoam 2>&1
echo done
