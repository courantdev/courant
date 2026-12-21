"""One definition of "no time markers" (TRD VER-5.15).

Field residuals were read, but no step carries a step number, because no `Time =` line was
read. The log cannot show which step the run reached, or that its time loop ran to the end, so
its residuals are not a history (T-VER-TIME). The verifier's rule VER-5.15
(`courant.verify.policy`) and the first-solve reading (`courant.verification.convergence.
reads_first_solve`, VER-16a) both ask it, so the two never disagree on which log has no steps.
"""

from __future__ import annotations

from courant.events.core import EventKind

__all__ = ["log_step_marker", "no_time_markers"]


def no_time_markers(events) -> bool:
    """True when residuals were read and none of them carries a step number."""
    steps = [e.payload for e in events
             if e.kind is EventKind.RESIDUAL and getattr(e, "payload", None) is not None]
    return (any(p.initial_residuals for p in steps)
            and all(p.iteration is None for p in steps))



def log_step_marker(log_text: str | None, checks: str = "default") -> str | None:
    """TRD VER-36 (`log.step_marker`, behind `--checks next`): the log's own step marker
    (`step_marker_of`) under the switch; None otherwise, when the log is read with `Time =` as
    before. The one reading: the parser (`pipeline.parser_for`), VER-3a's end
    (`exitcode.verdict_exit_code`) and the log's ranking (`courant.cli.tail`) each ask it."""
    from courant.verify import checks as switches

    if not log_text or not switches.enabled(switches.LOG_STEP_MARKER, checks):
        return None
    return step_marker_of(log_text)


def step_marker_of(log_text: str | None) -> str | None:
    """The words the log's solver prints its step with in place of `Time = `
    (`solvers.step_marker`: electrostaticFoam's `Iteration = `, the solid-displacement solvers'
    `Iteration: `, shallowWaterFoam's ` Time = ` with its leading blank), or None. The solver is the one its Exec line names (`solvers.solver_exec`, the
    last naming a solver), never a caller's hint or the deck's `application`; the pair is the
    log's own banner's (`forks.read`, deep, as `--checks next` reads it), so a banner with no
    version read knows no marker."""
    from courant import forks
    from courant.case import solvers

    ex = solvers.solver_exec(log_text) if log_text else None
    if ex is None:
        return None
    return solvers.step_marker(ex.program, pair=forks.pair_of(forks.read(log_text, deep=True)))
