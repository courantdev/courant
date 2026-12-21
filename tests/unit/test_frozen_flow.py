"""VER-30 as amended 18 Dec 2026 (T-FROZEN-FLOW-MOTION, G-UNIT-FROZEN-FLOW): a prescribed flow
that moves nothing is not accepted.

RRD RM-45 part A (box 3, 18 Dec 2026) ran three interFoam tutorials with `system/fvSolution`
`PIMPLE/frozenFlow yes`: laminar damBreak, RAS damBreak, laminar sloshingTank2D. Under
`--checks next` all three were accepted: `reader.prescribed_flow` read the switch, the log solves
no `p_rgh` or `U` (interFoam.C:156 skips `UEqn.H` and `pEqn.H`), so the reading check owed only
the phase fraction lines, which every step prints whole. But the velocity each starts from is
zero everywhere (`0/U` `uniform (0 0 0)`), and every Courant number interFoam printed is
`Courant Number mean: 0 max: 0`: v2406's CourantNo.H (src/finiteVolume/cfdTools/incompressible/
CourantNo.H:38-50) prints `0.5*gMax(sumPhi/V)*deltaT`, `sumPhi` the sum of `mag(phi)` over each
cell's faces, so a max of 0 is a flux of zero through every face. The phase fraction is advected
by that flux and was carried nowhere: its printed volume fraction never changes.

`reader.prescribed_flow` now accepts a prescribed flow only when that flow moves something
(`reading.prescribed_motion`): on a prescribed flow whose every Courant number read is 0, item
(b) of the reading check is owed, naming the fact, so the run is insufficient (VER-5.17), never
accepted, in any zone, and never rejected (a still fluid is not a broken law, and without a
specification Courant does not know the task's intent). RM-40 arm A's four interIsoFoam
prescribed flows, the runs the switch was built for, print a Courant number above 0 and keep
their verdicts.

Real fixtures: `tests/fixtures/real_openfoam/rm45_frozen_flow/<case>/` (PROVENANCE each): the two
damBreak runs are RM-45's kept cases, trimmed; sloshingTank2D is the same run re-run on box 3 in
the pinned image (RM-45 kept its 28 MB case on the box), every input RM-45's gate read
byte-identical. Held-in cases (RM-45 part A), seen from 18 Dec 2026.
"""

from __future__ import annotations

import gzip
import hashlib
import re
import shutil
from pathlib import Path

import pytest

from courant.forks import V2406
from courant.verify import checks, reading, verify_path
from courant.verify.reading import check_reading, prescribed_flow, prescribed_motion
from courant.verify.sentences import reading_missing_in
from courant.watcher.parser import LogParser

ROOT = Path(__file__).resolve().parents[2]
RM45 = ROOT / "tests" / "fixtures" / "real_openfoam" / "rm45_frozen_flow"
RM40 = ROOT / "tests" / "fixtures" / "real_openfoam" / "rm40"
IMAGE = ("opencfd/openfoam-default@sha256:"
         "dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a")

LAMINAR, RAS, SLOSHING = ("interFoam--laminar--damBreak", "interFoam--RAS--damBreak",
                          "interFoam--laminar--sloshingTank2D")
FROZEN = (LAMINAR, RAS, SLOSHING)
#: Each run's verdict under the default, as RM-45 recorded it (courant 1.0.2) and as before this
#: node: insufficient, never an accept (`reader.prescribed_flow` off: the flow is owed).
DEFAULT = {
    LAMINAR: ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"]),
    RAS: ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"]),
    SLOSHING: ("insufficient", "VER-5.5", ["insufficient.no_residuals"]),
}
#: Under `next` (RM-45: accept, VER-5.6, all three): insufficient on the reading check.
NEXT = ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"])
#: (Courant numbers read, all 0; Phase-1 volume fraction printed; time steps read) per run.
FACTS = {LAMINAR: (55, "0.130194", 55), RAS: (55, "0.130194", 55),
         SLOSHING: (1607, "0.337209", 1607)}
#: The opening words of the item (`reading.prescribed_motion`).
STILL = "the prescribed flow moves nothing"
#: Its opening words when no Courant number was read (the review of aac9e9f1).
UNSHOWN = "the prescribed flow's motion"

ISO = tuple(f"multiphase--interIsoFoam--{n}" for n in (
    "discInConstantFlow", "discInConstantFlowCyclicBCs", "discInReversedVortexFlow",
    "notchedDiscInSolidBodyRotation"))
