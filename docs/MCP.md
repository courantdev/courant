# Courant for AI agents (MCP)

`courant mcp` serves the gate to an AI agent over the Model Context Protocol. Every tool is
read-only and reads only under the directories you name with `--root`. The transport is stdio:
the agent's host starts the server as its own process. A network transport is not offered, and
the server needs no account and no key.

It needs the `mcp` extra (`pip install 'courant-dev[mcp]'`, or route 4 on [Install](INSTALL.md));
`courant doctor` says whether it is installed. The single-file binary does not carry it: with the
binary, use the `uvx` form below.

## Your client's configuration

Courant prints the configuration for Claude Code, Codex and Cursor, with the absolute path of the `courant` that
printed it and absolute `--root` directories:

```bash
courant mcp --print-config --client claude-code --root ./runs
courant mcp --print-config --client codex --root ./runs
courant mcp --print-config --client cursor --root ./runs
```

| Client | Where it goes |
|---|---|
| Claude Code | a `claude mcp add courant -- ... mcp --root ...` command, or `.mcp.json` at the project root |
| Codex | a `codex mcp add courant -- ...` command, or `~/.codex/config.toml` (`.codex/config.toml` in a trusted project) |
| Cursor | `.cursor/mcp.json` in the project, or `~/.cursor/mcp.json` |

On a release, each also prints a form that needs no install, `uvx --from
'courant-dev[mcp]==<version>' courant mcp --root ...`, pinned to that release; it needs the
package index on its first start.

For Claude Code, with `courant` on your `PATH`:

<!-- docs-skip: needs the claude CLI, which CI does not have -->
```bash
claude mcp add courant -- courant mcp --root ~/runs
```

The three configurations are written from each client's own documentation. Claude Code (2.1.316)
and Codex (CLI 0.166.0) were each run once with the printed configuration against 1.0.0's release
candidate, installed with the `mcp` extra, and called `verify_run`. Cursor's configuration was not
run, and is not tested. Claude Desktop, VS Code, Windsurf and Gemini CLI take the same command
(`courant mcp --root DIR`) in their own MCP settings, and are not tested.

## The tools

| Tool | What it does |
|---|---|
| `verify_run` | The verdict on a run (`courant.verdict/2`, or the previous major with `schema=1`), with a task specification and its hash if given |
| `score_agent_output` | Before an agent reports success: the verdict, and whether the run is a silent error (it executed, the agent would report success, and the gate rejects it) |
| `check_convergence` | Where the monitored answer stopped changing |
| `preflight` | The setup check before a solve |
| `spec_check` | A case against a task specification, without a log |
| `draft_spec` | A specification drafted from a reference case, and its hash; the tool itself writes nothing (usage counts may be recorded and sent after it, [NETWORK.md](NETWORK.md)) |
| `explain_code` | What a code in a verdict means, what to change, what is not checked |
| `list_failure_modes` | The failure modes Courant can name |
| `verifier_certification` | The error rates published for this version |
| `version` | The gate's version and the OpenFOAM versions its error rates were measured on (tier 1; in 1.0.0, OpenFOAM v2406 (ESI) only). Versions read and not measured (tier 2) are not listed: see [Supported versions](VERSIONS.md) |

A tool that cannot do its work answers with an MCP error result saying why, in the words the CLI
prints. A case that holds a link leaving the `--root` directories is refused like a path outside
them. With no `--root` the directory is the current one, except `/`, your home directory and any
directory that holds it, where the server will not start until you name one (exit 4).

`--timeout SECONDS` bounds how long a tool call may read (the same default as `courant verify
--timeout`); a call stopped at the limit is answered with one line naming the limit and the file
being read.

`verify_run`'s `log_read_limit` is `courant verify --log-read-limit`: Courant reads at most 512 MiB
of a solver log and judges a longer log on its head (`insufficient`); a size such as `"4GiB"`
reads more of it and can only raise the limit. A call may raise it only as far as the server
allows: `--max-log-read-limit SIZE` (default 512 MiB, so no call raises it), set by whoever runs
the server, since a raised limit costs the host memory and time in proportion to it (about 3
bytes of memory per character, up to 6 for a log holding an emoji, and minutes per GiB). Raise
`--timeout` with it: a call's own `timeout` can only lower the server's. A verdict read with a
raised limit states it in `tool.log_read_limit`, so it is never taken for the default's.
