"""Grid convergence from a mesh family (TRD CONV-16).

The arithmetic is proved exactly on manufactured families f(h) = f0 + C h^p, whose observed order
and extrapolated value are known, and on the worked examples published in Celik et al. 2008
Table 1 and the NASA GRC spatial-convergence tutorial (as transcribed in Courant's M2
specification, spec-m2 T-M2-01 to T-M2-04). The NASA TMR reproduction waits on S's approval of
the download.
"""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path

import numpy as np
import pytest

from courant.converge import gci
from courant.converge.gci import ASSESSED, NOT_ASSESSABLE, Member, assess_study, estimate

ROOT = Path(__file__).resolve().parents[2]


def _family(ns, p, f0=1.0, c=0.5, d=2):
    """h, phi for cell counts `ns` (h = (1/N)^(1/D)), phi = f0 + c h^p exactly."""
    h = [(1.0 / n) ** (1.0 / d) for n in ns]
    return h, [f0 + c * x ** p for x in h]


def _rel(a, b):
    return abs(a - b) / max(abs(b), 1e-300)


# ------------------------------------------------------------------ manufactured families
@pytest.mark.parametrize("p", [0.8, 1.0, 1.5, 2.0, 3.0])
@pytest.mark.parametrize("c", [0.5, -0.5])
def test_manufactured_family_equal_ratios_is_exact(p, c):
    h, phi = _family([6400, 1600, 400], p, c=c)
    e = estimate(h, phi)
    assert e["status"] == ASSESSED and e["regime"] == "monotonic_convergence"
    assert _rel(e["r_21"], 2.0) < 1e-12 and _rel(e["r_32"], 2.0) < 1e-12
    assert _rel(e["p"], p) < 1e-9
    assert _rel(e["phi_ext_21"], 1.0) < 1e-9
    f1, f2 = phi[0], phi[1]
    assert _rel(e["gci_fine_21"], 1.25 * abs((f1 - f2) / f1) / (2.0 ** p - 1)) < 1e-9
    assert _rel(e["asymptotic_ratio"], f1 / f2) < 1e-9
    assert e["factor_of_safety"] == 1.25 and e["factor_of_safety_reasons"] == []


@pytest.mark.parametrize("p", [0.7, 1.0, 1.9, 2.0, 2.6])
@pytest.mark.parametrize("c", [2.0, -2.0])
def test_manufactured_family_unequal_ratios_is_exact(p, c):
    # 2-D cell counts 3600, 1600, 816: r_21 = 1.5, r_32 = 1.40028...
    h, phi = _family([3600, 1600, 816], p, f0=3.0, c=c)
    e = estimate(h, phi)
    assert e["status"] == ASSESSED
    assert _rel(e["r_21"], 1.5) < 1e-12 and abs(e["r_21"] - e["r_32"]) > 0.09
    assert _rel(e["p"], p) < 1e-9, e
    assert _rel(e["phi_ext_21"], 3.0) < 1e-9
    assert e["order"]["outcome"] == "converged"


@pytest.mark.parametrize("p", [1.0, 2.0])
def test_manufactured_oscillatory_family(p):
    # phi_i = f0 + c (-1)^i h_i^p: s = -1 and p is the exact fixed point of Celik eq. (3).
    h = [(1.0 / n) ** 0.5 for n in (3600, 1600, 816)]
    phi = [1.0 + 0.3 * (-1) ** i * x ** p for i, x in enumerate(h)]
    e = estimate(h, phi)
    assert e["status"] == ASSESSED and e["regime"] == "oscillatory_convergence"
    assert e["R"] < 0
    assert _rel(e["p"], p) < 1e-9
    lo, hi = min(phi), max(phi)
    assert _rel(e["oscillation_bound"], 0.5 * (hi - lo) / abs(phi[0])) < 1e-12
    assert any("oscillatory" in n for n in e["notes"])


