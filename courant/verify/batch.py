"""Verify every run under a directory (TRD VER-12, GATE-11), in sorted order: one at a time, or
`--jobs N` at once with identical results, and optionally through the verdict cache."""

from __future__ import annotations

import re
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from courant.case import reads
from courant.case.mesh import is_read_by_its_case
from courant.verify.ingest import InputError, sidecar_of


def _loose_log(p: Path) -> bool:
    """A `*.log` or `*.log.gz` file that does not start with `log.`: a run of its own (`run_at`),
    by its name alone."""
    return (p.name.endswith(".log") or p.name.endswith(".log.gz")) and not p.name.startswith("log.")


def _holds_a_log(p: Path) -> bool:
    """Under `log.by_content` (TRD VER-24): whether the directory holds a solver log found by
    what it holds (`tail.logs_by_content`, the case reader's own finding) that makes it a case.
    In an OpenFOAM case (it holds `system/controlDict`) every such log does, a `simpleFoam.log`
    and a log in its `logs/` included, as the case reader takes them. In any other directory
    only one directly in it that is not a run of its own by name (`_loose_log`) does, so a
    directory of `*.log.gz` runs and their sidecars, or of decks beside a shared `logs/`, stays
    a directory of runs."""
    from courant.cli.tail import logs_by_content

    foam = reads.is_file(p / "system" / "controlDict")
    return any(foam or (c.parent == p and not _loose_log(c))
               for c in logs_by_content(p, finished=True))


def run_at(p: Path, checks: str = "default") -> tuple[Path, Path | None] | None:
    """(target, case_json) when `p` is a run, else None: the one rule for what a run is. A
    directory holding a `log.*` file is a case directory; a `*.log` or `*.log.gz` file that does
    not start with `log.` is a log, paired with its sidecar (`sidecar_of`) when it is there.
    Under `log.by_content` (`checks`, TRD VER-24) a directory is a case directory too when it
    holds a solver log found by its content (`_holds_a_log`), whatever its name.

    A directory whose entries cannot be read (`reads.unreadable_dir`: mode 000, or listed and
    not searched, mode 0644) may hold a run, so it is one, and reading it says why it cannot be
    read: never a traceback, never a dropped row (GATE-14). A path whose own kind cannot be told
    (`reads.kind` is None: it lies in such a directory) is not a run; that directory is the row.
    Every test of a path goes through `reads.kind`, so this never raises."""
    p = Path(p)
    is_dir = reads.kind(p)
    if is_dir is None:
        return None
    if is_dir:
        if reads.unreadable_dir(p) is not None:
            return (p, None)
        try:
            if any(c.name.startswith("log.") and reads.kind(c, stat.S_ISREG)
                   for c in p.iterdir()):
                return (p, None)
        except OSError:
            return (p, None)
        from courant.verify.checks import LOG_BY_CONTENT, enabled

        if enabled(LOG_BY_CONTENT, checks) and _holds_a_log(p):
            return (p, None)
        return None
    if reads.kind(p, stat.S_ISREG) and _loose_log(p):
        sidecar = sidecar_of(p)
        return (p, sidecar if reads.is_file(sidecar) else None)
    return None


