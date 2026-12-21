"""The CI gate: verify the runs a repository names, write the summary and the packs, and decide
whether the check passes (TRD GATE-7, GATE-8, GATE-11).

This is the logic behind `courant gate`, which the composite Action (`.github/actions/
courant-gate/`) calls and nothing else: the Action has no logic of its own. The verdicts come
from `courant.verify` (ARC-13); what this module adds is which runs, where their output is, and
what a verdict does to a check (`courant.verify.outcome`).

Read-only on the repository except two places the caller names: the packs directory, and the
`pack-store` path, which must lie inside the repository root. No network is opened.

Exit codes of the gate:

- 0 the check passes;
- 1 at least one run was judged and fails the check (GATE-7: anything but `accept`, or
  anything but `reject` when `fail-on` says so; always a void or invalid specification);
- 4 something could not be judged: a configuration error, a glob that matches no run, a run
  with no output where `outputs` named one, or an unreadable input (GATE-10). It outranks 1.
"""

from __future__ import annotations

import glob
import re
import shutil
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import zip_longest
from pathlib import Path
from typing import TYPE_CHECKING, cast

from courant.cli import exits
from courant.gate.config import ConfigError, GateConfig, RunGroup
from courant.verify.outcome import check_fails, first_reason, spec_integrity
from courant.verify.render import _md_code, _md_name, _one_line, _shown

if TYPE_CHECKING:
    from courant.verify.verdict2 import VerdictV2

#: VER-10's table (b) for `gate`, kept in `courant.cli.exits`.
EXIT_PASS, EXIT_FAIL, EXIT_UNJUDGED = exits.GATE_PASS, exits.GATE_FAIL, exits.GATE_UNJUDGED


@dataclass
class Row:
    """One run's line in the summary."""

    run: str
    kind: str                      # "verdict" | "no-output" | "no-match" | "unreadable"
    verdict: str | None = None
    basis: str | None = None
    rule: str | None = None
    grade: str | None = None
    reason_code: str | None = None
    reason: str | None = None
    failed: bool = False
    why: str = ""                  # why it fails the check, or why it passes though not an accept
    error: str | None = None
    pack: str | None = None
    #: TRD APL-5: what the verdict rests on, in plain words (`coverage.headline`), when the
    #: verdict states its coverage (`verdict.coverage`, `--checks next`); None otherwise.
    rests_on: str | None = None
    #: §32, GATE-22: the run's tier and zone (the verdict's `run.tier` and `zone`, each stated
    #: under `verdict.tier` only, so None under `--checks 0.8.0`) and its
    #: reasons' codes, in the verdict's order. None, None and () for a run with no verdict.
    tier: int | None = None
    zone: int | None = None
    reasons: tuple[str, ...] = ()
    #: GATE-25: each reason's sentence, in the order of `reasons`; () for a run with no verdict.
    messages: tuple[str, ...] = ()


@dataclass
class GateResult:
    rows: list[Row] = field(default_factory=list)
    exit_code: int = EXIT_PASS
    fail_on: str = "not-accept"
    version: str = ""
    pack_store: str | None = None
    packs_dir: str | None = None
    cache_hits: int = 0
    #: The mode the runs were judged under (`--checks`): under `verdict.tier` the summary is
    #: GATE-25's (`render_summary`).
    checks: str = "default"
    #: The repository root as an absolute path, so that a path in a reason or an error is written
    #: relative to it (`_relative`); None where the result was not made by `run_gate`.
    root: str | None = None
    #: GATE-25: the judged runs whose HTML report was asked for and could not be drawn, in the
    #: rows' order; the summary's foot names them (`render_summary`), each said on stderr too.
    reports_missing: list[str] = field(default_factory=list)


def _run_name(p: Path) -> str:
    n = p.name
    for suffix in (".gz", ".log"):
        n = n.removesuffix(suffix)
    return n


def _expand(root: Path, pattern: str) -> list[Path]:
    if Path(pattern).is_absolute() or ".." in Path(pattern).parts:
        raise ConfigError(f"paths: {pattern!r} leaves the repository; use a path under {root.name}/")
    hits = sorted(glob.glob(pattern, root_dir=root, recursive=True))
    return [root / h for h in hits if not any(part.startswith(".") for part in Path(h).parts)]


