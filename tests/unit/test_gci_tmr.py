"""CONV-16's proof (T-GCI-TMR): the mesh-family estimate reproduces NASA TMR's published observed
order and GCI from TMR's own data. Split from test_gci.py (17 Dec 2026) so that G-UNIT-GCI gates the
arithmetic, and this file's gate, G-UNIT-GCI-TMR, gates the proof: it fails, naming what it needs,
until S approves the download (H-TMR-DATA)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from courant.converge.gci import ASSESSED, estimate

ROOT = Path(__file__).resolve().parents[2]

# ------------------------------------------------------------------ NASA TMR (waits on S)
TMR_DIR = ROOT / "tests" / "fixtures" / "tmr_flatplate"


TMR_NEEDS = (
    "NASA TMR data are not on this laptop; the download needs S's OK (H-TMR-DATA). CONV-16's "
    "proof is this test, so G-UNIT-GCI-TMR fails until it runs: T-GCI-TMR is not done before it. Needs, "
    "from https://turbmodels.larc.nasa.gov/flatplate_sa.html (mirror "
    "https://tmbwg.github.io/turbmodels/flatplate_sa.html): CFL3D's SA flat-plate results on "
    "the TMR family of nested grids (the page's grid-convergence data files, one value per "
    "grid), with each grid's dimensions, written to tests/fixtures/tmr_flatplate/"
    "cfl3d_sa_cf_x097.json as {grids: [{name, n_cells, cf_x097}], published: {p, gci_pct}}. "
    "Published values to match (research/notes/cfd-verification-landscape-2026-12-17.md "
    "section 3.5): Cf at x = 0.97, observed order p = 1.98, GCI 0.017%.")


def test_tmr_flat_plate_reproduction():
    # Not a skip: a skip passes the gate, and CONV-16 says the proof comes first (review of
    # T-GCI, 17 Dec 2026). The test fails, naming what it needs, until the fixture exists.
    fixture = TMR_DIR / "cfl3d_sa_cf_x097.json"
    if not fixture.is_file():
        pytest.fail(TMR_NEEDS, pytrace=False)
    data = json.loads(fixture.read_text())
    grids = data["grids"]
    e = estimate([(1.0 / g["n_cells"]) ** 0.5 for g in grids], [g["cf_x097"] for g in grids])
    assert e["status"] == ASSESSED
    assert round(e["p"], 2) == data["published"]["p"] == 1.98
    assert round(100 * e["gci_fine_21"], 3) == data["published"]["gci_pct"] == 0.017




def _zones(path: Path) -> dict[str, list[tuple[int, float]]]:
    """TMR's Tecplot file as NASA serves it: each `zone t="<code>"` and its rows (N, ..., value)."""
    zones: dict[str, list[tuple[int, float]]] = {}
    code = None
    for line in path.read_text().splitlines():
        s = line.strip()
        if s.lower().startswith("zone"):
            code = s.split('"')[1]
            zones[code] = []
        elif code and s and s[0].isdigit():
            cols = s.split()
            zones[code].append((int(float(cols[0])), float(cols[-1])))
    return zones


@pytest.mark.parametrize("quantity,dat", [("cf_x097", "cf_convergence.dat"), ("cd", "drag_convergence.dat")])
@pytest.mark.parametrize("code", ["CFL3D", "FUN3D"])
def test_tmr_every_published_row(quantity, dat, code):
    # All four of the page's rows (two codes, Cf at x = 0.97 and the plate's drag), each from
    # the finest 3 grids of NASA's own file, as served (SHA-256 in the fixture's `source`).
    import hashlib

    fixture = TMR_DIR / "cfl3d_sa_cf_x097.json"
    if not fixture.is_file():
        pytest.fail(TMR_NEEDS, pytrace=False)
    meta = json.loads(fixture.read_text())
    raw = TMR_DIR / dat
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == meta["source"]["files"][dat]
    grids = sorted(_zones(raw)[code], reverse=True)[:3]
    e = estimate([(1.0 / n) ** 0.5 for n, _ in grids], [v for _, v in grids])
    pub = meta["published_all"][quantity][code]
    assert e["status"] == ASSESSED
    assert round(e["p"], 2) == pub["p"]
    assert round(100 * e["e_a_21"], 3) == pub["ea21_pct"]
    assert round(100 * e["e_ext_21"], 3) == pub["eext21_pct"]
    assert round(100 * e["gci_fine_21"], 3) == pub["gci_pct"]