def discover(root: str | Path, checks: str = "default") -> list[tuple[Path, Path | None]]:
    """(target, case_json) for each run: case directories with a log.*, and *.log / *.log.gz files.

    A directory that cannot be read inside a case directory already found, at any depth below a
    directory the case's readers read (`mesh.is_read_by_its_case` of the first name under the
    nearest case: `constant/polyMesh`, `0/<region>`, `processors4`), is not a run of its own: the
    case's own row and verdict cover it (GATE-14, T-PRECHECK-2 C5). Any other unreadable
    directory (a sweep's `run3` under a top-level `log.blockMesh`), and every readable nested
    run, keeps its row.

    `root` itself may be a case (a readable directory with a `log.*` at its top). Then a
    directory that cannot be read inside it, and in no case found under it, is held back: if
    nothing else under `root` is a run, `root` is one case (`runs_under`) and those directories
    are its own, so none is a run and this returns no run; if something else is, `root` is a
    directory of runs and each is a row. The same rule as `runs_under`, so neither a case named
    as DIR nor `verify --batch` on it turns a directory inside the case into the only run.

    Under `log.by_content` (`checks`, TRD VER-24) `run_at` finds a case by its log's content,
    and an OpenFOAM case's own `logs/` and everything in it, and every file directly in it, is
    the case's, never a run (in a directory that is a case only by a `log.*` at its top, each is
    a run by 0.8.0's rule, as before); any other
    directory inside a case found (a time, `constant`, a sweep's `run3`) is a run only by 0.8.0's
    rule, so no file inside a case (a field, a VTK file) is read for a banner. `verify --batch`,
    `precheck` (`runs_under`) and `courant gate` (`gate.run._targets`) list runs by this one
    function."""
    from courant.verify.checks import LOG_BY_CONTENT, enabled

    root = Path(root)
    content = enabled(LOG_BY_CONTENT, checks)
    root_is_case = bool(reads.kind(root)) and reads.unreadable_dir(root) is None \
        and run_at(root, checks) is not None
    runs: list[tuple[Path, Path | None]] = []
    cases: set[Path] = set()                 # sorted rglob yields a parent before its entries
    held: set[Path] = set()                  # unreadable, and inside `root` alone
    # Under `log.by_content`, a log directly in a `root` that is a case is held back as `held`
    # is: the case's own when nothing else under `root` is a run, a row of its own when
    # something is (a directory of runs with a stray `log.*` at its top keeps every row, as in
    # 0.8.0; found by T-GATE-DEFAULT's promotion, precheck's finding 1).
    root_files: list[tuple[Path, Path | None]] = []
    foam: dict[Path, bool] = {}              # whether a case found is an OpenFOAM case
    for p in sorted(root.rglob("*")):
        # processor<N>/ holds a decomposed run's pieces; only that name is skipped (SEC070-13).
        if any(part.startswith(".") or re.fullmatch(r"processor\d+", part)
               for part in p.relative_to(root).parts):
            continue
        mode = checks
        if content:
            case = next((d for d in p.parents if d in cases or (d == root and root_is_case)),
                        None)
            if case is not None:
                inside = p.relative_to(case).parts
                if case not in foam:
                    foam[case] = reads.is_file(case / "system" / "controlDict")
                # An OpenFOAM case's `logs/`, and every file directly in it (a `simpleFoam.log`),
                # are the case's, as the case reader takes them (`_holds_a_log`). In any other
                # directory found as a case (a stray `log.*` at its top) each is a run by 0.8.0's
                # rule, so a directory of `*.log.gz` runs keeps its rows (review of GATE-17's
                # promotion, finding 2).
                if foam[case] and inside[0] == "logs":
                    continue
                if foam[case] and len(inside) == 1 and reads.kind(p) is False:
                    if case == root and (own := run_at(p, checks)) is not None:
                        root_files.append(own)
                    continue
                mode = "0.8.0"          # 0.8.0's rule (GATE-17: the default reads by content)
        run = run_at(p, mode)
        if run is None:
            continue
        if reads.kind(p):                     # a case directory (run_at told its kind)
            if reads.unreadable_dir(p) is not None:
                case = next((d for d in p.parents if d in cases), None)
                if case is not None and is_read_by_its_case(p.relative_to(case).parts[0]):
                    continue
                if root_is_case:
                    held.add(p)
            cases.add(p)
        runs.append(run)
    if root_is_case and all(t in held for t, _ in runs):
        return []
    return sorted(runs + root_files, key=lambda run: run[0]) if root_files else runs