def _output_for(root: Path, outputs: tuple[str, ...], name: str, checks: str = "default"
                ) -> tuple[Path, Path | None] | None:
    """The run `name`'s output under `outputs`: a directory, `name.log` or `name.log.gz` that is a
    run by `courant.verify.batch.run_at`, the one rule (a log found by its content under
    `log.by_content`, TRD VER-24), with its sidecar."""
    from courant.verify.batch import run_at

    for out in outputs:
        base = root / out
        for cand in (base / name, base / f"{name}.log", base / f"{name}.log.gz"):
            found = run_at(cand, checks)
            if found is not None:
                return found
    return None


def _rel(root: Path, p: Path) -> str:
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return str(p)


def _targets(root: Path, group: RunGroup, checks: str = "default"
             ) -> tuple[list[tuple[str, Path, Path | None]], list[Row]]:
    """(run label, target, sidecar) for each run the group names, and the rows for the ones
    that cannot be judged.

    Under `log.by_content` (`checks`, TRD VER-24) a directory the group names is read for its
    runs by `courant.verify.batch.runs_under`, the one discovery `verify --batch` and `precheck`
    use, so the three list the same runs; a directory in which it finds none is still named, and
    its row says why it cannot be judged. A group with `log` names one case directory."""
    from courant.verify.batch import run_at
    from courant.verify.checks import LOG_BY_CONTENT, enabled

    content = enabled(LOG_BY_CONTENT, checks)
    runs, problems = [], []
    for pattern in group.paths:
        # a directory, or a file that is a run by `run_at` (the one rule), with its sidecar
        matches: list[tuple[Path, Path | None]] = []
        for m in _expand(root, pattern):
            run = None if m.is_dir() else run_at(m, checks)
            if m.is_dir() or run is not None:
                matches.append((m, None if run is None else run[1]))
        if not matches:
            problems.append(Row(run=pattern, kind="no-match",
                                error=f"the pattern {pattern!r} matches no case directory or log"))
        for m, side in matches:
            label = _rel(root, m)
            if group.outputs:
                found = _output_for(root, group.outputs, _run_name(m), checks)
                if found is None:
                    where = ", ".join(group.outputs)
                    problems.append(Row(run=label, kind="no-output", error=(
                        f"no output for {_run_name(m)!r} under {where}: expected a directory "
                        f"with a log, {_run_name(m)}.log or {_run_name(m)}.log.gz")))
                    continue
                runs.append((label, found[0], found[1]))
            elif content and m.is_dir():
                from courant.verify.batch import runs_under
                from courant.verify.ingest import InputError

                try:
                    found = runs_under(m, checks) or [(m, None)]
                except InputError:               # unreadable: its own row says why (GATE-14)
                    found = [(m, None)]
                runs += [(_rel(root, t), t, c) for t, c in found]
            else:
                runs.append((label, m, side))
    if group.log is not None:
        _log_of(root, group)
        if len(runs) != 1 or not runs[0][1].is_dir():
            raise ConfigError(f"log names the solver log of one case directory; paths "
                              f"{', '.join(group.paths)} name {len(runs)} runs"
                              + ("" if len(runs) != 1 else ", and it is not a case directory"))
    return runs, problems


def _log_of(root: Path, group: RunGroup) -> Path | None:
    """The group's `log` (TRD VER-24), under `root` as `paths` are; a path that leaves the
    repository is refused as a pattern is."""
    if group.log is None:
        return None
    if Path(group.log).is_absolute() or ".." in Path(group.log).parts:
        raise ConfigError(f"log: {group.log!r} leaves the repository; use a path under "
                          f"{root.name}/")
    return root / group.log


def _pack_name(label: str) -> str:
    return label.replace("/", "__").removesuffix(".gz").removesuffix(".log") or "run"


def output_name(label: str, target: Path) -> str:
    """The name of a run's outputs on a set of runs (GATE-21): its pack directory `<name>/`, its
    record `<name>.json` and its report `<name>.html`, the same on `courant gate` and `courant
    verify --batch`. The pack name of its label, or of the target's own name when the label is
    the root itself (`verify --batch CASE`). Unique within a set only by `output_names`."""
    return _pack_name(target.name if label in ("", ".") else label)


