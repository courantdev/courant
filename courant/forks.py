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

**The measured set** is `MEASURED`, the one definition, read from the generated
supported-versions table (`measured_set`, `courant/data/versions.json`) and never typed; until
that table ships, the pair the shipped certification record (`courant/data/certification.json`)
was measured on, the pinned ESI v2406 image. A version
outside it is reported by default (a not-checked line); VER-5.10, behind `--checks next` in
0.6.0 (GATE-13), makes a provisional accept on it `insufficient`. A version that could not be
read is said to be unread, and judged as before by default; VER-5.18, behind `--checks next`
from 0.8.0 (`version.unread`), makes a provisional accept on it `insufficient` too.

**A candidate pair** (TRD ADP-13, R-VER-15) joins the measured set and changes nothing else:
`COURANT_CANDIDATE_PAIR=<fork>-<version>` (`CANDIDATE_ENV`), read once at import, adds that pair
to `MEASURED` only when D3 names it in tier 1 (a tier 1b pair is refused until S's tier moves can
move one, T-TIER1B-MOVES), the table does not already measure it, and
the packaged envelope (`ENVELOPE`) holds kinds of it from its own runs (`candidate`, the one
decision). Any other value is kept as `CANDIDATE_REFUSED`, one line saying why: the commands
`courant.cli.main.JUDGING` names (`verify`, `audit`, `convergence`, `watch`, `precheck`, `gate`)
exit 64 on it and the MCP server's start-up exits 4, so none of them judges under a value that was
not admitted. `doctor <case>`, `test`, `demo` and `report` do not refuse it yet
(T-CAND-REFUSE-ALL). A refused value never empties the set: `REFUSED` stays the table's own
refusal. Unset, or set to the empty string, means no candidate. The candidate has no published
error rate, so nothing states one for it: every output that names where the gate's error rates
were measured (`measured_label`, `_against_the_set`, `courant doctor`'s rows, the MCP `version`
tool) reads `rated`, the measured set without the candidate, and names the candidate apart, so
a run of another pair gets the same verdict document with or without it. Open, on the candidate's
own run only: the zone 1 line and the accept headline (`coverage.lines`, `coverage.headline`),
`courant doctor`'s zone row and `courant gate`'s tier legend still say its kind is one the error
rates were measured on (T-CAND-ZONE-WORDS, graph/proposals.yaml).

**The tier** (D3, TRD VER-5.10 as amended 27 Nov 2026) is `tier`, the one place it is decided: 1
for a measured pair, 2 for any other pair D3 names (`TIER_1`, `TIER_1B`, `TIER_2`), 3 for every
other pair read (another fork, an old release, a `dev` or development build), none where the fork
or the version was not read. Behind `verdict.tier` the verdict states it (`run.tier`), a tier 3
pair is said to be not supported, and the pair is read from the text judged: a log cut to its
solver section (`log.by_content`) reads that section's banner and names the banners cut away
(`sections_line`); a log judged whole whose banners name more than one pair reads none.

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
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import NamedTuple


class Pair(NamedTuple):
    """A (fork, version) pair as `run.fork` and `run.version` write them (`esi`, `v2406`): what
    every table lookup of `courant.case.solvers` takes (APL-8, ADP-4, amended 27 Nov 2026). A
    tuple, so it is hashable, compares as one, and is a member of `MEASURED` as itself."""

    fork: str
    version: str


#: The pinned image's pair (`MEASURED`'s one member): the tables `courant.case.solvers` holds.
V2406 = Pair("esi", "v2406")


#: The forks and projects, as `run.fork` writes them, to the name a reader sees. `opencfd` is
#: OpenCFD's own releases (2.x and earlier, www.OpenFOAM.com), before the Foundation's.
FORKS: dict[str, str] = {"esi": "ESI", "foundation": "Foundation", "opencfd": "OpenCFD",
                         "foam-extend": "foam-extend"}

#: D3's tiers (TRD VER-5.10 as amended 27 Nov 2026, S's decision): the pairs each names. Tier 1
#: is required for 1.0.0 and tier 1b is measured when the rule is met; a pair of either is tier 1
#: only once the generated table says it met D3's rule (`MEASURED`), and tier 2 until then. Tier 2
#: is read and not measured. Every other pair read is tier 3 (not supported): another fork, ESI
#: v2112 and older, Foundation 8 and older, a `dev` or development build, and any release these
#: lists do not name. ARC-14 keeps the fork out of the decision code, so the lists live here and
#: `tier` is the one place a pair's tier is decided. ADP-6 as amended 17 Dec 2026: for 1.1.0,
#: tier 1 is every ESI release of the last three years (ESI v2312 and v2506 moved from tier 1b,
#: their fixtures committed and their solver tables packaged; T-TIER1-ESI-1-1-0), and tier 1b is
#: Foundation 10, 13 and 14. `scripts/matrix_check.py` and the RM-21 script read these lists.
TIER_1: tuple[Pair, ...] = tuple(Pair("esi", v) for v in ("v2312", "v2406", "v2412", "v2506",
                                                          "v2512", "v2606"))
