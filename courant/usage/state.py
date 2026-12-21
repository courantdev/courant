"""The recorder's two files (TRD USE-3; the usage spec §4; T-USAGE-RECORD C3).

- `usage.json`, in `courant.paths.config_dir()` beside the verdict cache's key: the install id
  (`install`), the day it was made (`created`), the day the notice was shown (`notice`) and
  `enabled: false` after `courant usage off`. Written whole and atomically (a private temporary
  file, then a rename), mode 0600, in a 0700 directory. No path is ever written into it.
- The spool, `usage/spool.jsonl` under `courant.paths.cache_root()`: one validated event per line,
  mode 0600, under 0700 directories. `add` appends a line with a single `os.write` on an
  `O_APPEND` descriptor, or, when the spool and the new lines would break the bound, rewrites it
  atomically through `bound`. The new event is always kept.
- Beside the spool, the sender's three files (T-USAGE-SEND): the outbox `usage/sending.jsonl`,
  `usage/last_attempt` (the UTC day and hour a sender was last started) and the lock
  `usage/send.lock`. Their paths are decided here; `courant.usage.send` writes them.

Two locks (T-USAGE-HARDEN H1, H2), each an `flock` on a file that is never deleted, taken by
`locked` with a bounded, polled wait (`RECORD_WAIT` for the recorder, `SWITCH_WAIT` for `courant
usage off`, `on`, `reset` and the sender): `usage.lock` beside `usage.json`, under which every
write of `usage.json` happens after a fresh read; and `usage/spool.lock` beside the spool, under
which every change to the spool and the outbox happens. A process that holds both takes
`usage.lock` first. Where no lock can be taken (no `fcntl`, or `flock` itself failing for a
reason that is not contention, as on NFS without lockd) `locked` raises `NoLock`: the recorder and
the sender then do nothing, and only `courant usage off`, `on` and `reset` write without the lock
(T-USAGE-PUTBACK-FLOCK). The spool's one bound is `bound`, with `SPOOL_LIMIT`, `KEEP_EVENTS` and
`KEEP_DAYS`: the recorder applies it through `add`, and the sender through `bound` itself.

Neither is ever in a case or the working directory, and there is no fallback location: with no
home and no XDG variable, or a config directory that cannot be created or written, there is no
state (`config_dir()` is None, `writable_config` False) and nothing is recorded.

The config directory and the spool's directory (`usage/`) are used only when
`courant.paths.private` holds for them: owned by this user, exactly 0700, not a symlink. A missing
one is created 0700; an existing one that is shared, another user's or a link is refused, never
repaired (`writable_config`, `writable_spool`, `make_private_dir`). The spool, the lock files and
the temporary files are opened with `O_NOFOLLOW`, so a symlink planted in their place is not
followed.

`delete` removes a file only in such a private directory.

Standard library and `courant.paths` only.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from courant import paths

STATE_NAME = "usage.json"
#: Not following a symlink in the last component, where the platform has the flag.
NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
SPOOL_PARTS = ("usage", "spool.jsonl")
#: The sender's files beside the spool (T-USAGE-SEND C1, C4): the outbox a running sender sends
#: from, the UTC day and hour of the last attempt (`YYYY-MM-DDTHH`), and the lock that holds the
#: running sender's pid. This is the one place those paths are decided.
OUTBOX_PARTS = ("usage", "sending.jsonl")
LAST_ATTEMPT_PARTS = ("usage", "last_attempt")
LOCK_PARTS = ("usage", "send.lock")
#: The lock under which the spool and the outbox change (T-USAGE-HARDEN H2), and the lock beside
#: `usage.json` under which it changes (H1). Neither file is ever deleted.
SPOOL_LOCK_PARTS = ("usage", "spool.lock")
STATE_LOCK_NAME = "usage.lock"
#: The longest a lock is waited for, polled every `LOCK_POLL` seconds: the recorder's wait (so a
#: command is never held longer, USE-5), and the wait of `courant usage off`, `on`, `reset` and
#: the sender.
RECORD_WAIT = 2.0
SWITCH_WAIT = 5.0
LOCK_POLL = 0.02
#: The keys `usage.json` holds. `last_attempt` is kept beside the spool (`LAST_ATTEMPT_PARTS`),
#: never here, so the sender never writes `usage.json`.
KEYS = ("install", "created", "notice", "enabled")
#: The spool's bound (TRD USE-7; T-USAGE-HARDEN H5), applied by `bound` and nowhere else: at most
#: this many bytes, at most this many events, none older than this many days.
SPOOL_LIMIT = 1 << 20
KEEP_EVENTS = 1000
KEEP_DAYS = 30


class StateError(ValueError):
    """`usage.json` exists and is not UTF-8 or not a JSON object."""


class Busy(OSError):
    """A lock was not had within its wait: another process holds it."""


class NoLock(Exception):
    """No lock can be taken here: no `fcntl`, or `flock` itself fails for a reason that is not
    contention (ENOLCK, ENOSYS, EOPNOTSUPP, EINVAL, ...)."""


def config_dir() -> Path | None:
    """Where `usage.json` lives; None with no home and no `XDG_CONFIG_HOME`."""
    return paths.config_dir(strict=True)


def state_file() -> Path | None:
    base = config_dir()
    return None if base is None else base / STATE_NAME


def state_lock_file() -> Path | None:
    """The lock beside `usage.json` (`usage.lock`)."""
    base = config_dir()
    return None if base is None else base / STATE_LOCK_NAME


def _cached(parts: tuple[str, ...]) -> Path | None:
    base = paths.cache_root(strict=True)
    return None if base is None else base.joinpath(*parts)


def spool_file() -> Path | None:
    return _cached(SPOOL_PARTS)


def outbox_file() -> Path | None:
    """The spool a running sender took (`usage/sending.jsonl`)."""
    return _cached(OUTBOX_PARTS)


def last_attempt_file() -> Path | None:
    """The day and hour a sender was last started (`usage/last_attempt`)."""
    return _cached(LAST_ATTEMPT_PARTS)


def lock_file() -> Path | None:
    """The running sender's lock (`usage/send.lock`), which holds its pid."""
    return _cached(LOCK_PARTS)


