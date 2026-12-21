"""T-REL-REVIEW, the policy squad (TRD VER-5.10 and VER-5.1 as amended 3 Dec 2026).

- policy-1: on a pair outside the measured set (tier 2 or 3) the rules of practice do not decide,
  whether the run is given as a case directory, as a log alone, or as a log with a case sidecar
  (`--case-json`, the MCP `case_json`): the same run gets the same verdict however it is passed
  in. A crash, a blow-up, a non-finite residual and a nonconformance still reject. A tier 1 verdict
  does not change, and `--checks 0.8.0` (where the decision is off) neither.
- policy-3: `--checks 0.8.0` gives 0.8.0's default byte for byte on a log whose banner names a fork
  Courant does not read: the tier 3 refusal (VER-5.1) is not asked under it.
- policy-4: the reason of that refusal says what was done (the log was not read), not that a share
  of it was computed.
- policy-5: the tier 2 next action says no law that was checked is broken, not that no law is.

The runs are the committed fork fixtures (`tests/fixtures/forks/`, T-FORK-FIX), the committed
certification corpus and the committed real logs, a banner edited where a test says so. The tier 2
ESI pair is the newest ESI pair in `forks.TIER_2` (v2306 since 1.1.0, which moved v2412 to tier 1);
no fork fixture was run on it, so the v2412 fixtures are read as it, the version in their banners
and dictionary headers rewritten (`_as_tier_2`).
"""

from __future__ import annotations

import gzip
import re
import shutil
import tarfile
from pathlib import Path

import pytest

from courant import forks
from courant.verify import applicability as ap
from courant.verify import codes, kinds, sentences, verify_path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "forks"
CORPUS = ROOT / "certification" / "corpus"
REAL = ROOT / "tests" / "fixtures" / "real_openfoam"

#: What a utility wrote, not the solver: not the run's log.
_UTILITIES = ("log.blockMesh.gz", "log.setFields.gz", "log.topoSet.gz")

#: The ESI pair held here as tier 2 (read, not measured): the newest ESI pair in `forks.TIER_2`.
TIER_2_ESI = max((p for p in forks.TIER_2 if p.fork == "esi"), key=lambda p: p.version)
TIER_2 = f"esi-{TIER_2_ESI.version}"
#: The fork fixtures read as `TIER_2` (no fixture was run on a tier 2 ESI pair).
_STAND_IN = "esi-v2412"


def _as_tier_2(case: Path) -> None:
    """Every file of `case` (the stand-in's inputs and logs) with the stand-in's version, in a
    log's banner and `Build` line, a dictionary's header and a fatal error's tag, rewritten to
    `TIER_2_ESI`'s. Nothing else is touched (the build's date, 20241224, stays)."""
    old = _STAND_IN.removeprefix("esi-v").encode()
    new = TIER_2_ESI.version.removeprefix("v").encode()
    for path in sorted(p for p in case.rglob("*") if p.is_file()):
        data = path.read_bytes()
        for a, b in ((b"Version:  v" + old, b"Version:  v" + new),
                     (b"Version:  " + old, b"Version:  " + new),
                     (b"OPENFOAM=" + old + b" version=" + old,
                      b"OPENFOAM=" + new + b" version=" + new),
                     (b"(openfoam-" + old + b")", b"(openfoam-" + new + b")")):
            data = data.replace(a, b)
        assert not re.search(rb"(?<!\d)" + old + rb"(?!\d)", data), path
        path.write_bytes(data)


def _unpacked(tmp_path: Path, version: str, run: str) -> tuple[Path, Path]:
    """(the case directory, its solver log copied out alone) of a fork fixture; `TIER_2` is the
    stand-in's fixture read as the tier 2 ESI pair."""
    src = FIXTURES / (_STAND_IN if version == TIER_2 else version) / run
    case = tmp_path / "case" / version / run
    case.mkdir(parents=True)
    with tarfile.open(src / "inputs.tar.gz") as tar:
        tar.extractall(case, filter="data")
    for log in src.glob("log.*.gz"):
        (case / log.name[:-3]).write_bytes(gzip.decompress(log.read_bytes()))
    if version == TIER_2:
        _as_tier_2(case)
    [solver] = [p for p in src.glob("log.*.gz") if p.name not in _UTILITIES]
    alone = tmp_path / "alone" / version / run
    alone.mkdir(parents=True)
    shutil.copy(case / solver.name[:-3], alone / solver.name[:-3])
    return case, alone / solver.name[:-3]


