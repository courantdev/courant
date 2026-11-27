"""Which OpenFOAM fork and version produced a run, and the set the error rates were measured on
(TRD ADP-1, VER-5.10).

ARC-14 keeps every fork and version out of the decision code: they live in the adapters, and
this module is the one that reads the version. The decision code asks it one question,
`SolverVersion.measured`, and names neither a fork nor a version.

**Where the version is read**, in order, and the first that names one wins:

1. The solver log's banner, before its first `Exec :` line in the log's first `LOG_HEAD`
   (64 KB) characters, as in 0.7.x; under `--checks next` (`version.banner_depth`, 0.8.0,
   P-BANNER-DEPTH) wherever it is in the log's first `BANNER_SCAN` (4,194,304) characters
   (`banner`: after a cluster's preamble too; never the whole of a long log). The committed
   ESI v2406 runs print
   `| Version:  2406 |`, `| Website:  www.openfoam.com |` and
   `Build  : _be01ca78-20240625 OPENFOAM=2406 version=2406`; older ESI releases print
   `Version:  v2012`. The Foundation fork prints `| Website:  https://openfoam.org`,
   `| Version:  12` and `Build  : 12-<commit>` (`dev` for its development line). The `Build`
   line gives the version before the `Version` line does. The website names the project: where
   it and the version's numbering disagree, the website is believed (foam-extend, OpenCFD's own
   2.x releases on www.OpenFOAM.com) or, failing a project that explains them (another fork's
   website, or one of neither fork), the fork is left unread. A fork's website alone names it
   and no version.
2. When the log has no banner (a window cut from a longer log, a stripped one), the header of a
   file the run wrote: the files of the latest time directory after 0, by name, dotfiles left
   out, until one names a fork. Under `--checks next` (`fields.log_time`, VER-7b) the latest
   no later than the log's last time step, as the field checks read it: a later one belongs to
   another run (the final review of 0.6.0, 21 Oct 2026).

What the run did not write is never taken for the version it was solved on: `system/controlDict`
is an input, which may have been copied from another version's tutorial. When nothing the run
wrote names a fork, what its header names is kept apart (`SolverVersion.given`) and said in the
not-checked line only; the fork and version stay unread, as with no banner. Every file read
joins the manifest (VER-14). Nothing is guessed from a path, a host name or a solver's name: a
`Case :` line can lie, and a solver exists in both forks.

**The measured set** is `MEASURED`, the one definition: the gate's error rates (the
certification matrix, `courant/data/certification.json`) were measured on the pinned ESI v2406
image only. A version
outside it is reported by default (a not-checked line); VER-5.10, behind `--checks next` in
0.6.0 (GATE-13), makes a provisional accept on it `insufficient`. A version that could not be
read is said to be unread, and judged as before by default; VER-5.18, behind `--checks next`
from 0.8.0 (`version.unread`), makes a provisional accept on it `insufficient` too.

The banner's place is read once (`banner`); the ranks it prints (`nprocs`) and the program it
names (`exec_program`) start from it: under the default the first of each in the log's first
`NPROCS_HEAD` characters, as in 0.7.x, and under `version.banner_depth` the same, or, when that
head holds none, the one in the banner's own lines.

The not-checked lines are templates in `courant.verify.sentences` (GATE-4: each carries the
`fork` cause there); this module fills them in.
"""

from __future__ import annotations

import gzip
import os
import re
import zlib
from dataclasses import dataclass, replace

#: ADP-1, VER-5.10: the (fork, version) pairs the gate's error rates were measured on: the
#: certification matrix ran on the pinned ESI v2406 image (`packaging/images.lock`,
#: `courant.config.OPENFOAM_IMAGE`). Every sentence that names the measured set reads it here.
MEASURED: frozenset[tuple[str, str]] = frozenset({("esi", "v2406")})

#: The forks and projects, as `run.fork` writes them, to the name a reader sees. `opencfd` is
#: OpenCFD's own releases (2.x and earlier, www.OpenFOAM.com), before the Foundation's.
FORKS: dict[str, str] = {"esi": "ESI", "foundation": "Foundation", "opencfd": "OpenCFD",
                         "foam-extend": "foam-extend"}