def spool_lock_file() -> Path | None:
    """The lock under which the spool and the outbox change (`usage/spool.lock`)."""
    return _cached(SPOOL_LOCK_PARTS)


# --------------------------------------------------------------------------- the locks
def can_lock() -> bool:
    """A lock can be taken here, as far as can be seen without creating anything: `fcntl` can be
    imported, and `flock` (shared, not waited for) does not fail on the lock files that already
    exist (`usage.lock`, `usage/spool.lock`) for a reason that is not contention (`_no_lock`). A
    lock file that does not exist yet, or cannot be opened, is not evidence either way. This is
    `record.decide`'s `NO_LOCK` rule, so `courant usage status` never says usage is on where the
    recorder records nothing (T-REL-REVIEW-1-0-2 X6)."""
    try:
        import fcntl
    except ImportError:
        return False
    for path in (state_lock_file(), spool_lock_file()):
        if path is None:
            continue
        try:
            fd = os.open(path, os.O_RDONLY | NOFOLLOW)
        except OSError:
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            _unlock(fcntl, fd)              # releases the probe's lock, a forked child's copy too
        except OSError as exc:
            if _no_lock(exc):
                return False
        finally:
            os.close(fd)
    return True


def _no_lock(exc: OSError) -> bool:
    """`flock` failed for a reason that is not contention (EWOULDBLOCK/EAGAIN) or an interruption
    (EINTR): no lock can be taken here. The one place contention is told from failure."""
    return not isinstance(exc, (BlockingIOError, InterruptedError)) and exc.errno not in (
        errno.EWOULDBLOCK, errno.EAGAIN, errno.EINTR)


@contextlib.contextmanager
def locked(path: Path, wait: float) -> Iterator[None]:
    """Hold `path` with `flock(LOCK_EX)`: the file opened `O_NOFOLLOW`, mode 0600, in a private
    directory (`make_private_dir`), polled with `LOCK_NB` for at most `wait` seconds. Raises
    `Busy` when another process holds it that long, and `NoLock` where `fcntl` cannot be
    imported or `flock` fails with an error that is not contention (EWOULDBLOCK/EAGAIN) or an
    interruption (EINTR), as `_no_lock` tells them apart. An error of `make_private_dir` or
    `os.open` is raised as it is. The lock file is never deleted. On the way out the lock is
    released with `LOCK_UN` before the descriptor is closed (`_unlock`), so a child forked while
    it was held never keeps it."""
    try:
        import fcntl
    except ImportError:
        raise NoLock("this platform has no fcntl") from None
    make_private_dir(path.parent)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | NOFOLLOW, 0o600)
    held = False
    try:
        end = time.monotonic() + max(wait, 0.0)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
                break
            except OSError as exc:
                if _no_lock(exc):
                    raise NoLock(f"flock fails here ({exc.strerror or exc.__class__.__name__})"
                                 ) from exc
                if time.monotonic() >= end:
                    raise Busy(errno.EWOULDBLOCK,
                               f"busy: another process holds {path.name}") from None
                time.sleep(LOCK_POLL)
        yield
    finally:
        if held:
            _unlock(fcntl, fd)
        os.close(fd)


