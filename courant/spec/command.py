"""What `courant spec init` and `courant spec check` do, as functions (TRD MCP-7).

The CLI commands (`courant.cli.commands.spec`) print these, and the MCP tools `draft_spec` and
`spec_check` return them (`courant.mcp.tools`): one implementation of drafting and checking a
specification, so the two surfaces cannot disagree. It lives here, not in the CLI module, whose
`extract` command calls the model door: the MCP tools are on the verdict's path, which imports no
language-model client.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from courant.spec.model import Spec
    from courant.verify.schema import ConformanceBlock


@contextmanager
def reader(checks: str) -> Iterator[None]:
    """foamlib as the mode reads it: the linear reader under `case.foam_linear` (TRD VER-23),
    foamlib as it ships otherwise; `case.foam_guard` left as it is. The solver tables as the mode
    reads them: by the case's own pair under `solvers.by_pair` (APL-8, VER-21: `spec.baseline`'s
    defaults), v2406's otherwise. `neighbour` as the solver read it under
    `mesh.neighbour_padding` (VER-41: the as-run mesh's cell count)."""
    from courant import forks
    from courant.case import foamguard
    from courant.case.polymesh import as_init_mesh
    from courant.verify.checks import FOAM_LINEAR, NEIGHBOUR_PADDING, SOLVERS_BY_PAIR, enabled

    with foamguard.guarded(foamguard.asked(), linear=enabled(FOAM_LINEAR, checks)), \
            forks.by_pair(enabled(SOLVERS_BY_PAIR, checks)), \
            as_init_mesh(enabled(NEIGHBOUR_PADDING, checks)):
        yield


class Refused(Exception):
    """An input `courant spec init` or `check` cannot read: the sentence the command prints
    after its name (exit 4), and the text of the MCP tools' error result (MCP-8)."""


def _mode(checks: str) -> None:
    from courant.verify.checks import MODES

    if checks not in MODES:
        raise Refused(f"--checks is one of {', '.join(MODES)}, not {checks!r}")


def _case_dir(case: str) -> None:
    if not Path(case).is_dir():
        raise Refused(f"no such case directory: {case}")


def drafted(case: str, *, task: str | None = None, include_mesh: bool = True,
            checks: str = "default") -> Spec:
    """`courant spec init`'s draft of `case` (the MCP `draft_spec` tool's too); writes nothing."""
    from courant.spec import draft_spec

    _mode(checks)
    _case_dir(case)
    try:
        with reader(checks):
            return draft_spec(case, task=task, include_mesh=include_mesh, checks=checks)
    except ValueError as exc:
        raise Refused(str(exc)) from exc


class _Lock(NamedTuple):
    spec_sha256: str
    locked_sha256: str | None


@dataclass(frozen=True)
class Checked:
    """What `courant spec check` found (the MCP `spec_check` tool's answer too). `block` is the
    conformance block, None where no case was given (the tool's check of the specification
    alone: read, hashed, held to its lock and to SPEC-9)."""

    spec: Spec
    sha: str
    locked: str | None
    block: ConformanceBlock | None

    @property
    def unconfirmed(self) -> bool:
        """VER-5.12, SPEC-7: an extracted specification nobody confirmed is not binding."""
        from courant.verify.verdict2 import extracted_unconfirmed

        return extracted_unconfirmed(self.spec.model_dump(mode="json", by_alias=True))

    @property
    def changed(self) -> bool:
        """The lock names another file (`policy.spec_void`, the verdict's own test)."""
        from courant.verify import policy

        held = self.block if self.block is not None else _Lock(self.sha, self.locked)
        return bool(self.locked) and policy.spec_void(held)

    @property
    def invalid(self) -> tuple[str, ...]:
        """SPEC-9: why no case can conform; the block's own reasons where a case was given."""
        if self.block is not None:
            return tuple(self.block.invalid)
        from courant.spec.impossible import impossibilities

        return impossibilities(self.spec)

    @property
    def status(self) -> str:
        """The outcome, in the order the command decides it: `specification_changed`,
        `specification_impossible`, `valid` (no case given), `does_not_conform`,
        `not_fully_checked` or `conforms`."""
        if self.changed:
            return "specification_changed"
        if self.invalid:
            return "specification_impossible"
        if self.block is None:
            return "valid"
        if self.block.nonconformant:
            return "does_not_conform"
        return "not_fully_checked" if self.block.unreadable else "conforms"


def checked(case: str | None, spec: str, spec_sha256: str | None = None,
            checks: str = "default") -> Checked:
    """`courant spec check`: every value `spec` names, compared to `case` as set up (no log is
    read). With no case (the MCP tool only), the specification alone. Raises `Refused`."""
    from courant.spec import SpecError, check_conformance, load_spec
    from courant.spec.check import case_pair
    from courant.verify.ingest import InputError, lock_of

    _mode(checks)
    if case is not None:
        _case_dir(case)
    try:
        spec_model, sha = load_spec(spec)
    except SpecError as exc:
        raise Refused(str(exc)) from exc
    try:
        locked = lock_of(spec_sha256, checks)           # VPA-ORDER-1: `spec.lock_strict`
    except InputError as exc:
        raise Refused(str(exc)) from exc
    if case is None:
        return Checked(spec_model, sha, locked, None)
    with reader(checks):
        # No run is given: the case's own log is the run's, as for the fingerprint items, and
        # its pair the drafter's (`case_pair`, TRD APL-8).
        block = check_conformance(spec_model, case, spec_sha256=sha, locked_sha256=locked,
                                  checks=checks, pair=case_pair(case, checks))
    return Checked(spec_model, sha, locked, block)


__all__ = ["Checked", "Refused", "checked", "drafted", "reader"]
