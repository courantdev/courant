"""`courant usage`: see and change what Courant records about its own use (TRD USE-2, USE-3;
the usage spec §4, §6.1; S's decision 12; T-USAGE-RECORD criterion C4).

`status` (and bare `courant usage`) says whether usage is on or off and which switch decided, the
install id, and how many events are spooled. `show` prints the spooled events as stored. `off`
writes `"enabled": false` to `usage.json` and deletes the spool; `on` removes it; `reset` deletes
the install id, the notice day and the spool, and keeps an `off`. None of them records an event or
prints the notice, and `status` and `show` create no file. The events a running sender has taken
(its outbox, T-USAGE-SEND) are counted and shown with the spool, and `off` and `reset` delete them
and `last_attempt` too, so no event is put back. `off`, `on` and `reset` change `usage.json` only
under `usage.lock`, after a fresh read, and delete the spool and the outbox only under
`usage/spool.lock`, each waited for at most `state.SWITCH_WAIT` (a lock held longer exits 4 with
one line); where no lock can be taken (`state.NoLock`: no `fcntl`, or `flock` itself failing, as
on NFS without lockd) they write without it, since the recorder and the sender then write nothing
(T-USAGE-PUTBACK-FLOCK); `status` and `show` take no lock (T-USAGE-HARDEN H1, H2).

`courant usage flush`, which sends the spooled events, is its own module
(`courant/cli/commands/usage_flush.py`): these subcommands send nothing, and this module stays on
the verdict path's lint.
"""

from __future__ import annotations

import contextlib
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import typer

from courant.cli import exits
from courant.usage import environment, record, state, validate


def _help() -> str:
    """The group's help. The fields it names are the packaged schema's (`validate.fields`), so
    the help cannot fall behind the event (the usage spec §3)."""
    try:
        names = ", ".join(validate.fields())
    except (OSError, ValueError, KeyError):
        names = "see docs/NETWORK.md"
    return ("What Courant records about its own use: one event per recorded command, with the "
            f"fields {names}. What each holds, and why: docs/NETWORK.md. Never a file, a path or "
            "a value. These subcommands read and change the local usage file and spool; they "
            "record nothing; `flush` sends the spooled events.")


app = typer.Typer(help=_help(), invoke_without_command=True)


def _read_state() -> tuple[dict | None, str | None]:
    """(`usage.json`'s content or None, why it could not be read or None)."""
    path = state.state_file()
    if path is None:
        return None, None
    try:
        return state.read(path), None
    except (OSError, state.StateError) as exc:
        return None, f"{state.STATE_NAME} could not be read ({exc.__class__.__name__})"


def _count(spool: bytes) -> int:
    return sum(1 for line in spool.splitlines() if line.strip())


def _pending() -> bytes:
    """The events not yet sent, as stored: those a running sender has taken (the outbox), then
    the spool's."""
    return state.spooled(state.outbox_file()) + state.spooled(state.spool_file())


@contextlib.contextmanager
def _held(lock: Path | None) -> Iterator[None]:
    """`lock` held (`state.locked`, at most `state.SWITCH_WAIT`; `state.Busy` past it). Where no
    lock can be taken (`state.NoLock` on entry: no `fcntl`, or `flock` itself fails) the recorder
    and the sender write nothing, so the body runs without the lock. A `NoLock` raised inside the
    body is not caught here."""
    with contextlib.ExitStack() as stack:
        if lock is not None:
            try:
                stack.enter_context(state.locked(lock, state.SWITCH_WAIT))
            except state.NoLock:
                pass
        yield


def _forget(*, last_attempt: bool) -> None:
    """Delete the spool and the outbox (and `last_attempt`), under `usage/spool.lock`: a running
    sender then puts nothing back (T-USAGE-SEND C8, T-USAGE-HARDEN H2). With no `usage/`
    directory there is nothing to delete and no sender."""
    lock = state.spool_lock_file()
    if lock is None or not os.path.lexists(lock.parent):
        return
    found = [state.spool_file(), state.outbox_file()]
    if last_attempt:
        found.append(state.last_attempt_file())
    with _held(lock):
        for path in found:
            if path is not None:
                state.delete(path)


def _fail(command: str, exc: OSError) -> typer.Exit:
    """The usage file could not be written: one line, and exit 4, as any command that could not
    do its work (`courant/cli/exits.py`, the rows every command has)."""
    print(f"courant usage {command}: the usage file could not be written "
          f"({exc.strerror or exc.__class__.__name__})", file=sys.stderr)
    return typer.Exit(exits.INTERNAL)


