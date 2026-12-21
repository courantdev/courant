"""`courant verify` on the demo, in each of its outputs: one list, which the network test
(`tests/unit/test_public_network.py`) and the usage test (`tests/unit/test_usage_bytes.py`) both
run (T-USAGE-RECORD, fixture F2).

The inputs are the runs the package ships (`courant.data.DEMO`, `extract_demo_case`); the work
directory holds the extracted case, its drafted specification, three runs with their sidecars and a
task. Nothing here reads anything else (TST-4).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from courant.data import DEMO

HEALTHY = DEMO / "icoFoam_cavity__healthy.log.gz"
HEALTHY_CASE = DEMO / "icoFoam_cavity__healthy.case.json"
BLOWUP = DEMO / "icoFoam_cavity__cfl_blowup.log.gz"
BLOWUP_CASE = DEMO / "icoFoam_cavity__cfl_blowup.case.json"
UNITS = DEMO / "icoFoam_cavity__transport_units.log.gz"
UNITS_CASE = DEMO / "icoFoam_cavity__transport_units.case.json"

VERDICT_EXITS = {0, 2, 3}      # accept, reject, insufficient


def build_work(tmp_path: Path) -> dict:
    """The work directory under `tmp_path`: {case, spec, runs, task, tmp}."""
    from courant.data import extract_demo_case
    from courant.spec import draft_spec

    tmp_path.mkdir(parents=True, exist_ok=True)
    case = extract_demo_case(tmp_path / "demo")
    spec = tmp_path / "spec.json"
    spec.write_text(draft_spec(case).to_json())
    runs = tmp_path / "runs"
    runs.mkdir()
    for log, sidecar in ((HEALTHY, HEALTHY_CASE), (BLOWUP, BLOWUP_CASE), (UNITS, UNITS_CASE)):
        shutil.copy(log, runs / log.name)
        shutil.copy(sidecar, runs / sidecar.name)
    task = tmp_path / "task.txt"
    task.write_text("Run the pitzDaily tutorial with an inlet velocity of 10 m/s.")
    return {"case": case, "spec": spec, "runs": runs, "task": task, "tmp": tmp_path}


def verify_invocations(w: dict) -> list[tuple[list[str], set[int]]]:
    """`courant verify` on the demo, in each of its outputs. (args, the exit codes it may have)."""
    from courant.spec import load_spec

    case, spec, tmp = str(w["case"]), str(w["spec"]), w["tmp"]
    _, spec_sha = load_spec(w["spec"])
    pack, record = str(tmp / "pack"), str(tmp / "record.json")
    return [
        ([str(HEALTHY), "--case-json", str(HEALTHY_CASE), "--json"], {0}),
        ([str(BLOWUP), "--case-json", str(BLOWUP_CASE)], {2}),
        ([str(UNITS), "--case-json", str(UNITS_CASE), "--report", "md"], VERDICT_EXITS),
        ([case], VERDICT_EXITS),
        ([case, "--json"], VERDICT_EXITS),
        ([case, "--report", "md"], VERDICT_EXITS),
        ([case, "--html", str(tmp / "r.html")], VERDICT_EXITS),
        ([case, "--spec", spec, "--spec-sha256", spec_sha], VERDICT_EXITS),
        ([case, "--spec", spec, "--spec-sha256", "0" * 64], VERDICT_EXITS),   # a changed spec
        ([case, "--pack", pack], VERDICT_EXITS),
        (["--check-pack", pack, "--root", case], {0}),
        ([case, "--record", record], VERDICT_EXITS),
        (["--check-record", record, "--root", case], {0}),
        (["--batch", str(w["runs"]), "--junit", str(tmp / "j.xml")], VERDICT_EXITS),
        (["--about"], {0}),
        (["--about", "--json"], {0}),
    ]
