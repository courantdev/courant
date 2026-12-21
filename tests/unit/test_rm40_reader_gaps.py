"""VER-30, part 1 (T-GATE-READERS-1): three of RRD RM-40 arm A's reader gaps, each case a test.

Eight of arm A's 17 non-accepts under `--checks next` (RM-40's re-judge, `RM-40-rejudged-671ccdd9
.jsonl`, a check, not a measurement) come from readers outside rhoCentralFoam's log. Each case is
committed real, cut to what the readers read, under `tests/fixtures/real_openfoam/rm40/<case>/`,
with a PROVENANCE note (RM-40's kept logs, fetched from the cloud box on 28 Nov 2026, tarball
SHA-256 408042f9...; the tutorials' dictionaries from the pinned image; the case files from the
box or rebuilt there in the pinned image exactly as RM-40's runner ran them):

- four interIsoFoam disc-advection runs that print no residual (VER-5.5): their
  `system/fvSolution` writes `PIMPLE { frozenFlow yes; }`, which v2406 reads with
  `getOrDefault("frozenFlow", false)` (solutionControl.C:52), and interIsoFoam's outer loop then
  skips `UEqn.H` and `pEqn.H` (`if (pimple.frozenFlow()) { continue; }`, interIsoFoam.C:168).
  Behind `reader.rm40_gaps` the reading check owes no pressure or velocity residual and VER-5.5
  does not decide (`reading.prescribed_flow`, from the generated `solvers.prescribed_flow`).
  What it owes instead is the one equation such a run solves, the advected phase fraction: the
  lines the solver prints of it at every step (interIsoFoam/alphaEqn.H:37, `Phase-1 volume
  fraction = ... Min(alpha.<phase>) = ... Max(alpha.<phase>) = ...`, and isoAdvectionTemplates.C:
  457, `isoAdvection: After conservative bounding: min(alpha) = ..., max(alpha) = 1 + ...`),
  read whole by `reading.phase_fraction` (every number by a strict reader), on runs whose log
  agrees that the flow was prescribed (no step solves the solver's pressure or velocity). The law
  `bounds.phase_fraction` rejects a printed number that is not finite, and nothing else; a printed
  Phase-1 Min or Max outside [0, 1] beyond round-off (1e-12) is judged by no measured rule, so the
  reading check owes it: never an accept, in any zone, and never a reject, whether or not the
  solver clips (`reading.phase_fraction_out_of_bounds`); isoAdvection's overshoot before clipping
  past 1e-2 is an advisory that never rejects or caps (`bounds.phase_fraction_overshoot`). A
  frozen-flow run whose phase fraction is not read is never accepted. The viscosity enters no equation such a run solves (interIsoFoam.C:168 skips
  `UEqn.H`, `pEqn.H` and the turbulence correction), so `physics.nu`, whose own condition is a
  viscosity the solver uses, is set aside there (`applicability.viscosity_used`). Their
  `constant/polyMesh` and `0/alpha.water` were rebuilt on the box in the pinned image by the
  tutorials' own pre-solver steps (no solver), each file's SHA-256 the one RM-40's gate read.
- cavitatingFoam/LES/throttle: RM-40 recorded item (d), "the Courant number: the run adjusts its
  time step on it (adjustTimeStep yes) and none was read". cavitatingFoam's own `CourantNo.H`
  prints `phi Courant Number mean: ... max: ... acoustic max: ...` (CourantNo.H:59-62), which the
  parser's general Courant line refuses ("phi" is a word before it); its `setDeltaT.H:39` adjusts
  the step on the bulk number. Behind the switch the parser reads that line
  (`LogParser(phi_courant=True)`).
- three multi-region cases whose region fields no check read (P-REGION-FIELDS), item (e) of the
  reading check: behind the switch each region's fields at the time read are read per region
  (`_fluid_reader.read_fields(region_fields=True)`) and judged by the field plausibility check;
  a file read leaves item (e) only when that check decided. jouleHeatingSolid is committed (its
  kept case, from the box); the two chtMultiRegionFoam cases cannot be cut under 1 MB (their air
  region's judged fields are 13.1 MB and 1.7 MB gzipped) and are not committed: they were
  rebuilt in the pinned image on the box, their logs identical to RM-40's but for the clock, and
  judged there (the work order's Log). Also judged end to end on the committed CHT plate (a real
  v2406 chtMultiRegionSimpleFoam run, not one of RM-40's).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

import pytest

from courant.forks import V2406
from courant.verification._fluid_reader import read_fields, region_files
from courant.verify import verify_path
from courant.verify.reading import check_reading
from courant.verify.sentences import reading_missing_in

ROOT = Path(__file__).resolve().parents[2]
RM40 = ROOT / "tests" / "fixtures" / "real_openfoam" / "rm40"
CHT = ROOT / "tests" / "fixtures" / "real_openfoam" / "cht_plate" / "converged"
SCAN = json.loads((ROOT / "tests" / "fixtures" / "solvers" / "v2406.json").read_text())
#: Item (e)'s words (`sentences.regions_unread_missing`).
ITEM_E = "the fields the run wrote under its regions, read by no check"
#: RM-40's kept-log tarball, and its pinned image (its header's `image`).
KEPT_SHA256 = "408042f93b2c65342ce738555600bd60d17e1933d4bf43235edf8e8a62b269aa"
IMAGE = ("opencfd/openfoam-default@sha256:"
         "dd5aa20630a55722663bf83ba0cb74870cba130081303e32e3865007fa2aa35a")

ISO = tuple(f"multiphase--interIsoFoam--{n}" for n in (
    "discInConstantFlow", "discInConstantFlowCyclicBCs", "discInReversedVortexFlow",
    "notchedDiscInSolidBodyRotation"))
THROTTLE = "multiphase--cavitatingFoam--LES--throttle"
JOULE = "heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid"
#: The two chtMultiRegionFoam cases (solarBeamWithTrees, externalSolarLoad) are not here: their
#: judged time alone is 13.1 MB and 1.7 MB gzipped, over the 1 MB a fixture may hold (work order,
#: Log, 28 Nov 2026). Rebuilt in the pinned image and judged on the box instead.
REGION = (JOULE,)
CASES = (*ISO, THROTTLE, *REGION)

#: Each case's verdict under the default, as before VER-30 (main at 9030bdd1, on these fixtures;
#: the documents are byte-identical in that mode, `test_default_unchanged`).
DEFAULT = {
    ISO[0]: ("reject", "VER-5.4", ["physics.nu"]),
    ISO[1]: ("insufficient", "VER-5.5", ["insufficient.no_residuals"]),
    ISO[2]: ("insufficient", "VER-5.5", ["insufficient.no_residuals"]),
    ISO[3]: ("reject", "VER-5.4", ["physics.nu"]),
    THROTTLE: ("reject", "VER-5.3", ["bounds.turbulence", "bounding.k"]),
    JOULE: ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"]),
}
#: Each case's verdict under the switch (acceptance 5): an accept on a complete reading, or
#: `insufficient` for a true reason. discInConstantFlow and discInConstantFlowCyclicBCs accept on
#: their phase fraction, read at every step and printed within [0, 1] to round-off (the
#: tutorials' own `nu 0` set aside: no equation of theirs uses it); discInReversedVortexFlow and
#: notchedDiscInSolidBodyRotation (`clip false`) print a Phase-1 extreme outside [0, 1] (by
#: 3.88e-3 and 9.2e-5), which no measured rule judges, so they are insufficient (VER-5.17) for
#: that named reason (`NEXT_MISSING`); the throttle is held back by a rule of practice not measured on its kind
#: (VER-5.19): k bounded 3,525 times in its kept steps (`bounds.turbulence`), true of the run.
NEXT = {
    ISO[0]: ("accept", "VER-5.6", []),
    ISO[1]: ("accept", "VER-5.6", []),
    ISO[2]: ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"]),
    ISO[3]: ("insufficient", "VER-5.17", ["insufficient.reading_incomplete"]),
    THROTTLE: ("insufficient", "VER-5.19", ["insufficient.practice_unmeasured"]),
    JOULE: ("accept", "VER-5.6", []),
}
#: The words the reading check opens its item with for a printed Phase-1 extreme outside [0, 1]
#: (`reading.phase_fraction_out_of_bounds`), and the reason it gives.
OUT = "the phase fraction: printed outside [0, 1]"
UNMEASURED = "out-of-bounds phase fractions are not judged by a measured rule"
#: The one item the reading check names on each case `NEXT` makes insufficient on VER-5.17: the
#: value (exactly as the log prints it, never rounded; the review of 70e0cadd) and the step of
#: each real run's worst printed Phase-1 extreme.
NEXT_MISSING = {ISO[2]: (OUT, "Max 1.0038842166877 at time 7.758 "),
                ISO[3]: (OUT, "Min -9.2255340106217e-05 at time 1.413 ")}



def _as_1_0_x(case, **kw):
    """The verdict under 1.0.x's default (`checks_as_100`), where `reader.prescribed_flow` was
    behind the flag: the "under the default" lines of these tests were written against it. From
    1.1.0 the default reads the prescribed flow (T-UNSEEN-PROMOTE), as `next` does."""
    from tests.conftest import apply_checks_as_100

    with pytest.MonkeyPatch.context() as mp:
        apply_checks_as_100(mp)
        return verify_path(case, **kw)

def _copy(tmp_path: Path, slug: str) -> Path:
    case = tmp_path / slug
    shutil.copytree(RM40 / slug, case)
    (case / "PROVENANCE.md").unlink()
    return case


def _tree(case: Path) -> dict[str, str]:
    """Every file under `case` with its SHA-256: what TST-4 (read-only) compares."""
    out = {}
    for dirpath, _, files in os.walk(case):
        for f in files:
            p = Path(dirpath) / f
            out[str(p.relative_to(case))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _log(slug: str, app: str) -> str:
    with gzip.open(RM40 / slug / f"log.{app}.gz", "rt") as fh:
        return fh.read()


def _codes(v) -> list[str]:
    return [r.code for r in v.reasons]


# ------------------------------------------------------------------ the fixtures


@pytest.mark.parametrize("slug", CASES)
def test_each_case_is_real_small_and_traced(slug):
    """The test rule: each case is RM-40's real run, under 1 MB, gzipped where large, with a
    PROVENANCE note naming the box path, the date, the kept-log tarball's SHA-256 and the image;
    every file's SHA-256 in the note is the file's (of its decompressed bytes for a `.gz`)."""
    case = RM40 / slug
    note = (case / "PROVENANCE.md").read_text()
    assert IMAGE in note and "28 Nov 2026" in note and "/home/boxes/" in note
    assert KEPT_SHA256 in note
    total = sum(p.stat().st_size for p in case.rglob("*") if p.is_file())
    assert total < 1_000_000, total
    listed = dict(re.findall(r"^\| `([^`]+)` \| \d+ \| `([0-9a-f]{64})` \|", note, re.MULTILINE))
    files = {p.relative_to(case).as_posix() for p in case.rglob("*")
             if p.is_file() and p.name != "PROVENANCE.md"}
    assert set(listed) == files
    for rel, digest in listed.items():
        data = (case / rel).read_bytes()
        if rel.endswith(".gz"):
            data = gzip.decompress(data)
        assert hashlib.sha256(data).hexdigest() == digest, rel
        assert len(data) < 1_000_000 or rel.endswith(".gz"), rel


@pytest.mark.parametrize("slug", CASES)
@pytest.mark.usefixtures("checks_as_080")
def test_default_unchanged(tmp_path, slug):
    """Acceptance 6: under the default each of the six committed cases gets the verdict it got
    before VER-30, and it reads no more than before (no region file read, no prescribed flow)."""
    v = verify_path(_copy(tmp_path, slug))
    assert (v.verdict, v.rule, _codes(v)) == DEFAULT[slug], (v.rule, v.not_assessed)
    assert not any(n.startswith("The flow is prescribed") for n in v.not_assessed)


@pytest.mark.parametrize("slug", ISO)
def test_under_1_1_0s_default_each_frozen_flow_run_is_judged_as_under_next(tmp_path, slug):
    """1.1.0 turned `reader.prescribed_flow` on by default (T-UNSEEN-PROMOTE, RRD RM-45 part A2's
    frozen_flow_a2), so each interIsoFoam run gets under the default the verdict, rule and
    reasons `NEXT` names (discInConstantFlow and discInConstantFlowCyclicBCs accept on their
    phase fraction; the other two are insufficient for the printed extreme), and the law
    `bounds.phase_fraction` decides wherever `next` decides it. The "under the default" lines
    of the other tests here are 1.0.x's (`_as_1_0_x`)."""
    case = _copy(tmp_path, slug)
    v = verify_path(case)
    assert (v.verdict, v.rule, _codes(v)) == NEXT[slug], (v.rule, v.not_assessed)
    n = verify_path(case, checks="next")
    decided = [i.code for i in v.coverage.decided]
    assert ("bounds.phase_fraction" in decided) == (
        "bounds.phase_fraction" in [i.code for i in n.coverage.decided]), decided
    assert "bounds.phase_fraction" in decided
    assert v.coverage.reading == n.coverage.reading


