"""Following a solver log that is still being written (Tech Bible §06).

``courant watch`` attaches to a solve that is already running, or about to be.
That means reading a file whose author is a separate process which may not have
started yet, may be writing faster than we read, and may — when the engineer
re-runs after a fix — replace the file underneath us mid-read.

Handling those three cases is the whole job, and each one is a real thing that
happens on a cluster rather than a hypothetical:

  * **The file does not exist yet.** ``courant watch`` is typed *before*
    ``simpleFoam > log.simpleFoam``, because that is the natural order and
    because on a scheduler the solve starts whenever the queue says so. Waiting
    is the correct behaviour, not an error.
  * **The file is truncated.** A re-run with the same redirect resets the file
    to zero bytes. For this product that is not corruption — it is the *most
    important* event in the loop: the run being verified after a fix. It is
    reported as a restart, not swallowed.
  * **The file is replaced.** Log rotation, or a re-run with ``>`` creating a
    new inode. Same signal, detected by inode rather than size.

We always read from byte 0, never from the tail. Attaching to a solve that is
already 4,000 iterations in and diagnosing only what happens next would mean
diagnosing without the residual history, which is most of the evidence. It also
makes every offset an absolute file offset, so a reader can key events on it.
"""

from __future__ import annotations

import gzip
import os
import re
import stat
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from courant.case.reads import reading

#: How often to look for new bytes. Solver logs are written in bursts of a few
#: hundred bytes per iteration; polling is both simpler and more portable than
#: inotify/FSEvents, and 250ms is far below human perception on a live display.
POLL_INTERVAL = 0.25

#: Give up waiting for a log that never appears. Long enough to survive a
#: scheduler queue of a few minutes; short enough that a typo in the path does
#: not hang a terminal all night.
DEFAULT_START_TIMEOUT = 600.0

#: Silence long enough to mean "the solver is done, or wedged". OpenFOAM writes
#: at least one line per iteration, and an iteration that takes longer than this
#: on any real case is itself the anomaly the watcher exists to report.
DEFAULT_IDLE_TIMEOUT = 120.0

READ_SIZE = 1 << 20        # 1 MiB per poll — bounds memory on a fast solve


@dataclass(frozen=True, slots=True)
class Chunk:
    """New log text, and where it came from."""

    text: str
    offset: int                 # absolute byte offset this chunk starts at
    restarted: bool = False     # the file was truncated or replaced before this