TIER_1B: tuple[Pair, ...] = (Pair("foundation", "10"), Pair("foundation", "13"),
                             Pair("foundation", "14"))
TIER_2: tuple[Pair, ...] = (Pair("esi", "v2212"), Pair("esi", "v2306"), Pair("foundation", "9"),
                            Pair("foundation", "11"), Pair("foundation", "12"))
#: The pairs D3 names as read (tiers 1, 1b and 2): tier 2 when not measured.
READ: frozenset[Pair] = frozenset(TIER_1 + TIER_1B + TIER_2)

#: The generated supported-versions table (TRD ADP-6; written by T-VER-TABLE from the frozen
#: tree's records, and left out of the tree's hash, CERT-10, so measuring a pair re-opens no
#: record): `{"schema": "courant.versions/1", "pairs": [{"fork", "version", "tier", ...}, ...]}`.
VERSIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "versions.json")
#: Until that table ships, the measured set is the one pair the shipped certification record
#: (`courant/data/certification.json`, RRD RM-01's matrix on the pinned image,
#: `courant.config.OPENFOAM_IMAGE`) was measured on.
CERTIFIED: frozenset[Pair] = frozenset({V2406})


#: The table's schema (`courant.versions/1`): a table of another is refused, never read as this.
VERSIONS_SCHEMA = "courant.versions/1"

#: TRD ADP-13: the environment variable naming a candidate pair (`<fork>-<version>`), read once at
#: import (`candidate`, `CANDIDATE_REFUSED`); the release's freeze addendum names it.
CANDIDATE_ENV = "COURANT_CANDIDATE_PAIR"
#: The packaged measured envelope (APL-6; written by `scripts/package_data.py`), read here only
#: for which pairs hold kinds (`kinds_by_pair`); `courant.verify.applicability` reads the rest.
ENVELOPE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "envelope.json")
#: The envelope file's schema id (APL-6, T-COVERAGE-SCHEMA); `applicability` imports it.
ENVELOPE_SCHEMA = "courant.envelope/1"


def _table(where: str) -> dict:
    """The generated table at `where`, validated: the one loader of `VERSIONS`, shared by
    `measured_set` and `healthy_runs`, so both refuse the same tables with the same message. A
    table that cannot be read as `VERSIONS_SCHEMA` (not JSON, another schema, a row without its
    fork, version or tier), a row whose tier is not 1, 2 or 3, a tier 1 row whose pair D3 does
    not name in tier 1 or 1b, or a pair named in two rows, raises `ValueError`, rows checked in
    the table's order. The caller decides what no table means."""
    import json

    try:
        with open(where, encoding="utf-8") as fh:
            table = json.load(fh)
    except (OSError, ValueError, RecursionError) as exc:    # unreadable, not UTF-8, not JSON
        raise ValueError(f"{where}: not readable as JSON ({exc})") from exc
    if not isinstance(table, dict) or table.get("schema") != VERSIONS_SCHEMA \
            or not isinstance(table.get("pairs"), list):
        raise ValueError(f"{where}: not a {VERSIONS_SCHEMA} table")
    named: set[Pair] = set()
    for row in table["pairs"]:
        if not isinstance(row, dict) or not {"fork", "version", "tier"} <= row.keys():
            raise ValueError(f"{where}: a row without its fork, version and tier: {row!r}")
        pair = Pair(str(row["fork"]), str(row["version"]))
        if pair in named:                   # one row per pair: never settled by the rows' order
            raise ValueError(f"{where}: {pair} is named twice")
        named.add(pair)
        if row["tier"] not in (1, 2, 3) or isinstance(row["tier"], bool):
            raise ValueError(f"{where}: {pair} has tier {row['tier']!r}, not 1, 2 or 3")
        if row["tier"] == 1 and pair not in TIER_1 + TIER_1B:
            raise ValueError(f"{where}: {pair} is tier 1, and D3 names it in neither tier 1 "
                             "nor tier 1b")
    return table


