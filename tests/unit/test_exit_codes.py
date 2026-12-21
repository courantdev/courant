"""T-EXIT-1 (TRD GATE-1, VER-10 as amended 27 Nov 2026; the 1.0.0 release spec R-CLI-1).

The exit codes of every `courant` command come from one module, `courant.cli.exits`, as two tables
frozen for 1.x: (a) a command that judges one run, (b) a command that judges many runs or applies
a rule, with each other visible command's own rows. A usage error is 64 on every command; `courant
mcp`'s start-up refusal is 4; every exit 4 prints one reason line; `courant explain exit` prints
both tables. A test per command per code, on committed real runs where the code is a verdict.
"""

from __future__ import annotations

import ast
import gzip
import shutil
import tomllib
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"
MONITORED = ROOT / "certification" / "monitored"
GATE_REPO = ROOT / "tests" / "fixtures" / "gate-repo"


def _app():
    from courant.cli.main import app

    return app


def _cli(*args, **kw):
    return CliRunner().invoke(_app(), [str(a) for a in args], **kw)


def _plain_log(tmp_path: Path, sid: str) -> Path:
    """A corpus log, un-gzipped: `watch` follows a growing text file."""
    out = tmp_path / f"{sid}.log"
    out.write_bytes(gzip.decompress((CORPUS / f"{sid}.log.gz").read_bytes()))
    return out


def _no_residuals(tmp_path: Path) -> Path:
    """A solver log that ran and printed nothing to judge by: insufficient, never accept."""
    log = tmp_path / "quiet" / "log.icoFoam"
    log.parent.mkdir()
    log.write_text("/*---------------------------------------------------------------------------*\\\n"
                   "Build  : v2406\nExec   : icoFoam\n\nStarting time loop\n\nEnd\n")
    return log


def _one_reason_line(res) -> None:
    """VER-10: every exit 4 prints one reason line on stderr."""
    lines = [ln for ln in res.stderr.splitlines() if ln.strip()]
    assert len(lines) == 1, res.stderr


# ------------------------------------------------------------------ the module and its tables
def test_the_module_holds_both_tables_and_the_usage_code():
    from courant.cli import exits

    assert exits.USAGE == 64
    assert (exits.ACCEPT, exits.REJECT, exits.INSUFFICIENT, exits.UNREADABLE, exits.MISMATCH) \
        == (0, 2, 3, 4, 5)
    assert (exits.GATE_PASS, exits.GATE_FAIL, exits.GATE_UNJUDGED) == (0, 1, 4)
    assert {r.code for r in exits.ONE_RUN} == {0, 2, 3, 4, 5}
    assert {r.table for r in exits.ONE_RUN} == {"a"} and {r.table for r in exits.MANY_RUNS} == {"b"}
    assert exits.rows() == exits.ONE_RUN + exits.MANY_RUNS + exits.EVERY_COMMAND
    # GATE-1: either verdict major's word gives the same code
    assert exits.BY_VERDICT == {"accept": 0, "reject": 2, "insufficient": 3,
                                "TRUSTWORTHY": 0, "NOT_TRUSTWORTHY": 2, "NOT_ASSESSABLE": 3}
    gate = {r.code for r in exits.MANY_RUNS if r.command == "gate"}
    assert gate == {0, 1, 4}


def _visible() -> list[tuple[str, ...]]:
    """Every visible command, groups' subcommands as (group, name)."""
    import typer

    out: list[tuple[str, ...]] = []
    for c in _app().registered_commands:
        if not c.hidden:
            out.append(((c.name or c.callback.__name__).replace("_", "-"),))
    for g in _app().registered_groups:
        if g.hidden:
            continue
        sub = typer.main.get_command(g.typer_instance)
        out += [(g.name, n) for n, cmd in sub.commands.items() if not cmd.hidden]
    return out


def test_every_visible_command_has_a_row():
    """R-CLI-1: every visible command (`demo`, `doctor`, `audit`, `update`, `test`, `spec hash`,
    `spec extract` included) has a row of its own, besides the rows that hold for every command."""
    from courant.cli import exits

    named = {r.command for r in exits.rows()}
    visible = [" ".join(c) for c in _visible()]
    assert {"verify", "gate", "spec hash", "spec extract", "test run", "demo", "update"} \
        <= set(visible)
    assert sorted(set(visible) - named) == []
    every = [r for r in exits.rows() if r.command == exits.EVERY]
    assert {r.code for r in every} == {exits.USAGE, exits.UNREADABLE, exits.INTERRUPTED}


