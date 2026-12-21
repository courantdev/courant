"""The install route: which way Courant was put on this machine (TRD USE-6, the route part).

This is the one place the route is decided (the usage spec §8). The `route` field
of `courant.usage/1` is `current()`, and `courant doctor` maps `route()` to its own five words
(GATE-19). No other module tells the routes apart.

It reads local files and the environment only: this process's `sys` attributes, the environment,
the distribution's PEP 610 record and the installer's marker beside the binary. It imports the
standard library and the top-level `courant` package and nothing else, so a module near the
verdict path may import it (TST-5).
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Mapping, Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

from courant import DISTRIBUTION

#: The route vocabulary, in the order of `courant/data/schemas/usage.1.json`'s `route` enum
#: (tests/unit/test_usage_route.py holds them equal). `unknown` is said only when the reading
#: fails (`current()`); `route()` never answers it.
ROUTES = ("installer", "binary", "pipx", "uvx", "uv-tool", "pip", "source", "unknown")

#: The file `packaging/install.sh` writes beside the binary it installs, holding `installer`.
MARKER = ".courant-route"

#: What the installer writes in `MARKER`.
_INSTALLER_WORD = "installer"
#: At most this many bytes of the marker are read.
_MARKER_BYTES = 64


def direct_url() -> str | None:
    """The distribution's `direct_url.json` (PEP 610), which says an editable install."""
    from importlib import metadata

    try:
        return metadata.distribution(DISTRIBUTION).read_text("direct_url.json")
    except metadata.PackageNotFoundError:
        return None


def editable_url(direct_url: str | None) -> dict[str, Any] | None:
    """The parsed PEP 610 record when it says an editable install, else None."""
    try:
        url = json.loads(direct_url) if direct_url else {}
    except ValueError:
        return None
    if isinstance(url, dict) and isinstance(url.get("dir_info"), dict) \
            and url["dir_info"].get("editable"):
        return url
    return None


def under(prefix: str, root: str | None) -> bool:
    """Whether `prefix` lies under `root` (False when there is no root)."""
    if not root:
        return False
    root = os.path.abspath(os.path.expanduser(root))
    try:
        return os.path.commonpath([os.path.abspath(prefix), root]) == root
    except ValueError:                                  # different drives
        return False


def follows(parts: Sequence[str], first: str, seconds: tuple[str, ...]) -> bool:
    """Whether a path part `first` is directly followed by one of `seconds`."""
    return any(a == first and b in seconds for a, b in pairwise(parts))


def route(*, frozen: bool, marker: str | None, prefix: str, base_prefix: str,
          direct_url: str | None, env: Mapping[str, str]) -> str:
    """The route that put Courant here, from explicit inputs; never `unknown`.

    Spec §8's table: the single-file binary is `installer` when the installer's marker says so and
    `binary` otherwise; an editable install is `source` (read before the prefix rules); then
    `pipx`, `uv-tool` and `uvx` by the prefix's shape or their home directories; anything else is
    `pip`. `base_prefix` is part of the reading: it tells a virtual environment from a Python that
    is not one, which doctor's mark says and the route does not.
    """
    del base_prefix                                     # both are `pip` to the route
    if frozen:
        return "installer" if marker is not None and marker.strip() == _INSTALLER_WORD \
            else "binary"
    if editable_url(direct_url) is not None:
        return "source"
    parts = Path(prefix).parts
    pipx_home = env.get("PIPX_HOME")
    if follows(parts, "pipx", ("venvs",)) or \
            under(prefix, os.path.join(pipx_home, "venvs") if pipx_home else None):
        return "pipx"
    if follows(parts, "uv", ("tools",)) or under(prefix, env.get("UV_TOOL_DIR")):
        return "uv-tool"
    if follows(parts, "uv", ("archive-v0",)):
        return "uvx"
    return "pip"


def read_marker(executable: str | os.PathLike[str]) -> str | None:
    """The installer's marker beside the real file of `executable` (a symlink is followed), at
    most 64 bytes of it, decoded; None when it is absent or cannot be read."""
    try:
        path = Path(executable).resolve().parent / MARKER
        with open(path, "rb") as f:
            return f.read(_MARKER_BYTES).decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def inputs() -> dict[str, Any]:
    """`route()`'s inputs for this process. The marker is read only for the packaged binary."""
    frozen = bool(getattr(sys, "frozen", False))
    return {
        "frozen": frozen,
        "marker": read_marker(sys.executable) if frozen else None,
        "prefix": os.fspath(sys.prefix),
        "base_prefix": os.fspath(sys.base_prefix),
        "direct_url": direct_url(),
        "env": os.environ,
    }


def current() -> str:
    """This process's route; `unknown` if reading or deciding it raised. Never raises."""
    try:
        return route(**inputs())
    except Exception:                                   # noqa: BLE001 - the route is never fatal
        return "unknown"