def test_order_of_input_does_not_matter():
    h, phi = _family([3600, 1600, 816], 1.7)
    a = estimate(h, phi)
    b = estimate(list(reversed(h)), list(reversed(phi)))
    c = estimate([h[1], h[2], h[0]], [phi[1], phi[2], phi[0]])
    assert a == b == c
    assert a["h"] == sorted(h)


def test_four_grids_use_the_three_finest():
    h, phi = _family([25600, 6400, 1600, 400], 2.0)
    phi[3] = 7.0                         # the coarsest is off the curve; it is not used
    e = estimate(h, phi)
    assert e["members_used"] == [1, 2, 3] and e["n_members"] == 4
    assert _rel(e["p"], 2.0) < 1e-9


# ------------------------------------------------------------------ published worked examples
def _celik(phi, ns=(18000, 8000, 4500)):
    return estimate([(1.0 / n) ** 0.5 for n in ns], list(phi))


def test_celik_table1_column1():
    """Celik et al. 2008 Table 1, column 1 (r_21 = 1.5, r_32 = 1.333): the column that separates
    index-1-finest from the inverted convention (p = 2.372 there)."""
    e = _celik((6.063, 5.972, 5.863))
    assert e["regime"] == "monotonic_convergence"
    assert round(e["r_21"], 3) == 1.5 and round(e["r_32"], 4) == 1.3333
    assert round(e["R"], 4) == 0.8349
    assert round(e["p"], 3) == 1.534 and round(e["p"], 2) == 1.53       # printed: 1.53
    assert abs(e["p"] - 2.372) > 0.5
    assert round(e["phi_ext_21"], 4) == 6.1685                          # printed: 6.1685
    assert round(100 * e["e_a_21"], 1) == 1.5                           # printed: 1.5%
    assert round(100 * e["e_ext_21"], 1) == 1.7                         # printed: 1.7%
    assert round(100 * e["gci_fine_21"], 1) == 2.2                      # printed: 2.2%
    assert round(100 * e["gci_fine_21"], 3) == 2.175
    assert round(e["asymptotic_ratio"], 3) == 1.015 and e["asymptotic"] is True
    assert e["factor_of_safety"] == 1.25


def test_celik_table1_column2():
    """Table 1, column 2 (p < 1): r_21 = 2.000, r_32 = 2.143."""
    e = _celik((10.7880, 10.7250, 10.6050), ns=(18000, 4500, 980))
    assert round(e["r_32"], 3) == 2.143
    assert round(e["p"], 2) == 0.75                                     # printed: 0.75
    assert round(e["phi_ext_21"], 4) == 10.8801                         # printed: 10.8801
    assert round(100 * e["e_a_21"], 1) == 0.6                           # printed: 0.6%
    assert round(100 * e["gci_fine_21"], 1) == 1.1                      # printed: 1.1%


def test_celik_table1_column3_oscillatory():
    """Table 1, column 3: oscillatory convergence is computed (s = -1), not refused."""
    e = _celik((6.0042, 5.9624, 6.0909), ns=(18000, 4500, 980))
    assert e["status"] == ASSESSED and e["regime"] == "oscillatory_convergence"
    assert round(e["R"], 4) == -0.3253
    assert round(e["p"], 2) == 1.51                                     # printed: 1.51
    assert round(e["phi_ext_21"], 3) == 6.027                           # printed: 6.0269
    assert round(100 * e["e_a_21"], 1) == 0.7                           # printed: 0.7%
    assert round(100 * e["e_ext_21"], 1) == 0.4                         # printed: 0.4%
    assert round(100 * e["gci_fine_21"], 1) == 0.5                      # printed: 0.5%
    assert round(100 * e["oscillation_bound"], 3) == 1.070
    assert round(e["asymptotic_ratio"], 4) == 0.9312 and e["asymptotic"] is True


def test_nasa_grc_uniform_example():
    """NASA GRC tutorial: h = 1, 2, 4; q(p) is 0, so the first term is the answer."""
    e = estimate([1.0, 2.0, 4.0], [0.97050, 0.96854, 0.96178])
    assert round(e["p"], 4) == 1.7862                                   # published 1.786170
    assert round(e["phi_ext_21"], 4) == 0.9713                          # published 0.97130
    assert round(100 * e["gci_fine_21"], 4) == 0.1031                   # published 0.103083%
    assert round(100 * e["gci_32"], 4) == 0.3562                        # published 0.356249%
    assert e["order"]["iterations"] <= 2


