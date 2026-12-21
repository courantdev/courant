"""VER-30 as amended 16 Dec 2026 (T-READER-SPLIT, G-UNIT-READER-SPLIT): the flag split in two.

`reader.rm40_gaps` switched two readers GATE-26 wants measured and promoted apart: the
prescribed-flow path (interIsoFoam's frozenFlow, `reading.prescribed_flow`, which VER-5.5 and
`physics.nu` take from) and the region-field reader (`_fluid_reader.read_fields(region_fields=)`,
the plausibility check's region sets). Each now has its own name in `checks.NEXT`,
`reader.prescribed_flow` and `reader.region_fields`, and each is promotable alone. The old name
stays: an alias that turns both on, so every caller that turns it off still turns both off.
cavitatingFoam's `phi Courant Number` line, VER-30's fourth gap, is neither part and stays under
the alias's own name.

Real fixtures: RM-40's kept cases (`tests/fixtures/real_openfoam/rm40/`, their PROVENANCE notes).
No verdict moves under the default or `next` (`tests/unit/test_checks_next.py`, byte for byte).

At 1.1.0 `reader.prescribed_flow` is promoted alone (T-UNSEEN-PROMOTE, RRD RM-45's
`frozen_flow_a2` met); `reader.region_fields` and the alias stay behind the flag, re-tagged
"1.1.0" (TRD GATE-13). The tests of the split as a table edit run on 1.0.x's tables
(`checks_as_100`), where both parts were behind the flag; the `test_at_1_1_0_*` tests hold this
release's.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from courant.verify import checks, verify_path
from courant.verify.sentences import reading_missing_in

ROOT = Path(__file__).resolve().parents[2]
RM40 = ROOT / "tests" / "fixtures" / "real_openfoam" / "rm40"
#: An interIsoFoam frozenFlow run (prescribed flow, no residual printed) and a multi-region run
#: whose region fields only the region reader reads: one per part.
FROZEN = "multiphase--interIsoFoam--discInConstantFlowCyclicBCs"
JOULE = "heatTransfer--chtMultiRegionSimpleFoam--jouleHeatingSolid"
THROTTLE = "multiphase--cavitatingFoam--LES--throttle"
PARTS = ("reader.prescribed_flow", "reader.region_fields")
#: Item (e)'s words (`sentences.regions_unread_missing`) and item (d)'s.
ITEM_E = "the fields the run wrote under its regions, read by no check"
ITEM_D = "the Courant number"
PRESCRIBED = "The flow is prescribed"


def _copy(tmp_path: Path, slug: str) -> Path:
    case = tmp_path / slug
    shutil.copytree(RM40 / slug, case)
    (case / "PROVENANCE.md").unlink()
    return case


def _promote(monkeypatch, *names: str) -> None:
    """GATE-13's promotion of `names`, its table entries only: out of `NEXT`, into `PROMOTED`
    tagged as the minor after 1.0.0."""
    for name in names:
        monkeypatch.delitem(checks.NEXT, name)
        monkeypatch.setitem(checks.PROMOTED, name, "1.1.0")


def _off(monkeypatch, *names: str) -> None:
    """`names` off, every other name as the mode has it: the patch existing callers make
    (`tests/conftest.py`'s `without_rm40_gaps`, `scripts/corpus10k.py --without`)."""
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name in names else real(name, mode)))


def _codes(v) -> list[str]:
    return [r.code for r in v.reasons]


def _missing(v) -> str:
    return reading_missing_in(v.not_assessed) or ""


# ------------------------------------------------------------------------------ the tables
@pytest.mark.usefixtures("checks_as_100")
def test_the_two_names_are_registered_behind_the_flag():
    """Acceptance 1, on 1.0.x's tables: both parts in `NEXT`, tagged "1.0.0" (the release the
    behaviour shipped in behind the flag, as the old name); the old name stays, tagged "1.0.0",
    naming both."""
    assert checks.READER_PRESCRIBED_FLOW == "reader.prescribed_flow"
    assert checks.READER_REGION_FIELDS == "reader.region_fields"
    assert checks.READER_RM40_GAPS == "reader.rm40_gaps"
    for name in (*PARTS, checks.READER_RM40_GAPS):
        assert checks.NEXT[name] == "1.0.0", name
        assert name not in checks.PROMOTED, name
    assert checks.PARTS == {checks.READER_RM40_GAPS: PARTS}