def output_names(runs: Iterable[tuple[str, Path]]) -> dict[Path, str]:
    """{target: its outputs' name} for one set of runs, given as (label, target) (GATE-21 as
    amended 3 Dec 2026, T-REL-REVIEW): each run's `output_name`, unique within the set, so no
    run's pack, record or report is written over another's. `x.log`, `x.log.gz` and a directory
    `x` all have the name `x`; where names are one (compared without case, as a macOS disk
    compares them) the first by label keeps it and the others get `-2`, `-3`, ... in label
    order, each a name no run in the set already has. A name with no collision is its
    `output_name`, whatever else the set holds."""
    named = sorted(((output_name(label, t), label, t) for label, t in runs),
                   key=lambda n: (n[0].casefold(), n[1]))
    taken = {name.casefold() for name, _, _ in named}
    kept: set[str] = set()
    out: dict[Path, str] = {}
    for name, _label, target in named:
        if name.casefold() not in kept:
            kept.add(name.casefold())
            out[target] = name
            continue
        k = 2
        while f"{name}-{k}".casefold() in taken:
            k += 1
        taken.add(f"{name}-{k}".casefold())
        out[target] = f"{name}-{k}"
    return out


def write_outputs(verdict: VerdictV2, name: str, target: Path, sidecar: Path | None, *,
                  spec_path: Path | str | None = None, spec_locked_sha256: str | None = None,
                  log: str | None = None, schema: int = 2, packs_dir: Path | str | None = None,
                  records_dir: Path | str | None = None, html_dir: Path | str | None = None,
                  page: str | None = None, producer: str | None = None,
                  requester: str | None = None, pack_name: str | None = None,
                  sign_key=None) -> None:
    """Write one judged run's outputs on a set of runs (GATE-21): the pack `courant verify RUN
    --pack` writes (in `schema`), the record `--record` writes (always version 2, VPA-CLI-1) and
    the report `--html` writes (`page`, drawn where the run was read; None, no file, when it
    could not be drawn), each under its
    directory by `name` (`output_name`). The one writer for `courant gate` and `courant verify
    --batch`, so each run's files are the bytes one run gets. A run with no verdict has none.
    `pack_name` is the pack's directory when it is not `name`: `courant gate`'s packs keep the
    name they had before GATE-21 (`_pack_name` of the label, `.` for the root itself).
    `sign_key` signs each pack (`pack.sig`, TRD REC-4); `courant gate` passes none."""
    from courant.verify.pack import write_pack
    from courant.verify.verdict2 import in_schema

    if packs_dir is not None:
        write_pack(in_schema(verdict, schema), Path(packs_dir) / (pack_name or name), target.name,
                   sidecar.name if sidecar else None, spec_path=spec_path,
                   spec_locked_sha256=spec_locked_sha256, log=log, sign_key=sign_key)
    if records_dir is not None:
        from courant.record import write_record

        write_record(verdict, Path(records_dir) / f"{name}.json", target_name=target.name,
                     case_json_name=sidecar.name if sidecar else None, spec_path=spec_path,
                     spec_locked_sha256=spec_locked_sha256, producer=producer,
                     requester=requester, log=log)
    if html_dir is not None:
        Path(html_dir).mkdir(parents=True, exist_ok=True)
        if page is not None:          # GATE-25: a report that could not be drawn is missing alone
            Path(html_dir, f"{name}.html").write_text(page)


@dataclass
class Judged:
    """One named run and what the gate made of it: a verdict, or why there is none."""

    label: str
    target: Path
    sidecar: Path | None
    group: RunGroup
    verdict: VerdictV2 | None = None       # verify_batch's verdict; None exactly when error is set
    error: str | None = None
    page: str | None = None                # its HTML report, when asked for (`page_schema`)
    log: str | None = None                 # the group's log in its case, when it travels
    #: Why its report, asked for, could not be drawn (`BatchResult.unreported`); None otherwise.
    unreported: str | None = None
    #: Its outputs' name, unique among the runs `judge_groups` judged (`output_names`).
    name: str = ""


