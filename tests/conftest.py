"""Shared fixtures.

The engine suite needs no services: every test runs against committed fixtures,
replayed solver logs, or temporary directories. The server-side fixtures
(in-memory databases, rate limiters) left with the server code; they are in
Courant-Product at d9ef7d0.
"""

from __future__ import annotations

import os

import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "live: spends one real request at a model provider; needs OPENROUTER_API_KEY in the "
        "environment and runs only when selected with -m live (T-LLM-FREE)")


# Never read the developer's `.env`. It lives in the repository root, so
# `load_dotenv()` finds it from anywhere in the tree -- which quietly made
# "no provider is configured" tests depend on whether the machine running them
# happened to have keys.
os.environ["COURANT_NO_DOTENV"] = "1"
# Never judge under the shell's candidate pair (TRD ADP-13, TST-3): `courant.forks` reads
# COURANT_CANDIDATE_PAIR once at import and fixes `MEASURED` and `CANDIDATE` from it, so it is
# removed before anything imports `courant`. A test that needs a candidate sets it in a child's
# environment or patches `forks.MEASURED` and `forks.CANDIDATE` (T-REL-REVIEW-1-0-1 X2).
os.environ.pop("COURANT_CANDIDATE_PAIR", None)


#: The names 0.7.x shipped behind `--checks next` tagged "0.7.0" (on 24 Nov 2026, 10); every other
#: name 0.8.0 promoted was tagged "0.8.0" (`checks_as_070`).
NEXT_070_TAGGED_070 = frozenset({
    "cfl.steady", "residual.control.floor", "physics.laminar_unstable.regime",
    "conservation.energy.wallheatflux", "spec.directives", "case.zero_unlisted", "case.regions",
    "log.post_process", "monitors.per_patch", "silentbench.executed.verdict_end"})


#: The names 1.0.0 promoted that 0.8.0 shipped behind `--checks next` tagged "0.8.0"; every other
#: name 1.0.0 promoted was added behind it for 1.0.0, tagged "1.0.0" (`checks_as_080`).
NEXT_080_TAGGED_080 = frozenset({
    "decide.applicability", "verdict.coverage", "version.unread", "version.banner_depth",
    "case.foam_linear"})
#: The names 1.0.0 keeps behind the flag that 0.8.0 tagged "0.8.0" (re-tagged "1.0.0" at 1.0.0).
NEXT_080_RETAGGED = frozenset({"spec.baseline"})


@pytest.fixture
def checks_as_080(monkeypatch):
    """0.8.0's default, for a test of the behaviour a name promoted at 1.0.0 had switched off
    (GATE-13, GATE-17), as `checks_as_070` is for 0.8.0's promotions.

    1.0.0 turned on by default the 14 names TRD GATE-17 lists (`courant.verify.checks.PROMOTED`,
    tagged "1.0.0"). Each code path still asks `enabled` and still has its off branch; the tests
    of that branch, and the tests of another behaviour written against 0.8.0's default, run with
    those names put back in `NEXT` with the tag 0.8.0 gave them ("0.8.0", or "1.0.0" for a name
    added behind the flag after 0.8.0) and `PROMOTED` as 0.8.0 had it
    (`tests/unit/test_default_1_0.py` holds that `--checks 0.8.0`, the product's own mode, is
    0.8.0's default byte for byte). The six names 1.0.0 keeps behind the flag stay there."""
    apply_checks_as_080(monkeypatch)


def apply_checks_as_080(monkeypatch) -> None:
    """`checks_as_080`'s patch, for a fixture of a wider scope (`pytest.MonkeyPatch.context()`)."""
    from courant.verify import checks

    back = {name: ("0.8.0" if name in NEXT_080_TAGGED_080 else "1.0.0")
            for name, v in checks.PROMOTED.items() if v == "1.0.0"}
    kept = {name: ("0.8.0" if name in NEXT_080_RETAGGED else v)
            for name, v in checks.NEXT.items()}
    monkeypatch.setattr(checks, "NEXT", {**back, **kept})
    monkeypatch.setattr(checks, "PROMOTED",
                        {name: v for name, v in checks.PROMOTED.items() if v != "1.0.0"})


