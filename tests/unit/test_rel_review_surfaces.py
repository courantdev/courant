"""T-REL-REVIEW, the surfaces squad (TRD GATE-21, GATE-22 and VER-10 as amended 3 Dec 2026; MCP-3,
MCP-8, REC-3): the review's findings surfaces-1 to surfaces-6 and policy-2, each held by a test
that failed before its fix.

- surfaces-1: on a set of runs, two runs whose outputs would share a name (`x.log`, `x.log.gz`, a
  directory `x`) each keep their own pack, record and report, and `courant.gate/1` names each
  run's own pack.
- surfaces-2: the MCP `verify_run` refuses `spec_sha256` without `spec`, as the CLI does.
- surfaces-3: a NUL byte in a path given to an MCP tool is a stated refusal, not an internal error.
- surfaces-4: a record nested past the JSON parser's depth is skipped by `courant history` and a
  stated mismatch for `--check-record`.
- surfaces-5: in `tests/unit/test_exit_codes.py` (`courant verify` and `courant precheck` with no
  argument are 64).
- surfaces-6: in `tests/unit/test_gate_document.py` (each run's object in `courant.gate/1` is
  closed).
- policy-2: `insufficient_tier2` counts only the tier 2 runs insufficient because the pair is not
  measured; a truncated tier 2 log is `insufficient`.
"""

from __future__ import annotations

import gzip
import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from courant.cli.main import app

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "tests" / "fixtures" / "real_openfoam"
GOOD = REAL / "cavity_converged.log"           # accept
BAD = REAL / "cavity_cfl_diverged.log"         # reject
CASE = REAL / "cavity_extreme_aspect_ratio"    # a case directory with its solver log


def _cli(*args):
    return CliRunner().invoke(app, [str(a) for a in args])


# ---------------------------------------------------------------- surfaces-1: unique output names
def test_output_names_are_unique_and_kept_where_nothing_collides(tmp_path):
    from courant.gate.run import output_name, output_names

    runs = [("runs/x.log.gz", tmp_path / "runs/x.log.gz"), ("runs/x", tmp_path / "runs/x"),
            ("runs/x.log", tmp_path / "runs/x.log"), ("runs/X.log", tmp_path / "runs/X.log"),
            ("runs/x-2.log", tmp_path / "runs/x-2.log"), ("runs/y.log", tmp_path / "runs/y.log")]
    names = output_names(runs)
    # x, X (one name on a macOS disk): the first by label ("runs/X.log" sorts first) keeps it,
    # the others get the next suffix no run has (x-2 is another run's own name)
    assert names == {tmp_path / "runs/X.log": "runs__X",
                     tmp_path / "runs/x": "runs__x-3",
                     tmp_path / "runs/x.log": "runs__x-4",
                     tmp_path / "runs/x.log.gz": "runs__x-5",
                     tmp_path / "runs/x-2.log": "runs__x-2",
                     tmp_path / "runs/y.log": "runs__y"}
    assert len({n.casefold() for n in names.values()}) == len(runs)
    # the order the runs are given in changes nothing
    assert output_names(reversed(runs)) == names
    # a set with no collision keeps every run's `output_name`
    alone = [(label, t) for label, t in runs if label in ("runs/x.log", "runs/y.log")]
    assert output_names(alone) == {t: output_name(label, t) for label, t in alone}


def _log_pair(tmp_path: Path) -> Path:
    """runs/x.log (accept) and runs/x.log.gz (reject): both named `runs__x` before the fix."""
    runs = tmp_path / "col" / "runs"
    runs.mkdir(parents=True)
    shutil.copy(GOOD, runs / "x.log")
    (runs / "x.log.gz").write_bytes(gzip.compress(BAD.read_bytes()))
    return tmp_path / "col"


def _dir_and_log(tmp_path: Path) -> Path:
    """runs/x, a case directory whose solver log is the reject, and runs/x.log (accept)."""
    runs = tmp_path / "col" / "runs"
    runs.mkdir(parents=True)
    shutil.copytree(CASE, runs / "x")
    (runs / "x" / "log.icoFoam.gz").write_bytes(gzip.compress(BAD.read_bytes()))
    shutil.copy(GOOD, runs / "x.log")
    return tmp_path / "col"


