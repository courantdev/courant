"""Docs are tests (TRD PUB-3 and PUB-6, as amended for 1.0.0; T-PUB-2, T-DOC-TESTS; bar B7).

The pages are every public page: the README and every Markdown page a reader reaches from it by
following its links, in the public repository's layout (`public_pages`). A page added to the
documentation is run as soon as a page links it, and a page no page links is named
(`test_every_page_of_the_public_repository_is_reached`).

Every fenced `bash` block on them runs, command by command, in a scratch directory, and each
command's exit code matches the page. A command with no note exits 0; `# exit N` after a command
says it exits N. A block that cannot run in CI (an installer, a scheduler, a server that waits for
a client) is marked by `<!-- docs-skip: why -->` on the line before its fence, and every skip is
listed here.

The commands name the placeholders the pages use (`./my_case`, `./reference_case`, `./agent_case`,
`log.simpleFoam`, `./runs`, `spec.json`); the scratch directory has them. `<hash>` is the output of
the last `courant spec hash`.

Every block runs on two kinds of data:

* the demo data that ships inside Courant;
* one fork fixture per measured pair: for each pair of the measured set (`courant.forks.MEASURED`,
  read from the generated table and never typed here), the healthy run of that pair under
  `tests/fixtures/forks/<pair>/` whose mesh dictionary is the demo case's, comments aside: a real
  solve on the pair's pinned image, its inputs and its logs. The fixtures keep no mesh (their
  `blockMesh` wrote it in the container), so the demo case's mesh, which `blockMesh` wrote from
  that same dictionary, stands in for it; the placeholders' cases are that run, and `./runs` holds
  every fixture run of the pair as a case directory. The first hour's sequence (the quickstart)
  runs on each, as every other block does. These are marked `slow`: the light suite
  (`-m "not slow"`) runs the demo data only, and G-DOCS runs both.

A fixture keeps a solve's inputs and logs and nothing a function object wrote, so a command whose
page presumes a monitor (`PRESUMES`) is held, on a case without one, to the exit code its page gives
for that case, quoted from the page.
"""

from __future__ import annotations

import gzip
import json
import posixpath
import re
import shlex
import shutil
import tarfile
from dataclasses import dataclass
from pathlib import Path

import pytest
from typer.testing import CliRunner

from courant.cli.main import app

ROOT = Path(__file__).resolve().parents[2]

# ------------------------------------------------------------------------------ the pages
#: Where the public repository's top-level pages are: at the root there, under `public/` here
#: (this repository's `public/README.md` is the public repository's `README.md`).
_TOP = ROOT / "public" if (ROOT / "public" / "README.md").is_file() else ROOT
#: A link to a page of the public repository, as the README writes it (it is also the PyPI page).
REPO = "https://github.com/courantdev/courant/blob/main/"
_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?[^)]*\)|\bhref=\"([^\"]+)\"")
#: This repository's pages carry blocks the export removes, so the crawl does not follow their
#: links. The marker is spelled in two parts: the export refuses a file that names it whole.
_MARKER = "private" + ":"
_PRIVATE_BLOCK = re.compile(rf"^[ \t]*<!--[ \t]*{_MARKER}begin\b.*?^[ \t]*<!--[ \t]*{_MARKER}end\b"
                            r"[^\n]*\n", re.MULTILINE | re.DOTALL)


def local(public_path: str) -> Path:
    """The file here that is `public_path` in the public repository."""
    return _TOP / public_path if "/" not in public_path else ROOT / public_path


def _targets(page: str) -> list[str]:
    """The public paths of the Markdown pages `page` links."""
    text = _PRIVATE_BLOCK.sub("", local(page).read_text())
    out = []
    for m in _LINK.finditer(text):
        target = (m.group(1) or m.group(2)).split("#")[0].split("?")[0]
        if target.startswith(REPO):
            target = target[len(REPO):]
        elif not target or re.match(r"[A-Za-z][\w+.-]*:", target):
            continue                                  # another site, a mail address, an anchor
        else:
            target = posixpath.normpath(posixpath.join(posixpath.dirname(page), target))
        if target.endswith(".md") and not target.startswith(".."):
            out.append(target)
    return out


