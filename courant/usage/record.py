"""The command line's recorder: one validated event per command, after its exit code is fixed
(TRD USE-1 to USE-6; the usage spec §3 to §6; T-USAGE-RECORD).

`courant/cli/main.py`'s outer call resolves the command and the option names through click and
calls `after_command` once, with the process's real exit code. In order:

1. `decide` says whether usage is on, which switch decided, and the install id it would use. It
   is the one place that decides this; `courant usage status` prints what it returns. In order:
   an environment switch off (`COURANT_TELEMETRY`, `DO_NOT_TRACK`) stops before any file; a
   Linux machine with no default route (`environment.network_less`, reading `/proc/net` under
   `PROC_ROOT` or the `proc_root` given); no home and no XDG variable; `usage.json` is read
   once and `"enabled": false` stops; a config directory that could not be created or written,
   or is not private to this user (`courant.paths.private`); the same of the spool's
   directory; a `usage.json` that cannot be read; no lock can be taken (`state.can_lock`: no
   `fcntl`, or `flock` failing on an existing lock file for a reason that is not contention, as
   on NFS without lockd), since the recorder then records nothing. A stored id is used only if it
   is 32 lowercase hex (C3). `decide` creates nothing. `switched_off` is the part of that rule that
   says a person or a file switched usage off (an environment switch, `"enabled": false`, a
   `usage.json` that cannot be read), with no network, home-less or writability condition;
   `decide` shares it through `_file_switch`, and the sender's re-check and put-back ask it
   (T-USAGE-PUTBACK-FLOCK), so a lost route or an unwritable directory never drops taken events.
2. Outside CI the config directory is then created (0700), `usage.lock` is taken (at most
   `state.RECORD_WAIT`, shared with the spool's lock), and `decide` is called again under it:
   from then on only that second answer is used, so a `courant usage off` that landed meanwhile
   stays off and parallel first runs keep one install id (T-USAGE-HARDEN H1). In CI no lock is
   taken in the config directory, it need only be creatable, and no id is kept.
3. The event is built, checked against the packaged schema and the 1,024-byte limit
   (`validate.problems`), and spooled under `usage/spool.lock` through `state.add`, which keeps
   the spool within its one bound (`state.bound`) and always keeps the new event. Spooling
   succeeds or raises; a new install id is written only after its event was spooled, so a
   failed spool leaves no id.
4. The notice is printed on stderr, after the command's own output: by the first recorded
   command of an install id (its day is then written to `usage.json`, under the same lock), and
   in CI by every run that records.

A lock that cannot be had within the wait, or one that cannot be taken at all (`NO_LOCK`, or
`state.NoLock` raised by a first run before any lock file exists), records nothing.

It returns whether a send may be considered from this run: never from the run that showed a
person the notice (decision 7), always in CI, and never when nothing was spooled. Nothing is sent
here (T-USAGE-SEND). Every exception inside is dropped: the command's exit code, stdout and files
are the same with usage on and off (USE-5).

The Action's Verify step records through the same steps (T-USAGE-ACTION): where
`environment.surface` says `action` (its `COURANT_SURFACE`, under GitHub Actions only), the event
has `surface` "action" and `repo`, `environment.repo`'s hash of the repository's numeric id; no
notice is shown and False is returned, so no sender starts. The Action's "Usage counts" step sends
through `courant usage flush`, which prints the Action's notice.

The MCP server records through the same steps (T-USAGE-MCP): `note` spools one event per tool
call with `surface` "mcp", `exit_code` null, the result's verdict word and the client's name
mapped by `environment.mcp_client`, and shows no notice and writes no notice day (its stderr is a
client's log, review finding D). `serving` is the one rule for a server's start: whether it
writes the start-up line, and whether a send may come from that start (decision 7). Neither
sends or starts anything; `courant.usage.entry` starts the sender before serving.

The recorder reads no case, verdict, report or pack, and imports no case reader.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

import courant
from courant import install_route
from courant.usage import environment, notice, state, validate

SCHEMA = "courant.usage/1"
SURFACE = "cli"

#: Why usage is off, besides `environment.TELEMETRY`, `environment.DO_NOT_TRACK` and
#: `environment.USAGE_OFF`, as `Decision.why` names it.
NETWORK_LESS = "network-less"
NO_HOME = "no home"
UNWRITABLE = "unwritable"
SPOOL_UNWRITABLE = "spool unwritable"
UNREADABLE = "unreadable"
NO_LOCK = "no lock"

#: The root under which the `/proc` rule reads `proc/net/route` and `proc/net/ipv6_route`: the
#: machine's own `/`. The one seam of C5: `decide` and `after_command` take `proc_root`, and with
#: none given read this.
PROC_ROOT = "/"


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def new_id() -> str:
    """16 random bytes as 32 lowercase hex."""
    return os.urandom(16).hex()


def event(command: str, options: Iterable[str], exit_code: int | None,
          environ: Mapping[str, str], *, install: str | None = None, surface: str = SURFACE,
          verdict: str | None = None, mcp_client: str | None = None,
          repo: str | None = None) -> dict[str, Any]:
    """One `courant.usage/1` event, every field set by construction: the command line's by
    default; the MCP server's with `surface="mcp"`, `exit_code` None, the result's `verdict` word
    and the client's `mcp_client` word (T-USAGE-MCP); the Action's with `surface="action"` and
    `repo`, `environment.repo`'s hash or None (T-USAGE-ACTION)."""
    return {
        "schema": SCHEMA,
        "event": new_id(),
        "install": install,
        "day": _today(),
        "version": courant.__version__,
        "surface": surface,
        "route": install_route.current(),
        "command": command,
        "options": sorted(set(options)),
        "exit_code": exit_code,
        "verdict": verdict,
        "os": environment.os_name(),
        "arch": environment.arch_name(),
        "python": environment.python(),
        "ci": environment.ci(environ),
        "container": environment.container(environ),
        "repo": repo,
        "mcp_client": mcp_client,
    }


