"""TRD VER-24 (G-UNIT-LOGFIND, T-IN-LOGFIND): the solver log is found by what it holds, behind
`log.by_content`; `--log FILE` names it on every surface; `verify --batch`, `gate` and `precheck`
list the same runs.

Every layout is built from committed real solver output, renamed or concatenated, never a log
written to match a pattern: the case is `tests/fixtures/real_openfoam/cavity_extreme_aspect_ratio`
(a real icoFoam cavity, its deck and its own `log.icoFoam.gz`); the utilities' output is the
committed `log.blockMesh`, `cavity_checkmesh.log` and `log.transformPoints` of
`tests/fixtures/real_openfoam/`; the older solve of a restart is the corpus's
`icoFoam_cavity__cfl_blowup` log. No committed decomposePar or reconstructPar log exists, so the
scheduler file brackets the solve with the utilities that are committed (named in the node's
report).
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from courant.cli.tail import choose_log, find_log
from courant.verify import sentences, verify_path
from courant.verify.checks import LOG_BY_CONTENT, NEXT
from courant.verify.ingest import InputError

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "tests" / "fixtures" / "real_openfoam"
CASE = REAL / "cavity_extreme_aspect_ratio"
SOLVER = gzip.decompress((CASE / "log.icoFoam.gz").read_bytes()).decode()
BLOCKMESH = (REAL / "binary_polymesh" / "cavity_2x3" / "ascii" / "log.blockMesh").read_text()
CHECKMESH = (REAL / "cavity_checkmesh.log").read_text()
TRANSFORM = (REAL / "binary_polymesh" / "cavity_2x3_scaled" / "binary" /
             "log.transformPoints").read_text()
OLDER = gzip.decompress((ROOT / "certification" / "corpus" /
                         "icoFoam_cavity__cfl_blowup.log.gz").read_bytes()).decode()

runner = CliRunner()


def _deck(dst: Path) -> Path:
    """The real case's deck, without its log."""
    shutil.copytree(CASE, dst, ignore=shutil.ignore_patterns("log.*"))
    return dst


def _case(dst: Path, name: str, text: str = SOLVER) -> Path:
    case = _deck(dst)
    log = case / name
    log.parent.mkdir(parents=True, exist_ok=True)
    if name.endswith(".gz"):
        log.write_bytes(gzip.compress(text.encode(), mtime=0))
    else:
        log.write_text(text)
    return case


def _doc(case: Path, checks: str = "next", **kw) -> dict:
    return json.loads(verify_path(case, checks=checks, **kw).to_json())


@pytest.fixture(scope="module")
def reference(tmp_path_factory) -> dict:
    """The real case judged on its own log under its own name, under `next`."""
    return _doc(_case(tmp_path_factory.mktemp("ref") / "cavity", "log.icoFoam"))


def _stopped(log: str) -> str:
    """The stop sentence's words up to what it says (`sentences.STOPPED`, TRD VER-40), naming
    `log`; with `log` "" the words before any log's name."""
    head = sentences.STOPPED.split("{how}")[0]
    return head.format(log=log) if log else head.split("{log}")[0]


def _as_reference(not_assessed: list[str], log: str) -> list[str]:
    """`not_assessed` with the stop sentence, which names the log the verdict read, naming the
    reference's `log.icoFoam` in its place. There is exactly one stop sentence and it names
    `log`, so one naming another log is not taken for the reference's."""
    own, ref = _stopped(log), _stopped("log.icoFoam")
    stops = [s for s in not_assessed if s.startswith(_stopped(""))]
    assert len(stops) == 1 and stops[0].startswith(own), (log, stops)
    return [ref + s[len(own):] if s.startswith(own) else s for s in not_assessed]