class LogTail:
    """Follow a growing file, yielding chunks until it stops growing.

    Not a general-purpose ``tail -f``: it is specialised to the one thing the
    agent needs, which is a byte-accurate, restart-aware stream with a bounded
    definition of "finished".
    """

    def __init__(
        self,
        path: str | Path,
        *,
        poll_interval: float = POLL_INTERVAL,
        start_timeout: float = DEFAULT_START_TIMEOUT,
        idle_timeout: float | None = DEFAULT_IDLE_TIMEOUT,
        clock=time.monotonic,
        sleep=time.sleep,
    ) -> None:
        self.path = Path(path)
        self.poll_interval = poll_interval
        self.start_timeout = start_timeout
        self.idle_timeout = idle_timeout
        self._clock = clock
        self._sleep = sleep
        self._stopped = False
        self.position = 0
        self._inode: int | None = None
        # The first bytes this file had when we read them. Linux reuses a deleted file's inode
        # number at once, so a replacement can keep the inode; a different head shows it.
        self._head: bytes = b""

    def stop(self) -> None:
        """Ask the follow loop to finish. Safe from a signal handler."""
        self._stopped = True

    # -- waiting ------------------------------------------------------------

    def wait_for_file(self) -> bool:
        """Block until the log appears. False if it never did."""
        deadline = self._clock() + self.start_timeout
        while not self._stopped:
            if self.path.exists():
                return True
            if self._clock() >= deadline:
                return False
            self._sleep(self.poll_interval)
        return False

    # -- following ----------------------------------------------------------

    def follow(self) -> Iterator[Chunk]:
        """Yield chunks until the file goes quiet, or ``stop()`` is called.

        Ends by returning, never by raising, so a caller's ``for`` loop is also
        its shutdown path: whatever stops the stream, the run still gets
        verified and reported.
        """
        if not self.wait_for_file():
            return

        last_data_at = self._clock()

        while not self._stopped:
            restarted = self._detect_restart()
            text = self._read_new()

            if text:
                yield Chunk(text=text, offset=self.position - len(text.encode()),
                            restarted=restarted)
                last_data_at = self._clock()
            elif restarted:
                # The file was replaced but nothing is in it yet. Tell the
                # caller now rather than sitting on it: this is the re-run
                # starting, and the display should say so.
                yield Chunk(text="", offset=0, restarted=True)
                last_data_at = self._clock()
            elif self.idle_timeout is not None and (
                self._clock() - last_data_at >= self.idle_timeout
            ):
                return

            self._sleep(self.poll_interval)

    def read_all(self) -> str:
        """Everything written so far, without following. For a finished run."""
        if not self.path.exists():
            return ""
        self._detect_restart()
        return self._read_new()

    # -- internals ----------------------------------------------------------

    def _detect_restart(self) -> bool:
        """True if the file was truncated or replaced since the last read."""
        try:
            stat = self.path.stat()
        except FileNotFoundError:
            # Deleted mid-run. Treat the next appearance as a restart rather
            # than resuming at a stale offset into a different file.
            self._inode, self.position, self._head = None, 0, b""
            return False

        replaced = self._inode is not None and stat.st_ino != self._inode
        truncated = stat.st_size < self.position
        if not replaced and not truncated and self._head:
            replaced = self._read_head(len(self._head)) != self._head
        self._inode = stat.st_ino

        if replaced or truncated:
            self.position, self._head = 0, b""
            return True
        return False

    def _read_head(self, n: int) -> bytes:
        try:
            with self.path.open("rb") as handle:
                return handle.read(n)
        except FileNotFoundError:
            return b""

    def _read_new(self) -> str:
        """Bytes since ``position``, decoded leniently."""
        try:
            with self.path.open("rb") as handle:
                handle.seek(self.position)
                raw = handle.read(READ_SIZE)
        except FileNotFoundError:
            return ""

        if not raw:
            return ""

        # A chunk boundary can split a multi-byte character. Dropping the
        # partial tail and rewinding is what keeps offsets byte-exact — decoding
        # with `errors="replace"` would silently change the length.
        text, consumed = _decode_whole_characters(raw)
        if self.position < HEAD_BYTES:
            self._head = (self._head + raw[:consumed])[:HEAD_BYTES]
        self.position += consumed
        return text


#: How many of a log's first bytes identify it (a solver banner, then the case header).
HEAD_BYTES = 256


def _decode_whole_characters(raw: bytes) -> tuple[str, int]:
    """Decode as much valid UTF-8 as possible; return the text and bytes used."""
    for cut in range(len(raw), max(len(raw) - 4, -1), -1):
        try:
            return raw[:cut].decode("utf-8"), cut
        except UnicodeDecodeError:
            continue
    # Not a truncation problem — genuinely invalid bytes. Solver logs are ASCII
    # in practice; a binary blob in one is not worth stalling a run over.
    return raw.decode("utf-8", errors="replace"), len(raw)


def wait_for_log(
    case_dir: str | Path,
    *,
    timeout: float = DEFAULT_START_TIMEOUT,
    poll_interval: float = 1.0,
    on_wait: Callable[[], None] | None = None,
    clock=time.monotonic,
    sleep=time.sleep,
) -> Path | None:
    """Wait for a solver log to appear in a case directory.

    ``LogTail`` can already wait for a *named* file that does not exist yet. This
    is the case where we do not know the name either, which is the normal one:
    an engineer opens two panes and types ``courant watch .`` in the first
    before ``simpleFoam > log.simpleFoam`` in the second. Exiting with "no log
    found" would make the tool demand an ordering the engineer did not choose.
    """
    deadline = clock() + timeout
    announced = False
    while True:
        found = find_log(case_dir)
        if found is not None:
            return found
        if clock() >= deadline:
            return None
        if on_wait is not None and not announced:
            on_wait()
            announced = True
        sleep(poll_interval)


