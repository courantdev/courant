"""`courant gate`: the check a CI job runs (TRD GATE-7, GATE-8).

Verifies the runs a repository names, writes a Markdown job summary and an evidence pack per
run, and exits 0 when the check passes. It is what the `courant-gate` GitHub Action calls: every
Action input arrives here as an environment variable (`COURANT_GATE_*`), so the Action has no
logic of its own and the same check runs on a laptop.

Exit codes:
- 0 the check passes
- 1 a run was judged and fails the check
- 4 something could not be judged: a configuration error, a pattern that matches no run, a run
     with no output, an unreadable input

Settings come from `courant.toml` in --root (or --config), then these flags, which add one
more [[run]] group and override the top-level keys. An unknown key in `courant.toml` is an
error. Read-only apart from --packs-dir (--pack), --record, --html, --pack-store, --summary,
--document and --github-output (and the usage spool, when usage is on). The command itself
opens no network connection; usage counts may be recorded and sent after it (docs/NETWORK.md).

`--checks`, `--log`, `--timeout`, `--json`, `--html`, `--pack` and `--record` mean what they mean
on `courant verify`, for each judged run (GATE-21): a run's pack, record and report are the bytes
`courant verify RUN` writes with the same flag, and `--json` prints the gate's own document,
`courant.gate/1` (GATE-22): `courant.gate.run.document` of the result, the counts (tier 2
insufficients counted apart) and each run's verdict, tier and zone, and nothing else on stdout.
`--document FILE` writes that document to FILE and leaves stdout the Markdown; `--github-output`
appends the same counts, and FILE's path, as a workflow step's outputs (`run.output_lines`).
`--annotate` prints a GitHub annotation for each run that fails the check after the summary
(`run.annotation_lines`, GATE-25; on stderr under `--json`).
"""

from __future__ import annotations

import sys
from pathlib import Path

import typer

from courant.cli import exits
from courant.verify import limit


def _split(values: list[str] | None) -> list[str]:
    """A list option from the Action arrives as one newline- or comma-separated string."""
    out: list[str] = []
    for v in values or []:
        out += [p.strip() for chunk in v.splitlines() for p in chunk.split(",") if p.strip()]
    return out


