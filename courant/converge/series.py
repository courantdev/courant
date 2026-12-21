"""Reading what a run wrote (TRD CONV-3 to CONV-5). The only module in this package with I/O.

Monitors come from function-object output under `postProcessing/`. Residuals and the clock
come from the solver log's events. Everything here turns files into the plain sequences
`assess()` takes, and notes every file it read (`courant.case.reads`), so a pack can re-hash
them (REP-5, VER-14).

What it reads:
- whitespace tables, `*.dat`: forceCoeffs `coefficient.dat`, forces `force.dat` and
  `moment.dat`, surfaceFieldValue, volFieldValue;
- the probes format, one file per field, `# Probe i (x y z)`;
- vectors in parentheses, expanded to `_x`, `_y`, `_z`;
- the legacy forces header `forces(pressure viscous porous)`, expanded to `forces_pressure` …;
- restarts across start-time directories (M1-S-5).

What it does not read: `fieldMinMax`, whose rows interleave fields. Those files are listed as
ignored, never guessed at. Under `--checks next` (`monitors.per_patch`, 0.7.0) neither is a table
whose rows carry a word second (`per_patch`): a patch name, as v2406's `wallHeatFlux` (`Time
patch min max integral`), `yPlus` and `wallShearStress` write one row per patch at each time, or
solverInfo's solver name (`1 smoothSolver 0.01 ...`), whose rows v0.6.0 could not parse either;
neither is a monitor. v0.6.0 took their columns for monitors, and still does under the default
(GATE-13).
"""

from __future__ import annotations

import math
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from courant.case.reads import is_dir, kind, may_read, reading
from courant.converge.assess import (
    Clock,
    Convergence,
    Finding,
    MonitorSeries,
    Options,
    RunMeta,
    assess,
)

POST = "postProcessing"
MAX_FILES = 256
MAX_BYTES = 256 * 1024 * 1024
BAD_ROW_FRACTION = 0.01
RESTART_MAJORITY = 0.5

_IGNORED = re.compile(r"minmax", re.I)
_ENTRY = re.compile(r"\(([^()]*)\)|(\S+)")
_GROUP = re.compile(r"(\w+)\(([^()]*\s[^()]*)\)")
_COMPONENT = re.compile(r"^(.+)_([xyz])$")


def _is_number(name: str) -> bool:
    try:
        return math.isfinite(float(name))
    except ValueError:
        return False


# ------------------------------------------------------------------ tables
@dataclass
class Table:
    columns: list[str]
    vectors: dict[str, str]                 # expanded column -> its vector's name
    rows: list[tuple[float, list[float]]]
    bad_rows: int
    total_rows: int


def _entries(line: str) -> list[tuple[str, list[str]]]:
    """('s', [tok]) for a scalar, ('v', [x, y, z]) for a parenthesised vector."""
    line = line.replace("((", "(").replace("))", ")")
    out = []
    for m in _ENTRY.finditer(line):
        if m.group(1) is not None:
            out.append(("v", m.group(1).split()))
        else:
            out.append(("s", [m.group(2)]))
    return out


def _header_names(comments: list[str], n_entries: int) -> list[str] | None:
    """Column names for the entries after time, from the comment block, or None."""
    for line in reversed(comments[-2:]):
        text = _GROUP.sub(lambda m: " ".join(f"{m.group(1)}_{s}" for s in m.group(2).split()),
                          line.lstrip("#").strip())
        toks = text.split()
        if not toks:
            continue
        if toks[0].lower() == "time" and len(toks) - 1 == n_entries:
            return toks[1:]
        if toks[0].lower() == "probe" and len(toks) - 1 == n_entries:
            return [f"probe{t}" for t in toks[1:]]
    return None