def runs_under(root: str | Path, checks: str = "default") -> list[tuple[Path, Path | None]]:
    """The runs `root` names (GATE-14): every run under it (`discover`, the one answer), and
    `root` alone only when `discover` finds none there and `root` is itself a run (`run_at`), so
    a directory of runs with a stray `log.*` at its top is still a directory of runs.

    Raises `InputError` when `root` is a directory whose entries cannot be read
    (`reads.unreadable_dir`), before anything is judged: a DIR that cannot be read is refused,
    never judged as one run (T-PRECHECK-2 C3)."""
    root = Path(root)
    if reads.kind(root):
        why = reads.unreadable_dir(root)
        if why is not None:
            raise InputError(f"{root.name} {why}")
    found = discover(root, checks)
    if found:
        return found
    own = run_at(root, checks)
    return [own] if own is not None else []


def one_case(root: str | Path, log: str | Path) -> list[tuple[Path, Path | None]]:
    """The runs a directory names when `--log` names its solver log (TRD VER-24, GATE-21): the
    directory itself, as one case, on `courant verify --batch` and `courant precheck` alike.
    Raises `InputError` for a log that is not a file or a root that is not a directory, before
    anything is judged."""
    root = Path(root)
    if not reads.is_file(Path(log)):
        raise InputError(f"no such log file: {log}")
    if not reads.is_dir(root):
        raise InputError(f"--log names a case directory's solver log; {root} is not a directory")
    return [(root, None)]


@dataclass
class BatchResult:
    """The outcome of one batch: a result per run, in sorted-path order, and what the cache did.
    `pages` holds each run's HTML report, in the same order (None where it has no verdict or its
    report could not be drawn), when
    `verify_batch` was asked for them (`page_schema`); else it is empty. `unreported` holds, in
    the same order, why a judged run's report could not be drawn (None where it was, or where
    the run has no verdict), each said on stderr as well (`report_missing_line`)."""

    results: list = field(default_factory=list)      # (target, verdict or None, error or None)
    hits: int = 0
    misses: int = 0
    pages: list = field(default_factory=list)
    runs: list = field(default_factory=list)         # (target, sidecar), in the same order
    unreported: list = field(default_factory=list)


def report_missing_line(target: str | Path, why: str) -> str:
    """The one stderr line for a judged run whose HTML report could not be drawn (GATE-25): the
    run, why, and that its verdict stands. One line whatever the run's path holds."""
    from courant.verify.render import _one_line, _shown

    return _one_line(_shown(f"courant: the HTML report of {target} could not be drawn ({why}); "
                            "its verdict stands, and no report is written for it"))


def _verify_one(job: tuple):
    """One run, in a worker or in this process: ((verdict JSON, report or None, why the report
    is missing or None) or None, error or None).

    A verdict crosses the process boundary as its canonical JSON, so a parallel run and a serial
    run hand back the same bytes by construction. The run is read within its time limit
    (`courant.verify.limit`, GATE-10), in a child of whichever process runs it. Its report, when
    asked for, is drawn afterwards in a child and a limit of its own, the same number of seconds
    (GATE-25), so asking for a report never costs a run its verdict, and a run with its report
    can take up to twice the limit: a report that raises or meets the limit is that run's report
    missing (None, and why), and nothing else."""
    from courant.verify import limit

    target, sidecar, spec, locked, checks, log, timeout, page_schema, own = job
    root = target if reads.is_dir(target) else Path(target).parent
    try:
        text = limit.run_limited(read_run, (target, sidecar, spec, locked, checks, log, own),
                                 timeout, root=root)
    except InputError as exc:
        return None, str(exc)
    if isinstance(text, limit.TimedOut):                # GATE-10: no verdict, the one sentence
        return None, text.sentence()
    page = missing = None
    if page_schema is not None:
        try:
            page = limit.run_limited(draw_run, (text, target, sidecar, spec, locked, checks, log,
                                                page_schema, own), timeout, root=root)
        except Exception as exc:                       # noqa: BLE001  the report alone is lost
            page, missing = None, f"{type(exc).__name__}: {exc}"
        if isinstance(page, limit.Ended):              # no report: ended from outside
            page, missing = None, page.sentence()
        elif isinstance(page, limit.TimedOut):         # no report
            page, missing = None, f"not drawn within the time limit of {page.seconds:g} s"
        elif page is not None and not isinstance(page, str):
            page, missing = None, "the renderer returned no page"
    return (text, page, missing), None