#: How much of a log's text before its banner's `Exec :` line is read for the banner (the banner
#: itself is about 1 KB), and how much of the head is read when the log has no `Exec :` line.
LOG_HEAD = 64 * 1024
#: How far into a log its banner is looked for, in characters (P-BANNER-DEPTH). A job on a
#: cluster can write thousands of lines before the solver prints its banner: on 7 of the 8 public
#: OHC-1 logs of RRD RM-42, 1,038 to 8,200 lines of login notices and `numactl` output put the
#: first `Exec :` line 68,214 to 539,756 characters in, past `LOG_HEAD`, and the fork, the version
#: and `nProcs` went unread. Bounded, so a log of many gigabytes is never scanned whole: only the
#: first `BANNER_SCAN` characters are ever looked at, and a reader streaming a log needs to hand
#: over no more than `BANNER_SCAN + 1` of them (the one more tells it the log goes on).
BANNER_SCAN = 4 * 2**20
#: The 0.7.x reading of a banner's `nProcs` and first `Exec :` line: the log's first this many
#: characters (`nprocs`, `exec_program`), kept by default and read first under
#: `version.banner_depth`.
NPROCS_HEAD = 20_000
#: Under `version.banner_depth`, when the banner's `Exec :` line is past `LOG_HEAD`: how much of
#: the text before it is read for the fork and version. The banner itself is about 1 KB, so a
#: cluster's preamble further up (a login notice naming its own website) is not read for it.
BANNER_BEFORE = 4096
#: How far past its `Exec :` line a banner's `nProcs` is looked for (a banner is about 12 lines;
#: `courant.case.solvers` reads each application's banner the same way).
BANNER_AFTER = 2000
#: A dictionary's header comment is its first lines; this much of a file is read for it.
FILE_HEAD = 2048

LOG_BANNER = "the solver log's banner"
CONTROL_DICT = os.path.join("system", "controlDict")

# `[ \t]*`, never `\s*`, around a key's colon: an empty `Build  :` must not take the next line
# for its value.
_EXEC = re.compile(r"^Exec[ \t]*:", re.MULTILINE)
#: The program an `Exec :` line names (its first word, the directory kept as written).
_EXEC_PROGRAM = re.compile(r"^Exec[ \t]*:[ \t]*(\S+)", re.MULTILINE)
#: A solver's time step: output of the run, never of a banner or what came before it.
_STEP = re.compile(r"^Time = ", re.MULTILINE)
#: `nProcs : N`, printed in the banner of a parallel run only.
_NPROCS = re.compile(r"^nProcs[ \t]*:[ \t]*(\d{1,9})", re.MULTILINE)
_BUILD = re.compile(r"^Build[ \t]*:[ \t]*(?P<value>[^\n]*)$", re.MULTILINE)
_VERSION = re.compile(r"\|[ \t]*Version:[ \t]*(?P<value>[^\s|]+)")
_WEBSITE = re.compile(r"\|[ \t]*Web(?:site)?:[ \t]*(?P<value>[^\s|]+)", re.IGNORECASE)

_ESI_BUILD = re.compile(r"\b(?:OPENFOAM|version)=(?P<n>\d{4})\b")
_TOKEN = re.compile(r"\bOpenFOAM-(?P<value>[\w.+]+)", re.IGNORECASE)
_FOUNDATION_BUILD = re.compile(r"^(?P<value>\d{1,2}(?:\.(?:\d+|x))*|dev)-[0-9a-f]{6,}\b")
_ESI_VERSION = re.compile(r"^v?(?P<n>\d{4})\+?$")             # 2406, v2406, v1712+
_ESI_PLUS = re.compile(r"^v\d+(?:\.\d+)+\+?$")                # v3.0+ (OpenFOAM+)
_FOUNDATION_VERSION = re.compile(r"^(?:\d{1,2}(?:\.(?:\d+|x))*|dev)$")   # 12, 2.3.0, 5.x, dev


@dataclass(frozen=True)
class SolverVersion:
    """What ADP-1 read: the fork (`esi`, `foundation`) and the version (`v2406`, `12`), each
    `None` when not read, where they were read (the log's banner, or the header of a file the
    run wrote), and whether the case's file headers were searched (a case directory whose log
    has no banner). `given` is what `system/controlDict`'s header names when nothing the run
    wrote names a fork: an input, said in the not-checked line and never in `fork`, `version`
    or `measured`. `searched` is set, to `BANNER_SCAN`, when the log is longer than that and no
    banner was found in its first `searched` characters: the rest was not searched, and the
    not-checked line says so."""

    fork: str | None = None
    version: str | None = None
    source: str | None = None
    headers_searched: bool = False
    given: SolverVersion | None = None
    searched: int | None = None

    @property
    def measured(self) -> bool | None:
        """VER-5.10's one question. True inside the measured set, False outside it, None when
        that cannot be told: nothing read, a fork the set holds with no version, a version it
        holds with no fork, or only an input's header (`given`), which never counts."""
        if (self.fork, self.version) in MEASURED:
            return True
        if self.fork is not None and self.fork not in {fork for fork, _ in MEASURED}:
            return False
        if self.version is not None and self.version not in {v for _, v in MEASURED}:
            return False
        return None

    @property
    def label(self) -> str | None:
        return label(self.fork, self.version)