def parse_table(text: str) -> Table | None:
    comments: list[str] = []
    shape: list[tuple[str, int]] | None = None
    names: list[str] = []
    vectors: dict[str, str] = {}
    rows: list[tuple[float, list[float]]] = []
    bad = total = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if shape is None:
                comments.append(line)
            continue
        ents = _entries(line)
        if shape is None:
            if not ents or ents[0][0] != "s":
                return None
            shape = [(k, len(v)) for k, v in ents]
            base = _header_names(comments, len(ents) - 1) or [f"c{i}" for i in range(1, len(ents))]
            for (kind, width), name in zip(shape[1:], base):
                if kind == "v" and width == 3:
                    for axis in "xyz":
                        names.append(f"{name}_{axis}")
                        vectors[f"{name}_{axis}"] = name
                elif kind == "v":
                    names.extend(f"{name}_{i}" for i in range(width))
                else:
                    names.append(name)
        total = total + 1
        if [(k, len(v)) for k, v in ents] != shape:
            bad = bad + 1
            continue
        try:
            flat = [float(tok) for _, toks in ents for tok in toks]
        except ValueError:
            bad = bad + 1
            continue
        rows.append((flat[0], flat[1:]))
    if shape is None:
        return None
    # v2406 writes force components as separate scalar columns (total_x total_y total_z), not
    # as parenthesised vectors. A full x, y, z triple under one base name is a vector.
    for name in names:
        m = _COMPONENT.match(name)
        if m and name not in vectors and all(f"{m.group(1)}_{a}" in names for a in "xyz"):
            vectors[name] = m.group(1)
    return Table(names, vectors, rows, bad, total)


def _merge_restarts(rows):
    """M1-S-5: the last strictly increasing run wins; earlier runs keep only what precedes it."""
    runs, cur = [], []
    for r in rows:
        if cur and r[0] <= cur[-1][0]:
            runs.append(cur)
            cur = []
        cur.append(r)
    if cur:
        runs.append(cur)
    if not runs:
        return [], 0, None
    merged = list(runs[-1])
    discarded, span = 0, None
    for run in reversed(runs[:-1]):
        t0 = merged[0][0]
        keep = [r for r in run if r[0] < t0]
        lost = [r for r in run if r[0] >= t0]
        if lost:
            discarded = discarded + len(lost)
            lo, hi = lost[0][0], lost[-1][0]
            span = (min(lo, span[0]), max(hi, span[1])) if span else (lo, hi)
        merged = keep + merged
    return merged, discarded, span


def _is_word(tok: str) -> bool:
    try:
        float(tok)
    except ValueError:
        return True
    return False


def per_patch(text: str) -> bool:
    """Whether a table's rows carry a word second, so are no monitor: its header, the last
    comment before its first row, names `patch` second after the time, as v2406's
    `wallHeatFlux` writes it (`courant.verification._heat_reader.COLUMNS`, the one statement of
    that header; `yPlus` and `wallShearStress` name the same two first); or every row with a
    second entry has a word there that is not a number (a patch name, or solverInfo's solver
    name, `1 smoothSolver 0.01 ...`). A row cut short (no second entry) decides nothing. A
    monitor whose one row carries a stray word is still a monitor."""
    from courant.verification._heat_reader import COLUMNS

    header: list[str] = []
    words = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if not words:
                header = line.lstrip("#").split()
            continue
        if not words and tuple(header[:2]) == COLUMNS[:2]:
            return True
        ents = _entries(line)
        if len(ents) < 2:
            continue
        kind, toks = ents[1]
        if kind != "s" or not _is_word(toks[0]):
            return False
        words = words + 1
    return words > 0


# ------------------------------------------------------------------ discovery
@dataclass
class Discovery:
    monitors: list[MonitorSeries]
    ignored: list[str]
    searched: list[str]
    files: list[Path]


def _listing(d: Path) -> list[Path] | None:
    """`d`'s entries, sorted, or None when it cannot be listed (a directory at mode 000): a
    directory the reader could not read is passed over and said in `ignored`, never a traceback
    (T-ZERO-UNLISTABLE)."""
    try:
        return sorted(d.iterdir())
    except OSError:
        return None


def _candidate_files(start_dir: Path, ignored: list[str], case_dir: Path):
    if not may_read(start_dir):         # MCP-3: a directory listed, or a table sized, is confined
        return
    entries = _listing(start_dir)
    if entries is None:
        ignored.append(str(start_dir.relative_to(case_dir)))
        return
    for f in entries:
        there = kind(f, stat.S_ISREG)
        if there is None:               # listed, and its directory cannot be searched
            ignored.append(str(f.relative_to(case_dir)))
        if not there:
            continue
        if f.suffix == ".dat":
            if may_read(f):
                yield f
        elif f.suffix == "":
            try:                        # VER-14: its first line decided whether it is a monitor
                with reading(f), f.open("r", errors="replace") as fh:
                    head = fh.readline()
            except OSError:
                continue
            if head.lstrip().startswith("# Probe"):
                yield f