@pytest.mark.parametrize("slug", CASES)
def test_under_the_switch_each_verdict_is_true(tmp_path, slug):
    """Acceptance 5: under the switch each case is an accept on a complete reading, or
    insufficient for the reason `NEXT` names; never an accept whose reading is incomplete."""
    v = verify_path(_copy(tmp_path, slug), checks="next")
    assert (v.verdict, v.rule, _codes(v)) == NEXT[slug], (v.rule, v.not_assessed)
    if slug in NEXT_MISSING:
        missing = v.coverage.reading.missing
        assert len(missing) == 1 and all(w in missing[0] for w in NEXT_MISSING[slug]), missing
        assert UNMEASURED in missing[0] and "whether or not the solver clips" in missing[0]
        assert UNMEASURED in (reading_missing_in(v.not_assessed) or "")
        return
    assert v.coverage.reading.complete, v.coverage.reading.missing
    assert reading_missing_in(v.not_assessed) is None


#: Each committed case's default-mode verdict document as it was before VER-30's code, on these
#: fixtures: written by main's code at 09fc640f (0.8.1.dev0, before this node's changes merged)
#: through `verify_path(case).to_json()` on a copy of the case without its PROVENANCE note,
#: normalised (`_normal`) and written with `json.dumps(doc, indent=1, sort_keys=True,
#: ensure_ascii=False)` (the directory's PROVENANCE note).
GOLDENS = ROOT / "tests" / "fixtures" / "real_openfoam" / "rm40_goldens"


def _normal(text: str) -> dict:
    """The volatile fields taken out as GATE-13's records take them out
    (`scripts/gate13_baseline.py` `_normal`, the schema goldens' rule): the Courant version read
    as `VERSION`, and `tool.checks`, the mark a mode carries, dropped. Every other byte compared:
    ADP-1's fork and version stay, as these documents were written by a gate that reports them."""
    from courant import __version__

    doc = json.loads(text.replace(f'"{__version__}"', '"VERSION"'))
    if isinstance(doc.get("tool"), dict):
        doc["tool"].pop("checks", None)
    return doc


@pytest.mark.parametrize("slug", CASES)
@pytest.mark.usefixtures("checks_as_080")
def test_default_document_is_the_pre_change_golden(tmp_path, slug):
    """Acceptance 6, byte for byte: under the default each committed case's whole `--json`
    document, normalised (`_normal`), is the one main's code wrote before this node's changes
    (`GOLDENS`), so no verdict byte under the default moved."""
    text = verify_path(_copy(tmp_path, slug)).to_json()
    assert str(tmp_path) not in text
    got = json.dumps(_normal(text), indent=1, sort_keys=True, ensure_ascii=False) + "\n"
    assert got == (GOLDENS / f"{slug}.default.json").read_text()


# ------------------------------------------------------------------ interIsoFoam (acceptance 1)


def test_the_prescribed_flow_table_is_the_generated_files():
    """One fact, one implementation: `solvers.V2406_PRESCRIBED_FLOW` and `FROZEN_FLOW_READ` are
    the scan's `frozen_flow` section (`scripts/v2406_solvers.py`, from the pinned image), and
    what the scan says each guard skips is the momentum and the pressure solve."""
    from courant.case import solvers

    facts = SCAN["frozen_flow"]
    assert solvers.V2406_PRESCRIBED_FLOW == {
        name: (f["dictionary"], "frozenFlow", f["at"]) for name, f in facts["solvers"].items()}
    assert all(f["skips"] == ["UEqn.H", "pEqn.H"] for f in facts["solvers"].values())
    assert solvers.FROZEN_FLOW_READ == (facts["read"]["default"], facts["read"]["source"])
    assert solvers.V2406_PRESCRIBED_FLOW["interIsoFoam"] == (
        "PIMPLE", "frozenFlow", "applications/solvers/multiphase/interIsoFoam/interIsoFoam.C:168")
    assert solvers.prescribed_flow(pair=V2406) == solvers.V2406_PRESCRIBED_FLOW
    assert solvers.UNKNOWN_TABLES.prescribed_flow is None      # a pair with no table: none


@pytest.mark.parametrize("slug", ISO)
def test_interisofoam_prescribed(tmp_path, slug):
    """Each real run: its log prints no `Solving for` line, its `fvSolution` writes `frozenFlow
    yes` in `PIMPLE`. Under the switch VER-5.5 does not decide, the reading check owes no
    pressure or velocity, and "not checked" says why, with the switch and the solver's line."""
    assert "Solving for" not in _log(slug, "interIsoFoam")
    v = verify_path(_copy(tmp_path, slug), checks="next")
    assert "insufficient.no_residuals" not in _codes(v), v.reasons
    said = [n for n in v.not_assessed if n.startswith("The flow is prescribed")]
    assert said == [("The flow is prescribed (PIMPLE/frozenFlow is on, and interIsoFoam then skips "
                     "its momentum and pressure solve (applications/solvers/multiphase/interIsoFoam/"
                     "interIsoFoam.C:168)): no momentum or pressure residual was owed, and the log "
                     "holds no residual history.")], v.not_assessed


@pytest.mark.parametrize("written", ["", "    frozenFlow      no;\n", "    frozenFlow      maybe;\n"],
                         ids=["not-written", "off", "not-a-switch"])
def test_a_flow_not_shown_prescribed_is_owed(tmp_path, written):
    """The same real run with the switch not written (v2406's default, off), written off, or
    written as no switch word: the flow is owed, so the run is insufficient on VER-5.5 as before
    (asks more, never less)."""
    case = _copy(tmp_path, ISO[1])
    path = case / "system" / "fvSolution"
    text = path.read_text()
    assert "    frozenFlow      yes;\n" in text
    path.write_text(text.replace("    frozenFlow      yes;\n", written))
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule, _codes(v)) == ("insufficient", "VER-5.5",
                                              ["insufficient.no_residuals"])
    assert not any(n.startswith("The flow is prescribed") for n in v.not_assessed)


def test_only_a_solver_whose_source_guards_is_prescribed(tmp_path):
    """`frozenFlow yes` read only for a solver whose own loop skips on it: pimpleFoam's does not
    (no guard in the scan), so the same switch prescribes nothing there; and nothing under
    `--checks 0.8.0` (nor 1.0.x's default, where `reader.prescribed_flow` was behind the flag)."""
    from courant.verify.reading import prescribed_flow
    from courant.watcher.parser import LogParser

    case = _copy(tmp_path, ISO[1])
    events = LogParser(run_id="t").parse_text(_log(ISO[1], "interIsoFoam"))
    got = prescribed_flow("interIsoFoam", pair=V2406, case_dir=str(case), checks="next",
                          events=events)
    assert got and "interIsoFoam.C:168" in got
    assert prescribed_flow("pimpleFoam", pair=V2406, case_dir=str(case), checks="next",
                           events=events) is None
    assert prescribed_flow("interIsoFoam", pair=V2406, case_dir=str(case),
                           checks="0.8.0", events=events) is None
    # on by default from 1.1.0 (T-UNSEEN-PROMOTE), as under next
    assert prescribed_flow("interIsoFoam", pair=V2406, case_dir=str(case),
                           checks="default", events=events) == got
    assert prescribed_flow("interIsoFoam", pair=V2406, case_dir=None, checks="next",
                           events=events) is None
    # Before any log (the pre-run check): the switch alone.
    assert prescribed_flow("interIsoFoam", pair=V2406, case_dir=str(case), checks="next",
                           events=()) == got


#: Lines v2406 interIsoFoam prints when its flow is solved (UEqn.H and pEqn.H), as the real
#: discInConstantFlowCyclicBCs run's step would hold them had `frozenFlow` been off at that
#: outer loop.
SOLVED_FLOW = ("smoothSolver:  Solving for Ux, Initial residual = 0.01, Final residual = 1e-07, "
               "No Iterations 3\n"
               "smoothSolver:  Solving for Uy, Initial residual = 0.01, Final residual = 1e-07, "
               "No Iterations 3\n"
               "GAMG:  Solving for p_rgh, Initial residual = 0.02, Final residual = 1e-08, "
               "No Iterations 9\n")


@pytest.mark.parametrize("where", ["every-step", "one-step", "pressure-only"])
def test_a_frozen_flow_switch_the_log_contradicts_is_not_prescribed(tmp_path, where):
    """The review of 3498dc0f, major 1: v2406 re-reads `frozenFlow` at every outer loop
    (pimpleControl.C:202, `solutionControl::read`), so the final `system/fvSolution` writing
    `frozenFlow yes` does not show the flow was prescribed in every step. The real case, its
    switch on, with a log whose steps (every one, or the last) solve U and p_rgh, or p_rgh
    alone: the flow is not prescribed (`prescribed_flow` None), "not checked" says nothing of a
    prescribed flow, and `physics.nu` is not set aside on it. Where every step solved the flow
    the phase fraction law is not run; where only the last did, the other 533 steps were frozen
    (v2406 re-reads the switch at every outer loop) and the law judges their phase fraction
    (`reading.frozen_phase_fraction`; the review of 70e0cadd, major)."""
    from courant.verify.reading import prescribed_flow
    from courant.watcher.parser import LogParser

    case = _copy(tmp_path, ISO[1])
    assert "    frozenFlow      yes;\n" in (case / "system" / "fvSolution").read_text()
    phase_1 = re.compile(r"^Phase-1 volume fraction = .*\n", re.MULTILINE)
    solved = SOLVED_FLOW if where != "pressure-only" else SOLVED_FLOW.splitlines(True)[-1]

    def edit(text: str) -> str:
        if where == "every-step":
            return phase_1.sub(lambda m: m.group(0) + solved, text)
        m = phase_1.search(text, _last_step(text))
        return text[:m.end()] + solved + text[m.end():]

    _edit_log(case, edit)
    with gzip.open(case / "log.interIsoFoam.gz", "rt") as fh:
        events = LogParser(run_id="t").parse_text(fh.read())
    assert prescribed_flow("interIsoFoam", pair=V2406, case_dir=str(case), checks="next",
                           events=events) is None
    v = verify_path(case, checks="next")
    assert not any(n.startswith("The flow is prescribed") for n in v.not_assessed), v.not_assessed
    assert not any(i.code == "physics.nu" and "frozenFlow" in i.reason
                   for i in v.coverage.abstained), v.coverage.abstained
    assert ("bounds.phase_fraction" in [i.code for i in v.coverage.decided]) == (
        where != "every-step"), v.coverage.decided


