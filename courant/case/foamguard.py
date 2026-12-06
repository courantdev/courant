"""Where every verdict-path reader passes before it hands a file to foamlib (TRD VER-3h, VER-23).

foamlib 1.7.10 hangs on a list cut mid-write, a typo in a list, or a list nested a few dozen deep
(review of 0.7.0, A6-1; research/notes/invariants-070/FINDINGS.md, INV6-F1). Importing this
module installs `courant.case.foamlinear`, which, under `case.foam_linear` (`--checks next`,
0.8.0, GATE-13), changes how foamlib finds its answer and never which answer but a word's: a
file foamlib reads is read as 0.7.0 read it, and one it hung on fails with foamlib's own error,
said like any file that does not parse (T-FOAMGUARD-2); a word is read as OpenFOAM v2406 reads
one (`foamlinear.openfoam_words`, T-GATE-DEFAULT round 2: `result @@zeroGrad;`). Under 0.8.0's
default foamlib is 1.7.10 as it ships, and such a file still hangs, until 1.0.0 promotes
`case.foam_linear` (GATE-17, T-GATE-DEFAULT;
docs/specs/release-1.0.0.md R-IN-1); a read outside every `guarded` follows the default's
switch, so the promotion reaches it too (`foamlinear.active`). The cost model that stood here behind
`case.foam_guard` (VER-3h: refuse a list whose estimated backtracking passed 2^18 paths, a count
that is not a length past 5,000 numbers, parentheses 20 deep) had open gaps both ways (the
guard's review, M1 to M5); with the linear reader nothing is left to estimate, and it is retired.

`guarded`, entered by the ingest, the pipeline and preflight where the mode is known, sets both
names for the readers within: `case.foam_linear` (`foamlinear.linear`) and `case.foam_guard`,
under which a `0/` field file foamlib cannot parse is said (`asked`,
`_foam_reader._boundary_types`), where the default drops it with nothing recorded, as 0.7.0 did
(the review's M6).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from courant.case import foamlinear

foamlinear.install()

#: Whether `case.foam_guard` is on for the readers within (`guarded`). Off, as under the default
#: checks.
_ASKED: ContextVar[bool] = ContextVar("courant_foam_guard", default=False)


@contextmanager
def guarded(on: bool, *, linear: bool | None = None) -> Iterator[None]:
    """Readers within say what `case.foam_guard` says when `on` (`enabled(FOAM_GUARD, checks)`),
    and read with the linear foamlib when `linear` (`enabled(FOAM_LINEAR, checks)`; None leaves
    it as it is). Outside any, neither."""
    token = _ASKED.set(on)
    try:
        if linear is None:
            yield
        else:
            with foamlinear.linear(linear):
                yield
    finally:
        _ASKED.reset(token)


def asked() -> bool:
    """Whether the reader runs under `case.foam_guard` (`guarded(True)`)."""
    return _ASKED.get()


def not_linear(on: bool) -> str | None:
    """What a verdict under `case.foam_linear` (`on`) says when the linear reader is not
    installed (`ToolInfo.foamlib`): foamlib then reads as it ships. None otherwise."""
    if not on or foamlinear.INSTALLED:
        return None
    return f"not read in linear time: {foamlinear.WHY_NOT}"


def check_path(path: str | os.PathLike) -> None:
    """Before foamlib reads `path`: the linear reader is installed (`foamlinear.install`, done
    once, at this module's import), for `case.foam_linear` to switch on. Nothing is read here and
    nothing refused."""
    foamlinear.install()


def check_text(text: str, shown: str = "the dictionary") -> None:
    """`check_path` for expanded text that foamlib is about to read."""
    foamlinear.install()


__all__ = ["asked", "check_path", "check_text", "guarded", "not_linear"]