def _tier_1(table: dict) -> list[tuple[Pair, dict]]:
    """The tier 1 rows of a table `_table` validated, each with its pair, in the table's order."""
    return [(Pair(str(r["fork"]), str(r["version"])), r) for r in table["pairs"]
            if r["tier"] == 1]


def measured_set(path: str | os.PathLike[str] | None = None) -> frozenset[Pair]:
    """ADP-1, VER-5.10 (amended): the measured set, read from the generated table at `path`
    (`VERSIONS`): its tier 1 rows. Never typed: no pair is added by hand. A table that cannot be
    read as `VERSIONS_SCHEMA` (not JSON, another schema, a row without its fork, version or
    tier), a row whose tier is not 1, 2 or 3, a tier 1 row whose pair D3 does not name in tier
    1 or 1b (only those can meet its rule), or a pair named in two rows, is refused with
    `ValueError`, never read past (`_table`). With no table, `CERTIFIED`."""
    where = os.fspath(path) if path is not None else VERSIONS
    if not os.path.isfile(where):
        return CERTIFIED
    return frozenset(pair for pair, _row in _tier_1(_table(where)))


def healthy_runs(path: str | os.PathLike[str] | None = None
                 ) -> tuple[str | None, dict[Pair, dict | None]]:
    """TRD GATE-12 (amended 7 Dec 2026): `(tree_sha256, {pair: healthy_run})` of the generated
    table at `path` (`VERSIONS`): the tree the table was written for (its top-level
    `tree_sha256`, None when it holds no string there) and each tier 1 row's `healthy_run` block
    as the row carries it (None where the row holds none), read through the one loader
    `measured_set` uses (`_table`), so a table it refuses raises the same `ValueError`. With no
    table, `(None, {})`. Which of these pairs a published rate covers is `rated()`'s to say."""
    where = os.fspath(path) if path is not None else VERSIONS
    if not os.path.isfile(where):
        return None, {}
    table = _table(where)
    tree = table.get("tree_sha256")
    runs: dict[Pair, dict | None] = {}
    for pair, row in _tier_1(table):
        block = row.get("healthy_run")
        runs[pair] = block if isinstance(block, dict) else None
    return (tree if isinstance(tree, str) else None), runs


def judged_on(run: dict, bound: str) -> str:
    """TRD GATE-12 (amended 7 Dec 2026): what a row's healthy-run figures were judged on, in
    words placed beside them, against `bound`, the tree they are stated for (the table's
    `tree_sha256`, which `courant --about` states only when it is the results'
    `courant_sha256`): nothing when the row's own `judged_at.tree_sha256` is `bound`; else the
    courant version the row records (`judged_at.version`), or that the tree was another, or that
    it is not recorded. A figure judged elsewhere is never stated as this tree's. The one
    implementation of this rule: `courant/verify/about.py` (the about lines) and
    `scripts/versions_table.py` `healthy_words` (docs/VERSIONS.md's cell and the release notes'
    line) both call it (T-ABOUT-RM21)."""
    at = run.get("judged_at") if isinstance(run, dict) else None
    at = at if isinstance(at, dict) else {}
    tree, version = at.get("tree_sha256"), at.get("version")
    if isinstance(tree, str) and tree == bound:
        return ""
    if isinstance(tree, str) and tree:
        if isinstance(version, str) and version:
            return f" (measured at courant {version}, not on this build's courant tree)"
        return " (judged on another courant tree than this build's)"
    if isinstance(version, str) and version:
        return f" (measured at courant {version}; the courant tree it was judged on not recorded)"
    return " (the courant tree it was judged on not recorded)"


def kinds_by_pair(path: str | os.PathLike[str] | None = None) -> dict[str, tuple[str, ...]]:
    """TRD ADP-13: the kinds the packaged envelope at `path` (`ENVELOPE`) holds of each pair, by
    pair id (`esi-v2406`), from its `pairs` block: the one reader of that file for which pairs
    have kinds (`candidate`, `devtools/release.py` `envelope_status`). A file that cannot be read
    as `ENVELOPE_SCHEMA` with a `pairs` block of `kinds` lists is refused with `ValueError`."""
    import json

    where = os.fspath(path) if path is not None else ENVELOPE
    try:
        with open(where, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError, RecursionError) as exc:    # absent, unreadable, not JSON
        raise ValueError(f"{where}: not readable as JSON ({exc})") from exc
    if not isinstance(doc, dict) or doc.get("schema") != ENVELOPE_SCHEMA \
            or not isinstance(doc.get("pairs"), dict):
        raise ValueError(f"{where}: not a {ENVELOPE_SCHEMA} document with a pairs block")
    out: dict[str, tuple[str, ...]] = {}
    for pid, block in doc["pairs"].items():
        kinds = block.get("kinds") if isinstance(block, dict) else None
        if not isinstance(kinds, (list, dict)) or not all(isinstance(k, str) for k in kinds):
            raise ValueError(f"{where}: pair {pid!r} has no list of kinds")
        out[str(pid)] = tuple(kinds)
    return out