#: OpenFOAM utilities that write a `log.<name>` beside the solver's. Named
#: rather than inferred because the decisive one runs *after* the solver:
#: `reconstructPar` is the last step of every parallel workflow, so its log is
#: always newer than the solve it belongs to.
_UTILITIES = frozenset({
    "blockMesh", "snappyHexMesh", "decomposePar", "reconstructPar",
    "reconstructParMesh", "checkMesh", "setFields", "mapFields", "topoSet",
    "createPatch", "extrudeMesh", "surfaceFeatureExtract", "renumberMesh",
    "transformPoints", "refineMesh", "splitMeshRegions", "foamDictionary",
    "changeDictionary", "redistributePar", "collapseEdges", "zipUpMesh",
})
#: Under `--checks next` (`log.post_process`, T-MULTI-REGION): the post-processing utility, ESI's
#: `postProcess` and OpenFOAM.org's `foamPostProcess`. It prints `Time = <t>` for each time it
#: processes and runs after the solve, so it ranked level with the solver's log and, newer, won.
_POST_PROCESS = frozenset({"postProcess", "foamPostProcess"})


def _utilities(checks: str = "default") -> frozenset[str]:
    """The known utilities under `checks` (GATE-13)."""
    from courant.verify.checks import enabled

    return _UTILITIES | _POST_PROCESS if enabled("log.post_process", checks) else _UTILITIES

#: A solver iterates; a utility does not. Either marker is decisive.
_TIME_LOOP = re.compile(r"^(?:Starting time loop|Time = )", re.MULTILINE)


def _iterates(head: str, step_marker: bool = False) -> bool:
    """Whether the head shows a time loop (`_TIME_LOOP`); with `step_marker` (TRD VER-36,
    `log.step_marker`, by default from 1.1.0) also a line beginning with the step marker of the
    solver its Exec line names (`time_markers.step_marker_of`: electrostaticFoam's
    `Iteration = `, the solid-displacement solvers' `Iteration: `, shallowWaterFoam's ` Time = `),
    so such a run ranks as a solve."""
    if _TIME_LOOP.search(head):
        return True
    if not step_marker:
        return False
    from courant.events.time_markers import step_marker_of

    marker = step_marker_of(head)
    return marker is not None and re.search(rf"^{re.escape(marker)}\S", head, re.MULTILINE) is not None

#: Every OpenFOAM log opens with a banner naming what produced it.
_EXEC_LINE = re.compile(r"^Exec\s*:\s*(\S+)", re.MULTILINE)


def _by_exec_lines(head: str, utilities: frozenset[str], *,
                   step_marker: bool = False) -> int | None:
    """Under `--checks next` (`log.post_process`; the verdict-path audit, VPA-INGEST-1): the rank
    from every `Exec :` line of the head, not its first. A program that is a solver
    (`solvers.names_a_solver`, the one reading) run without `-postProcess` is a solve; a solver run
    with `-postProcess` (`buoyantSimpleFoam -postProcess -func wallHeatFlux`) only post-processes
    the times on disk, printing `Time = ` for each and, with a function that solves an equation,
    residuals, so it is a utility's log, as `postProcess` is; so is a known utility. A log that
    opens with a utility and then runs the solver (`(blockMesh; simpleFoam) > log.run`) is the
    solve's. None when no Exec line was read."""
    from courant.case.solvers import exec_lines, names_a_solver

    execs = exec_lines(head)
    if not execs:
        return None
    if any(names_a_solver(e.program) and "-postProcess" not in e.args
           and e.program not in utilities for e in execs):
        return 2 if _iterates(head, step_marker) else 1
    if all(e.program in utilities or "-postProcess" in e.args for e in execs):
        return 0
    return 2 if _iterates(head, step_marker) else 1


def _log_rank(path: Path, utilities: frozenset[str] = _UTILITIES, *,
              every_exec: bool = False, deep: bool = False, step_marker: bool = False) -> int:
    """2 = a solve · 1 = unknown · 0 = a known utility.

    THE BANNER WINS, and this order is the whole point. The obvious rule —
    "a solver iterates, a utility does not, so look for `Time =`" — is wrong,
    and measurably so: `decomposePar` and `reconstructPar` both print a
    `Time = <t>` line per time directory they touch. Ranking those two by
    content puts them level with the solve they bracket.

    So a log whose `Exec :` line names a known utility is a utility, whatever it
    printed. Content is the fallback for an application we do not have in the
    list, where evidence of a time loop is the best signal available.

    `deep` (`version.banner_depth`, behind `--checks next`) as `_read_head` takes it;
    `step_marker` (`log.step_marker`) as `_iterates` takes it.
    """
    return _rank_head(path, _read_head(path, deep=deep), utilities, every_exec=every_exec,
                      step_marker=step_marker)