# ------------------------------------------------------------------ table (a): one run
@pytest.mark.parametrize("code", [0, 2, 3, 4, 5])
def test_one_run_table_verify(tmp_path, code):
    log, cj = (CORPUS / "icoFoam_cavity__healthy.log.gz", CORPUS / "icoFoam_cavity__healthy.case.json")
    if code == 0:
        res = _cli("verify", log, "--case-json", cj)
    elif code == 2:
        res = _cli("verify", CORPUS / "icoFoam_cavity__cfl_blowup.log.gz",
                   "--case-json", CORPUS / "icoFoam_cavity__cfl_blowup.case.json")
    elif code == 3:
        res = _cli("verify", _no_residuals(tmp_path))
    elif code == 4:
        missing = tmp_path / "no" / "such" / "path"
        res = _cli("verify", missing)
        _one_reason_line(res)
        assert str(missing) in res.stderr                # "no such path" names the path
    else:
        shutil.copy(log, tmp_path)
        shutil.copy(cj, tmp_path)
        pack = tmp_path / "pack"
        made = _cli("verify", tmp_path / log.name, "--case-json", tmp_path / cj.name,
                    "--pack", pack)
        assert made.exit_code == 0, made.output
        (pack / "verdict.json").write_text("{}\n")       # tampered: it no longer re-derives
        res = _cli("verify", "--check-pack", pack, "--root", tmp_path)
    assert res.exit_code == code, res.output


@pytest.mark.parametrize("code", [0, 2, 3, 4])
def test_one_run_table_convergence(tmp_path, code):
    case = {0: MONITORED / "simpleFoam_pitzDaily__fixed_budget",       # PASS
            2: MONITORED / "simpleFoam_pitzDaily__shipped",            # FAIL: no fixed point
            3: MONITORED / "simpleFoam_pitzDaily__over_relaxation",    # NOT_ASSESSABLE
            4: tmp_path / "no" / "such" / "case"}[code]
    res = _cli("convergence", case)
    assert res.exit_code == code, res.output
    if code == 4:
        _one_reason_line(res)
        assert str(case) in res.stderr


@pytest.mark.parametrize("code", [0, 2, 3, 4])
def test_one_run_table_watch_at_its_end(tmp_path, code):
    log = {0: lambda: _plain_log(tmp_path, "icoFoam_cavity__healthy"),
           2: lambda: _plain_log(tmp_path, "icoFoam_cavity__cfl_blowup"),
           3: lambda: _no_residuals(tmp_path),
           4: lambda: tmp_path / "no" / "such" / "log"}[code]()
    res = _cli("watch", log, "--once")
    assert res.exit_code == code, res.output
    if code == 4:
        _one_reason_line(res)
        assert str(log) in res.stderr


def test_one_run_codes_are_the_module_s():
    """No command keeps a copy: the names the tests and the watcher read are the module's."""
    from courant.cli import exits
    from courant.cli.commands import convergence, preflight, verify
    from courant.gate import run
    from courant.live import watch
    from courant.verify import verdict2

    assert verify.EXIT is exits.BY_VERDICT and watch.EXIT is exits.BY_VERDICT
    assert verdict2.EXIT is exits.VERDICT_V2
    assert convergence.EXIT is exits.CONVERGENCE and preflight.EXIT is exits.PREFLIGHT
    assert (run.EXIT_PASS, run.EXIT_FAIL, run.EXIT_UNJUDGED) == \
        (exits.GATE_PASS, exits.GATE_FAIL, exits.GATE_UNJUDGED)
    assert (watch.EXIT_IDLE, watch.EXIT_FAILING) == (exits.INSUFFICIENT, exits.REJECT)


# ------------------------------------------------------------------ table (b): many runs, a rule
def _gate_env(monkeypatch):
    import os

    for k in list(os.environ):
        if k.startswith("COURANT_GATE_"):
            monkeypatch.delenv(k)


def test_gate_table(tmp_path, monkeypatch):
    """`gate`: 0 the check passes under fail-on, 1 a judged run fails it, 4 something could not
    be judged (on tests/fixtures/gate-repo/, whose check is meant to fail)."""
    _gate_env(monkeypatch)
    failing = tmp_path / "repo"
    shutil.copytree(GATE_REPO, failing)
    res = _cli("gate", "--root", failing)
    assert res.exit_code == 1, res.output

    passing = tmp_path / "pass"
    passing.mkdir()
    for ext in (".log.gz", ".case.json"):
        shutil.copy(GATE_REPO / "runs" / f"cavity_healthy{ext}", passing)
    res = _cli("gate", "--root", passing, "--paths", "*.log.gz")
    assert res.exit_code == 0, res.output

    res = _cli("gate", "--root", passing, "--paths", "nowhere/*.log.gz")
    assert res.exit_code == 4, res.output


def test_batch_worst_of(tmp_path):
    """`verify --batch`: the worst-of rule over table (a), stated in the table: reject, then
    insufficient, then unreadable, then accept; no run at all is 4."""
    from courant.cli import exits
    from courant.verify.batch import summarise

    w = exits.worst_of
    assert w([0, 0]) == 0 and w([0, 2, 3, 4]) == 2 and w([0, 3, 4]) == 3 and w([0, 4]) == 4
    assert w([]) == 4
    with pytest.raises(ValueError):
        w([5])
    assert "worst" in " ".join(r.meaning for r in exits.MANY_RUNS if r.command == "verify --batch")
    assert summarise([])[1] == 4

    runs = tmp_path / "runs"
    runs.mkdir()
    for sid in ("icoFoam_cavity__healthy", "icoFoam_cavity__cfl_blowup"):
        for ext in (".log.gz", ".case.json"):
            shutil.copy(CORPUS / f"{sid}{ext}", runs)
    assert _cli("verify", "--batch", runs, "--no-cache").exit_code == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert _cli("verify", "--batch", empty, "--no-cache").exit_code == 4