#: How much of a refused value a refusal line shows (its `repr()`), so the line stays one line.
_SHOWN = 80


def candidate(value: str | None, *, versions: str | os.PathLike[str] | None = None,
              envelope: str | os.PathLike[str] | None = None) -> tuple[Pair | None, str | None]:
    """TRD ADP-13 (R-VER-15): the candidate pair `value` names (`CANDIDATE_ENV`), or why it is
    refused, as `(pair, None)` or `(None, why)`. None or "" is no candidate, `(None, None)`.
    Otherwise `value` must be exactly `<fork>-<version>` of a pair D3 names in tier 1
    (`TIER_1`, read when called). Refused, in this order: the supported-versions table at
    `versions` (`VERSIONS`) is refused (`measured_set`); no pair of tier 1 or 1b is so named; the
    pair is in tier 1b (`TIER_1B`: no tier 1b pair is a candidate until S's tier moves can move
    one, T-TIER1B-MOVES); the pair is already measured; the envelope at `envelope` (`ENVELOPE`)
    cannot be read (`kinds_by_pair`); the envelope holds no kinds of the pair. `why` is one line naming the variable, the value shown by `repr()` and
    cut to 80 characters, and no path."""
    if value is None or value == "":
        return None, None
    shown = repr(value)
    if len(shown) > _SHOWN:
        shown = shown[:_SHOWN - 3] + "..."
    said = f"{CANDIDATE_ENV}={shown}"
    try:
        measured = measured_set(versions)
    except ValueError:
        return None, (f"{said} is refused: the supported-versions table is refused "
                      "(courant doctor says why)")
    pair = next((p for p in TIER_1 + TIER_1B if f"{p.fork}-{p.version}" == value), None)
    if pair is None:
        return None, (f"{said} is refused: it names no pair D3 lists in tier 1 or 1b, exactly "
                      "as <fork>-<version>")
    if pair not in TIER_1:
        return None, (f"{said} is refused: {value} is in D3's tier 1b, and no tier 1b pair is a "
                      "candidate until S's tier moves can move one (T-TIER1B-MOVES)")
    if pair in measured:
        return None, f"{said} is refused: {value} is already measured"
    try:
        kinds = kinds_by_pair(envelope)
    except ValueError:
        return None, f"{said} is refused: the packaged envelope cannot be read"
    if not kinds.get(f"{pair.fork}-{pair.version}"):
        return None, (f"{said} is refused: the packaged envelope holds no kinds of {value} from "
                      "its own runs")
    return pair, None


def shipped(path: str | os.PathLike[str] | None = None, *,
            admitted: Pair | None = None) -> tuple[frozenset[Pair], str | None]:
    """The measured set as `courant.forks` holds it from import (`MEASURED`), and why the table
    was refused (`REFUSED`; None when it was read). A table `measured_set` refuses never stops
    the import (every command imports this module, `courant doctor` included): the measured set
    is then empty, so every pair is outside it and every accept is withheld (VER-5.10), and the
    reason is kept for `courant doctor` to say. `admitted` is the candidate pair `candidate`
    admitted (ADP-13), which joins the set read from the table."""
    try:
        measured = measured_set(path)
    except ValueError as exc:
        return frozenset(), str(exc)
    return (measured | {admitted} if admitted is not None else measured), None


#: ADP-13: the candidate pair `CANDIDATE_ENV` names, as admitted at import (`candidate`), and why
#: its value was refused (one line), or None. A refused value makes each command
#: `courant.cli.main.JUDGING` names exit 64 and the MCP server's start-up exit 4; it never empties
#: `MEASURED`.
CANDIDATE: Pair | None
CANDIDATE_REFUSED: str | None
CANDIDATE, CANDIDATE_REFUSED = candidate(os.environ.get(CANDIDATE_ENV))