def _read_head(path: Path, *, deep: bool = False) -> str | None:
    """The log's head as text, or None when it cannot be read: its first `_head` bytes.

    With `deep` (`version.banner_depth`, behind `--checks next`; P-TAIL-BANNER-DEPTH), when that
    head holds no `Exec :` line, the log is read for its banner as the verdict reads it
    (`courant.forks.banner(deep=True)`, the one reading of where a banner is: its first
    `forks.BANNER_SCAN` characters, past a cluster's preamble too), and the head is the
    `_head`-long window from the banner's `Exec :` line on, so a solver's log whose banner is
    past 64 KB ranks on its banner, not as a log with none. A head that holds an `Exec :` line,
    and every head by default, is read as before."""
    try:                                # VER-14: this head decided which log is the solve's
        with reading(path):
            head = _head(path).decode("utf-8", "replace")
            if deep and _EXEC_LINE.search(head) is None:
                head = _banner_window(path) or head
            return head
    except OSError:
        return None


def _banner_window(path: Path) -> str | None:
    """The `_head`-long text from the log's banner's `Exec :` line on, the banner found by
    `forks.banner(deep=True)` in the log's first `forks.BANNER_SCAN` characters (and one more,
    so a longer log reads as one), decoded as `courant verify` reads a log; None when it finds
    none, and None when the longer read fails (a `.gz` cut short past its first `_head` bytes, a
    file gone since): the head already read then stands, as it is by default.

    Only the window's first `_head` characters rank the log, as a banner-first log's head does,
    so a log written by several applications behind a preamble (`(snappyHexMesh; simpleFoam)`)
    whose first application's output fills the window ranks on that application alone, as the
    same log with no preamble ranks on its first 64 KB."""
    from courant import forks

    try:
        if path.name.endswith(".gz"):
            with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
                text = fh.read(forks.BANNER_SCAN + 1)
        else:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read(forks.BANNER_SCAN + 1)
    except (OSError, EOFError, zlib.error):
        return None
    at = forks.banner(text, deep=True).exec_at
    return None if at is None else text[at:at + _HEAD_SIZE]


def _rank_head(path: Path, head: str | None, utilities: frozenset[str], *,
               every_exec: bool = False, step_marker: bool = False) -> int:
    """`_log_rank` of a log whose head was read (`_read_head`)."""
    if head is None:                    # unread: its name is all there is to go by (T-MANIFEST-3)
        return 0 if _named_utility(path, utilities) else 1

    if every_exec:
        ranked = _by_exec_lines(head, utilities, step_marker=step_marker)
        if ranked is not None:
            return ranked
    exec_match = _EXEC_LINE.search(head)
    if exec_match:
        app = exec_match.group(1).rsplit("/", 1)[-1]
        if app in utilities:
            return 0
        # A named application that is not a known utility: a solver, or a solver
        # we have never heard of. Either way it outranks a utility.
        return 2 if _iterates(head, step_marker) else 1

    if _TIME_LOOP.search(head):
        return 2

    # No banner: not an OpenFOAM log, or truncated before the header was written.
    return 0 if _named_utility(path, utilities) else 1


#: How much of a log's head ranks it (and, under `version.banner_depth`, of the text from its
#: banner on).
_HEAD_SIZE = 64 * 1024


def _head(path: Path, size: int = _HEAD_SIZE) -> bytes:
    """The first `size` bytes of a log, decompressed when its name ends `.gz` (T-GZ-CASE C3). A
    `.gz` head that cannot be decompressed (`EOFError`, `zlib.error`) raises `OSError`, as a file
    that cannot be opened does, so `reading` does not note it and the log is ranked by its name."""
    if path.name.endswith(".gz"):
        try:
            with gzip.open(path, "rb") as fh:
                return fh.read(size)
        except (EOFError, zlib.error) as exc:
            raise OSError(f"{path.name}: {exc}") from exc
    with open(path, "rb") as fh:
        return fh.read(size)


