"""What the environment says about usage: the switches, CI, a container, a machine with no route
out, and the platform names the event carries (TRD USE-2, USE-4; the usage spec
§6; T-USAGE-RECORD criteria C1, C5, C6).

- `switches(environ, state)`: on or off, and the switch that decided. Any one switch wins.
- `ci(environ)`: which CI system, from the presence of its variable, never its value. This is the
  one place that tells CI systems apart. `courant verify --batch`'s own test of `CI`
  (`courant/cli/commands/verify.py`, the batch cache's default) is a different fact and stays
  where it is.
- `surface(environ)`: `ACTION` when `COURANT_SURFACE` is exactly `action` and `ci` says GitHub
  Actions, else None (T-USAGE-ACTION C1). The one reader of `COURANT_SURFACE`; outside GitHub
  Actions the variable is ignored, so nobody can use it to skip a person's notice.
- `repo(environ)`: an action event's `repo`, the spec's hash of `GITHUB_REPOSITORY_ID` (§6.5,
  decision 6a), only when the surface is `ACTION` and the id is ASCII digits; else None
  (T-USAGE-ACTION C3). The repository's name and owner are never read.
- `container(environ, root)`: `/.dockerenv`, `/run/.containerenv` or the variable `container`,
  by presence.
- `network_less(root)`: on Linux, True when neither `/proc/net/route` nor `/proc/net/ipv6_route`
  holds a default route (a `--network none` container), False when one does, None when neither
  file can be read (macOS, and elsewhere): the rule does not apply.
- `os_name()`, `arch_name()`, `python()`: the event's platform fields, from the one table
  `courant update` also names its asset by (`courant.platform_names`).
- `mcp_client(name)`: the MCP surface's `mcp_client`, from the client's `clientInfo.name` through
  the one table `MCP_CLIENTS` (T-USAGE-MCP).

No variable's value is read beyond the tests above. Standard library only; it reads two small
files under `/proc` and tests two paths for existence, and nothing else.
"""

from __future__ import annotations

import hashlib
import platform
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from courant import platform_names

#: `COURANT_TELEMETRY` values that leave usage on (any case). Empty is unset.
TELEMETRY_ON = ("1", "true", "on", "yes")
#: `DO_NOT_TRACK` values that leave usage on (consoledonottrack.com).
DO_NOT_TRACK_ON = ("", "0", "false")

#: The deciding switch, as `courant usage status` names it.
TELEMETRY = "COURANT_TELEMETRY"
DO_NOT_TRACK = "DO_NOT_TRACK"
USAGE_OFF = "usage off"

#: (variable, the event's `ci` word), in the order they are tested (spec §6.3).
CI_SYSTEMS = (("GITHUB_ACTIONS", "github"), ("GITLAB_CI", "gitlab"), ("BUILDKITE", "buildkite"),
              ("CIRCLECI", "circleci"), ("JENKINS_URL", "jenkins"), ("TF_BUILD", "azure"))

#: The variable the Action's steps set to mark their events (T-USAGE-ACTION C1), and its value.
SURFACE_VARIABLE = "COURANT_SURFACE"
ACTION = "action"
#: What precedes `GITHUB_REPOSITORY_ID` in the hash that names a repository (spec §6.5).
REPO_PREFIX = "courant.usage/1 github "
REPO_VARIABLE = "GITHUB_REPOSITORY_ID"

#: The routing flag `RTF_REJECT` (linux/route.h): an unreachable route, not a way out.
RTF_REJECT = 0x0200


# --------------------------------------------------------------------------- the switches
def env_switch(environ: Mapping[str, str]) -> str | None:
    """The environment variable that turns usage off, or None."""
    telemetry = environ.get(TELEMETRY)
    if telemetry and telemetry.lower() not in TELEMETRY_ON:
        return TELEMETRY
    if DO_NOT_TRACK in environ and environ[DO_NOT_TRACK] not in DO_NOT_TRACK_ON:
        return DO_NOT_TRACK
    return None


def switches(environ: Mapping[str, str], state: Mapping[str, Any] | None) -> tuple[bool, str | None]:
    """(on, the switch that turned it off or None). `state` is `usage.json`'s content, or None
    when it has not been read."""
    found = env_switch(environ)
    if found:
        return False, found
    if state is not None and state.get("enabled") is False:
        return False, USAGE_OFF
    return True, None


# --------------------------------------------------------------------------- classification
def ci(environ: Mapping[str, str]) -> str | None:
    """The CI system this process runs in, or None."""
    for name, word in CI_SYSTEMS:
        if name in environ:
            return word
    if environ.get("CI", "") not in ("", "0", "false"):
        return "other"
    return None


def surface(environ: Mapping[str, str]) -> str | None:
    """`ACTION` when the Action's step marked this process (`COURANT_SURFACE` exactly `action`)
    and it runs in GitHub Actions; None otherwise, and the caller's own surface stands."""
    if environ.get(SURFACE_VARIABLE) == ACTION and ci(environ) == "github":
        return ACTION
    return None