def discover(case_dir: Path, checks: str = "default") -> Discovery:
    """Every monitor under `postProcessing/`. `checks` is `--checks` (GATE-13): under `next` a
    table whose rows carry a word second (`per_patch`) is read, so listed (VER-14), and ignored."""
    from courant.verify.checks import enabled

    patches_aside = enabled("monitors.per_patch", checks)
    post = case_dir / POST
    searched = [POST]
    if not may_read(post) or not is_dir(post):      # MCP-3: listed, so confined like a read
        return Discovery([], [], searched, [])
    entries = _listing(post)
    if entries is None:
        return Discovery([], [POST], searched, [])
    groups: dict[tuple[str, str], list[Path]] = {}
    ignored: list[str] = []
    for obj in (p for p in entries if is_dir(p) and may_read(p)):
        if _IGNORED.search(obj.name):
            ignored.append(f"{POST}/{obj.name}")
            continue
        starts = _listing(obj)
        if starts is None:
            ignored.append(f"{POST}/{obj.name}")
            continue
        for start in sorted((d for d in starts if _is_number(d.name) and is_dir(d)),
                            key=lambda d: float(d.name)):
            for f in _candidate_files(start, ignored, case_dir):
                if _IGNORED.search(f.name):
                    ignored.append(str(f.relative_to(case_dir)))
                    continue
                groups.setdefault((obj.name, f.name), []).append(f)
    monitors: list[MonitorSeries] = []
    files: list[Path] = []
    budget = MAX_BYTES
    for (obj, fname), paths in sorted(groups.items()):
        if len(files) + len(paths) > MAX_FILES:
            ignored.extend(str(p.relative_to(case_dir)) for p in paths)
            continue
        try:
            size = sum_ints(p.stat().st_size for p in paths)
        except OSError:                 # vanished since it was listed: not read, not listed
            ignored.extend(str(p.relative_to(case_dir)) for p in paths)
            continue
        if size > budget:
            ignored.extend(str(p.relative_to(case_dir)) for p in paths)
            continue
        budget = budget - size
        tables = []
        for p in paths:
            try:                        # VER-14: read, so listed, whether or not it parses
                with reading(p):
                    text = p.read_text(errors="replace")
            except OSError:             # unreadable: not read, so not listed (VER-14)
                ignored.append(str(p.relative_to(case_dir)))
                continue
            if patches_aside and per_patch(text):
                ignored.append(str(p.relative_to(case_dir)))
                continue
            t = parse_table(text)
            if t is not None:
                tables.append((p, t))
        if not tables:
            ignored.extend(str(p.relative_to(case_dir)) for p in paths)
            continue
        files.extend(p for p, _ in tables)
        columns = tables[-1][1].columns
        usable = [(p, t) for p, t in tables if t.columns == columns]
        rows = [r for _, t in usable for r in t.rows]
        bad = sum_ints(t.bad_rows for _, t in usable)
        total = sum_ints(t.total_rows for _, t in usable)
        merged, discarded, span = _merge_restarts(rows)
        stem = fname[:-4] if fname.endswith(".dat") else fname
        source = ";".join(str(p.relative_to(case_dir)) for p, _ in usable)
        vectors = tables[-1][1].vectors
        for j, col in enumerate(columns):
            mid = f"{obj}/{stem}:{col}"
            findings: list[Finding] = []
            reason = None
            if discarded:
                findings.append(Finding("CONV.RESTART_OVERLAP", "WARN", mid, "M1-S-5",
                                        {"fraction": RESTART_MAJORITY},
                                        {"monitor": mid, "discarded_samples": discarded,
                                         # _merge_restarts sets span whenever discarded > 0
                                         "discarded_time_range": list(cast(tuple, span))}))
                if discarded > RESTART_MAJORITY * (len(merged) + discarded):
                    reason = "RESTART_OVERLAP_MAJORITY"
            if total and bad > BAD_ROW_FRACTION * total:
                findings.append(Finding("CONV.MONITOR_UNREADABLE", "WARN", mid, "table reader",
                                        {"fraction": BAD_ROW_FRACTION},
                                        {"monitor": mid, "bad_rows": bad, "rows": total}))
                reason = "UNREADABLE_ROWS"
            monitors.append(MonitorSeries(
                id=mid, column=col, source=source, times=[r[0] for r in merged],
                values=[r[1][j] for r in merged],
                vector=f"{obj}/{stem}:{vectors[col]}" if col in vectors else None,
                reader_findings=tuple(findings), not_assessable=reason))
    return Discovery(monitors, sorted(set(ignored)), searched, files)