def _verdicts(out: Path) -> dict[str, str]:
    """{the run's target name: its verdict}, from each record and from each pack, which must say
    the same; and every report present, one per record."""
    from courant.verify.verdict2 import load_verdict

    records = {p.stem: json.loads(p.read_text()) for p in (out / "rec").glob("*.json")}
    packs = {p.name: json.loads((p / "verdict.json").read_text())
             for p in (out / "packs").iterdir()}
    reports = {p.stem for p in (out / "html").glob("*.html")}
    assert set(records) == set(packs) == reports, (records.keys(), packs.keys(), reports)
    got = {}
    for name, rec in records.items():
        verdict = load_verdict(rec["verdict"]).verdict
        assert packs[name]["verdict"] == verdict, name
        got[rec["target"]["name"]] = verdict
    return got


@pytest.mark.parametrize("layout", [_log_pair, _dir_and_log], ids=["x.log+x.log.gz", "x+x.log"])
def test_verify_batch_keeps_each_runs_outputs(tmp_path, layout):
    col = layout(tmp_path)
    out = tmp_path / "out"
    res = _cli("verify", "--batch", col, "--no-cache", "--pack", out / "packs", "--record",
               out / "rec", "--html", out / "html")
    assert res.exit_code == 2, res.output
    got = _verdicts(out)
    if layout is _log_pair:
        assert got == {"x.log": "accept", "x.log.gz": "reject"}
        assert {p.name for p in (out / "packs").iterdir()} == {"runs__x", "runs__x-2"}
    else:
        assert got == {"x": "reject", "x.log": "accept"}


@pytest.mark.parametrize("layout", [_log_pair, _dir_and_log], ids=["x.log+x.log.gz", "x+x.log"])
def test_gate_names_each_runs_own_pack(tmp_path, layout):
    col = layout(tmp_path)
    out = tmp_path / "out"
    res = _cli("gate", "--root", col, "--paths", "runs/*", "--pack", out / "packs", "--record",
               out / "rec", "--html", out / "html", "--json")
    assert res.exit_code == 1, res.output
    doc = json.loads(res.stdout)
    packs = [r["pack"] for r in doc["runs"]]
    assert len(set(packs)) == len(packs) == 2, packs
    for run in doc["runs"]:                       # each row's pack holds that row's own verdict
        pack = json.loads((out / "packs" / run["pack"] / "verdict.json").read_text())
        assert pack["verdict"] == run["verdict"], run
        assert (out / "rec" / f"{run['pack']}.json").is_file()
        assert (out / "html" / f"{run['pack']}.html").is_file()
    assert set(_verdicts(out).values()) == {"accept", "reject"}


# ---------------------------------------------------------------- surfaces-2: spec_sha256 alone
@pytest.mark.parametrize("sha", ["a" * 64, "zz"])
def test_mcp_verify_run_refuses_a_lock_without_its_specification(tmp_path, sha):
    from courant.mcp import tools

    shutil.copy(GOOD, tmp_path / "x.log")
    with pytest.raises(tools.Refused, match="spec_sha256 needs spec"):
        tools.verify_run(str(tmp_path / "x.log"), spec_sha256=sha,
                         confine=tools.Confinement([tmp_path]))
    assert _cli("verify", tmp_path / "x.log", "--spec-sha256", sha).exit_code == 4    # as the CLI


# ---------------------------------------------------------------- surfaces-3: a NUL in a path
def test_a_nul_in_any_path_is_a_stated_refusal(tmp_path):
    from courant.mcp import tools

    shutil.copytree(CASE, tmp_path / "case")
    case, nul = str(tmp_path / "case"), str(tmp_path / "ca\x00se")
    confine = tools.Confinement([tmp_path])
    calls = [lambda: tools.verify_run(nul, confine=confine),
             lambda: tools.verify_run(case, spec=nul, confine=confine),
             lambda: tools.verify_run(case, log=nul, confine=confine),
             lambda: tools.verify_run(case, case_json=nul, confine=confine),
             lambda: tools.score_agent_output(nul, nul, confine=confine),
             lambda: tools.check_convergence(nul, confine=confine),
             lambda: tools.preflight(nul, confine=confine),
             lambda: tools.spec_check(nul, confine=confine),
             lambda: tools.draft_spec(nul, confine=confine)]
    for call in calls:
        with pytest.raises(tools.OutsideRoot, match="not a path: it holds a NUL byte") as got:
            call()
        assert "\x00" not in str(got.value)                    # shown inert, as `'\x00'`