def check_config(root: Path, config: GateConfig) -> list[Path]:
    """The refusals that come before any run is read (a pinned version, no runs, a pack store
    outside the repository, a rules file that is not there). Returns the rules files."""
    from courant import __version__

    if config.courant_version and config.courant_version not in ("latest", __version__):
        raise ConfigError(f"{config.source} pins Courant {config.courant_version}; this is "
                          f"Courant {__version__}")
    if not config.runs:
        raise ConfigError("no runs named: give `paths` (courant.toml [[run]] or the Action's "
                          "`paths` input)")
    if config.pack_store:
        if config.pack_store.startswith("store:"):
            raise ConfigError("named pack stores are not available; give a path in the repository")
        if not (root / config.pack_store).resolve().is_relative_to(root):
            raise ConfigError(f"pack-store {config.pack_store!r} is outside the repository")
    rules = [root / r for r in config.rules]
    for r in rules:
        if not r.is_file():
            raise ConfigError(f"rules file not found: {r.relative_to(root)}")
    return rules


def _carried_logs(root: Path, config: GateConfig, checks: str) -> dict[RunGroup, str]:
    """{group: its log's path in its case} for each group with `log`, when the runs' packs or
    records carry it (GATE-21). A log outside its case is refused (`pack.log_in_case`), before
    any run is read."""
    from courant.verify.pack import log_in_case

    out = {}
    for group in config.runs:
        if group.log is None:
            continue
        runs, _ = _targets(root, group, checks)
        try:
            out[group] = log_in_case(runs[0][1], cast(Path, _log_of(root, group)))
        except ValueError as exc:
            raise ConfigError(f"log: {exc}") from exc
    return out


def judge_groups(root: Path, config: GateConfig, *, jobs: int = 1, cache=None,
                 checks: str = "default", timeout: float | None = None,
                 page_schema: int | None = None, carry_log: bool = False,
                 html_dir: str | Path | None = None) -> tuple[list[Judged], list[Row], int]:
    """Verify every run the groups name, in order, each run once. (the judged runs, the rows for
    what could not be judged, the cache hits.) Shared by `courant gate` and by
    `courant verify --batch` in a directory that has a courant.toml (GATE-8). `timeout` is the
    limit on reading each run (GATE-10, `courant.verify.limit`; None or 0: none): a run stopped
    at it is not judged, its error the limit's sentence. `page_schema` asks for each run's HTML
    report (`Judged.page`), to be written under `html_dir` by its name (`Judged.name`, unique
    among every group's runs: `output_names`), where it is the
    run's own output and never read as an input (VER-24); `carry_log` (packs or records are
    written) gives each group's log its place in its case (`Judged.log`), or refuses it
    (`_carried_logs`). Every group's runs are listed, and a configuration refused, before any
    run is read."""
    from courant.verify.batch import verify_batch

    rules = check_config(root, config)
    carried = _carried_logs(root, config, checks) if carry_log else {}
    judged: list[Judged] = []
    problems_all: list[Row] = []
    hits = 0
    seen: dict[Path, RunGroup] = {}
    listed: list[tuple[RunGroup, list[tuple[str, Path, Path | None]]]] = []
    for group in config.runs:
        runs, problems = _targets(root, group, checks)
        for label, t, _c in runs:
            first = seen.get(t)
            # SEC070-11: a run is judged once, so two groups that would judge it against other
            # specifications are refused, never settled silently by their order.
            if first is not None and (first.spec, first.spec_sha256) != (group.spec,
                                                                       group.spec_sha256):
                raise ConfigError(
                    f"{label} is named by two run groups with different specifications "
                    f"({first.spec or 'none'} and {group.spec or 'none'}); name each run in one "
                    "group, so it is judged against one specification")
        runs = [(label, t, c) for label, t, c in runs if t not in seen]
        seen.update((t, group) for _, t, _ in runs)
        for p in problems:
            p.failed = True
            p.why = p.error or ""
        problems_all += problems
        if runs:
            listed.append((group, runs))
    names = output_names((label, t) for _, runs in listed for label, t, _ in runs)
    for group, runs in listed:
        spec = root / group.spec if group.spec else None
        batch = verify_batch(root, jobs=jobs, cache=cache, spec=spec,
                             spec_locked_sha256=group.spec_sha256, rules=rules,
                             runs=[(t, c) for _, t, c in runs], checks=checks,
                             log=_log_of(root, group), timeout=timeout,
                             page_schema=page_schema,
                             html_of=None if html_dir is None else
                             lambda t, names=names: Path(cast(Path, html_dir), f"{names[t]}.html"))
        hits += batch.hits
        pages = batch.pages or [None] * len(runs)
        for (label, target, sidecar), (_, verdict, err), page, missing in zip(
                runs, batch.results, pages, batch.unreported, strict=True):
            judged.append(Judged(label, target, sidecar, group, verdict, err, page,
                                 carried.get(group), missing, names[target]))
    return judged, problems_all, hits