# ------------------------------------------------------------------ refusals and licences
def test_diverging_family_is_not_assessable():
    h, phi = _family([6400, 1600, 400], -1.0)       # differences grow as h falls
    e = estimate(h, phi)
    assert e["status"] == NOT_ASSESSABLE and "p" not in e and "gci_fine_21" not in e
    assert e["regime"] == "monotonic_divergence"
    e = estimate([1.0, 2.0, 4.0], [1.0, 1.1, 0.8])  # R = 0.1 / -0.3 = -0.33: oscillatory, fine
    assert e["status"] == ASSESSED
    e = estimate([1.0, 2.0, 4.0], [1.0, 1.5, 1.2])  # R = 0.5 / -0.3 < -1
    assert e["status"] == NOT_ASSESSABLE and e["regime"] == "oscillatory_divergence"


def test_identical_values_are_not_assessable():
    e = estimate([1.0, 2.0, 4.0], [2.0, 2.0, 2.1])
    assert e["status"] == NOT_ASSESSABLE and "round-off" in e["reason"]


def test_non_finite_value_is_not_assessable():
    assert estimate([1.0, 2.0, 4.0], [1.0, math.nan, 1.2])["status"] == NOT_ASSESSABLE
    assert estimate([1.0, 2.0], [1.0, 1.1])["reason"] == "fewer than three meshes"
    assert estimate([1.0, 1.0, 4.0], [1.0, 1.1, 1.2])["reason"] == "the meshes are not distinct"
    assert "at or below 1.1" in estimate([1.0, 1.05, 2.0], [1.0, 1.1, 1.3])["reason"]


def test_low_refinement_ratio_raises_the_factor():
    h, phi = _family([1600, 1225, 900], 2.0)        # r = 1.143, 1.167: above 1.1, below 1.3
    e = estimate(h, phi)
    assert e["status"] == ASSESSED and e["factor_of_safety"] == 3.0
    assert any("1.3" in r for r in e["factor_of_safety_reasons"])
    assert _rel(e["gci_fine_21"],
                3.0 * e["e_a_21"] / (e["r_21"] ** e["p"] - 1)) < 1e-12


def test_formal_order_band_raises_the_factor():
    h, phi = _family([6400, 1600, 400], 3.0)
    assert estimate(h, phi, formal_order=2.0)["factor_of_safety"] == 3.0   # 3 > 1.25 x 2
    assert estimate(h, phi, formal_order=3.0)["factor_of_safety"] == 1.25
    assert estimate(h, phi)["factor_of_safety"] == 1.25


def test_not_asymptotic_is_stated():
    # Off the power law: a second term large on the coarse mesh.
    h = [1.0, 2.0, 4.0]
    phi = [1.0 + 0.01 * x ** 2 + 0.05 * x ** 3 for x in h]
    e = estimate(h, phi)
    assert e["status"] == ASSESSED and e["asymptotic"] is False
    assert any("asymptotic" in n for n in e["notes"])
    # It raises the factor (acceptance criterion 8; spec-m2 M2-33), and says so.
    assert e["factor_of_safety"] == 3.0
    assert any("asymptotic range" in r for r in e["factor_of_safety_reasons"])
    assert _rel(e["gci_fine_21"], 3.0 * e["e_a_21"] / (e["r_21"] ** e["p"] - 1)) < 1e-12
    # A does not depend on the factor: GCI^32 / (r_21^p GCI_fine^21) with both at 3.0.
    assert _rel(e["asymptotic_ratio"],
                e["gci_32"] / (e["r_21"] ** e["p"] * e["gci_fine_21"])) < 1e-12