#: ADP-1, VER-5.10: the (fork, version) pairs judged as measured: the pairs the gate's error rates
#: were measured on, read from the generated table (`measured_set`, through `shipped`), with an
#: admitted candidate (ADP-13). The tier (`tier`), `SolverVersion.measured`, applicability's zones
#: and the verdict cache's key read it here. Every output that states where the gate's error
#: rates were measured reads `rated()` instead, which leaves the candidate out (it has no
#: published error rate). `REFUSED` is why the table was refused, or None.
MEASURED: frozenset[Pair]
REFUSED: str | None
MEASURED, REFUSED = shipped(admitted=CANDIDATE)


def tier(fork: str | None, version: str | None) -> int | None:
    """§32's `run.tier` by D3's rule: None where the fork or the version was not read; 1 for a
    pair in the measured set (`MEASURED`); 2 for any other pair D3 names (`READ`); 3 for every
    other pair read. The one place a tier is decided."""
    if fork is None or version is None:
        return None
    if (fork, version) in MEASURED:
        return 1
    return 2 if (fork, version) in READ else 3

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
class BannerRead:
    """One banner of a log that holds several (`SolverVersion.banners`): the line of its `Exec :`
    line (from 1), the program it names, and the fork and version it names (None where not
    read)."""

    line: int
    program: str
    fork: str | None
    version: str | None

    @property
    def label(self) -> str | None:
        return label(self.fork, self.version)


@dataclass(frozen=True)
class SolverVersion:
    """What ADP-1 read: the fork (`esi`, `foundation`) and the version (`v2406`, `12`), each
    `None` when not read, where they were read (the log's banner, or the header of a file the
    run wrote), and whether the case's file headers were searched (a case directory whose log
    has no banner). `given` is what `system/controlDict`'s header names when nothing the run
    wrote names a fork: an input, said in the not-checked line and never in `fork`, `version`
    or `measured`. `searched` is set, to `BANNER_SCAN`, when the log is longer than that and no
    banner was found in its first `searched` characters: the rest was not searched, and the
    not-checked line says so.

    `banners` is set, under `verdict.tier` only (`read(..., section=True)`), when the text read
    is judged whole and its banners name more than one pair: each banner read, in order. No one
    of them is the run's (ADP-1 as amended: "the solver section judged decides"; here the whole
    log is judged), so the fork and the version are left unread. Otherwise `()`."""

    fork: str | None = None
    version: str | None = None
    source: str | None = None
    headers_searched: bool = False
    given: SolverVersion | None = None
    searched: int | None = None
    banners: tuple[BannerRead, ...] = ()

    @property
    def measured(self) -> bool | None:
        """VER-5.10's one question. True inside the measured set, False outside it, None when
        that cannot be told: nothing read, a fork the set holds with no version, a version it
        holds with no fork, or only an input's header (`given`), which never counts. Only the
        full pair reads `MEASURED`: a read of the fork alone or the version alone is answered
        from `rated()`, the set without an admitted candidate, so a candidate changes no partial
        read's verdict (ADP-13 C2; T-REL-REVIEW-1-0-1 X1)."""
        if (self.fork, self.version) in MEASURED:
            return True
        known = rated()
        if self.fork is not None and self.fork not in {fork for fork, _ in known}:
            return False
        if self.version is not None and self.version not in {v for _, v in known}:
            return False
        return None

    @property
    def tier(self) -> int | None:
        """§32's `run.tier`: D3's tier of the pair read (`tier`); None where the fork or the
        version was not read."""
        return tier(self.fork, self.version)

    @property
    def label(self) -> str | None:
        return label(self.fork, self.version)


def pair_of(seen: SolverVersion) -> Pair | None:
    """The pair `seen` was read as, for the solver tables; None when the fork or the version is
    unread (an input's header, `given`, never counts). Only reshapes ADP-1's one reading (`read`):
    it reads nothing itself."""
    if seen.fork is None or seen.version is None:
        return None
    return Pair(seen.fork, seen.version)


#: Whether the solver tables are read by the run's own pair (`solvers.by_pair`, TRD APL-8 and
#: VER-21 as amended 27 Nov 2026, behind `--checks next`): set by `by_pair` where the mode is known
#: (the verdict, `courant.verify.pipeline`; the case reader of the ingest; `courant spec`), read by
#: `courant.case.solvers._table` alone. Off outside any, as under the default checks: every pair,
#: and None, then reads v2406's tables, as before the pair was taken.
_BY_PAIR: ContextVar[bool] = ContextVar("courant_solvers_by_pair", default=False)