#: RM-40 arm A's prescribed flows under `next` (tests/unit/test_rm40_reader_gaps.py `NEXT`).
ISO_NEXT = {
    ISO[0]: ("accept", "VER-5.6", []),
    ISO[1]: ("accept", "VER-5.6", []),
    ISO[2]: ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"]),
    ISO[3]: ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"]),
}


def _copy(tmp_path: Path, root: Path, slug: str) -> Path:
    case = tmp_path / slug
    shutil.copytree(root / slug, case)
    (case / "PROVENANCE.md").unlink()
    return case


def _codes(v) -> list[str]:
    return [r.code for r in v.reasons]


def _log(root: Path, slug: str, app: str) -> str:
    with gzip.open(root / slug / f"log.{app}.gz", "rt") as fh:
        return fh.read()


# ------------------------------------------------------------------------------ the fixtures
@pytest.mark.parametrize("slug", FROZEN)
def test_each_fixture_is_real_small_and_traced(slug):
    """Acceptance 1: each case is RM-45's run, under 1 MB, its PROVENANCE note naming the image,
    the date and the box; every file's SHA-256 in the note is the file's (of its decompressed
    bytes where the note recompressed it), and every file is listed."""
    case = RM45 / slug
    note = (case / "PROVENANCE.md").read_text()
    assert IMAGE in note and "18 Dec 2026" in note and "frozenFlow yes" in note
    total = sum(p.stat().st_size for p in case.rglob("*") if p.is_file())
    assert total < 1_000_000, total
    listed = dict(re.findall(r"^\| `([^`]+)` \| \d+ \| `([0-9a-f]{64})` \|", note, re.MULTILINE))
    files = {p.relative_to(case).as_posix() for p in case.rglob("*")
             if p.is_file() and p.name != "PROVENANCE.md"}
    assert set(listed) == files
    for rel, digest in listed.items():
        data = (case / rel).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            data = gzip.decompress(data)
        assert hashlib.sha256(data).hexdigest() == digest, rel
    assert "frozenFlow      yes;" in (case / "system" / "fvSolution").read_text()
    assert "uniform (0 0 0)" in (case / "0" / "U").read_text()


# ------------------------------------------------------------------------------ the verdicts
@pytest.mark.parametrize("slug", FROZEN)
def test_under_next_none_is_accepted(tmp_path, slug):
    """Acceptance 2: under `next` each run is insufficient on the reading check, the one item
    owed naming the fact: every Courant number read is 0 (with the count), the flux through
    every face is zero, and the phase fraction (its field, its unchanged printed volume
    fraction, the steps read) was carried nowhere."""
    v = verify_path(_copy(tmp_path, RM45, slug), checks="next")
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    missing = v.coverage.reading.missing
    assert len(missing) == 1 and missing[0].startswith(STILL), missing
    n, fraction, steps = FACTS[slug]
    for words in (f"every Courant number interFoam printed is 0 ({n:,} of {n:,} read)",
                  "the flux through every face is zero",
                  "the phase fraction it advects (alpha.water) is carried nowhere",
                  (f"its printed volume fraction is {fraction} in each of {steps:,} time steps "
                   "read"),
                  "so the run is not accepted"):
        assert words in missing[0], (words, missing[0])
    assert missing[0] in (reading_missing_in(v.not_assessed) or "")


@pytest.mark.usefixtures("checks_as_100")
@pytest.mark.parametrize("slug", FROZEN)
def test_under_1_0_xs_default_none_is_accepted(tmp_path, slug, monkeypatch):
    """Acceptance 3: under 1.0.x's default (`checks_as_100`: `reader.prescribed_flow` behind the
    flag, as before T-UNSEEN-PROMOTE) each keeps RM-45's verdict, and its whole document is the
    one the gate gives with the new item never asked."""
    case = _copy(tmp_path, RM45, slug)
    v = verify_path(case)
    assert (v.verdict, v.rule, _codes(v)) == DEFAULT[slug], (v.rule, v.not_assessed)
    assert STILL not in (reading_missing_in(v.not_assessed) or "")
    monkeypatch.setattr(reading, "prescribed_motion", lambda *a, **k: None)
    assert verify_path(case).to_json() == v.to_json()


@pytest.mark.parametrize("slug", FROZEN)
def test_promoted_alone_none_is_accepted(tmp_path, slug):
    """Acceptance 4: with `reader.prescribed_flow` promoted alone at 1.1.0 (T-UNSEEN-PROMOTE:
    `frozen_flow_a2` met; `reader.region_fields` still behind the flag), each run is
    insufficient by default for the same named fact, never accepted."""
    assert checks.PROMOTED[checks.READER_PRESCRIBED_FLOW] == "1.1.0"
    assert checks.READER_REGION_FIELDS in checks.NEXT
    v = verify_path(_copy(tmp_path, RM45, slug))
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    assert (reading_missing_in(v.not_assessed) or "").startswith(STILL)