def crawl() -> tuple[list[str], list[tuple[str, str]]]:
    """(every public page reached from the README by its links, sorted; (page, link) of each link
    to a page that is not there)."""
    seen, dangling, todo = set(), [], ["README.md"]
    while todo:
        page = todo.pop()
        if page in seen:
            continue
        seen.add(page)
        for target in _targets(page):
            if not local(target).is_file():
                dangling.append((page, target))
            elif target not in seen:
                todo.append(target)
    return sorted(seen), dangling


def public_pages() -> list[str]:
    """Every public page, as its path in the public repository."""
    return crawl()[0]


#: The files whose blocks run: every public page, and here this repository's own README too.
DOCS = [local(p) for p in public_pages()]
if _TOP != ROOT and (ROOT / "README.md").is_file():
    DOCS.append(ROOT / "README.md")

_FENCE = re.compile(r"(?P<pre><!-- docs-skip: (?P<why>[^>]*?) -->\n)?```bash\n(?P<body>.*?)```",
                    re.DOTALL)
_EXIT = re.compile(r"#\s*exit\s+(\d+)\b")


@dataclass(frozen=True)
class Block:
    doc: str
    line: int
    commands: tuple[tuple[str, int], ...]      # (command line, documented exit code)
    skip: str | None


def blocks(path: Path) -> list[Block]:
    text = path.read_text()
    doc = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name
    out = []
    for m in _FENCE.finditer(text):
        cmds = []
        for raw in m.group("body").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            note = _EXIT.search(line)
            code = int(note.group(1)) if note else 0
            cmd = re.sub(r"\s+#.*$", "", line)          # a trailing comment is not a command
            cmds.append((cmd, code))
        out.append(Block(doc, text[:m.start()].count("\n") + 1, tuple(cmds),
                         m.group("why").strip() if m.group("why") else None))
    return out


ALL = [b for doc in DOCS for b in blocks(doc)]
RUNNABLE = [b for b in ALL if b.skip is None]


def _id(b: Block) -> str:
    return f"{b.doc}:{b.line}"


# ------------------------------------------------------------------------------ the data
FIXTURES = ROOT / "tests" / "fixtures" / "forks"
DEMO_SOURCE = "demo"

#: A command whose page presumes something of the case a fork fixture does not hold: {subcommand:
#: (what it presumes, the exit code its page gives without it, the page's words for that code)}.
#: On a case without it the command is held to that code; the words must be on a public page.
PRESUMES = {
    "convergence": ("postProcessing", 3, "is `NOT_ASSESSABLE` and exits 3"),
}


def measured_pairs() -> list[str]:
    """The measured set, as the fixtures' directories name its pairs (`esi-v2406`)."""
    from courant import forks
    from courant.case.fingerprint import pair_id

    return sorted(pair_id(p) for p in forks.MEASURED)


SOURCES = [DEMO_SOURCE] + [pytest.param(p, id=p, marks=pytest.mark.slow) for p in measured_pairs()]


def _dictionary(text: str) -> str:
    """A dictionary's text without its comments and with its white space collapsed: the same
    dictionary written by two versions compares equal whatever banner each prints."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", " ", text)
    return " ".join(text.split())


def _meta(run: Path) -> dict:
    return json.loads((run / "provenance.json").read_text())


def fixture_run(pair: str, demo_case: Path) -> Path | None:
    """The first healthy fixture run of `pair`, by name, whose mesh dictionary is the demo
    case's (comments aside), or None."""
    want = _dictionary((demo_case / "system" / "blockMeshDict").read_text())
    if not (FIXTURES / pair).is_dir():
        return None
    for run in sorted(p for p in (FIXTURES / pair).iterdir() if (p / "provenance.json").is_file()):
        if _meta(run).get("healthy") is not True:
            continue
        with tarfile.open(run / "inputs.tar.gz") as tar:
            try:
                member = tar.extractfile("system/blockMeshDict")
            except KeyError:
                continue
            text = member.read().decode("utf-8", errors="replace") if member else ""
        if _dictionary(text) == want:
            return run
    return None


def stage(run: Path, into: Path) -> Path:
    """A fork fixture run as a case directory: its inputs and its logs, unzipped."""
    into.mkdir(parents=True)
    with tarfile.open(run / "inputs.tar.gz") as tar:
        tar.extractall(into, filter="data")
    for log in sorted(run.glob("log.*.gz")):
        (into / log.name[:-len(".gz")]).write_bytes(gzip.decompress(log.read_bytes()))
    return into


@dataclass(frozen=True)
class Work:
    path: Path
    source: str                                 # DEMO_SOURCE, or a measured pair