@contextmanager
def by_pair(on: bool) -> Iterator[None]:
    """The solver lookups within read the tables of the pair they are asked with when `on`
    (`enabled(SOLVERS_BY_PAIR, checks)`): a pair with no generated table, or None, then answers
    "not known" (None) for every solver and default (APL-8). Off, v2406's for every pair."""
    token = _BY_PAIR.set(on)
    try:
        yield
    finally:
        _BY_PAIR.reset(token)


def tables_by_pair() -> bool:
    """Whether the lookups run under `solvers.by_pair` (`by_pair(True)`)."""
    return _BY_PAIR.get()


def pair_label(pair: Pair | None) -> str | None:
    """`label` of a pair, as a reader sees it (`OpenFOAM 12 (Foundation)`); None for no pair."""
    return label(pair.fork, pair.version) if pair is not None else None


def label(fork: str | None, version: str | None) -> str | None:
    """`OpenFOAM v2512 (ESI)`, `OpenFOAM 12 (Foundation)`, `OpenFOAM v2406 (fork not told)`;
    None when nothing was read."""
    if fork is None:
        return f"OpenFOAM {version} (fork not told)" if version else None
    name = FORKS.get(fork, fork)
    return f"OpenFOAM {version} ({name})" if version else f"OpenFOAM ({name}, version not read)"


def rated() -> frozenset[Pair]:
    """TRD ADP-13: the pairs a published error rate covers, the measured set (`MEASURED`) without
    an admitted candidate (`CANDIDATE`). The candidate is judged as measured (`tier`,
    `SolverVersion.measured`, applicability) but has no published rate, so every output that
    states where the gate's error rates were measured reads this set: the verdict sentences
    (`measured_label`, `_against_the_set`), `courant doctor`'s supported-versions, tier 1 and
    case tier rows, and the MCP `version` tool's `supported_versions`, which name the candidate
    apart. A candidate changes no other pair's verdict document (ADP-13 C2). Still open, on the
    candidate's own run only: the zone 1 line, the accept headline (`coverage.lines`,
    `coverage.headline`), doctor's zone row and the gate's tier legend say its kind is one the
    error rates were measured on (T-CAND-ZONE-WORDS)."""
    return MEASURED - {CANDIDATE} if CANDIDATE is not None else MEASURED


def measured_label() -> str:
    """The set the gate's error rates were measured on (`rated`), as a reader sees it:
    `OpenFOAM v2406 (ESI)`; when the set is empty, says that no pair is in it, and why, from the
    same reasons the version lines give (`sentences.MEASURED_NONE`: the table was refused,
    `REFUSED`, or it names no pair as measured), so one verdict never gives two."""
    stated = rated()
    if not stated:
        from courant.verify import sentences

        why = sentences.MEASURED_NONE["refused" if REFUSED else "listed"]
        return f"no pair ({why}, so none is measured)"
    return " and ".join(label(f, v) or "" for f, v in sorted(stated))


# ---------------------------------------------------------------- ADP-12: the version cited
def answered_by(pair: Pair | tuple[str, str] | None, table: object) -> Pair | None:
    """ADP-12: the pair whose sources a lookup of `courant.case.solvers` answered from, given
    the table it returned for `pair` (None: none). Outside `solvers.by_pair` every pair reads
    v2406's tables (`V2406`); under it a pair reads its own; a lookup that returned no table read
    none (None). Reshapes what the lookup did; reads nothing itself."""
    if table is None:
        return None
    if not tables_by_pair():
        return V2406
    return Pair(*pair) if pair is not None else None


def cited(source: Pair | None) -> str:
    """ADP-12 (T-VER-TEXT): the version whose sources a fact about a run came from, as a reader
    sees it (`label`: `OpenFOAM 12 (Foundation)`), or, for none (`answered_by` gave None), that
    this version's table was not read. Never assumes v2406."""
    from courant.verify import sentences

    return pair_label(source) or sentences.VERSION_CITED["table_not_read"]


def run_label(pair: Pair | tuple[str, str] | None) -> str:
    """The version a run was read as, for a citation's sentence (`label`), or, unread, a run
    whose OpenFOAM version was not read."""
    from courant.verify import sentences

    return pair_label(Pair(*pair) if pair is not None else None) or \
        sentences.VERSION_CITED["run_unread"]


def elsewhere() -> str:
    """What a fact read in another version's sources than the run's says of itself: that, and
    that this version's table was not read (what wallHeatFlux writes, read in v2406's)."""
    from courant.verify import sentences

    return sentences.VERSION_CITED["elsewhere"].format(not_read=cited(None))


