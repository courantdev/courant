"""The case directory of this fixture: a compressible laminar cylinder at Re about 100 (TRD VER-42,
T-LAMINAR-SCOPE).

    python make_case.py <dir>

writes <dir>/system, constant and 0; `run.sh`, in the pinned image (opencfd/openfoam-default:2406,
one core), meshes it and solves it with rhoPimpleFoam. What is committed beside this file is their
output: the dictionaries, the mesh (gzipped), `0/`, the last time (gzipped) and the solver's log
(gzipped).

The geometry, the mesh, the inflow and the time-step control are the laminar_cylinder fixture's
(`../laminar_cylinder/make_case.py`, imported here: v2406's `cylinder2D` diameter 0.12 m and
inflow 0.012984 m/s, the inflow turned 5 degrees for its first 50 s, maxCo 0.9). The fluid is
v2406's own air of `compressible/rhoPimpleFoam/laminar/helmholtzResonance`: its
`constant/thermophysicalProperties` entries as shipped (hePsiThermo, pureMixture, `transport const`
mu 1.8e-05, eConst, perfectGas, molWeight 28.9), at 1e5 Pa and 300 K, so rho = 1e5 x 28.9 /
(8314.462618 x 300) = 1.1587 kg/m^3 and Re = 0.012984 x 0.12 x 1.1587 / 1.8e-05 = 100.3. The
schemes are cylinder2D's (Euler, Gauss linear); the solution controls are PIMPLE with two
correctors (cylinder2D's) and the linear solvers helmholtzResonance uses (PCG with DIC for p,
smoothSolver for U and e; rho diagonal).

As solved (17 Dec 2026, pinned image, one core, about 0.4 s): 93 steps to 30 s, the largest
Courant number 0.913; the last step's initial residuals Ux 7.1e-4, Uy 3.2e-3, e 9.7e-4, p 6.7e-3
(first corrector), so it ends above the flat 1e-3 bar while its wake is still forming. checkMesh:
1,920 cells, mesh OK, largest aspect ratio 1.20, skewness 0.035 (its log is not committed).
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "laminar_cylinder_case", HERE.parent / "laminar_cylinder" / "make_case.py")
assert _spec is not None and _spec.loader is not None
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

P0, T0 = 1e5, 300.0
END = 30

CONTROL = f"""
application     rhoPimpleFoam;
startFrom       startTime;
startTime       0;
stopAt          endTime;
endTime         {END};
deltaT          0.05;
writeControl    adjustableRunTime;
writeInterval   {END};
purgeWrite      0;
writeFormat     ascii;
writePrecision  10;
writeCompression off;
timeFormat      general;
timePrecision   8;
runTimeModifiable false;
adjustTimeStep  yes;
maxCo           0.9;
maxDeltaT       1;
"""

SCHEMES = """
ddtSchemes      { default Euler; }
gradSchemes     { default Gauss linear; }
divSchemes      { default Gauss linear; }
laplacianSchemes { default Gauss linear corrected; }
interpolationSchemes { default linear; }
snGradSchemes   { default corrected; }
"""

SOLUTION = """
solvers
{
    "rho.*"
    {
        solver          diagonal;
    }
    p
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-6;
        relTol          0.01;
    }
    pFinal
    {
        solver          PCG;
        preconditioner  DIC;
        tolerance       1e-6;
        relTol          0;
    }
    "(U|e)"
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-05;
        relTol          0.1;
    }
    "(U|e)Final"
    {
        solver          smoothSolver;
        smoother        symGaussSeidel;
        tolerance       1e-05;
        relTol          0;
    }
}
PIMPLE
{
    nOuterCorrectors    1;
    nCorrectors         2;
    nNonOrthogonalCorrectors 0;
}
"""

#: v2406's compressible/rhoPimpleFoam/laminar/helmholtzResonance/constant/thermophysicalProperties,
#: its entries as shipped (tests/fixtures/thermo/v2406/helmholtzResonance is the file itself).
THERMO = """
thermoType
{
    type            hePsiThermo;
    mixture         pureMixture;
    transport       const;
    thermo          eConst;
    equationOfState perfectGas;
    specie          specie;
    energy          sensibleInternalEnergy;
}

mixture
{
    specie
    {
        molWeight   28.9;
    }
    thermodynamics
    {
        Cv          712;
        Hf          0;
    }
    transport
    {
        mu          1.8e-05;
        Pr          0.7;
    }
}
"""


def case(d: Path) -> None:
    base.write(d / "system/blockMeshDict", "blockMeshDict", base.blockmesh())
    base.write(d / "system/controlDict", "controlDict", CONTROL)
    base.write(d / "system/fvSchemes", "fvSchemes", SCHEMES)
    base.write(d / "system/fvSolution", "fvSolution", SOLUTION)
    base.write(d / "constant/thermophysicalProperties", "thermophysicalProperties", THERMO)
    base.write(d / "constant/turbulenceProperties", "turbulenceProperties", base.TURBULENCE)
    empty = "        type            empty;"
    loc = 'location    "0";\n    '
    u0 = base.U0
    base.write(d / "0/U", "U", base.field("[0 1 -1 0 0 0 0]", f"uniform ({u0:g} 0 0)", {
        "inlet": base.inlet(),
        "outlet": ("        type            inletOutlet;\n        inletValue      uniform (0 0 0);"
                   f"\n        value           uniform ({u0:g} 0 0);"),
        "cylinder": "        type            noSlip;",
        "frontAndBack": empty}), cls="volVectorField", loc=loc)
    base.write(d / "0/p", "p", base.field("[1 -1 -2 0 0 0 0]", f"uniform {P0:g}", {
        "inlet": "        type            zeroGradient;",
        "outlet": f"        type            fixedValue;\n        value           uniform {P0:g};",
        "cylinder": "        type            zeroGradient;",
        "frontAndBack": empty}), cls="volScalarField", loc=loc)
    base.write(d / "0/T", "T", base.field("[0 0 0 1 0 0 0]", f"uniform {T0:g}", {
        "inlet": f"        type            fixedValue;\n        value           uniform {T0:g};",
        "outlet": (f"        type            inletOutlet;\n        inletValue      uniform {T0:g};"
                   f"\n        value           uniform {T0:g};"),
        "cylinder": "        type            zeroGradient;",
        "frontAndBack": empty}), cls="volScalarField", loc=loc)


if __name__ == "__main__":
    case(Path(sys.argv[1]))