def test_small_difference_raises_the_factor():
    # spec-m2 M2-46c: |eps_21| <= 1e-6 phi_scale is computed, and the factor is raised.
    h = [1.0, 2.0, 4.0]
    phi = [1.0 + 1e-7 * x ** 2 for x in h]
    e = estimate(h, phi)
    assert e["status"] == ASSESSED and _rel(e["p"], 2.0) < 1e-6
    assert e["factor_of_safety"] == 3.0
    assert any("M2-46c" in r for r in e["factor_of_safety_reasons"])


def test_near_zero_finest_value_raises_the_factor():
    # spec-m2 M2-46e: |phi_1| < 1e-3 (max phi - min phi): the absolute index leads.
    h = [0.01, 0.02, 0.04]
    phi = [-1e-4 + 1e-7 + x ** 2 for x in h]
    e = estimate(h, phi)
    assert e["status"] == ASSESSED and _rel(e["p"], 2.0) < 1e-6
    assert e["factor_of_safety"] == 3.0
    assert any("M2-46e" in r for r in e["factor_of_safety_reasons"])
    assert any("absolute index first" in n for n in e["notes"])


def test_sign_change_is_not_assessable():
    # spec-m2 M2-46f: a lift coefficient that changes sign under refinement (R = -0.4, which
    # would otherwise read as oscillatory convergence).
    e = estimate([1.0, 2.0, 4.0], [0.01, 0.03, -0.02])
    assert e["status"] == NOT_ASSESSABLE and e["regime"] == "sign_change"
    assert "p" not in e and "gci_fine_21" not in e and "M2-46f" in e["reason"]


@pytest.mark.parametrize("h", [[1.0, 4.0, 6.0], [1.0, 9.0, 20.0]])
def test_uneven_sequence_raises_the_factor(h):
    # spec-m2 M2-46j: r_21 / r_32 = 4 / 1.5 = 2.67 > 2; r_21 = 9 > 8.
    phi = [1.0 + 0.01 * x ** 2 for x in h]
    e = estimate(h, phi)
    assert e["status"] == ASSESSED and _rel(e["p"], 2.0) < 1e-9
    assert e["factor_of_safety"] == 3.0
    assert any("M2-46j" in r for r in e["factor_of_safety_reasons"])


def test_a_diverging_iteration_is_said_not_raised():
    # r_21 = 1.5, r_32 = 4: Celik's fixed-point iteration runs p away (it overflowed `**` before
    # the review fixes, a traceback); now both attempts are reported and no p is given.
    h = [1.0, 1.5, 6.0]
    e = estimate(h, [1.0 + 0.01 * x ** 2 for x in h])
    assert e["status"] == NOT_ASSESSABLE and "p" not in e
    assert e["order"] == {"iterations": e["order"]["iterations"], "relax": 0.5,
                          "outcome": "not_converged"}
    assert "did not converge" in e["reason"]


# ------------------------------------------------------------------ the study
def _members(ns, values, d=2, vol=1e-4, topo=(("frontAndBack", "empty"), ("walls", "wall"))):
    return [Member(label=f"m{n}", n_cells=n, total_volume=vol, directions=d, topology=topo,
                   quantities={"Cd": v}) for n, v in zip(ns, values)]


@pytest.mark.parametrize("change, why", [
    (lambda ms: ms[:2], "three or more runs"),
    (lambda ms: [ms[0], ms[1], Member(**{**ms[2].__dict__, "directions": 3})], "directions"),
    (lambda ms: [ms[0], ms[1], Member(**{**ms[2].__dict__,
                                         "topology": (("walls", "wall"),)})], "patch"),
    (lambda ms: [ms[0], ms[1], Member(**{**ms[2].__dict__, "n_cells": ms[1].n_cells})],
     "same cell count"),
    (lambda ms: [ms[0], ms[1], Member(**{**ms[2].__dict__, "total_volume": 2e-4})], "volume"),
    (lambda ms: [ms[0], ms[1], Member(**{**ms[2].__dict__, "n_cells": 1500})], "ratio"),
    (lambda ms: [ms[0], ms[1], Member(**{**ms[2].__dict__, "n_cells": None})], "cell count"),
])
def test_study_not_systematic_is_stated(change, why):
    _, phi = _family([6400, 1600, 400], 2.0)
    ms = change(_members([6400, 1600, 400], phi))
    out = assess_study(ms, ["Cd"])
    assert out["status"] == NOT_ASSESSABLE and out["reason"] == "the family is not systematic"
    assert any(why in w for w in out["not_systematic"]), out["not_systematic"]
    assert out["quantities"]["Cd"]["status"] == NOT_ASSESSABLE


