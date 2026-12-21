"""`courant mcp`: the MCP server, from the same binary (TRD PKG-8).

    courant mcp --root ~/runs        # stdio; give this command to Claude Code, Cursor, ...

Equivalent to `courant-mcp`. Every tool is read-only on your cases and confined to the roots given
(the server records usage counts per call unless usage is off: docs/NETWORK.md).

    courant mcp --print-config --root ~/runs                  # Claude Code, Codex and Cursor
    courant mcp --print-config --client codex --root ~/runs   # one of them (MCP-6)
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import typer

from courant.cli import exits
from courant.mcp.server import MAX_LOG_READ_LIMIT_HELP, TIMEOUT_HELP

#: MCP-6: the clients `--print-config --client` names, in the order they are printed.
CLIENTS = ("claude-code", "codex", "cursor")

#: Codex waits 10 seconds for a server to start (its own default); a `uvx` form fetches the
#: package on its first start, so it is given longer.
UVX_STARTUP_SECONDS = 60


def command() -> list[str]:
    """The absolute command that runs this installation of `courant` (MCP-6): the packaged
    binary itself; else the `courant` script beside this interpreter (a virtualenv, pipx or a
    pip installation); else this interpreter running the CLI module with -P, since a client
    starts the server in the project directory and plain -m would import from it (not -I, which
    also drops the user site a `pip install --user` needs). Never a bare `courant`, and never
    `shutil.which`, which can name another installation."""
    if getattr(sys, "frozen", False):
        return [os.path.abspath(sys.executable)]
    exe = Path(os.path.abspath(sys.executable))
    for name in ("courant", "courant.exe"):
        if (script := exe.parent / name).is_file():
            return [str(script)]
    return [str(exe), "-P", "-m", "courant.cli.main"]


def _uvx(args: list[str]) -> list[str] | None:
    """The zero-install form's arguments, pinned to this release, or None on a development
    version, which the package index does not hold (OPS-10)."""
    import courant
    from courant.release import is_release

    if not is_release(courant.__version__):
        return None
    return ["--from", f"{courant.DISTRIBUTION}[mcp]=={courant.__version__}", "courant", *args]


def _tq(s: str) -> str:
    """A TOML basic string. JSON's escapes are TOML's, except that JSON writes a character past
    U+FFFF as a surrogate pair, which TOML refuses, and leaves DEL raw, which TOML forbids."""
    return json.dumps(s, ensure_ascii=False).replace("\x7f", "\\u007f")


def _toml(cmd: str, args: list[str], *extra: str) -> str:
    return "\n".join(["[mcp_servers.courant]", f"command = {_tq(cmd)}",
                      f"args = [{', '.join(_tq(a) for a in args)}]", *extra])


def _json(entry: dict) -> str:
    return json.dumps({"mcpServers": {"courant": entry}}, indent=2)


def _shell(tool: str, argv: list[str]) -> str:
    return shlex.join([tool, "mcp", "add", "courant", "--", *argv])


def client_config(roots: list[str], client: str | None = None) -> str:
    """The configuration each client reads to start this server (GATE-6, MCP-6): Claude Code,
    Codex and Cursor, or the one `client` names. Every block is built from one argument list, so
    no two can disagree; tests/unit/test_mcp_config.py parses each as its client does.

    The file each client reads and its format, from the client's own documentation (read
    28 Nov 2026; T-MCP-CONFIG's work order):
    - Claude Code, https://code.claude.com/docs/en/mcp: `claude mcp add <name> -- <command>
      [args...]` stores the server in ~/.claude.json (scopes local and user) or in .mcp.json at
      the project root (scope project); `{"mcpServers": {name: {command, args}}}`, an entry with
      no `type` being stdio.
    - Codex, https://learn.chatgpt.com/docs/extend/mcp?surface=cli: ~/.codex/config.toml, or
      .codex/config.toml in a trusted project; `[mcp_servers.<name>]` with `command`, `args`,
      `startup_timeout_sec` (default 10); `codex mcp add <name> -- <command>`.
    - Cursor, https://cursor.com/docs/context/mcp: .cursor/mcp.json in the project or
      ~/.cursor/mcp.json; `{"mcpServers": {name: {type: "stdio", command, args}}}`.
    """
    import courant

    args = ["mcp", *(a for r in roots for a in ("--root", r))]
    cmd, *pre = command()
    run = [*pre, *args]
    uvx = _uvx(args)

    head = [("# Courant's MCP server (MCP-6). Every tool is read-only on your cases and reads only under the "
             "--root directories."),
            (f"# The command is this installation of courant, by absolute path. To install it "
             f"elsewhere: pip install '{courant.DISTRIBUTION}[mcp]' (PyPI's `courant` is another "
             f"project), or the single-file binary.")]
    if uvx is None:
        head.append(f"# No uvx form: {courant.__version__} is a development version, which the "
                    f"package index does not hold; a release prints one.")
    else:
        head.append(f"# The uvx forms run {courant.DISTRIBUTION} {courant.__version__} without "
                    f"installing it: uvx needs the package index on its first start.")
    blocks = {
        "claude-code": [
            "# Claude Code, from a shell (stored in ~/.claude.json for this project; --scope "
            "user for every project, --scope project writes .mcp.json):\n"
            + _shell("claude", [cmd, *run]),
            "# Claude Code, or in .mcp.json at the project root:\n"
            + _json({"command": cmd, "args": run}),
        ],
        "codex": [
            "# Codex, from a shell:\n" + _shell("codex", [cmd, *run]),
            "# Codex, or in ~/.codex/config.toml (or .codex/config.toml in a trusted project):\n"
            + _toml(cmd, run),
        ],
        "cursor": [
            "# Cursor, in .cursor/mcp.json in the project, or ~/.cursor/mcp.json for every "
            "project:\n" + _json({"type": "stdio", "command": cmd, "args": run}),
        ],
    }
    if uvx is not None:
        blocks["claude-code"].append("# Claude Code, without installing (uvx):\n"
                                     + _shell("claude", ["uvx", *uvx]))
        blocks["codex"].append(
            "# Codex, without installing (uvx), in place of the table above; the first start "
            "fetches the package:\n"
            + _toml("uvx", uvx, f"startup_timeout_sec = {UVX_STARTUP_SECONDS}"))
        blocks["cursor"].append(
            "# Cursor, without installing (uvx), in place of the entry above:\n"
            + _json({"type": "stdio", "command": "uvx", "args": uvx}))
    chosen = [c for c in CLIENTS if client in (None, c)]
    return "\n\n".join(["\n".join(head), *(b for c in chosen for b in blocks[c])]) + "\n"


def _limit(value: float | None) -> float | None:
    """`--timeout`'s value, held to the one check of a limit (`limit.checked`, as `courant-mcp`'s
    is): a negative or non-finite value is a usage error (64)."""
    from courant.verify import limit

    if value is None:
        return None
    try:
        return limit.checked(value)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None


def _read_limit(value: str | None) -> int | None:
    """`--max-log-read-limit`'s value, held to the one validator of a log read limit
    (`ingest.log_read_limit`, None at the default): anything else a usage error (64)."""
    from courant.verify import InputError
    from courant.verify.ingest import log_read_limit

    try:
        return log_read_limit(value)
    except InputError as exc:
        raise typer.BadParameter(str(exc).replace("--log-read-limit", "--max-log-read-limit")
                                 ) from None


def mcp(
    root: list[str] = typer.Option(None, "--root", help="A directory the agent may read runs from. Repeatable. Default: the current directory, unless that is /, your home directory or a directory that holds it (/Users, /home)."),
    print_config: bool = typer.Option(False, "--print-config", help="Print the client configuration (Claude Code, Codex, Cursor) for this server and exit."),
    client: str = typer.Option(None, "--client", help="With --print-config: one client's configuration (claude-code, codex or cursor). Default: all three."),
    timeout: float = typer.Option(None, "--timeout", callback=_limit, help=TIMEOUT_HELP),
    max_log_read_limit: str = typer.Option(None, "--max-log-read-limit", metavar="SIZE", callback=_read_limit, help=MAX_LOG_READ_LIMIT_HELP),
) -> None:
    """Serve Courant's read-only tools to an AI agent over MCP (stdio)."""
    start(root, print_config, client, timeout, max_log_read_limit=max_log_read_limit)


def start(root: list[str] | None, print_config: bool, client: str | None,
          timeout: float | None, before: Callable[[Mapping[str, str]], Any] | None = None,
          max_log_read_limit: int | None = None) -> None:
    """`courant mcp`'s body: refuse, print the configuration, or `serve` with `before`, the
    sender hook (`courant/cli/main.py` passes `courant.usage.entry.before_serving`), which
    `serve` runs after every refusal, before the first message (T-USAGE-MCP-FIX F2)."""
    from courant.mcp.server import NEEDS_EXTRA, candidate_refused, extra_missing, unconfined_default

    if client is not None and client not in CLIENTS:
        raise typer.BadParameter(f"{client!r} is not one of {', '.join(CLIENTS)}",
                                 param_hint="--client")
    if client is not None and not print_config:
        raise typer.BadParameter("is used only with --print-config", param_hint="--client")
    if (why := unconfined_default(list(root or []))) is not None:
        print(f"courant mcp: {why}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    if print_config:
        sys.stdout.write(client_config([str(Path(r).resolve()) for r in (root or ["."])],
                                       client))
        raise typer.Exit(exits.OK)
    if (why := candidate_refused()) is not None:            # ADP-13: one line, judges nothing
        print(f"courant mcp: {why}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    if extra_missing():                                     # the optional extra (MCP-10)
        print(f"courant mcp {NEEDS_EXTRA}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)
    from courant.mcp.server import TIMEOUT, serve

    # The one start of `courant-mcp` and `courant mcp` (T-USAGE-MCP): the sender hook, when
    # given, then the start-up line, then stdio; a refused start above never reaches it.
    raised = {} if max_log_read_limit is None else {"max_log_read_limit": max_log_read_limit}
    serve(list(root) if root else ["."], timeout=TIMEOUT if timeout is None else timeout,
          before=before, **raised)
