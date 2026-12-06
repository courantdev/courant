"""D3's tiers (TRD VER-5.10 and ADP-1 as amended 27 Nov 2026; T-VER-TIER), for G-UNIT-TIER.

A (fork, version) pair is tier 1 when it is in the measured set, which is read from the generated
supported-versions table (`courant/data/versions.json`) and never typed: until that table ships,
the one pair the shipped certification record was measured on, ESI v2406. Tier 2 is every other
pair D3 names (read, not measured); tier 3 every other pair read (another fork, an old release, a
`dev` or development build). The tier is decided in one place, `courant.forks.tier`. Behind
`verdict.tier` (`--checks next` until GATE-17's promotion) the verdict states it, a provisional
accept on tier 2 or 3 is `insufficient` (VER-5.10), a tier 3 pair is said to be not supported, and
a log whose banners name different pairs is read from the banner of the solver section judged,
which the verdict names. Under the default no verdict changes.

The banners are synthetic (the forms `tests/unit/test_forks.py` writes) except where the real
fork fixtures (`tests/fixtures/forks/`, T-FORK-FIX) are read.
"""

from __future__ import annotations

import gzip
import json
import tarfile
from pathlib import Path

import pytest

from courant import forks
from courant.verify import checks, policy, sentences, verify_path

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"
FIXTURES = ROOT / "tests" / "fixtures" / "forks"
HEALTHY = "icoFoam_cavity__healthy"            # accepted, VER-5.6


def esi(n: str, *, build: str | None = None) -> str:
    """An ESI banner, as the committed v2406 runs print it, for API `n` (`2412`)."""
    build = build if build is not None else f"_be01ca78-20240625 OPENFOAM={n} version={n}"
    return ("/*---------------------------------------------------------------------------*\\\n"
            "| =========                 |                                                 |\n"
            "| \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |\n"
            f"|  \\\\    /   O peration     | Version:  {n:<38s}|\n"
            "|   \\\\  /    A nd           | Website:  www.openfoam.com                      |\n"
            "|    \\\\/     M anipulation  |                                                 |\n"
            "\\*---------------------------------------------------------------------------*/\n"
            f"Build  : {build}\n"
            'Arch   : "LSB;label=32;scalar=64"\n')


def foundation(n: str, *, build: str | None = None) -> str:
    """A Foundation banner for release `n` (`12`)."""
    build = build if build is not None else f"{n}-0d1dab2ac6e8"
    return ("/*---------------------------------------------------------------------------*\\\n"
            "  =========                 |\n"
            "  \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox\n"
            "   \\\\    /   O peration     | Website:  https://openfoam.org\n"
            f"    \\\\  /    A nd           | Version:  {n}\n"
            "     \\\\/     M anipulation  |\n"
            "\\*---------------------------------------------------------------------------*/\n"
            f"Build  : {build}\n")


def _corpus_text(name: str = HEALTHY) -> str:
    return gzip.decompress((CORPUS / f"{name}.log.gz").read_bytes()).decode()


def _rebanner(text: str, banner: str) -> str:
    """The corpus log with its banner (the text before its first `Exec`) replaced."""
    return banner + text[text.index("Exec"):]


def _write(tmp_path: Path, text: str, name: str = "log.icoFoam") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


# ---------------------------------------------------------------- the measured set, read
def _table(tmp_path: Path, *rows: tuple[str, str, int]) -> Path:
    path = tmp_path / "versions.json"
    path.write_text(json.dumps({"schema": "courant.versions/1", "pairs": [
        {"fork": f, "version": v, "tier": t} for f, v, t in rows]}))
    return path


def test_the_measured_set_is_read_from_the_generated_table(tmp_path):
    both = _table(tmp_path, ("esi", "v2406", 1), ("esi", "v2412", 1), ("esi", "v2212", 2))
    assert forks.measured_set(both) == {forks.Pair("esi", "v2406"), forks.Pair("esi", "v2412")}
    one = _table(tmp_path, ("esi", "v2406", 1), ("esi", "v2412", 2))
    assert forks.measured_set(one) == {forks.V2406}


@pytest.mark.parametrize("rows", [
    [("esi", "v2406", 4)],                     # no such tier
    [("esi", "v2406", 1), ("esi", "v2212", 1)],      # tier 2 by D3: never measured
    [("foundation", "11", 1)],
    [("foundation", "dev", 1)],
], ids=["tier-4", "esi-v2212", "foundation-11", "foundation-dev"])
def test_a_table_row_out_of_d3_is_refused(tmp_path, rows):
    with pytest.raises(ValueError):
        forks.measured_set(_table(tmp_path, *rows))


