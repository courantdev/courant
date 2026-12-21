"""Courant's per-user directories, decided in one place (T-USAGE-RECORD; TRD USE-3, GATE-11).

- `config_dir()`: `$XDG_CONFIG_HOME/courant`, else `~/.config/courant`. The verdict cache's key
  (`key_file` in courant/verify/cache.py) and the usage file (`courant.usage.state`) live here.
- `cache_root()`: `$XDG_CACHE_HOME/courant`, else `~/.cache/courant`. The verdict cache
  (`cache.default_dir`, `verdicts/`) and the usage spool (`usage/spool.jsonl`) live under it.
- `private(path, directory=...)`: owned by this user and closed to everyone else.

The rule is the same on every platform (Windows is not a supported one). An empty variable is an
unset one, and so is a relative one (the XDG Base Directory spec: "If an implementation
encounters a relative path in any of these variables it should consider the path invalid and
ignore it"). With `strict=True` a directory is None when neither its variable nor `HOME` is set:
the usage recorder never falls back to a password-database home, a temporary or a shared
directory (the usage spec §4).

This module is no other module's reader of these variables (tests/unit/test_usage_install_id.py).
It imports the standard library only, because the verdict path imports it (TST-5).
"""

from __future__ import annotations

import os
import stat
from pathlib import Path


def _under(value: str | None, fallback: str, *, strict: bool) -> Path | None:
    """`value`/courant, else `~/<fallback>`/courant; None if `strict` and `HOME` is unset. A
    relative `value` is ignored, as an unset one."""
    if value and os.path.isabs(value):
        return Path(value) / "courant"
    if strict and not os.environ.get("HOME"):
        return None
    return Path.home() / fallback / "courant"


def config_dir(*, strict: bool = False) -> Path | None:
    """Courant's per-user config directory (the parent of the verdict cache's key)."""
    return _under(os.environ.get("XDG_CONFIG_HOME"), ".config", strict=strict)


def cache_root(*, strict: bool = False) -> Path | None:
    """Courant's per-user cache root (the verdict cache and the usage spool sit under it)."""
    return _under(os.environ.get("XDG_CACHE_HOME"), ".cache", strict=strict)


def private(path: Path, *, directory: bool) -> bool:
    """Owned by this user and closed to everyone else (a directory: exactly 0700)."""
    try:
        st = path.lstat()
    except OSError:
        return False
    if directory and not stat.S_ISDIR(st.st_mode):
        return False
    if not directory and not stat.S_ISREG(st.st_mode):
        return False
    if hasattr(os, "getuid") and st.st_uid != os.getuid():
        return False
    mode = stat.S_IMODE(st.st_mode)
    return mode == 0o700 if directory else (mode & 0o077) == 0
