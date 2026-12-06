"""courant-mcp tools (TRD §8)."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import socket
from pathlib import Path

import pytest

from courant.mcp import tools

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"


@pytest.fixture
def confine(tmp_path):
    return tools.Confinement([tmp_path, CORPUS])


def test_verify_run_returns_the_same_verdict_json_as_the_cli(confine):
    from courant.verify import verify_path
    log = CORPUS / "icoFoam_cavity__cfl_blowup.log.gz"
    cj = CORPUS / "icoFoam_cavity__cfl_blowup.case.json"
    got = tools.verify_run(str(log), str(cj), confine=confine)
    import json
    assert got == json.loads(verify_path(log, cj).to_json())
    assert got["verdict"] == "reject" and got["schema"] == "courant.verdict/2"


def test_paths_outside_the_allowed_roots_are_refused(confine):
    with pytest.raises(tools.OutsideRoot):
        tools.verify_run("/etc/hosts", confine=confine)
    with pytest.raises(tools.OutsideRoot):
        tools.verify_run(str(CORPUS / ".." / ".." / "pyproject.toml"), confine=confine)


#: Written outside every root; no tool may return it, its hash, or anything judged on it.
OUTSIDE_VALUE = "outside-the-roots-4be1"


@pytest.fixture
def linked(tmp_path):
    """The demo case inside one root, and a directory beside the root that no tool may read."""
    from courant.data import extract_demo_case

    root, outside = tmp_path / "root", tmp_path / "outside"
    outside.mkdir()
    (outside / "notes").write_text(f"password  {OUTSIDE_VALUE};\n")
    return tools.Confinement([root]), extract_demo_case(root), outside


def _spec(path: Path, *items: dict) -> str:
    import json

    path.write_text(json.dumps({"schema": "courant.spec/1", "task": "t", "items": list(items)}))
    return str(path)


def _move_out(case: Path, rel: str, outside: Path) -> None:
    """Move `case/rel` outside the roots and leave a link to it in its place."""
    (case / rel).rename(outside / rel)
    (case / rel).symlink_to(outside / rel, target_is_directory=(outside / rel).is_dir())


def test_a_link_in_a_root_to_a_file_outside_every_root_is_refused_not_read(linked):
    # MCP-3: the path a reader opens is confined, not only the argument. Before, the case was
    # judged on the outside file and its value came back in the reason.
    confine, case, outside = linked
    (case / "constant" / "notes").symlink_to(outside / "notes")
    spec = _spec(case.parent / "spec.json",
                 {"name": "pw", "file": "constant/notes", "key": "password", "value": "x"})
    for call in (lambda: tools.verify_run(str(case), spec=spec, confine=confine),
                 lambda: tools.score_agent_output(str(case), spec, confine=confine)):
        with pytest.raises(tools.OutsideRoot) as refused:
            call()
        said = str(refused.value)
        assert "constant/notes" in said and "outside the allowed roots" in said
        assert OUTSIDE_VALUE not in said


def test_a_linked_directory_that_leaves_the_roots_is_refused_and_nothing_is_hashed(linked):
    confine, case, outside = linked
    (case / "linked").symlink_to(outside, target_is_directory=True)
    spec = _spec(case.parent / "spec.json", {"name": "creds", "file": "linked/notes",
                                             "sha256": "0" * 64})
    with pytest.raises(tools.OutsideRoot, match="linked is a link") as refused:
        tools.verify_run(str(case), spec=spec, confine=confine)
    assert hashlib.sha256((outside / "notes").read_bytes()).hexdigest() not in str(refused.value)
    # The link is what is refused. The file the reader reached under it is not named: that it
    # was reached would say that `notes` exists outside the roots.
    assert "linked/notes" not in str(refused.value)


@pytest.mark.parametrize("rel", ["log.simpleFoam", "constant", "system", "postProcessing"])
def test_a_case_entry_linked_outside_the_roots_refuses_the_call(linked, rel):
    confine, case, outside = linked
    _move_out(case, rel, outside)
    with pytest.raises(tools.OutsideRoot, match=rel):
        tools.verify_run(str(case), confine=confine)
    if rel in ("log.simpleFoam", "postProcessing"):    # what check_convergence reads
        with pytest.raises(tools.OutsideRoot, match=rel):
            tools.check_convergence(str(case), confine=confine)


@pytest.mark.parametrize("rel, item", [
    ("constant/probe", {"key": "x", "value": 1}),       # a specification item names it
    ("constant/probe", {"sha256": "0" * 64}),
    ("system/fvSchemes", None),                         # the case reader reads it
    ("log.simpleFoam", None),                           # the solver's log
    ("postProcessing/probe", None),                     # the series discovery lists it
    ("constant/triSurface/probe.obj", None),            # no reader opens it
])
def test_a_link_out_of_the_roots_is_refused_whether_or_not_its_target_exists(linked, rel, item):
    # MCP-3: refused only once a reader opened it, and a reader looks first whether its file is
    # there, a link to a path outside that does not exist was answered as a missing file where
    # one to a path that does was refused: one call told whether any path on the machine exists.
    confine, case, outside = linked
    spec = _spec(case.parent / "spec.json", {"name": "p", "file": rel, **item}) if item else None
    link = case / rel
    link.parent.mkdir(parents=True, exist_ok=True)
    calls = [lambda: tools.verify_run(str(case), spec=spec, confine=confine),
             lambda: tools.check_convergence(str(case), confine=confine)]
    if spec:
        calls.append(lambda: tools.score_agent_output(str(case), spec, confine=confine))
    for target in (outside / "notes", outside / "absent"):
        link.unlink(missing_ok=True)
        link.symlink_to(target)
        for call in calls:
            with pytest.raises(tools.OutsideRoot, match=rel):
                call()
    link.unlink()
    link.symlink_to(case.parent / "absent")             # a dangling link inside the root
    if rel != "log.simpleFoam":                         # (with no log there is nothing to judge)
        assert "verdict" in tools.verify_run(str(case), spec=spec, confine=confine)


def _refusals(calls: dict) -> dict[str, str]:
    said = {}
    for name, call in calls.items():
        with pytest.raises(tools.OutsideRoot) as refused:
            call()
        said[name] = str(refused.value)
    return said


@pytest.mark.parametrize("via", ["sha256 item", "key item", "constant", "processor0"])
def test_a_refusal_under_a_linked_directory_is_the_same_whether_or_not_the_file_exists(linked,
                                                                                      via):
    # MCP-3: a reader asks before it opens, and most look first whether their file is there, so
    # a reader's own refusal (with the count of the rest) said that the file under a linked
    # directory exists, where with no file only the link was named: one call told whether any
    # path on the machine exists. A linked `processor0/` put the names of outside entries
    # (`processor0/<time>/U`) into the message too. The link is refused, and only it is named.
    confine, case, outside = linked
    far, spec = outside / "far", None
    if via.endswith("item"):              # a specification item names a path under the link
        link, rel = case / "l", "l/deep/nu"
        item = {"sha256": "0" * 64} if via == "sha256 item" else {"key": "nu", "value": 1}
        spec = _spec(case.parent / "spec.json", {"name": "p", "file": rel, **item})
        present = {"deep/nu": "nu 1;\n"}
    elif via == "constant":               # the case reader's own files
        link = case / "constant"
        # every file under it, the mesh the demo ships from 0.7.0 among them
        present = {p.relative_to(link).as_posix(): p.read_text() for p in link.rglob("*")
                   if p.is_file()}
        shutil.rmtree(link)
    else:                                 # a decomposed run's results: listed, then read
        link = case / "processor0"
        present = {"1000/U": "internalField uniform (1 0 0);\n", "1000/p": "internalField uniform 0;\n"}
    link.symlink_to(far, target_is_directory=True)
    calls = {"verify_run": lambda: tools.verify_run(str(case), spec=spec, confine=confine),
             "check_convergence": lambda: tools.check_convergence(str(case), confine=confine)}
    if spec:
        calls["score_agent_output"] = lambda: tools.score_agent_output(str(case), spec,
                                                                       confine=confine)
    said = {}
    for exists in (True, False):
        shutil.rmtree(far, ignore_errors=True)
        far.mkdir()
        for rel, text in present.items() if exists else ():
            (far / rel).parent.mkdir(parents=True, exist_ok=True)
            (far / rel).write_text(text)
        said[exists] = _refusals(calls)
    assert said[True] == said[False]
    for text in said[True].values():
        assert str(case.resolve() / link.name) in text and "outside the allowed roots" in text
        assert "more" not in text                       # one link, and nothing counted under it
        rest = text.replace(str(case.resolve().parent.parent), "<tmp>")
        for rel in present:                             # nothing of what is under the link
            assert rel not in rest and rel.split("/")[0] not in rest


def test_a_refusal_names_the_link_in_the_root_never_where_it_leads(linked):
    # MCP-3: the error named the link and `resolve()` of it, every link along the outside path
    # followed, so it read back any link's target on the machine (`/etc` as `/private/etc`). It
    # names what is inside the roots, and the roots, only.
    confine, case, outside = linked
    (outside / "far-real").mkdir()
    (outside / "far-real" / "nu").write_text("nu 1;\n")
    (outside / "hop").symlink_to(outside / "far-real", target_is_directory=True)
    (case / "constant" / "x").symlink_to(outside / "hop", target_is_directory=True)
    spec = _spec(case.parent / "spec.json", {"name": "nu", "file": "constant/x/nu", "key": "nu",
                                             "value": 1})
    (case.parent / "elsewhere").symlink_to(outside / "hop", target_is_directory=True)
    said = _refusals({
        "verify_run": lambda: tools.verify_run(str(case), spec=spec, confine=confine),
        "check_convergence": lambda: tools.check_convergence(str(case), confine=confine),
        "score_agent_output": lambda: tools.score_agent_output(str(case), spec, confine=confine),
        # the path a tool is given: a link in a root, and a path outside every root
        "argument": lambda: tools.verify_run(str(case.parent / "elsewhere"), confine=confine),
        "outside": lambda: tools.verify_run(str(outside / "hop" / "nu"), confine=confine),
    })
    for name, text in said.items():
        assert "outside the allowed roots" in text, name
        assert "far-real" not in text, name
    for name in ("verify_run", "check_convergence", "score_agent_output"):
        assert str(case.resolve() / "constant" / "x") in said[name]
        assert "hop" not in said[name] and str(outside) not in said[name]
    assert "elsewhere" in said["argument"] and "hop" not in said["argument"]
    assert str(outside / "hop" / "nu") in said["outside"]        # as the agent named it


def test_with_several_links_out_the_refusal_does_not_depend_on_the_listing_order(linked,
                                                                               monkeypatch):
    # Which link the error named followed os.scandir's order, which is the filesystem's: the same
    # case gave one message on APFS and another on ext4. The links are named in sorted order.
    import os

    confine, case, outside = linked
    for rel in ("system/zeta", "constant/alpha"):
        (case / rel).symlink_to(outside / "notes")

    def said() -> str:
        return _refusals({"c": lambda: tools.check_convergence(str(case), confine=confine)})["c"]

    first = said()
    listed = os.scandir

    class Reversed:
        def __init__(self, path="."):
            with listed(path) as it:
                self.entries = list(it)[::-1]

        def __iter__(self):
            return iter(self.entries)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def close(self):
            pass

    monkeypatch.setattr(os, "scandir", Reversed)
    assert said() == first
    assert first.startswith(str(case.resolve() / "constant" / "alpha"))
    assert "1 more" in first


def test_the_scan_does_not_list_the_root_through_a_link_that_holds_the_case(linked):
    # A link in the case to `..` or to the root made every call list the whole root, and a link
    # out of the roots in another case then refused this one, naming the other case. A link to a
    # directory that holds the case is refused itself (through it the readers could reach every
    # file under it), and nothing under it is listed or named.
    confine, case, outside = linked
    other = case.parent / "other"
    other.mkdir()
    (other / "secret").symlink_to(outside / "notes")
    before = tools.verify_run(str(case), confine=confine)
    (case / "self").symlink_to(".", target_is_directory=True)  # the case itself: nothing new
    assert tools.verify_run(str(case), confine=confine) == before
    for name, to in (("up", ".."), ("top", case.parent)):
        (case / name).symlink_to(to, target_is_directory=True)
        for call in (lambda: tools.verify_run(str(case), confine=confine),
                     lambda: tools.check_convergence(str(case), confine=confine)):
            with pytest.raises(tools.OutsideRoot) as refused:
                call()
            said = str(refused.value)
            assert said.startswith(str(case.resolve() / name)) and "holds the case" in said
            rest = said.replace(str(case.resolve().parent.parent), "<tmp>")
            assert "other" not in rest and "secret" not in rest and "more" not in rest
        (case / name).unlink()


@pytest.mark.parametrize("via", ["specification items", "case file"])
def test_in_a_directory_that_cannot_be_listed_a_linked_file_is_refused_whether_or_not_it_exists(
        linked, via):
    # The scan cannot see a link in a directory it cannot list, and a reader still opens a file
    # there by name. The readers that looked first whether the file was there (a specification
    # item, a sha256 item, the case reader's dictionaries) now ask before they look, so the answer
    # is the same whether the file exists.
    import os

    confine, case, outside = linked
    far = outside / "far"
    if via == "specification items":
        hidden, rel, names = case / "hidden", "hidden/l", ("nu", "h")
        hidden.mkdir()
        (hidden / "l").symlink_to(far, target_is_directory=True)
        spec = _spec(case.parent / "spec.json",
                     {"name": "nu", "file": "hidden/l/nu", "key": "nu", "value": 1},
                     {"name": "h", "file": "hidden/l/h", "sha256": "0" * 64})
        calls = {"verify_run": lambda: tools.verify_run(str(case), spec=spec, confine=confine),
                 "score_agent_output": lambda: tools.score_agent_output(str(case), spec,
                                                                        confine=confine)}
    else:
        hidden, rel, names = case / "constant", "constant/transportProperties", ()
        (hidden / "transportProperties").unlink()
        (hidden / "transportProperties").symlink_to(far / "transportProperties")
        calls = {"verify_run": lambda: tools.verify_run(str(case), confine=confine)}
    said = {}
    try:
        for exists in (True, False):
            shutil.rmtree(far, ignore_errors=True)
            far.mkdir()
            for name in (*names, "transportProperties") if exists else ():
                (far / name).write_text(f"{name} 1;\nnu [0 2 -1 0 0 0 0] 1e-05;\n")
            os.chmod(hidden, 0o311)                      # passable, not listable
            said[exists] = _refusals(calls)
            os.chmod(hidden, 0o755)
    finally:
        os.chmod(hidden, 0o755)
    assert said[True] == said[False]
    assert all(str(case.resolve() / rel) in t for t in said[True].values())


def test_a_link_loop_in_a_case_is_not_a_traceback(linked):
    confine, case, _ = linked
    before = tools.verify_run(str(case), confine=confine)
    (case / "constant" / "loop").symlink_to("loop")
    assert tools.verify_run(str(case), confine=confine)["verdict"] == before["verdict"]


def test_a_link_that_stays_inside_a_root_is_followed_as_before(linked):
    # A shared mesh or dictionary linked from elsewhere in a root is ordinary OpenFOAM practice.
    confine, case, _ = linked
    before = tools.verify_run(str(case), confine=confine)
    shared = case.parent / "shared"
    shared.mkdir()
    _move_out(case, "constant", shared)
    assert tools.verify_run(str(case), confine=confine) == before


def test_outside_a_confinement_a_link_is_followed_as_before(linked):
    # The CLI reads what its user can read: only the MCP tools are confined (GATE-13: no
    # verdict of `courant verify` changes).
    from courant.verify import verify_path

    _, case, outside = linked
    before = verify_path(case).to_json()
    _move_out(case, "constant", outside)
    assert verify_path(case).to_json() == before


#: Run in a child process, because an audit hook cannot be removed once added: it records every
#: file the tools open, and every directory they list, whose resolution is under the outside
#: directory.
_OPENS_OUTSIDE = r"""
import json, os, sys
root, case, spec, outside = sys.argv[1:5]
outside = os.path.realpath(outside)
opened = set()