def read_run(target: str | Path, sidecar: str | Path | None, spec: str | Path | None,
             locked: str | None, checks: str = "default", log: str | Path | None = None,
             own: str | Path | None = None) -> str:
    """One run of a set as `courant verify RUN` reads it (GATE-21), in the child the time limit
    ends: its verdict as canonical JSON. `own` is the file its report is written to: there, it
    is the command's own output, never read for a banner (`tail.own_outputs`, VER-24), as
    `courant verify RUN --html F` excludes F, so a report written into the case on an earlier
    run is not an input of the next. Raises `InputError`."""
    from courant.cli.tail import own_outputs
    from courant.verify import verify_path

    with own_outputs(own):
        return verify_path(target, sidecar, spec=spec, spec_locked_sha256=locked,
                           checks=checks, log=log).to_json()


def draw_run(text: str, target: str | Path, sidecar: str | Path | None,
             spec: str | Path | None, locked: str | None, checks: str = "default",
             log: str | Path | None = None, page_schema: int = 2,
             own: str | Path | None = None) -> str:
    """The HTML report of the verdict `read_run` gave (`text`) in `page_schema`, in a child of
    its own (GATE-25): the run's inputs read again as `read_run` read them, `own` excluded alike,
    for the report's charts. Raises what the readers or the renderer raise."""
    from courant.cli.tail import own_outputs
    from courant.verify import from_path, load_verdict, with_spec
    from courant.verify.html import render_html
    from courant.verify.verdict2 import in_schema

    with own_outputs(own):
        inputs = from_path(target, sidecar, checks=checks, log=log)    # as verify_path reads it
        if spec is not None:
            inputs = with_spec(inputs, spec, locked)
    return render_html(in_schema(load_verdict(text), page_schema), inputs)


def verify_batch(root: str | Path, *, jobs: int = 1, cache=None, spec: str | Path | None = None,
                 spec_locked_sha256: str | None = None, rules=(), runs=None,
                 checks: str = "default", log: str | Path | None = None,
                 timeout: float | None = None, page_schema: int | None = None,
                 html_of: Callable[[Path], Path] | None = None) -> BatchResult:
    """Verify every run under `root` (GATE-11).

    `jobs` runs in parallel, in separate processes; the results are identical to `jobs=1` and in
    the same order. `cache` is a `courant.verify.cache.VerdictCache` or None (no cache). A
    `spec` (and the hash it was locked at) applies to every run. `runs`, a list of
    `(target, sidecar)`, names the runs instead of `discover(root)` finding them (the GitHub
    Action names its own); each is keyed by its path under `root`.

    `checks` (TRD VER-24, for the API until the CLI takes `--checks` on a batch) is the mode
    every run is found (`runs_under` under `log.by_content`, which raises `InputError` for a
    `root` that cannot be read; else `discover`) and judged under; `log` (`--log`, `courant.toml`'s `log`)
    names the solver log of the one run given. Either one bypasses the cache, whose keys know
    neither. `timeout` is the limit on reading each run (GATE-10; None or 0:
    none): a run stopped at it is an error, the limit's sentence, and is never cached.
    `page_schema` (`--html` on a set of runs, GATE-21) asks for each run's HTML report in that
    verdict schema (`BatchResult.pages`); it bypasses the cache too, which holds no report.
    `html_of` gives the file each run's report is written to, read as its own output and never
    as an input (`read_run`'s `own`), as `courant verify RUN --html F` reads F."""
    from courant.verify import cache as vcache
    from courant.verify.checks import LOG_BY_CONTENT, enabled
    from courant.verify.verdict2 import load_verdict

    root = Path(root)
    if checks != "default" or log is not None or page_schema is not None:
        cache = None
    # Under `log.by_content` the runs are `runs_under`'s, as `gate` and `precheck` list them, so
    # a case named as `root` is its one run; by default `discover`'s, as in 0.8.0.
    find = runs_under if enabled(LOG_BY_CONTENT, checks) else discover
    runs = find(root, checks) if runs is None else [(Path(t), None if c is None else Path(c))
                                                for t, c in runs]
    out = BatchResult(results=[None] * len(runs), runs=list(runs),
                      pages=[] if page_schema is None else [None] * len(runs),
                      unreported=[None] * len(runs))
    ctx = vcache.context(spec=spec, spec_locked_sha256=spec_locked_sha256, rules=rules) \
        if cache is not None else None
    keys: dict[int, str] = {}
    snaps: dict[int, list[str]] = {}
    pending: list[int] = []
    for i, (target, sidecar) in enumerate(runs):
        if cache is not None:
            name = target.relative_to(root).as_posix() if target.is_relative_to(root) else str(target)
            keys[i] = vcache.run_key(cast(dict, ctx), name)     # ctx is set when cache is
            snaps[i] = vcache.snapshot(target, sidecar)        # before it is read, not after
            hit = cache.get(keys[i], target, sidecar, snaps[i])
            if hit is not None:
                out.results[i] = (target, hit, None)
                out.hits += 1
                continue
            out.misses += 1
        pending.append(i)

    work = [(str(runs[i][0]), None if runs[i][1] is None else str(runs[i][1]),
             None if spec is None else str(spec), spec_locked_sha256, checks,
             None if log is None else str(log), timeout, page_schema,
             None if html_of is None else str(html_of(runs[i][0]))) for i in pending]
    jobs = max(1, min(int(jobs), len(work) or 1))
    if jobs == 1:
        done = [_verify_one(w) for w in work]
    else:
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max_workers=jobs, mp_context=multiprocessing.get_context("spawn")) as pool:
            done = list(pool.map(_verify_one, work))
    for i, (text, err) in zip(pending, done, strict=True):
        target, sidecar = runs[i]
        if err is not None:
            out.results[i] = (target, None, err)
            continue
        text, page, missing = text                           # no error: _verify_one gave all
        if page_schema is not None:
            out.pages[i] = page
            if page is None:                                 # GATE-25: said, never silent
                out.unreported[i] = missing or "no page"
                print(report_missing_line(target, out.unreported[i]), file=sys.stderr)
        verdict = load_verdict(text)
        out.results[i] = (target, verdict, None)
        if cache is not None:
            cache.put(keys[i], target, sidecar, verdict, snaps[i])
    return out