def _tamper(archive: Path, out: Path) -> None:
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "summary.md":
                data += b"\nedited\n"
            dst.writestr(info, data)


def test_precheck_codes(tmp_path):
    """`precheck`: 0 the archive was written whatever the verdicts in it, 4, and 5 from --check."""
    runs = tmp_path / "runs"
    runs.mkdir()
    for ext in (".log.gz", ".case.json"):                # a reject inside: still 0
        shutil.copy(CORPUS / f"icoFoam_cavity__cfl_blowup{ext}", runs)
    out = tmp_path / "pc.zip"
    res = _cli("precheck", runs, "-o", out)
    assert res.exit_code == 0 and out.is_file(), res.output
    assert _cli("precheck", "--check", out).exit_code == 0
    bad = tmp_path / "bad.zip"
    _tamper(out, bad)
    assert _cli("precheck", "--check", bad).exit_code == 5
    empty = tmp_path / "empty"
    empty.mkdir()
    res = _cli("precheck", empty, "-o", tmp_path / "x.zip")
    assert res.exit_code == 4
    _one_reason_line(res)


# ------------------------------------------------------------------ usage errors: 64 everywhere
@pytest.mark.parametrize("command", _visible(), ids=lambda c: " ".join(c))
def test_usage_error_is_64(command):
    """An unknown option is a usage error: 64 on every visible command, never 1 or 2 (0.8.0: 2,
    the code of reject), after click's own message."""
    res = _cli(*command, "--no-such-option")
    assert res.exit_code == 64, (command, res.exit_code, res.output)
    assert "No such option" in res.output


@pytest.mark.parametrize("args", [["--no-such-option"], ["no-such-command"], ["convergence"],
                                  ["spec", "hash"], ["verify", "--jobs", "zero"], [], ["spec"],
                                  ["verify"], ["precheck"]])
def test_other_usage_errors_are_64(args):
    """An unknown command, a missing argument, a value of the wrong type, and no command at all
    (the help is printed, as before): 64. `courant verify` and `courant precheck` take their
    argument as optional (`--batch`, `--check`), and with none of it are 64 too, as the frozen
    table says (VER-10 as amended 3 Dec 2026, T-REL-REVIEW surfaces-5; they were 4)."""
    res = _cli(*args)
    assert res.exit_code == 64, (args, res.output)


def test_an_internal_error_is_still_4_and_one_line(monkeypatch, capsys):
    """GATE-10 holds: a usage error is not an internal error, and an internal error is not 64."""
    from courant.converge import series

    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(series, "solver_from_log", boom)
    with pytest.raises(SystemExit) as stop:
        _app()(["convergence", str(CORPUS / "icoFoam_cavity__healthy.log.gz")])
    assert stop.value.code == 4
    err = capsys.readouterr().err
    assert "Traceback" not in err and "internal error" in err


# ------------------------------------------------------------------ courant mcp refuses with 4
def _home_inside(tmp_path, monkeypatch) -> None:
    home = tmp_path / "Users" / "me"
    home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(tmp_path / "Users")              # a directory that holds the home directory


def test_mcp_refusal_is_4(tmp_path, monkeypatch):
    _home_inside(tmp_path, monkeypatch)
    for args in (["mcp"], ["mcp", "--print-config"]):
        res = _cli(*args)
        assert res.exit_code == 4, res.output
        _one_reason_line(res)
        assert "--root" in res.stderr


def test_courant_mcp_refusal_is_4_and_its_usage_error_64(tmp_path, monkeypatch, capsys):
    import sys

    from courant.mcp import server

    _home_inside(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["courant-mcp"])
    with pytest.raises(SystemExit) as stop:
        server.main()
    assert stop.value.code == 4
    err = [ln for ln in capsys.readouterr().err.splitlines() if ln.strip()]
    assert len(err) == 1 and "--root" in err[0], err
    monkeypatch.setattr(sys, "argv", ["courant-mcp", "--no-such-option"])
    with pytest.raises(SystemExit) as stop:
        server.main()
    assert stop.value.code == 64


# ------------------------------------------------------------------ courant explain exit
def test_explain_exit_prints_both_tables():
    from courant.cli import exits

    res = _cli("explain", "exit")
    assert res.exit_code == 0, res.output
    out = res.stdout
    assert "(a)" in out and "(b)" in out
    for r in exits.rows():
        assert f"{r.code:>3}" in out and r.meaning in out, r
    res = _cli("explain", "exit", "--json")
    assert res.exit_code == 0
    import json

    rows = json.loads(res.stdout)
    assert all(sorted(d) == ["code", "command", "meaning", "table"] for d in rows)
    assert len(rows) == len(exits.rows())


# ------------------------------------------------------------------ the lint: one implementation
def _public_modules() -> list[Path]:
    """The public packages' modules (pyproject.toml's list): the code the 1.x contract binds.
    The private commands (this repository's CLI extension, never exported) are not part of it."""
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    pkgs = data["tool"]["setuptools"]["packages"]["find"]["include"]
    return sorted(p for pkg in pkgs for p in (ROOT.joinpath(*pkg.split("."))).glob("*.py"))