@pytest.mark.usefixtures("checks_as_100")
@pytest.mark.parametrize("mode", checks.MODES)
def test_each_mode_turns_the_three_names_as_before(mode):
    """Acceptance 2: off under the default and `0.8.0`, on under `next`, all three together."""
    for name in (*PARTS, checks.READER_RM40_GAPS):
        assert checks.enabled(name, mode) is (mode == "next"), (name, mode)


@pytest.mark.usefixtures("checks_as_100")
@pytest.mark.parametrize("part", PARTS)
def test_each_part_is_promotable_alone_by_its_table_entry(monkeypatch, part):
    """Acceptance 3: one part promoted is on by default; the other part and the alias stay off;
    under `0.8.0` the promoted part, tagged after 0.8.0, is off."""
    _promote(monkeypatch, part)
    other = next(p for p in PARTS if p != part)
    assert checks.enabled(part) and checks.enabled(part, "next")
    assert not checks.enabled(part, "0.8.0")
    assert not checks.enabled(other) and not checks.enabled(checks.READER_RM40_GAPS)
    assert checks.enabled(other, "next")


@pytest.mark.usefixtures("checks_as_100")
def test_the_alias_turns_both_parts_on(monkeypatch):
    """Acceptance 4: promoting `reader.rm40_gaps` turns both parts on by default, and only under
    the modes the alias is on in."""
    _promote(monkeypatch, checks.READER_RM40_GAPS)
    for part in PARTS:
        assert checks.enabled(part) and checks.enabled(part, "next"), part
        assert not checks.enabled(part, "0.8.0"), part


@pytest.mark.usefixtures("checks_as_100", "without_rm40_gaps")
def test_turning_the_alias_off_turns_both_parts_off():
    """Acceptance 4: the existing callers' patch of the old name alone (`without_rm40_gaps`,
    `corpus10k --without reader.rm40_gaps`) still turns both readers off under `next`."""
    for part in PARTS:
        assert not checks.enabled(part, "next"), part
    assert checks.enabled(checks.LOG_CENTRAL_COURANT, "next")


# ------------------------------------------------------------------------------ the readers
@pytest.mark.usefixtures("checks_as_100")
def test_prescribed_flow_promoted_alone_reads_the_frozen_flow_only(tmp_path, monkeypatch):
    """Acceptance 5: with `reader.prescribed_flow` promoted alone, the frozenFlow run is judged by
    default as `next` judges it, and the multi-region run's regions stay unread."""
    frozen, joule = _copy(tmp_path, FROZEN), _copy(tmp_path, JOULE)
    before = verify_path(joule)
    _promote(monkeypatch, checks.READER_PRESCRIBED_FLOW)
    v = verify_path(frozen)
    assert (v.verdict, v.rule, _codes(v)) == ("accept", "VER-5.6", []), (v.rule, v.not_assessed)
    assert any(n.startswith(PRESCRIBED) for n in v.not_assessed)
    j = verify_path(joule)
    assert (j.verdict, j.rule, _codes(j)) == ("insufficient", "VER-5.17",
                                              ["insufficient.reading_incomplete"])
    assert ITEM_E in _missing(j)
    assert j.to_json() == before.to_json()


@pytest.mark.usefixtures("checks_as_100")
def test_region_fields_promoted_alone_reads_the_regions_only(tmp_path, monkeypatch):
    """Acceptance 5: with `reader.region_fields` promoted alone, the multi-region run's regions
    are read and judged by default, and the frozenFlow run still owes its residuals."""
    frozen, joule = _copy(tmp_path, FROZEN), _copy(tmp_path, JOULE)
    before = verify_path(frozen)
    _promote(monkeypatch, checks.READER_REGION_FIELDS)
    j = verify_path(joule)
    assert (j.verdict, j.rule, _codes(j)) == ("accept", "VER-5.6", []), (j.rule, j.not_assessed)
    assert ITEM_E not in _missing(j)
    v = verify_path(frozen)
    assert (v.verdict, v.rule, _codes(v)) == ("insufficient", "VER-5.5",
                                              ["insufficient.no_residuals"])
    assert not any(n.startswith(PRESCRIBED) for n in v.not_assessed)
    assert v.to_json() == before.to_json()