def _unlock(fcntl: Any, fd: int) -> None:
    """Let go of the `flock` on `fd` before it is closed. A child forked while it was held (the
    reading child `courant.verify.limit` forks for a concurrent MCP call) shares the open file
    description, and `flock` stays held until every copy is closed; an explicit `LOCK_UN` releases
    it for every copy at once, so no child keeps a usage lock after this process lets it go
    (T-REL-REVIEW-1-0-2 Y2). Called only by the holder, never in a child."""
    with contextlib.suppress(OSError):
        fcntl.flock(fd, fcntl.LOCK_UN)


def spool_dir(path: Path) -> None:
    """The spool's directory `path`, made private (0700), and the cache root above it (which the
    verdict cache shares) created 0700 if missing, and otherwise left as it is."""
    if not os.path.lexists(path.parent):
        os.makedirs(path.parent, 0o700, exist_ok=True)
    make_private_dir(path)


@contextlib.contextmanager
def spool_locked(wait: float) -> Iterator[None]:
    """Hold `usage/spool.lock` (`locked`), its directories made as the spool's are."""
    path = spool_lock_file()
    if path is None:
        raise FileNotFoundError("there is no cache directory for the usage spool")
    spool_dir(path.parent)
    with locked(path, wait):
        yield


# --------------------------------------------------------------------------- usage.json
def read(path: Path) -> dict[str, Any] | None:
    """`usage.json` in one read; None if there is none. Raises `StateError` if it is not UTF-8
    or not a JSON object, and `OSError` if it cannot be read (a directory, no permission)."""
    try:
        with open(path, encoding="utf-8") as fh:
            try:
                text = fh.read(1 << 16)
            except UnicodeDecodeError as exc:
                raise StateError(f"{STATE_NAME} is not UTF-8") from exc
    except FileNotFoundError:
        return None
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise StateError(f"{STATE_NAME} is not JSON") from exc
    if not isinstance(doc, dict):
        raise StateError(f"{STATE_NAME} is not a JSON object")
    return doc


def write(path: Path, doc: dict[str, Any]) -> None:
    """Replace `usage.json` with `doc` (the known keys only), atomically, mode 0600."""
    body = {k: doc[k] for k in KEYS if k in doc}
    replace(path, (json.dumps(body, sort_keys=True) + "\n").encode("utf-8"))


def replace(path: Path, data: bytes) -> None:
    """Replace the file at `path` with `data`, atomically (a private temporary file, then a
    rename), mode 0600, in a private directory (`make_private_dir`)."""
    make_private_dir(path.parent)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{os.urandom(4).hex()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | NOFOLLOW, 0o600)
    try:
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def delete(path: Path) -> bool:
    """Remove a file if it is there. True if one was removed. Only in a private directory
    (`courant.paths.private`): a file in a shared, another user's or a symlinked directory
    raises `PermissionError` and is left as it is, as `write` and `append` refuse to write
    there (through a symlinked directory the unlink would remove the link target's file)."""
    if not os.path.lexists(path):
        return False
    if not paths.private(path.parent, directory=True):
        raise PermissionError(f"{path.parent.name} is not a private directory of this user")
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


