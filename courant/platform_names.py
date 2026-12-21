"""The platform's `os` and `arch` names, in one table (T-USAGE-RECORD, the work order's §6).

`courant update` names its release asset from them (`update.target_triple`), and the usage
event's `os` and `arch` fields come from them (`courant.usage.environment`). A name the tables
do not hold is None here; each caller says what None means to it. Standard library only.
"""

from __future__ import annotations

import platform

#: `platform.system().lower()` to Courant's name, for the systems a release ships for.
OS = {"linux": "linux", "darwin": "darwin"}
#: `platform.machine().lower()` to Courant's name.
ARCH = {"x86_64": "x86_64", "amd64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}


def os_name(system: str | None = None) -> str | None:
    """This machine's (or `system`'s) name in `OS`, or None."""
    return OS.get((platform.system() if system is None else system).lower())


def arch_name(machine: str | None = None) -> str | None:
    """This machine's (or `machine`'s) name in `ARCH`, or None."""
    return ARCH.get((platform.machine() if machine is None else machine).lower())