def test_study_cell_count_basis_when_a_volume_is_missing():
    _, phi = _family([6400, 1600, 400], 2.0)
    ms = _members([6400, 1600, 400], phi, vol=None)
    out = assess_study(ms, ["Cd"])
    assert out["status"] == ASSESSED and out["h_basis"] == "cell_count"
    assert _rel(out["quantities"]["Cd"]["p"], 2.0) < 1e-9


def test_study_never_rejects():
    _, phi = _family([6400, 1600, 400], -1.0)       # diverging
    out = assess_study(_members([6400, 1600, 400], phi), ["Cd", "Cl"])
    assert out["status"] == NOT_ASSESSABLE and out["judges_runs"] is False
    text = json.dumps(out).lower()
    assert "reject" not in text and "fail" not in text
    assert "not read on" in out["quantities"]["Cl"]["reason"]


def test_gci_arithmetic_reads_no_files():
    tree = ast.parse((ROOT / "courant" / "converge" / "gci.py").read_text())
    banned = {"os", "pathlib", "io", "subprocess", "time", "datetime", "random", "numpy",
              "scipy", "courant"}
    found = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
             if a.name.split(".")[0] in banned]
    found += [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
              and n.module and n.module.split(".")[0] in banned]
    assert not found


# ------------------------------------------------------------------ run directories
def _square_mesh(n, length=0.1, dz=0.01):
    """An n x n x 1 blockMesh-shaped mesh: `walls` round the sides, `frontAndBack` empty."""
    from courant.case.polymesh import Mesh, Patch

    xs = np.linspace(0.0, length, n + 1)
    pts = np.array([(x, y, z) for z in (0.0, dz) for y in xs for x in xs])

    def p(i, j, k):
        return i + (n + 1) * (j + (n + 1) * k)

    def c(i, j):
        return i + n * j

    def xface(i, j):                     # normal +x
        return [p(i, j, 0), p(i, j + 1, 0), p(i, j + 1, 1), p(i, j, 1)]

    def yface(i, j):                     # normal +y
        return [p(i, j, 0), p(i, j, 1), p(i + 1, j, 1), p(i + 1, j, 0)]

    faces, owner, neigh = [], [], []
    for j in range(n):
        for i in range(n):
            if i + 1 < n:
                faces.append(xface(i + 1, j)), owner.append(c(i, j)), neigh.append(c(i + 1, j))
            if j + 1 < n:
                faces.append(yface(i, j + 1)), owner.append(c(i, j)), neigh.append(c(i, j + 1))
    walls_start = len(faces)
    for j in range(n):
        faces.append(xface(0, j)[::-1]), owner.append(c(0, j))
        faces.append(xface(n, j)), owner.append(c(n - 1, j))
    for i in range(n):
        faces.append(yface(i, 0)[::-1]), owner.append(c(i, 0))
        faces.append(yface(i, n)), owner.append(c(i, n - 1))
    empty_start = len(faces)
    for j in range(n):
        for i in range(n):
            faces.append([p(i, j, 0), p(i, j + 1, 0), p(i + 1, j + 1, 0), p(i + 1, j, 0)])
            owner.append(c(i, j))
            faces.append([p(i, j, 1), p(i + 1, j, 1), p(i + 1, j + 1, 1), p(i, j + 1, 1)])
            owner.append(c(i, j))
    boundary = (Patch("walls", "wall", walls_start, empty_start - walls_start),
                Patch("frontAndBack", "empty", empty_start, len(faces) - empty_start))
    return Mesh(points=pts, faces=tuple(np.array(f) for f in faces), owner=np.array(owner),
                neighbour=np.array(neigh), boundary=boundary)