def _same_judgement(got: dict, ref: dict, log: str) -> None:
    """The verdict the solver's own log gets: everything but the manifest and the log notes
    (the stop sentence names `log`, the log read)."""
    for key in ("verdict", "rule", "grade", "reasons", "convergence", "stats", "basis",
                "probable_causes", "next_action", "advisories"):
        assert got[key] == ref[key], key
    for key in ("fork", "solver", "solver_version", "tier", "source"):
        assert got["run"][key] == ref["run"][key], key
    said = _as_reference(got["not_assessed"], log)
    assert [s for s in said if s in ref["not_assessed"]] == ref["not_assessed"]


def _paths(doc: dict) -> list[str]:
    return [f["path"] for f in doc["run"]["inputs"]]


def test_switch_registered_and_on_by_default_from_1_0_0():
    """Behind `--checks next` until 1.0.0 promoted it (GATE-17); off under `--checks 0.8.0`."""
    from courant.verify.checks import PROMOTED, enabled

    assert LOG_BY_CONTENT == "log.by_content" and LOG_BY_CONTENT not in NEXT
    assert PROMOTED[LOG_BY_CONTENT] == "1.0.0" and enabled(LOG_BY_CONTENT)
    assert not enabled(LOG_BY_CONTENT, "0.8.0")


# ---------------------------------------------------------------- the layouts
def _found_by_content(tmp_path, reference, name):
    """`slurm-4711.out`, `job.o4711`, `logs/solve.txt`, `run1.gz`: found under `next`, judged as
    the solver's own log is, and named in the manifest. Under the default: no solver log, as
    before."""
    case = _case(tmp_path / "cavity", name)
    with pytest.raises(InputError, match="no solver log"):
        verify_path(case)
    assert find_log(case) is None
    assert find_log(case, checks="next", finished=True) == case / name
    doc = _doc(case)
    _same_judgement(doc, reference, name)
    assert name in _paths(doc)


@pytest.mark.usefixtures("checks_as_080")
def test_slurm_out(tmp_path, reference):
    _found_by_content(tmp_path, reference, "slurm-4711.out")


@pytest.mark.usefixtures("checks_as_080")
def test_pbs_output(tmp_path, reference):
    _found_by_content(tmp_path, reference, "job.o4711")


@pytest.mark.usefixtures("checks_as_080")
def test_logs_subdirectory(tmp_path, reference):
    _found_by_content(tmp_path, reference, "logs/solve.txt")


@pytest.mark.usefixtures("checks_as_080")
def test_gzipped_unnamed(tmp_path, reference):
    _found_by_content(tmp_path, reference, "run1.gz")


def test_gzipped_twin_not_read(tmp_path):
    """A `.gz` beside its own plain file is that file's copy: the plain one is judged."""
    case = _case(tmp_path / "cavity", "slurm-4711.out")
    (case / "slurm-4711.out.gz").write_bytes(gzip.compress(OLDER.encode(), mtime=0))
    os.utime(case / "slurm-4711.out", (1_000, 1_000))
    choice = choose_log(case, checks="next", finished=True)
    assert choice.log == case / "slurm-4711.out" and choice.passed_over == ()


def test_combined_scheduler_file(tmp_path, reference):
    """blockMesh's, checkMesh's, the solver's and transformPoints' output in one scheduler file:
    judged on the solver's section, so its verdict is the solver log's alone."""
    combined = BLOCKMESH + CHECKMESH + SOLVER + TRANSFORM
    case = _case(tmp_path / "cavity", "slurm-4711.out", combined)
    from courant.cli.tail import solver_section

    start, end, programs = solver_section(combined)
    assert combined[start:end] == SOLVER
    assert programs == ("blockMesh", "checkMesh", "icoFoam", "transformPoints")
    doc = _doc(case)
    _same_judgement(doc, reference, "slurm-4711.out")
    said = [s for s in _as_reference(doc["not_assessed"], "slurm-4711.out")
            if s not in reference["not_assessed"]]
    assert len(said) == 1 and "slurm-4711.out" in said[0] and "icoFoam" in said[0], said
    line = combined[:start].count("\n") + 1
    assert f"line {line}" in said[0], said