@pytest.mark.parametrize("content", [
    "{\"schema\": \"courant.vers",                                  # cut short
    json.dumps({"schema": "courant.versions/2", "pairs": [
        {"fork": "esi", "version": "v2406", "tier": 1}]}),        # another schema
    json.dumps({"schema": "courant.versions/1"}),                  # no pairs
    json.dumps({"schema": "courant.versions/1", "pairs": [{"fork": "esi", "tier": 1}]}),
    json.dumps({"schema": "courant.versions/1", "pairs": ["esi-v2406"]}),
    json.dumps(["esi", "v2406"]),
], ids=["truncated", "schema", "no-pairs", "no-version", "row-not-object", "not-object"])
def test_a_damaged_table_is_refused(tmp_path, content):
    path = tmp_path / "versions.json"
    path.write_text(content)
    with pytest.raises(ValueError):
        forks.measured_set(path)


def test_a_refused_table_withholds_every_accept_and_never_breaks_the_import(tmp_path,
                                                                           monkeypatch):
    """The shipped table is read when `courant.forks` is imported (the CLI, the MCP server,
    `courant doctor`): a table it refuses makes the measured set empty, so every accept is
    withheld (VER-5.10), and the reason is kept for `courant doctor` (`REFUSED`); the import
    never raises."""
    path = tmp_path / "versions.json"
    path.write_text(json.dumps({"schema": "courant.versions/1", "pairs": [
        {"fork": "esi", "version": "v2306", "tier": 1}]}))
    measured, refused = forks.shipped(path)
    assert measured == frozenset() and "v2306" in refused
    path.write_text("{")
    measured, refused = forks.shipped(path)
    assert measured == frozenset() and refused
    assert forks.shipped(tmp_path / "absent.json") == (forks.CERTIFIED, None)
    assert forks.REFUSED is None
    monkeypatch.setattr(forks, "MEASURED", frozenset())
    assert forks.SolverVersion("esi", "v2406", forks.LOG_BANNER).measured is False
    assert forks.tier("esi", "v2406") == 2
    # an empty set says why, with the reason the version lines give (one verdict, one reason)
    assert "names no pair as measured" in forks.measured_label()
    monkeypatch.setattr(forks, "REFUSED", "versions.json: not readable as JSON")
    assert "could not be read" in forks.measured_label()


def test_a_table_naming_a_pair_twice_is_refused(tmp_path):
    """A generated table names each pair once: two rows of one (fork, version), whatever their
    tiers, are refused as every other bad row is, never settled by their order (the review of
    T-VER-TIER, minor (b))."""
    for rows in ([("esi", "v2406", 1), ("esi", "v2406", 1)],
                 [("esi", "v2406", 1), ("esi", "v2406", 2)],
                 [("esi", "v2412", 2), ("esi", "v2406", 1), ("esi", "v2412", 3)]):
        with pytest.raises(ValueError, match="twice"):
            forks.measured_set(_table(tmp_path, *rows))
    measured, refused = forks.shipped(_table(tmp_path, ("esi", "v2406", 1), ("esi", "v2406", 1)))
    assert measured == frozenset() and "twice" in refused


@pytest.mark.parametrize("refused", [None, "versions.json: not a courant.versions/1 table"],
                         ids=["empty", "refused"])