@pytest.fixture(scope="module", params=SOURCES)
def workdir(request, tmp_path_factory) -> Work:
    """The placeholders the pages use, made from the demo data inside Courant, or from a measured
    pair's fork fixture."""
    from courant.data import DEMO, extract_demo_case

    source = request.param
    work = tmp_path_factory.mktemp(f"docs-{source}")
    demo = extract_demo_case(work / "_demo")
    runs = work / "runs"
    runs.mkdir()
    if source == DEMO_SOURCE:
        case, log = demo, demo / "log.simpleFoam"
        for sid in ("icoFoam_cavity__healthy", "icoFoam_cavity__cfl_blowup",
                    "icoFoam_cavity__transport_units"):
            shutil.copy(DEMO / f"{sid}.log.gz", runs / f"{sid}.log.gz")
            shutil.copy(DEMO / f"{sid}.case.json", runs / f"{sid}.case.json")
    else:
        run = fixture_run(source, demo)
        if run is None:
            pytest.fail(f"{source} is in the measured set and no healthy run under "
                        f"{FIXTURES.relative_to(ROOT)}/{source}/ has the demo case's mesh "
                        "dictionary, so the pages cannot be run on it: commit one")
        case = stage(run, work / "_fixture")
        shutil.copytree(demo / "constant" / "polyMesh", case / "constant" / "polyMesh",
                        dirs_exist_ok=True)
        log = case / f"log.{_meta(run)['solver']}"
        for other in sorted(p for p in (FIXTURES / source).iterdir()
                            if (p / "provenance.json").is_file()):
            stage(other, runs / other.name)
    for name in ("my_case", "reference_case", "agent_case"):
        shutil.copytree(case, work / name)
    shutil.copy(log, work / "log.simpleFoam")
    return Work(work, source)


def expected_code(cmd: str, documented: int, work: Path) -> int:
    """The code the pages give for `cmd` on this data: the documented one, or, for a command whose
    page presumes what the case does not hold, the page's code for that case."""
    args = shlex.split(cmd)
    if len(args) > 2 and args[1] in PRESUMES:
        needs, code, _ = PRESUMES[args[1]]
        if not (work / args[2] / needs).exists():
            return code
    return documented


@dataclass(frozen=True)
class Ran:
    cmd: str
    expected: int
    exit_code: int | None
    exception: BaseException | None
    output: str
    lock_missing: bool = False


@pytest.fixture(scope="module")
def ran(workdir, tmp_path_factory) -> dict[str, list[Ran]]:
    """Every runnable block, run once in document order in the one scratch directory: a reader
    follows the documents top to bottom, and a later block may read what an earlier one wrote
    (GETTING-STARTED's `doctor --bundle` reads the `evidence/` a `verify --pack` made). Run here,
    not test by test, so that order holds whatever order the tests run in."""
    runner = CliRunner()
    out: dict[str, list[Ran]] = {}
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(workdir.path)
        # A module fixture runs before conftest's function-scoped `_isolated_environment`, so it
        # holds the same rule itself: the documents never touch the developer's ~/.cache.
        cache = tmp_path_factory.mktemp("verdict-cache")
        mp.setenv("COURANT_CACHE_DIR", str(cache))
        mp.setenv("COURANT_CACHE_KEY_FILE", str(tmp_path_factory.mktemp("cache-key") / "cache.key"))
        mp.delenv("CI", raising=False)
        out["__cache_dir__"] = [Ran("env", 0, 0, None, str(cache))]
        for block in RUNNABLE:
            lock, rows = None, []
            for cmd, documented in block.commands:
                expected = expected_code(cmd, documented, workdir.path)
                args = shlex.split(cmd)[1:]
                if "<hash>" in args:
                    if not lock:
                        rows.append(Ran(cmd, expected, None, None, "", lock_missing=True))
                        break
                    args = [lock if a == "<hash>" else a for a in args]
                result = runner.invoke(app, args)
                rows.append(Ran(cmd, expected, result.exit_code, result.exception,
                                result.output))
                if result.exit_code != expected:
                    break                       # the block stops where a reader's would
                if args[:2] == ["spec", "hash"]:
                    words = result.output.strip().split()
                    lock = words[-1] if words else ""
                    if not re.fullmatch(r"[0-9a-f]{64}", lock):
                        break
            out[_id(block)] = rows
    return out