def test_whether_the_flow_is_prescribed_is_computed_once(tmp_path, monkeypatch):
    """One fact, computed once, in one place: a verdict asks `reading.prescribed_flow` once, with
    the parsed log, and hands its answer to the reading check, the policy and the viscosity's
    own condition; and reads the log's phase fraction once."""
    from courant.verify import reading

    calls, reads = [], []
    real, read = reading.prescribed_flow, reading.phase_fraction

    def counted(*a, **kw):
        calls.append(len(kw["events"]) > 0)
        return real(*a, **kw)

    def counted_read(*a, **kw):
        reads.append(1)
        return read(*a, **kw)

    monkeypatch.setattr(reading, "prescribed_flow", counted)
    monkeypatch.setattr(reading, "phase_fraction", counted_read)
    v = verify_path(_copy(tmp_path, ISO[0]), checks="next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), (v.rule, _codes(v))
    assert calls == [True] and reads == [1]


def test_a_prescribed_run_whose_end_is_unknown_is_not_accepted(tmp_path):
    """No false accept: the accepted real run with its log cut before `End` (and no exit code):
    a run whose end is unknown is not over (VER-5.16), prescribed flow or not."""
    case = _copy(tmp_path, ISO[1])
    path = case / "log.interIsoFoam.gz"
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    with gzip.open(path, "wt") as fh:
        fh.write(text[:text.rindex("\nEnd")] + "\n")
    v = verify_path(case, checks="next")
    assert v.verdict == "insufficient" and v.rule == "VER-5.16", (v.rule, _codes(v))


# ------------------------------------------------------------------ the phase fraction (review, major 1)

#: The largest excursion of the advected phase fraction outside [0, 1] each real run printed, and
#: on which line: isoAdvection's bounding line (before any clipping) or the solver's Phase-1 line.
WORST = {
    ISO[0]: (9.992007221626409e-14, "Phase-1"),
    ISO[1]: (9.38958e-06, "isoAdvection"),
    ISO[2]: (0.0038842166877389, "isoAdvection"),
    ISO[3]: (9.2255340106217e-05, "isoAdvection"),
}
#: The largest excursion of each real run's printed Phase-1 Min and Max outside [0, 1].
WORST_PHASE_1 = {ISO[0]: 9.992007221626409e-14, ISO[1]: 0.0, ISO[2]: 0.003884216687700004,
                 ISO[3]: 9.2255340106217e-05}


def _edit_log(case: Path, edit) -> None:
    path = case / "log.interIsoFoam.gz"
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    new = edit(text)
    assert new != text
    with gzip.open(path, "wt") as fh:
        fh.write(new)


def _last_step(text: str) -> int:
    return text.rindex("\nTime = ")


def _set_last(case: Path, old: str, new: str) -> None:
    """The first value `old` names in the last step of the real log written as `new`: `old` is
    the value's words with the value the healthy run prints (`Max(alpha.water) = 1\\n`), whose
    number stands for whatever that step printed there."""
    head, _, end = re.fullmatch(r"(.*[=+] )(\S+?)([ \n,])", old, re.DOTALL).groups()
    pattern = re.compile(re.escape(head) + r"\S+?" + re.escape(end))

    def edit(text: str) -> str:
        at = _last_step(text)
        tail, n = pattern.subn(new.replace("\\", "\\\\"), text[at:], count=1)
        assert n == 1, old
        return text[:at] + tail

    _edit_log(case, edit)


def _zone_one(monkeypatch) -> None:
    """The run placed in a measured kind (zone 1): every rule of practice not measured on that
    kind abstains there and caps nothing (D5)."""
    from courant.verify import applicability

    monkeypatch.setattr(applicability, "in_envelope",
                        lambda fp, env=None: ("interIsoFoam_disc", "a measured kind (the test's)"))


def _no_envelope(monkeypatch) -> None:
    """The measured envelope cannot be read: applicability is not assessed, and every check
    decides (`applicability.NOT_ASSESSED_NO_ENVELOPE`)."""
    from courant.verify import applicability

    monkeypatch.setattr(applicability, "envelope", lambda: None)


#: The ways a verdict can be asked of a run under the switch: zone 2 (the real runs' own,
#: interIsoFoam being no measured kind), zone 1, without the applicability decision, and with
#: the envelope unreadable.
ZONES = ("zone-2", "zone-1", "no-decision", "no-envelope")


def _gaps_off(monkeypatch) -> None:
    """`reader.rm40_gaps` off, every other check of the mode as it is (the zone's patch kept)."""
    from courant.verify import checks

    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name == checks.READER_RM40_GAPS else real(name, mode)))


def _in_zone(monkeypatch, zone: str) -> None:
    if zone == "zone-1":
        _zone_one(monkeypatch)
    elif zone == "no-envelope":
        _no_envelope(monkeypatch)
    elif zone == "no-decision":
        from courant.verify import checks

        real = checks.enabled
        monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
            False if name == checks.DECIDE_APPLICABILITY else real(name, mode)))


@pytest.mark.parametrize("slug", ISO)
def test_the_phase_fraction_lines_are_read(slug):
    """`reading.phase_fraction` reads, in every step of the real log, the solver's Phase-1 line
    (interIsoFoam/alphaEqn.H:37-41) and isoAdvection's bounding line (isoAdvectionTemplates.C:
    457-458) whole, the worst excursion outside [0, 1] over both and on each, and finds every
    number finite."""
    from courant.verify.reading import ISO_BOUNDING, PHASE_1, phase_fraction

    log = _log(slug, "interIsoFoam")
    got = phase_fraction(log)
    steps = log.count("\nTime = ")
    assert got.steps == steps > 0
    assert got.lacking == {PHASE_1: 0, ISO_BOUNDING: 0}
    assert got.phases == ("alpha.water",)
    excursion, line = WORST[slug]
    assert got.worst.excursion == pytest.approx(excursion, rel=1e-12)
    assert got.worst.line == {"isoAdvection": ISO_BOUNDING, "Phase-1": PHASE_1}[line]
    assert got.worst.time is not None
    assert got.worst_of[PHASE_1].excursion == pytest.approx(WORST_PHASE_1[slug], rel=1e-12)
    assert got.not_finite == {PHASE_1: None, ISO_BOUNDING: None}


@pytest.mark.parametrize(("token", "value"), [
    ("0", 0.0), ("1", 1.0), ("-0.2", -0.2), ("9.38958e-06", 9.38958e-06), ("1e-13", 1e-13),
    ("+1.5", 1.5), (".5", 0.5), ("1.", 1.0), ("1E+2", 100.0),
    ("nan", "nan"), ("-nan", "nan"), ("NaN", "nan"), ("inf", "inf"), ("-inf", "-inf"),
    ("1_0", None), ("0x1p0", None), ("abc", None), ("1e999", None), ("infinity", None),
    ("1.0.0", None), ("", None), ("--1", None), ("nan(0x1)", None),
])
def test_each_printed_number_is_read_strictly(token, value):
    """A printed number is read as a C++ stream prints a double, and nothing else: a decimal, or
    `nan`/`inf` with a sign (not finite). Python's own `float` takes `1_0`; a number the strict
    reader does not read is not read, never finite (the reading check owes its line)."""
    import math

    from courant.verify.reading import _strict

    got = _strict(token)
    if value is None:
        assert got is None
    elif value == "nan":
        assert got is not None and math.isnan(got)
    elif value in ("inf", "-inf"):
        assert got == float(value)
    else:
        assert got == value


@pytest.mark.parametrize("slug", ISO)
def test_each_frozen_flow_run_judges_its_phase_fraction(tmp_path, slug):
    """Under the switch the law `bounds.phase_fraction` (a printed number not finite) decides on
    each real run and finds every number finite; the advisory on the overshoot before clipping
    (within 1e-2 on all four) finds nothing and caps nothing. The two runs whose printed Phase-1
    extremes are within round-off of [0, 1] accept; the two that print outside it are
    insufficient for that named reason, never accepted and never rejected. Under the default
    neither runs."""
    from courant.verification.checks import PHASE_FRACTION_TOLERANCE
    from courant.verify.reading import PHASE_FRACTION_ROUND_OFF

    case = _copy(tmp_path, slug)
    v = verify_path(case, checks="next")
    assert "bounds.phase_fraction" in [i.code for i in v.coverage.decided], v.coverage.decided
    assert "bounds.phase_fraction" not in _codes(v)
    assert PHASE_FRACTION_TOLERANCE == 1e-2 and PHASE_FRACTION_ROUND_OFF == 1e-12
    assert WORST[slug][0] < PHASE_FRACTION_TOLERANCE
    assert not [a for a in v.advisories or () if a.code.startswith("bounds.phase")]
    assert not v.coverage.caps
    if WORST_PHASE_1[slug] <= PHASE_FRACTION_ROUND_OFF:
        assert (v.verdict, v.rule) == ("accept", "VER-5.6")
    else:
        assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")
    assert "bounds.phase_fraction" not in _as_1_0_x(case).to_json()


@pytest.mark.parametrize("cut", ["every-phase-1", "last-phase-1", "last-isoadvection",
                                 "min-unreadable", "max-underscored", "fraction-hex",
                                 "bounding-unreadable"])
def test_a_phase_fraction_not_read_is_owed(tmp_path, cut):
    """Never an accept on a frozen flow whose phase fraction is not read: the accepted real run
    with its Phase-1 lines removed, or one step's, or one step's isoAdvection line, or one
    number of the last step's lines written as no number a stream prints (`abc`, `1_0`, which
    Python's `float` reads as 10, a hex float): the reading check names the phase fraction and
    the run is insufficient (VER-5.17), never accepted and never rejected (a number not read is
    not finite either)."""
    def edit(text: str) -> str:
        if cut == "every-phase-1":
            return re.sub(r"^Phase-1 volume fraction = .*\n", "", text, flags=re.MULTILINE)
        at = _last_step(text)
        head, tail = text[:at], text[at:]
        pattern = r"^Phase-1 volume fraction = .*\n" if cut == "last-phase-1" \
            else r"^isoAdvection: After conservative bounding: .*\n"
        return head + re.sub(pattern, "", tail, count=1, flags=re.MULTILINE)

    case = _copy(tmp_path, ISO[1])
    edits = {"min-unreadable": ("Min(alpha.water) = 0 ", "Min(alpha.water) = abc "),
             "max-underscored": ("Max(alpha.water) = 1\n", "Max(alpha.water) = 1_0\n"),
             "fraction-hex": ("Phase-1 volume fraction = 0 ", "Phase-1 volume fraction = 0x1p-4 "),
             "bounding-unreadable": ("min(alpha) = 0,", "min(alpha) = 0..1,")}
    if cut in edits:
        _set_last(case, *edits[cut])
    else:
        _edit_log(case, edit)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, _codes(v))
    said = reading_missing_in(v.not_assessed) or ""
    assert "the phase fraction" in said, v.not_assessed
    assert ("in 1 of 534 time steps" in said) == (cut != "every-phase-1"), said
    assert "read whole" in said


@pytest.mark.parametrize(("slug", "old", "new"), [
    (ISO[0], "Min(alpha.water) = 0 ", "Min(alpha.water) = nan "),
    (ISO[0], "Max(alpha.water) = 1\n", "Max(alpha.water) = inf\n"),
    (ISO[1], "Min(alpha.water) = 0 ", "Min(alpha.water) = -nan "),
    (ISO[1], "Max(alpha.water) = 1\n", "Max(alpha.water) = -inf\n"),
    (ISO[1], "Phase-1 volume fraction = 0 ", "Phase-1 volume fraction = nan "),
    (ISO[2], "Phase-1 volume fraction = 0 ", "Phase-1 volume fraction = inf "),
    (ISO[1], "max(alpha) = 1 + 0\n", "max(alpha) = 1 + nan\n"),
    (ISO[2], "min(alpha) = 0,", "min(alpha) = -inf,"),
    (ISO[3], "min(alpha) = 0,", "min(alpha) = NaN,"),
], ids=["min-nan", "max-inf", "min-minus-nan", "max-minus-inf", "fraction-nan", "fraction-inf",
        "bounding-max-nan", "bounding-min-inf", "bounding-min-NaN"])
@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.usefixtures("checks_as_080")
def test_a_non_finite_phase_fraction_rejects_by_law(tmp_path, monkeypatch, slug, old, new, zone):
    """Requirement (1): a printed phase fraction number that is not finite (the Phase-1 line's
    domain fraction, Min or Max; the bounding line's min or max) is no volume share: the law
    rejects (VER-5.3, MAJOR), naming the value, in every zone, with or without the decision.
    Under the default the run is what it was."""
    _in_zone(monkeypatch, zone)
    case = _copy(tmp_path, slug)
    _set_last(case, old, new)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("reject", "VER-5.3"), (v.rule, _codes(v), v.not_assessed)
    r = [r for r in v.reasons if r.code == "bounds.phase_fraction"]
    last = re.findall(r"^Time = (\S+)", _log(slug, "interIsoFoam"), re.MULTILINE)[-1]
    assert r and "not finite" in r[0].summary and f"time {last} " in r[0].summary, \
        [(x.code, x.summary) for x in v.reasons]
    d = verify_path(case)
    assert (d.verdict, d.rule) == DEFAULT[slug][:2]


#: `clip` in discInConstantFlowCyclicBCs' alpha entry (written `clip true;`), written each way:
#: whatever the gate would read of it, a printed value outside [0, 1] is judged by no measured
#: rule, so none of these changes the verdict (no clip reader decides anything).
CLIP = {
    "true": "        clip            true;\n",
    "false": "        clip            false;\n",
    "quoted": '        clip            "true";\n',
    "pattern": '        "(clip|clamp)"  true;\n',
    "absent": "",
}


