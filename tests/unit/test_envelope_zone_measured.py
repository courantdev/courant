"""TRD ADP-13 as amended 19 Dec 2026 (T-ENVELOPE-ZONE-MEASURED; G-UNIT-ENVELOPE-ZONE): zone 1
needs a measured pair. The envelope packages a pair's kinds before the pair is measured
(R-VER-15, T-ENVELOPE-1-1-0), so with `COURANT_CANDIDATE_PAIR` unset a run of that pair must not
be placed in one of them: `applicability.in_envelope` asks only the kinds whose pair is in
`courant.forks.MEASURED` (`applicability.measured_kinds`), which holds an admitted candidate.

TST-15: no test here asserts what the shipped `courant/data/versions.json` or `envelope.json`
say. The gate judges against the pinned table and envelope (`judged_against_built_tables`:
ESI v2406 measured, kinds of v2406 alone), and the unmeasured pair's kind is added to a copy of
that envelope from the staged run's own fingerprint, so the run is certainly a member of it.
"""

from __future__ import annotations

import copy
import gzip
import json
import tarfile
from pathlib import Path

import pytest

from courant import forks
from courant.case.fingerprint import membership_digest_of, pair_of_fact
from courant.verify import applicability as ap
from courant.verify import verify_path
from courant.verify.ingest import from_path
from courant.verify.pipeline import decide_inputs

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "forks"
RUN = "laminar_cavity__healthy"
FAMILY = "icoFoam_cavity"
UNMEASURED = ["esi-v2312", "esi-v2506"]


def _stage(tmp_path: Path, pair: str, run: str = RUN) -> Path:
    """The committed fixture run `run` of `pair`, unpacked as the solver left it."""
    src = FIXTURES / pair / run
    case = tmp_path / pair / run
    case.mkdir(parents=True)
    with tarfile.open(src / "inputs.tar.gz") as tar:
        tar.extractall(case, filter="data")
    for log in src.glob("log.*.gz"):
        (case / log.name[:-3]).write_bytes(gzip.decompress(log.read_bytes()))
    return case


def _membership(case: Path) -> dict:
    """The membership key the gate itself read of the case (the decision's fingerprint)."""
    _, decision = decide_inputs(from_path(case, checks="next"))
    assert decision is not None and decision.fingerprint is not None
    return decision.fingerprint.membership_dict()


def _with_kind(base: dict, pair: str, membership: dict) -> tuple[dict, str]:
    """`base` plus a kind of `FAMILY` on `pair` with `membership`, written as
    `applicability.envelope_document` writes a kind (its name, digest, the rules of practice
    admitted on it and the envelope's per-rule list and per-pair block)."""
    assert membership["fork"] == pair
    env = copy.deepcopy(base)
    name = ap.kind_name(FAMILY, pair)
    practice = copy.deepcopy(next(iter(env["kinds"].values()))["practice"])
    env["kinds"][name] = {"membership": membership,
                          "membership_digest": membership_digest_of(membership),
                          "practice": practice}
    for rule in practice:
        env["practice"][rule] = sorted([*env["practice"].get(rule, []), name])
    env["pairs"][pair] = {"kinds": [name], "records": [], "unmade": {}}
    return env, name


def _judge(monkeypatch, case: Path, env: dict) -> str:
    monkeypatch.setattr(ap, "envelope", lambda: env)
    return verify_path(case).to_json()


@pytest.fixture
def base(judged_against_built_tables) -> dict:
    """The pinned envelope (no kind of an unmeasured pair), as `ap.envelope()` answers it."""
    env = ap.envelope()
    assert all(pair_of_fact(k["membership"]["fork"]) in forks.MEASURED
               for k in env["kinds"].values())
    return copy.deepcopy(env)


@pytest.mark.parametrize("pair", UNMEASURED)
def test_an_unmeasured_pairs_kind_places_no_run(monkeypatch, tmp_path, base, pair):
    """(a) With the candidate unset, a healthy run of a pair outside the measured set is in zone 2
    with no envelope kind, next to its tier 2, even though the envelope holds a kind of its pair
    it is a member of; and its `--json` document is byte for byte the one the envelope without
    that kind gives (the envelope before the pair's kinds were packaged)."""
    assert forks.CANDIDATE is None and pair_of_fact(pair) not in forks.MEASURED
    case = _stage(tmp_path, pair)
    env, name = _with_kind(base, pair, _membership(case))
    assert ap.measured_kinds(env) == ap.measured_kinds(base)
    without = _judge(monkeypatch, case, base)
    with_kind = _judge(monkeypatch, case, env)
    assert with_kind == without
    doc = json.loads(with_kind)
    assert doc["run"]["tier"] == 2
    assert doc["coverage"]["zone"] == 2
    assert doc["coverage"]["envelope_kind"] is None
    assert name not in doc["coverage"]["envelope_reason"]
    assert "a kind of case Courant's error rates were measured on" not in with_kind