# ---------------------------------------------------------------- policy-1: the fixtures
@pytest.mark.parametrize("version", [TIER_2, "foundation-10"])
@pytest.mark.parametrize("run, expected", [
    ("laminar_cavity__healthy", ("insufficient", "VER-5.10")),
    ("vof_dambreak__healthy", ("insufficient", "VER-5.10")),
    ("laminar_cavity__cfl_blowup", ("insufficient", "VER-5.10")),
    ("vof_dambreak__max_co_too_high", ("insufficient", "VER-5.10")),
    ("laminar_cavity__missing_dict", ("reject", "VER-5.2")),
])
def test_a_tier_2_log_alone_gets_its_case_directorys_verdict(tmp_path, version, run, expected):
    """The healthy runs and the faults only a rule of practice finds are insufficient (VER-5.10)
    given as a log alone, as given as their case directory; the crash is rejected both ways."""
    case, log = _unpacked(tmp_path, version, run)
    by_case, alone = verify_path(case), verify_path(log)
    assert by_case.run.tier == alone.run.tier == 2
    assert (by_case.verdict, by_case.rule) == expected
    assert (alone.verdict, alone.rule) == expected


def test_the_rules_of_practice_that_found_something_are_named_and_do_not_decide(tmp_path):
    """On the log alone the rules of practice that found something are listed as advisories,
    each with why it did not decide (the pair is not measured), and cap nothing."""
    _, log = _unpacked(tmp_path, TIER_2, "vof_dambreak__max_co_too_high")
    v = verify_path(log)
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.10")
    found = {a.code for a in v.advisories}
    assert {"cfl.max", "cfl.climbing"} <= found
    assert all(a.why == ap.PAIR_NOT_MEASURED for a in v.advisories)
    said = [s for s in v.not_assessed if s.startswith("Courant-number limit")
            or "a rule of practice" in s]
    assert said, v.not_assessed


def test_a_tier_2_log_with_its_case_sidecar_is_not_rejected_on_practice(tmp_path):
    """The `--case-json` route (and the MCP `case_json`, which reads it the same way): the
    corpus's damBreak run held to too high a Courant limit, its banner read as the tier 2 ESI pair
    (v2306), was rejected on cfl.climbing and cfl.max, both rules of practice; it is insufficient."""
    n = TIER_2_ESI.version.removeprefix("v")
    text = gzip.decompress((REAL / "interFoam_damBreak_max_co_10.log.gz").read_bytes()).decode()
    assert "Version:  2406" in text and "OPENFOAM=2406 version=2406" in text
    text = text.replace("Version:  2406", f"Version:  {n}").replace(
        "OPENFOAM=2406 version=2406", f"OPENFOAM={n} version={n}")
    log = tmp_path / f"damBreak_{TIER_2_ESI.version}.log"
    log.write_text(text)
    sidecar = tmp_path / f"damBreak_{TIER_2_ESI.version}.case.json"
    shutil.copy(REAL / "interFoam_damBreak_max_co_10.case.json", sidecar)
    v = verify_path(log, sidecar)
    assert v.run.tier == 2
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.10")


def test_a_tier_1_log_alone_is_judged_as_before(tmp_path):
    """Tier 1 (v2406) is unchanged: on a log alone every rule decides, as in 0.8.0, so the
    healthy damBreak log alone is still rejected on the Courant-number rules (VER-13b)."""
    case, log = _unpacked(tmp_path, "esi-v2406", "vof_dambreak__healthy")
    assert (verify_path(case).verdict, verify_path(case).rule) == ("accept", "VER-5.6")
    v = verify_path(log)
    assert v.run.tier == 1
    assert (v.verdict, v.rule) == ("reject", "VER-5.4")


def test_checks_080_judges_a_tier_2_log_alone_as_080_did(tmp_path):
    """`--checks 0.8.0` has no decision (`decide.applicability` is off), so the fix changes
    nothing there: the tier 2 blow-up's log alone is rejected as 0.8.0 rejected it."""
    _, log = _unpacked(tmp_path, TIER_2, "laminar_cavity__cfl_blowup")
    v = verify_path(log, checks="0.8.0")
    assert (v.verdict, v.rule) == ("reject", "VER-5.3")


# ---------------------------------------------------------------- policy-1: the rule itself
def _view(**kw) -> ap.Subject:
    from courant.case.fingerprint import Fingerprint

    return ap.Subject(fingerprint=Fingerprint(source="view"), **kw)


def test_practice_abstains_on_an_unmeasured_pair_without_the_envelope():
    """`applies`: with the envelope not asked (no case directory) a rule of practice abstains on
    a pair outside the measured set, and decides where the pair is measured or unread (stricter,
    never an escape); a law decides either way."""
    practice = ap.BY_ID["cfl.climbing"]
    law = ap.BY_ID["run.crash"]
    assert practice.kind == kinds.PRACTICE and law.kind == kinds.LAW
    assert practice.applies(_view(pair_measured=False)) == (False, ap.PAIR_NOT_MEASURED)
    assert practice.applies(_view(pair_measured=True)) == (True, ap.NOT_ASSESSED_VIEW)
    assert practice.applies(_view()) == (True, ap.NOT_ASSESSED_VIEW)
    assert law.applies(_view(pair_measured=False)) == (True, ap.NOT_ASSESSED_VIEW)
    assert not ap.capped(practice, _view(pair_measured=False))