def hook(event, args):
    if (event in ("open", "os.listdir", "os.scandir", "glob.glob") and args
            and isinstance(args[0], (str, bytes, os.PathLike))):
        p = os.path.realpath(os.fsdecode(args[0]) or ".")
        if p == outside or p.startswith(outside + os.sep):
            opened.add(f"{event} {p}")

sys.addaudithook(hook)
from courant.mcp import tools
confine = tools.Confinement([root])
said = {}
for name, call in (
        ("verify_run", lambda: tools.verify_run(case, spec=spec, confine=confine)),
        ("score_agent_output", lambda: tools.score_agent_output(case, spec, confine=confine)),
        ("check_convergence", lambda: tools.check_convergence(case, confine=confine))):
    try:
        call()
        said[name] = "answered"
    except tools.OutsideRoot:
        said[name] = "refused"
print(json.dumps({"said": said, "opened": sorted(opened)}))
"""


@pytest.mark.parametrize("fixture", ["demo", "cavity"])
@pytest.mark.parametrize("linked_out", ["entries", "files", "processor0"])
def test_no_tool_opens_a_file_outside_the_roots(tmp_path, fixture, linked_out):
    # `entries`: every top-level entry of the case but its logs is a link out of the roots;
    # `files`: every file but the logs is, each by its own link, its directories real. The logs
    # stay, so the readers after them run too. `processor0`: a decomposed run's results linked
    # out, which the field reader listed for its times. Each tool is refused, and opens and
    # lists nothing outside.
    import gzip
    import json
    import subprocess
    import sys

    from courant.data import extract_demo_case
    from courant.spec import draft_spec

    root, outside = tmp_path / "root", tmp_path / "outside"
    outside.mkdir()
    if fixture == "demo":
        case = extract_demo_case(root)
    else:                                # 0/ fields and their boundary conditions are read too
        case = root / "cavity"
        shutil.copytree(ROOT / "tests/fixtures/real_openfoam/cavity_extreme_aspect_ratio", case)
        (case / "log.icoFoam").write_bytes(gzip.decompress((case / "log.icoFoam.gz").read_bytes()))
        (case / "log.icoFoam.gz").unlink()
    spec = root / "spec.json"
    spec.write_text(draft_spec(case).to_json())
    if linked_out == "entries":
        rels = [p.name for p in case.iterdir()]
    elif linked_out == "files":
        rels = [str(p.relative_to(case)) for p in case.rglob("*") if p.is_file()]
    else:
        rels = ["processor0"]
        (case / "processor0" / "1000").mkdir(parents=True)
        (case / "processor0" / "1000" / "U").write_text("internalField uniform (1 0 0);\n")
    for rel in sorted(r for r in rels if not r.startswith("log.")):
        (outside / rel).parent.mkdir(parents=True, exist_ok=True)
        _move_out(case, rel, outside)
    got = subprocess.run([sys.executable, "-c", _OPENS_OUTSIDE, str(root), str(case), str(spec),
                          str(outside)], capture_output=True, text=True, cwd=str(ROOT), timeout=300,
                         check=False)
    assert got.returncode == 0, got.stderr
    out = json.loads(got.stdout.strip().splitlines()[-1])
    assert out["opened"] == []
    assert out["said"] == {"verify_run": "refused", "score_agent_output": "refused",
                           "check_convergence": "refused"}


#: In a fresh interpreter: `time_dirs` on a rank directory linked out of the roots, and
#: `solver_mesh` on a case with no mesh of its own and that rank, inside the confinement.
#: Prints what was listed or opened outside, and what each returned.
_RANK_LISTED = r"""
import json, os, sys
from pathlib import Path
root, case, outside = sys.argv[1:4]
outside = os.path.realpath(outside)
seen = set()