def verify_all(root: str | Path, *, jobs: int = 1, cache=None, spec: str | Path | None = None,
               spec_locked_sha256: str | None = None):
    """(target, verdict or None, error or None) per run; verdicts are `courant.verdict/2`."""
    return verify_batch(root, jobs=jobs, cache=cache, spec=spec,
                        spec_locked_sha256=spec_locked_sha256).results


def summarise(results, schema: int | None = None) -> tuple[str, int]:
    """(summary line, exit code). The line is in the verdicts' own words: `accept`, `reject`
    and `insufficient` for `courant.verdict/2`, the version 1 words for `--schema 1`. With no
    verdict to go by (every run unreadable), `schema` decides; it defaults to 2."""
    from courant.verify.verdict2 import FROM_V1, VerdictV2, as_v1

    counts = {"TRUSTWORTHY": 0, "NOT_TRUSTWORTHY": 0, "NOT_ASSESSABLE": 0}
    errors = 0
    for _, v, err in results:
        if err:
            errors += 1
        else:
            counts[as_v1(v).verdict] += 1
            if schema is None:
                schema = 2 if isinstance(v, VerdictV2) else 1
    total = len(results)
    if schema == 1:
        words = {"TRUSTWORTHY": "trustworthy", "NOT_TRUSTWORTHY": "not trustworthy",
                 "NOT_ASSESSABLE": "not assessable"}
    else:
        words = FROM_V1
    line = (f"{total} runs: " + ", ".join(f"{counts[k]} of {total} {words[k]}" for k in counts)
            + (f", {errors} of {total} unreadable" if errors else ""))
    from courant.cli.exits import BY_VERDICT, UNREADABLE, worst_of

    code = worst_of([BY_VERDICT[k] for k in counts if counts[k]] + ([UNREADABLE] if errors else []))
    return line, code