def after_command(command: str, options: Iterable[str], exit_code: int,
                  environ: Mapping[str, str] | None = None,
                  stream: TextIO | None = None, *, proc_root: str | None = None) -> bool:
    """Record one command; True if a send may be considered from this run. Never raises. A run
    of the Action's Verify step (`environment.surface` is `ACTION`) records `surface: "action"`
    and `repo`, shows no notice and returns False: the Action's own Usage counts step sends and
    prints its notice (T-USAGE-ACTION C1 to C3)."""
    try:
        environ = os.environ if environ is None else environ
        fields: dict[str, Any] = {"command": command, "options": list(options),
                                  "exit_code": exit_code}
        if environment.surface(environ) == environment.ACTION:
            fields.update(surface=environment.ACTION, repo=environment.repo(environ))
            return _record(fields, environ, None, proc_root, shows_notice=False)
        return _record(fields, environ, sys.stderr if stream is None else stream, proc_root)
    except BaseException:                   # noqa: BLE001 - a recorder's failure, a Ctrl-C in its
        # lock poll included, is dropped (USE-5): the command's own exit leaves unchanged
        return False


#: The MCP surface's name in an event (spec §3.1).
MCP_SURFACE = "mcp"


def note(tool: str, argument_names: Iterable[str], verdict: str | None, client: str | None,
         environ: Mapping[str, str] | None = None) -> None:
    """Record one MCP tool call (T-USAGE-MCP C1): the tool's name, the names of the declared
    parameters the request carried, the result's verdict word (or "error", or None) and the
    client's `clientInfo.name`, mapped by `environment.mcp_client`. The install id, the locks,
    the bound and the off rules are the command line's (`_record`), but no notice is shown and no
    notice day is written: the server's stderr is a client's log, not a person (finding D). It
    prints nothing, starts nothing, returns nothing, and never raises (USE-5)."""
    try:
        environ = os.environ if environ is None else environ
        _record({"command": tool, "options": list(argument_names), "exit_code": None,
                 "surface": MCP_SURFACE, "verdict": verdict,
                 "mcp_client": environment.mcp_client(client)},
                environ, None, None, shows_notice=False)
    except BaseException:                   # noqa: BLE001 - a recorder's failure, a Ctrl-C in its
        # lock poll included, is dropped (USE-5): the tool's result leaves unchanged
        return