def _named_utility(path: Path, utilities: frozenset[str] = _UTILITIES) -> bool:
    """Whether the log's name is a known utility's (`log.checkMesh`, `checkMesh.log`, and either
    with `.gz`): the one name rule for a log with no banner, a log that cannot be read, and
    `utility_logs`."""
    name = path.name.removesuffix(".gz")
    stem = name[4:] if name.startswith("log.") else Path(name).stem
    return stem in utilities


def find_log(case_dir: str | Path, *, checks: str = "default",
             finished: bool = False) -> Path | None:
    """Guess the log an OpenFOAM run is writing to.

    Convention is ``log.<solver>`` in the case directory — near-universal, and
    what every OpenFOAM tutorial and Allrun script produces.

    NEWEST IS NOT ENOUGH, and the case where it fails is the one we most want to
    work. A parallel workflow is `blockMesh · decomposePar · mpirun solver ·
    reconstructPar`, so the newest `log.*` in a finished parallel case is
    `log.reconstructPar` — a few lines of utility output with no residuals in it.
    Watching that file reports a clean run. Measured on a decomposed cavity case
    that had diverged to a Courant number of 1580: Courant followed
    `log.decomposePar` and returned **Trust Grade A**.

    So: rank by what the file contains, and only then by age. Newest still wins
    among logs of equal rank, which is what makes re-running a case pick up the
    new solve rather than yesterday's.

    A known utility's log is never the run's log. When only those exist (the
    solver's output went elsewhere, or the solver never ran) there is no solver
    log, and None says so; `utility_logs` names what was there. Returning
    `log.checkMesh` made `courant verify` judge a mesh report as the run
    (insufficient, VER-5.5) on a case whose solver had run, without saying why.

    `finished` (the readers of a finished case: `courant verify`, packs, the pre-check; T-GZ-CASE
    C1-C3): when no plain candidate shows a solve (rank 2), each `log.X.gz` whose plain `log.X`
    is absent is ranked with the plain ones on its decompressed head, as the case's unzipped
    copy ranks them, so a plain log that ranks 1 (`log.potentialFoam`) does not hide a gzipped
    solve or a gzipped crash. A plain log that shows a solve is judged as before. Without `finished` (`courant watch`, live) a `.gz` is never followed.

    Under `--checks next` (`log.by_application`, TRD APL-10) a solver's run (its `Exec` names a
    solver, or `system/controlDict`'s `application`) comes before a log of equal banner rank
    that is none (a converter that prints `Time =`); among solver runs the newest wins, and a
    solve of the application that is not the one chosen is recorded (`choose_log`). A plain
    solve settles it, before any `.gz` is read, only when it is a solver's run.
    """
    return choose_log(case_dir, checks=checks, finished=finished).log


@dataclass(frozen=True)
class LogChoice:
    """`find_log`'s answer (`log`), with, under `--checks next` (`log.by_application`, TRD
    APL-10), the case's `application` as read and `application_log`: the newest log of a solve
    whose `Exec` names that application, when that is not `log`. A controlDict left naming an
    older solver (a copied case run with another solver), or a later solve of another solver,
    is then on record, for the verdict to say (no node says it yet)."""

    log: Path | None
    application: str | None = None
    application_log: Path | None = None
    #: Under `log.by_content` (TRD VER-24): the other solver logs ranked (a solve, or a solver's
    #: run), which the verdict names as passed over, by path; () otherwise.
    passed_over: tuple[Path, ...] = ()