def test_an_empty_measured_set_has_its_own_sentence(monkeypatch, refused):
    """A refused or empty supported-versions table leaves no pair measured. The version lines say
    so in sentences of their own (`sentences.VERSION_NONE_MEASURED`), never "measured on no pair
    (...) only" (the review of T-VER-TIER, minor (a)); each is still of cause `fork`, and says
    why the set is empty: the table could not be read, or it names no pair as measured."""
    monkeypatch.setattr(forks, "MEASURED", frozenset())
    monkeypatch.setattr(forks, "REFUSED", refused)
    banner = forks.LOG_BANNER
    lines = {
        "unmeasured": forks.not_checked(forks.SolverVersion("esi", "v2412", banner)),
        "unread": forks.not_checked(forks.SolverVersion()),
        "given": forks.not_checked(forks.SolverVersion(
            given=forks.SolverVersion("esi", "v2412", "system/controlDict"))),
        "not supported": forks.not_checked(forks.SolverVersion("foundation", "dev", banner),
                                           tiered=True),
    }
    why = "could not be read" if refused else "names no pair as measured"
    for name, line in lines.items():
        assert line is not None, name
        assert " only" not in line and "no pair (" not in line, (name, line)
        assert "no error rate of the gate is measured on any pair" in line.lower(), (name, line)
        assert why in line, (name, line)
        assert sentences.cause_of(line) == "fork", (name, line)
    assert "OpenFOAM v2412 (ESI)" in lines["unmeasured"]
    assert "does not support OpenFOAM dev (Foundation)" in lines["not supported"]
    assert set(sentences.VERSION_NONE_MEASURED) == {
        sentences.VERSION_UNMEASURED, sentences.VERSION_UNREAD, sentences.VERSION_GIVEN_ONLY,
        sentences.VERSION_NOT_SUPPORTED}
    monkeypatch.setattr(forks, "MEASURED", frozenset({forks.V2406}))      # the set as shipped
    monkeypatch.setattr(forks, "REFUSED", None)
    assert forks.not_checked(forks.SolverVersion("esi", "v2412", banner)) == \
        sentences.VERSION_UNMEASURED.format(measured="OpenFOAM v2406 (ESI)", where=banner,
                                            label="OpenFOAM v2412 (ESI)")


def test_without_the_table_only_v2406_is_measured(tmp_path):
    """Until T-VER-TABLE ships the generated table, the measured set is the pair the shipped
    certification record was measured on; that is what the package holds today."""
    assert forks.measured_set(tmp_path / "absent.json") == {forks.V2406}
    assert forks.MEASURED == {forks.V2406}
    assert forks.MEASURED == forks.measured_set()


# ---------------------------------------------------------------- the tier of a pair
@pytest.mark.parametrize("fork, version, tier", [
    ("esi", "v2406", 1),
    *[(p.fork, p.version, 2) for p in forks.TIER_1 + forks.TIER_1B + forks.TIER_2
      if p != forks.V2406],
    ("esi", "v2112", 3), ("esi", "v2006", 3), ("esi", "v1712", 3), ("esi", "v3.0+", 3),
    ("esi", "v2206", 3),                       # a release D3 names in no tier
    ("esi", "v2407", 3),                       # a development build's API number
    ("foundation", "8", 3), ("foundation", "2.3.0", 3), ("foundation", "dev", 3),
    ("foam-extend", "5.0", 3), ("opencfd", "2.0.1", 3), ("vendor", "1.0", 3),
    (None, "v2406", None), ("esi", None, None), (None, None, None),
])
def test_the_tier_of_each_pair_d3_names(fork, version, tier):
    assert forks.tier(fork, version) == tier
    assert forks.SolverVersion(fork=fork, version=version).tier == tier


def test_d3s_lists():
    assert forks.TIER_1 == tuple(forks.Pair("esi", v) for v in ("v2406", "v2412", "v2512", "v2606"))
    assert forks.TIER_1B == (forks.Pair("esi", "v2312"), forks.Pair("esi", "v2506"),
                             forks.Pair("foundation", "10"), forks.Pair("foundation", "13"),
                             forks.Pair("foundation", "14"))
    assert forks.TIER_2 == (forks.Pair("esi", "v2212"), forks.Pair("esi", "v2306"),
                            forks.Pair("foundation", "9"), forks.Pair("foundation", "11"),
                            forks.Pair("foundation", "12"))
    assert not hasattr(forks, "READ_FORKS")              # the interim rule is gone


def test_a_measured_pair_is_tier_1_whatever_its_list(monkeypatch):
    monkeypatch.setattr(forks, "MEASURED", frozenset({forks.V2406, forks.Pair("foundation", "10")}))
    assert forks.tier("foundation", "10") == 1
    assert forks.tier("esi", "v2412") == 2


# ---------------------------------------------------------------- version identity
@pytest.mark.parametrize("banner, pair, tier", [
    (esi("2406", build="_be01ca78-20240625 OPENFOAM=2406 patch=240625"), ("esi", "v2406"), 1),
    (esi("2406", build=""), ("esi", "v2406"), 1),               # a distribution build
    (esi("2406", build="_6a6b9ca4-20240711 OPENFOAM=2407 version=2407"), ("esi", "v2407"), 3),
    (foundation("12"), ("foundation", "12"), 2),
    (foundation("12", build="12"), ("foundation", "12"), 2),     # a distribution build
    (foundation("dev", build="dev-2f1a2c9b3e7d"), ("foundation", "dev"), 3),
], ids=["esi-patched", "esi-distribution", "esi-development", "foundation-commit",
        "foundation-distribution", "foundation-dev"])