@pytest.mark.parametrize("part", PARTS)
def test_under_next_each_part_turns_off_alone(tmp_path, monkeypatch, part):
    """Acceptance 5: under `next` with one part off, that part's reader is off (its case judged
    as the default judges it) and the other part's reader is on (its case judged as `next`)."""
    frozen, joule = _copy(tmp_path, FROZEN), _copy(tmp_path, JOULE)
    _off(monkeypatch, part)
    v, j = verify_path(frozen, checks="next"), verify_path(joule, checks="next")
    if part == checks.READER_PRESCRIBED_FLOW:
        assert (v.verdict, v.rule) == ("insufficient", "VER-5.5"), (v.rule, v.not_assessed)
        assert (j.verdict, j.rule) == ("accept", "VER-5.6"), (j.rule, j.not_assessed)
    else:
        assert (v.verdict, v.rule) == ("accept", "VER-5.6"), (v.rule, v.not_assessed)
        assert (j.verdict, j.rule) == ("insufficient", "VER-5.17"), (j.rule, j.not_assessed)
        assert ITEM_E in _missing(j)


@pytest.mark.usefixtures("checks_as_100")
def test_the_cavitatingfoam_line_stays_with_the_alias(tmp_path, monkeypatch):
    """Acceptance 6: cavitatingFoam's `phi Courant Number` line is neither part: with both parts
    promoted the throttle still owes its Courant number by default; with the alias promoted it
    does not."""
    case = _copy(tmp_path, THROTTLE)
    with monkeypatch.context() as mp:
        _promote(mp, *PARTS)
        v = verify_path(case)
        assert ITEM_D in _missing(v), v.not_assessed
    _promote(monkeypatch, checks.READER_RM40_GAPS)
    v = verify_path(case)
    assert ITEM_D not in _missing(v), v.not_assessed


# ------------------------------------------------------------------------------ 1.1.0's tables
def test_at_1_1_0_the_prescribed_flow_part_is_promoted_alone():
    """T-UNSEEN-PROMOTE: `reader.prescribed_flow` left `NEXT`, tagged "1.1.0"; the other part and
    the alias stay behind the flag, re-tagged "1.1.0" (TRD GATE-13); the alias still names
    both."""
    assert checks.PROMOTED[checks.READER_PRESCRIBED_FLOW] == "1.1.0"
    assert checks.READER_PRESCRIBED_FLOW not in checks.NEXT
    for name in (checks.READER_REGION_FIELDS, checks.READER_RM40_GAPS):
        assert checks.NEXT[name] == "1.1.0" and name not in checks.PROMOTED, name
    assert checks.PARTS == {checks.READER_RM40_GAPS: PARTS}
    for mode in checks.MODES:
        assert checks.enabled(checks.READER_PRESCRIBED_FLOW, mode) is (mode != "0.8.0"), mode
        for name in (checks.READER_REGION_FIELDS, checks.READER_RM40_GAPS):
            assert checks.enabled(name, mode) is (mode == "next"), (name, mode)


@pytest.mark.usefixtures("without_rm40_gaps")
def test_at_1_1_0_turning_the_alias_off_leaves_the_promoted_part_on():
    """A part moved to `PROMOTED` is on by itself (`checks.PARTS`): the alias's patch turns the
    part still behind the flag off, not the promoted one."""
    assert checks.enabled(checks.READER_PRESCRIBED_FLOW, "next")
    assert checks.enabled(checks.READER_PRESCRIBED_FLOW)
    assert not checks.enabled(checks.READER_REGION_FIELDS, "next")


def test_at_1_1_0_the_default_reads_the_frozen_flow_and_not_the_regions(tmp_path):
    """By default the frozenFlow run is judged as `next` judges it, the multi-region run's
    regions stay unread, and the throttle still owes its Courant number (the alias's own
    line)."""
    frozen, joule = _copy(tmp_path, FROZEN), _copy(tmp_path, JOULE)
    v = verify_path(frozen)
    assert (v.verdict, v.rule, _codes(v)) == ("accept", "VER-5.6", []), (v.rule, v.not_assessed)
    assert any(n.startswith(PRESCRIBED) for n in v.not_assessed)
    j = verify_path(joule)
    assert (j.verdict, j.rule, _codes(j)) == ("insufficient", "VER-5.17",
                                              ["insufficient.reading_incomplete"])
    assert ITEM_E in _missing(j)
    t = verify_path(_copy(tmp_path, THROTTLE))
    assert ITEM_D in _missing(t), t.not_assessed