def choose_log(case_dir: str | Path, *, checks: str = "default",
               finished: bool = False) -> LogChoice:
    """`find_log`, with what `LogChoice` records.

    Under `log.by_content` (TRD VER-24) the candidates are also every regular file of the case
    root and of its `logs/` whose first `forks.BANNER_SCAN` characters hold a banner
    (`_content_logs`), whatever its name, ranked with the named ones by the same ranking; the
    other solver logs ranked are recorded (`LogChoice.passed_over`)."""
    case = Path(case_dir)
    candidates = [
        p for p in case.glob("log.*")
        if p.is_file() and not p.name.endswith((".gz", ".bak"))
    ]
    candidates += [p for p in case.glob("*.log") if p.is_file()]
    from courant.verify.checks import INPUT_ARCHIVE, LOG_BY_APPLICATION, LOG_BY_CONTENT, enabled

    content = enabled(LOG_BY_CONTENT, checks)
    if content:
        candidates += [p for p in _content_logs(case, gz=False) if p not in candidates]
    archives = enabled(INPUT_ARCHIVE, checks)
    if archives:
        candidates = _not_archives(candidates)
    by_application = enabled(LOG_BY_APPLICATION, checks)
    application = _application(case) if by_application else None
    run, rank, found, named, solves = _best(candidates, checks, application)
    # Under `log.by_application` a plain solve settles it only when it is a solver's run: a
    # gzipped solve is not hidden by a plain converter's log that prints `Time =`.
    settled = rank >= 2 and (not by_application or run)
    if not settled and finished:
        # No plain log shows a solve. Each gzipped log whose plain twin is absent is ranked with
        # the plain ones (banner, then mtime, then path), exactly as the unzipped copy's logs
        # are, so neither `log.potentialFoam` nor a newer crashed `log.simpleFoam.gz` is hidden;
        # a `.gz` beside its own plain file is that file's copy and is not read (T-GZ-CASE
        # rounds 2, 3). Under `log.by_content` the twin is the same path without `.gz`, in the
        # root or in `logs/`.
        if content:
            plain = set(candidates)
            gz = [p for p in case.glob("log.*.gz")
                  if p.is_file() and not p.name.endswith(".bak.gz")]
            gz += [p for p in _content_logs(case, gz=True) if p not in gz]
            gz = [p for p in gz if p.with_name(p.name[:-3]) not in plain]
        else:
            names = {p.name for p in candidates}
            gz = [p for p in case.glob("log.*.gz")
                  if p.is_file() and not p.name.endswith(".bak.gz") and p.name[:-3] not in names]
        if archives:
            gz = _not_archives(gz)
        run, rank, found, named, solves = _best(candidates + gz, checks, application)
    log = found if rank > 0 else None
    passed = tuple(sorted(p for p in solves if p != log)) if content and log is not None else ()
    return LogChoice(log, application, named if named != log else None, passed)


def logs_by_content(case_dir: str | Path, *, finished: bool = False) -> list[Path]:
    """Under `log.by_content` (TRD VER-24): the files of a case that `choose_log` takes as
    candidates by their content (`_content_logs`), the gzipped ones too with `finished`. What
    makes a directory a case for discovery (`courant.verify.batch.run_at`): one finding."""
    case = Path(case_dir)
    return _content_logs(case, gz=False) + (_content_logs(case, gz=True) if finished else [])


def _content_logs(case: Path, *, gz: bool) -> list[Path]:
    """Under `log.by_content` (TRD VER-24): the regular files of the case root and of its `logs/`
    whose first `forks.BANNER_SCAN` characters hold a banner (`_holds_banner`), in path order:
    the `.gz` ones with `gz` (decompressed, as `courant verify` reads them), else the others. A
    backup (`.bak`, `.bak.gz`) is not a run's log, as by name. Only regular files are opened
    (`courant.case.reads`: a FIFO or a device is never opened), and a `logs/` outside the MCP
    roots is not listed. A dot file (`.DS_Store`; discovery skips dot paths too) and Courant's
    own output (`_own_output`) are never opened, so neither is an input; an archive that holds a
    log is not one (`_not_archives`)."""
    from courant.case.reads import is_dir, kind, may_read

    found = []
    for where in (case, case / "logs"):
        if where != case and not (is_dir(where) and may_read(where)):
            continue
        try:
            entries = sorted(where.iterdir())
        except OSError:
            continue
        for p in entries:
            if p.name.endswith((".bak", ".bak.gz")) or p.name.endswith(".gz") != gz \
                    or p.name.startswith("."):
                continue
            if kind(p, stat.S_ISREG) and not _own_output(p) and _holds_banner(p):
                found.append(p)
    return _not_archives(found)


def _not_archives(paths: list[Path]) -> list[Path]:
    """`paths` less the archives among them, told by their bytes (`ingest.archive_kind`, TRD
    VER-25): a tar holds its members' bytes as written, so one that holds the run's log shows
    its banner, but it is not a log, and is never chosen as the run's (T-IN-REFUSE's review).
    Each file is noted once read (VER-14); one that cannot be read is kept, for the ranking to
    say. An archive given as the path, or named as the log, is
    refused where it is read (`ingest.read_log`)."""
    from courant.verify.ingest import archive_kind

    kept = []
    for p in paths:
        try:
            with reading(p):
                if archive_kind(p) is not None:
                    continue
        except OSError:                 # not read here: the ranking says why, as before
            pass
        kept.append(p)
    return kept