@pytest.mark.usefixtures("checks_as_080")
def test_section_not_cut_by_default(tmp_path):
    """Under the default a log named as before is read whole, whatever it holds."""
    combined = BLOCKMESH + SOLVER + TRANSFORM
    case = _case(tmp_path / "cavity", "log.run", combined)
    from courant.verify.ingest import from_path

    assert from_path(case).log_text == combined
    assert from_path(case, checks="next").log_text == SOLVER


def test_single_application_log_not_cut():
    from courant.cli.tail import solver_section

    assert solver_section(SOLVER) is None
    assert solver_section(BLOCKMESH + CHECKMESH) is None          # no solver: nothing to cut to


@pytest.mark.usefixtures("checks_as_080")
def test_restart_two_logs(tmp_path):
    """Two solver logs of one case: the newer is judged, the older named as passed over."""
    case = _case(tmp_path / "cavity", "slurm-4712.out")
    (case / "log.icoFoam").write_text(OLDER)
    os.utime(case / "log.icoFoam", (1_000, 1_000))
    os.utime(case / "slurm-4712.out", (2_000, 2_000))
    choice = choose_log(case, checks="next", finished=True)
    assert choice.log == case / "slurm-4712.out"
    assert choice.passed_over == (case / "log.icoFoam",)
    doc = _doc(case)
    assert "slurm-4712.out" in _paths(doc)
    said = [s for s in doc["not_assessed"] if "passed over" in s]
    assert len(said) == 1 and "log.icoFoam" in said[0], doc["not_assessed"]
    # The default ranks only `log.icoFoam`, as before, and names nothing.
    default = choose_log(case, finished=True)
    assert default.log == case / "log.icoFoam" and default.passed_over == ()


def test_utility_logs_are_not_passed_over(tmp_path):
    case = _case(tmp_path / "cavity", "slurm-4711.out")
    (case / "mesh.out").write_text(BLOCKMESH)
    os.utime(case / "slurm-4711.out", (1_000, 1_000))
    choice = choose_log(case, checks="next", finished=True)
    assert choice.log == case / "slurm-4711.out" and choice.passed_over == ()