@dataclass(frozen=True)
class Serving:
    """What a start of the MCP server does about usage (T-USAGE-MCP C3, C4; decision 7)."""
    #: Write the start-up line (`notice.CLI_NOTICE`) on stderr: usage on, and in CI or the
    #: install id was not shown the notice by a person's command.
    line: bool = False
    #: A send may come from this start: usage on, and in CI or the install id was shown it.
    may_send: bool = False


def serving(environ: Mapping[str, str] | None = None, *, proc_root: str | None = None
            ) -> Serving:
    """The one place the MCP start-up rule lives: one read through `decide`, which creates
    nothing. Never raises; usage off (or any failure) is `Serving()`, nothing shown or sent."""
    try:
        found = decide(os.environ if environ is None else environ, proc_root=proc_root)
        if not found.on:
            return Serving()
        shown = found.install is not None and bool(found.doc.get("notice"))
        return Serving(line=found.in_ci or not shown, may_send=found.in_ci or shown)
    except BaseException:                   # noqa: BLE001 - serving is never changed by usage,
        # not even by a Ctrl-C in the recorder's lock poll (USE-5)
        return Serving()


def is_id(value: object) -> bool:
    """An install id the recorder uses: 32 lowercase hex (C3). Anything else is replaced."""
    return (isinstance(value, str) and len(value) == 32
            and all(c in "0123456789abcdef" for c in value))


@dataclass(frozen=True)
class Decision:
    """Whether usage is on for this process, and why not."""
    on: bool
    #: The switch or condition that turned it off, None when on.
    why: str | None = None
    in_ci: bool = False
    #: The stored install id the recorder would use (None: none yet, a rejected one, or in CI).
    install: str | None = None
    #: `usage.json`'s content as read ({} when there is none or it was not read).
    doc: dict[str, Any] = field(default_factory=dict)
    #: Why `usage.json` could not be read (the exception's class name), or None.
    unreadable: str | None = None
    state: Path | None = None
    spool: Path | None = None


def decide(environ: Mapping[str, str], *, look: bool = False,
           proc_root: str | None = None) -> Decision:
    """Whether a command run in `environ` records, which switch decided, and the id it would use.
    Creates nothing. The recorder stops at an environment switch before any file is read; `look`
    (for `courant usage status`) reads `usage.json` all the same so that the stored id can be
    shown beside the switch, and decides nothing differently. The `/proc` rule reads under
    `proc_root`, else `PROC_ROOT`."""
    in_ci = environment.ci(environ) is not None
    path, spool = state.state_file(), state.spool_file()

    def off(why: str, doc: dict[str, Any] | None = None, unreadable: str | None = None
            ) -> Decision:
        if doc is None and look and path is not None:
            doc, unreadable = _read(path)
        doc = doc or {}
        install = doc.get("install") if not in_ci and is_id(doc.get("install")) else None
        return Decision(False, why, in_ci, install, doc, unreadable, path, spool)

    found = environment.env_switch(environ)
    if found:
        return off(found)
    if environment.network_less(PROC_ROOT if proc_root is None else proc_root) is True:
        return off(NETWORK_LESS)
    if path is None or spool is None:
        return off(NO_HOME)
    why, doc, unreadable = _file_switch(environ, path)
    if why:
        return off(why, doc, unreadable)
    if not state.writable_config(create=False):
        return off(UNWRITABLE, doc, unreadable)
    if not state.writable_spool(create=False):
        return off(SPOOL_UNWRITABLE, doc, unreadable)
    if unreadable:
        return off(UNREADABLE, doc, unreadable)
    if not state.can_lock():                # the recorder could record nothing
        return off(NO_LOCK, doc, unreadable)
    install = doc.get("install") if not in_ci and is_id(doc.get("install")) else None
    return Decision(True, None, in_ci, install, doc, None, path, spool)