#: The files the running command writes, by (device, inode), besides its standard output and
#: error: `courant verify --html F` (`own_outputs`).
_OWN_OUTPUTS: ContextVar[frozenset[tuple[int, int]]] = ContextVar("courant_own_outputs",
                                                                  default=frozenset())


@contextmanager
def own_outputs(*paths: str | Path | None) -> Iterator[None]:
    """In the block, the files at `paths` that exist are the command's own output, never read for
    a banner (`_own_output`): a report written into the case on an earlier run is not an input
    of the next (TRD VER-24, VER-14)."""
    ids = set(_OWN_OUTPUTS.get())
    for p in paths:
        if p is None:
            continue
        try:
            st = os.stat(p)
        except (OSError, ValueError):
            continue
        ids.add((st.st_dev, st.st_ino))
    token = _OWN_OUTPUTS.set(frozenset(ids))
    try:
        yield
    finally:
        _OWN_OUTPUTS.reset(token)


def _own_output(path: Path) -> bool:
    """Whether `path` is the file this process writes its output to: its standard output or
    error (`courant verify --json > case/verdict.json`), or a file `own_outputs` names. Told by
    the file's identity (`os.stat`, which opens nothing), never by its name or its bytes."""
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return False
    ids = set(_OWN_OUTPUTS.get())
    for fd in (1, 2):
        try:
            out = os.fstat(fd)
        except OSError:
            continue
        ids.add((out.st_dev, out.st_ino))
    return (st.st_dev, st.st_ino) in ids


def _holds_banner(path: Path) -> bool:
    """Whether the file's first `forks.BANNER_SCAN` characters hold a banner
    (`forks.banner(deep=True)`, the one reading of where a banner is): its first `_HEAD_SIZE`
    bytes are read, and only a file longer than that is read on, to `BANNER_SCAN` and no further
    (`_banner_window`). Noted in the manifest once read, whether it holds one or not (VER-14:
    read means listed; what it holds decided whether it is the run's log). A file that cannot be
    read, or is outside the MCP roots, holds none and is not noted."""
    from courant import forks

    try:
        with reading(path):
            raw = _head(path)
            if forks.banner(raw.decode("utf-8", "replace"), deep=True).exec_at is not None:
                return True
            return len(raw) >= _HEAD_SIZE and _banner_window(path) is not None
    except OSError:
        return False


def solver_section(log_text: str) -> tuple[int, int, tuple[str, ...]] | None:
    """Under `log.by_content` (TRD VER-24): (start, end, the programs in order) of the solver's
    section of a log written by several applications (a scheduler file holding blockMesh,
    decomposePar, the solver and reconstructPar): from the top of the solver's banner to the top
    of the next application's (`forks.banner_top`), a banner the parser's section rule says
    starts one (`parser.starts_section`, P-LOG-SECTIONS): a child process's banner written
    mid-run (`systemCall`) ends nothing. The solver is the last `Exec :` line naming a
    solver (`solvers.names_a_solver`, as `solvers.solver_exec` reads it) run without
    `-postProcess` (as `_runs` reads a solve). None when the log is one application's, when no
    application in it is a solver, or when the section is the whole log. Cut before the parser
    sees the log: no second parser."""
    from courant import forks
    from courant.case import solvers
    from courant.watcher.parser import starts_section

    # The very matches `solvers.exec_lines` reads, so the i-th `Exec` is the i-th match.
    found = list(solvers._EXEC_LINE.finditer(log_text))
    if len(found) < 2:
        return None
    execs = solvers.exec_lines(log_text)
    i = solvers.judged_exec(execs)
    if i is None:
        return None
    start = forks.banner_top(log_text, found[i].start(), found[i - 1].end() if i else 0)
    # The section ends at the first later banner that starts an application (P-LOG-SECTIONS,
    # the parser's one rule, `parser.starts_section`), not at a child's written mid-run.
    stops = [m.start() for m in found[i + 1:]] + [len(log_text)]
    j = next((k for k in range(i + 1, len(found))
              if starts_section(log_text, found[k].start(), stops[k - i])), None)
    end = (forks.banner_top(log_text, found[j].start(), found[j - 1].end())
           if j is not None else len(log_text))
    if start == 0 and end == len(log_text):
        return None
    return start, end, tuple(e.program for e in execs)