def label(fork: str | None, version: str | None) -> str | None:
    """`OpenFOAM v2512 (ESI)`, `OpenFOAM 12 (Foundation)`, `OpenFOAM v2406 (fork not told)`;
    None when nothing was read."""
    if fork is None:
        return f"OpenFOAM {version} (fork not told)" if version else None
    name = FORKS.get(fork, fork)
    return f"OpenFOAM {version} ({name})" if version else f"OpenFOAM ({name}, version not read)"


def measured_label() -> str:
    """The measured set, as a reader sees it: `OpenFOAM v2406 (ESI)`."""
    return " and ".join(label(f, v) or "" for f, v in sorted(MEASURED))


# ---------------------------------------------------------------- reading a banner
def _classify(token: str) -> tuple[str, str] | None:
    token = token.strip()
    m = _TOKEN.search(token)
    if m:
        token = m.group("value")
    m = _ESI_VERSION.match(token)
    if m:
        return "esi", f"v{m.group('n')}"
    if _ESI_PLUS.match(token):
        return "esi", token
    if _FOUNDATION_VERSION.match(token):
        return "foundation", token
    return None


def _from_build(value: str) -> tuple[str, str] | None:
    m = _ESI_BUILD.search(value)
    if m:
        return "esi", f"v{m.group('n')}"
    m = _TOKEN.search(value)
    if m:
        return _classify(m.group("value"))
    m = _FOUNDATION_BUILD.match(value.strip())
    if m:
        return "foundation", m.group("value")
    m = re.match(r"v(\d{4})\b", value.strip())
    return ("esi", f"v{m.group(1)}") if m else None


#: What `_website` gives for the website of a project that is neither fork nor foam-extend.
_OTHER_PROJECT = "another project"


def _website(value: str) -> str:
    """The project a banner's website names: a fork, foam-extend (and its extend-project
    forerunner), or `_OTHER_PROJECT` for any other website, whose numbering names no fork."""
    value = value.lower()
    if "foam-extend" in value or "extend-project" in value:
        return "foam-extend"
    if "openfoam.com" in value:
        return "esi"
    if "openfoam.org" in value:
        return "foundation"
    return _OTHER_PROJECT


def from_banner(text: str) -> tuple[str | None, str | None]:
    """(fork, version) from an OpenFOAM banner: a log's head, or a dictionary's header comment.
    (None, None) when the text names neither."""
    m = _BUILD.search(text)
    found = _from_build(m.group("value")) if m else None
    if found is None:
        m = _VERSION.search(text)
        found = _classify(m.group("value")) if m else None
    m = _WEBSITE.search(text)
    site = _website(m.group("value")) if m else None
    if found is None:
        return (None if site == _OTHER_PROJECT else site), None
    fork, version = found
    if site is None or site == fork:
        return found
    # The website and the version's numbering name different projects: the numbering alone
    # never names the fork then.
    if site == "foam-extend":
        return site, version                 # foam-extend numbers its releases as 4.1, 5.0
    if site == "esi" and fork == "foundation":
        return "opencfd", version            # 2.0.1 on www.OpenFOAM.com: OpenCFD's own release
    return None, version                     # another fork's website, or neither fork's


@dataclass(frozen=True)
class Banner:
    """Where a log's banner is (P-BANNER-DEPTH): the one reading of its place, which the fork
    and version (`read`), the ranks (`nprocs`) and the program the banner names
    (`exec_program`) all start from.

    `text` is what is read for the fork and version: the text before the log's first `Exec :`
    line, from the log's start when that line is within `LOG_HEAD` (as in 0.7.x), else (under
    `version.banner_depth` only) the `BANNER_BEFORE` characters before it; when no banner is
    found, the log's first `LOG_HEAD` characters. `exec_at` is where that `Exec :` line starts
    (None: no banner found). `cut` is True when the log is longer than `BANNER_SCAN` and no
    `Exec :` line was found in its first `BANNER_SCAN` characters (under `version.banner_depth`
    only: the default never looks past `LOG_HEAD`)."""

    text: str
    exec_at: int | None = None
    cut: bool = False


#: The last log `banner(deep=True)` read, and its answer: one verify asks it of the same log
#: string several times (`read`, `nprocs`, `exec_program`), as `courant.case.solvers.solver_exec`
#: keeps its last answer (perf-070). The entry holds the string itself, so `is` names that very
#: object; a string cannot change and `Banner` is frozen.
_LAST_DEEP: tuple[str, Banner] | None = None