def test_practice_abstains_on_an_unmeasured_pair_the_envelope_admits():
    """Where the envelope is asked and admits the run (a binding specification can pin the
    membership facts to a measured kind's, APL-11), a rule of practice still does not decide on a
    pair outside the measured set."""
    from courant.case.fingerprint import Fingerprint

    env = {"schema": ap.ENVELOPE_SCHEMA, "kinds": {}, "practice": {"cfl.climbing": ["k"]}}
    subject = ap.Subject(fingerprint=Fingerprint(source="case"), env=env, pair_measured=False)
    object.__setattr__(subject, "kind", ("k", "the kind k"))       # the cached answer, admitted
    assert ap.BY_ID["cfl.climbing"].applies(subject) == (False, ap.PAIR_NOT_MEASURED)
    measured = ap.Subject(fingerprint=Fingerprint(source="case"), env=env, pair_measured=True)
    object.__setattr__(measured, "kind", ("k", "the kind k"))
    assert ap.BY_ID["cfl.climbing"].applies(measured) == (True, "measured on the kind k")


# ---------------------------------------------------------------- policy-3, policy-4
FOAM_EXTEND = """\
/*---------------------------------------------------------------------------*\\
| =========                 |                                                 |
| \\\\      /  F ield         | foam-extend: Open Source CFD                    |
|  \\\\    /   O peration     | Version:     4.1                                |
|   \\\\  /    A nd           | Web:         http://www.foam-extend.org         |
|    \\\\/     M anipulation  | For copyright notice see file Copyright         |
\\*---------------------------------------------------------------------------*/
Build    : 4.1-d5c4d1c8b1e9
Exec     : icoFoam
Date     : Aug 01 2026
Time     : 10:00:00
Host     : host
PID      : 100
Case     : /tmp/cavity
nProcs   : 1

// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //
"""


def _foam_extend_crash(tmp_path: Path) -> Path:
    text = (REAL / "cavity_cfl_diverged.log").read_text()
    log = tmp_path / "log.foamExtend"
    log.write_text(FOAM_EXTEND + text[text.index("Create time"):])
    return log


def test_checks_080_does_not_refuse_a_fork_it_did_not_refuse(tmp_path):
    """policy-3: 0.8.0 rejected the crash in a log whose banner names foam-extend (VER-5.2);
    `--checks 0.8.0` still does. The default refuses it on its banner (VER-5.1, tier 3)."""
    log = _foam_extend_crash(tmp_path)
    old = verify_path(log, checks="0.8.0")
    assert (old.verdict, old.rule) == ("reject", "VER-5.2")
    assert sentences.UNRECOGNISED_LOG not in old.not_assessed
    for mode in ("default", "next"):
        v = verify_path(log, checks=mode)
        assert (v.verdict, v.rule) == ("insufficient", "VER-5.1"), mode


#: What the reason said before (it claimed a share of the log was computed: none is, on a banner).
OLD_SUMMARY = "Too little of the log was recognised as solver output to judge the run."
OLD_METHOD = "log parser: share of the log recognised"


def test_the_fork_refusal_says_the_log_was_not_read(tmp_path):
    """policy-4: the reason of a log refused on its banner says the log was not read as solver
    output, and claims no share of it was computed; the line after it names the fork."""
    v = verify_path(_foam_extend_crash(tmp_path))
    [reason] = [r for r in v.reasons if r.kind == "insufficient"]
    assert reason.code == "insufficient.unrecognised_log"
    assert reason.summary != OLD_SUMMARY and reason.method != OLD_METHOD
    assert reason.summary.startswith("The log was not read as solver output")
    assert "banner names a fork" in reason.summary
    assert "banner" in reason.method and "share" in reason.method
    assert reason.summary == sentences.UNRECOGNISED_LOG
    assert any("foam-extend" in s for s in v.not_assessed)


# ---------------------------------------------------------------- policy-5
def test_the_tier_2_next_action_claims_only_the_laws_checked(tmp_path):
    """policy-5: the tier 2 answer says no law that was checked is broken; the not-checked list
    says what was not."""
    case, _ = _unpacked(tmp_path, TIER_2, "laminar_cavity__healthy")
    v = verify_path(case)
    assert v.reasons[0].code == "insufficient.unsupported_version"
    said = v.next_action
    assert "no law of a sound run is broken" not in said
    assert "no law of a sound run that was checked is broken" in said
    assert "'Not checked'" in said
    assert said == codes.REGISTRY["insufficient.unsupported_version"].say(
        read=forks.label("esi", TIER_2_ESI.version), measured=forks.measured_label(), conform="")