@pytest.fixture
def checks_as_070(monkeypatch):
    """0.7.x's default, for a test of the behaviour a name promoted at 0.8.0 had switched off
    (GATE-13), as `checks_as_060` is for 0.7.0's promotions.

    0.8.0 turned on by default 29 of the 31 names RRD RM-40 measured under `--checks next`
    (`courant.verify.checks.PROMOTED`, tagged "0.8.0"; S, 25 Nov 2026). `NEXT` still holds 6,
    and they stay there under this fixture: `decide.applicability` and `verdict.coverage`
    (applicability stays opt-in, S's decision of the same day) and the four merged after
    RM-40's freeze, which it did not measure. Each code
    path still asks `enabled` and still has its off branch; the tests of that branch, and the
    tests of another behaviour written against 0.7.x's default, run with those names put back in
    `NEXT` with the tag 0.7.x gave them ("0.7.0" or "0.8.0") and `PROMOTED` as 0.7.x had it
    (`tests/unit/test_checks_next.py` holds that this gives 0.7.x's `NEXT`). What 0.8.0's
    default gives on the committed runs is `test_checks_next.py`'s; each name's `next` tests are
    its on-by-default tests."""
    apply_checks_as_070(monkeypatch)


def apply_checks_as_070(monkeypatch) -> None:
    """`checks_as_070`'s patch, for a fixture of a wider scope (`pytest.MonkeyPatch.context()`):
    on top of `checks_as_080`'s, so the names 1.0.0 promoted are off too, as they were in 0.7.x,
    where each was off or did not exist."""
    from courant.verify import checks

    apply_checks_as_080(monkeypatch)
    back = {name: ("0.7.0" if name in NEXT_070_TAGGED_070 else "0.8.0")
            for name, v in checks.PROMOTED.items() if v == "0.8.0"}
    monkeypatch.setattr(checks, "NEXT", {**back, **checks.NEXT})
    monkeypatch.setattr(checks, "PROMOTED",
                        {name: v for name, v in checks.PROMOTED.items() if v != "0.8.0"})


@pytest.fixture
def checks_as_060(checks_as_070, monkeypatch):
    """0.6.0's default, for a test of the behaviour a promoted name had switched off (GATE-13).

    0.7.0 turned on by default every name 0.6.0 shipped behind `--checks next`
    (`courant.verify.checks.PROMOTED`, tagged "0.7.0"). Each code path still asks `enabled` and
    still has its off branch, which `checks.PROMOTE_MASS_FLUX_PHI` (or any later hold) reaches;
    the tests of that branch, written as "under the default", run with the promoted names put
    back in `NEXT`, tagged "0.6.0", exactly as 0.6.0 shipped them, on top of 0.7.x's `NEXT`
    (`checks_as_070`: the names 0.8.0 promoted are off too, as they were in 0.6.0, where none
    existed or each was off; `tests/unit/test_checks_next.py` holds that this gives 0.6.0's
    `NEXT` beside 0.7.x's). What 0.7.0's default gave on the committed runs is
    `test_checks_next.py`'s; each name's `next` tests are its on-by-default tests."""
    from courant.verify import checks

    monkeypatch.setattr(checks, "NEXT", {**{name: "0.6.0" for name in checks.PROMOTED},
                                         **checks.NEXT})




#: The wheel identity `released_wheel` stands in for (`courant.verify.checks.wheel_sha256`).
RELEASED_WHEEL = "e" * 64
#: The harness identity it stands in for (`courant.verify.checks.harness_sha256`).
RELEASED_HARNESS = "d" * 64


@pytest.fixture
def released_wheel(monkeypatch):
    """This build as a released wheel, installed, for a test that draws, judges or scores a
    SilentBench version 2 round (TRD SB-27): the round pins the check set of a released version
    and its wheel (`courant.verify.checks.check_set`), and a development build, a source checkout
    or an editable install, which every test runs from, names none. The version is the release
    this build is or leads to (`courant.release.release_base`, unchanged on a release), the
    wheel's identity `RELEASED_WHEEL` and the harness beside it `RELEASED_HARNESS`; `tests/unit/test_sb_rounds.py` tests `wheel_sha256`
    itself, on an installed distribution, and the refusals this fixture steps past. Returns the
    identity."""
    import courant
    from courant.release import release_base
    from courant.verify import checks

    monkeypatch.setattr(courant, "__version__", release_base(courant.__version__))
    monkeypatch.setattr(checks, "wheel_sha256", lambda: RELEASED_WHEEL)
    monkeypatch.setattr(checks, "harness_sha256", lambda: RELEASED_HARNESS)
    return RELEASED_WHEEL