def banner(log_text: str | None, *, deep: bool = False) -> Banner:
    """The log's banner. By default (0.7.x's reading, GATE-13): before its first `Exec :` line
    within its first `LOG_HEAD` characters. With `deep` (`version.banner_depth`, behind
    `--checks next` from 0.8.0): before its first `Exec :` line within its first `BANNER_SCAN`
    characters. An `Exec :` line past `LOG_HEAD` is the banner only when no time step
    (`Time =`) comes before it: after the solver's own output it is another application's, in a
    window cut from a longer log, and the log is read as having no banner, as it was before.
    Reads no character past `BANNER_SCAN`."""
    global _LAST_DEEP
    text = log_text or ""
    if not deep:
        head = text[:LOG_HEAD]
        m = _EXEC.search(head)
        return Banner(head[:m.start()], m.start()) if m else Banner(head)
    last = _LAST_DEEP
    if last is not None and last[0] is text:
        return last[1]
    limit = min(len(text), BANNER_SCAN)
    m = _EXEC.search(text, 0, limit)
    if m is not None and m.start() <= LOG_HEAD:
        found = Banner(text[:m.start()], m.start())
    elif m is not None and _STEP.search(text, 0, m.start()) is None:
        at = m.start()
        found = Banner(text[at - BANNER_BEFORE:at], at)
    else:
        found = Banner(text[:LOG_HEAD], None, cut=m is None and len(text) > BANNER_SCAN)
    if log_text is not None:
        _LAST_DEEP = (text, found)
    return found


def nprocs(log_text: str | None, *, deep: bool = False) -> int | None:
    """The ranks a parallel run's banner prints (`nProcs : N`); None when there is none (a
    serial run prints none, and a log cut at its head has none). By default, as in 0.7.x, the
    first such line in the log's first `NPROCS_HEAD` characters. With `deep`
    (`version.banner_depth`) the same, or, when that head holds none, the one in the banner's own
    lines (`banner(deep=True)`: within `BANNER_AFTER` characters past its `Exec :` line and
    before the next one); never one of another application's banner that `banner` does not take
    for the run's (after the solver's time steps). The reading of `nProcs` for the compute
    audit, the convergence block and the solver-mesh reader."""
    text = log_text or ""
    m = _NPROCS.search(text, 0, min(len(text), NPROCS_HEAD))
    if m is None and deep:
        at = banner(text, deep=True).exec_at
        if at is not None:
            eol = text.find("\n", at)
            stop = min(len(text), BANNER_SCAN, (len(text) if eol < 0 else eol) + BANNER_AFTER)
            following = _EXEC.search(text, at + 1, stop)
            m = _NPROCS.search(text, at, following.start() if following else stop)
    return int(m.group(1)) if m else None


def exec_program(log_text: str | None, *, deep: bool = False) -> str | None:
    """The program the log's first `Exec :` line names, as written (the convergence block's
    `solver` when the caller names none). By default, as in 0.7.x, from the log's first
    `NPROCS_HEAD` characters. With `deep` (`version.banner_depth`) the same, or, when that head
    holds none, the program on the banner's own `Exec :` line (`banner(deep=True)`); None when
    there is no such line. Which program solved the run is `courant.case.solvers.solver_exec`'s
    reading (the last `Exec :` line naming a solver), not this one."""
    text = log_text or ""
    m = _EXEC_PROGRAM.search(text, 0, min(len(text), NPROCS_HEAD))
    if m is None and deep:
        at = banner(text, deep=True).exec_at
        if at is not None:
            m = _EXEC_PROGRAM.match(text, at)
    return m.group(1) if m else None


# ---------------------------------------------------------------- the case's own headers
def _written_files(case_dir: str, until: float | None = None) -> list[str]:
    """The files of the latest time directory after 0, by name: what the run wrote. Dotfiles
    are left out (a `.DS_Store` macOS Finder writes sorts before every field). With `until`, the
    log's last time step, a directory later than it is not this run's (`_fluid_reader.after`,
    the field reader's one rule)."""
    from courant.verification._fluid_reader import _numeric_time_dirs, after

    times = [t for t in _numeric_time_dirs(case_dir)
             if float(t) > 0.0 and (until is None or not after(t, until))]
    if not times:
        return []
    where = os.path.join(case_dir, times[-1])
    try:
        names = sorted(n for n in os.listdir(where)
                       if not n.startswith(".") and os.path.isfile(os.path.join(where, n)))
    except OSError:
        return []
    return [os.path.join(times[-1], name) for name in names]