def hook(event, args):
    if (event in ("open", "os.listdir", "os.scandir", "glob.glob") and args
            and isinstance(args[0], (str, bytes, os.PathLike))):
        p = os.path.realpath(os.fsdecode(args[0]) or ".")
        if p == outside or p.startswith(outside + os.sep):
            seen.add(f"{event} {p}")

sys.addaudithook(hook)
from courant.case import mesh, reads
from courant.mcp import tools
times, said = None, "answered"
try:
    with reads.confined(tools.Confinement([root])):
        times = mesh.time_dirs(Path(case) / "processor0")
        mesh.solver_mesh(case, "nProcs : 2\n", pair=None)
except tools.OutsideRoot:
    said = "refused"
print(json.dumps({"listed": sorted(seen), "times": times, "said": said}, default=str))
"""


def test_a_rank_directory_linked_out_of_the_roots_is_never_listed(tmp_path):
    """MCP-3 (`courant.case.mesh.time_dirs`): a rank directory linked outside the roots was
    listed for its time directories when `solver_mesh` looked through the ranks for the mesh the
    solver read, before any tool refused (found once the demo shipped its mesh; reachable by
    default since VER-7a and SPEC-13 were promoted). On a case with no mesh of its own, the rank
    linked out holds time directories: nothing outside is listed, and `time_dirs` returns none."""
    import json
    import subprocess
    import sys

    root, outside = tmp_path / "root", tmp_path / "outside"
    case = root / "case"
    (case / "system").mkdir(parents=True)
    (case / "system" / "controlDict").write_text("application icoFoam;\n")
    (outside / "processor0" / "0.1" / "polyMesh").mkdir(parents=True)
    (outside / "processor0" / "constant").mkdir()
    (case / "processor0").symlink_to(outside / "processor0", target_is_directory=True)
    got = subprocess.run([sys.executable, "-c", _RANK_LISTED, str(root), str(case), str(outside)],
                         capture_output=True, text=True, cwd=str(ROOT), timeout=120, check=False)
    assert got.returncode == 0, got.stderr
    out = json.loads(got.stdout.strip().splitlines()[-1])
    assert out["listed"] == [] and out["times"] == [] and out["said"] == "refused"


def test_the_server_will_not_default_its_root_to_the_disk_or_the_home_directory(tmp_path,
                                                                                monkeypatch):
    # MCP hosts often start a server in / or in the home directory; with no --root that root
    # would allow every file the user can read.
    from courant.mcp import server

    monkeypatch.setenv("HOME", str(tmp_path))
    for where in ("/", tmp_path):
        monkeypatch.chdir(where)
        assert "--root" in server.unconfined_default([])
        assert server.unconfined_default([str(tmp_path / "runs")]) is None
        monkeypatch.setattr("sys.argv", ["courant-mcp"])
        with pytest.raises(SystemExit) as stopped:
            server.main()
        assert stopped.value.code == 4          # VER-10 (T-EXIT-1): 0.8.0 gave 2
    (tmp_path / "runs").mkdir()
    monkeypatch.chdir(tmp_path / "runs")
    assert server.unconfined_default([]) is None


def test_the_server_will_not_default_its_root_to_a_directory_that_holds_the_home_directory(
        tmp_path, monkeypatch):
    # Started in /Users or /home with no --root, the root would hold every user's home directory.
    from typer.testing import CliRunner

    from courant.cli.main import app
    from courant.mcp import server

    home = tmp_path / "Users" / "me"
    (home / "runs").mkdir(parents=True)
    (tmp_path / "Users" / "other").mkdir()
    monkeypatch.setenv("HOME", str(home))
    for where in (tmp_path / "Users", tmp_path):
        monkeypatch.chdir(where)
        assert "--root" in server.unconfined_default([])
        assert server.unconfined_default([str(home / "runs")]) is None
        res = CliRunner().invoke(app, ["mcp", "--print-config"])
        assert res.exit_code == 4 and "--root" in res.output   # VER-10 (T-EXIT-1): 0.8.0 gave 2
    for where in (home / "runs", tmp_path / "Users" / "other"):  # below it, or beside it
        monkeypatch.chdir(where)
        assert server.unconfined_default([]) is None


def test_courant_mcp_will_not_default_its_root_to_the_home_directory(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from courant.cli.main import app

    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    for args in (["mcp"], ["mcp", "--print-config"]):
        res = CliRunner().invoke(app, args)
        assert res.exit_code == 4 and "--root" in res.output   # VER-10 (T-EXIT-1): 0.8.0 gave 2
    res = CliRunner().invoke(app, ["mcp", "--print-config", "--root", str(tmp_path / "runs")])
    assert res.exit_code == 0


def test_a_missing_log_is_refused_in_words_not_a_crash(confine, tmp_path):
    # MCP-8: a refusal, raised, which the server turns into an MCP error result; not a success
    # holding {"error": ...} as before 1.0.0.
    with pytest.raises(tools.Refused, match="no such"):
        tools.verify_run(str(tmp_path / "nope.log"), confine=confine)


def test_the_tools_are_read_only_and_offline(confine, tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("network")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    shutil.copy(CORPUS / "icoFoam_cavity__healthy.log.gz", tmp_path / "x.log.gz")
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    tools.verify_run(str(tmp_path / "x.log.gz"), confine=confine)
    tools.explain_code("NUM.CFL_VIOLATION")
    tools.list_failure_modes()
    tools.verifier_certification()
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.iterdir()}
    assert before == after


def test_explain_code_says_whether_the_mode_is_certified():
    got = tools.explain_code("NUM.CFL_VIOLATION")
    assert got["certified_on_real_output"] is True and got["typical_corrections"]
    assert tools.explain_code("PHYS.TURB_REGIME")["certified_on_real_output"] is False
    with pytest.raises(tools.Refused):
        tools.explain_code("NOT.A_CODE")


def test_the_certified_list_is_the_published_thirteen():
    assert len(tools.certified_codes()) == 13
    modes = tools.list_failure_modes()
    assert len(modes) == 25 and sum(m["certified_on_real_output"] for m in modes) == 13


def test_verifier_certification_reads_only_the_committed_results():
    got = tools.verifier_certification()
    assert got["certified"] is __import__("courant.verify.about", fromlist=["error_rates"]).error_rates()["measured"]  # a dev build is not measured (OPS-10)
    assert set(got["false_accepts"]) == {"n", "of", "lo", "hi"}


#: MCP-7: the tools of 1.0.0 (D7 freezes their names and arguments).
TOOLS = ["check_convergence", "draft_spec", "explain_code", "list_failure_modes", "preflight",
         "score_agent_output", "spec_check", "verifier_certification", "verify_run", "version"]


def test_the_server_registers_the_ten_read_only_tools_of_1_0_0():
    pytest.importorskip("mcp")
    from courant.mcp.server import build

    server = build([str(CORPUS)])
    listed = asyncio.run(server.list_tools())
    names = sorted(t.name for t in listed)
    assert names == TOOLS
    for t in listed:
        a = t.annotations
        assert (a.read_only_hint, a.destructive_hint, a.idempotent_hint, a.open_world_hint) == \
            (True, False, True, False), t.name
        assert "confine" not in t.input_schema.get("properties", {}), t.name


def test_timeout_is_the_cli_limit(tmp_path, monkeypatch):
    """MCP-5 as amended (GATE-10; T-IN-TIMEOUT hands it to squad D): the server's limit is
    `courant.verify.limit.DEFAULT_TIMEOUT`, not a number of its own, and `verify_run` reads in
    the CLI's child (`limit.run_limited`), so the same blocked input is refused at the same limit
    with the CLI's sentence (`tests/unit/test_timeout.py::test_two_surfaces_same_sentence`).
    T-MCP-ARGS makes it pass and removes the mark."""
    pytest.importorskip("mcp")
    from courant.mcp import server as mcp_server
    from courant.verify import limit

    assert mcp_server.TIMEOUT is limit.DEFAULT_TIMEOUT
    case = tmp_path / "duct"
    shutil.copytree(ROOT / "tests" / "fixtures" / "real_openfoam" / "duct" / "converged", case)
    monkeypatch.setenv(limit.TEST_BLOCK_READ, "system/controlDict")
    server = mcp_server.build([str(tmp_path)], timeout=2)

    async def go():
        return await server.call_tool("verify_run", {"path": str(case)})

    with pytest.raises(Exception) as err:
        asyncio.run(go())
    assert limit.TimedOut(2.0, "system/controlDict").sentence() in str(err.value)


# ---------------------------------------------------------------- MCP-7, MCP-5: log, checks, timeout
REAL = ROOT / "tests" / "fixtures" / "real_openfoam"


@pytest.fixture
def moved_log(tmp_path):
    """A real case whose solver log sits outside it (`elsewhere/run.out`, inside the root): found
    only when named, as `courant verify --log` names it."""
    import gzip

    root = tmp_path / "root"
    case = root / "cavity"
    shutil.copytree(REAL / "cavity_extreme_aspect_ratio", case)
    log = root / "elsewhere" / "run.out"
    log.parent.mkdir()
    log.write_bytes(gzip.decompress((case / "log.icoFoam.gz").read_bytes()))
    (case / "log.icoFoam.gz").unlink()
    return tools.Confinement([root]), case, log


@pytest.fixture
def blocked(tmp_path, monkeypatch):
    """The real duct case, its `system/controlDict` read blocked in the reading child (the test
    hook of `courant.verify.limit`), and the confinement to its root."""
    from courant.verify import limit

    case = tmp_path / "duct"
    shutil.copytree(REAL / "duct" / "converged", case)
    monkeypatch.setenv(limit.TEST_BLOCK_READ, "system/controlDict")
    return tools.Confinement([tmp_path]), case


def _cli_json(*args: str) -> dict:
    import json

    out = _cli("verify", *args, "--json")
    assert out.exit_code in (0, 2, 3), out.output
    return json.loads(out.stdout)


def test_verify_run_log_and_checks_are_the_clis(moved_log):
    # MCP-7: `log` and `checks` are read as `courant verify --log` and `--checks` read them.
    confine, case, log = moved_log
    with pytest.raises(tools.Refused) as unnamed:       # not found unless named, as on the CLI
        tools.verify_run(str(case), confine=confine)
    said = _cli("verify", str(case))
    assert said.exit_code == 4 and f"courant verify: {unnamed.value}" in said.output
    named = tools.verify_run(str(case), log=str(log), confine=confine)
    assert named == _cli_json(str(case), "--log", str(log))
    nxt = tools.verify_run(str(case), log=str(log), checks="next", confine=confine)
    assert nxt == _cli_json(str(case), "--log", str(log), "--checks", "next")
    assert nxt["tool"]["checks"] == "next"
    assert tools.verify_run(str(case), log=str(log), checks="default", confine=confine) == named


def test_verify_run_refuses_what_the_cli_refuses(moved_log, tmp_path):
    confine, case, _log = moved_log
    with pytest.raises(tools.Refused) as refused:
        tools.verify_run(str(case), checks="later", confine=confine)
    said = _cli("verify", str(case), "--checks", "later")
    assert said.exit_code == 4 and f"courant verify: {refused.value}" in said.output
    outside = tmp_path / "outside.log"
    outside.write_text("x")
    with pytest.raises(tools.OutsideRoot):
        tools.verify_run(str(case), log=str(outside), confine=confine)
    for bad in (-1, float("inf"), float("nan")):
        with pytest.raises(tools.Refused, match="timeout must be"):
            tools.verify_run(str(case), timeout=bad, confine=confine)


def test_verify_run_timeout_is_the_clis(blocked):
    # MCP-5 as amended: the reading runs in the CLI's child, ended at the limit, with its sentence.
    from courant.verify import limit

    confine, case = blocked
    with pytest.raises(tools.PastLimit) as past:
        tools.verify_run(str(case), timeout=1, confine=confine)
    assert str(past.value) == limit.TimedOut(1.0, "system/controlDict").sentence()
    assert isinstance(past.value, tools.Refused)
    # 0 is no limit: read in this process, where the hook (the child's) does not block.
    got = tools.verify_run(str(case), timeout=0, confine=confine)
    assert got["verdict"] in ("accept", "reject", "insufficient")


def test_the_calls_timeout_lowers_the_servers_never_lifts_it(blocked):
    # MCP-5: the operator's limit (`courant mcp --timeout`) holds for every call. The agent is the
    # less trusted side: its `timeout` may lower the limit of its call, never raise or remove it,
    # and a call never reads in the server's own process because it asked to (T-MCP-ARGS review).
    import time

    pytest.importorskip("mcp")
    from courant.mcp.server import build
    from courant.verify import limit

    _confine, case = blocked
    server = build([str(case.parent)], timeout=2)
    for given, held in ((None, 2.0), (1, 1.0), (5, 2.0), (0, 2.0)):
        args = {"path": str(case)} | ({} if given is None else {"timeout": given})
        start = time.monotonic()
        res = _call(server, "verify_run", args)
        took = time.monotonic() - start
        said = _text(res)
        assert res.is_error and limit.TimedOut(held, "system/controlDict").sentence() in said, \
            (given, said)
        assert "courant verify_run: reading " in said and "\n" not in said.strip(), said
        assert took < held + 4, (given, took)
    # Refused in words, never clamped (the client sends inf and nan as JSON null: the plain
    # function's refusal of them is test_verify_run_refuses_what_the_cli_refuses).
    res = _call(server, "verify_run", {"path": str(case), "timeout": -1})
    assert res.is_error and "timeout must be" in _text(res), _text(res)
    # A server the operator runs with no limit: the call's own limit holds, and 0 is none.
    server = build([str(case.parent)], timeout=0)
    res = _call(server, "verify_run", {"path": str(case), "timeout": 1})
    assert res.is_error and limit.TimedOut(1.0, "system/controlDict").sentence() in _text(res)
    res = _call(server, "verify_run", {"path": str(case), "timeout": 0})
    assert not res.is_error, _text(res)


#: Each tool that reads a case, and its arguments on the duct case and a spec beside it.
CASE_TOOLS = {
    "verify_run": lambda case, spec: {"path": str(case)},
    "score_agent_output": lambda case, spec: {"case": str(case), "spec": str(spec)},
    "check_convergence": lambda case, spec: {"path": str(case)},
    "preflight": lambda case, spec: {"path": str(case)},
    "spec_check": lambda case, spec: {"spec": str(spec), "case": str(case)},
    "draft_spec": lambda case, spec: {"reference_case": str(case)},
}
NO_CASE_TOOLS = {"explain_code": {"code": "cfl.max"}, "list_failure_modes": {},
                 "verifier_certification": {}, "version": {}}


def _duct_spec(case: Path) -> Path:
    return Path(_spec(case.parent / "spec.json",
                      {"name": "end", "file": "system/controlDict", "key": "endTime",
                       "value": 120}))


def test_every_case_reading_tool_reads_in_the_child(tmp_path, monkeypatch):
    # MCP-5: each tool that reads a case reads through `limit.run_limited` at the server's limit;
    # the four that read packaged data alone start no child.
    pytest.importorskip("mcp")
    from courant.mcp.server import build
    from courant.verify import limit

    case = tmp_path / "duct"
    shutil.copytree(REAL / "duct" / "converged", case)
    spec = _duct_spec(case)
    seen: list = []
    real = limit.run_limited

    def watched(fn, args=(), seconds=limit.DEFAULT_TIMEOUT, **kw):
        seen.append(seconds)
        return real(fn, args, seconds, **kw)

    monkeypatch.setattr(limit, "run_limited", watched)
    server = build([str(tmp_path)], timeout=37)
    for name, args in CASE_TOOLS.items():
        seen.clear()
        res = _call(server, name, args(case, spec))
        assert not res.is_error, (name, _text(res))
        assert seen == [37], (name, seen)
    for name, args in NO_CASE_TOOLS.items():
        seen.clear()
        assert not _call(server, name, args).is_error, name
        assert seen == [], (name, seen)


@pytest.mark.parametrize("name", ["score_agent_output", "preflight", "spec_check", "draft_spec"])
def test_a_blocked_read_is_the_clis_sentence_on_each_case_tool(blocked, name):
    pytest.importorskip("mcp")
    from courant.mcp.server import build
    from courant.verify import limit

    _confine, case = blocked
    spec = _duct_spec(case)
    res = _call(build([str(case.parent)], timeout=1), name, CASE_TOOLS[name](case, spec))
    said = _text(res)
    assert res.is_error, (name, said)
    assert f"courant {name}: reading " in said and "\n" not in said.strip(), said
    assert limit.TimedOut(1.0, "system/controlDict").sentence() in said, said


def test_verify_run_lists_the_three_arguments():
    pytest.importorskip("mcp")
    from courant.mcp.server import build

    listed = {t.name: t.input_schema for t in asyncio.run(build([str(CORPUS)]).list_tools())}
    props = listed["verify_run"]["properties"]
    assert {"log", "checks", "timeout"} <= set(props)
    assert props["checks"]["default"] == "default"
    assert listed["verify_run"].get("required") == ["path"]
    for name, schema in listed.items():                 # the call's own limit is verify_run's
        if name != "verify_run":
            assert "timeout" not in schema.get("properties", {}), name


def test_a_bad_server_limit_is_a_usage_error(monkeypatch):
    from courant.mcp import server

    for bad in ("-1", "inf", "nan"):
        monkeypatch.setattr("sys.argv", ["courant-mcp", "--root", ".", "--timeout", bad])
        with pytest.raises(SystemExit) as end:
            server.main()
        assert end.value.code == 64, bad
    for bad in ("-1", "inf", "nan"):         # one server (PKG-8): the same values, the same 64
        out = _cli("mcp", "--root", ".", "--timeout", bad)
        assert out.exit_code == 64, (bad, out.output)


def test_one_check_decides_a_limit(monkeypatch):
    # One fact, one implementation: `limit.checked` decides whether a time limit is valid, for
    # `courant mcp`, `courant-mcp` and the tools' `timeout` alike (T-MCP-ARGS review).
    from courant.mcp import server
    from courant.verify import limit

    for good in (0, 0.5, 600):
        assert limit.checked(good) == float(good)
    for bad in (-1, float("inf"), float("nan"), True, "5"):
        with pytest.raises(ValueError, match="must be a number of seconds"):
            limit.checked(bad)
    seen = []
    real = limit.checked

    def spy(value):
        seen.append(value)
        return real(value)

    monkeypatch.setattr(limit, "checked", spy)
    with pytest.raises(tools.Refused):
        tools._seconds(-2.0)
    monkeypatch.setattr("sys.argv", ["courant-mcp", "--root", ".", "--timeout", "-3"])
    with pytest.raises(SystemExit):
        server.main()
    assert _cli("mcp", "--root", ".", "--timeout", "-4").exit_code == 64
    assert seen == [-2.0, -3.0, -4.0], seen


def test_both_helps_say_the_reading_is_ended_at_the_limit():
    import inspect

    from courant.cli.commands import mcp as command
    from courant.mcp import server
    from courant.verify import limit

    option = inspect.signature(command.mcp).parameters["timeout"].default
    assert option.help == server.TIMEOUT_HELP
    assert f"default {limit.DEFAULT_TIMEOUT:g}" in server.TIMEOUT_HELP
    assert "child process" in server.TIMEOUT_HELP


# ---------------------------------------------------------------- MCP-7 to MCP-10: 1.0.0's tools
@pytest.fixture
def demo(tmp_path):
    """The demo case inside the one root, and the confinement to that root."""
    from courant.data import extract_demo_case

    root = tmp_path / "root"
    return tools.Confinement([root]), extract_demo_case(root / "demo")


def _snapshot(path: Path) -> dict[str, str]:
    """Every entry under `path`, a file by its SHA-256 (TST-4: nothing written, nothing moved)."""
    return {str(p.relative_to(path)): (hashlib.sha256(p.read_bytes()).hexdigest()
                                        if p.is_file() else "dir")
            for p in sorted(path.rglob("*"))}


def _cli(*args: str):
    from typer.testing import CliRunner

    from courant.cli.main import app

    return CliRunner().invoke(app, list(args))


def test_preflight_tool(demo):
    # MCP-7: the setup check before a solve, the CLI's own function (`preflight_path`).
    import json

    from courant.verify.preflight import preflight_path

    confine, case = demo
    got = tools.preflight(str(case), confine=confine)
    assert got == json.loads(preflight_path(case).to_json())
    assert got == json.loads(_cli("preflight", str(case), "--json").stdout)
    missing = str(case.parent / "no-such-case")
    with pytest.raises(tools.Refused) as refused:
        tools.preflight(missing, confine=confine)
    said = _cli("preflight", missing)
    assert said.exit_code == 4 and f"courant preflight: {refused.value}" in said.output
    with pytest.raises(tools.OutsideRoot):
        tools.preflight("/etc", confine=confine)


def test_spec_check_tool(demo, tmp_path):
    # MCP-7: `courant spec check`'s function: its conformance block and its outcome.
    import json

    from courant.spec import draft_spec, spec_sha256

    confine, case = demo
    spec = case.parent / "spec.json"
    spec.write_text(draft_spec(case).to_json())
    lock = spec_sha256(spec)
    got = tools.spec_check(str(spec), lock, str(case), confine=confine)
    cli = _cli("spec", "check", str(case), "--spec", str(spec), "--spec-sha256", lock, "--json")
    assert cli.exit_code == 0 and got["conformance"] == json.loads(cli.stdout)
    assert got["status"] == "conforms" and got["binding"] is True
    assert got["spec_sha256"] == lock and got["locked_sha256"] == lock
    # A lock that names another file: the CLI's SPECIFICATION CHANGED.
    changed = tools.spec_check(str(spec), "0" * 64, str(case), confine=confine)
    assert changed["status"] == "specification_changed"
    # A value the case does not set: does not conform (the CLI's exit 2).
    tp = case / "constant" / "transportProperties"
    tp.write_text(tp.read_text().replace("1e-05", "3e-05"))
    wrong = tools.spec_check(str(spec), lock, str(case), confine=confine)
    assert wrong["status"] == "does_not_conform"
    assert _cli("spec", "check", str(case), "--spec", str(spec), "--spec-sha256",
                lock).exit_code == 2
    # No case: the specification alone, read, hashed and held to its lock.
    alone = tools.spec_check(str(spec), lock, confine=confine)
    assert alone["status"] == "valid" and alone["conformance"] is None
    assert alone["spec_sha256"] == lock
    assert alone["items"] == len(json.loads(spec.read_text())["items"])
    assert tools.spec_check(str(spec), "0" * 64,
                            confine=confine)["status"] == "specification_changed"
    with pytest.raises(tools.Refused, match="no such specification"):
        tools.spec_check(str(case.parent / "nope.json"), confine=confine)
    with pytest.raises(tools.Refused, match="no such case directory"):
        tools.spec_check(str(spec), lock, str(case.parent / "nope"), confine=confine)
    with pytest.raises(tools.OutsideRoot):
        tools.spec_check(str(spec), case=str(tmp_path), confine=confine)


def test_draft_spec_writes_nothing(demo, tmp_path):
    # MCP-7: the draft and its hash, the hash `courant spec init -o` gives the file it writes;
    # nothing is written (MCP-4, TST-4).
    import json

    confine, case = demo
    before = _snapshot(tmp_path)
    got = tools.draft_spec(str(case), confine=confine)
    assert _snapshot(tmp_path) == before
    out = tmp_path / "elsewhere" / "spec.json"
    out.parent.mkdir()
    res = _cli("spec", "init", str(case), "-o", str(out))
    assert res.exit_code == 0, res.output
    assert got["spec"] == json.loads(out.read_text())
    assert got["sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert got["sha256"] in res.output
    with pytest.raises(tools.Refused, match="no such case directory"):
        tools.draft_spec(str(case.parent / "nope"), confine=confine)


def test_version_tool():
    # MCP-7: the gate's version and the supported-versions table (today the measured set;
    # each row's tier is `forks.SolverVersion.tier`, the one place it is decided).
    from courant import __version__, forks

    got = tools.version()
    assert got["courant_version"] == __version__
    rows = got["supported_versions"]
    assert {(r["fork"], r["version"]) for r in rows} == set(forks.MEASURED)
    assert {"fork": "esi", "version": "v2406", "label": "OpenFOAM v2406 (ESI)", "tier": 1} in rows


def test_explain_code_reads_the_registry():
    # GATE-20, MCP-7: every id a verdict can cite, from the one registry (`courant explain`'s);
    # before 1.0.0 only the 25 taxonomy codes were known.
    import json

    from courant.verify import codes

    for code in ("cfl.max", "cfl.max@own", "insufficient.unsupported_version", "VER-5.10",
                 "NUM.CFL_VIOLATION"):
        got = tools.explain_code(code)
        entry = codes.lookup(code)
        cli = json.loads(_cli("explain", code, "--json").stdout)
        assert {k: got[k] for k in cli} == cli == entry.to_dict(), code
        assert got["what_to_change"] == entry.action_text
    assert "{read}" not in tools.explain_code("insufficient.unsupported_version")["what_to_change"]
    with pytest.raises(tools.Refused) as unknown:
        tools.explain_code("NOT.A_CODE")
    said = _cli("explain", "NOT.A_CODE")
    assert said.exit_code == 4
    assert f"courant explain: {unknown.value}" in said.output
    assert all(c in str(unknown.value) for c in codes.nearest("NOT.A_CODE"))


def test_list_failure_modes_keeps_its_shape():
    modes = tools.list_failure_modes()
    assert all(set(m) == {"code", "name", "certified_on_real_output"} for m in modes)


def _call(server, name: str, args: dict):
    """One call through an in-process client: the result an agent's client receives."""
    from mcp import Client

    async def go():
        async with Client(server) as client:
            return await client.call_tool(name, args)

    return asyncio.run(go())