@pytest.mark.parametrize("slug", ISO)
def test_the_healthy_prescribed_flows_keep_their_verdicts(tmp_path, slug):
    """Acceptance 5: RM-40 arm A's interIsoFoam prescribed flows, whose set velocity moves the
    disc (a Courant number above 0), keep their `next` verdicts, and the item is not said."""
    v = verify_path(_copy(tmp_path, RM40, slug), checks="next")
    assert (v.verdict, v.rule, _codes(v)) == ISO_NEXT[slug], (v.rule, v.not_assessed)
    assert not any(STILL in m for m in v.coverage.reading.missing)
    events = LogParser(run_id="t").parse_text(_log(RM40, slug, "interIsoFoam"))
    assert prescribed_motion("interIsoFoam", events) is None


# ------------------------------------------------------------------------------ the decision
def _events(text: str):
    return LogParser(run_id="t").parse_text(text)


def test_the_decision_reads_every_courant_number(tmp_path):
    """Acceptance 6: all of them 0, with at least one read, is a flow that moves nothing; one
    above 0 anywhere is motion (discInReversedVortexFlow prints 0 first, above 0 after); none
    read is owed too, in its own words (nothing read shows the flow moves; the review of
    aac9e9f1: item (d) does not always owe it); the phase fraction's words are said only where
    every Phase-1 line read prints the same volume fraction."""
    log = _log(RM45, LAMINAR, "interFoam")
    said = prescribed_motion("interFoam", _events(log), log_text=log)
    assert said is not None and said.startswith(STILL)
    assert "(55 of 55 read)" in said and "0.130194 in each of 55 time steps read" in said
    # one Courant number above 0, in the last step only (not the Interface line): motion
    last = [m.start() for m in re.finditer(r"^Courant Number mean: 0 max: 0$", log, re.MULTILINE)]
    assert len(last) == 56
    moved = (log[:last[-1]] + "Courant Number mean: 1e-09 max: 2e-09"
             + log[last[-1] + len("Courant Number mean: 0 max: 0"):])
    assert prescribed_motion("interFoam", _events(moved), log_text=moved) is None
    # no Courant number read at all: owed, in its own words (the review of aac9e9f1)
    bare = re.sub(r"^(Interface )?Courant Number mean: .*\n", "", log, flags=re.MULTILINE)
    assert "Courant Number" not in bare
    unshown = prescribed_motion("interFoam", _events(bare), log_text=bare)
    assert unshown is not None and unshown.startswith(UNSHOWN), unshown
    assert not unshown.startswith(STILL)
    for words in ("no Courant number interFoam printed was read",
                  "the phase fraction it advects (alpha.water)",
                  "a prescribed flow is accepted only when it moves something"):
        assert words in unshown, (words, unshown)
    # every Courant number 0 but a volume fraction that changed: still motionless (the flux is
    # the decision), and the volume fraction's words are not said
    # (the last step's last Phase-1 line: the field as advanced, not the predictor's print)
    head, _, tail = log.rpartition("Phase-1 volume fraction = 0.130194")
    changed = head + "Phase-1 volume fraction = 0.13" + tail
    still = prescribed_motion("interFoam", _events(changed), log_text=changed)
    assert still is not None and "printed volume fraction" not in still
    # the healthy reversed vortex: its first Courant number is 0, then above 0
    vortex = _log(RM40, ISO[2], "interIsoFoam")
    assert "Courant Number mean: 0 max: 0" in vortex
    assert prescribed_motion("interIsoFoam", _events(vortex), log_text=vortex) is None


def test_a_flow_not_prescribed_is_never_asked(tmp_path):
    """Acceptance 6: the item belongs to item (b) of a prescribed flow alone: on the same run
    read as a flowing run (`prescribed` None, the switch off), the pressure is owed as before and
    the item is not said; on it read as prescribed, it is the one item owed."""
    case = _copy(tmp_path, RM45, LAMINAR)
    log = _log(RM45, LAMINAR, "interFoam")
    events = _events(log)
    flowing = check_reading(solver="interFoam", pair=V2406, events=events, log_text=log,
                            exit_code=0, case_dir=str(case), checks="next", prescribed=None,
                            advected=None)
    assert not any(STILL in m for m in flowing.missing)
    assert any(m.startswith("the pressure: no residual of p_rgh") for m in flowing.missing)
    why = prescribed_flow("interFoam", pair=V2406, case_dir=str(case), events=events,
                          checks="next")
    assert why and "interFoam.C:156" in why
    held = check_reading(solver="interFoam", pair=V2406, events=events, log_text=log,
                         exit_code=0, case_dir=str(case), checks="next", prescribed=why)
    assert len(held.missing) == 1 and held.missing[0].startswith(STILL), held.missing
    assert not held.complete