@pytest.mark.parametrize("clip", sorted(CLIP))
@pytest.mark.parametrize(("old", "new", "shown"), [
    ("Max(alpha.water) = 1\n", "Max(alpha.water) = 1.5\n", "Max 1.5 at time 20"),
    ("Min(alpha.water) = 0 ", "Min(alpha.water) = -0.2 ", "Min -0.2 at time 20"),
    ("Max(alpha.water) = 1\n", "Max(alpha.water) = 1.000000001\n", "Max 1.000000001 at time 20"),
], ids=["max-1.5", "min-negative", "max-past-round-off"])
def test_a_phase_fraction_outside_the_bounds_is_insufficient_whether_or_not_it_is_clipped(
        tmp_path, clip, old, new, shown):
    """Requirement (2), whatever `clip` says: a printed Phase-1 Min below 0 or Max above 1 by
    more than 1e-12 is judged by no measured rule, so the run is never accepted and never
    rejected on it: insufficient (VER-5.17), naming the value exactly as printed (never rounded:
    `1.000000001` is not shown as `1`, the review of 70e0cadd), the step and why. The law is not
    raised (every number is finite). Under the default the run is what it was."""
    case = _copy(tmp_path, ISO[1])
    path = case / "system" / "fvSolution"
    text = path.read_text()
    assert CLIP["true"] in text
    path.write_text(text.replace(CLIP["true"], CLIP[clip]))
    _set_last(case, old, new)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, _codes(v),
                                                                  v.not_assessed)
    said = reading_missing_in(v.not_assessed) or ""
    assert OUT in said and shown in said and UNMEASURED in said, said
    assert "bounds.phase_fraction" not in _codes(v)
    d = _as_1_0_x(case)
    assert (d.verdict, d.rule) == DEFAULT[ISO[1]][:2]


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("slug", [ISO[0], ISO[1], ISO[2]])
def test_a_phase_fraction_outside_the_bounds_is_never_accepted_in_any_zone(
        tmp_path, monkeypatch, zone, slug):
    """Requirement (2), in zone 2, zone 1 (where a rule of practice caps nothing), without the
    applicability decision and with the envelope unreadable (where every check decides): a
    printed Max of 1.5 makes the run insufficient (VER-5.17), never an accept or a reject."""
    _in_zone(monkeypatch, zone)
    case = _copy(tmp_path, slug)
    _set_last(case, "Max(alpha.water) = 1\n", "Max(alpha.water) = 1.5\n")
    v = verify_path(case, checks="next")
    assert v.verdict == "insufficient", (v.rule, _codes(v), v.not_assessed)
    assert OUT in "".join(n for n in v.not_assessed), v.not_assessed


@pytest.mark.parametrize(("new", "verdict"), [
    ("Max(alpha.water) = 1.0000000000001\n", "accept"),
    ("Max(alpha.water) = 1.000000000002\n", "insufficient"),
    ("Max(alpha.water) = -0\n", "accept"),
], ids=["within-round-off", "past-round-off", "negative-zero"])
def test_round_off_is_one_part_in_a_trillion(tmp_path, new, verdict):
    """The round-off: a printed Max within 1e-12 of 1 is in [0, 1] (the unclipped
    discInConstantFlow prints 9.99e-14 outside); past it, insufficient."""
    case = _copy(tmp_path, ISO[1])
    _set_last(case, "Max(alpha.water) = 1\n", new)
    v = verify_path(case, checks="next")
    assert v.verdict == verdict, (v.rule, _codes(v), v.not_assessed)


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize(("new", "advised"), [("1 + 0.009", False), ("1 + 0.011", True),
                                              ("1 + 0.5", True)],
                         ids=["within-tolerance", "past-tolerance", "far-past"])
def test_the_overshoot_before_clipping_is_an_advisory(tmp_path, monkeypatch, zone, new, advised):
    """Requirement (3): isoAdvection's overshoot before clipping past 1e-2 (its bounding line)
    is an advisory (`bounds.phase_fraction_overshoot`) and changes nothing of an accepted
    document's verdict, grade or reasons: with the printed Phase-1 line within [0, 1] the real
    run accepts with the grade and reasons it has without the overshoot, in zone 2, zone 1,
    without the decision and with the envelope unreadable (where every other check decides; the
    review of 70e0cadd, minor 3). Under the decision it is listed among the advisories, and
    without it said in "not checked"; never a reason, a cap or a mark on the grade."""
    _in_zone(monkeypatch, zone)
    base = verify_path(_copy(tmp_path / "base", ISO[1]), checks="next")
    assert (base.verdict, base.rule) == ("accept", "VER-5.6"), (base.rule, _codes(base))
    case = _copy(tmp_path, ISO[1])
    _set_last(case, "max(alpha) = 1 + 0\n", f"max(alpha) = {new}\n")
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule, v.grade) == (base.verdict, base.rule, base.grade), \
        (v.rule, v.grade, _codes(v), v.not_assessed)
    assert [(r.code, r.summary) for r in v.reasons] == [(r.code, r.summary)
                                                       for r in base.reasons]
    assert "bounds.phase_fraction_overshoot" not in _codes(v)
    said = [n for n in v.not_assessed if n.startswith("bounds.phase_fraction_overshoot")
            and "found minor" in n]
    if zone == "no-decision":
        assert v.advisories is None or not [a for a in v.advisories
                                            if a.code == "bounds.phase_fraction_overshoot"]
        assert bool(said) == advised, v.not_assessed
        if advised:
            assert "before any clipping" in said[0] and "never decides" in said[0], said
    else:
        got = [a for a in v.advisories or () if a.code == "bounds.phase_fraction_overshoot"]
        assert bool(got) == advised, v.advisories
        assert not v.coverage.caps
        assert "bounds.phase_fraction_overshoot" not in [i.code for i in v.coverage.decided]


def test_the_overshoot_caps_nothing_beyond_the_bounds_rule(tmp_path):
    """Requirement (3) beside (2): an overshoot past 1e-2 and a printed Max of 1.5 together are
    insufficient (VER-5.17) for the printed value, as (2) alone gives, not VER-5.19."""
    case = _copy(tmp_path, ISO[1])
    _set_last(case, "max(alpha) = 1 + 0\n", "max(alpha) = 1 + 0.5\n")
    _set_last(case, "Max(alpha.water) = 1\n", "Max(alpha.water) = 1.5\n")
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, _codes(v))
    assert not v.coverage.caps


def _first_step_solved(case: Path) -> None:
    """The real discInConstantFlowCyclicBCs run's first step as it would read had `frozenFlow`
    been off at its outer loop: the flow solved (U and p_rgh) after its phase fraction lines;
    every later step as the run printed it, frozen."""
    phase_1 = re.compile(r"^Phase-1 volume fraction = .*\n", re.MULTILINE)

    def edit(text: str) -> str:
        m = phase_1.search(text)
        return text[:m.end()] + SOLVED_FLOW + text[m.end():]

    _edit_log(case, edit)


def _switch_off(case: Path) -> None:
    path = case / "system" / "fvSolution"
    text = path.read_text()
    assert "    frozenFlow      yes;\n" in text
    path.write_text(text.replace("    frozenFlow      yes;\n", "    frozenFlow      no;\n"))


def test_the_frozen_steps_of_a_run_that_solved_the_flow_are_read():
    """`reading.phase_fraction(flow=)`, which `reading.frozen_phase_fraction` asks: of the real
    run with its first step solving U and p_rgh, the 533 later steps are read (each holds no
    residual of the solver's own pressure or velocity) and the first is counted as solved; the
    prescribed reading of the same log reads all 534. A step with a pressure residual alone
    solved the flow too."""
    from courant.verify.reading import ISO_BOUNDING, PHASE_1, phase_fraction

    log = _log(ISO[1], "interIsoFoam")
    m = re.search(r"^Phase-1 volume fraction = .*\n", log, re.MULTILINE)
    mixed = log[:m.end()] + SOLVED_FLOW + log[m.end():]
    flow = ("p_rgh", "U")
    read = phase_fraction(mixed, flow=flow)
    assert (read.steps, read.solved) == (533, 1)
    assert read.lacking == {PHASE_1: 0, ISO_BOUNDING: 0}
    whole = phase_fraction(mixed)
    assert (whole.steps, whole.solved) == (534, 0)
    only_p = log[:m.end()] + SOLVED_FLOW.splitlines(True)[-1] + log[m.end():]
    assert phase_fraction(only_p, flow=flow).solved == 1
    assert phase_fraction(log, flow=flow).solved == 0


def _every_step_solved(case: Path) -> None:
    """The real discInConstantFlowCyclicBCs run as a genuinely flowing run would print it: the
    flow solved (U and p_rgh) in every step, after its phase fraction lines."""
    phase_1 = re.compile(r"^Phase-1 volume fraction = .*\n", re.MULTILINE)
    _edit_log(case, lambda text: phase_1.sub(lambda m: m.group(0) + SOLVED_FLOW, text))


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("last", ["in-bounds", "max-1.5", "nan"])
def test_a_run_that_solved_the_flow_in_one_step_judges_its_frozen_steps(
        tmp_path, monkeypatch, zone, last):
    """The reviews of 70e0cadd and bfcff2bb, major: v2406 re-reads `frozenFlow` at every outer
    loop (pimpleControl.C:202), so the `fvSolution` a run ends with does not show which steps
    were frozen: a step of the log with no residual of the solver's own pressure or velocity
    was. The real run with its first step solving U and p_rgh, and its last step (a frozen one)
    printing a Max of 1.5, nan, or what it printed, with `frozenFlow` written on and written
    off at the end: either way the run is not prescribed (VER-5.5, the pressure and velocity
    owed, `physics.nu` as on any flowing run), and the phase fraction of its 533 frozen steps
    is judged exactly as on a prescribed run: nan rejects by law (VER-5.3), 1.5 is never
    accepted (insufficient, VER-5.17, for the named reason, wherever the flow's own evidence
    rejects nothing), and in bounds the verdict is a
    flowing run's (an accept in zone 1, the practice cap in zone 2), and in each of the four
    the verdict, rule, grade and reasons of the same log under the same checks with
    `reader.rm40_gaps` off (the review of e6922cfb, minor), in zone 2, zone 1, without
    the decision and with the envelope unreadable. The switch written off changes nothing of
    it. A genuinely flowing copy (every step solves the flow) has no frozen step, and its phase
    fraction is judged by nothing, as before."""
    from courant.verify.reading import frozen_phase_fraction

    _in_zone(monkeypatch, zone)
    edits = {"max-1.5": ("Max(alpha.water) = 1\n", "Max(alpha.water) = 1.5\n"),
             "nan": ("Max(alpha.water) = 1\n", "Max(alpha.water) = nan\n")}
    cases = []
    for name in ("frozen", "switched-off", "genuine"):
        case = _copy(tmp_path / name, ISO[1])
        if last in edits:
            _set_last(case, *edits[last])
        (_every_step_solved if name == "genuine" else _first_step_solved)(case)
        cases.append(case)
    case, switched_off, genuine = cases
    _switch_off(switched_off)
    expected = {"zone-1": ("accept", "VER-5.6"), "zone-2": ("insufficient", "VER-5.19")}
    # A genuinely flowing run: no frozen step, so nothing of its phase fraction is judged.
    with gzip.open(genuine / "log.interIsoFoam.gz", "rt") as fh:
        assert frozen_phase_fraction("interIsoFoam", pair=V2406, log_text=fh.read()) is None
    g = verify_path(genuine, checks="next")
    if zone != "no-decision":
        assert "bounds.phase_fraction" not in [i.code for i in g.coverage.decided]
    assert "the phase fraction" not in (reading_missing_in(g.not_assessed) or "")
    assert "bounds.phase_fraction" not in _codes(g)
    got = []
    for run in (case, switched_off):
        v = verify_path(run, checks="next")
        got.append(v)
        assert not any(n.startswith("The flow is prescribed") for n in v.not_assessed)
        said = reading_missing_in(v.not_assessed) or ""
        if last == "nan":
            assert (v.verdict, v.rule) == ("reject", "VER-5.3"), (v.rule, _codes(v))
            r = [r for r in v.reasons if r.code == "bounds.phase_fraction"]
            assert r and "Max nan at time 20" in r[0].summary and "not finite" in r[0].summary
        elif last == "max-1.5":
            assert v.verdict != "accept", (v.rule, _codes(v))
            if g.verdict != "reject" or zone in expected:
                # Where the flow's own evidence rejects nothing (without the decision, or with
                # the envelope unreadable, it rejects on `physics.laminar_unstable`), the frozen
                # steps' printed value alone holds the run back.
                assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, _codes(v))
                assert OUT in said and "Max 1.5 at time 20" in said and UNMEASURED in said, said
            assert "bounds.phase_fraction" not in _codes(v)
        else:
            assert "the phase fraction" not in said
            assert "bounds.phase_fraction" not in _codes(v)
            if zone in expected:
                assert (v.verdict, v.rule) == expected[zone], (v.rule, _codes(v), v.not_assessed)
            # In every zone: the frozen steps' phase fraction, printed in bounds, changes
            # nothing of the verdict: the same log under the same checks with the switch off.
            with monkeypatch.context() as m:
                _gaps_off(m)
                off = verify_path(run, checks="next")
            assert (v.verdict, v.rule, v.grade, [(r.code, r.summary) for r in v.reasons]) == (
                off.verdict, off.rule, off.grade, [(r.code, r.summary) for r in off.reasons]), \
                (zone, v.rule, off.rule, _codes(v), _codes(off), v.not_assessed,
                 off.not_assessed)
        if zone != "no-decision":
            assert "bounds.phase_fraction" in [i.code for i in v.coverage.decided]
        assert "bounds.phase_fraction" not in _as_1_0_x(run).to_json()
    # The switch as the file ends changes nothing: the same verdict, rule, grade and reasons.
    v, w = got
    assert (v.verdict, v.rule, v.grade, [(r.code, r.summary) for r in v.reasons]) == (
        w.verdict, w.rule, w.grade, [(r.code, r.summary) for r in w.reasons])