#: The calls whose argument becomes an exit code; `Refused` is `courant.verify.vreport`'s, whose code
#: `courant report` exits with.
_EXITS = ("Exit", "SystemExit", "exit", "Refused")
_VERDICT_WORDS = {"accept", "reject", "insufficient", "TRUSTWORTHY", "NOT_TRUSTWORTHY",
                  "NOT_ASSESSABLE", "PASS", "WARN", "FAIL", "NO_SETUP_FAULT_FOUND", "SETUP_FAULT"}


def _int_literals(node: ast.AST) -> list[int]:
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _int_literals(node.body) + _int_literals(node.orelse)
    return []


def _problems(path: Path, root: Path = ROOT) -> list[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    rel = path.relative_to(root)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            if name in _EXITS:
                args = list(node.args) + [k.value for k in node.keywords if k.arg == "code"]
                for a in args:
                    if any(v != 0 for v in _int_literals(a)):
                        out.append(f"{rel}:{node.lineno}: {name}() with a literal code")
        if (isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute)
                and node.left.attr in ("code", "exit_code")
                and any(v != 0 for c in node.comparators for v in _int_literals(c))):
            out.append(f"{rel}:{node.lineno}: an exit code compared with a literal")
        if isinstance(node, ast.Dict) and node.keys:
            keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
            vals = [v.value for v in node.values if isinstance(v, ast.Constant)]
            if (len(keys) == len(node.keys) and len(vals) == len(node.values)
                    and all(type(v) is int for v in vals) and any(vals)
                    and set(map(str, keys)) & _VERDICT_WORDS):
                out.append(f"{rel}:{node.lineno}: a mapping of verdict names to exit codes")
    return sorted(out, key=lambda line: int(line.split(":")[1]))


def test_no_exit_mapping_outside_exits():
    """Criterion 2: no public module but `courant/cli/exits.py` writes an exit code as a literal
    (`typer.Exit(4)`, `SystemExit(2)`, `x if y else 3`) or maps verdict names to codes."""
    found = [p for m in _public_modules() if m != ROOT / "courant" / "cli" / "exits.py"
             for p in _problems(m)]
    assert found == []
    assert ROOT / "courant" / "cli" / "commands" / "verify.py" in _public_modules()


def test_the_lint_sees_what_it_forbids(tmp_path):
    """The scan catches each form it forbids, and passes a counter of verdicts at zero."""
    bad = tmp_path / "m.py"
    bad.write_text("import typer, sys\n"
                   "def f(ok):\n"
                   "    raise typer.Exit(0 if ok else 5)\n"
                   "def g():\n"
                   "    raise SystemExit(4)\n"
                   "def h():\n"
                   "    sys.exit(code=2)\n"
                   "E = {'accept': 0, 'reject': 2}\n"
                   "counts = {'TRUSTWORTHY': 0, 'NOT_TRUSTWORTHY': 0}\n"
                   "fine = typer.Exit(0)\n"
                   "class Refused(Exception):\n"
                   "    def __init__(self, code: int, message: str):\n"
                   "        self.code = code\n"
                   "def k(exc):\n"
                   "    raise Refused(5, 'differs')\n"
                   "def m(exc):\n"
                   "    return exc.code == 5\n")
    found = _problems(bad, tmp_path)
    assert [f.split(": ", 1)[0] for f in found] == ["m.py:3", "m.py:5", "m.py:7", "m.py:8",
                                                    "m.py:15", "m.py:17"], found


# ------------------------------------------------------------------ a test per command per code
# TRD VER-10 (amended), "Proof: a test per command per code": one case for every row of
# `exits.rows()`, each run through the command itself; a meta-test holds that no row lacks one.
# Every exit 4 prints one reason line on stderr (criterion 4), whichever command gives it.
def _copy_runs(dest: Path, *sids: str) -> Path:
    dest.mkdir()
    for sid in sids:
        for ext in (".log.gz", ".case.json"):
            shutil.copy(CORPUS / f"{sid}{ext}", dest)
    return dest


def _runs(tmp_path: Path, kind: str) -> Path:
    """A directory of runs whose worst code under table (a) is `kind`'s."""
    if kind == "accept":
        return _copy_runs(tmp_path / "ok", "icoFoam_cavity__healthy")
    if kind == "reject":
        return _copy_runs(tmp_path / "bad", "icoFoam_cavity__healthy",
                          "icoFoam_cavity__cfl_blowup")
    if kind == "insufficient":
        d = _copy_runs(tmp_path / "thin", "icoFoam_cavity__healthy")
        shutil.move(_no_residuals(tmp_path).parent, d / "quiet")
        return d
    (tmp_path / "none").mkdir()                                     # no run at all: 4
    return tmp_path / "none"


def _demo(tmp_path: Path) -> Path:
    from courant.data import extract_demo_case

    return extract_demo_case(tmp_path / "demo")


def _demo_spec(tmp_path: Path, *, extracted: bool = False) -> tuple[Path, Path]:
    import json

    case = _demo(tmp_path)
    spec = tmp_path / "spec.json"
    made = _cli("spec", "init", case, "-o", spec, "--task", "demo")
    assert made.exit_code == 0, made.output
    if extracted:                                   # SPEC-7: not binding until confirmed
        data = json.loads(spec.read_text())
        data["provenance"] = {"extracted_by": "courant spec extract"}
        spec.write_text(json.dumps(data))
    return case, spec