@app.callback()
def _group(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        status()


#: `courant usage status`'s words for each reason `record.decide` gives.
_WHY = {
    environment.USAGE_OFF: "`courant usage off` was run",
    record.NO_HOME: "there is no home directory to keep the usage file in",
    record.NETWORK_LESS: "this machine has no network route",
    record.UNWRITABLE: ("the config directory cannot be created or written, or is not "
                        "private to this user"),
    record.SPOOL_UNWRITABLE: ("the usage spool's directory cannot be created or written, or is "
                              "not private to this user"),
    record.NO_LOCK: ("no file lock can be taken here (no fcntl, or flock fails, as on NFS "
                     "without lockd), so nothing is recorded"),
}


def _describe(found: record.Decision) -> str:
    """The one decision (`record.decide`) in words: "on", or "off: <which switch>". `status` and
    `on` both say it this way, so neither tells a person usage is on while nothing is recorded."""
    if found.on:
        return "on"
    if found.why == record.UNREADABLE:
        return (f"off: {state.STATE_NAME} could not be read ({found.unreadable}): nothing is "
                "recorded, and `courant usage reset` rewrites it with usage off")
    if found.why in _WHY:
        return f"off: {_WHY[found.why]}"
    return f"off: {found.why} is set in the environment"


@app.command()
def status() -> None:
    """Whether usage is on or off and which switch decided, the install id, and the number of
    events spooled: what the recorder (`courant.usage.record.decide`) would do now. Creates
    nothing."""
    found = record.decide(os.environ, look=True)
    if found.in_ci:
        ident = "none (in CI no install id is kept)"
    else:
        ident = found.install or "none yet"
    spooled = _count(_pending())
    print(f"usage: {_describe(found)}")
    print(f"install id: {ident}")
    print(f"events spooled: {spooled}")


@app.command()
def show() -> None:
    """Print the spooled events exactly as stored, one JSON line each (those a running sender
    has taken first)."""
    data = _pending()
    if data:
        sys.stdout.write(data.decode("utf-8", errors="replace"))
        sys.stdout.flush()


@app.command()
def off() -> None:
    """Turn usage off for this user, and delete the events not yet sent."""
    path = state.state_file()
    if path is None:
        print("usage: off (there is no home directory; nothing is recorded)")
        return
    try:
        with _held(state.state_lock_file()):
            doc, _ = _read_state()
            state.write(path, {**(doc or {}), "enabled": False})
            _forget(last_attempt=True)
    except OSError as exc:
        raise _fail("off", exc) from None
    print("usage: off; the spooled events were deleted")


@app.command()
def on() -> None:
    """Undo `courant usage off`, then say whether usage is now on, as `status` does: an
    environment switch, or anything else that keeps the recorder off, still wins over it."""
    path = state.state_file()
    doc, _ = _read_state()
    if path is not None and doc is not None and "enabled" in doc:
        try:
            with _held(state.state_lock_file()):
                doc, _ = _read_state()                 # re-read under the lock
                if doc is not None and "enabled" in doc:
                    rest = {k: v for k, v in doc.items() if k != "enabled"}
                    if rest:
                        state.write(path, rest)
                    else:
                        state.delete(path)
        except OSError as exc:
            raise _fail("on", exc) from None
    print(f"usage: {_describe(record.decide(os.environ))}")


@app.command()
def reset() -> None:
    """Delete the install id, the day the notice was shown and the spooled events. The next
    recorded command makes a new id and shows the notice again. An off stays off, and so does a
    usage.json that cannot be read: it is rewritten with usage off."""
    path = state.state_file()
    # With no config directory there is no usage.json to change, and no lock is made there.
    lock = state.state_lock_file() if path is not None and os.path.lexists(path.parent) else None
    try:
        with _held(lock):
            doc, unreadable = _read_state()            # read under the lock
            if path is not None:
                if unreadable or (doc is not None and doc.get("enabled") is False):
                    state.write(path, {"enabled": False})
                elif doc is not None:
                    state.delete(path)
            _forget(last_attempt=True)
    except OSError as exc:
        raise _fail("reset", exc) from None
    if path is not None and unreadable:
        print(f"usage: off ({state.STATE_NAME} could not be read, so it was rewritten with usage "
              "off); the install id and the spooled events were deleted. `courant usage on` "
              "turns it on.")
    else:
        print("usage: the install id and the spooled events were deleted")