def gate(
    root: str = typer.Option(".", "--root", envvar="COURANT_GATE_ROOT", help="The repository root; globs and paths are relative to it."),
    config: str = typer.Option(None, "--config", envvar="COURANT_GATE_CONFIG", help="The settings file (default: courant.toml in --root, if it exists)."),
    paths: list[str] = typer.Option(None, "--paths", envvar="COURANT_GATE_PATHS", help="Case globs: case directories and solver logs. Newline- or comma-separated from the Action."),
    outputs: list[str] = typer.Option(None, "--outputs", envvar="COURANT_GATE_OUTPUTS", help="Where each run's log and results are: a directory with one entry per run name."),
    spec: str = typer.Option(None, "--spec", envvar="COURANT_GATE_SPEC", help="The task specification (courant.spec/1) the runs were asked to meet."),
    spec_sha256: str = typer.Option(None, "--spec-sha256", envvar="COURANT_GATE_SPEC_SHA256", help="The hash the specification was locked at. Required with --spec."),
    log: str = typer.Option(None, "--log", envvar="COURANT_GATE_LOG", help="The solver log of the one case directory --paths names, relative to --root, whatever it is called (courant.toml: log). With --packs-dir or --record it must lie inside the case: the pack and the record name it and re-check with it."),
    fail_on: str = typer.Option(None, "--fail-on", envvar="COURANT_GATE_FAIL_ON", help="not-accept (default): anything but accept fails. reject: an insufficient run passes."),
    pack_store: str = typer.Option(None, "--pack-store", envvar="COURANT_GATE_PACK_STORE", help="Also keep each run's evidence pack at this path in the repository."),
    courant_version: str = typer.Option(None, "--courant-version", envvar="COURANT_GATE_COURANT_VERSION", help="Refuse to run under another Courant version ('latest' pins nothing)."),
    packs_dir: str = typer.Option(None, "--packs-dir", "--pack", envvar="COURANT_GATE_PACKS_DIR", help="Write each run's evidence pack here, one directory per run (the Action uploads it as an artefact). --pack is the same option, as on courant verify."),
    record: str = typer.Option(None, "--record", envvar="COURANT_GATE_RECORD", help="Write each judged run's verified record (courant.record/1) into this directory, as <run>.json."),
    html: str = typer.Option(None, "--html", envvar="COURANT_GATE_HTML", help="Write each judged run's self-contained HTML report into this directory, as <run>.html."),
    as_json: bool = typer.Option(False, "--json", envvar="COURANT_GATE_JSON", help="Print courant.gate/1 instead of the Markdown summary: the counts (insufficients on a tier 2 pair only because it is not measured counted apart) and each run's verdict, tier and zone. --summary still gets the Markdown."),
    checks: str = typer.Option("default", "--checks", envvar="COURANT_GATE_CHECKS", help="'next' also runs the checks that ship behind this flag for one minor release before they are on by default (GATE-13); every run is found and judged so, and its verdict records it. '0.8.0' gives 0.8.0's default verdicts (GATE-17) and refuses packs and --record."),
    summary: str = typer.Option(None, "--summary", envvar="COURANT_GATE_SUMMARY", help="Append the Markdown summary to this file ($GITHUB_STEP_SUMMARY in a workflow)."),
    document_file: str = typer.Option(None, "--document", envvar="COURANT_GATE_DOCUMENT", help="Also write courant.gate/1, the bytes --json prints, to this file; stdout is unchanged."),
    github_output: str = typer.Option(None, "--github-output", envvar="COURANT_GATE_GITHUB_OUTPUT", help="Append the counts of courant.gate/1 to this file as name=value lines ($GITHUB_OUTPUT in a workflow): accept, reject, insufficient, insufficient-tier2 (insufficient only because the version is not measured), unjudged, total, and document=FILE with --document."),
    annotate: bool = typer.Option(False, "--annotate", envvar="COURANT_GATE_ANNOTATE", help="Also print a GitHub annotation for each run that fails the check (an error for a reject, a warning otherwise), after the summary; on stderr under --json."),
    jobs: int = typer.Option(1, "--jobs", min=1, help="Verify this many runs at once."),
    timeout: float = typer.Option(limit.DEFAULT_TIMEOUT, "--timeout", min=0, envvar="COURANT_GATE_TIMEOUT", help=limit.help_text() + " Per run."),
    cache_on: bool = typer.Option(False, "--cache", help="Use the verdict cache ($COURANT_CACHE_DIR). Off by default: a CI runner is a shared, throw-away machine."),
    debug: bool = typer.Option(False, "--debug", help="Print the traceback of an unexpected error."),
) -> None:
    """The CI check: verify the named runs, write the summary and the packs, pass or fail."""
    from courant.cli.commands.verify import checks_problem
    from courant.gate.config import ConfigError, GateConfig, load_config, make_group, merged
    from courant.gate.run import document, render_summary, run_gate
    from courant.verify.cache import VerdictCache

    problem = checks_problem(checks, writes=bool(packs_dir or record))
    if problem:
        print(f"courant gate: {problem}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    root_path = Path(root)
    try:
        cfg_path = Path(config) if config else root_path / "courant.toml"
        if config and not cfg_path.is_file():
            raise ConfigError(f"no such settings file: {config}")
        base = load_config(cfg_path) if cfg_path.is_file() else GateConfig()
        group = None
        if _split(paths):
            group = make_group(_split(paths), _split(outputs), spec or None, spec_sha256 or None,
                               where="the Action's inputs", log=log or None)
        elif outputs or spec or spec_sha256 or log:
            raise ConfigError("`outputs`, `spec`, `spec-sha256` and `log` apply to `paths`, which "
                              "is empty")
        cfg = merged(base, group=group, fail_on=fail_on or None, pack_store=pack_store or None,
                     courant_version=courant_version or None)
        result = run_gate(root_path, cfg, packs_dir=packs_dir or None, jobs=jobs,
                          cache=VerdictCache() if cache_on else None, timeout=timeout,
                          checks=checks, records_dir=record or None, html_dir=html or None)
    except ConfigError as exc:
        print(f"courant gate: {exc}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from exc
    except Exception as exc:                            # GATE-10: no traceback
        if debug:
            raise
        from courant import __version__

        print(f"courant gate: internal error (courant {__version__}): "
              f"{type(exc).__name__}: {exc}. Rerun with --debug for the traceback.", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from exc
    text = render_summary(result)
    if as_json or document_file:                        # GATE-21, GATE-22: courant.gate/1
        from courant.verify.schema import canonical_json

        doc_text = canonical_json(document(result))
    if as_json:
        sys.stdout.write(doc_text)
    else:
        sys.stdout.write(text)
    if annotate:                                        # GATE-25: a reject annotated
        from courant.gate.run import annotation_lines

        (sys.stderr if as_json else sys.stdout).write(annotation_lines(result))
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)
    if document_file:                                   # GATE-7 (amended): the Action's document
        Path(document_file).parent.mkdir(parents=True, exist_ok=True)
        Path(document_file).write_text(doc_text, encoding="utf-8")
    if github_output:                                   # GATE-7 (amended): the Action's counts
        from courant.gate.run import output_lines

        with open(github_output, "a", encoding="utf-8") as fh:
            fh.write(output_lines(document(result), document=document_file or None))
    if result.exit_code == exits.GATE_UNJUDGED:         # VER-10: one reason line on stderr
        print(exits.unjudged_line("gate", sum(1 for r in result.rows if r.kind != "verdict"),
                                  len(result.rows)), file=sys.stderr)
    raise typer.Exit(result.exit_code)