def sum_ints(values) -> int:
    total = 0
    for v in values:
        total = total + int(v)
    return total


# ------------------------------------------------------------------ the log
def from_events(events, *, first_solve: bool = False) -> tuple[dict[str, list[float]], Clock, int]:
    """(each field's initial residual per step, the clock, the number of steps). A field solved
    more than once in a step gives its last solve's value, or with `first_solve` its first, as
    residualControl reads it (TRD VER-16a, `residual.first_solve` behind `--checks next`)."""
    from courant.events.core import EventKind

    residuals: dict[str, list[float]] = {}
    times, clock_s, exec_s = [], [], []
    for e in events:
        if e.kind is not EventKind.RESIDUAL:
            continue
        p = e.payload
        values = p.initial_residuals
        if first_solve and p.first_initial_residuals:
            values = {**values, **p.first_initial_residuals}
        for name, value in values.items():
            residuals.setdefault(name, []).append(value)
        times.append(p.time if p.time is not None else float(len(times) + 1))
        clock_s.append(p.clock_time)
        exec_s.append(p.exec_time)
    return residuals, Clock(times, clock_s, exec_s), len(times)


def ranks_from_log(log_text: str, *, deep: bool = False) -> tuple[int, str]:
    """The banner's `nProcs` (`courant.forks.nprocs`: in the log's first 20,000 characters, as
    in 0.7.x; with `deep`, `version.banner_depth` behind `--checks next`, in the banner's own
    lines past a cluster's preamble too), else a serial run's 1."""
    from courant import forks

    n = forks.nprocs(log_text, deep=deep)
    if n is not None:
        return n, "log_nprocs"
    return 1, "serial"


def solver_from_log(log_text: str, *, deep: bool = False) -> str | None:
    """The program the log's first `Exec :` line names (`courant.forks.exec_program`, `deep` as
    for `ranks_from_log`)."""
    from courant import forks

    return forks.exec_program(log_text, deep=deep)


def regime_of(config, solver: str | None, clock: Clock,
              checks: str = "default") -> tuple[str | None, str, dict | None]:
    """config first, then the solver table, then the time column (M1-R-1 to R-4).

    Under `--checks next` a local-time-stepping case is steady (TRD VER-19): its pseudo-time
    marches to a steady state, so a stopping point is a fact about it. Its solver is a PIMPLE
    solver the table calls transient, and that is no conflict: the solver runs PIMPLE either
    way, and whether PIMPLE marches in time is the scheme's to say. The solver table is v2406's
    own under `next` (VER-21)."""
    from courant.case import solvers

    by_config = None
    lts = False
    if config is not None and getattr(config, "ddt_scheme", None):
        by_config = "steady" if config.marches_to_steady_state(checks) else "transient"
        lts = by_config == "steady" and not config.is_steady(checks)
    by_solver = None
    pair = getattr(config, "pair", None)            # the run's (fork, version), APL-8
    if solver and solvers.is_known(solver, checks, pair=pair):
        by_solver = "steady" if solvers.is_steady(solver, checks, pair=pair) else "transient"
    conflict = None
    if by_config and by_solver and by_config != by_solver and not lts:
        conflict = {"config": by_config, "solver": by_solver}
    if by_config:
        return by_config, "config", conflict
    if by_solver:
        return by_solver, "solver", None
    t = list(clock.times)
    if len(t) >= 2:
        integral = all(float(x).is_integer() for x in t) and all(t[i + 1] - t[i] == 1.0
                                                                 for i in range(len(t) - 1))
        return ("steady" if integral else "transient"), "inferred", None
    return None, "unknown", None


def ended_by(events, exit_code: int | None = 0) -> tuple[str | None, int | None]:
    """How the run ended, and the steps it wrote: "signal" or "crash" from a CRASH event; else
    "unknown" when `exit_code` is None (`run_exit_code`: none was given and the log does not end
    in End, VER-5.16), so the run may not be over; else None, a run that reached its end."""
    from courant.events.core import EventKind

    steps = len([e for e in events if e.kind is EventKind.RESIDUAL])
    for e in events:
        if e.kind is EventKind.CRASH:
            return ("signal" if e.payload.signal else "crash"), steps
    return ("unknown" if exit_code is None else None), steps