def _application(case: Path) -> str | None:
    """`system/controlDict`'s `application`, read by the case reader's one reading of it
    (`_foam_reader.application`: guarded, confined, noted in the manifest), or None when it is
    not there or cannot be read. Asked only under `--checks next` (`log.by_application`, TRD
    APL-10)."""
    from courant.case._foam_reader import application

    return application(case)


def _runs(head: str | None, application: str | None) -> tuple[bool, bool]:
    """(whether the log is a solver's run, whether it is the application's). A solver's run: an
    `Exec` line that names a solver (`solvers.names_a_solver`, the one reading: the tables' and
    any `*Foam`) or the case's `application`. An `Exec` run with `-postProcess` only
    post-processes and is neither."""
    from courant.case.solvers import exec_lines, names_a_solver

    programs = [e.program for e in exec_lines(head) if "-postProcess" not in e.args]
    named = bool(application) and application in programs
    return named or any(names_a_solver(p) for p in programs), named


def _best(candidates: list[Path], checks: str, application: str | None = None
          ) -> tuple[bool, int, Path | None, Path | None, tuple[Path, ...]]:
    """(whether the chosen log is a solver's run, its banner rank, the chosen log, the newest
    log of a solve of `application`, every candidate that is a solve or a solver's run) over
    `candidates`; (False, 0, None, None, ()) when there are none. Rank 0 is a known utility's
    log, never the run's. Without `log.by_application` the choice is the banner's rank, then
    age, then path, and the rest is False, None and ().

    Under `--checks next` (`log.by_application`, TRD APL-10) a solver's run (`_runs`) comes
    before a log of equal rank that is none, then age, then path. The banner's rank comes first,
    so a known solver run with no time loop (`log.potentialFoam`, rank 1) never outranks a solve
    (rank 2); among solver runs the newest wins, so a controlDict left naming an older solver
    does not choose a superseded run (it is recorded instead). RM-39's elbow: after
    `log.icoFoam`, its Allrun writes `log.foamMeshToFluent` and `log.foamDataToFluent`, a
    converter that prints `Time = ` for each time it converts and is no known utility; newer and
    of equal rank, it was judged as the run."""
    if not candidates:
        return False, 0, None, None, ()
    from courant.verify.checks import BANNER_DEPTH, LOG_BY_APPLICATION, LOG_STEP_MARKER, enabled

    utilities = _utilities(checks)
    every = enabled("log.post_process", checks)
    deep = enabled(BANNER_DEPTH, checks)                # P-TAIL-BANNER-DEPTH, behind next
    marker = enabled(LOG_STEP_MARKER, checks)           # VER-36, behind next
    if not enabled(LOG_BY_APPLICATION, checks):
        rank, _, best = max((_log_rank(p, utilities, every_exec=every, deep=deep,
                                       step_marker=marker),
                             p.stat().st_mtime, p)
                            for p in candidates)
        return False, rank, best, None, ()
    keyed, named = [], []
    for p in candidates:
        head = _read_head(p, deep=deep)
        rank = _rank_head(p, head, utilities, every_exec=every, step_marker=marker)
        run, its = _runs(head, application) if rank > 0 else (False, False)
        mtime = p.stat().st_mtime
        keyed.append((rank, run, mtime, p))
        if its:
            named.append((rank, mtime, p))
    rank, run, _, best = max(keyed)
    solves = tuple(p for r, is_run, _, p in keyed if r >= 2 or is_run)
    return run, rank, best, (max(named)[2] if named else None), solves


def utility_logs(case_dir: str | Path, *, checks: str = "default",
                 finished: bool = False) -> list[str]:
    """The known utilities' logs in a case directory, by name: what `find_log` passed over. With
    `finished`, `log.<utility>.gz` too, as `find_log(..., finished=True)` ranks them."""
    case = Path(case_dir)
    utilities = _utilities(checks)
    names = {p.name for p in case.glob("log.*")}
    return sorted(p.name for p in case.glob("log.*")
                  if p.is_file() and (finished or not p.name.endswith(".gz"))
                  and not (p.name.endswith(".gz") and p.name[:-3] in names)   # a plain twin's copy
                  and _named_utility(p, utilities))
