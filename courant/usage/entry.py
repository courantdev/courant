"""The MCP server's start: the server's checks, then the sender when a send is due, then the
first message (TRD USE-5, USE-6; the usage spec §5, §7.2, decision 7;
T-USAGE-MCP C3; T-USAGE-MCP-FIX F2).

- `before_serving(environ)`: starts the sender through `send.start_if_due` only when
  `record.serving(environ).may_send` (usage on, and in CI or the install id was shown the notice
  by a person's command). It never waits for the sender, prints nothing and never raises.
- `courant_mcp()`: the `courant-mcp` console script (`pyproject.toml`). It runs
  `courant.mcp.server.main(before=before_serving)`, whose exit code and stdout are its own. The
  hook is passed in as a value and runs inside `server.serve`, after every refusal, usage error
  and `--print-config` (each parser decides those once), before the first message: a start the
  server refuses never starts the sender.

`courant mcp` passes the same `before_serving` from `courant/cli/main.py` to
`courant.cli.commands.mcp.start`, which ends in the same `serve`. The server itself records
through `record.note` and imports neither this module nor `send`: the only process a serving
start makes is the detached sender, started before the first message, with its standard streams
on `/dev/null` (`send.start_if_due`), so the client's read of the server's stdout ends when the
server ends.
"""

from __future__ import annotations

from collections.abc import Mapping


def before_serving(environ: Mapping[str, str]) -> bool:
    """Start one detached sender when a send may come from this start and one is due; True if
    one was started. Never raises: serving is never changed by usage (USE-5)."""
    try:
        from courant.usage import record

        if not record.serving(environ).may_send:
            return False
        from courant.usage import send

        return send.start_if_due(environ)
    except BaseException:                   # noqa: BLE001 - a failure here, a Ctrl-C included,
        # is dropped (USE-5)
        return False


def courant_mcp() -> None:
    """The `courant-mcp` console script: `courant.mcp.server.main()`, with the sender hook that
    `serve` runs after the server's checks, before the first message."""
    from courant.mcp import server

    return server.main(before=before_serving)