def switched_off(environ: Mapping[str, str]) -> str | None:
    """The switch with which a person or a file turned usage off, or None: an environment
    switch (no file is read), else, with a fresh read of `usage.json`, `"enabled": false`
    (`environment.USAGE_OFF`) or a file that cannot be read (`UNREADABLE`). A machine with no
    route, no home or an unwritable directory is not switched off by this rule; `decide` adds
    those conditions. Creates nothing."""
    found = environment.env_switch(environ)
    if found:
        return found
    path = state.state_file()
    if path is None:
        return None
    why, _, unreadable = _file_switch(environ, path)
    if why:
        return why
    return UNREADABLE if unreadable else None


def _file_switch(environ: Mapping[str, str], path: Path
                 ) -> tuple[str | None, dict[str, Any], str | None]:
    """(the switch that turned usage off or None, `usage.json`'s content or {}, why it could
    not be read or None), from one fresh read of `path` through `environment.switches`."""
    doc, unreadable = _read(path)
    on, why = environment.switches(environ, doc)
    return (None if on else why or environment.USAGE_OFF), doc, unreadable


def _read(path: Path) -> tuple[dict[str, Any], str | None]:
    """(`usage.json`'s content or {}, why it could not be read or None)."""
    try:
        return state.read(path) or {}, None
    except (OSError, state.StateError) as exc:
        return {}, exc.__class__.__name__


def _record(fields: dict[str, Any], environ: Mapping[str, str], stream: TextIO | None,
            proc_root: str | None, *, shows_notice: bool = True) -> bool:
    first = decide(environ, proc_root=proc_root)       # unlocked: an "off" run writes nothing
    if not first.on or first.state is None or first.spool is None:
        return False                                   # NO_LOCK included: nothing is recorded
    end = time.monotonic() + state.RECORD_WAIT
    if first.in_ci:                                    # no id: the config directory is untouched
        return _spool(first, fields, environ, stream, end, shows_notice)
    lock = state.state_lock_file()
    if lock is None or not state.writable_config(create=True):
        return False
    with state.locked(lock, state.RECORD_WAIT):
        found = decide(environ, proc_root=proc_root)   # re-read under the lock; used from here on
        if not found.on or found.state is None or found.spool is None or found.in_ci:
            return False
        return _spool(found, fields, environ, stream, end, shows_notice)


def _spool(found: Decision, fields: dict[str, Any], environ: Mapping[str, str],
           stream: TextIO | None, end: float, shows_notice: bool) -> bool:
    """Spool this run's event (`fields` are `event`'s arguments), then write a fresh id and,
    where this surface shows it (`shows_notice`; the MCP server's tool calls do not), show the
    notice (outside CI, under `usage.lock`, which the caller holds)."""
    path, spool, in_ci, doc = found.state, found.spool, found.in_ci, dict(found.doc)
    if path is None or spool is None:
        return False

    install, fresh = None, False
    if not in_ci:
        install = found.install
        if install is None:
            install, fresh = new_id(), True
            doc = {**doc, "install": install, "created": _today()}
            doc.pop("notice", None)

    record = event(environ=environ, install=install, **fields)
    if validate.problems(record):
        return False
    with state.spool_locked(max(end - time.monotonic(), 0.0)):
        state.add(spool, [validate.compact(record)], datetime.now(UTC))
    if fresh:                               # kept only once its event is in the spool
        state.write(path, doc)

    if not shows_notice or stream is None:  # the MCP server, the Action: no notice, no day
        return False
    if in_ci:
        notice.show(stream)
        return True
    if doc.get("notice"):
        return True
    if notice.show(stream):                 # the day is consent: kept only if the line was written
        state.write(path, {**doc, "notice": _today()})
    return False