def test_a_frozen_step_whose_phase_fraction_is_not_read_is_owed(tmp_path, monkeypatch):
    """Unparseable means not read, in a frozen step as on a prescribed run: the run with its
    first step solving the flow and its last (frozen) step's Max written `1_0` is never accepted:
    the reading check names the line in 1 of the 533 frozen steps (zone 1, where the same run
    with its last step as printed accepts)."""
    _zone_one(monkeypatch)
    case = _copy(tmp_path, ISO[1])
    _first_step_solved(case)
    _set_last(case, "Max(alpha.water) = 1\n", "Max(alpha.water) = 1_0\n")
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, _codes(v))
    said = reading_missing_in(v.not_assessed) or ""
    assert ("no `Phase-1 volume fraction` line read whole" in said
            and "in 1 of 533 frozen time steps (the flow was solved in 1 others)" in said), said


def test_the_overshoot_is_advisory_only_on_its_entry_and_applies_says_so_first():
    """The review of the frozen-steps diff, blocking: "advisory only, never decides" is a flag
    of the overshoot's registry entry (`kinds.Entry.advisory_only`), which
    `applicability.applies` answers before anything else and `applicability.capped` honours,
    whatever the subject: zone 1, zone 2 and the envelope not assessed (where every other entry
    decides). It is no former switch (`applicability._OWN_CONDITIONS`, D3, asserted exactly by
    `test_applies.py`), and it is the one entry so marked."""
    from types import SimpleNamespace

    from courant.verify import applicability as ap
    from courant.verify import kinds

    code = "bounds.phase_fraction_overshoot"
    assert kinds.BY_ID[code].advisory_only
    assert [e.id for e in kinds.REGISTRY if e.advisory_only] == [code]
    assert code not in ap._OWN_CONDITIONS
    advisory = ap.BY_ID[code]
    other = next(e for e in ap.REGISTRY if e.kind == kinds.PRACTICE and not e.advisory_only
                 and e.id not in ap._OWN_CONDITIONS)
    zones = {"zone-1": SimpleNamespace(not_assessed=None, kind=("a_kind", "measured")),
             "zone-2": SimpleNamespace(not_assessed=None, kind=(None, "no measured kind")),
             "no-envelope": SimpleNamespace(not_assessed=ap.NOT_ASSESSED_NO_ENVELOPE,
                                            kind=(None, None))}
    for zone, s in zones.items():
        assert ap.applies(advisory, s) == (False, ap.ADVISORY_ONLY), zone
        assert advisory.applies(s) == (False, ap.ADVISORY_ONLY), zone
        assert not ap.capped(advisory, s), zone
    # The same subjects, asked of a rule of practice that is not advisory only: with the
    # envelope not read it decides, and in zone 2 it caps.
    assert ap.applies(other, zones["no-envelope"]) == (True, ap.NOT_ASSESSED_NO_ENVELOPE)
    assert ap.capped(other, zones["zone-2"])


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("run", ["prescribed", "frozen-steps"])
def test_the_overshoot_changes_no_verdict_grade_or_reason(tmp_path, monkeypatch, zone, run):
    """The review of the frozen-steps diff, blocking: an overshoot far past the tolerance
    (1 + 0.5) on the last step's bounding line, on the real prescribed run and on the same run
    with its first step solving the flow (its frozen steps judged), leaves the verdict, the
    rule, the grade and every reason those of the same run without it, in zone 2, zone 1,
    without the decision and with the envelope unreadable; under the decision the abstention's
    reason is `applicability.ADVISORY_ONLY`, and it is no cap and not decided."""
    from courant.verify.applicability import ADVISORY_ONLY

    _in_zone(monkeypatch, zone)
    code = "bounds.phase_fraction_overshoot"
    got = []
    for name, overshoot in (("base", False), ("overshoot", True)):
        case = _copy(tmp_path / name, ISO[1])
        if run == "frozen-steps":
            _first_step_solved(case)
        if overshoot:
            _set_last(case, "max(alpha) = 1 + 0\n", "max(alpha) = 1 + 0.5\n")
        got.append(verify_path(case, checks="next"))
    base, v = got
    assert (v.verdict, v.rule, v.grade) == (base.verdict, base.rule, base.grade), \
        (zone, run, v.rule, v.grade, _codes(v), v.not_assessed)
    assert [(r.code, r.summary) for r in v.reasons] == [(r.code, r.summary)
                                                       for r in base.reasons]
    assert code not in _codes(v)
    if zone != "no-decision":
        assert not any(c.code == code for c in v.coverage.caps or ())
        assert code not in [i.code for i in v.coverage.decided]
        why = [i.reason for i in v.coverage.abstained if i.code == code]
        assert why == [ADVISORY_ONLY], v.coverage.abstained
    else:
        assert any(n.startswith(code) and ADVISORY_ONLY in n for n in v.not_assessed), \
            v.not_assessed


#: The step the flow was solved in, as icoReactingMultiphaseInterFoam would print it (its own
#: pressure, velocity and temperature templates, `solvers` `("T", "U", "p_rgh")`).
SOLVED_REACTING = SOLVED_FLOW + ("smoothSolver:  Solving for T, Initial residual = 0.01, Final "
                                 "residual = 1e-07, No Iterations 3\n")


def _as_reacting(case: Path, switch: str, *, every: bool = False) -> None:
    """The real discInConstantFlowCyclicBCs case and log as icoReactingMultiphaseInterFoam's,
    a solver in the prescribed-flow table whose printed phase fraction the generated table does
    not know (`solvers.phase_fraction_printed`), its first step solving the flow and every later
    step as printed (frozen), or (`every`) every step solving it, `frozenFlow` written
    `switch`."""
    app = "icoReactingMultiphaseInterFoam"
    control = case / "system" / "controlDict"
    control.write_text(control.read_text().replace("interIsoFoam;", f"{app};"))
    path = case / "system" / "fvSolution"
    text = path.read_text()
    assert "    frozenFlow      yes;\n" in text
    path.write_text(text.replace("    frozenFlow      yes;\n", f"    frozenFlow      {switch};\n"))
    old = case / "log.interIsoFoam.gz"
    with gzip.open(old, "rt") as fh:
        log = fh.read().replace("interIsoFoam", app)
    phase_1 = re.compile(r"^Phase-1 volume fraction = .*\n", re.MULTILINE)
    if every:
        log = phase_1.sub(lambda m: m.group(0) + SOLVED_REACTING, log)
    else:
        m = phase_1.search(log)
        log = log[:m.end()] + SOLVED_REACTING + log[m.end():]
    old.unlink()
    with gzip.open(case / f"log.{app}.gz", "wt") as fh:
        fh.write(log)


#: The reading check's words for the frozen steps of icoReactingMultiphaseInterFoam's run.
REACTING_OWED = ("the phase fraction: the flow was frozen in 533 time steps (it was solved in 1 "
                 "others), so the phase fraction is those steps' whole solve, and the gate reads "
                 "no line icoReactingMultiphaseInterFoam prints of it")


@pytest.mark.parametrize("zone", ZONES)
@pytest.mark.parametrize("last", ["as-printed", "nan"])
def test_icoreacting_owes_the_phase_fraction_of_its_frozen_steps(tmp_path, monkeypatch, zone,
                                                                  last):
    """The reviews of the frozen-steps diff and of bfcff2bb, major: icoReactingMultiphaseInterFoam
    is in the prescribed-flow table but the gate reads no phase fraction line it prints
    (`solvers.phase_fraction_printed`). On a run whose log solved the flow in one step, the
    phase fraction of its 533 frozen steps is owed whole, whether `fvSolution` ends with
    `frozenFlow yes` or `no` (the switch is re-read at every outer loop, so the steps are found
    from the log): the run is never accepted, and insufficient (VER-5.17) for the named reason
    wherever a genuinely flowing run (every step solves the flow) is not a reject; never
    rejected on its phase fraction (the law asks no line the solver is not known to print, so a
    nan there raises nothing). In zone 2, zone 1, without the decision and with the envelope
    unreadable."""
    _in_zone(monkeypatch, zone)
    cases = []
    for name, switch, every in (("frozen", "yes", False), ("switched-off", "no", False),
                                ("flowing", "no", True)):
        case = _copy(tmp_path / name, ISO[1])
        if last == "nan":
            _set_last(case, "Max(alpha.water) = 1\n", "Max(alpha.water) = nan\n")
        _as_reacting(case, switch, every=every)
        cases.append(case)
    *frozen, flowing = cases
    f = verify_path(flowing, checks="next")
    assert "the phase fraction" not in (reading_missing_in(f.not_assessed) or "")
    if zone == "zone-1":
        # The genuinely flowing run accepts here, so the owed phase fraction alone holds the
        # frozen runs back.
        assert (f.verdict, f.rule) == ("accept", "VER-5.6"), (f.rule, _codes(f), f.not_assessed)
    for case in frozen:
        v = verify_path(case, checks="next")
        said = reading_missing_in(v.not_assessed) or ""
        assert v.verdict != "accept", (v.rule, _codes(v))
        assert "bounds.phase_fraction" not in _codes(v)
        assert not any(n.startswith("The flow is prescribed") for n in v.not_assessed)
        if f.verdict != "reject":
            assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, _codes(v))
            assert REACTING_OWED in said, said
        else:
            assert (v.verdict, v.rule, _codes(v)) == (f.verdict, f.rule, _codes(f))
        assert "the phase fraction" not in (reading_missing_in(_as_1_0_x(case).not_assessed)
                                            or "")


def test_icoreacting_frozen_steps_are_owed_by_the_reading_check(tmp_path):
    """The same, asked of `reading.frozen_phase_fraction` and `check_reading`: the frozen steps
    are read (533, the solved one counted) for a solver the printed table does not know, and
    their phase fraction is owed whole, with the switch written on or off at the end; a run
    whose every step solved the flow has no frozen step, and nothing of it is owed."""
    from courant.case.config import CaseConfig
    from courant.verify.reading import frozen_phase_fraction, phase_fraction_missing
    from courant.watcher.parser import LogParser

    app = "icoReactingMultiphaseInterFoam"
    for name, switch, every in (("yes", "yes", False), ("no", "no", False),
                                ("flowing", "no", True)):
        case = _copy(tmp_path / name, ISO[1])
        _as_reacting(case, switch, every=every)
        with gzip.open(case / f"log.{app}.gz", "rt") as fh:
            log = fh.read()
        frozen = frozen_phase_fraction(app, pair=V2406, log_text=log)
        cfg = CaseConfig.from_foam(str(case))
        events = LogParser(run_id="t").parse_text(log)
        missing = check_reading(solver=app, events=events, config=cfg, log_text=log,
                                exit_code=0, pair=V2406, checks="next",
                                case_dir=str(case)).missing
        if not every:
            assert (frozen.steps, frozen.solved, frozen.frozen) == (533, 1, True)
            assert phase_fraction_missing(app, log, pair=V2406, advected=frozen) == [
                REACTING_OWED]
            assert REACTING_OWED in missing, missing
        else:
            assert frozen is None
            assert not any(m.startswith("the phase fraction") for m in missing), missing


