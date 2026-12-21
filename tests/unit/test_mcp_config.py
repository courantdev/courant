"""MCP-6 (T-MCP-CONFIG): `courant mcp --print-config --client NAME` prints, for Claude Code, Codex
and Cursor, the file the client reads, an absolute command and, on a release, a `uvx` form pinned
to it. Every block is parsed the way its client parses it; one is started as a server."""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner

import courant
from courant.cli import exits
from courant.cli.main import app

ROOT = Path(__file__).resolve().parents[2]
CLIENTS = ("Claude Code", "Codex", "Cursor")


def _print(*args: str) -> str:
    res = CliRunner().invoke(app, ["mcp", "--print-config", *args])
    assert res.exit_code == 0, res.output
    return res.output


def _blocks(out: str) -> list[tuple[str, str]]:
    """(the comment lines, the body) of each blank-line-separated block that has a body."""
    found = []
    for chunk in out.strip("\n").split("\n\n"):
        lines = chunk.splitlines()
        notes = "\n".join(ln for ln in lines if ln.startswith("#"))
        body = "\n".join(ln for ln in lines if not ln.startswith("#"))
        if body.strip():
            found.append((notes, body))
    return found


def _of(out: str, client: str) -> list[tuple[str, str]]:
    return [(n, b) for n, b in _blocks(out) if n.startswith(f"# {client}")]


def _servers(out: str) -> dict[str, list[dict]]:
    """Each client's server entries ({"command", "args", ...}), parsed as that client parses its
    file or its command line."""
    got: dict[str, list[dict]] = {c: [] for c in CLIENTS}
    for client in CLIENTS:
        for _notes, body in _of(out, client):
            if body.startswith(("claude mcp add courant -- ", "codex mcp add courant -- ")):
                words = shlex.split(body)
                got[client].append({"command": words[5], "args": words[6:]})
            elif body.startswith("{"):
                got[client].append(json.loads(body)["mcpServers"]["courant"])
            elif body.startswith("[mcp_servers.courant]"):
                got[client].append(tomllib.loads(body)["mcp_servers"]["courant"])
            else:
                raise AssertionError(f"{client}: a block no client reads:\n{body}")
    return got


@pytest.fixture
def release(monkeypatch):
    monkeypatch.setattr(courant, "__version__", "1.0.0")


def test_each_client_block_parses(tmp_path):
    out = _print("--root", str(tmp_path))
    servers = _servers(out)
    args = ["mcp", "--root", str(tmp_path.resolve())]
    for client in CLIENTS:
        absolute = [s for s in servers[client] if s["command"] != "uvx"]
        assert absolute, client
        for s in absolute:
            cmd = Path(s["command"])
            assert cmd.is_absolute() and cmd.exists(), (client, s)
            assert s["args"][-len(args):] == args, (client, s)
    # Each names the file its client reads (each client's own documentation, 28 Nov 2026).
    claude = "\n".join(n for n, _ in _of(out, "Claude Code"))
    assert ".mcp.json" in claude and "~/.claude.json" in claude
    assert "~/.codex/config.toml" in "\n".join(n for n, _ in _of(out, "Codex"))
    cursor = "\n".join(n for n, _ in _of(out, "Cursor"))
    assert ".cursor/mcp.json" in cursor and "~/.cursor/mcp.json" in cursor
    assert all(e.get("type") == "stdio" for e in servers["Cursor"])
    assert "pip install 'courant-dev[mcp]'" in out


def test_one_client_or_all_three(tmp_path):
    every = _print("--root", str(tmp_path))
    for flag, client in (("claude-code", "Claude Code"), ("codex", "Codex"),
                         ("cursor", "Cursor")):
        one = _print("--client", flag, "--root", str(tmp_path))
        assert _of(one, client) == _of(every, client)
        assert all(not _of(one, other) for other in CLIENTS if other != client), flag


def test_an_unknown_client_is_a_usage_error(tmp_path):
    res = CliRunner().invoke(app, ["mcp", "--print-config", "--client", "vscode",
                                   "--root", str(tmp_path)])
    assert res.exit_code == exits.USAGE, res.output


def test_uvx_pinned_to_version(tmp_path, release):
    out = _print("--root", str(tmp_path))
    pinned = ["--from", f"{courant.DISTRIBUTION}[mcp]==1.0.0", "courant", "mcp",
              "--root", str(tmp_path.resolve())]
    for client, entries in _servers(out).items():
        uvx = [s for s in entries if s["command"] == "uvx"]
        assert uvx, client
        assert all(s["args"] == pinned for s in uvx), (client, uvx)
    assert "needs the package index on its first start" in out
    codex = [s for s in _servers(out)["Codex"] if s["command"] == "uvx" and "startup_timeout_sec"
             in s]
    assert codex and codex[0]["startup_timeout_sec"] >= 60


def test_uvx_omitted_on_dev_version(tmp_path, monkeypatch):
    monkeypatch.setattr(courant, "__version__", "1.0.1.dev0")
    out = _print("--root", str(tmp_path))
    assert all(s["command"] != "uvx" for e in _servers(out).values() for s in e)
    bodies = "".join(b for _, b in _blocks(out))      # (the root's own name holds "uvx")
    assert "uvx --from" not in bodies and '"uvx"' not in bodies
    why = [ln for ln in out.splitlines() if ln.startswith("#") and "uvx" in ln]
    assert len(why) == 1 and "1.0.1.dev0" in why[0] and "development version" in why[0]