def run_gate(root: str | Path, config: GateConfig, *, packs_dir: str | Path | None = None,
             jobs: int = 1, cache=None, checks: str = "default",
             timeout: float | None = None, records_dir: str | Path | None = None,
             html_dir: str | Path | None = None) -> GateResult:
    """Verify every run `config` names under `root`, each read within `timeout` seconds
    (GATE-10; None or 0: no limit; a run stopped at the limit is unreadable: no verdict, no
    pack, no record, no report). `checks` (`--checks`) is the mode they are found and judged
    under. Each judged run's pack, record and report go to `packs_dir`, `records_dir` and
    `html_dir` (`write_outputs`, GATE-21); a group's log travels with its packs and records
    (`--log`, VER-24), and one outside its case is refused with them before anything is read."""
    from courant import __version__
    from courant.verify import coverage

    root = Path(root).resolve()
    result = GateResult(fail_on=config.fail_on, version=__version__,
                        pack_store=config.pack_store,
                        packs_dir=None if packs_dir is None else str(packs_dir),
                        checks=checks, root=str(root))
    judged, problems, result.cache_hits = judge_groups(
        root, config, jobs=jobs, cache=cache, checks=checks, timeout=timeout,
        page_schema=None if html_dir is None else 2, html_dir=html_dir,
        carry_log=packs_dir is not None or records_dir is not None)
    store = (root / config.pack_store).resolve() if config.pack_store else None
    result.rows += problems
    for j in judged:
        if j.error is not None:
            result.rows.append(Row(run=j.label, kind="unreadable", error=j.error, failed=True,
                                   why=j.error))
            continue
        verdict = cast("VerdictV2", j.verdict)    # error is None, so verify_batch gave a verdict
        reason = first_reason(verdict)
        fails = check_fails(verdict, config.fail_on)
        row = Row(run=j.label, kind="verdict", verdict=verdict.verdict, basis=verdict.basis,
                  rule=verdict.rule, grade=verdict.grade,
                  reason_code=reason[0] if reason else None,
                  reason=reason[1] if reason else None, failed=fails,
                  rests_on=coverage.headline(verdict),
                  tier=verdict.run.tier,
                  zone=verdict.zone, reasons=tuple(r.code for r in verdict.reasons),
                  messages=tuple(r.summary for r in verdict.reasons))
        if spec_integrity(verdict):
            row.why = f"the specification's integrity: {verdict.rule}"
        elif fails:
            row.why = f"{verdict.verdict} ({verdict.rule})"
        elif verdict.verdict == "insufficient":
            row.why = "passes: fail-on is reject"
        if j.unreported is not None:
            result.reports_missing.append(j.label)
        # as before GATE-21 (the Action's layout), unique in the set (`output_names`)
        pack = _pack_name(j.label) if j.label in ("", ".") else j.name
        write_outputs(verdict, j.name, j.target, j.sidecar,
                      spec_path=root / j.group.spec if j.group.spec else None,
                      spec_locked_sha256=j.group.spec_sha256, log=j.log, packs_dir=packs_dir,
                      records_dir=records_dir, html_dir=html_dir, page=j.page, pack_name=pack)
        if packs_dir is not None:
            row.pack = pack
            if store is not None:
                shutil.copytree(Path(packs_dir) / pack, store / pack, dirs_exist_ok=True)
        result.rows.append(row)

    if any(r.kind != "verdict" for r in result.rows):
        result.exit_code = EXIT_UNJUDGED
    elif any(r.failed for r in result.rows):
        result.exit_code = EXIT_FAIL
    return result