def _local_euler_unprinted(tmp_path: Path) -> Path:
    """RM-45's laminar damBreak as a local-time-stepping run: `ddtSchemes/default localEuler`,
    and its log without the Courant lines v2406's interFoam does not print under LTS (it runs
    `setRDeltaT.H` in place of `CourantNo.H`, interFoam.C:81-102)."""
    case = _copy(tmp_path, RM45, LAMINAR)
    schemes = case / "system" / "fvSchemes"
    text = schemes.read_text()
    assert "default         Euler;" in text
    schemes.write_text(text.replace("default         Euler;", "default         localEuler;"))
    log = _log(RM45, LAMINAR, "interFoam")
    bare = re.sub(r"^(Interface )?Courant Number mean: .*\n", "", log, flags=re.MULTILINE)
    assert "Courant Number" not in bare
    with gzip.open(case / "log.interFoam.gz", "wt") as fh:
        fh.write(bare)
    return case


def test_a_local_euler_frozen_flow_printing_no_courant_number_is_not_accepted(tmp_path,
                                                                              monkeypatch):
    """The review of aac9e9f1 (major): item (d) owes no Courant number of a run that marches to a
    steady state (`case.local_euler`), so a frozen flow under `localEuler`, which prints none,
    was accepted under `next` with nothing read that shows it moves. Item (b) now owes its
    motion: insufficient, VER-5.17, the one item owed, and never the still flow's words (no
    Courant number of 0 was read either)."""
    case = _local_euler_unprinted(tmp_path)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule, _codes(v)) == NEXT, (v.rule, v.not_assessed)
    missing = v.coverage.reading.missing
    assert len(missing) == 1 and missing[0].startswith(UNSHOWN), missing
    assert "no Courant number interFoam printed was read" in missing[0]
    assert missing[0] in (reading_missing_in(v.not_assessed) or "")
    # the hole the finding names: with the item asked only where a Courant number was read (the
    # rule as first built), this run is accepted
    real = reading.prescribed_motion

    def first_built(solver, events, **kw):
        if not any(getattr(getattr(e, "payload", None), "courant_max", None) is not None
                   for e in events or ()):
            return None
        return real(solver, events, **kw)

    monkeypatch.setattr(reading, "prescribed_motion", first_built)
    hole = verify_path(case, checks="next")
    assert (hole.verdict, hole.rule) == ("accept", "VER-5.6"), (hole.rule, hole.not_assessed)


def test_a_local_euler_frozen_flow_marches_and_item_d_owes_nothing(tmp_path):
    """The same run read by `check_reading` with its case's config: the config marches to a
    steady state under `next`, so item (d) owes no Courant number, and the reading is still not
    complete, on item (b)'s motion alone. A Courant number read (the run as RM-45 ran it, every
    one 0) is the still flow's item, as before."""
    from courant.case.config import CaseConfig

    case = _local_euler_unprinted(tmp_path)
    config = CaseConfig.from_foam(str(case))
    assert config.is_local_euler() and config.marches_to_steady_state("next")
    log = _log(tmp_path, LAMINAR, "interFoam")
    events = _events(log)
    why = prescribed_flow("interFoam", pair=V2406, case_dir=str(case), events=events,
                          checks="next")
    assert why
    held = check_reading(solver="interFoam", pair=V2406, events=events, config=config,
                         log_text=log, exit_code=0, case_dir=str(case), checks="next",
                         prescribed=why)
    assert not held.complete
    assert len(held.missing) == 1 and held.missing[0].startswith(UNSHOWN), held.missing
    assert not any("Courant number:" in m or m == "the Courant number the solver printed"
                   for m in held.missing)
    printed = _log(RM45, LAMINAR, "interFoam")
    still = check_reading(solver="interFoam", pair=V2406, events=_events(printed), config=config,
                          log_text=printed, exit_code=0, case_dir=str(case), checks="next",
                          prescribed=why)
    assert len(still.missing) == 1 and still.missing[0].startswith(STILL), still.missing