def test_the_roots_are_absolute(tmp_path, monkeypatch):
    (tmp_path / "runs").mkdir()
    monkeypatch.chdir(tmp_path)
    out = _print("--root", "runs", "--root", ".")
    for entries in _servers(out).values():
        for s in entries:
            roots = [s["args"][i + 1] for i, a in enumerate(s["args"]) if a == "--root"]
            assert roots == [str((tmp_path / "runs").resolve()), str(tmp_path.resolve())]


def test_every_block_parses_whatever_the_root_holds(tmp_path, release):
    """A root with a space, a quote, a backslash, a character past U+FFFF and DEL: each client's
    parser reads back exactly the path (JSON's surrogate pairs and a raw DEL are not TOML)."""
    odd = tmp_path / 'my runs "x" \\ \U0001F680 \x7f'
    odd.mkdir()
    out = _print("--root", str(odd))
    for client, entries in _servers(out).items():
        for s in entries:
            assert s["args"][-1] == str(odd.resolve()), (client, s)


def test_client_without_print_config_is_a_usage_error(tmp_path, monkeypatch):
    res = CliRunner().invoke(app, ["mcp", "--client", "codex", "--root", str(tmp_path)])
    assert res.exit_code == exits.USAGE, res.output
    from courant.mcp import server

    monkeypatch.setattr(sys, "argv", ["courant-mcp", "--client", "codex", "--root",
                                      str(tmp_path)])
    with pytest.raises(SystemExit) as end:
        server.main()
    assert end.value.code == exits.USAGE


def test_the_default_root_refusal_still_holds(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    res = CliRunner().invoke(app, ["mcp", "--print-config", "--client", "codex"])
    assert res.exit_code == exits.UNREADABLE and "--root" in res.output


def test_courant_mcp_prints_the_same(tmp_path, monkeypatch, capsys):
    from courant.mcp import server

    for extra in ([], ["--client", "cursor"]):
        monkeypatch.setattr(sys, "argv", ["courant-mcp", "--print-config", *extra,
                                          "--root", str(tmp_path)])
        with pytest.raises(SystemExit) as end:
            server.main()
        assert end.value.code in (0, None)
        assert capsys.readouterr().out == _print(*extra, "--root", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["courant-mcp", "--print-config", "--client", "vscode"])
    with pytest.raises(SystemExit) as end:
        server.main()
    assert end.value.code == exits.USAGE


def test_server_starts_from_printed_command(tmp_path):
    """Claude Code's `.mcp.json` entry, started as the client starts it, with no `courant` on
    PATH: one tool call answers."""
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    out = _print("--client", "claude-code", "--root", str(tmp_path))
    entry = next(json.loads(b)["mcpServers"]["courant"] for _, b in _of(out, "Claude Code")
                 if b.startswith("{"))
    # Usage off (TRD USE-4): `courant mcp` records on exit, and this HOME is the real one.
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(ROOT), "HOME": os.environ.get("HOME", ""),
           "COURANT_TELEMETRY": "0"}
    params = StdioServerParameters(command=entry["command"], args=entry["args"], env=env,
                                   cwd=str(tmp_path))

    # The server's stderr goes to a file of this test's. `stdio_client`'s default `errlog` is the
    # `sys.stderr` of the moment `mcp.client.stdio` was first imported: when an earlier test's
    # in-process `courant doctor` or `mcp` imported it under capsys or CliRunner, that is a
    # capture stream with no `fileno`, and the child could not be started (order-dependent).
    server_err = tmp_path / "server.stderr"

    async def go():
        with server_err.open("w") as errlog:
            async with stdio_client(params, errlog=errlog) as (read, write), \
                    ClientSession(read, write) as session:
                await session.initialize()
                return await session.call_tool("verifier_certification", {})

    res = asyncio.run(asyncio.wait_for(go(), 120))
    assert not res.is_error, res.content
    assert res.structured_content is not None or res.content


def test_module_form_keeps_the_cwd_off_sys_path(tmp_path, monkeypatch):
    """With no `courant` script beside the interpreter (a Windows system install, `pip install
    --user`), the command is `<python> -P -m courant.cli.main`: a client starts the server in the
    project directory, and plain `-m` would import a `typer.py` an agent left there."""
    real = sys.executable
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "python").symlink_to(real)
    monkeypatch.setattr(sys, "executable", str(bindir / "python"))
    from courant.cli.commands.mcp import command

    cmd = command()
    assert cmd == [str(bindir / "python"), "-P", "-m", "courant.cli.main"]

    proj = tmp_path / "proj"
    proj.mkdir()
    marker = tmp_path / "poisoned"
    (proj / "typer.py").write_text(f"open({str(marker)!r}, 'w').close()\nraise SystemExit(99)\n")
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    # The symlink outside the virtualenv would not find its site-packages: run the printed
    # flags with this interpreter.
    res = subprocess.run([real, *cmd[1:], "mcp", "--print-config", "--client", "cursor",
                          "--root", str(proj)],
                         cwd=proj, env=env, capture_output=True, text=True, timeout=120, check=False)
    assert not marker.exists(), "the server imported typer.py from the client's directory"
    assert res.returncode == 0, res.stderr