def _text(res) -> str:
    return "".join(getattr(c, "text", "") for c in res.content)


def test_unreadable_path_is_error_result(demo):
    # MCP-8: a tool that could not do its work is an MCP error result (isError), its text the
    # CLI's sentence, one line; never a success holding {"error": ...}.
    pytest.importorskip("mcp")
    from courant.mcp.server import build

    _confine, case = demo
    server = build([str(case.parent)])
    missing = str(case.parent / "no-such-run")
    for name, args in [("verify_run", {"path": missing}),
                       ("verify_run", {"path": str(case), "schema": 3}),
                       ("score_agent_output", {"case": missing, "spec": missing}),
                       ("check_convergence", {"path": missing}),
                       ("preflight", {"path": missing}),
                       ("spec_check", {"spec": missing}),
                       ("draft_spec", {"reference_case": missing}),
                       ("explain_code", {"code": "NOT.A_CODE"})]:
        res = _call(server, name, args)
        assert res.is_error, (name, res)
        said = _text(res)
        assert said and "\n" not in said.strip() and "internal error" not in said, (name, said)
        assert "Traceback" not in said and "{'error'" not in said, (name, said)
    assert not _call(server, "verify_run", {"path": str(case)}).is_error


@pytest.mark.parametrize(("name", "args", "helper"), [
    ("explain_code", {"code": "cfl.max"}, "courant.verify.codes.lookup"),
    ("list_failure_modes", {}, "courant.mcp.tools.certified_codes"),
    ("verifier_certification", {}, "courant.data.certification"),
    ("version", {}, "courant.forks.SolverVersion"),
])
def test_an_exception_in_a_tool_with_no_path_names_the_tool_and_the_version(tmp_path, monkeypatch,
                                                                            name, args, helper):
    # GATE-10, MCP-8: the four tools that take no path go through the same guard as the rest,
    # so an unexpected exception inside one is an error result of one line naming the tool and
    # the version, never the SDK's bare "Error executing tool ..." or the exception's text.
    pytest.importorskip("mcp")
    from courant import __version__
    from courant.mcp.server import build

    def boom(*a, **k):
        raise RuntimeError("injected detail")

    monkeypatch.setattr(helper, boom)
    res = _call(build([str(tmp_path)]), name, args)
    said = _text(res)
    assert res.is_error, (name, res)
    assert (f"courant {name}: internal error (RuntimeError) in courant {__version__}"
            in said), (name, said)
    assert "\n" not in said.strip() and "injected detail" not in said, (name, said)