@pytest.mark.parametrize("pair", UNMEASURED)
def test_an_admitted_candidate_is_placed_in_its_own_kind(monkeypatch, tmp_path, base, pair):
    """(b) With that pair the admitted candidate (`forks.MEASURED` holding it, `forks.CANDIDATE`
    naming it, as `COURANT_CANDIDATE_PAIR` sets them at import), the same run on the same
    envelope is in zone 1, in its pair's kind, as before this node."""
    case = _stage(tmp_path, pair)
    env, name = _with_kind(base, pair, _membership(case))
    cand = pair_of_fact(pair)
    monkeypatch.setattr(forks, "MEASURED", frozenset(forks.MEASURED | {cand}))
    monkeypatch.setattr(forks, "CANDIDATE", cand)
    assert name in ap.measured_kinds(env)
    doc = json.loads(_judge(monkeypatch, case, env))
    assert doc["run"]["tier"] == 1
    assert doc["coverage"]["zone"] == 1
    assert doc["coverage"]["envelope_kind"] == name
    assert doc["coverage"]["envelope_reason"].startswith(f"a measured kind ({name})")


def test_a_measured_pairs_run_is_unchanged_by_an_unmeasured_kind(monkeypatch, tmp_path, base):
    """A run of a measured pair (ESI v2406, the pinned table's) gives the same document whether
    or not the envelope also holds an unmeasured pair's kind, and stays in its own kind."""
    pair = UNMEASURED[0]
    env, _ = _with_kind(base, pair, _membership(_stage(tmp_path, pair)))
    case = _stage(tmp_path, "esi-v2406")
    without = _judge(monkeypatch, case, base)
    assert _judge(monkeypatch, case, env) == without
    doc = json.loads(without)
    assert doc["coverage"]["zone"] == 1
    assert doc["coverage"]["envelope_kind"] == FAMILY


def test_measured_kinds_reads_the_measured_set(monkeypatch, tmp_path, base):
    """`measured_kinds` is `forks.MEASURED`'s answer per kind, read when asked: a kind whose
    `fork` names no pair, or a pair outside the set, is none; admitting the pair admits its
    kind."""
    pair = UNMEASURED[1]
    env, name = _with_kind(base, pair, _membership(_stage(tmp_path, pair)))
    stray = copy.deepcopy(env["kinds"][name])
    stray["membership"]["fork"] = "unknown"
    env["kinds"]["stray"] = stray
    assert name not in ap.measured_kinds(env) and "stray" not in ap.measured_kinds(env)
    monkeypatch.setattr(forks, "MEASURED", frozenset(forks.MEASURED | {pair_of_fact(pair)}))
    assert name in ap.measured_kinds(env) and "stray" not in ap.measured_kinds(env)


def test_no_kind_asked_says_why(monkeypatch, tmp_path, base):
    """The review of T-ENVELOPE-ZONE-MEASURED (m4): where no kind is asked, the reason a run is
    outside names that cause, not the first fact the run read (an envelope that holds kinds of
    that fact): no pair measured (the table refused: `forks.shipped` gives the empty set), or
    no kind of a measured pair in the envelope."""
    case = _stage(tmp_path, "esi-v2406")
    fp = decide_inputs(from_path(case, checks="next"))[1].fingerprint
    monkeypatch.setattr(forks, "MEASURED", frozenset())
    monkeypatch.setattr(forks, "REFUSED", "the table is refused")
    assert ap.measured_kinds(base) == ()
    kind, why = ap.in_envelope(fp, base)
    assert kind is None and why == ("outside the measured envelope: no pair is measured; the "
                                    "supported-versions table is refused (courant doctor says why)")
    monkeypatch.setattr(forks, "MEASURED", frozenset({pair_of_fact(UNMEASURED[0])}))
    monkeypatch.setattr(forks, "REFUSED", None)
    kind, why = ap.in_envelope(fp, base)
    assert kind is None and why == ("outside the measured envelope: it holds no kind of a "
                                    "measured pair")