#: GATE-22's counts, each run in exactly one: a verdict by its word, except an `insufficient` on a
#: tier 2 pair (read, not measured: D3) because the pair is not measured (`UNMEASURED`), counted
#: apart; a run with no verdict is `unjudged`. A tier 2 run insufficient for any other reason (a
#: log cut short, no residuals, a void specification) has nothing to judge, and is `insufficient`
#: (GATE-22 as amended 3 Dec 2026, T-REL-REVIEW).
COUNTS = ("accept", "reject", "insufficient", "insufficient_tier2", "unjudged")
#: The reason of an `insufficient` withheld only because its pair is not measured (VER-5.10).
UNMEASURED = "insufficient.unsupported_version"


def count_of(row: Row) -> str:
    """The one count of `COUNTS` that `row` is in."""
    if row.kind != "verdict":
        return "unjudged"
    if row.verdict == "insufficient" and row.tier == 2 and UNMEASURED in row.reasons:
        return "insufficient_tier2"
    return cast(str, row.verdict)


def document(result: GateResult) -> dict:
    """`courant.gate/1` (GATE-22, §32; its registered schema `gate.1.json`): the counts and one
    entry per run, both from `result.rows` and in their order, so the document and the job summary
    (`render_summary`) say the same of the same rows."""
    counts = dict.fromkeys(COUNTS, 0)
    for r in result.rows:
        counts[count_of(r)] += 1
    return {
        "schema": "courant.gate/1",
        "courant_version": result.version,
        "fail_on": result.fail_on,
        "exit_code": result.exit_code,
        "counts": {**counts, "total": len(result.rows)},
        "runs": [{"run": r.run, "verdict": r.verdict, "rule": r.rule, "basis": r.basis,
                  "tier": r.tier, "zone": r.zone, "reasons": list(r.reasons), "pack": r.pack}
                 for r in result.rows],
    }


def output_lines(doc: dict, document: str | None = None) -> str:
    """The counts of a `courant.gate/1` document as a workflow step's outputs (GATE-7 as amended):
    one `name=value` line each, in `COUNTS`' order and then `total`, the name its key with `_`
    written `-` (`insufficient-tier2`: `count_of`, D3), then `document=PATH` when
    the document was written to PATH (`--document`). `courant gate --github-output` appends them
    to `$GITHUB_OUTPUT`, so the Action's YAML reads no document; a `courant` without these
    options leaves every one of them unset rather than wrong."""
    lines = [f"{key.replace('_', '-')}={doc['counts'][key]}\n" for key in (*COUNTS, "total")]
    return "".join(lines) + (f"document={document}\n" if document else "")


def _cut(text: str | None, limit: int = 180) -> str:
    """At most the evidence's first `limit` characters of a job-summary table cell (GATE-15
    R11): a longer string cut to its first `limit - 1` and `…`. The cut comes before any escape
    so that no escape is cut in half: cutting `\\\\` to `\\` or `&amp;` to `&am` would undo the
    escape or show a different string."""
    text = text or ""
    return text[: limit - 1] + "…" if len(text) > limit else text


#: GATE-25: a reason's sentence or an error outside a table cell (the summary's list of every
#: reason, an annotation) is shown whole up to this many characters, then `_cut`: a bound so that
#: no string a run supplies can fill GitHub's 1 MiB job summary; the pack and the report hold it
#: whole.
SENTENCE_LIMIT = 1000


def _cell(text: str | None) -> str:
    """A table cell of the job summary holding a reason or an error: `_cut`, then R9's one
    Markdown escape, `render._md_name`."""
    return _md_name(_cut(text))


#: What `_relative` writes for the repository root where a sentence ends on it: `.` before the
#: sentence's full stop would read `..`, the parent directory.
ROOT_WORDS = "the repository root"