@pytest.fixture(autouse=True)
def _isolated_environment(tmp_path_factory):
    """Restore ``os.environ`` after every test.

    `monkeypatch.setenv` is not enough on its own here. `courant.config`'s
    `.env` loader writes straight into `os.environ`, so a test that points it at
    a temp file leaves those variables set for the rest of the session.
    """
    snapshot = dict(os.environ)
    # The batch verdict cache (GATE-11) never touches the developer's ~/.cache in a test.
    os.environ["COURANT_CACHE_DIR"] = str(tmp_path_factory.mktemp("verdict-cache"))
    os.environ["COURANT_CACHE_KEY_FILE"] = str(tmp_path_factory.mktemp("cache-key") / "cache.key")
    # The suite behaves the same on a laptop and on a CI runner. `CI` turns the batch cache off
    # by default (GATE-11), so a runner's `CI=true` would change what a test sees; a test of that
    # behaviour sets `CI` itself (tests/unit/test_batch_cache.py).
    os.environ.pop("CI", None)
    yield
    os.environ.clear()
    os.environ.update(snapshot)


@pytest.fixture
def without_applicability(monkeypatch):
    """`--checks next` with `decide.applicability` (TRD APL-3, APL-4; T-APPLIES-1) off, for a test of
    another behaviour that observes it through a rule of practice on a case no measured kind has
    (a CHT case, a buoyant or passive-scalar solver's case, a synthetic box): there the switch
    makes such a rule an advisory, by design (docs/specs/spec-applicability.md D7, zone 2;
    `tests/unit/test_applies.py`). A law or a contract decides with the switch on, so a test
    whose reject rests on one is not marked (a search for `without_applicability` lists each test
    marked)."""
    from courant.verify import checks

    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name == checks.DECIDE_APPLICABILITY else real(name, mode)))


@pytest.fixture
def without_version_unread(monkeypatch):
    """`--checks next` with `version.unread` (TRD VER-5.18, P-BANNER-DEPTH) off, for a test of
    another behaviour whose synthetic log carries no OpenFOAM banner: under the switch such a log's
    accept is `insufficient` (an unread version is not the measured set), by design. A
    Foundation-shaped log cannot take an ESI banner either: a read version 11 is outside the
    measured set (VER-5.10). VER-5.18 itself is tested in `tests/unit/test_banner_depth.py` and
    `tests/unit/test_banner_readers.py` (a search for `without_version_unread` lists each test
    marked). `solvers.by_pair` (T-VER-TABLES, APL-8) is held off with it for the same reason: on a
    log whose version is not read the tables answer "not known", so the same accept becomes
    `insufficient` there too, by design (tested in `tests/unit/test_tables_by_pair.py`)."""
    from courant.verify import checks

    real = checks.enabled
    off = {checks.VERSION_UNREAD, checks.SOLVERS_BY_PAIR}
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name in off else real(name, mode)))


@pytest.fixture
def without_rm40_gaps(monkeypatch):
    """`--checks next` with `reader.rm40_gaps` (TRD VER-30, P-REGION-FIELDS) off, for a test of
    another behaviour on the CHT plate with its `3000/<region>/` directories removed (so that the
    regions' dictionaries, not their fields, decide): under the switch a region
    `constant/regionProperties` names with no directory at the time read is not read whole, and
    the run is insufficient, by design (the review of T-GATE-READERS-1, major 4;
    `tests/unit/test_rm40_reader_gaps.py`; a search for `without_rm40_gaps` lists each test
    marked)."""
    from courant.verify import checks

    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name == checks.READER_RM40_GAPS else real(name, mode)))


@pytest.fixture
def without_central_courant(monkeypatch):
    """`--checks next` with `log.central_courant` (TRD VER-30, part 2, P-LOG-SECTIONS) off, for a
    0.8.0 pin of the limit the switch closes (rhoCentralFoam's Courant line not read; a utility's
    `Time = 0` opening the solver's series): under the switch the line is read and the sections
    are closed, by design (`tests/unit/test_rm40_rejudged.py`; a search for
    `without_central_courant` lists each test marked)."""
    from courant.verify import checks

    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default": (
        False if name == checks.LOG_CENTRAL_COURANT else real(name, mode)))