def v2406_words(pair: Pair | tuple[str, str] | None, *, on: bool) -> bool:
    """ADP-12's one rule: whether a sentence citing v2406's sources keeps v2406's own words, as
    before `text.version_read` (`on`: `checks.enabled(TEXT_VERSION_READ, mode)`): with the switch
    off, on every run (every document keeps its bytes); with it on, on a run read as v2406 only.
    Any other run's sentence names its own version or says its table was not read (`cited`)."""
    return not on or pair == V2406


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


#: The top line of a banner's box (`/*----...----*\`), the first line every OpenFOAM application
#: prints. A dictionary's header (`/*----*- C++ -*----*\`) breaks its dashes and is not one.
_BANNER_TOP = re.compile(r"^/\*-{8,}\*\\[ \t\r]*$", re.MULTILINE)


def banner_top(log_text: str, exec_at: int, floor: int = 0) -> int:
    """Where the banner whose `Exec :` line starts at `exec_at` begins (TRD VER-24, a log written
    by several applications): the top line of its box, the last one within `BANNER_BEFORE`
    characters before `exec_at` and not before `floor` (the end of the previous application's
    `Exec :` line); `exec_at` itself when there is none (`-noBanner`, a box cut away)."""
    top = None
    for m in _BANNER_TOP.finditer(log_text, max(floor, exec_at - BANNER_BEFORE), exec_at):
        top = m.start()
    return exec_at if top is None else top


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


def banners(log_text: str | None) -> tuple[tuple[BannerRead, ...], int | None]:
    """ADP-1 as amended (several banners): every `Exec :` line of the log with what its banner
    names (the text from the top of its box, `banner_top`, to the line), and the index of the
    solver section judged (`solvers.judged_exec`, the one rule `courant.cli.tail.solver_section`
    cuts a log by), None when none names a solver. Reads the whole log, as `solvers.solver_exec`
    does."""
    from courant.case import solvers

    text = log_text or ""
    # The very matches `solvers.exec_lines` reads, so the i-th `Exec` is the i-th match.
    found = list(solvers._EXEC_LINE.finditer(text))
    execs = solvers.exec_lines(text)
    out = []
    line, at = 1, 0                     # lines counted once over the log, not again per banner
    for i, m in enumerate(found):
        line, at = line + text.count("\n", at, m.start()), m.start()
        top = banner_top(text, m.start(), found[i - 1].end() if i else 0)
        fork, version = from_banner(text[top:m.start()])
        out.append(BannerRead(line, execs[i].program, fork, version))
    return tuple(out), solvers.judged_exec(execs)


def _pairs(read_: tuple[BannerRead, ...]) -> list[str]:
    """The pairs the banners name, each once, in order of first appearance, as a reader sees
    them; a banner naming neither fork nor version names none."""
    return list(dict.fromkeys(b.label for b in read_ if b.label is not None))


def _section(log_text: str, first: SolverVersion) -> SolverVersion:
    """`read`'s several-banner rule: the text read is the text judged (the log's solver section,
    cut by `log.by_content` before it is read, or the whole log), so where its banners name more
    than one pair no one of them is the run's, and the fork and version are unread, with the
    banners kept for the not-checked line; otherwise `first`, the banner read as before."""
    if log_text.count("Exec") < 2:                      # one application: nothing to choose
        return first
    read_, _ = banners(log_text)
    if len(_pairs(read_)) < 2:
        return first
    return SolverVersion(banners=read_)


def read(log_text: str, case_dir: str | None = None, *,
         until: float | None = None, deep: bool = False, section: bool = False) -> SolverVersion:
    """ADP-1: the fork and version of the run behind `log_text`, from its banner (`banner`:
    within the log's first `LOG_HEAD` characters, or with `deep`, `version.banner_depth` behind
    `--checks next`, its first `BANNER_SCAN`); failing that, from the headers of the files the
    run wrote in `case_dir` (and, kept apart as `given`, `system/controlDict`'s), in no time
    directory later than `until` when it is given (the log's last time step, under `--checks
    next`). With `section` (`verdict.tier`, behind `--checks next`), a text whose banners name
    more than one pair is judged on no one install's output, so its fork and version are unread
    (`SolverVersion.banners`): the solver section judged decides only where the log is cut to it
    (`log.by_content`, which names the banners cut away: `sections_line`). Never raises: what
    cannot be read is None."""
    found = banner(log_text, deep=deep)
    fork, version = from_banner(found.text)
    if fork is not None or version is not None:
        first = SolverVersion(fork, version, LOG_BANNER)
        return _section(log_text or "", first) if section else first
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