# --------------------------------------------------------------------------- directories
def make_private_dir(path: Path) -> None:
    """Create `path` mode 0700 if it is missing (its missing parents get the default mode). An
    existing `path` must already be private (`courant.paths.private`): a shared, another user's
    or a symlinked directory raises `PermissionError` and is never repaired or used."""
    if not os.path.lexists(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.mkdir(path, 0o700)
            os.chmod(path, 0o700)
        except FileExistsError:
            pass
    if not paths.private(path, directory=True):
        raise PermissionError(f"{path.name} is not a private directory of this user")


def _ready(path: Path | None, *, create: bool) -> bool:
    """`path` is a private directory this user may write in (created, 0700, when `create`).
    Without `create` nothing is made: an existing `path` must be private and writable, and a
    missing one must be creatable (its nearest existing ancestor a directory this user may
    write in)."""
    if path is None:
        return False
    if create:
        try:
            make_private_dir(path)
        except OSError:
            return False
        return os.access(path, os.W_OK | os.X_OK)
    if os.path.lexists(path):
        return paths.private(path, directory=True) and os.access(path, os.W_OK | os.X_OK)
    probe = path.parent
    while not os.path.lexists(probe):
        if probe.parent == probe:
            return False
        probe = probe.parent
    return probe.is_dir() and os.access(probe, os.W_OK | os.X_OK)


def writable_config(*, create: bool = True) -> bool:
    """The config directory is private to this user (created, 0700, when `create`) and this user
    may write in it. Without `create` (`decide`, and CI, which keeps no id) nothing is made."""
    return _ready(config_dir(), create=create)


def writable_spool(*, create: bool = False) -> bool:
    """The spool's directory is private to this user (created, 0700, when `create`) and this
    user may write in it, so an event can be appended. Without `create` nothing is made."""
    spool = spool_file()
    return _ready(None if spool is None else spool.parent, create=create)


# --------------------------------------------------------------------------- the spool
def _day(line: bytes) -> str | None:
    """The `day` of one spool line, or None when it has no readable one."""
    try:
        doc = json.loads(line)
    except ValueError:
        return None
    day = doc.get("day") if isinstance(doc, dict) else None
    if not isinstance(day, str):
        return None
    try:
        date.fromisoformat(day)
    except ValueError:
        return None
    return day


def bound(lines: list[bytes], today: date | datetime) -> tuple[list[bytes], int]:
    """The spool's one bound (TRD USE-7; T-USAGE-HARDEN H5): (the kept lines, how many were
    dropped). A line whose `day` is older than `KEEP_DAYS`, or that has no readable `day`, is
    dropped; the rest are ordered by day, stably; the newest `KEEP_EVENTS` are kept within
    `SPOOL_LIMIT` bytes (each line with its newline), the oldest dropped first."""
    if isinstance(today, datetime):
        today = today.date()
    cutoff = (today - timedelta(days=KEEP_DAYS)).isoformat()
    dated = []
    for line in lines:
        line = line.rstrip(b"\n")
        if not line.strip():
            continue
        day = _day(line)
        if day is not None and day >= cutoff:
            dated.append((day, line))
    dated.sort(key=lambda pair: pair[0])
    kept = [line for _, line in dated[-KEEP_EVENTS:]]
    size = sum(len(line) + 1 for line in kept)
    start = 0
    while size > SPOOL_LIMIT and start < len(kept):
        size -= len(kept[start]) + 1
        start += 1
    kept = kept[start:]
    total = sum(1 for line in lines if line.strip())
    return kept, total - len(kept)


def add(path: Path, lines: list[bytes], today: date | datetime, *, first: bool = False) -> int:
    """Add whole event lines to the spool at `path`, keeping it within `bound`. The caller holds
    `usage/spool.lock` (`spool_locked`). With nothing to drop the lines are appended in one write
    (`append`); otherwise, or when `first` puts them before a spool that holds lines (a sender's
    put-back), the spool is rewritten atomically (`replace`) with what `bound` keeps. Lines the
    spool holds that are not events are dropped by such a rewrite. Returns how many lines the
    spool holds afterwards; raises if they could not be written."""
    lines = [line.rstrip(b"\n") for line in lines if line.strip()]
    current = [line for line in spooled(path).splitlines() if line.strip()]
    union = lines + current if first else current + lines
    kept, dropped = bound(union, today)
    if dropped == 0 and not (first and current):
        if lines:
            append(path, b"".join(line + b"\n" for line in lines))
        return len(union)
    replace(path, b"".join(line + b"\n" for line in kept))
    return len(kept)


def append(path: Path, line: bytes) -> None:
    """One event line (or a block of whole lines), in one write, on an append-only descriptor
    (mode 0600), never through a symlink, in a private directory (`spool_dir`). Nothing is
    refused for size: the bound is `bound`'s, applied by `add` and the sender."""
    spool_dir(path.parent)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | NOFOLLOW, 0o600)
    try:
        data = line if line.endswith(b"\n") else line + b"\n"
        if os.write(fd, data) != len(data):
            raise OSError("the event line was not written whole")
    finally:
        os.close(fd)


def spooled(path: Path | None) -> bytes:
    """The spool's bytes as stored, or b"" when there is none."""
    if path is None:
        return b""
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return b""