# ---------------------------------------------------------------- surfaces-4: a deep record
DEEP = ('{"schema":"courant.record/1","x":' + "[" * 100_000 + "]" * 100_000 + "}").encode()


def test_a_deeply_nested_record_is_skipped_and_refused(tmp_path):
    from courant.record import RecordError, read_record
    from courant.record.history import find

    hist = tmp_path / "hist"
    hist.mkdir()
    shutil.copy(GOOD, tmp_path / "x.log")
    assert _cli("verify", tmp_path / "x.log", "--record", hist / "x.json").exit_code == 0
    (hist / "deep.json").write_bytes(DEEP)

    entries, skipped = find([hist])
    assert [e.record.name for e in entries] == ["x.json"]
    assert [(s.path.name, "nested too deeply" in s.reason) for s in skipped] == [("deep.json", True)]
    res = _cli("history", hist)
    assert res.exit_code == 0 and "internal error" not in res.output, res.output

    with pytest.raises(RecordError, match="nested too deeply"):
        read_record(hist / "deep.json")
    res = _cli("verify", "--check-record", hist / "deep.json", "--root", tmp_path)
    assert res.exit_code == 5 and "nested too deeply" in res.output, res.output


# ---------------------------------------------------------------- policy-2: the tier 2 count
def test_a_truncated_tier2_log_is_insufficient_not_insufficient_tier2(tmp_path):
    """Two logs of the tier 2 ESI pair (the newest ESI pair in `forks.TIER_2`, v2306 since 1.1.0
    moved v2412 to tier 1; read and not measured): the whole healthy log is insufficient because
    the pair is not measured (VER-5.10, `insufficient_tier2`); its first half is insufficient
    because the log was cut short (VER-5.16), so it is counted in `insufficient`."""
    from courant import forks
    from courant.gate.config import GateConfig, RunGroup
    from courant.gate.run import document, run_gate

    pair = max((p for p in forks.TIER_2 if p.fork == "esi"), key=lambda p: p.version)
    text = GOOD.read_text()
    assert "2406" in text
    tier2 = text.replace("2406", pair.version.removeprefix("v"))
    runs = tmp_path / "g" / "runs"
    runs.mkdir(parents=True)
    (runs / "whole.log").write_text(tier2)
    (runs / "cut.log").write_text(tier2[: len(tier2) // 2])
    result = run_gate(tmp_path / "g", GateConfig(runs=(RunGroup(paths=("runs/*.log",)),)))
    by_run = {r.run: r for r in result.rows}
    whole, cut = by_run["runs/whole.log"], by_run["runs/cut.log"]
    assert (whole.verdict, whole.tier, whole.rule) == ("insufficient", 2, "VER-5.10")
    assert (cut.verdict, cut.tier, cut.rule) == ("insufficient", 2, "VER-5.16")
    assert "insufficient.unsupported_version" not in cut.reasons
    assert document(result)["counts"] == {"accept": 0, "reject": 0, "insufficient": 1,
                                          "insufficient_tier2": 1, "unjudged": 0, "total": 2}
    from courant.gate.run import count_of

    assert (count_of(whole), count_of(cut)) == ("insufficient_tier2", "insufficient")


# ---------------------------------------------------------------- surfaces-6: the tier's words
def test_the_gate_schema_says_what_the_default_writes():
    """The default states each run's tier (GATE-17 promoted `verdict.tier`); the schema said it
    was null under the default. Both copies of the schema are one file, and each run is closed."""
    from courant.gate.config import load_config
    from courant.gate.run import document, run_gate

    repo = ROOT / "tests" / "fixtures" / "gate-repo"
    data = ROOT / "courant" / "data" / "schemas" / "gate.1.json"
    registry = ROOT / "courant" / "schemas" / "gate.1.json"
    if registry.exists():   # the private schema registry; the public export carries data/ only
        assert data.read_bytes() == registry.read_bytes()
    items = json.loads(data.read_text())["properties"]["runs"]["items"]
    assert items["additionalProperties"] is False
    assert "GATE-17" not in items["properties"]["tier"]["description"]
    assert "--checks 0.8.0" in items["properties"]["tier"]["description"]
    doc = document(run_gate(repo, load_config(repo / "courant.toml")))
    assert {r["tier"] for r in doc["runs"]} == {1}