def _against_the_set(template: str, **values: object) -> str:
    """`template`, one of ADP-1's lines that name the measured set, filled with it; where the set
    is empty (a refused table, `REFUSED`, or one that names no pair tier 1), the template's own
    form for no pair measured (`sentences.VERSION_NONE_MEASURED`), saying why, so no line says a
    run was measured on "no pair ... only". The set is `rated`'s: never an admitted candidate."""
    from courant.verify import sentences

    if rated():
        return template.format(measured=measured_label(), **values)
    none = sentences.MEASURED_NONE["refused" if REFUSED else "listed"]
    return sentences.VERSION_NONE_MEASURED[template].format(none=none, **values)


def not_checked(seen: SolverVersion, *, tiered: bool = False) -> str | None:
    """The not-checked line ADP-1 adds to every verdict, or None for a version the error rates
    cover, read from the log's banner. The templates, each of cause `fork`, are
    `courant.verify.sentences`'. With `tiered` (`verdict.tier`, behind `--checks next`) a tier 3
    pair is said to be not supported (D3: "`insufficient`, saying so"); every other line is the
    same. An empty measured set has its own lines (`_against_the_set`)."""
    from courant.verify import sentences

    no_banner = _no_banner(seen)
    if seen.measured is False:
        where = seen.source if seen.source == LOG_BANNER else \
            f"{seen.source} (a file the run wrote; {no_banner})"
        template = sentences.VERSION_NOT_SUPPORTED if tiered and seen.tier == 3 else \
            sentences.VERSION_UNMEASURED
        return _against_the_set(template, where=where, label=seen.label)
    if seen.measured is True:
        if seen.source == LOG_BANNER:
            return None
        return sentences.VERSION_FROM_RUN_FILE.format(label=seen.label, source=seen.source,
                                                      no_banner=no_banner)
    if seen.given is not None:
        return _against_the_set(sentences.VERSION_GIVEN_ONLY, source=seen.given.source,
                                label=seen.given.label, no_banner=no_banner)
    if seen.fork is not None:
        what = "version was"
        why = f"{seen.source} names the {FORKS.get(seen.fork, seen.fork)} fork and no version"
    elif seen.version is not None:
        what = "fork was"
        why = (f"{seen.source} names version {seen.version} under the website of another fork "
               "or project")
    elif seen.banners:
        what = "fork and version were"
        why = (f"the solver log holds {len(seen.banners)} banners, naming "
               f"{' and '.join(_pairs(seen.banners))}, and is judged whole, so no one install's "
               "output is judged")
    else:
        what = "fork and version were"
        why = (f"{no_banner}, and no header of the case's files names one"
               if seen.headers_searched else no_banner)
    return _against_the_set(sentences.VERSION_UNREAD, what=what, why=why)


def sections_line(log_text: str | None) -> str | None:
    """ADP-1 as amended: where a log is cut to its solver section judged (`log.by_content`,
    `courant.cli.tail.solver_section`, under `verdict.tier`) and the whole log's banners name
    more than one pair, the not-checked line naming them and the banner that decided, the solver
    section's; None otherwise. Read from the log before the cut, so the banners cut away are
    named. The template, of cause `fork`, is `courant.verify.sentences.VERSION_SECTIONS`."""
    read_, judged = banners(log_text)
    named = _pairs(read_)
    if judged is None or len(named) < 2 or read_[judged].label is None:
        return None
    from courant.verify import sentences

    chosen = read_[judged]
    return sentences.VERSION_SECTIONS.format(n=len(read_), labels=" and ".join(named),
                                             program=chosen.program, line=chosen.line,
                                             label=chosen.label)


__all__ = ["BANNER_AFTER", "BANNER_BEFORE", "BANNER_SCAN", "CERTIFIED", "CONTROL_DICT", "FORKS",
           "LOG_BANNER", "LOG_HEAD", "MEASURED", "NPROCS_HEAD", "READ", "REFUSED", "TIER_1",
           "TIER_1B", "TIER_2", "V2406", "VERSIONS", "VERSIONS_SCHEMA", "Banner", "BannerRead",
           "Pair", "SolverVersion", "answered_by", "banner", "banners", "by_pair", "cited",
           "elsewhere", "exec_program", "from_banner", "healthy_runs", "label", "measured_label",
           "measured_set", "not_checked", "nprocs", "pair_label", "pair_of", "rated", "read",
           "run_label", "sections_line", "shipped", "tables_by_pair", "tier", "v2406_words"]