def test_version_identity(banner, pair, tier):
    seen = forks.read(banner + "Exec   : icoFoam\n\nCreate time\n")
    assert (seen.fork, seen.version) == pair
    assert seen.tier == tier


# ---------------------------------------------------------------- several banners
def _restart(first: str, second: str) -> str:
    """Two runs of the same solver in one log, each with its own install's banner (a restart on
    another install): the corpus log twice, renumbered."""
    body = _corpus_text()
    return _rebanner(body, esi(first)) + _rebanner(body, esi(second))


@pytest.mark.parametrize("first, second", [("2312", "2406"), ("2406", "2312")])
def test_the_solver_section_judged_decides(first, second):
    """The banner of the solver section judged is the one `log.by_content`'s cut keeps
    (`tail.solver_section`): the cut text reads its pair, and `banners` names it."""
    from courant.cli.tail import solver_section

    text = _restart(first, second)
    before = forks.read(text)
    assert before.version == f"v{first}" and before.banners == ()
    read_, at = forks.banners(text)
    assert [(b.program, b.fork, b.version) for b in read_] == \
        [("icoFoam", "esi", f"v{first}"), ("icoFoam", "esi", f"v{second}")]
    assert at == 1
    assert read_[1].line == text.count("\n", 0, text.index("Exec", len(text) // 2)) + 1
    start, end, _ = solver_section(text)
    cut = forks.read(text[start:end], section=True)
    assert (cut.fork, cut.version, cut.source, cut.banners) == \
        ("esi", f"v{second}", forks.LOG_BANNER, ())
    line = forks.sections_line(text)
    assert f"v{first}" in line and f"v{second}" in line
    assert line.endswith(f"OpenFOAM v{second} (ESI).")
    assert sentences.cause_of(line) == "fork"


def test_a_log_read_whole_with_banners_of_several_pairs_reads_none():
    """A log judged whole (given as the file) holds every install's output, so no one banner
    names the run's: the fork and the version are unread, with the banners kept and said."""
    text = _restart("2312", "2406")
    seen = forks.read(text, section=True)
    assert (seen.fork, seen.version, seen.tier, seen.measured) == (None, None, None, None)
    assert [b.version for b in seen.banners] == ["v2312", "v2406"]
    line = forks.not_checked(seen, tiered=True)
    assert "v2312" in line and "v2406" in line and "no banner" not in line
    assert sentences.cause_of(line) == "fork"


def test_a_utilitys_banner_before_the_solvers_does_not_decide():
    """blockMesh of one install, then the solver of another: the solver's banner decides."""
    body = _corpus_text()
    mesh = esi("2312") + "Exec   : blockMesh\n\nCreating block mesh\n\nEnd\n\n"
    text = mesh + _rebanner(body, esi("2406"))
    read_, at = forks.banners(text)
    assert at == 1 and [b.program for b in read_] == ["blockMesh", "icoFoam"]
    line = forks.sections_line(text)
    assert "icoFoam" in line and "v2312" in line and line.endswith("OpenFOAM v2406 (ESI).")


def test_the_section_cut_and_the_banner_judged_are_one_rule(monkeypatch):
    """Which `Exec :` line is the solver section judged is decided once
    (`solvers.judged_exec`): the cut `log.by_content` makes and the banner `banners` names
    follow the same answer, whatever it is."""
    from courant.case import solvers
    from courant.cli.tail import solver_section

    body = _corpus_text()
    mesh = esi("2312") + "Exec   : blockMesh\n\nCreating block mesh\n\nEnd\n\n"
    post = esi("2406") + "Exec   : icoFoam -postProcess\n\nEnd\n"
    for text in (_restart("2312", "2406"), mesh + _rebanner(body, esi("2406")),
                 _rebanner(body, esi("2312")) + post):
        at = solvers.judged_exec(solvers.exec_lines(text))
        assert forks.banners(text)[1] == at
        cut = solver_section(text)
        assert cut is not None and len(solvers.exec_lines(text[:cut[0]])) == at
    monkeypatch.setattr(solvers, "judged_exec", lambda execs: 0)
    text = _restart("2312", "2406")
    assert forks.banners(text)[1] == 0
    assert solver_section(text)[0] == 0


def test_banners_that_agree_change_nothing():
    text = _restart("2406", "2406")
    assert forks.read(text, section=True) == forks.read(text)
    assert forks.sections_line(text) is None
    one = _corpus_text()
    assert forks.read(one, section=True) == forks.read(one)
    assert forks.sections_line(one) is None


@pytest.mark.usefixtures("checks_as_080")
def test_the_verdict_names_the_banner_that_decided(tmp_path):
    """A case directory (`courant verify <case>`): under `next` the log is cut to the solver
    section judged (`log.by_content`), its banner's pair is read, and the verdict names every
    banner the log held and the one that decided."""
    case = _fixture_case(tmp_path, "esi-v2406")
    log = case / "log.icoFoam"
    log.write_text(_rebanner(_corpus_text(), esi("2312")) + log.read_text())
    nxt = verify_path(case, checks="next")
    assert (nxt.run.fork, nxt.run.solver_version, nxt.run.tier) == ("esi", "v2406", 1)
    said = [s for s in nxt.not_assessed if "banners" in s]
    assert len(said) == 1 and "v2312" in said[0] and "v2406" in said[0] and "icoFoam" in said[0]
    assert sentences.cause_of(said[0]) == "fork"
    default = verify_path(case)
    assert (default.run.fork, default.run.solver_version) == ("esi", "v2312")
    assert not [s for s in default.not_assessed if "banners" in s]


@pytest.mark.usefixtures("checks_as_080")
def test_a_log_file_of_several_installs_is_not_accepted(tmp_path):
    """The same log given as the file is judged whole, both installs' output: no pair is read,
    so the accept is withheld (VER-5.18), and the verdict says which banners it held."""
    log = _write(tmp_path, _restart("2312", "2406"))
    nxt = verify_path(log, checks="next")
    assert (nxt.run.fork, nxt.run.solver_version, nxt.run.tier) == (None, None, None)
    assert (nxt.verdict, nxt.rule) == ("insufficient", "VER-5.18")
    said = [s for s in nxt.not_assessed if "banners" in s]
    assert len(said) == 1 and "v2312" in said[0] and "v2406" in said[0]
    default = verify_path(log)
    assert (default.run.fork, default.run.solver_version) == ("esi", "v2312")
    assert not [s for s in default.not_assessed if "banners" in s]


# ---------------------------------------------------------------- tier 3, said so
@pytest.mark.parametrize("banner", [foundation("dev", build="dev-2f1a2c9b3e7d"),
                                    esi("2112")], ids=["foundation-dev", "esi-v2112"])
@pytest.mark.usefixtures("checks_as_080")
def test_tier_3_is_said_not_supported(tmp_path, banner):
    log = _write(tmp_path, _rebanner(_corpus_text(), banner))
    nxt = verify_path(log, checks="next")
    assert nxt.run.tier == 3
    assert (nxt.verdict, nxt.rule) == ("insufficient", "VER-5.10")
    seen = forks.SolverVersion(nxt.run.fork, nxt.run.solver_version, forks.LOG_BANNER)
    line = forks.not_checked(seen, tiered=True)
    assert line in nxt.not_assessed and "not support" in line
    assert sentences.cause_of(line) == "fork"
    default = verify_path(log)
    assert forks.not_checked(seen) in default.not_assessed
    assert line not in default.not_assessed
    assert default.run.tier is None


def test_tier_2_keeps_its_line():
    seen = forks.SolverVersion("esi", "v2412", forks.LOG_BANNER)
    assert forks.not_checked(seen, tiered=True) == forks.not_checked(seen)


# ---------------------------------------------------------------- the policy
@pytest.mark.parametrize("verdict, rule, measured, tier, out", [
    ("TRUSTWORTHY", "VER-5.6", None, 2, ("NOT_ASSESSABLE", "VER-5.10")),
    ("TRUSTWORTHY", "VER-5.6", None, 3, ("NOT_ASSESSABLE", "VER-5.10")),
    ("TRUSTWORTHY", "VER-5.6", False, None, ("NOT_ASSESSABLE", "VER-5.10")),
    ("TRUSTWORTHY", "VER-5.6", True, 1, ("TRUSTWORTHY", "VER-5.6")),
    ("TRUSTWORTHY", "VER-5.6", None, None, ("TRUSTWORTHY", "VER-5.6")),
    ("UNTRUSTWORTHY", "VER-5.3", False, 3, ("UNTRUSTWORTHY", "VER-5.3")),
    ("UNTRUSTWORTHY", "VER-5.7", False, 2, ("UNTRUSTWORTHY", "VER-5.7")),
    ("NOT_ASSESSABLE", "VER-5.16", False, 2, ("NOT_ASSESSABLE", "VER-5.16")),
])
def test_apply_version_reads_the_tier(verdict, rule, measured, tier, out):
    assert policy.apply_version(verdict, rule, measured, tier=tier) == out


# ---------------------------------------------------------------- the real fixtures
def _solver_logs() -> list[tuple[Path, dict]]:
    out = []
    for prov in sorted(FIXTURES.glob("*/*/provenance.json")):
        meta = json.loads(prov.read_text())
        out += [(p, meta) for p in sorted(prov.parent.glob("log.*.gz"))
                if p.name != "log.blockMesh.gz"]
    return out


def test_every_fixture_log_reads_its_pair_and_tier():
    logs = _solver_logs()
    assert len({log.parent for log, _ in logs}) == 72             # 6 versions x 12 runs
    tiers = {}
    for log, meta in logs:
        seen = forks.read(gzip.decompress(log.read_bytes()).decode("utf-8", "replace"),
                          section=True)
        assert (seen.fork, seen.version) == (meta["fork"], meta["solver_version"]), log
        tiers[meta["version"]] = seen.tier
    # T-FORK-FIX-2 (30 Nov 2026) added ESI v2412 and v2512: read, not yet measured, so tier 2
    assert tiers == {"esi-v2406": 1, "esi-v2412": 2, "esi-v2512": 2, "esi-v2606": 2,
                     "foundation-10": 2, "foundation-14": 2}


def _fixture_case(tmp_path: Path, version: str, run: str = "laminar_cavity__healthy") -> Path:
    src = FIXTURES / version / run
    case = tmp_path / version
    case.mkdir()
    with tarfile.open(src / "inputs.tar.gz") as tar:
        tar.extractall(case, filter="data")
    for log in src.glob("log.*.gz"):
        (case / log.name[:-3]).write_bytes(gzip.decompress(log.read_bytes()))
    return case


def _end_time(case: Path) -> float:
    for line in (case / "system" / "controlDict").read_text().splitlines():
        if line.split() and line.split()[0] == "endTime":
            return float(line.split()[1].rstrip(";"))
    raise AssertionError("no endTime")


@pytest.mark.parametrize("version", ["esi-v2606", "foundation-10"])
def test_a_nonconforming_tier_2_fixture_is_rejected(tmp_path, version):
    """R-VER-1's proof: on a tier 2 pair a nonconformance (VER-5.7, a comparison of files that
    needs no measured rate) rejects in both modes; the conforming specification leaves no accept
    under `next` (VER-5.10)."""
    case = _fixture_case(tmp_path, version)
    end = _end_time(case)

    def spec(value):
        path = tmp_path / f"spec-{value}.json"
        path.write_text(json.dumps({"schema": "courant.spec/1", "items": [
            {"name": "end time", "file": "system/controlDict", "key": "endTime", "value": value}]}))
        return path

    for mode in ("default", "next"):
        v = verify_path(case, spec=spec(end * 3), checks=mode)
        assert (v.verdict, v.rule) == ("reject", "VER-5.7"), mode
    v = verify_path(case, spec=spec(end), checks="next")
    assert v.run.tier == 2
    assert v.verdict == "insufficient"
    assert v.rule == "VER-5.10"


# ---------------------------------------------------------------- behind its own switch
def test_the_switch_off_changes_nothing(tmp_path, monkeypatch):
    """With `verdict.tier` off, a `next` verdict of a several-banner log and of a tier 3 log is
    the one it was before this node: the first banner read, the interim lines, no tier."""
    several = _write(tmp_path, _restart("2312", "2406"), "log.restart")
    dev = _write(tmp_path, _rebanner(_corpus_text(), foundation("dev", build="dev-2f1a2c9b3e7d")),
                 "log.dev")
    real = checks.enabled
    monkeypatch.setattr(checks, "enabled", lambda name, mode="default":
                        False if name == checks.VERDICT_TIER else real(name, mode))
    off = verify_path(several, checks="next")
    assert (off.run.solver_version, off.run.tier) == ("v2312", None)
    assert not [s for s in off.not_assessed if "banners" in s]
    assert forks.read(_restart("2312", "2406"), section=False).version == "v2312"
    off = verify_path(dev, checks="next")
    seen = forks.SolverVersion("foundation", "dev", forks.LOG_BANNER)
    assert forks.not_checked(seen) in off.not_assessed
    assert forks.not_checked(seen, tiered=True) not in off.not_assessed