def _relative(text: str | None, root: str | None) -> str | None:
    """`text` with the repository root's absolute path written relative to it (GATE-25): a path
    under it as the path from it, the root itself as `.`, or, where a sentence ends on it,
    `ROOT_WORDS` (never `..`). A path that only shares the root's prefix (`<root>-other`,
    `<root>2`, `<root>.bak`, `<root>./x`, `<root>..`) is left as it is, and so is a longer path that holds the root's
    (`/opt<root>/x`): the root counts only where no path character comes before it. The runner's
    path is not the reader's."""
    if not text or not root or not root.rstrip("/"):
        return text

    def written(m: re.Match[str]) -> str:
        if m.group("under") is not None:
            return ""
        return ROOT_WORDS if m.group("stop") is not None else "."

    return re.sub(r"(?<![\w./-])" + re.escape(root)
                  + r"(?:(?P<under>/)|(?P<stop>(?=\.(?![\w./-])))|(?![\w.-]))", written, text)


#: GATE-25's legend for the tier and zone columns (D3's tiers; APL-7's zones).
TIER_ZONE_LEGEND = ("Tier: 1 a measured OpenFOAM version, 2 read and not measured, 3 not "
                    "supported, – not read. Zone: 1 a measured kind of case, 2 read whole and its "
                    "kind not measured, 3 not read whole, – not assessed.")


def _stated(value: int | None) -> str:
    return "–" if value is None else str(value)


def render_summary(result: GateResult) -> str:
    """The job summary (Markdown): one row per run, the verdict, its basis and its first
    reason; then why the check failed, and where the packs are.

    Under `verdict.tier` (`result.checks`; the default from 1.0.0, GATE-17), GATE-25's form: each
    row also gives the run's tier and zone and every reason's code, a legend follows, then every
    reason's sentence by run, and every reason, error and why has the repository's path written
    relative to it (`_relative`). Under `--checks 0.8.0` the summary keeps 0.8.0's bytes.
    Every string a run or the repository supplies is inert (GATE-15 R11)."""
    from courant.verify.checks import VERDICT_TIER, enabled

    tiered = enabled(VERDICT_TIER, result.checks)

    def rel(text: str | None) -> str | None:
        return _relative(text, result.root) if tiered else text

    rows = result.rows
    judged = [r for r in rows if r.kind == "verdict"]
    accepted = sum(1 for r in judged if r.verdict == "accept")
    mode = f"`checks: {result.checks}` · " if tiered else ""
    out = [f"## Courant gate: {accepted} of {len(rows)} runs accepted", "",
           f"`fail-on: {result.fail_on}` · {mode}Courant {result.version} · {len(rows)} runs", "",
           *(["| Run | Verdict | Tier | Zone | Basis | Reasons |", "|---|---|---|---|---|---|"]
             if tiered else ["| Run | Verdict | Basis | First reason |", "|---|---|---|---|"])]
    for r in rows:
        if r.kind != "verdict":
            unstated = " – | – |" if tiered else ""
            out.append(f"| {_md_code(_cut(r.run), cell=True)} | **{r.kind.replace('-', ' ')}** |{unstated} – | {_cell(rel(r.error))} |")
            continue
        verdict = f"{r.verdict} ({_md_name(r.rule)})" + (f", grade {r.grade}" if r.grade else "")
        if r.verdict == "insufficient" and not r.failed:
            verdict += " – passes: fail-on is reject"
        shown = "**" + verdict + "**" if r.failed else verdict
        if tiered:
            codes = ", ".join(_md_code(_cut(c), cell=True) for c in r.reasons) or "none"
            out.append(f"| {_md_code(_cut(r.run), cell=True)} | {shown} | {_stated(r.tier)} "
                       f"| {_stated(r.zone)} | {r.basis} | {codes} |")
            continue
        first = f"{_md_code(r.reason_code, cell=True)}: {_cell(r.reason)}" if r.reason_code else "none"
        out.append(f"| {_md_code(_cut(r.run), cell=True)} | {shown} "
                   f"| {r.basis} | {first} |")
    if tiered:
        out += ["", TIER_ZONE_LEGEND]
        explained = [r for r in judged if r.reasons]
        if explained:                           # GATE-25: every reason, by run
            out += ["", "**Every reason:**", ""]
            for r in explained:
                out.append(f"- {_md_code(r.run)}, {_md_name(r.verdict)}:")
                out += [f"  - {_md_code(code)}: {_md_name(_cut(rel(message), SENTENCE_LIMIT))}"
                        for code, message in zip_longest(r.reasons, r.messages, fillvalue="")]
    stated = [r for r in rows if r.kind == "verdict" and r.rests_on]
    if stated:                                  # TRD APL-5: only a verdict with its coverage
        out += ["", "**What each verdict rests on:**", ""]
        out += [f"- {_md_code(_cut(r.run))}: {_md_name(r.rests_on)}" for r in stated]
    failing = [r for r in rows if r.failed]
    out.append("")
    if result.exit_code == EXIT_PASS:
        out.append(f"**The check passes:** {accepted} of {len(rows)} runs accepted"
                   + (f", {len(rows) - accepted} let through by `fail-on: reject`."
                      if accepted < len(rows) else "."))
    else:
        out.append(f"**The check fails:** {len(failing)} of {len(rows)} runs "
                   + ("could not be judged or fail it." if result.exit_code == EXIT_UNJUDGED
                      else "fail it."))
        for r in failing:
            cite = f", first reason {_md_code(r.reason_code)}" if r.reason_code else ""
            out.append(f"- {_md_code(r.run)}: {_md_name(rel(r.why or r.error or ''))}{cite}")
    if result.reports_missing:                  # GATE-25: a report not drawn is said, not hidden
        missing = result.reports_missing
        out += ["", f"> **Note:** the HTML report of {len(missing)} of {len(judged)} judged runs "
                    "could not be drawn: " + ", ".join(_md_code(_cut(r)) for r in missing)
                + ". Their verdicts stand; no report is written for them (the step's log says "
                  "why)."]
    if result.packs_dir:
        out.append("")
        if result.pack_store:
            out.append(f"Evidence packs are kept in {_md_code(result.pack_store + '/')} and attached to the "
                       "workflow run.")
        else:
            out.append("> **Warning:** the evidence packs exist only as workflow artefacts, which "
                       "expire. Set `pack-store` to a path in the repository to keep them.")
    return "\n".join(out) + "\n"


