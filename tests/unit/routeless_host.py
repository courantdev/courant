"""A pytest plugin that makes this host look like a Linux machine with no default route (T-USAGE-RECORD
C5, TRD USE-4), for `tests/unit/test_usage_tests_hermetic.py` (T-REL-REVIEW-1-0-2 X8, C2/C6).

Loaded with `-p tests.unit.routeless_host` in a pytest child of its own. Only the host's own
`/proc/net/route` and `/proc/net/ipv6_route` are moved: an open of either path, by that exact
name, reads F1's real `--network none` capture (`tests/fixtures/usage/proc-net/none/`) instead.
A seam that points the recorder at another root (`record.PROC_ROOT`, `proc_root`) is untouched,
so a test that routes its children through the seam still sees the route its seam names.

It applies in the pytest process, before any test module is imported (so `usage_sink`'s
`needs_route` is decided on a route-less host), and in every guarded child of
`tests/unit/test_offline_surfaces.py`, whose `sitecustomize` (`GUARD`) gains the same redirect.
Nothing here touches the network or the real home.
"""

from __future__ import annotations

import builtins
import os
from pathlib import Path

_NONE = Path(__file__).resolve().parents[1] / "fixtures" / "usage" / "proc-net" / "none"
HOST = {"/proc/net/route": str(_NONE / "route"),
        "/proc/net/ipv6_route": str(_NONE / "ipv6_route")}

#: The same redirect as source, appended to a guarded child's `sitecustomize`.
SNIPPET = f'''
# --- tests/unit/routeless_host.py: this host has no default route (simulated) ---
import builtins as _rl_builtins, os as _rl_os
_RL_HOST = {HOST!r}
_rl_open = _rl_builtins.open
def _rl_routeless_open(file, *args, **kwargs):
    try:
        key = _rl_os.fspath(file)
    except TypeError:
        key = None
    if isinstance(key, str) and key in _RL_HOST:
        file = _RL_HOST[key]
    return _rl_open(file, *args, **kwargs)
_rl_builtins.open = _rl_routeless_open
'''

_open = builtins.open


def _routeless_open(file, *args, **kwargs):
    try:
        key = os.fspath(file)
    except TypeError:
        key = None
    if isinstance(key, str) and key in HOST:
        file = HOST[key]
    return _open(file, *args, **kwargs)


builtins.open = _routeless_open


def pytest_runtest_setup(item):
    module = getattr(item, "module", None)
    guard = getattr(module, "GUARD", None)
    if isinstance(guard, str) and SNIPPET not in guard:
        module.GUARD = guard + SNIPPET
