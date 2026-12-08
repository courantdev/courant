"""Courant CLI: verify engineering simulation results, on the machine that ran them.

The product:
  verify       a verdict on a completed run (accept, reject, insufficient)
  gate         the CI check: verify the runs a repository names (the GitHub Action)
  convergence  where the engineering answer stopped changing, and what came after
  preflight    a broken setup, caught before the solver spends anything
  audit        what a folder of runs cost, and how much of it bought nothing
  precheck     every run under a directory, verified here into one archive to send
  report       the Verification Report of a checked archive or evidence pack (HTML and Markdown)
  watch        a read-only advisory while the solver runs
  test         the Courant Test: score a judge, including an AI model
  demo         four real runs, offline, in seconds
  mcp          the same tools for an AI agent, over MCP
  history      the verdicts you recorded with --record, and one page that links their reports

Every command is local and read-only, and none opens a network connection unless that is its
documented purpose and the user asked for it: `update` (github.com), `doctor --models`, and a
model judge or extractor the user names (the model door's provider). Each names what it
contacts before it does (docs/NETWORK.md). There is no account and no Courant service to sign
in to.
"""

from __future__ import annotations

import typer
from rich.console import Console
from typer.core import TyperGroup

from courant.cli import exits
from courant.cli.commands import audit as audit_cmds
from courant.cli.commands import convergence as convergence_cmds
from courant.cli.commands import ctest as ctest_cmds
from courant.cli.commands import doctor as doctor_cmds
from courant.cli.commands import explain as explain_cmds
from courant.cli.commands import gate as gate_cmds
from courant.cli.commands import history as history_cmds
from courant.cli.commands import live as live_cmds
from courant.cli.commands import mcp as mcp_cmds
from courant.cli.commands import precheck as precheck_cmds
from courant.cli.commands import preflight as preflight_cmds
from courant.cli.commands import report as report_cmds
from courant.cli.commands import spec as spec_cmds
from courant.cli.commands import tour as tour_cmds
from courant.cli.commands import update as update_cmds
from courant.cli.commands import verify as verify_cmds


class _UsageIs64(TyperGroup):
    """VER-10 (amended): a usage error (an unknown option or command, a missing argument, a value
    of the wrong type) exits 64 on every command, after click prints its own message. Click's
    usage error carries its code (2, the code of reject) and click exits with it; this sets 64 on
    the error as it leaves parsing or a command, so the message is click's and only the code
    changes. Found through `typer.BadParameter.__mro__`, as `guard._command_endings` does, never
    by importing `click` (typer 0.27 vendors its own)."""

    _usage = next(c for c in typer.BadParameter.__mro__ if c.__name__ == "UsageError")

    def make_context(self, *args, **kwargs):
        try:
            return super().make_context(*args, **kwargs)
        except self._usage as exc:
            exc.exit_code = exits.USAGE
            raise

    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except self._usage as exc:
            exc.exit_code = exits.USAGE
            raise


class _Guarded(typer.Typer):
    """GATE-10: an unexpected exception in any command ends in exit 4 and one line, never a
    traceback; `--debug` (before the command) or COURANT_DEBUG=1 prints it."""

    def __call__(self, *args, **kwargs):
        import sys

        from courant.cli import guard

        try:
            return super().__call__(*args, **kwargs)
        except Exception as exc:
            guard.report(sys.argv[1] if len(sys.argv) > 1 else "command", exc)
            raise SystemExit(exits.INTERNAL) from exc


app = _Guarded(
    cls=_UsageIs64,
    pretty_exceptions_enable=False,
    add_completion=False,
    help=("Courant: verify engineering simulation results. Is this run trustworthy, did its "
          "answer converge, and if not, why. Local: the commands listed here read runs and never "
          "edit them, and contact the network only where their help says so."),
    no_args_is_help=True,
)
console = Console()


def _print_version() -> None:
    """The version line: the one implementation `courant version` and `courant --version` print."""
    import platform
    import sys

    from courant import __version__

    # From the module, not importlib.metadata: the packaged binary has no
    # distribution metadata to read, and reporting "(dev)" to a customer whose
    # agent the server just rejected as too old helps nobody.
    frozen = getattr(sys, "frozen", False)
    console.print(
        f"courant {__version__} "
        f"[dim]({platform.system().lower()}/{platform.machine()}"
        f"{', packaged' if frozen else ''})[/dim]"
    )


def _show_version(value: bool) -> None:
    """GATE-22: `courant --version`, eager: what `courant version` prints, then exit 0."""
    if value:
        _print_version()
        raise typer.Exit(0)


def _show_about(value: bool) -> None:
    """GATE-22: `courant --about`, eager: what `courant verify --about` prints (the published
    error rates, then how to reach Courant; `courant.verify.about`), then exit 0."""
    if value:
        import sys

        sys.stdout.write(verify_cmds.certification_summary())
        raise typer.Exit(0)


#: The commands that judge a run or apply a rule (TRD ADP-13): each exits 64 (usage error,
#: R-CLI-1) and judges nothing when `COURANT_CANDIDATE_PAIR` holds a value that was refused.
#: Not yet covered, though they compute verdicts: `doctor <case>`, `test`, `demo`, `report`
#: (T-CAND-REFUSE-ALL, graph/proposals.yaml).
JUDGING = ("verify", "audit", "convergence", "watch", "precheck", "gate")


@app.callback()
def _root(ctx: typer.Context,
          debug: bool = typer.Option(False, "--debug", help="Print the traceback of an internal "
                                     "error instead of one line."),
          _version: bool = typer.Option(False, "--version", is_eager=True, callback=_show_version,
                                        help="Print the Courant version and exit (as `courant "
                                        "version`)."),
          _about: bool = typer.Option(False, "--about", is_eager=True, callback=_show_about,
                                      help="Print this version's published error rates and how "
                                      "to reach Courant, and exit (as `courant verify --about`)."),
          ) -> None:
    if debug:
        import os

        os.environ["COURANT_DEBUG"] = "1"
    from courant import forks

    if forks.CANDIDATE_REFUSED is not None and ctx.invoked_subcommand in JUDGING:
        import sys

        print(f"courant {ctx.invoked_subcommand}: {forks.CANDIDATE_REFUSED}; nothing was judged",
              file=sys.stderr)
        raise typer.Exit(exits.USAGE)


# --- the product ----------------------------------------------------------
app.command()(verify_cmds.verify)
app.command()(gate_cmds.gate)
app.command()(convergence_cmds.convergence)
app.command()(preflight_cmds.preflight)
app.command()(audit_cmds.audit)
app.command()(precheck_cmds.precheck)
app.command()(report_cmds.report)
app.command()(live_cmds.watch)
app.command()(tour_cmds.demo)
app.command()(mcp_cmds.mcp)
app.command()(doctor_cmds.doctor)
app.command()(update_cmds.update)
app.command()(explain_cmds.explain)
app.command()(history_cmds.history)
app.add_typer(ctest_cmds.app, name="test")
app.add_typer(spec_cmds.app, name="spec")


@app.command()
def version() -> None:
    """Print the Courant version."""
    _print_version()


#: The extension point: when a package of this name is installed, its `register(app)` adds
#: commands. The published distribution ships none, and its `courant` is the gate alone.
EXTENSION = "courant.extensions"


def _extend(target: typer.Typer) -> None:
    import importlib

    try:
        module = importlib.import_module(EXTENSION)
    except ModuleNotFoundError as exc:
        if exc.name != EXTENSION:
            raise
        return
    module.register(target)


_extend(app)


if __name__ == "__main__":
    app()