# ------------------------------------------------------------------------------ the tests
def test_the_documents_have_command_blocks_and_every_skip_says_why():
    assert len(ALL) >= 10, "the parser found too few blocks"
    assert any(Path(b.doc).name == "README.md" for b in ALL)
    assert any(Path(b.doc).name != "README.md" for b in ALL)
    skipped = [b for b in ALL if b.skip is not None]
    assert all(b.skip for b in skipped), "a docs-skip must give its reason"
    assert len(skipped) <= len(ALL) // 2, "most blocks must run, not be skipped"
    for b in skipped:
        print(f"skipped {_id(b)}: {b.skip}")


def test_every_page_of_the_public_repository_is_reached():
    """Every public page is run: the crawl from the README reaches every Markdown page of the
    public repository (in the repository the pages are written in, its top-level pages here and
    every page against the export's own list, in a test of its own), and every page it links is
    there."""
    pages, dangling = crawl()
    assert not dangling, f"a public page links a page that is not there: {dangling}"
    assert "README.md" in pages and len(pages) > 1, pages
    top = {p.name for p in _TOP.glob("*.md")}
    if _TOP == ROOT:                           # the public repository: every page is public
        guide = "docs/GETTING-STARTED.md"
        top |= {posixpath.join(posixpath.dirname(guide), p.name)
                for p in local(guide).parent.glob("*.md")}
    assert not top - set(pages), f"no public page links {sorted(top - set(pages))}"


def test_the_pages_run_on_every_measured_pair():
    """The measured set is read (an empty one, a refused table, would leave the demo alone), and
    each of its pairs is a data source of the blocks."""
    from courant import forks

    assert forks.MEASURED, f"the measured set is empty: {forks.REFUSED}"
    ids = {s.id for s in SOURCES if not isinstance(s, str)}
    assert ids == set(measured_pairs()) and len(ids) == len(forks.MEASURED)


def test_every_runnable_command_is_a_courant_command():
    for b in RUNNABLE:
        for cmd, _ in b.commands:
            assert shlex.split(cmd)[0] == "courant", (
                f"{_id(b)}: {cmd!r} is not a courant command; mark the block with "
                "<!-- docs-skip: why --> if it cannot run in CI")


def test_what_a_command_presumes_is_documented_with_its_code():
    """PRESUMES only holds a command to a code its own pages give for a case without the input."""
    text = "\n".join(p.read_text() for p in DOCS)
    for command, (needs, code, words) in PRESUMES.items():
        assert words in text, f"no public page says that `courant {command}` without {needs} " \
                              f"{words!r}"
        assert str(code) in words


def test_a_case_without_a_monitor_is_documented_as_not_assessable(tmp_path):
    """`courant convergence` on a case directory with no function object's output exits 3 (not
    assessable), and the troubleshooting table does not file that case under exit 4."""
    from courant.data import extract_demo_case

    case = extract_demo_case(tmp_path / "demo")
    shutil.rmtree(case / "postProcessing")
    assert CliRunner().invoke(app, ["convergence", str(case)]).exit_code == 3
    rows = [ln for p in DOCS for ln in p.read_text().splitlines()
            if ln.startswith("| `convergence` |")]
    assert rows, "no troubleshooting row for convergence's exit 4"
    assert all("not 4 but 3" in r for r in rows), rows


@pytest.mark.parametrize("block", RUNNABLE, ids=_id)
def test_a_documented_block_runs_with_its_documented_exit_codes(block, ran):
    rows = ran[_id(block)]
    assert len(rows) >= 1 or not block.commands
    for row in rows:
        assert not row.lock_missing, f"{_id(block)}: <hash> before any `courant spec hash`"
        assert not isinstance(row.exception, Exception) or isinstance(
            row.exception, SystemExit), f"{row.cmd!r} raised {row.exception!r}"
        assert "Traceback" not in row.output, row.cmd
        assert row.exit_code == row.expected, (
            f"{_id(block)}: `{row.cmd}` exited {row.exit_code}, the document says "
            f"{row.expected}\n{row.output[-1500:]}")
        if shlex.split(row.cmd)[1:3] == ["spec", "hash"]:
            assert re.fullmatch(r"[0-9a-f]{64}", row.output.strip().split()[-1])
    assert len(rows) == len(block.commands), f"{_id(block)}: stopped early"


