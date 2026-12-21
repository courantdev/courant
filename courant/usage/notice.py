"""The first-run notice, as S worded it (decision 8, 8 Dec 2026; the usage spec
§5). This is the one code copy of each line, the command line's and the Action's;
tests/unit/usage_helpers.py holds each equal to the spec's.

It is written to stderr only, after the command's own output, so stdout is byte-identical with
usage on and off (TRD USE-2, USE-5). Two details hold that:

- stdout is flushed first. Into a pipe it is block-buffered and stderr is not, so with `2>&1` a
  notice written before the flush would land before the output it follows (spec §5).
- the line is written with `os.write` straight to the stream's descriptor, never left in its
  buffer. If nobody reads stderr (a pipe whose reader is gone), the write fails here and is
  dropped; bytes left buffered would fail again at interpreter shutdown and turn the exit status
  into 120 (USE-5, C11). A failed write is reported to the caller, which then does not record
  the notice as shown.
"""

from __future__ import annotations

import os
import sys
from typing import TextIO

#: The command line's notice: one line, on stderr.
CLI_NOTICE = ("courant: sends usage counts to usage.courant.dev (command, option names, exit "
              "code, version, OS; never files, paths or values). Off: COURANT_TELEMETRY=0, "
              "DO_NOT_TRACK=1 or `courant usage off`. docs/NETWORK.md")

#: The Action's notice (spec §5 "The Action"), written by `courant usage flush` in the Action's
#: "Usage counts" step before it contacts the endpoint (T-USAGE-ACTION C5).
ACTION_NOTICE = ("courant: usage counts for this job (command, input names, exit code, version, "
                 "OS, a hash of this repository's id) sent to usage.courant.dev. Off: set "
                 "COURANT_TELEMETRY: 0 in the job's env, or the input usage: false. "
                 "docs/NETWORK.md")


def _flush(stream: object) -> None:
    try:
        stream.flush()                      # type: ignore[attr-defined]
    except (OSError, ValueError, AttributeError):
        pass


def show(stream: TextIO, line: str = CLI_NOTICE) -> bool:
    """Write the notice `line` (the command line's by default) as the last line of `stream`,
    after stdout's own output. A stream with
    no descriptor (a test's capture) is written to as text. True only when the whole line was
    written; a failed write is dropped and gives False, so the notice is not recorded as shown
    (decision 7: the notice day is what lets a later run send)."""
    if stream is not sys.stdout:
        _flush(sys.stdout)
    _flush(stream)
    data = (line + "\n").encode("utf-8")
    try:
        fd = stream.fileno()
    except (OSError, ValueError, AttributeError):
        try:
            stream.write(line + "\n")
        except OSError:
            return False
        _flush(stream)
        return True
    try:
        while data:
            data = data[os.write(fd, data):]
    except OSError:
        return False
    return True