def _edit_nu(case: Path) -> None:
    tp = case / "constant" / "transportProperties"
    tp.write_text(tp.read_text().replace("1e-05", "3e-05"))


def _spec_check(tmp_path, code):
    if code == 4:
        return _cli("spec", "check", tmp_path / "no" / "case", "--spec", tmp_path / "s.json")
    case, spec = _demo_spec(tmp_path, extracted=code == 3)
    if code in (2, 3):
        _edit_nu(case)
    return _cli("spec", "check", case, "--spec", spec)


def _archive(tmp_path: Path) -> Path:
    out = tmp_path / "pc.zip"
    made = _cli("precheck", _runs(tmp_path, "reject"), "-o", out)
    assert made.exit_code == 0, made.output
    return out


def _report(tmp_path, code):
    out = tmp_path / "rep"
    out.mkdir()
    if code == 4:
        (tmp_path / "notapack").mkdir()
        return _cli("report", tmp_path / "notapack", "-o", out / "r.html")
    archive = _archive(tmp_path)
    if code == 5:
        bad = tmp_path / "bad.zip"
        _tamper(archive, bad)
        archive = bad
    return _cli("report", archive, "-o", out / "r.html")


def _pack_check(tmp_path, code):
    """`pack check` (REC-4): a pack signed with a throwaway key made here; 4 a public key that is
    not hex, 5 one changed byte of the verdict."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
    )

    from courant.signing import public_key_hex

    key = Ed25519PrivateKey.generate()
    pem = tmp_path / "keys" / "pack.pem"
    pem.parent.mkdir()
    pem.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    runs = _copy_runs(tmp_path / "runs", "icoFoam_cavity__healthy")
    log = runs / "icoFoam_cavity__healthy.log.gz"
    made = _cli("verify", log, "--case-json", runs / "icoFoam_cavity__healthy.case.json",
                "--pack", tmp_path / "pack", "--sign-key", pem)
    assert made.exit_code == 0, made.output
    if code == 5:
        verdict = tmp_path / "pack" / "verdict.json"
        verdict.write_text(verdict.read_text().replace('"accept"', '"reject"', 1))
    public = "zz" if code == 4 else public_key_hex(key)
    return _cli("pack", "check", tmp_path / "pack", "--root", runs, "--public-key", public)


def _spec_extract_ok(tmp_path, monkeypatch):
    """The door and the model stubbed: nothing is contacted and no key is read."""
    from types import SimpleNamespace

    import courant.llm
    import courant.spec.extract
    from courant.spec import load_spec

    _, spec = _demo_spec(tmp_path, extracted=True)
    model, _ = load_spec(spec)
    door = SimpleNamespace(eligible=lambda **k: [SimpleNamespace(provider="openrouter")],
                           why_not=lambda **k: None)
    monkeypatch.setattr(courant.llm, "default_door", lambda: door)
    monkeypatch.setattr(courant.spec.extract, "extract_spec",
                        lambda *a, **k: SimpleNamespace(spec=model, dropped=[], model="stub"))
    task = tmp_path / "task.txt"
    task.write_text("the lid-driven cavity at nu 1e-05\n")
    return _cli("spec", "extract", task, "-o", tmp_path / "x.json")


def _test_run_stopped(monkeypatch):
    """The door stubbed to refuse the judge: nothing is contacted and no key is read."""
    from types import SimpleNamespace

    import courant.llm

    door = SimpleNamespace(why_not=lambda **k: "no model is measured as a judge (stub)")
    monkeypatch.setattr(courant.llm, "default_door", lambda: door)
    return _cli("test", "run", "--judge", "llm:openrouter:some/model:free")


def _test_build(monkeypatch):
    """The tasks and labels are not written over the packaged copies: the builder is stubbed."""
    import courant.ctest.build as b

    monkeypatch.setattr(b, "build_judge_v0", lambda: ([], {}))
    monkeypatch.setattr(b, "write", lambda tasks, labels: None)
    return _cli("test", "build")


def _mcp_without_its_extra(tmp_path, monkeypatch):
    import importlib.util

    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec",
                        lambda name, *a: None if name == "mcp" else real(name, *a))
    return _cli("mcp", "--root", tmp_path)


def _update_failed(monkeypatch):
    from courant.cli.commands import update

    monkeypatch.setattr(update, "is_packaged", lambda: True)
    monkeypatch.setattr(update, "target_triple", lambda: None)      # contacts nothing
    return _cli("update")


def _direct(capsys, *args):
    """The binary's own entry (`_Guarded.__call__`), where GATE-10 and the interrupt are caught."""
    from types import SimpleNamespace

    with pytest.raises(SystemExit) as stop:
        _app()([str(a) for a in args])
    out = capsys.readouterr()
    return SimpleNamespace(exit_code=stop.value.code, stdout=out.out, stderr=out.err,
                           output=out.out + out.err)


def _raising(monkeypatch, capsys, exc: type[BaseException]):
    from courant.converge import series

    def boom(*a, **k):
        raise exc("x")

    monkeypatch.setattr(series, "solver_from_log", boom)
    return _direct(capsys, "convergence", CORPUS / "icoFoam_cavity__healthy.log.gz")