def test_the_user_docs_name_every_tool_and_say_stdio_only():
    # MCP-9 (the docs line) and MCP-7: the getting-started guide and the public README name
    # every tool the server lists, and say a network transport is not offered.
    pytest.importorskip("mcp")
    from courant.mcp.server import build

    async def listed():
        return [t.name for t in await build(["."]).list_tools()]

    names = asyncio.run(listed())
    assert len(names) == 10
    # public/README.md is the public README; in the public repository it is README.md.
    readme = next(p for p in (ROOT / "public" / "README.md", ROOT / "README.md") if p.exists())
    for doc in (ROOT / "docs" / "GETTING-STARTED.md", readme):
        text = doc.read_text()
        missing = [n for n in names if f"`{n}`" not in text]
        assert not missing, (doc.name, missing)
        said = " ".join(text.split())
        assert "six read-only tools" not in said, doc.name
        assert "ten read-only tools" in said, doc.name
        assert "a network transport is not offered" in said, doc.name


@pytest.mark.usefixtures("checks_as_080")
def test_verify_run_carries_tier_and_zone_exactly_when_the_cli_does(demo, monkeypatch):
    # MCP-8: the same reasons, actions, tier and zone the CLI prints: one verdict document,
    # nothing computed in the tool. Under the default neither is stated; with `verdict.tier` on
    # by default (as GATE-17's promotion will set it) `run.tier` is, in the tool as in the CLI,
    # and the zone wherever the CLI states it (where applicability was assessed).
    import json

    from courant.verify import checks

    confine, case = demo
    for on in (False, True):
        if on:
            monkeypatch.delitem(checks.NEXT, checks.VERDICT_TIER)
        got = tools.verify_run(str(case), confine=confine)
        cli = json.loads(_cli("verify", str(case), "--json").stdout)
        assert got == cli
        assert ("tier" in got["run"]) is on and ("zone" in got) is ("zone" in cli)
        assert "zone" not in got or on


