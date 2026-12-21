set -e
. /usr/lib/openfoam/openfoam2406/etc/bashrc 2>/dev/null || true
T=/usr/lib/openfoam/openfoam2406/tutorials/basic/laplacianFoam/twoBlocks-processorAgglom
mk() { rm -rf /out/$1; cp -r $T /out/$1; cd /out/$1; blockMesh > log.blockMesh 2>&1; }
mk shipped; laplacianFoam > log.laplacianFoam 2>&1
mk one_corrector; foamDictionary -entry SIMPLE/nNonOrthogonalCorrectors -set 0 system/fvSolution >/dev/null; laplacianFoam > log.laplacianFoam 2>&1
mk reltol; foamDictionary -entry solvers/T/relTol -set 0.5 system/fvSolution >/dev/null; laplacianFoam > log.laplacianFoam 2>&1
mk fvoptions; cat > system/fvOptions <<'X'
FoamFile { version 2.0; format ascii; class dictionary; object fvOptions; }
source
{
    type            scalarSemiImplicitSource;
    selectionMode   all;
    volumeMode      absolute;
    injectionRateSuSp { T (0 0); }
}
X
laplacianFoam > log.laplacianFoam 2>&1
mk transient; foamDictionary -entry ddtSchemes/default -set Euler system/fvSchemes >/dev/null; laplacianFoam > log.laplacianFoam 2>&1
mk parallel; decomposePar > log.decomposePar 2>&1; mpirun --allow-run-as-root --oversubscribe -np 2 laplacianFoam -parallel > log.laplacianFoam 2>&1 || echo PARFAIL
ls /out/*