#: PUB-6: the first hour, as the quickstart documents it, each step a command's first words.
FIRST_HOUR = (("doctor",), ("doctor", "./my_case"), ("preflight", "./my_case"),
              ("verify", "./my_case", "--pack"), ("report",), ("spec", "init", "./reference_case"),
              ("spec", "hash"), ("verify", "./agent_case", "--spec"), ("precheck", "./my_case"),
              ("precheck", "--check"))


def test_the_first_hour_ran_with_its_documented_codes(ran, workdir):
    """Each step of the first hour is on a public page and ran there with its page's code, on
    this data (the demo, or a measured pair's fixture)."""
    done = [shlex.split(r.cmd)[1:] for rows in ran.values() for r in rows
            if r.cmd != "env" and r.exit_code == r.expected]
    for step in FIRST_HOUR:
        assert any(args[:len(step)] == list(step) for args in done), (
            f"`courant {' '.join(step)}` did not run with its documented code on "
            f"{workdir.source}")


def test_a_fixture_is_read_as_its_measured_pair(ran, workdir):
    """On a measured pair's fixture the first hour reads that pair, tier 1: the run the pages
    were checked on is the pair, not something judged as another version."""
    if workdir.source == DEMO_SOURCE:
        pytest.skip("the demo data's pair is held by the demo's own tests")
    from courant.case.fingerprint import pair_id
    from courant.verify import verify_path

    result = verify_path(workdir.path / "my_case")
    assert pair_id((result.run.fork, result.run.solver_version)) == workdir.source
    assert result.run.tier == 1 and result.verdict == "accept"
    doctor = [r for rows in ran.values() for r in rows
              if shlex.split(r.cmd)[1:] == ["doctor", "./my_case"]]
    assert doctor and all(re.search(r"\btier\s+1:", r.output) for r in doctor)


def test_the_batch_example_writes_its_junit_file(workdir, ran):
    for b in RUNNABLE:
        if any("--junit" in c for c, _ in b.commands):
            assert (workdir.path / "courant.xml").exists()
            return
    pytest.fail("no documented block writes a JUnit file")


def test_the_documented_verdict_words_are_the_current_ones():
    text = (ROOT / "docs" / "GETTING-STARTED.md").read_text()
    for word in ("accept", "reject", "insufficient"):
        assert f"`{word}`" in text
    assert "insufficient." in text                   # the closed vocabulary is named


def test_the_version_the_documents_name_is_the_release():
    """The documents say which release they describe: Getting started in its opening line, the
    README in the tag it pins the GitHub Action to. On a release each is `courant.__version__`,
    so a release cannot leave a document one version behind. On a development version
    (`X.Y.Z.devN`, main between releases, T-DEV-VERSION) the documents describe the published
    release: every one names the same release, and it is below `courant.__version__`."""
    import courant
    from courant.release import is_release, version_key

    text = (ROOT / "docs" / "GETTING-STARTED.md").read_text()
    named = re.findall(r"^Version (\d+\.\d+\.\d+)\b", text, re.MULTILINE)
    pins = [(doc.name, v) for doc in DOCS
            for v in re.findall(r"courant-gate@v(\d+\.\d+\.\d+)", doc.read_text())]
    assert pins, "no document pins the Action to a release: the README's example is gone"
    if is_release(courant.__version__):
        assert named == [courant.__version__], (
            f"GETTING-STARTED.md names {named or 'no version'}; this is Courant "
            f"{courant.__version__}: change its opening line ('Version X.Y.Z.') when the "
            "version changes")
        assert all(v == courant.__version__ for _, v in pins), (
            f"a document pins the Action to another release than {courant.__version__}: {pins}")
        return
    assert len(named) == 1, f"GETTING-STARTED.md names {named or 'no version'}, not one release"
    release = named[0]
    assert all(v == release for _, v in pins), (
        f"the documents name different releases: GETTING-STARTED.md {release}, pins {pins}")
    assert is_release(release) and version_key(release) < version_key(courant.__version__), (
        f"the documents name {release}, not a release below this build {courant.__version__}")


def test_the_documents_ran_with_the_verdict_cache_outside_home(ran):
    """The batch block writes to a temporary cache, not to the developer's ~/.cache (GATE-11)."""
    cache = Path(ran["__cache_dir__"][0].output)
    assert not cache.is_relative_to(Path.home() / ".cache")
    assert any(cache.rglob("*")), "the documented batch block wrote nothing to the fixture's cache"