def _command_data(text: str) -> str:
    """A GitHub workflow command's message: on one line, its line breaks and control characters
    shown as `\\n`, `\\r` and `\\xNN` (`render._one_line`, `render._shown`), so no string can end
    the command or start another; and `%` written `%25`, as GitHub's toolkit escapes command data
    (it has no CR or LF left to escape)."""
    return _one_line(_shown(text)).replace("%", "%25")


def _command_property(text: str) -> str:
    """A workflow command's property value: `_command_data`, and `:` and `,` escaped too."""
    return _command_data(text).replace(":", "%3A").replace(",", "%2C")


def annotation_lines(result: GateResult) -> str:
    """GATE-25's annotations, as GitHub workflow commands, one line each: `::error` for each
    rejected run, `::warning` for each other run that fails the check (an insufficient under
    `not-accept`, a run not judged); nothing for a run that passes. Titled with the run; the
    message is the verdict, its rule, the tier and zone where the verdict states them, and every
    reason (each cut as a summary cell is), or why there is no verdict, with the repository's
    path written relative to it. `courant gate --annotate` prints them."""
    def rel(text: str | None) -> str:
        return _relative(text, result.root) or ""

    out = []
    for r in result.rows:
        if r.verdict == "reject":
            level = "error"
        elif r.failed:
            level = "warning"
        else:
            continue
        if r.kind == "verdict":
            stated = "".join(f", {name} {value}" for name, value in (("tier", r.tier),
                                                                     ("zone", r.zone))
                             if value is not None)
            reasons = "; ".join(f"{code}: {_cut(rel(message), SENTENCE_LIMIT)}"
                                for code, message in zip_longest(r.reasons, r.messages,
                                                                 fillvalue=""))
            text = f"{r.verdict} ({r.rule}){stated}" + (f". {reasons}" if reasons else "")
        else:
            text = f"{r.kind.replace('-', ' ')}: {_cut(rel(r.error), SENTENCE_LIMIT)}"
        out.append(f"::{level} title={_command_property('Courant: ' + r.run)}::"
                   f"{_command_data(text)}\n")
    return "".join(out)