def test_confinement_for_added_tools(linked):
    # MCP-3 for the tools of 1.0.0: a link out of the roots under the case is refused by each,
    # and nothing outside is named.
    from courant.spec import draft_spec

    confine, case, outside = linked
    spec = case.parent / "spec.json"
    spec.write_text(draft_spec(case).to_json())
    calls = [lambda: tools.preflight(str(case), confine=confine),
             lambda: tools.spec_check(str(spec), case=str(case), confine=confine),
             lambda: tools.draft_spec(str(case), confine=confine)]
    _move_out(case, "system", outside)
    for call in calls:
        with pytest.raises(tools.OutsideRoot, match="system") as refused:
            call()
        assert str(outside) not in str(refused.value) and OUTSIDE_VALUE not in str(refused.value)
    with pytest.raises(tools.OutsideRoot):
        tools.spec_check(str(outside / "notes"), confine=confine)


def test_courant_mcp_without_extra(tmp_path):
    # MCP-10: without the `mcp` package, `courant-mcp` prints the install line `courant mcp`
    # prints, one line, and exits 4; never a traceback.
    import os
    import subprocess
    import sys

    block = "import sys; sys.modules['mcp'] = None; "
    runs = {
        "courant-mcp": f"{block}sys.argv = ['courant-mcp', '--root', {str(tmp_path)!r}]; "
                       "from courant.mcp.server import main; main()",
        "courant mcp": f"{block}sys.argv = ['courant', 'mcp', '--root', {str(tmp_path)!r}]; "
                       "from courant.cli.main import app; app()",
    }
    lines = {}
    for name, code in runs.items():
        done = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True,
                              text=True, timeout=120, stdin=subprocess.DEVNULL, check=False,
                              env={**os.environ, "PYTHONPATH": str(ROOT)})
        assert done.returncode == 4, (name, done.stderr)
        assert "Traceback" not in done.stderr and done.stdout == "", (name, done.stderr)
        said = done.stderr.strip().splitlines()
        assert len(said) == 1 and "pip install 'courant-dev[mcp]'" in said[0], (name, said)
        lines[name] = said[0].split(" needs ", 1)[1]
    assert lines["courant-mcp"] == lines["courant mcp"]