def _case(root: Path, name: str, n: int, cd: float, *, patch_type="wall") -> Path:
    from courant.case.polymesh import Patch, write_polymesh

    case = root / name
    mesh = _square_mesh(n)
    if patch_type != "wall":
        b = mesh.boundary
        mesh = type(mesh)(points=mesh.points, faces=mesh.faces, owner=mesh.owner,
                          neighbour=mesh.neighbour,
                          boundary=(Patch("walls", patch_type, b[0].start, b[0].n), b[1]))
    write_polymesh(mesh, case)
    table = case / "postProcessing" / "forceCoeffs" / "0" / "coefficient.dat"
    table.parent.mkdir(parents=True)
    rows = "".join(f"{t}\t{cd + 0.1 / t}\t0.0\n" for t in range(1, 50)) + f"50\t{cd}\t0.0\n"
    table.write_text("# Force coefficients\n# Time\tCd\tCl\n" + rows)
    return case


CD = "forceCoeffs/coefficient:Cd"


def test_study_from_case_directories(tmp_path):
    from courant.converge.family import main, study

    ns = (30, 20, 14)                    # r_21 = 1.5, r_32 = 1.4286: unequal
    cds = [0.4 + 0.2 * (1.0 / n) ** 2 for n in ns]
    cases = [_case(tmp_path, f"m{n}", n, cd) for n, cd in zip(ns, cds)]
    out = study([cases[1], cases[2], cases[0]], [CD])
    assert out["status"] == ASSESSED, out
    assert out["h_basis"] == "domain_volume"
    assert [m["n_cells"] for m in out["members"]] == [900, 400, 196]
    assert _rel(out["refinement_ratios"][0], 1.5) < 1e-9
    q = out["quantities"][CD]
    assert _rel(q["p"], 2.0) < 1e-7 and _rel(q["phi_ext_21"], 0.4) < 1e-9
    assert out["sources"]["m30"][CD] == "postProcessing/forceCoeffs/0/coefficient.dat"
    assert main([str(c) for c in cases] + ["-q", CD]) == 0


def test_study_missing_quantity(tmp_path):
    from courant.converge.family import study

    cases = [_case(tmp_path, f"m{n}", n, 0.4 + 1.0 / n ** 2) for n in (40, 20, 10)]
    out = study(cases, [CD, "forceCoeffs/coefficient:Cm"])
    assert out["quantities"][CD]["status"] == ASSESSED
    assert out["quantities"]["forceCoeffs/coefficient:Cm"]["status"] == NOT_ASSESSABLE
    assert out["status"] == ASSESSED


def test_study_topology_differs(tmp_path):
    from courant.converge.family import main, study

    cases = [_case(tmp_path, "m40", 40, 0.41), _case(tmp_path, "m20", 20, 0.42),
             _case(tmp_path, "m10", 10, 0.45, patch_type="patch")]
    out = study(cases, [CD])
    assert out["status"] == NOT_ASSESSABLE
    assert out["not_systematic"] == ["the runs' patch names or types differ"]
    assert main([str(c) for c in cases] + ["-q", CD]) == 3


def test_study_unreadable_run_is_said(tmp_path):
    from courant.converge.family import study

    cases = [_case(tmp_path, f"m{n}", n, 0.4 + 1.0 / n ** 2) for n in (40, 20)]
    out = study(cases + [tmp_path / "absent"], [CD])
    assert out["status"] == NOT_ASSESSABLE
    assert any("absent: the cell count was not read" == w for w in out["not_systematic"])


_CONTROL = ("FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       "
            "dictionary;\n    object      %s;\n}\n")


def _setup_files(case: Path, model: str) -> None:
    """controlDict and turbulenceProperties as v2406's simpleFoam tutorials write them."""
    (case / "system").mkdir(exist_ok=True)
    (case / "system" / "controlDict").write_text(
        _CONTROL % "controlDict" + "application     simpleFoam;\nendTime         50;\n")
    (case / "constant" / "turbulenceProperties").write_text(
        _CONTROL % "turbulenceProperties"
        + f"simulationType  RAS;\nRAS\n{{\n    RASModel        {model};\n"
          "    turbulence      on;\n    printCoeffs     on;\n}\n")


