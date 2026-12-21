"""TST-15 (as amended 9 Dec 2026, T-PUBLIC-TABLE-FIXTURES): the supported-versions table and the
envelope a test of the fork tier, the candidate mechanism, the freeze or a patch release judges
against, as the pinned copies of what the one builder (`tests/release_tables.py`) writes from
its records. The builder and those records are kept in Courant's private development repository;
this repository carries only the pins.

The pins (`PINS`: `versions.json` and `envelope.json`) are the builder's output, byte for byte; a
test kept in Courant's private development repository holds each pin equal to what the builder
writes, so a pin cannot drift from its records. The versions pin says in its own bytes that it is a test fixture,
never a measurement (a top-level `fixture` note and a `generated_by` naming the builder), and holds
no healthy-run block: some of the records it is built from are synthetic. This module imports only public code, so `tests/conftest.py`'s
`built_tables` and `judged_against_built_tables`, and every test that names them, run in the public
repository too. `copy_pins` copies the pins into a directory it is given, so no test receives a
path into the repository (TST-4); `judge_against` is the one way the gate is put, in process, on a
table and an envelope.

Nothing here reads a clock, the environment or the network (TST-3, TST-5).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

#: The pinned table and envelope (written by the builder's `write_pins`, never by a test).
PINS = Path(__file__).resolve().parent / "fixtures" / "release_tables"


def copy_pins(out: Path) -> dict:
    """A byte copy of the pinned table and envelope into `out`: `{"versions": Path, "envelope":
    Path}`, both under `out`."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    paths = {}
    for key in ("versions", "envelope"):
        path = out / f"{key}.json"
        shutil.copyfile(PINS / f"{key}.json", path)
        paths[key] = path
    return paths


def judge_against(mp: pytest.MonkeyPatch, versions: Path, envelope: Path) -> None:
    """The gate, in process, on the table at `versions` and the envelope at `envelope`:
    `forks.MEASURED` and `forks.REFUSED` as `forks.shipped` reads the table, no candidate, and
    `courant.verify.applicability.envelope` (looked up when called) answering the envelope."""
    from courant import forks
    from courant.verify import applicability

    measured, refused = forks.shipped(versions)
    doc = json.loads(Path(envelope).read_text())
    mp.setattr(forks, "MEASURED", measured)
    mp.setattr(forks, "REFUSED", refused)
    mp.setattr(forks, "CANDIDATE", None)
    mp.setattr(forks, "CANDIDATE_REFUSED", None)
    mp.setattr(applicability, "envelope", lambda: doc)