def _head_of(path: str) -> str:
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rb") as fh:
        return fh.read(FILE_HEAD).decode("utf-8", "replace")


def _header(case_dir: str, rel: str) -> SolverVersion | None:
    """What the header of `case_dir/rel` names, or None: no such file, unreadable, or naming no
    fork and no version. The read is noted once its bytes were read (VER-14)."""
    from courant.case.reads import reading

    path = os.path.join(case_dir, rel)
    if not os.path.isfile(path):
        return None
    try:
        with reading(path):
            text = _head_of(path)
    except (OSError, EOFError, zlib.error):         # unreadable, or does not inflate: next
        return None
    fork, version = from_banner(text)
    if fork is None and version is None:
        return None
    return SolverVersion(fork, version, f"the header of {rel.replace(os.sep, '/')}",
                         headers_searched=True)


def _from_headers(case_dir: str, until: float | None = None) -> SolverVersion:
    for rel in _written_files(case_dir, until):
        found = _header(case_dir, rel)
        if found is not None:
            return found
    return SolverVersion(headers_searched=True, given=_header(case_dir, CONTROL_DICT))


def read(log_text: str, case_dir: str | None = None, *,
         until: float | None = None, deep: bool = False) -> SolverVersion:
    """ADP-1: the fork and version of the run behind `log_text`, from its banner (`banner`:
    within the log's first `LOG_HEAD` characters, or with `deep`, `version.banner_depth` behind
    `--checks next`, its first `BANNER_SCAN`); failing that, from the headers of the files the
    run wrote in `case_dir` (and, kept apart as `given`, `system/controlDict`'s), in no time
    directory later than `until` when it is given (the log's last time step, under `--checks
    next`). Never raises: what cannot be read is None."""
    found = banner(log_text, deep=deep)
    fork, version = from_banner(found.text)
    if fork is not None or version is not None:
        return SolverVersion(fork, version, LOG_BANNER)
    searched = BANNER_SCAN if found.cut else None
    if not case_dir:
        return SolverVersion(searched=searched)
    try:
        seen = _from_headers(case_dir, until)
    except Exception:                                   # noqa: BLE001  never a traceback (ADP-1)
        seen = SolverVersion(headers_searched=True)
    return replace(seen, searched=searched)


# ---------------------------------------------------------------- what the verdict says
def _no_banner(seen: SolverVersion) -> str:
    """What the not-checked line says of the log's banner when none was read: that the log has
    none, or, for a log longer than `BANNER_SCAN`, how far it was searched."""
    if seen.searched is None:
        return "the solver log has no banner"
    return (f"the solver log shows no banner in its first {seen.searched:,} characters, and "
            "the rest of it was not searched")


def not_checked(seen: SolverVersion) -> str | None:
    """The not-checked line ADP-1 adds to every verdict, or None for a version the error rates
    cover, read from the log's banner. The templates, each of cause `fork`, are
    `courant.verify.sentences`'."""
    from courant.verify import sentences

    measured = measured_label()
    no_banner = _no_banner(seen)
    if seen.measured is False:
        where = seen.source if seen.source == LOG_BANNER else \
            f"{seen.source} (a file the run wrote; {no_banner})"
        return sentences.VERSION_UNMEASURED.format(measured=measured, where=where,
                                                   label=seen.label)
    if seen.measured is True:
        if seen.source == LOG_BANNER:
            return None
        return sentences.VERSION_FROM_RUN_FILE.format(label=seen.label, source=seen.source,
                                                      no_banner=no_banner)
    if seen.given is not None:
        return sentences.VERSION_GIVEN_ONLY.format(source=seen.given.source,
                                                   label=seen.given.label, measured=measured,
                                                   no_banner=no_banner)
    if seen.fork is not None:
        what = "version was"
        why = f"{seen.source} names the {FORKS.get(seen.fork, seen.fork)} fork and no version"
    elif seen.version is not None:
        what = "fork was"
        why = (f"{seen.source} names version {seen.version} under the website of another fork "
               "or project")
    else:
        what = "fork and version were"
        why = (f"{no_banner}, and no header of the case's files names one"
               if seen.headers_searched else no_banner)
    return sentences.VERSION_UNREAD.format(what=what, why=why, measured=measured)


__all__ = ["BANNER_AFTER", "BANNER_BEFORE", "BANNER_SCAN", "CONTROL_DICT", "FORKS", "LOG_BANNER",
           "LOG_HEAD", "MEASURED", "NPROCS_HEAD", "Banner", "SolverVersion", "banner",
           "exec_program", "from_banner", "label", "measured_label", "not_checked", "nprocs",
           "read"]