def test_the_law_says_only_what_it_read():
    """The review of 70e0cadd, minor 2: the law's passing detail says every number it read is
    finite, and names each line not read whole and in how many steps; it claims nothing of a
    number it did not read."""
    from courant.verification.checks import OK, phase_fraction_bounds
    from courant.verify.reading import ISO_BOUNDING, PHASE_1, phase_fraction

    log = _log(ISO[1], "interIsoFoam")
    whole = phase_fraction_bounds(phase_fraction(log), printed=(ISO_BOUNDING, PHASE_1))
    assert whole.severity is OK and whole.detail == (
        f"every number read on the `{ISO_BOUNDING}` and `{PHASE_1}` lines is finite")
    at = _last_step(log)
    cut = log[:at] + re.sub(r"Max\(alpha.water\) = \S+", "Max(alpha.water) = abc", log[at:],
                            count=1)
    part = phase_fraction_bounds(phase_fraction(cut), printed=(ISO_BOUNDING, PHASE_1))
    assert part.severity is OK and part.detail == (
        f"every number read on the `{ISO_BOUNDING}` and `{PHASE_1}` lines is finite; not read "
        f"whole: the `{PHASE_1}` line in 1 of 534 time steps"), part.detail


def test_the_phase_fraction_law_and_advisory_are_registered():
    """`kinds.py` D1: the law holds by definition (a non-finite printed number) and nothing else;
    the tolerance chosen from four runs is a rule of practice whose domain names no measurement,
    graded MINOR at most, so it never rejects or caps. Each has an action sentence; the old
    1e-2 law is gone."""
    from courant.verify import codes, kinds

    law = kinds.BY_ID["bounds.phase_fraction"]
    advisory = kinds.BY_ID["bounds.phase_fraction_overshoot"]
    assert law.kind == kinds.LAW
    assert "NaN or infinite" in law.states and "1e-2" not in law.states + law.conditions
    for words in ("strict reader", "domain fraction", "bounding line", "never a reject"):
        assert words in law.conditions, words
    assert advisory.kind == kinds.PRACTICE
    assert advisory.domain is None and advisory.measured_in == () and advisory.note
    assert "RM-40" in advisory.note and "never rejects" in advisory.note
    for code in ("bounds.phase_fraction", "bounds.phase_fraction_overshoot"):
        assert codes._ACTIONS[code]
    assert "nan or inf" in codes._ACTIONS["bounds.phase_fraction"]


def test_the_printed_phase_fraction_table_is_the_generated_files():
    """The review of 3498dc0f, minor 3: what each frozen-flow solver prints of its phase
    fraction (`solvers.V2406_PHASE_FRACTION_PRINTED`, which `solvers.phase_fraction_printed`
    answers for v2406 and the reading looks up per call, with the run's pair; the review of
    bfcff2bb, minor) is the scan's `phase_fraction` section (`scripts/v2406_solvers.py`, from v2406's sources)."""
    from courant.case import solvers
    from courant.verify import reading

    facts = SCAN["phase_fraction"]
    assert solvers.V2406_PHASE_FRACTION_PRINTED == {
        name: tuple((line, at) for line, at in lines) for name, lines in facts["solvers"].items()}
    assert solvers.phase_fraction_printed(pair=V2406) is solvers.V2406_PHASE_FRACTION_PRINTED
    assert not hasattr(reading, "PHASE_FRACTION_PRINTED")      # no copy fixed at import
    assert set(facts["solvers"]) <= set(SCAN["frozen_flow"]["solvers"])
    assert "icoReactingMultiphaseInterFoam" not in facts["solvers"]
    assert reading.printed_phase_fraction("interIsoFoam", pair=V2406) == (
        reading.ISO_BOUNDING, reading.PHASE_1)
    assert reading.printed_phase_fraction("interFoam", pair=V2406) == (reading.PHASE_1,)
    assert reading.printed_phase_fraction("icoReactingMultiphaseInterFoam", pair=V2406) == ()


def test_the_law_reads_only_the_lines_the_solver_prints():
    """The law asks the lines the table says the solver prints: a non-finite number on a line
    the solver does not print is not the law's (interFoam prints no isoAdvection line)."""
    from courant.verification.checks import MAJOR, OK, phase_fraction_bounds
    from courant.verify.reading import ISO_BOUNDING, PHASE_1, phase_fraction

    log = _log(ISO[1], "interIsoFoam").replace("max(alpha) = 1 + 0\n", "max(alpha) = 1 + nan\n",
                                               1)
    read = phase_fraction(log)
    assert read.not_finite[ISO_BOUNDING] is not None and read.not_finite[PHASE_1] is None
    assert phase_fraction_bounds(read, printed=(ISO_BOUNDING, PHASE_1)).severity is MAJOR
    assert phase_fraction_bounds(read, printed=(PHASE_1,)).severity is OK
    assert phase_fraction_bounds(phase_fraction(""), printed=(PHASE_1,)) is None


#: A Phase-1 line in a step's text.
PHASE_1_LINE = re.compile(r"^Phase-1 volume fraction = .*\n", re.MULTILINE)


#: The residual line a linear solver prints as interFoam's implicit predictor solve returns
#: (VoF/alphaEqn.H, `alpha1Eqn.solve()` under `if (MULESCorr)`), and MULES's correction line,
#: each as the real damBreak run prints it (tests/fixtures/real_openfoam/
#: interFoam_damBreak_healthy.log: the residual line before the predictor's Phase-1 line, the
#: MULES line before the table's, VoF/alphaEqn.H:263).
ALPHA_RESIDUAL = ("smoothSolver:  Solving for alpha.water, Initial residual = 0.000290383, "
                  "Final residual = 2.11982e-12, No Iterations 2\n")
MULES_LINE = "MULES: Correcting alpha.water\n"


def _as_interfoam(case: Path, edits=None, *, subcycles: int = 1) -> None:
    """The real discInConstantFlowCyclicBCs case and log as interFoam's under `MULESCorr` with
    `nAlphaSubCycles` `subcycles` (VoF/alphaEqnSubCycle.H includes VoF/alphaEqn.H once per
    subcycle): the solver named interFoam, isoAdvection's lines removed, and each Phase-1 line
    printed, per subcycle, as the real damBreak run prints a pass: the predictor's residual
    line (`ALPHA_RESIDUAL`), the predictor's Phase-1 line, MULES's line (`MULES_LINE`) and the
    table's Phase-1 line, each Phase-1 line as the run printed it. `edits`: {index of a
    Phase-1 line in the last step, in printed order (predictor 1, table 1, predictor 2, ...):
    (`Min` or `Max`, the value written)}."""
    app = "interFoam"
    control = case / "system" / "controlDict"
    control.write_text(control.read_text().replace("interIsoFoam;", f"{app};"))
    old = case / "log.interIsoFoam.gz"
    with gzip.open(old, "rt") as fh:
        log = fh.read().replace("interIsoFoam", app)
    old.unlink()
    log = re.sub(r"^isoAdvection: After conservative bounding: .*\n", "", log, flags=re.MULTILINE)
    log = PHASE_1_LINE.sub(lambda m: (ALPHA_RESIDUAL + m.group(0) + MULES_LINE + m.group(0))
                           * subcycles, log)
    at = _last_step(log)
    tail = log[at:]
    lines = list(PHASE_1_LINE.finditer(tail))
    assert len(lines) == 2 * subcycles
    for index, (number, value) in sorted((edits or {}).items(), reverse=True):
        m = lines[index]
        line = re.sub(rf"{number}\(alpha\.water\) = \S+", f"{number}(alpha.water) = {value}",
                      m.group(0))
        tail = tail[:m.start()] + line + tail[m.end():]
    with gzip.open(case / f"log.{app}.gz", "wt") as fh:
        fh.write(log[:at] + tail)


def _with_min(line: str, value: str) -> str:
    return re.sub(r"Min\(alpha\.water\) = \S+", f"Min(alpha.water) = {value}", line)


def test_the_predictor_line_is_told_from_the_log():
    """The review of e6922cfb, major: which Phase-1 lines are read is decided from the log
    alone, whatever the solver: every one of every step, but a line whose nearest earlier
    non-blank line in its step is a linear solver's residual of the field it names (not a
    `MULES:` line), the implicit predictor's print (VoF/alphaEqn.H under `if (MULESCorr)`,
    right after `alpha1Eqn.solve()`). On the real damBreak run (two Phase-1 lines a step, the
    first after `smoothSolver:  Solving for alpha.water`, the second after `MULES: Correcting
    alpha.water`): one line a step is read, the table's; a predictor line at -0.25 holds
    nothing, the table's at -0.25 is read. A copy of a line with no residual before it is
    read; so is one after a residual of another field, a `MULES:` line or any other line, and a
    blank line between the residual and the line does not hide the predictor. A nan on any
    line read is kept as not finite; on the predictor's, not."""
    from courant.verify import reading

    assert not hasattr(reading, "LAST_IN_STEP")
    dam_break = (ROOT / "tests" / "fixtures" / "real_openfoam"
                 / "interFoam_damBreak_healthy.log").read_text()
    steps = dam_break.count("\nTime = ")
    assert dam_break.count("\nPhase-1 volume fraction = ") == 2 * steps > 0
    one = reading.phase_fraction(dam_break)
    assert (one.steps, one.lacking[reading.PHASE_1]) == (steps, 0)
    assert reading.frozen_phase_fraction("interFoam", pair=V2406, log_text=dam_break) is None
    worst = one.worst_of[reading.PHASE_1].excursion
    assert 0 < worst < 1e-3
    after_residual = re.compile(r"(Solving for alpha\.water, .*\n)(Phase-1 volume fraction = .*)")
    after_mules = re.compile(r"(MULES: Correcting alpha\.water\n)(Phase-1 volume fraction = .*)")

    def edit(pattern, value):
        return pattern.sub(lambda m: m.group(1) + _with_min(m.group(2), value), dam_break, 1)

    assert reading.phase_fraction(
        edit(after_residual, "-0.25")).worst_of[reading.PHASE_1].excursion == worst
    assert reading.phase_fraction(
        edit(after_mules, "-0.25")).worst_of[reading.PHASE_1].excursion == 0.25
    assert reading.phase_fraction(edit(after_residual, "nan")).not_finite[reading.PHASE_1] is None
    assert reading.phase_fraction(
        edit(after_mules, "nan")).not_finite[reading.PHASE_1] is not None
    # The rule on a log of one Phase-1 line a step (RM-40's), its line printed twice with the
    # first at -3e-10: read, whatever comes before it but the predictor's residual.
    log = _log(ISO[1], "interIsoFoam")

    def twice(before: str) -> str:
        return PHASE_1_LINE.sub(lambda m: before + _with_min(m.group(0), "-3e-10")
                                + MULES_LINE + m.group(0), log)

    def first(text: str) -> float:
        return reading.phase_fraction(text).worst_of[reading.PHASE_1].excursion

    assert first(twice("")) == 3e-10
    assert first(twice(ALPHA_RESIDUAL)) == 0.0
    assert first(twice(ALPHA_RESIDUAL + "\n  \n")) == 0.0
    assert first(twice(ALPHA_RESIDUAL.replace("alpha.water", "alpha.air"))) == 3e-10
    assert first(twice(ALPHA_RESIDUAL.replace("smoothSolver", "MULES"))) == 3e-10
    assert first(twice(MULES_LINE)) == 3e-10
    assert first(twice(ALPHA_RESIDUAL + "PIMPLE: iteration 1\n")) == 3e-10
    # Each line read is read whole: no step lacks the line where the predictor's is skipped.
    read = reading.phase_fraction(twice(ALPHA_RESIDUAL))
    assert (read.steps, read.lacking[reading.PHASE_1]) == (534, 0)