# ------------------------------------------------------------------ which monitors are the answer
#: CONV-4a. By default the answer is the totals a function object writes. A front/rear or
#: pressure/viscous split is a diagnostic of a total, and judging it as well lets the least
#: relevant column decide the run. Splits are excluded only where their total is present in
#: the same file. `--monitor` patterns replace the default entirely.
_FORCE_SPLIT = re.compile(r"^(pressure|viscous|porous)_[xyz]$")
_COEFF_SPLIT = re.compile(r"\((f|r)\)$")


def select(monitors, patterns) -> tuple[list, list, str]:
    """(selected, not selected, basis)."""
    import fnmatch

    if patterns:
        chosen = [m for m in monitors
                  if any(fnmatch.fnmatchcase(m.id, p) or fnmatch.fnmatchcase(m.column, p)
                         for p in patterns)]
        return chosen, [m.id for m in monitors if m not in chosen], "user_patterns"
    by_file: dict[str, set[str]] = {}
    for m in monitors:
        by_file.setdefault(m.id.rsplit(":", 1)[0], set()).add(m.column)
    chosen, dropped = [], []
    for m in monitors:
        cols = by_file[m.id.rsplit(":", 1)[0]]
        split = ((_FORCE_SPLIT.match(m.column) and "total_x" in cols) or
                 (_COEFF_SPLIT.search(m.column) and m.column.split("(")[0] in cols))
        (dropped.append(m.id) if split else chosen.append(m))
    return chosen, dropped, "default_totals"


# ------------------------------------------------------------------ the entry point
def assess_case(case_dir: str | Path | None, *, log_text: str, events, config=None,
                solver: str | None = None, options: Options = Options(),
                read: tuple = (), exit_code: int | None = 0,
                checks: str = "default", log_cut: bool = False) -> Convergence:
    """Read the case's monitors and the log's residuals and clock, then `assess()`. `checks` is
    `--checks` (GATE-13): it decides the regime (`regime_of`), and under `next` a steady run's
    residuals are each field's first solve (VER-16a) and a per-patch table is no monitor
    (`discover`, `monitors.per_patch`).

    `exit_code` is the one the log was parsed with (`courant.watcher.exitcode.run_exit_code`).
    None means the run's end is unknown (VER-5.16): the assessment says so and reports no waste
    figure. The default, 0, is the parser's own: a run known to have ended, or one `courant
    watch` is following live, whose answer so far is what it asks for (LIVE-3).

    `log_cut` (`RunInputs.log_cut`, GATE-10): the log is longer than the most Courant reads of
    one log and `log_text` is its head; a run whose end is unknown is then said to be unread
    there ("unread"), not to stop there.

    `Convergence.inputs` is the verdict's manifest function applied to this run (VER-14):
    `read`, the manifest of what the caller already read for it (the ingest's log, deck and
    checkMesh log, where the regime and the clock came from), merged with every case file this
    function read, parsed or not, as its readers noted it.
    """
    from courant.case.reads import recording
    from courant.verify.schema import manifest, merge

    from courant.verification.convergence import reads_first_solve
    from courant.verify.checks import BANNER_DEPTH, enabled

    residuals, clock, steps = from_events(
        events, first_solve=reads_first_solve(config, checks, events=events))
    deep = enabled(BANNER_DEPTH, checks)           # P-BANNER-DEPTH, behind --checks next
    solver = solver or solver_from_log(log_text, deep=deep)
    regime, basis, conflict = regime_of(config, solver, clock, checks)
    ranks, ranks_basis = ranks_from_log(log_text, deep=deep)
    how, last = ended_by(events, exit_code)
    if log_cut and how == "unknown":
        how = "unread"
    if case_dir:
        with recording(case_dir) as reads:
            found = discover(Path(case_dir), checks)
        inputs = merge(read, manifest(case_dir, reads.paths()))
    else:
        found, inputs = Discovery([], [], [], []), tuple(read)
    chosen, unselected, basis_sel = select(found.monitors, options.monitors)
    meta = RunMeta(regime=regime, regime_basis=basis, regime_conflict=conflict, ranks=ranks,
                   ranks_basis=ranks_basis, ended_by=how, last_complete_step=last,
                   paths_searched=tuple(found.searched), monitors_ignored=tuple(found.ignored),
                   monitors_unselected=tuple(unselected), selection=basis_sel)
    return assess(chosen, residuals, clock, meta, options, inputs)