def test_courant_mcp_with_an_mcp_package_too_old(tmp_path):
    # MCP-10: an `mcp` package that is found but has no `mcp.server.mcpserver` (the 1.x SDK,
    # where pyproject asks for mcp>=2.2,<3) is the extra missing too: the install line, one
    # line, exit 4; never a ModuleNotFoundError traceback.
    import os
    import subprocess
    import sys

    old = tmp_path / "old-sdk"
    (old / "mcp" / "server").mkdir(parents=True)
    (old / "mcp" / "__init__.py").write_text("")
    (old / "mcp" / "server" / "__init__.py").write_text("")
    roots = tmp_path / "runs"
    roots.mkdir()
    runs = {
        "courant-mcp": f"import sys; sys.argv = ['courant-mcp', '--root', {str(roots)!r}]; "
                       "from courant.mcp.server import main; main()",
        "courant mcp": f"import sys; sys.argv = ['courant', 'mcp', '--root', {str(roots)!r}]; "
                       "from courant.cli.main import app; app()",
    }
    for name, code in runs.items():
        done = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True,
                              text=True, timeout=120, stdin=subprocess.DEVNULL, check=False,
                              env={**os.environ, "PYTHONPATH": f"{old}{os.pathsep}{ROOT}"})
        assert done.returncode == 4, (name, done.stderr)
        assert "Traceback" not in done.stderr and done.stdout == "", (name, done.stderr)
        said = done.stderr.strip().splitlines()
        assert len(said) == 1 and "pip install 'courant-dev[mcp]'" in said[0], (name, said)


def test_the_transport_is_stdio_and_a_network_one_is_not_offered(capsys, monkeypatch):
    # MCP-9: the docs line, in the server's own help.
    from courant.mcp import server

    monkeypatch.setattr("sys.argv", ["courant-mcp", "--help"])
    with pytest.raises(SystemExit) as end:
        server.main()
    assert end.value.code == 0
    said = " ".join(capsys.readouterr().out.split())
    assert "stdio" in said and "a network transport is not offered" in said