# ---------------------------------------------------------------- what is read, and how far
def test_banner_past_4_mib_is_not_read(tmp_path):
    """A banner past the first `forks.BANNER_SCAN` characters is never looked for; one behind a
    1 MiB preamble is found."""
    from courant import forks

    line = "module load openfoam/2406 # cluster notice\n"
    deep = line * (forks.BANNER_SCAN // len(line) + 1)
    case = _case(tmp_path / "far", "slurm-1.out", deep + SOLVER)
    assert find_log(case, checks="next", finished=True) is None
    near = line * ((1 << 20) // len(line))
    case = _case(tmp_path / "near", "slurm-1.out", near + SOLVER)
    assert find_log(case, checks="next", finished=True) == case / "slurm-1.out"


def test_fifo_in_case_root_is_not_opened(tmp_path):
    case = _case(tmp_path / "cavity", "slurm-4711.out")
    os.mkfifo(case / "pipe")
    assert find_log(case, checks="next", finished=True) == case / "slurm-4711.out"


@pytest.mark.usefixtures("checks_as_080")
def test_every_file_read_for_a_banner_is_listed(tmp_path):
    """VER-14, read means listed: a file of the case root read for a banner is in the manifest
    under `next` whether or not it holds one; by default it is not read, so not listed."""
    case = _case(tmp_path / "cavity", "log.icoFoam")
    (case / "README.txt").write_text("how to run this case\n")
    assert {"README.txt", "log.icoFoam"} <= set(_paths(_doc(case)))
    assert "README.txt" not in _paths(_doc(case, checks="default"))


def test_a_log_given_as_the_path_is_read_whole(tmp_path):
    """The section is a case directory's log's; a log given as the path is read whole (closing a
    log's sections is P-LOG-SECTIONS', `log.central_courant`)."""
    from courant.verify.ingest import from_path

    log = tmp_path / "scheduler.log"
    log.write_text(BLOCKMESH + SOLVER + TRANSFORM)
    assert from_path(log, checks="next").log_text == BLOCKMESH + SOLVER + TRANSFORM


# ---------------------------------------------------------------- one discovery
def _three_cases(tmp_path: Path) -> tuple[Path, Path]:
    """A repository root and its `runs/`: named logs, a scheduler file, a `logs/` directory."""
    root = tmp_path / "repo"
    runs = root / "runs"
    _case(runs / "named", "log.icoFoam")
    _case(runs / "scheduler", "slurm-4711.out", BLOCKMESH + SOLVER + TRANSFORM)
    _case(runs / "logsdir", "logs/solve.txt")
    return root, runs


@pytest.mark.usefixtures("checks_as_080")
def test_gate_and_batch_list_the_same_runs(tmp_path):
    """`verify --batch` (`discover`), `precheck` (`runs_under`) and `gate` (`_targets`) list the
    same three runs in one directory under `log.by_content`."""
    from courant.gate.config import make_group
    from courant.gate.run import _targets
    from courant.verify.batch import discover, runs_under, verify_batch

    root, runs = _three_cases(tmp_path)
    want = sorted(runs / n for n in ("logsdir", "named", "scheduler"))
    assert sorted(t for t, _ in discover(runs, checks="next")) == want
    assert sorted(t for t, _ in runs_under(runs, checks="next")) == want
    found, problems = _targets(root, make_group(["runs"]), checks="next")
    assert problems == [] and sorted(t for _, t, _ in found) == want
    found, problems = _targets(root, make_group(["runs/*"]), checks="next")
    assert problems == [] and sorted(t for _, t, _ in found) == want
    done = verify_batch(runs, checks="next")
    assert [e for _, _, e in done.results] == [None, None, None]
    # Under the default only the case with a `log.*` is a run, as before.
    assert [t for t, _ in discover(runs)] == [runs / "named"]


def test_a_directory_of_loose_logs_stays_a_directory_of_runs(tmp_path):
    """A directory of `*.log.gz` runs with sidecars (the corpus's shape) holds banners and is not
    a case: each log stays its own run."""
    from courant.verify.batch import discover

    d = tmp_path / "corpus"
    d.mkdir()
    for name in ("icoFoam_cavity__healthy", "icoFoam_cavity__cfl_blowup"):
        for suffix in (".log.gz", ".case.json"):
            shutil.copy(ROOT / "certification" / "corpus" / (name + suffix), d)
    assert discover(d, checks="next") == discover(d)
    assert len(discover(d)) == 2


@pytest.mark.usefixtures("checks_as_080")
def test_case_subdirectories_are_not_runs(tmp_path):
    """A case's `logs/` and the directories its readers read are the case's, never runs."""
    from courant.verify.batch import discover

    _, runs = _three_cases(tmp_path)
    (runs / "named" / "0" / "slurm.out").write_text(SOLVER)
    found = [t for t, _ in discover(runs, checks="next")]
    assert runs / "logsdir" / "logs" not in found and runs / "named" / "0" not in found


# ---------------------------------------------------------------- the message
def test_no_solver_log_message(tmp_path):
    """The message lists what was looked for and names `--log`."""
    case = _deck(tmp_path / "cavity")
    with pytest.raises(InputError) as default:
        verify_path(case)
    said = str(default.value)
    assert said.startswith("no solver log (log.<solver>) found in")
    assert "log.*" in said and "*.log" in said and "--log FILE" in said
    with pytest.raises(InputError) as nxt:
        verify_path(case, checks="next")
    said = str(nxt.value)
    assert "logs/" in said and "4 MiB" in said and "--log FILE" in said


def test_only_utility_logs_message_kept(tmp_path):
    case = _deck(tmp_path / "cavity")
    (case / "log.blockMesh").write_text(BLOCKMESH)
    with pytest.raises(InputError, match=r"no solver log .*only utility logs \(log\.blockMesh\)"
                       r".*--log FILE"):
        verify_path(case)


# ---------------------------------------------------------------- --log on every surface
@pytest.fixture
def outside(tmp_path) -> tuple[Path, Path]:
    """A case with no log in it, and its solver's log beside it, outside the case directory."""
    case = _deck(tmp_path / "repo" / "cavity")
    log = tmp_path / "repo" / "out" / "slurm-4711.out"
    log.parent.mkdir()
    log.write_text(SOLVER)
    return case, log


def test_log_argument_outside_the_case(outside, reference):
    case, log = outside
    doc = _doc(case, log=log)
    _same_judgement(doc, reference, "../out/slurm-4711.out")
    assert "../out/slurm-4711.out" in _paths(doc)
    default = _doc(case, checks="default", log=log)
    assert default["verdict"] == "accept"


def test_log_argument_is_cut_under_next(tmp_path, reference):
    case = _deck(tmp_path / "cavity")
    log = case / "scheduler.txt"
    log.write_text(BLOCKMESH + SOLVER + TRANSFORM)
    _same_judgement(_doc(case, log=log), reference, "scheduler.txt")


def test_log_argument_refused_for_a_log_path(outside):
    _, log = outside
    with pytest.raises(InputError, match="--log"):
        verify_path(log, log=log)


def test_log_flag_on_every_surface(outside, tmp_path):
    from courant.cli.main import app

    case, log = outside
    repo = case.parent
    # verify
    res = runner.invoke(app, ["verify", str(case), "--log", str(log), "--json"])
    assert res.exit_code == 0, res.output
    assert "../out/slurm-4711.out" in res.output
    res = runner.invoke(app, ["verify", str(case), "--log", str(tmp_path / "absent.out")])
    assert res.exit_code == 4, res.output
    # verify --batch (GATE-21): DIR is the one case, as precheck --log takes it; until
    # T-CLI-FLAGS this line held `--batch` with `--log` refused
    res = runner.invoke(app, ["verify", "--batch", str(case), "--log", str(log)])
    assert res.exit_code == 0, res.output
    res = runner.invoke(app, ["verify", "--batch", str(case), "--log", str(tmp_path / "x.out")])
    assert res.exit_code == 4 and "no such log file" in res.output, res.output
    # gate, by flag
    res = runner.invoke(app, ["gate", "--root", str(repo), "--paths", "cavity",
                              "--log", "out/slurm-4711.out"])
    assert res.exit_code == 0, res.output
    # gate, by courant.toml
    (repo / "courant.toml").write_text('[[run]]\npaths = ["cavity"]\nlog = "out/slurm-4711.out"\n')
    res = runner.invoke(app, ["gate", "--root", str(repo)])
    assert res.exit_code == 0, res.output
    (repo / "courant.toml").unlink()
    # gate: one log names one run
    (repo / "other").mkdir()
    res = runner.invoke(app, ["gate", "--root", str(repo), "--paths", "cavity,other",
                              "--log", "out/slurm-4711.out"])
    assert res.exit_code == 4 and "log" in res.output, res.output
    shutil.rmtree(repo / "other")
    # precheck
    archive = tmp_path / "pc.zip"
    res = runner.invoke(app, ["precheck", str(case), "--log", str(log), "-o", str(archive)])
    assert res.exit_code == 0 and archive.is_file(), res.output
    assert "accept" in res.output
    # preflight: no log is read before the solve; the flag is taken and the file must be there
    base = runner.invoke(app, ["preflight", str(case)])
    res = runner.invoke(app, ["preflight", str(case), "--log", str(log)])
    assert res.exit_code == base.exit_code and res.output == base.output
    res = runner.invoke(app, ["preflight", str(case), "--log", str(tmp_path / "absent.out")])
    assert res.exit_code == 4, res.output


def test_config_log_key(tmp_path):
    from courant.gate.config import ConfigError, load_config

    p = tmp_path / "courant.toml"
    p.write_text('[[run]]\npaths = ["cavity"]\nlog = "out/slurm-4711.out"\n')
    assert load_config(p).runs[0].log == "out/slurm-4711.out"
    p.write_text('[[run]]\npaths = ["cavity"]\nlog = 3\n')
    with pytest.raises(ConfigError, match="log"):
        load_config(p)


# ---------------------------------------------------------------- review of 3801c0ff
def test_a_case_whose_log_is_named_solver_dot_log_stays_a_case(tmp_path):
    """Review finding 1: an OpenFOAM case (`system/controlDict`) whose only log is
    `icoFoam.log` is a case for every surface under `next`, as the case reader takes it and as
    the default gate judged it; its log is never a bare-log run of its own."""
    from courant.gate.config import make_group
    from courant.gate.run import _targets
    from courant.verify.batch import discover, runs_under, verify_batch

    root = tmp_path / "repo"
    case = _case(root / "cases" / "caseA", "icoFoam.log")
    assert discover(root / "cases", checks="next") == [(case, None)]
    assert runs_under(case, checks="next") == [(case, None)]
    found, problems = _targets(root, make_group(["cases/*"]), checks="next")
    assert problems == [] and [t for _, t, _ in found] == [case]
    for where in (case, root / "cases"):
        done = verify_batch(where, checks="next")
        assert [t for t, _, _ in done.results] == [case]
        assert json.loads(done.results[0][1].to_json())["run"]["source"] == "case_dir"


def test_a_shared_logs_directory_does_not_make_a_directory_of_runs_a_case(tmp_path):
    """Review finding 2: `runs/` holding two decks with no log and `runs/logs/` with their two
    logs is a directory of runs (it is not an OpenFOAM case): each log stays a run, under `next`
    as by default, for `verify --batch`, `precheck` and `gate` alike."""
    from courant.gate.config import make_group
    from courant.gate.run import _targets
    from courant.verify.batch import discover, runs_under, verify_batch

    root = tmp_path / "repo"
    runs = root / "runs"
    _deck(runs / "caseA")
    _deck(runs / "caseB")
    (runs / "logs").mkdir()
    (runs / "logs" / "caseA.log").write_text(OLDER)
    (runs / "logs" / "caseB.log").write_text(SOLVER)
    want = [(runs / "logs" / "caseA.log", None), (runs / "logs" / "caseB.log", None)]
    assert discover(runs) == want
    assert discover(runs, checks="next") == want
    assert runs_under(runs, checks="next") == want
    found, problems = _targets(root, make_group(["runs"]), checks="next")
    assert problems == [] and [(t, c) for _, t, c in found] == want
    assert [t for t, _, _ in verify_batch(runs, checks="next").results] == [t for t, _ in want]


def test_gate_refuses_log_when_it_writes_packs(outside, tmp_path):
    """Review finding 3: a pack is re-checked from its case alone, which finds its log by itself,
    so a pack of a run judged on a named log would not re-check: `gate` refuses `log` with
    packs, as `verify` refuses `--log` with `--pack`."""
    from courant.cli.main import app

    case, _ = outside
    repo = case.parent
    res = runner.invoke(app, ["gate", "--root", str(repo), "--paths", "cavity",
                              "--log", "out/slurm-4711.out", "--packs-dir",
                              str(tmp_path / "packs")])
    assert res.exit_code == 4 and "log" in res.output and "pack" in res.output, res.output
    assert not (tmp_path / "packs").exists()


@pytest.mark.usefixtures("checks_as_080")
def test_gate_outputs_found_by_content(tmp_path):
    """Review finding 4: an `outputs` directory whose run holds its log by content is that run
    under `next` (`batch.run_at`, the one rule), as `verify --batch` finds it."""
    from courant.gate.config import make_group
    from courant.gate.run import _targets
    from courant.verify.batch import discover

    root = tmp_path / "repo"
    _deck(root / "cases" / "caseA")
    out = _case(root / "solver-output" / "caseA", "slurm-1.out")
    assert discover(root / "solver-output", checks="next") == [(out, None)]
    found, problems = _targets(root, make_group(["cases/*"], ["solver-output"]), checks="next")
    assert problems == [] and [(t, c) for _, t, c in found] == [(out, None)]
    found, problems = _targets(root, make_group(["cases/*"], ["solver-output"]))
    assert found == [] and [p.kind for p in problems] == ["no-output"]


def test_dot_files_and_courants_own_output_are_not_read_for_a_banner(tmp_path):
    """Review finding 5: a dot file (`.DS_Store`) and the file this process writes its output
    to (`courant verify --json > case/verdict.json`) are not read for a banner, so neither is
    listed and the case gives the same verdict bytes wherever its output goes."""
    case = _case(tmp_path / "cavity", "slurm-4711.out")
    plain = verify_path(case, checks="next").to_json()
    (case / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1" * 64)
    out = case / "verdict.json"
    saved = os.dup(1)
    docs = []
    try:
        for _ in range(2):
            fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
            os.dup2(fd, 1)
            os.close(fd)
            text = verify_path(case, checks="next").to_json()
            os.write(1, text.encode())
            docs.append(text)
    finally:
        os.dup2(saved, 1)
        os.close(saved)
    assert docs[0] == docs[1] == plain
    paths = _paths(json.loads(docs[0]))
    assert ".DS_Store" not in paths and "verdict.json" not in paths and "slurm-4711.out" in paths


def test_the_html_report_written_into_the_case_is_not_read_for_a_banner(tmp_path):
    """Review finding 5: `courant verify CASE --checks next --html CASE/report.html`, run twice,
    gives the same verdict: the report it writes is its own output, not an input."""
    from courant.cli.main import app

    case = _case(tmp_path / "cavity", "slurm-4711.out")
    args = ["verify", str(case), "--checks", "next", "--json", "--html", str(case / "report.html")]
    first, second = runner.invoke(app, args), runner.invoke(app, args)
    assert first.exit_code == second.exit_code == 0, first.output
    assert (case / "report.html").is_file()
    assert first.stdout == second.stdout and "report.html" not in first.stdout


def test_the_manifest_hash_is_streamed(tmp_path, monkeypatch):
    """Review finding 5: a listed file is hashed in pieces, never loaded whole."""
    import hashlib

    from courant.verify.schema import InputFile

    big = tmp_path / "mesh.msh"
    big.write_bytes(b"(0 \"Fluent mesh\")\n" * 200_000)
    want = hashlib.sha256(big.read_bytes()).hexdigest()

    def whole(self):
        raise AssertionError("read whole")

    monkeypatch.setattr(Path, "read_bytes", whole)
    got = InputFile.of(big, "mesh.msh")
    assert (got.sha256, got.bytes) == (want, big.stat().st_size)


def test_case_log_is_the_solver_section(tmp_path):
    """Review finding 6: the case's log as `courant spec init` and `courant spec check` read it
    (`fingerprint_items.case_log`) is the section `courant verify` judges, not the whole
    scheduler file."""
    from courant.spec.fingerprint_items import case_log

    case = _case(tmp_path / "cavity", "slurm-4711.out", BLOCKMESH + SOLVER + TRANSFORM)
    assert case_log(case) == SOLVER
    named = _case(tmp_path / "named", "log.icoFoam")
    assert case_log(named) == SOLVER
