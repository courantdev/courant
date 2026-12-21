"""`courant verify`: a verdict on a completed run, with its evidence (TRD VER-10).

It writes `courant.verdict/2` (accept, reject or insufficient, with its basis; TRD GATE-1..3),
and `courant.verdict/1` behind `--schema 1`, kept through 1.x (ARC-16, ARC-23).

Exit codes:
- 0 accept (TRUSTWORTHY in version 1)
- 2 reject (NOT_TRUSTWORTHY)
- 3 insufficient (NOT_ASSESSABLE)
- 4 the inputs could not be read
- 4 also: --check-pack was given a pack another courant version made (refused by version)
- 4 also: reading the run passed the time limit (--timeout, GATE-10): no verdict is written,
  one line names the limit and the file being read
- 4 also: --sign-key without --pack, or a signing key that cannot be used (inside a repository,
  not an Ed25519 key, or no `cryptography` package in this install): nothing is judged or
  written
- 5 --check-pack or --check-record found a difference
- 64 a usage error, no PATH (and no --batch, --about, --check-pack or --check-record) included

stdout carries the report. stderr carries diagnostics. Read-only: nothing in
the case is written, no solver is run, no socket is opened. The run is read in a child process
ended at the time limit (`courant.verify.limit`).

`--checks`, `--log`, `--timeout`, `--json`, `--html`, `--pack` and `--record` work alike on one
run, on `--batch` and on `courant gate` (GATE-21): on a set of runs each judged run gets what one
run gets, `--html`, `--pack` and `--record` naming a directory that holds one report, pack and
record per run (`courant.gate.run.write_outputs`), and `--json` printing each run's verdict, one
document per line. A pack and a record carry the checks mode and the named log they were judged
with, and `--check-pack` and `--check-record` re-derive in them.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

import typer

from courant.cli import exits
from courant.cli.guard import guarded
from courant.verify import ingest, limit

if TYPE_CHECKING:
    from courant.verify.verdict2 import AnyVerdict

#: `--log-read-limit`'s help (GATE-10 as amended 19 Dec 2026), its numbers from `ingest`'s.
LOG_READ_LIMIT_HELP = (
    "Read up to SIZE characters of the solver log (such as 4GiB; KiB, MiB, GiB, TiB are powers "
    f"of 1,024) where the default reads {ingest.size_words(ingest.LOG_READ_LIMIT)} and judges a "
    "longer log on its head. It can only raise the limit. "
    + ingest.read_cost("It", "--timeout") + ". The verdict states the limit it was read with, "
    "so it is never taken for the default's. One run: not with --batch, --check-pack, "
    "--check-record or --about.")

#: Either major's answer to its exit code (GATE-1: the same three codes), VER-10's table (a).
EXIT = exits.BY_VERDICT


def certification_summary() -> str:
    """The rates published for this version, read only from the packaged results (GATE-12,
    CERT-3, PKG-5). One implementation: `courant.verify.about`."""
    from courant.verify import about

    return about.render_text()


def checks_problem(checks: str, *, writes: bool = False) -> str | None:
    """Why `--checks` cannot be used, or None: the one check of the mode on `verify`, `gate` and
    `precheck` (GATE-21), against `courant.verify.checks.MODES`. With `writes` (a pack or a
    record asked for), a mode they would not re-derive in (`pack.rederives`) is refused too."""
    from courant.verify.checks import MODES
    from courant.verify.pack import REDERIVED, rederives

    if checks not in MODES:
        return f"--checks must be one of {', '.join(MODES)}, not {checks}"
    if writes and not rederives(checks):
        return (f"--checks {checks} writes no pack or record: its verdict does not name its mode, "
                "so neither would re-derive; give --checks "
                f"{' or '.join(REDERIVED)} to write one")
    return None


def _read(path: str, case_json: str | None, checks: str, spec: str | None,
          spec_sha256: str | None, schema: int, html: bool, log: str | None = None,
          html_path: str | None = None,
          log_read_limit: int | None = None) -> tuple[str, str | None]:
    """What `courant verify` reads of one run, in the child `limit.run_limited` ends at the time
    limit (GATE-10): the verdict as canonical JSON (`courant.verdict/2`) and, when asked, the
    HTML report, which reads the run again for its charts. Raises `InputError`. A run of a set
    is read alike, its own report excluded the same way (`batch.read_run`, GATE-21)."""
    from courant.cli.tail import own_outputs
    from courant.verify import from_path, verify_inputs, with_spec
    from courant.verify.verdict2 import in_schema

    with own_outputs(html_path):    # VER-24: an earlier run's report is not read for a banner
        inputs = from_path(path, case_json, checks=checks, log=log,  # what is read depends on it
                           log_read_limit=log_read_limit)
        if spec:
            inputs = with_spec(inputs, spec, spec_sha256)
        v2 = verify_inputs(inputs)
    page = None
    if html:
        from courant.verify.html import render_html

        page = render_html(in_schema(v2, schema), inputs)
    return v2.to_json(), page


def _refuse_foreign_packs(packs_dir: str, names) -> None:
    """A signed batch's rule (TRD REC-4, review finding p-2): each run's pack directory
    (`packs_dir/<name>`, as `write_outputs` names it) is held to `packsig.refuse_foreign` before
    any pack is written, so a foreign entry in one ends the command in one line, exit 4, and no
    pack directory changes."""
    from courant.signing import SignatureError
    from courant.verify.packsig import refuse_foreign

    try:
        for name in sorted(set(names)):
            refuse_foreign(Path(packs_dir) / name)
    except SignatureError as exc:
        print(f"courant verify: {exc}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from exc


@guarded("verify")
def verify(
    path: str = typer.Argument(None, help="A case directory, or a solver log (.log or .log.gz)."),
    log: str = typer.Option(None, "--log", help="The case's solver log, whatever it is called and wherever it is (a scheduler's slurm-*.out, logs/run.txt); PATH (or --batch DIR) is then the one case directory. With --pack or --record it must lie inside the case, which they carry it with."),
    case_json: str = typer.Option(None, "--case-json", help="Captured configuration sidecar (*.case.json)."),
    as_json: bool = typer.Option(False, "--json", help="Print the canonical verdict JSON. With --batch, each judged run's verdict, one per line (the table goes to stderr)."),
    report: str = typer.Option(None, "--report", help="'md' prints a Markdown report; 'html' prints a self-contained HTML report."),
    html: str = typer.Option(None, "--html", help="Write the self-contained HTML report to this file. With --batch, a directory: one <run>.html per judged run."),
    junit: str = typer.Option(None, "--junit", help="With --batch: write JUnit XML here, one test per run."),
    about: bool = typer.Option(False, "--about", help="Print this version's published error rates (false accepts, false alarms, abstentions, each with its denominator and confidence interval); with --json or --report md, as data or Markdown."),
    pack: str = typer.Option(None, "--pack", help="Write an evidence pack (verdict.json, report.md, inputs.manifest) here. With --batch, one pack directory per judged run in it."),
    sign_key: str = typer.Option(None, "--sign-key", help="With --pack: sign each pack (pack.sig, Ed25519) with the key in this file, held outside any repository (default: the file COURANT_PACK_SIGNING_KEY names; neither, unsigned). `courant pack check` verifies it on this machine."),
    check_pack: str = typer.Option(None, "--check-pack", help="Re-verify a pack from its inputs under --root; exit 5 if anything differs; exit 4 if another courant version made the pack. With --spec-sha256, the pack's specification must be the one locked at that hash."),
    record: str = typer.Option(None, "--record", help="Write a verified record (courant.record/1: the specification, the verdict, provenance and the full manifest) here. With --batch, a directory: one <run>.json per judged run."),
    check_record: str = typer.Option(None, "--check-record", help="Re-derive a record from its inputs; exit 5 if anything differs."),
    producer: str = typer.Option(None, "--producer", help="With --record: who or what produced the run (an agent and its version)."),
    requester: str = typer.Option(None, "--requester", help="With --record: who asked for the run."),
    root: str = typer.Option(None, "--root", help="Where a pack's or a record's inputs live (for --check-pack and --check-record; default: cwd)."),
    batch: str = typer.Option(None, "--batch", help="Verify every run under this directory."),
    spec: str = typer.Option(None, "--spec", help="The task specification (courant.spec/1) the run was asked to satisfy; every value it names is checked against the case."),
    spec_sha256: str = typer.Option(None, "--spec-sha256", help="The hash the specification was locked at before the run (courant spec hash). A specification that no longer matches it makes the verdict insufficient."),
    jobs: int = typer.Option(1, "--jobs", min=1, help="With --batch: verify this many runs at once (default 1). The results are identical to a serial run."),
    no_cache: bool = typer.Option(False, "--no-cache", help="With --batch: do not read or write the verdict cache ($COURANT_CACHE_DIR, else $XDG_CACHE_HOME/courant/verdicts if that variable is an absolute path (a relative one is ignored), else ~/.cache/courant/verdicts)."),
    cache_on: bool = typer.Option(False, "--cache", help="With --batch: use the verdict cache even where CI is set (it is off there by default)."),
    checks: str = typer.Option("default", "--checks", help="'next' also runs the checks that ship behind this flag for one minor release before they are on by default (GATE-13); the verdict records it, and a pack or record re-derives in it. '0.8.0' gives 0.8.0's default verdict (GATE-17) and refuses --pack and --record. With --batch, every run is found and judged so."),
    timeout: float = typer.Option(limit.DEFAULT_TIMEOUT, "--timeout", min=0, help=limit.help_text() + " With --batch, per run."),
    log_read_limit: str = typer.Option(None, "--log-read-limit", metavar="SIZE", help=LOG_READ_LIMIT_HELP),
    schema: int = typer.Option(2, "--schema", help="The verdict schema to write: 2 (courant.verdict/2, the default) or 1 (courant.verdict/1, the previous major, kept through 1.x)."),
    debug: bool = typer.Option(False, "--debug", help="Print the traceback of an internal error instead of one line."),
) -> None:
    """Verify a completed simulation: accept, reject or insufficient, with its basis."""
    from courant.verify import InputError, render_json, render_markdown, render_text
    from courant.verify.verdict2 import SCHEMAS, in_schema

    if schema not in SCHEMAS:
        print(f"courant verify: --schema must be 1 or 2, not {schema}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)

    from courant.verify.checks import CLI_OPTIONS_STRICT, enabled
    from courant.verify.ingest import lock_of
    from courant.verify.ingest import log_read_limit as ingest_limit

    problem = checks_problem(checks, writes=bool(pack or record))  # GATE-21: every surface
    if problem:
        print(f"courant verify: {problem}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    # VPA-CLI-5: an option that does nothing here. Refused under `cli.options_strict`; under the
    # default one warning on stderr, and the verdict and its exit code stand (GATE-13).
    unused = []
    if report is not None and report not in ("md", "html"):
        unused.append(f"--report must be md or html, not {report!r}")
    if junit and not batch:
        unused.append("--junit needs --batch (it writes one test per run)")
    for line in unused:
        if enabled(CLI_OPTIONS_STRICT, checks):
            print(f"courant verify: {line}", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE)
        print(f"courant verify: warning: {line}; ignored", file=sys.stderr)
    try:
        lock_of(spec_sha256, checks)                    # VPA-ORDER-1, SEC070-18: `spec.lock_strict`
        read_limit = ingest_limit(log_read_limit)      # GATE-10 as amended 19 Dec 2026
    except InputError as exc:
        print(f"courant verify: {exc}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from exc
    if read_limit is not None and batch:
        # The verdict cache and `courant gate` read with the constant only: one run at a time.
        print("courant verify: --log-read-limit reads one run; give a case directory or a log, "
              "not --batch", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    if read_limit is not None and (about or check_pack or check_record):
        # A pack and a record re-derive with the limit their verdict states (`log_read_limit_of`),
        # and --about reads no run: the flag would be ignored, so it is refused (T-LOG-LIMIT).
        other = "--about" if about else "--check-pack" if check_pack else "--check-record"
        print(f"courant verify: --log-read-limit reads one run; {other} "
              + ("reads none" if about else "re-reads with the limit its verdict states"),
              file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)

    if about:
        from courant.verify import about as _about

        if as_json:
            from courant.verify.schema import canonical_json

            sys.stdout.write(canonical_json(_about.error_rates()))
        elif report == "md":
            sys.stdout.write(_about.render_markdown())
        else:
            sys.stdout.write(certification_summary())
        raise typer.Exit(0)
    if check_pack:
        from courant.verify.pack import OtherVersion
        from courant.verify.pack import check_pack as _check

        try:
            ok, message = _check(check_pack, root or ".", spec_sha256=spec_sha256)
        except OtherVersion as exc:                     # OPS-10: refused by version, not changed
            print("REFUSED  " + str(exc), file=sys.stderr)     # every exit 4: one line, stderr
            raise typer.Exit(exits.UNREADABLE) from None
        print(("OK       " if ok else "MISMATCH ") + message)
        raise typer.Exit(exits.OK if ok else exits.MISMATCH)
    if check_record:
        from courant.record import check_record as _check_record

        ok, message = _check_record(check_record, root or ".")
        print(("OK       " if ok else "MISMATCH ") + message)
        raise typer.Exit(exits.OK if ok else exits.MISMATCH)
    if (producer or requester) and not record:
        print("courant verify: --producer and --requester need --record", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    if sign_key and not pack:
        print("courant verify: --sign-key needs --pack (it signs the pack)", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    key = None                          # REC-4: read once, before anything is judged or written
    if pack:
        from courant.signing import SignatureError
        from courant.verify.packsig import load_key

        try:
            key = load_key(sign_key)
            if key is not None and not batch:       # REC-4: a signed pack covers its directory
                from courant.verify.packsig import refuse_foreign

                refuse_foreign(pack)
        except SignatureError as exc:
            print(f"courant verify: {exc}", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE) from exc
    from courant.case.reads import is_dir
    from courant.verify.pack import log_in_case

    log_rel = None                      # VER-24, GATE-21: the named log a pack or record carries
    if log and (pack or record) and (batch or (path and is_dir(path))):
        try:
            log_rel = log_in_case(batch or path, log)
        except ValueError as exc:
            print(f"courant verify: {exc}", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE) from exc
    if batch:
        from courant.gate.run import output_names, write_outputs
        from courant.verify.batch import one_case, summarise, verify_batch
        from courant.verify.cache import VerdictCache

        # SEC070-12: a root that is not a directory, or a path beside it, is not a batch of runs.
        if path:
            print("courant verify: give a case or log, or --batch DIR, not both", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE)
        if not Path(batch).is_dir():
            print(f"courant verify: --batch {batch} is not a directory", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE)

        if cache_on and no_cache:
            print("courant verify: --cache and --no-cache contradict each other", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE)
        import os

        # The batch cache's default only; which CI system a run is in is courant.usage.environment.ci.
        no_cache = no_cache or (not cache_on and bool(os.environ.get("CI")))
        if spec_sha256 and not spec:
            print("courant verify: --spec-sha256 needs --spec", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE)
        settings = Path(batch) / "courant.toml"
        if settings.is_file():
            # GATE-8: a repository's courant.toml names the runs, their outputs and their
            # specifications; an unknown key in it is an error, never a silent default.
            from courant.gate.config import ConfigError, load_config
            from courant.gate.run import judge_groups

            if spec or spec_sha256:
                print("courant verify: --spec and --spec-sha256 do not combine with the "
                      "courant.toml in this directory", file=sys.stderr)
                raise typer.Exit(exits.UNREADABLE)
            if log:
                print("courant verify: --log does not combine with the courant.toml in this "
                      "directory; name the log there (log)", file=sys.stderr)
                raise typer.Exit(exits.UNREADABLE)
            root_path = Path(batch).resolve()
            try:
                judged, problems, hits = judge_groups(
                    root_path, load_config(settings), jobs=jobs,
                    cache=None if no_cache else VerdictCache(), timeout=timeout, checks=checks,
                    page_schema=schema if html else None, carry_log=bool(pack or record),
                    html_dir=html)
            except ConfigError as exc:
                print(f"courant verify: {exc}", file=sys.stderr)
                raise typer.Exit(exits.UNREADABLE) from exc
            unjudged = [(Path(batch) / p.run, None, p.error) for p in problems]
            results = [(j.target, None if j.verdict is None else in_schema(j.verdict, schema),
                        j.error) for j in judged] + unjudged
            # what each judged run's outputs are written from, by its name (GATE-21)
            made = [(j.name, j.target, j.sidecar, j.verdict, j.page,
                     root_path / j.group.spec if j.group.spec else None, j.group.spec_sha256,
                     j.log) for j in judged]
            if not no_cache:
                print(f"cache: {hits} of {len(judged)} runs served from the cache", file=sys.stderr)
        else:
            given = None
            if log:                                     # VER-24: DIR is the one case
                try:
                    given = one_case(batch, log)
                except InputError as exc:
                    print(f"courant verify: {exc}", file=sys.stderr)
                    raise typer.Exit(exits.UNREADABLE) from exc
            names: dict[Path, str] = {}
            if pack or record or html:
                # GATE-21: each run's outputs by a name unique in the set (`output_names`), known
                # before any run is read, as its report is excluded from its reading by it
                from courant.verify.batch import discover, runs_under
                from courant.verify.checks import LOG_BY_CONTENT

                if given is None:
                    find = runs_under if enabled(LOG_BY_CONTENT, checks) else discover
                    given = find(batch, checks)
                names = output_names(
                    ((t.relative_to(batch) if t.is_relative_to(batch) else t).as_posix(), t)
                    for t, _ in given)
                if key is not None:                     # REC-4: each run's pack, before judging
                    _refuse_foreign_packs(pack, names.values())

            def name_of(target: Path) -> str:
                return names.get(target, "")            # "": no output is written

            done = verify_batch(batch, jobs=jobs, cache=None if no_cache else VerdictCache(),
                                spec=spec, spec_locked_sha256=spec_sha256, timeout=timeout,
                                checks=checks, log=log, runs=given,
                                page_schema=schema if html else None,
                                html_of=None if html is None else
                                lambda t: Path(html, f"{name_of(t)}.html"))
            results = [(t, None if v is None else in_schema(v, schema), e)
                       for t, v, e in done.results]
            pages = done.pages or [None] * len(done.results)
            made = [(name_of(t), t, side, v, page, spec, spec_sha256, log_rel)
                    for (t, v, _e), (_t, side), page in zip(done.results, done.runs, pages,
                                                            strict=True)]
            if not no_cache:
                print(f"cache: {done.hits} of {done.hits + done.misses} runs served from the "
                      "cache", file=sys.stderr)
        base = Path(batch).resolve() if settings.is_file() else Path(batch)
        if key is not None:             # REC-4: every pack directory, before any pack is written
            _refuse_foreign_packs(pack, (m[0] for m in made if m[3] is not None))
        from courant.signing import SignatureError

        try:
            for name, target, sidecar, v2, page, spec_path, locked, carried in made:
                if v2 is None:                          # GATE-10: no verdict, no output
                    continue
                write_outputs(v2, name, target, sidecar,
                              spec_path=spec_path, spec_locked_sha256=locked, log=carried,
                              schema=schema, packs_dir=pack, records_dir=record, html_dir=html,
                              page=page, producer=producer, requester=requester, sign_key=key)
        except SignatureError as exc:                   # REC-4: one line, exit 4, never internal
            print(f"courant verify: {exc}", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE) from exc
        table = sys.stderr if as_json else sys.stdout   # --json: stdout holds the verdicts alone
        for target, v_or_none, err in results:
            v = cast("AnyVerdict", v_or_none)      # read only when err is empty: a verdict is set
            rel = target.relative_to(base) if target.is_relative_to(base) else target
            print(f"{'ERROR' if err else v.verdict:16s} {'' if err else v.rule:8s} "
                  f"{'-' if err or not v.grade else v.grade}  {rel}" + (f"  ({err})" if err else ""),
                  file=table)
            if as_json and not err:
                sys.stdout.write(render_json(v))
        line, code = summarise(results, schema)
        if not results:                                 # SEC070-12: no run is not a pass
            line, code = f"{line} (no run found under {batch}: nothing was judged)", exits.UNREADABLE
        print(line, file=table)
        if code == exits.UNREADABLE:                    # VER-10: one reason line on stderr
            print(exits.unjudged_line("verify", sum(1 for *_, e in results if e), len(results)),
                  file=sys.stderr)
        if junit:
            from courant.verify.junit import render_junit

            Path(junit).write_text(render_junit(results, base))
            print(f"junit written: {junit}", file=sys.stderr)
        raise typer.Exit(code)
    if not path:                                        # VER-10: a missing argument is a usage error
        print("courant verify: give a case directory or a log file (see --help)", file=sys.stderr)
        raise typer.Exit(exits.USAGE)
    from courant.verify.verdict2 import load_verdict

    if spec_sha256 and not spec:
        print("courant verify: --spec-sha256 needs --spec", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    root = path if is_dir(path) else str(Path(path).parent)       # the timeout names files in it
    try:
        read = limit.run_limited(_read, (path, case_json, checks, spec, spec_sha256, schema,
                                         bool(html) or report == "html", log, html, read_limit),
                                 timeout, root=root)
    except InputError as exc:
        print(f"courant verify: {exc}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from exc
    if isinstance(read, limit.TimedOut):                # GATE-10: no verdict, no pack, no record
        print(f"courant verify: {read.sentence()}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    text, page = read
    v2 = load_verdict(text)                             # the record keeps it (VPA-CLI-1)
    verdict = in_schema(v2, schema)                     # what is shown, packed and reported
    if html:
        try:
            Path(html).write_text(cast(str, page))
        except OSError as exc:                          # VPA-CLI-5: one line, not a traceback
            print(f"courant verify: cannot write {html}: {exc} (the verdict was "
                  f"{verdict.verdict}; the command itself wrote nothing else)", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE) from exc
        print(f"report written: {html}", file=sys.stderr)

    if pack:
        from pathlib import Path as _P

        from courant.verify.pack import write_pack

        out = write_pack(verdict, pack, _P(path).name, _P(case_json).name if case_json else None,
                         spec_path=spec, spec_locked_sha256=spec_sha256, log=log_rel,
                         sign_key=key)
        signed = ", pack.sig" if key is not None else ""
        print(f"pack written: {out}/ (verdict.json, report.md, inputs.manifest{signed})",
              file=sys.stderr)
    if record:
        from courant.record import write_record

        out = write_record(v2, record, target_name=Path(path).name,
                           case_json_name=Path(case_json).name if case_json else None,
                           spec_path=spec, spec_locked_sha256=spec_sha256,
                           producer=producer, requester=requester, log=log_rel)
        print(f"record written: {out}", file=sys.stderr)
    if as_json:
        sys.stdout.write(render_json(verdict))
    elif report == "md":
        sys.stdout.write(render_markdown(verdict))
    elif report == "html":
        sys.stdout.write(cast(str, page))
    else:
        sys.stdout.write(render_text(verdict))
    raise typer.Exit(EXIT[verdict.verdict])