def _side(sid: str) -> Path:
    return CORPUS / f"{sid}.case.json"


_HEALTHY = (CORPUS / "icoFoam_cavity__healthy.log.gz", "--case-json",
            _side("icoFoam_cavity__healthy"))


def _tampered_pack(tmp_path: Path) -> Path:
    shutil.copy(_HEALTHY[0], tmp_path)
    shutil.copy(_HEALTHY[2], tmp_path)
    pack = tmp_path / "pack"
    made = _cli("verify", tmp_path / _HEALTHY[0].name, "--case-json", tmp_path / _HEALTHY[2].name,
                "--pack", pack)
    assert made.exit_code == 0, made.output
    (pack / "verdict.json").write_text("{}\n")           # it no longer re-derives
    return pack


def _usage(t: Path, m, *runs: tuple[str, ...]):
    """`courant usage <run>` for each run in turn, with HOME and both XDG roots under this case's
    own `tmp_path`, so `off` and `reset` write only there; the last result is the case's. The
    session's roots (tests/conftest.py) are checked to be untouched."""
    import os

    before = {}
    for name in ("XDG_CONFIG_HOME", "XDG_CACHE_HOME"):
        root = Path(os.environ[name])
        before[root] = sorted(root.rglob("*"))
    home = t / "usage-home"
    home.mkdir()
    m.setenv("HOME", str(home))
    m.setenv("XDG_CONFIG_HOME", str(t / "usage-config"))
    m.setenv("XDG_CACHE_HOME", str(t / "usage-cache"))
    res = None
    for run in runs:
        res = _cli("usage", *run)
    for root, listing in before.items():
        assert sorted(root.rglob("*")) == listing, f"courant usage wrote under {root}"
    return res


def _batch(kind: str):
    return lambda t, m, c: _cli("verify", "--batch", _runs(t, kind), "--no-cache")


def _audit(kind: str):
    return lambda t, m, c: _cli("audit", _runs(t, kind))