def test_study_setup_differs(tmp_path):
    # spec-m2 M2-7b: the coarsest run used kEpsilon, the others kOmegaSST.
    from courant.converge.family import study

    ns = (40, 20, 10)
    cases = [_case(tmp_path, f"m{n}", n, 0.4 + 1.0 / n ** 2) for n in ns]
    for c, model in zip(cases, ("kOmegaSST", "kOmegaSST", "kEpsilon")):
        _setup_files(c, model)
    out = study(cases, [CD])
    assert out["status"] == NOT_ASSESSABLE
    assert out["not_systematic"] == ["the runs differ in turbulence model (spec-m2 M2-7)"]
    _setup_files(cases[2], "kOmegaSST")
    out = study(cases, [CD])
    assert out["status"] == ASSESSED, out
    assert not any(k.startswith(("solver", "turbulence")) for k in out["not_compared"])


def test_study_says_what_it_did_not_compare_or_check(tmp_path):
    from courant.converge.family import NOT_CHECKED, study

    cases = [_case(tmp_path, f"m{n}", n, 0.4 + 1.0 / n ** 2) for n in (40, 20, 10)]
    out = study(cases, [CD])               # no system/, no turbulenceProperties, no 0/
    assert out["status"] == ASSESSED
    assert out["not_checked"] == list(NOT_CHECKED)
    assert [k.split(":")[0] for k in out["not_compared"]] == list(gci.SETUP)


def test_study_wedge_mesh_from_real_checkmesh(tmp_path):
    """v2406's checkMesh counts a wedge's direction among the solution directions
    (tests/fixtures/real_openfoam/wedge_pipe/flow/log.checkMesh: 3 solution, 2 geometric), so
    D = 3 would be wrong for a family refined in x and r. The wedge is said, not guessed."""
    import shutil

    from courant.case.mesh import read_mesh_quality
    from courant.converge.family import WEDGE, study

    src = ROOT / "tests" / "fixtures" / "real_openfoam" / "wedge_pipe" / "flow"
    log = (src / "log.checkMesh").read_text()
    assert "Mesh has 2 geometric (non-empty/wedge) directions (1 1 0)" in log
    assert "Mesh has 3 solution (non-empty) directions (1 1 1)" in log
    cases = []
    for name in ("a", "b", "c"):
        case = tmp_path / name
        shutil.copytree(src / "constant" / "polyMesh", case / "constant" / "polyMesh")
        shutil.copy(src / "log.checkMesh", case / "log.checkMesh")
        cases.append(case)
    assert read_mesh_quality(str(cases[0]), polymesh=True).solution_directions == (1, 1, 1)
    out = study(cases, [CD])
    assert out["status"] == NOT_ASSESSABLE
    assert f"a: {WEDGE}" in out["not_systematic"]


def test_study_trailing_nan_is_not_read(tmp_path):
    # A run that blew up: OpenFOAM writes nan into coefficient.dat. The value before the blow-up
    # is not taken.
    from courant.converge.family import study

    cases = [_case(tmp_path, f"m{n}", n, 0.4 + 1.0 / n ** 2) for n in (40, 20, 10)]
    table = cases[1] / "postProcessing" / "forceCoeffs" / "0" / "coefficient.dat"
    table.write_text(table.read_text() + "51\tnan\tnan\n")
    out = study(cases, [CD])
    q = out["quantities"][CD]
    assert q["status"] == NOT_ASSESSABLE and "p" not in q
    assert "m20 (the monitor's last sample is not finite" in q["reason"]


def test_the_module_constants_are_celiks():
    assert gci.FS_LICENSED == 1.25 and gci.R_RECOMMENDED == 1.3
    assert gci.CONVENTION == "index 1 is the finest mesh"