@pytest.mark.parametrize(("edits", "verdict", "rule"), [
    ({}, "accept", "VER-5.6"),
    ({0: ("Min", "-3e-10")}, "accept", "VER-5.6"),
    ({1: ("Min", "-3e-10")}, "insufficient", "VER-5.17"),
    ({0: ("Min", "nan")}, "accept", "VER-5.6"),
    ({1: ("Min", "nan")}, "reject", "VER-5.3"),
], ids=["as-printed", "predictor-out", "final-out", "predictor-nan", "final-nan"])
def test_an_interfoam_predictor_line_is_not_judged(tmp_path, edits, verdict, rule):
    """The reviews of bfcff2bb (major 2) and e6922cfb, end to end: the real case and log as
    interFoam's under MULESCorr with its flow prescribed, each step printing the predictor's
    residual, its Phase-1 line, MULES's line and the table's Phase-1 line (263). The predictor's
    line (told from the log: the residual of alpha.water before it) printing Min = -3e-10, or
    nan, with the table's line in bounds holds nothing back: the run accepts as it does as
    printed; the table's line printing Min = -3e-10 is insufficient (VER-5.17) for the named
    reason, and nan there rejects by law (VER-5.3). Under the default the phase fraction is
    judged by nothing."""
    case = _copy(tmp_path, ISO[1])
    _as_interfoam(case, edits)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == (verdict, rule), (v.rule, _codes(v), v.not_assessed)
    said = reading_missing_in(v.not_assessed) or ""
    out = edits.get(1) == ("Min", "-3e-10")
    assert ("the phase fraction" in said) == out, said
    if out:
        assert OUT in said and "Min -3e-10 at time 20" in said, said
    assert ("bounds.phase_fraction" in _codes(v)) == (edits.get(1) == ("Min", "nan"))
    assert "bounds.phase_fraction" not in _as_1_0_x(case).to_json()


@pytest.mark.parametrize(("edits", "verdict", "rule"), [
    ({}, "accept", "VER-5.6"),
    ({1: ("Max", "1.5")}, "insufficient", "VER-5.17"),
    ({3: ("Max", "1.5")}, "insufficient", "VER-5.17"),
    ({0: ("Min", "-3e-10"), 2: ("Min", "-3e-10"), 4: ("Min", "-3e-10")}, "accept", "VER-5.6"),
    ({0: ("Max", "nan")}, "accept", "VER-5.6"),
    ({1: ("Max", "nan")}, "reject", "VER-5.3"),
    ({3: ("Max", "nan")}, "reject", "VER-5.3"),
    ({5: ("Max", "nan")}, "reject", "VER-5.3"),
], ids=["as-printed", "first-subcycle-1.5", "second-subcycle-1.5", "predictors-out",
        "predictor-nan", "first-subcycle-nan", "second-subcycle-nan", "last-subcycle-nan"])
def test_every_subcycle_s_phase_1_line_is_read(tmp_path, edits, verdict, rule):
    """The review of e6922cfb, major: with `nAlphaSubCycles` 3 (as the damBreakWithObstacle
    tutorial writes it) VoF/alphaEqnSubCycle.H includes VoF/alphaEqn.H three times a step, so
    the table's Phase-1 line (263) is printed three times, each after its subcycle's predictor
    line. Every one is read: a Max of 1.5 on the first subcycle's line, with the last in
    bounds, is insufficient (VER-5.17) for the named reason, as on the second's; nan on any of
    the three rejects by law (VER-5.3). The predictor lines (each after its residual of
    alpha.water) at -3e-10, or nan on the first, hold nothing back."""
    case = _copy(tmp_path, ISO[1])
    _as_interfoam(case, edits, subcycles=3)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == (verdict, rule), (v.rule, _codes(v), v.not_assessed)
    said = reading_missing_in(v.not_assessed) or ""
    if rule == "VER-5.17":
        assert OUT in said and "Max 1.5 at time 20" in said and UNMEASURED in said, said
    else:
        assert "the phase fraction" not in said, said
    if rule == "VER-5.3":
        r = [r for r in v.reasons if r.code == "bounds.phase_fraction"]
        assert r and "Max nan at time 20" in r[0].summary and "not finite" in r[0].summary, r
    else:
        assert "bounds.phase_fraction" not in _codes(v)
    assert "bounds.phase_fraction" not in _as_1_0_x(case).to_json()


def test_the_phase_fraction_tables_are_looked_up_by_the_runs_pair(monkeypatch):
    """The review of bfcff2bb, minor: the printed-phase-fraction table is looked up per call
    with the run's pair (`solvers.phase_fraction_printed(pair=)`). A pair with no table (under
    `solvers.by_pair`) knows no line: nothing is the law's (no reject), and the phase fraction is
    owed whole (insufficient); its prescribed-flow table is none, so no step is found frozen.
    A table that knows the prescribed flow but not the printed lines lowers to insufficient too,
    and a nan on a line it does not name rejects nothing."""
    from courant import forks
    from courant.case import solvers
    from courant.verification.checks import phase_fraction_bounds
    from courant.verify import reading

    log = _log(ISO[1], "interIsoFoam").replace("Max(alpha.water) = 1\n",
                                               "Max(alpha.water) = nan\n", 1)
    unknown = forks.Pair("esi", "v9999")
    with forks.by_pair(True):
        assert reading.printed_phase_fraction("interIsoFoam", pair=unknown) == ()
        assert reading.printed_phase_fraction("interIsoFoam", pair=V2406) == (
            reading.ISO_BOUNDING, reading.PHASE_1)
        read = reading.phase_fraction(log)
        assert phase_fraction_bounds(read, printed=reading.printed_phase_fraction(
            "interIsoFoam", pair=unknown)) is None
        owed = reading.phase_fraction_missing("interIsoFoam", log, pair=unknown)
        assert len(owed) == 1 and "the gate reads no line interIsoFoam prints" in owed[0]
        assert reading.frozen_phase_fraction("interIsoFoam", pair=unknown, log_text=log) is None
    monkeypatch.setattr(solvers, "phase_fraction_printed", lambda *, pair: None)
    assert reading.printed_phase_fraction("interIsoFoam", pair=V2406) == ()
    read = reading.phase_fraction(log)
    assert phase_fraction_bounds(read, printed=reading.printed_phase_fraction(
        "interIsoFoam", pair=V2406)) is None
    owed = reading.phase_fraction_missing("interIsoFoam", log, pair=V2406)
    assert len(owed) == 1 and "the gate reads no line interIsoFoam prints" in owed[0]


def test_what_each_frozen_flow_solver_prints_of_its_phase_fraction_is_owed(tmp_path):
    """The lines owed are the solver's own: interIsoFoam prints both (alphaEqn.H:37, and
    isoAdvectionTemplates.C:457 through `advector.advect`), interFoam the Phase-1 line alone
    (VoF/alphaEqn.H:263); a solver in the prescribed-flow table whose printed phase fraction the
    gate does not know (icoReactingMultiphaseInterFoam) owes it all the same, so its reading is
    never complete. Asked of the real case and log with the isoAdvection lines removed."""
    from courant.case.config import CaseConfig
    from courant.watcher.parser import LogParser

    case = _copy(tmp_path, ISO[1])
    log = re.sub(r"^isoAdvection: After conservative bounding: .*\n", "",
                 _log(ISO[1], "interIsoFoam"), flags=re.MULTILINE)
    cfg = CaseConfig.from_foam(str(case))
    events = LogParser(run_id="t").parse_text(log)

    def missing(solver):
        return check_reading(solver=solver, events=events, config=cfg, log_text=log,
                             exit_code=0, pair=V2406, checks="next", case_dir=str(case)).missing

    iso = missing("interIsoFoam")
    assert len(iso) == 1 and iso[0].startswith("the phase fraction") and "isoAdvection" in iso[0]
    assert not any(m.startswith("the phase fraction") for m in missing("interFoam"))
    other = missing("icoReactingMultiphaseInterFoam")
    assert any(m.startswith("the phase fraction") and "icoReactingMultiphaseInterFoam" in m
               for m in other), other


@pytest.mark.parametrize("slug", [ISO[0], ISO[3]])
def test_a_prescribed_flow_sets_the_viscosity_aside(tmp_path, slug):
    """Review, major 3: the tutorials' own `nu 0` does not hold a frozen-flow run back, because
    no equation the run solves uses it (interIsoFoam.C:168 skips `UEqn.H`, `pEqn.H` and the
    turbulence correction): `physics.nu` is set aside by its own condition, the mechanism
    VER-13a's steady Courant number uses (`applicability._OWN_CONDITIONS`), with the switch and
    the line as its reason, and caps nothing. Written off, the flow is owed and `physics.nu` is
    asked as before (outside the envelope: an advisory)."""
    case = _copy(tmp_path, slug)
    v = verify_path(case, checks="next")
    nu = [i for i in v.coverage.abstained if i.code == "physics.nu"]
    assert nu and "frozenFlow" in nu[0].reason and "interIsoFoam.C:168" in nu[0].reason, nu
    assert not any(i.code == "physics.nu" for i in v.coverage.caps or ())
    path = case / "system" / "fvSolution"
    path.write_text(path.read_text().replace("    frozenFlow      yes;\n",
                                             "    frozenFlow      no;\n"))
    v = verify_path(case, checks="next")
    nu = [i for i in v.coverage.abstained if i.code == "physics.nu"]
    assert nu and "frozenFlow" not in nu[0].reason, nu
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.5")


@pytest.mark.parametrize("slug", [ISO[0], ISO[3]])
def test_without_the_decision_the_viscosity_is_held_by_its_own_condition(
        tmp_path, slug, without_applicability):
    """The same set-aside without the applicability decision (`policy.held_by_own_condition`,
    the default path's one place): the finding is reported as held, with its reason, and does
    not reject; discInConstantFlow accepts on its phase fraction, and notchedDisc, whose printed
    Phase-1 Min is outside [0, 1], is insufficient for that (requirement (2), without the
    decision as with it)."""
    v = verify_path(_copy(tmp_path, slug), checks="next")
    assert (v.verdict, v.rule) == NEXT[slug][:2], (v.rule, _codes(v), v.not_assessed)
    held = [n for n in v.not_assessed if "physics.nu" in n and "frozenFlow" in n]
    assert held, v.not_assessed


# ------------------------------------------------------------------ cavitatingFoam (acceptance 3)

#: RM-40's record of the throttle's reading under next (its `coverage.reading.missing`).
THROTTLE_MISSING = ("the Courant number: the run adjusts its time step on it (adjustTimeStep "
                    "yes) and none was read")


def test_cavitatingfoam_courant_line_is_read_by_the_parser():
    """The throttle's own Courant lines, as v2406's cavitatingFoam/CourantNo.H:59-62 prints them:
    behind `phi_courant` each is read as a step's Courant number (mean, max; the acoustic number
    is not the step's); without it none is read, as before. The line opens a step (before
    `deltaT =` and `Time =`), so the parser gives it to the step it closes, as it gives every
    solver's Courant line: every step but the last carries one, and the one printed before the
    time loop is overwritten by the first in it."""
    from courant.events import EventKind
    from courant.watcher.parser import LogParser

    log = _log(THROTTLE, "cavitatingFoam")
    lines = re.findall(r"^phi Courant Number mean: (\S+) max: (\S+) acoustic max: \S+$", log,
                       re.MULTILINE)
    assert len(lines) == log.count("\nTime = ") + 1 == 4001
    steps = [e for e in LogParser(run_id="t", phi_courant=True).parse_text(log)
             if e.kind is EventKind.RESIDUAL]
    assert len(steps) == 4001
    assert [e.payload.courant_max for e in steps[:-1]] == [float(m) for _, m in lines[1:]]
    assert [e.payload.courant_mean for e in steps[:-1]] == [float(m) for m, _ in lines[1:]]
    assert steps[-1].payload.courant_max is None
    plain = [e for e in LogParser(run_id="t").parse_text(log) if e.kind is EventKind.RESIDUAL]
    assert len(plain) == len(steps) and all(e.payload.courant_max is None for e in plain)


