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
  demo         four real runs on this machine, in seconds
  mcp          the same tools for an AI agent, over MCP
  history      the verdicts you recorded with --record, and one page that links their reports

No command edits a run: each writes only the files its help names. `courant verify` and `courant-mcp` open no network
connection in their own process (TRD SEC-1, amended 8 Dec 2026). From 1.1.0 Courant sends usage
counts (`courant.usage/1`; what each event holds: docs/NETWORK.md; never a file, a path or a
value) by default, after a one-line notice: with usage on, a command may start the
usage sender, the one process that contacts usage.courant.dev. COURANT_TELEMETRY=0,
DO_NOT_TRACK=1 or `courant usage off` turns it off (USE-2). Any other connection is made only
where it is the command's documented purpose and the user asked for it: `update` (github.com),
`doctor --models`, and a model judge or extractor the user names (the model door's provider).
Each of those names what it contacts before it does (docs/NETWORK.md). There is no account and
no Courant service to sign in to.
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
from courant.cli.commands import pack as pack_cmds
from courant.cli.commands import precheck as precheck_cmds
from courant.cli.commands import preflight as preflight_cmds
from courant.cli.commands import report as report_cmds
from courant.cli.commands import spec as spec_cmds
from courant.cli.commands import tour as tour_cmds
from courant.cli.commands import update as update_cmds
from courant.cli.commands import usage as usage_cmds
from courant.cli.commands import usage_flush as usage_flush_cmds
from courant.cli.commands import verify as verify_cmds


class _UsageIs64(TyperGroup):
    """VER-10 (amended): a usage error (an unknown option or command, a missing argument, a value
    of the wrong type) exits 64 on every command, after click prints its own message. Click's
    usage error carries its code (2, the code of reject) and click exits with it; this sets 64 on
    the error as it leaves parsing or a command, so the message is click's and only the code
    changes. Found through `typer.BadParameter.__mro__`, as `guard._command_endings` does, never
    by importing `click` (typer 0.27 vendors its own).

    It also keeps, for the usage recorder (TRD USE-6), the root context it makes and the command
    its `resolve_command` resolves (`_RESOLVED`), and whether a group printed its help because
    it was given no arguments."""

    _usage = next(c for c in typer.BadParameter.__mro__ if c.__name__ == "UsageError")

    @staticmethod
    def _note_help(exc: BaseException) -> None:
        if type(exc).__name__ == "NoArgsIsHelpError":
            _RESOLVED["help"] = True

    def make_context(self, *args, **kwargs):
        try:
            ctx = super().make_context(*args, **kwargs)
        except self._usage as exc:
            self._note_help(exc)
            exc.exit_code = exits.USAGE
            raise
        if not ctx.resilient_parsing:
            _RESOLVED["root"] = ctx
        return ctx

    def resolve_command(self, ctx, args):
        found = super().resolve_command(ctx, args)
        if not ctx.resilient_parsing:
            name, cmd, rest = found
            _RESOLVED["command"] = (name, cmd, list(rest))    # a copy: parsing consumes the list
        return found

    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except self._usage as exc:
            self._note_help(exc)
            exc.exit_code = exits.USAGE
            raise


#: What the current run resolved, for the usage recorder: `root` (the root context), `command`
#: (`resolve_command`'s (name, command, args)), `help` (a group printed its help for no
#: arguments). Emptied at the start of each `_Guarded.__call__`.
_RESOLVED: dict = {}
#: Commands that record nothing (C3, C4): they print the version, or are usage's own switches.
_UNRECORDED = ("version", "usage")
#: Commands that serve another program over stdio, not a person at a command line: they record
#: nothing here unless given the option that makes them a person's command (`courant mcp
#: --print-config`). Serving prints its stderr into the client's log, where no person reads the
#: notice. Surface `mcp` is recorded by the server itself, one event per tool call
#: (`courant.mcp.server`, through `record.note`; T-USAGE-MCP).
_SERVES = {"mcp": "--print-config"}


def _exit_code(code: object) -> int:
    """`SystemExit.code` as the process's exit status: None is 0, an int itself, else 1."""
    if code is None:
        return 0
    return code if isinstance(code, int) and not isinstance(code, bool) else 1


def _source_is_given(ctx, name: str | None) -> bool:
    source = ctx.get_parameter_source(name) if name else None
    return getattr(source, "name", None) in ("COMMANDLINE", "ENVIRONMENT")


def _option_names(ctx) -> set[str]:
    """The declared options whose value came from the command line or the environment, each by
    its first long name. Positional arguments are never named, and raw argv is never read."""
    out = set()
    for param in ctx.command.get_params(ctx):
        if param.param_type_name != "option" or not _source_is_given(ctx, param.name):
            continue
        name = _recorded_option_name(param)
        if name is not None:
            out.add(name)
    return out


def _recorded_option_name(param) -> str | None:
    """The name an option is recorded by: its first long name, else its first name; None for a
    parameter with no name to give."""
    names = list(param.opts) or list(param.secondary_opts)
    if not names:
        return None
    return next((n for n in names if n.startswith("--")), names[0])


def _is_public(cmd) -> bool:
    """A command of the published `courant`, by the test `test_stability._public_commands` uses:
    a leaf by its callback's module; a group (which may have no callback of its own) by its
    commands."""
    if hasattr(cmd, "commands"):
        return any(_is_public(sub) for sub in cmd.commands.values())
    return (getattr(cmd.callback, "__module__", "") or "").startswith("courant.cli.")


def _asked_for_help(ctx) -> bool:
    help_option = ctx.command.get_help_option(ctx)
    return help_option is not None and _source_is_given(ctx, help_option.name)


def _usage_of_this_run(code: int) -> tuple[str, list[str]] | None:
    """(the command as the event names it, its option names), or None when this run records
    nothing: help was printed, nothing was resolved and this is not a usage error, the command
    is `version` or `usage`, or it serves another program (`_SERVES`). A command is re-parsed only with click's resilient parsing:
    no command callback runs again, and the root's eager options are never re-parsed."""
    if _RESOLVED.get("help"):
        return None
    root = _RESOLVED.get("root")
    options = _option_names(root) if root is not None else set()
    found = _RESOLVED.get("command")
    if found is None:
        return ("unknown", sorted(options)) if code == exits.USAGE else None
    name, cmd, args = found
    if name in _UNRECORDED or cmd is None:
        return None
    names, parent, args = [name], root, list(args)
    while True:
        ctx = cmd.make_context(names[-1], list(args), parent=parent, resilient_parsing=True)
        if _asked_for_help(ctx):
            return None
        options |= _option_names(ctx)
        if not hasattr(cmd, "commands"):
            break
        rest = [*getattr(ctx, "_protected_args", []), *ctx.args]
        if not rest:
            break
        sub = cmd.get_command(ctx, rest[0])
        if sub is None:
            return "unknown", sorted(options)
        names.append(rest[0])
        cmd, parent, args = sub, ctx, rest[1:]
    command = " ".join(names) if _is_public(cmd) else "extension"
    serves = _SERVES.get(command)
    if serves is not None and serves not in options:
        return None
    return command, sorted(options)


def _declared_options(cmd, ctx) -> frozenset[str]:
    """Every option `cmd` declares, by the name the recorder records it by
    (`_recorded_option_name`), as `_option_names` would find them in `ctx`."""
    out = set()
    for param in cmd.get_params(ctx):
        if param.param_type_name == "option":
            name = _recorded_option_name(param)
            if name is not None:
                out.add(name)
    return frozenset(out)


def recorded_commands() -> dict[str, frozenset[str]]:
    """Every command name `_usage_of_this_run` can give an event, with the option names it can
    give beside it (T-USAGE-METRICS-FIX C3): each public command path under the root, by the
    same rules (`_is_public`, `_UNRECORDED`), with the root's options, its groups' options and
    its own; `unknown` with the root's and every group's options; `extension` with the root's.
    Contexts are made without parsing anything, so no callback runs."""
    root = typer.main.get_command(app)
    root_ctx = root.context_class(root, info_name="courant")
    root_options = _declared_options(root, root_ctx)
    out: dict[str, frozenset[str]] = {}
    group_options: set[str] = set()

    def walk(names: list[str], cmd, parent, inherited: frozenset[str]) -> None:
        ctx = cmd.context_class(cmd, info_name=names[-1], parent=parent)
        options = inherited | _declared_options(cmd, ctx)
        if _is_public(cmd):
            out[" ".join(names)] = options
        if hasattr(cmd, "commands"):
            group_options.update(options)
            for name, sub in cmd.commands.items():
                walk([*names, name], sub, ctx, options)

    for name, cmd in root.commands.items():
        if name in _UNRECORDED or cmd is None:
            continue
        walk([name], cmd, root_ctx, root_options)
    out["unknown"] = root_options | frozenset(group_options)
    out["extension"] = root_options
    return out


def _record_usage(code: int) -> None:
    """TRD USE-6: the command line records the resolved command, the declared options given and
    the exit code, once, after the code is fixed. A failure here is dropped (USE-5)."""
    try:
        resolved = _usage_of_this_run(code)
        if resolved is None:
            return
        import os

        from courant.usage import record

        if record.after_command(resolved[0], resolved[1], code):
            # TRD USE-7: a send may be considered from this run (never the notice run, always in
            # CI). The sender is a detached process; this one opens no socket and never waits.
            from courant.usage import send

            send.start_if_due(os.environ)
    except BaseException:                  # noqa: BLE001 - the recorder never changes a command:
        # it runs in `_Guarded.__call__`'s finally, so a Ctrl-C (or a SystemExit) here would
        # replace the command's own exit and print a traceback (USE-5, GATE-10)
        return


class _Guarded(typer.Typer):
    """GATE-10: an unexpected exception in any command ends in exit 4 and one line, never a
    traceback; `--debug` (before the command) or COURANT_DEBUG=1 prints it.

    After the exit code is fixed, the usage recorder runs once (TRD USE-6), and the original
    exit is raised again unchanged."""

    def __call__(self, *args, **kwargs):
        import sys

        from courant.cli import guard

        _RESOLVED.clear()
        code: int | None = None
        try:
            try:
                result = super().__call__(*args, **kwargs)
            except Exception as exc:
                guard.report(sys.argv[1] if len(sys.argv) > 1 else "command", exc)
                raise SystemExit(exits.INTERNAL) from exc
            code = 0
            return result
        except SystemExit as stop:
            code = _exit_code(stop.code)
            raise
        finally:
            if code is not None:
                _record_usage(code)
            _RESOLVED.clear()


app = _Guarded(
    cls=_UsageIs64,
    pretty_exceptions_enable=False,
    add_completion=False,
    help=("Courant: verify engineering simulation results. Is this run trustworthy, did its "
          "answer converge, and if not, why. Local: the commands listed here read runs and never "
          "edit them, and contact the network only where their help says so. Courant sends usage "
          "counts (`courant.usage/1`; what each event holds: docs/NETWORK.md; never a file, a "
          "path or a value) to usage.courant.dev; off: COURANT_TELEMETRY=0, DO_NOT_TRACK=1 or courant usage off "
          "(docs/NETWORK.md)."),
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


def _serving(command):
    """`command` (`courant mcp`), run as `mcp_cmds.start` with the sender hook
    `courant.usage.entry.before_serving`, the one function `courant-mcp` passes too. `serve` runs
    it after every refusal, usage error and `--print-config`, before the first message, so a
    refused start never starts the sender (T-USAGE-MCP C3; T-USAGE-MCP-FIX F2). The signature,
    name and module are the command's (`functools.wraps`), so its options, its help and
    `_is_public` read the same."""
    import functools

    @functools.wraps(command)
    def run(*args, **kwargs):
        from courant.usage import entry

        return mcp_cmds.start(*args, before=entry.before_serving, **kwargs)

    return run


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
app.command()(_serving(mcp_cmds.mcp))
app.command()(doctor_cmds.doctor)
app.command()(update_cmds.update)
app.command()(explain_cmds.explain)
app.command()(history_cmds.history)
app.add_typer(ctest_cmds.app, name="test")
app.add_typer(spec_cmds.app, name="spec")
app.add_typer(pack_cmds.app, name="pack")
# `courant usage flush` sends, so it lives in a module of its own, off the verdict path that
# `courant usage`'s other subcommands are held to (tests/unit/test_public_verdict_path.py).
usage_cmds.app.command("flush", cls=usage_flush_cmds.Command)(usage_flush_cmds.flush)
app.add_typer(usage_cmds.app, name="usage")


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