#: (command, code) -> a case: (tmp_path, monkeypatch, capsys) -> a result with exit_code, stderr.
CASES = {
    ("verify", 0): lambda t, m, c: _cli("verify", *_HEALTHY),
    ("verify", 2): lambda t, m, c: _cli("verify", CORPUS / "icoFoam_cavity__cfl_blowup.log.gz",
                                        "--case-json", _side("icoFoam_cavity__cfl_blowup")),
    ("verify", 3): lambda t, m, c: _cli("verify", _no_residuals(t)),
    ("verify", 4): lambda t, m, c: _cli("verify", t / "no" / "such" / "path"),
    ("verify", 5): lambda t, m, c: _cli("verify", "--check-pack", _tampered_pack(t), "--root", t),
    ("convergence", 0): lambda t, m, c: _cli("convergence",
                                             MONITORED / "simpleFoam_pitzDaily__fixed_budget"),
    ("convergence", 2): lambda t, m, c: _cli("convergence",
                                             MONITORED / "simpleFoam_pitzDaily__shipped"),
    ("convergence", 3): lambda t, m, c: _cli("convergence",
                                             MONITORED / "simpleFoam_pitzDaily__over_relaxation"),
    ("convergence", 4): lambda t, m, c: _cli("convergence", t / "no" / "case"),
    ("watch", 0): lambda t, m, c: _cli("watch", _plain_log(t, "icoFoam_cavity__healthy"),
                                       "--once"),
    ("watch", 2): lambda t, m, c: _cli("watch", _plain_log(t, "icoFoam_cavity__cfl_blowup"),
                                       "--once"),
    ("watch", 3): lambda t, m, c: _cli("watch", _no_residuals(t), "--once"),
    ("watch", 4): lambda t, m, c: _cli("watch", t / "no" / "log", "--once"),
    ("gate", 0): lambda t, m, c: _cli("gate", "--root", _runs(t, "accept"), "--paths", "*.log.gz"),
    ("gate", 1): lambda t, m, c: _cli("gate", "--root", _runs(t, "reject"), "--paths", "*.log.gz"),
    ("gate", 4): lambda t, m, c: _cli("gate", "--root", _runs(t, "accept"), "--paths",
                                      "nowhere/*.log.gz"),
    ("verify --batch", 0): _batch("accept"),
    ("verify --batch", 2): _batch("reject"),
    ("verify --batch", 3): _batch("insufficient"),
    ("verify --batch", 4): _batch("none"),
    ("audit", 0): _audit("accept"),
    ("audit", 2): _audit("reject"),
    ("audit", 3): _audit("insufficient"),
    ("audit", 4): _audit("none"),
    ("precheck", 0): lambda t, m, c: _cli("precheck", _runs(t, "reject"), "-o", t / "pc.zip"),
    ("precheck", 4): lambda t, m, c: _cli("precheck", _runs(t, "none"), "-o", t / "pc.zip"),
    ("precheck", 5): lambda t, m, c: (_tamper(_archive(t), t / "bad.zip"),
                                      _cli("precheck", "--check", t / "bad.zip"))[1],
    ("preflight", 0): lambda t, m, c: _cli("preflight", "x", "--case-json",
                                           _side("icoFoam_cavity__healthy")),
    ("preflight", 2): lambda t, m, c: _cli("preflight", "x", "--case-json",
                                           _side("icoFoam_cavity__transport_units")),
    ("preflight", 3): lambda t, m, c: _cli("preflight", _runs(t, "none")),
    ("preflight", 4): lambda t, m, c: _cli("preflight", t / "no" / "case"),
    ("spec check", 0): lambda t, m, c: _spec_check(t, 0),
    ("spec check", 2): lambda t, m, c: _spec_check(t, 2),
    ("spec check", 3): lambda t, m, c: _spec_check(t, 3),
    ("spec check", 4): lambda t, m, c: _spec_check(t, 4),
    ("spec init", 0): lambda t, m, c: _cli("spec", "init", _demo(t), "-o", t / "s.json"),
    ("spec init", 4): lambda t, m, c: _cli("spec", "init", t / "no" / "case"),
    ("spec hash", 0): lambda t, m, c: _cli("spec", "hash", _demo_spec(t)[1]),
    ("spec hash", 4): lambda t, m, c: _cli("spec", "hash", t / "no.json"),
    ("spec extract", 0): lambda t, m, c: _spec_extract_ok(t, m),
    ("spec extract", 4): lambda t, m, c: _cli("spec", "extract", t / "no-task.txt"),
    ("spec confirm", 0): lambda t, m, c: _cli("spec", "confirm", _demo_spec(t, extracted=True)[1],
                                              "--by", "a reviewer", "-o", t / "c.json"),
    ("spec confirm", 4): lambda t, m, c: _cli("spec", "confirm", t / "no.json", "--by", "x"),
    ("spec lock", 0): lambda t, m, c: _cli("spec", "lock", _demo_spec(t)[1]),
    ("spec lock", 4): lambda t, m, c: _cli("spec", "lock", t / "no.json"),
    ("report", 0): lambda t, m, c: _report(t, 0),
    ("report", 4): lambda t, m, c: _report(t, 4),
    ("report", 5): lambda t, m, c: _report(t, 5),
    ("pack check", 0): lambda t, m, c: _pack_check(t, 0),
    ("pack check", 4): lambda t, m, c: _pack_check(t, 4),
    ("pack check", 5): lambda t, m, c: _pack_check(t, 5),
    ("history", 0): lambda t, m, c: _cli("history", _runs(t, "none")),
    ("history", 4): lambda t, m, c: _cli("history", t / "no" / "such" / "path"),
    ("explain", 0): lambda t, m, c: _cli("explain", "exit"),
    ("explain", 4): lambda t, m, c: _cli("explain", "no.such.code"),
    ("mcp", 0): lambda t, m, c: _cli("mcp", "--print-config", "--root", t),
    ("mcp", 4): lambda t, m, c: _mcp_without_its_extra(t, m),
    ("doctor", 0): lambda t, m, c: _cli("doctor", "--bundle", t / "bundle.json"),
    ("doctor", 4): lambda t, m, c: _cli("doctor", "--bundle", t / "no" / "b.json"),
    ("update", 0): lambda t, m, c: _cli("update"),        # a pip installation: contacts nothing
    ("update", 1): lambda t, m, c: _update_failed(m),
    ("test build", 0): lambda t, m, c: _test_build(m),
    ("test run", 0): lambda t, m, c: _cli("test", "run", "--judge", "constant:TRUSTWORTHY",
                                          "--split", "held-out"),
    ("test run", 3): lambda t, m, c: _test_run_stopped(m),
    ("demo", 0): lambda t, m, c: _cli("demo", "--keep", t / "demo-out"),
    ("version", 0): lambda t, m, c: _cli("version"),
    ("usage status", 0): lambda t, m, c: _usage(t, m, ("status",)),
    ("usage show", 0): lambda t, m, c: _usage(t, m, ("show",)),
    ("usage off", 0): lambda t, m, c: _usage(t, m, ("off",)),
    ("usage on", 0): lambda t, m, c: _usage(t, m, ("off",), ("on",)),
    ("usage reset", 0): lambda t, m, c: _usage(t, m, ("off",), ("reset",)),
    # With the suite's usage off, flush says so and contacts nothing (T-USAGE-SEND C9).
    ("usage flush", 0): lambda t, m, c: _usage(t, m, ("flush",)),
    ("every command", 64): lambda t, m, c: _cli("verify", "--no-such-option"),
    ("every command", 4): lambda t, m, c: _raising(m, c, RuntimeError),
    ("every command", 130): lambda t, m, c: _raising(m, c, KeyboardInterrupt),
}


def test_every_row_has_a_case():
    """The meta-test: a row of the frozen table that no case exercises fails here."""
    from courant.cli import exits

    assert sorted(CASES) == sorted({(r.command, r.code) for r in exits.rows()})


@pytest.mark.parametrize("key", sorted(CASES), ids=lambda k: f"{k[0]}-{k[1]}")
def test_each_command_gives_each_of_its_codes(key, tmp_path, monkeypatch, capsys):
    """Each row's code, from the command; and every exit 4 prints one reason line on stderr."""
    _gate_env(monkeypatch)
    res = CASES[key](tmp_path, monkeypatch, capsys)
    assert res.exit_code == key[1], (key, res.exit_code, res.output)
    if key[1] == 4:
        _one_reason_line(res)