def repo(environ: Mapping[str, str]) -> str | None:
    """An action event's `repo`: the first 32 lowercase hex characters of
    SHA-256(`REPO_PREFIX` + `GITHUB_REPOSITORY_ID`), only on the action surface and only when the
    id is a non-empty string of ASCII digits. None otherwise."""
    if surface(environ) != ACTION:
        return None
    value = environ.get(REPO_VARIABLE)
    if not value or not value.isascii() or not value.isdecimal():
        return None
    return hashlib.sha256((REPO_PREFIX + value).encode("ascii")).hexdigest()[:32]


#: The MCP client's `clientInfo.name`, lowercased, to the schema's `mcp_client` word (decision 11;
#: `courant/data/schemas/usage.1.json`). A row is here only where the name was read in the client
#: itself, as cited; a client whose name was not read (Windsurf, and Claude Desktop's path for the
#: local servers of `claude_desktop_config.json`, which was not found) maps to "other", an
#: undercount, never a guess. Read 8 Dec 2026 from the installed clients:
MCP_CLIENTS = {
    # Claude Code 2.1.336: its MCP client is made as `new w4s({name:"claude-code",version:...})`.
    "claude-code": "claude-code",
    # Claude Desktop 18.35363.2 (app.asar): `var Mwn="claude-desktop-3p"`, the name of its
    # `new Ab({name:Mwn,version:u.app.getVersion()},{capabilities:...})` clients.
    "claude-desktop-3p": "claude-desktop",
    # Codex CLI 0.166.0 (the native binary): "codex-mcp-client", beside `make_rmcp_client`, and
    # "codex-mcp-client/0.166.0".
    "codex-mcp-client": "codex",
    # Cursor 3.23.12: out/vs/code/electron-utility/mcpProcess/mcpProcessMain.js makes
    # `new xE({name:"cursor-vscode",version:"1.0.0"},...)`; its workbench sends
    # `clientInfo:{name:l.nameLong,...}`, and product.json's nameLong is "Cursor".
    "cursor-vscode": "cursor",
    "cursor": "cursor",
    # Visual Studio Code 1.148.0: workbench.desktop.main.js sends `clientInfo:{name:l.nameLong,
    # version:l.version}`, and product.json's nameLong is "Visual Studio Code".
    "visual studio code": "vscode",
}


def mcp_client(name: str | None) -> str | None:
    """The event's `mcp_client`: `MCP_CLIENTS`' word for `name`, matched exactly after
    lowercasing; "other" for a name not in it; None when the client sent none."""
    if name is None:
        return None
    return MCP_CLIENTS.get(str(name).lower(), "other")


def container(environ: Mapping[str, str], root: str = "/") -> bool:
    """This process runs in a container, by the presence of a marker."""
    base = Path(root)
    return ("container" in environ or (base / ".dockerenv").exists()
            or (base / "run" / ".containerenv").exists())


# --------------------------------------------------------------------------- the /proc rule
def _read(path: Path) -> str | None:
    try:
        with open(path, encoding="ascii", errors="replace") as fh:
            return fh.read(1 << 20)
    except OSError:
        return None


def _default_v4(table: str) -> bool:
    """`/proc/net/route`: a destination and mask of zero, not on `lo`, not rejecting."""
    for line in table.splitlines()[1:]:
        fields = line.split()
        if len(fields) < 8:
            continue
        iface, dest, flags, mask = fields[0], fields[1], fields[3], fields[7]
        try:
            if int(dest, 16) or int(mask, 16) or int(flags, 16) & RTF_REJECT:
                continue
        except ValueError:
            continue
        if iface != "lo":
            return True
    return False


def _default_v6(table: str) -> bool:
    """`/proc/net/ipv6_route`: `::/0`, not on `lo`, not rejecting."""
    for line in table.splitlines():
        fields = line.split()
        if len(fields) < 10:
            continue
        dest, prefix, flags, iface = fields[0], fields[1], fields[8], fields[9]
        try:
            if int(dest, 16) or int(prefix, 16) or int(flags, 16) & RTF_REJECT:
                continue
        except ValueError:
            continue
        if iface != "lo":
            return True
    return False


def network_less(root: str = "/") -> bool | None:
    """True: no default route in either table (usage is off). False: a default route. None:
    neither table could be read, and the rule does not apply."""
    net = Path(root) / "proc" / "net"
    v4, v6 = _read(net / "route"), _read(net / "ipv6_route")
    if v4 is None and v6 is None:
        return None
    return not ((v4 is not None and _default_v4(v4)) or (v6 is not None and _default_v6(v6)))


# --------------------------------------------------------------------------- the platform
def os_name() -> str:
    """The event's `os`: the shared table's name, `windows`, or `other`."""
    name = platform_names.os_name()
    if name:
        return name
    return "windows" if platform.system().lower() == "windows" else "other"


def arch_name() -> str:
    """The event's `arch`: the shared table's name, or `other`."""
    return platform_names.arch_name() or "other"


def python() -> str:
    """The event's `python`: major.minor."""
    return f"{sys.version_info[0]}.{sys.version_info[1]}"