@pytest.mark.parametrize("mode", ["default", "next"])
@pytest.mark.usefixtures("checks_as_080")
def test_cavitating_throttle(tmp_path, mode):
    """The real throttle (adjustTimeStep yes, maxCo 0.5): the item RM-40 recorded, and only it,
    stands without the switch; with it the Courant number is read and the reading is complete.
    Never an accept: k is bounded thousands of times (`bounds.turbulence`), which rejects under
    the default and holds the run back under next (a rule of practice not measured on its kind)."""
    from courant.case.config import CaseConfig
    from courant.watcher.parser import LogParser

    case = _copy(tmp_path, THROTTLE)
    cfg = CaseConfig.from_foam(str(case))
    assert cfg.adjust_timestep is True and cfg.max_co == 0.5
    log = _log(THROTTLE, "cavitatingFoam")
    events = LogParser(run_id="t", phi_courant=mode == "next").parse_text(log)
    got = check_reading(solver="cavitatingFoam", events=events, config=cfg, log_text=log,
                        exit_code=0, pair=V2406, checks=mode, case_dir=str(case))
    assert got.missing == (() if mode == "next" else (THROTTLE_MISSING,)), got.missing
    v = verify_path(case, checks=mode)
    assert (v.verdict, v.rule, _codes(v)) == (NEXT if mode == "next" else DEFAULT)[THROTTLE]


# ------------------------------------------------------------------ P-REGION-FIELDS (acceptance 2)


def _regions_listed(case: Path) -> list[str]:
    """The regions `constant/regionProperties` lists, `regions ( fluid (air) solid (a b) );`."""
    text = re.sub(r"//.*", "", (case / "constant" / "regionProperties").read_text())
    body = re.search(r"regions\s*\((.*)\)\s*;", text, re.DOTALL).group(1)
    return [r for _, names in re.findall(r"(\w+)\s*\(([^()]*)\)", body) for r in names.split()]


def _gunzip_regions(case: Path, time: str) -> None:
    """Each region file at `time` written plain, as a run writes it without compression."""
    for path in (case / time).glob("*/*.gz"):
        path.with_suffix("").write_bytes(gzip.decompress(path.read_bytes()))
        path.unlink()


@pytest.mark.parametrize("gz", [True, False], ids=["gzipped", "plain"])
@pytest.mark.parametrize("slug", REGION)
def test_multiregion_fields_read(tmp_path, slug, gz):
    """Behind the switch every file of each region at the time read is read, per region (never
    merged with another region's), read-only, so item (e) names none and each region's fields
    are judged; the solid-only jouleHeatingSolid is read too, and owes no pressure (RM-40's record
    of it named "the pressure: no residual of p_rgh"). Without it nothing changes: nothing read,
    every file named by item (e). The same with the region files written plain."""
    case = _copy(tmp_path, slug)
    if not gz:
        _gunzip_regions(case, read_fields(str(case), region_fields=True).source_time)
    before = _tree(case)
    data = read_fields(str(case), region_fields=True)
    assert _tree(case) == before                                    # TST-4: read-only
    regions = _regions_listed(case)
    assert data.regions_unread == () and not data.internal
    assert sorted(data.regions) == sorted(regions)
    assert data.regions_read == region_files(str(case), data.source_time)
    for region in regions:
        assert "T" in data.regions[region], (region, sorted(data.regions[region]))
    v = verify_path(case, checks="next")
    assert v.verdict == "accept" and v.coverage.reading.complete, (v.rule, v.not_assessed)
    read = {f.path for f in v.run.inputs}
    assert set(data.regions_read) <= read, sorted(set(data.regions_read) - read)
    assert not any(m.startswith(ITEM_E) for m in v.coverage.reading.missing)
    assert not any(m.startswith("the pressure") for m in v.coverage.reading.missing)
    plain = read_fields(str(case))
    assert plain.regions == {} and plain.regions_unread == data.regions_read
    v = verify_path(case)
    assert reading_missing_in(v.not_assessed).startswith(ITEM_E)


def test_a_region_file_that_does_not_parse_stays_named(tmp_path):
    """A region is read whole only when every file in it parsed: the real jouleHeatingSolid with
    its `20000/solid/T` cut mid-write stays named by item (e), so the run is not accepted on a
    part."""
    case = _copy(tmp_path, JOULE)
    (case / "20000" / "solid" / "T.gz").unlink()
    (case / "20000" / "solid" / "T").write_text(
        "FoamFile { class volScalarField; }\ninternalField nonuniform List<scalar> 6 ( 1 2")
    data = read_fields(str(case), region_fields=True)
    assert data.regions_unread == ("20000/solid/T",)
    assert "T" not in data.regions["solid"] and "jouleHeatingSource:V" in data.regions["solid"]
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, v.not_assessed)
    assert "20000/solid/T" in reading_missing_in(v.not_assessed)


def test_the_ranks_of_a_decomposed_region_case_are_not_read_yet(tmp_path):
    """A decomposed multi-region run is read as before (every rank-0 region file named): only the
    serial or reconstructed layout is read per region (asks more, never less)."""
    case = _copy(tmp_path, JOULE)
    rank = case / "processor0"
    rank.mkdir()
    shutil.move(str(case / "20000"), str(rank / "20000"))
    data = read_fields(str(case), region_fields=True)
    assert data.regions == {}
    assert data.regions_unread == tuple(f"processor0/20000/solid/{n}.gz" for n in sorted(
        ("T", "jouleHeatingSource:V", "jouleHeatingSource:sigma", "p")))


def test_a_region_file_is_read_by_the_one_field_reader(tmp_path, monkeypatch):
    """One fact, one implementation (review of bc4d3861, major 3): a region's file is read by
    `_fluid_reader._internal`, the reader of the time directory's own fields, so a later guard
    there reaches the regions' files too."""
    from courant.verification import _fluid_reader

    seen: list[str] = []
    real = _fluid_reader._internal

    def spy(path, *args, **kw):
        seen.append(path)
        return real(path, *args, **kw)

    monkeypatch.setattr(_fluid_reader, "_internal", spy)
    case = _copy(tmp_path, JOULE)
    data = read_fields(str(case), region_fields=True)
    names = ("T", "jouleHeatingSource:V", "jouleHeatingSource:sigma", "p")
    assert sorted(data.regions["solid"]) == sorted(names)
    assert {os.path.join(str(case), "20000", "solid", n + ".gz") for n in names} <= set(seen)


def _gz_edit(path: Path, old: str, new: str) -> None:
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    assert old in text
    with gzip.open(path, "wt") as fh:
        fh.write(text.replace(old, new, 1))


def _first_value(path: Path) -> str:
    """The first internal value of a gzipped `nonuniform List<scalar>` field."""
    with gzip.open(path, "rt") as fh:
        text = fh.read()
    return re.search(r"internalField\s+nonuniform\s+List<scalar>\s*\d+\s*\(\s*(\S+)", text).group(1)


@pytest.mark.parametrize("bad", ["nan", "-40"], ids=["non-finite", "negative"])
@pytest.mark.parametrize("slug", REGION)
def test_a_region_read_can_reject_and_never_turns_a_wrong_run_into_an_accept(tmp_path, slug,
                                                                             bad):
    """No false accept: reading more only adds evidence. One cell of a solid region's T in each
    real case written as nan, or as -40 K: under next the plausibility check reads it in its
    region and the run is rejected, naming the region; under the default it is never accepted."""
    case = _copy(tmp_path, slug)
    data = read_fields(str(case), region_fields=True)
    region = "solid"
    path = case / data.source_time / region / "T.gz"
    first = _first_value(path)
    _gz_edit(path, f"(\n{first}\n", f"(\n{bad}\n")
    v = verify_path(case, checks="next")
    assert v.verdict == "reject", (v.rule, _codes(v))
    plaus = [r for r in v.reasons if r.code == "bounds.plausibility"]
    assert plaus and region in plaus[0].summary, [(r.code, r.summary) for r in v.reasons]
    assert verify_path(case).verdict != "accept"


# ------------------------------------------------------------------ the CHT plate (not RM-40's)


def _cht(tmp_path: Path) -> Path:
    case = tmp_path / "cht"
    shutil.copytree(CHT, case)
    return case


def test_the_real_cht_plate_is_read_whole_and_accepted_under_next(tmp_path):
    """The committed CHT plate (a real v2406 chtMultiRegionSimpleFoam run, converged), its fields
    under `3000/air/` and `3000/plate/`: under next every region file is read (the manifest notes
    each), item (e) names none, the plausibility check judges the regions' T, and the run is
    accepted. The default keeps today's verdict: insufficient, naming the files no check read
    (`tests/unit/test_region_fields.py`)."""
    case = _cht(tmp_path)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("accept", "VER-5.6"), (v.rule, v.not_assessed)
    read = {f.path for f in v.run.inputs}
    assert {"3000/plate/T.gz", "3000/plate/p.gz", "3000/air/p.gz", "3000/air/rho.gz",
            "3000/air/p_rgh.gz"} <= read, sorted(read)
    said = " ".join(v.not_assessed)
    assert "read by no check" not in said and "not a region's" not in said, said
    assert "no time directory with fields was found" not in said, said
    v = verify_path(case)
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17")


@pytest.mark.parametrize("bad", ["nan", "-40"], ids=["non-finite", "negative"])
def test_a_plate_region_read_can_reject(tmp_path, bad):
    """One cell of the plate's T written as nan, or as -40 K: under next the plausibility check
    reads it in the region and the run is rejected (VER-5.3), naming the region; under the default
    it stays insufficient (the region is unread, as today), never accepted."""
    case = _cht(tmp_path)
    _gz_edit(case / "3000" / "plate" / "T.gz", "349.9956701", bad)
    v = verify_path(case, checks="next")
    assert v.verdict == "reject", (v.rule, _codes(v))
    plaus = [r for r in v.reasons if r.code == "bounds.plausibility"]
    assert plaus and "plate" in plaus[0].summary, [(r.code, r.summary) for r in v.reasons]
    assert verify_path(case).verdict == "insufficient"


def test_a_region_left_unread_under_next_is_said_without_claiming_none_is_read(tmp_path):
    """The plate's p written as a point field of no internal values: under next the regions are
    read but for that file, which "not checked" and item (e) both name; the sentence does not say
    that the field checks read no region."""
    case = _cht(tmp_path)
    (case / "3000" / "plate" / "p.gz").unlink()
    (case / "3000" / "plate" / "p").write_text("not a field\n")
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, v.not_assessed)
    said = " ".join(v.not_assessed)
    assert "3000/plate/p" in said and "not a region's" not in said, said


def test_a_named_region_with_no_directory_at_the_time_is_not_read_whole(tmp_path):
    """Review of bc4d3861, major 4: `constant/regionProperties` names the plate; its directory at
    the judged time is gone. Air reads whole, and the solid's temperature was never seen: under
    next the plate is named by item (e), so the run is insufficient (VER-5.17), never accepted."""
    case = _cht(tmp_path)
    shutil.rmtree(case / "3000" / "plate")
    data = read_fields(str(case), region_fields=True)
    assert data.regions_unread == ("3000/plate/ (not written)",)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, v.not_assessed)
    assert "3000/plate/ (not written)" in reading_missing_in(v.not_assessed), v.not_assessed


def test_a_region_without_the_temperature_it_started_with_is_not_read_whole(tmp_path):
    """Review of bc4d3861, major 4: the plate's `T` at the judged time is gone, its `p` left. A
    field the plausibility check bounds, which the region started with (`0/plate/T`), and which
    the judged time lacks is named: the run is insufficient, never accepted on the solid's
    pressure alone."""
    case = _cht(tmp_path)
    (case / "3000" / "plate" / "T.gz").unlink()
    data = read_fields(str(case), region_fields=True)
    assert data.regions_unread == ("3000/plate/T (not written)",)
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, v.not_assessed)
    assert "3000/plate/T (not written)" in reading_missing_in(v.not_assessed), v.not_assessed


def test_region_files_that_no_deciding_check_judged_stay_named(tmp_path):
    """Review of bc4d3861, major 5: item (e) clears a region file only when a check that decided
    judged it. The plate's regions written without T (from 0/ on, so none is owed): every region
    file parses, and the plausibility check, which bounds only k, epsilon, omega and T, skips. The
    files stay named by item (e) and by "not checked", so the run is insufficient (VER-5.17)."""
    case = _cht(tmp_path)
    for t in ("0", "3000"):
        for region in ("air", "plate"):
            for name in ("T", "T.gz"):
                p = case / t / region / name
                if p.exists():
                    p.unlink()
    data = read_fields(str(case), region_fields=True)
    assert data.regions_unread == () and data.regions_read
    v = verify_path(case, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.17"), (v.rule, v.not_assessed)
    said = reading_missing_in(v.not_assessed) or ""
    assert "3000/plate/p.gz" in said and "3000/air/U.gz" in said, v.not_assessed