def test_spec_check_3_when_the_specification_is_not_the_locked_one(tmp_path):
    """The row's text names every way `spec check` gives 3, a changed specification included."""
    from courant.cli import exits

    case, spec = _demo_spec(tmp_path)
    res = _cli("spec", "check", case, "--spec", spec, "--spec-sha256", "0" * 64)
    assert res.exit_code == 3, res.output
    (row,) = [r for r in exits.MANY_RUNS if r.command == "spec check" and r.code == 3]
    assert "--spec-sha256" in row.meaning


def test_doctor_s_reason_is_on_stderr_and_one_line(tmp_path):
    """A path long enough that a console 80 columns wide would wrap it: one line, on stderr."""
    long = tmp_path / "no" / ("d" * 120) / "b.json"
    res = _cli("doctor", "--bundle", long)
    assert res.exit_code == 4 and res.stdout == "", res.output
    _one_reason_line(res)
    assert str(long) in res.stderr


def test_a_pack_refused_by_version_says_why_on_stderr(tmp_path):
    """`verify --check-pack` on another version's pack: 4, and its REFUSED line on stderr, like
    every other exit 4 (0.8.0 printed it on stdout)."""
    import courant

    pack = ROOT / "tests" / "fixtures" / "evidence-0.7.1" / "pack"
    root = tmp_path / "logroot"
    root.mkdir()
    shutil.copy(CORPUS / "icoFoam_cavity__cfl_blowup.log.gz", root)
    res = _cli("verify", "--check-pack", pack, "--root", root)
    assert res.exit_code == 4, res.output
    assert res.stdout == ""
    _one_reason_line(res)
    assert res.stderr.startswith("REFUSED") and courant.__version__ in res.stderr


def test_the_many_run_commands_say_why_they_exit_4(tmp_path, monkeypatch):
    """`verify --batch`, `audit` and `gate`: when a run could not be read or judged and none is
    worse, one line on stderr says how many, beside the report on stdout."""
    _gate_env(monkeypatch)
    runs = _runs(tmp_path, "accept")
    (runs / "broken.log.gz").write_bytes(b"not gzip at all")      # cannot be read: no verdict
    for args in (["verify", "--batch", runs, "--no-cache"], ["audit", runs],
                 ["gate", "--root", runs, "--paths", "*.log*"]):
        res = _cli(*args)
        assert res.exit_code == 4, (args, res.output)
        _one_reason_line(res)
        assert "of 2 runs" in res.stderr, (args, res.stderr)


def test_precheck_s_last_line_is_the_counts(tmp_path):
    """VER-10: precheck's 0 is the archive written whatever the verdicts in it, with the counts
    on its last line, so a job can read from the last line that a reject is inside."""
    from courant.cli import exits

    res = _cli("precheck", _runs(tmp_path, "reject"), "-o", tmp_path / "pc.zip")
    assert res.exit_code == 0, res.output
    last = res.stdout.rstrip("\n").splitlines()[-1]
    assert last == "2 runs: 1 of 2 accept, 1 of 2 reject, 0 of 2 insufficient.", last
    (row,) = [r for r in exits.MANY_RUNS if r.command == "precheck" and r.code == 0]
    assert "last line" in row.meaning


def test_report_s_codes_are_the_module_s():
    """`courant report`'s codes come from the evidence reader as the module's names: `Refused`
    carries `exits.UNREADABLE` or `exits.MISMATCH`, never a number of its own."""
    from courant.cli import exits
    from courant.verify import vreport

    with pytest.raises(vreport.Refused) as refused:
        vreport.load(ROOT / "no" / "such" / "evidence")
    assert refused.value.code == exits.UNREADABLE
    assert _problems(ROOT / "courant" / "verify" / "vreport.py") == []
    assert _problems(ROOT / "courant" / "cli" / "commands" / "report.py") == []


def test_watch_once_still_running_is_insufficient(tmp_path):
    """`watch --once` on a run with no End and not FAILING returns before any verdict, so it
    exits 3 (insufficient), never accept's 0 (S, 28 Nov 2026: a job reading 0 would take a run
    still going, or one the scheduler killed, for an accepted one). The code is one name in
    `courant.live.watch`, and the table's 3 row says so; the 0 row no longer does."""
    from courant.cli import exits
    from courant.live import watch

    assert watch.EXIT_STILL_RUNNING == exits.INSUFFICIENT
    log = _plain_log(tmp_path, "icoFoam_cavity__healthy")
    text = log.read_text()
    cut = text.rindex("\nEnd")
    log.write_text(text[:cut] + "\n")              # the same run, stopped before its End
    res = _cli("watch", log, "--once")
    assert res.exit_code == exits.INSUFFICIENT, res.output
    zero = [r for r in exits.ONE_RUN if r.command == "watch" and r.code == exits.ACCEPT]
    three = [r for r in exits.ONE_RUN if r.command == "watch" and r.code == exits.INSUFFICIENT]
    assert "still" not in zero[0].meaning and "--once" in three[0].meaning
