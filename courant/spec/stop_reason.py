"""Why the run stopped (TRD VER-40, `run.stop_reason`, behind `--checks next`).

One reading, `read`, of the end condition that stopped a run and of whether the case's own
declared stopping criteria were met, from the solver's log and the case's controlDict; one
sentence, `sentence`, that says it (VER-39's sentences call it); and `held`, the words the rule
names when it keeps the run from being accepted (`policy.apply_stop`).

Nothing here decides again what another module decides: whether the run ended is the verdict's
exit code (`exitcode.verdict_exit_code`, VER-3a under next), carried by `as_run.Run.ended`;
where it ended against its endTime is `as_run.end_against`; the solver's own stop line is
`as_run.Run.own_stop`; a crash is the parser's CRASH event (VER-5.2); controlDict is read by
`as_run.control_text`.

A stop from outside is read in the log's last run segment only (from its last `Starting time
loop`): an appended restart's earlier segment was stopped and restarted, and its stop is not the
run's. The solver's own stop line is `Run.own_stop`'s, as the endTime item reads it.

What the solver prints, read from v2406's sources (tag OpenFOAM-v2406; each file and line below):

- `runTimeControl.C`: `runTimeControl <name>:` when built (line 104); each step
  `runTimeControl <name> output:` (193), then `    Stopping calculation` (277) when its
  conditions are met and its action ends the run (it then calls `writeAndEnd`), else
  `    Conditions not met` (331);
- `simpleControl.C`: `SIMPLE: convergence criteria` when `residualControl` is not empty (121;
  OpenFOAM.org prints `SIMPLE: Convergence criteria found`);
  `SIMPLE solution converged in <time> iterations` when it is met (146 to 149), then
  `writeAndEnd`. PIMPLE's residualControl ends a time step's outer loop, not the run;
- `sigStopAtWriteNow.C`: `sigStopAtWriteNow : setting up write and stop at end of the next
  iteration` (104), on the signal a launcher sends before its limit; the run writes and ends;
- `abort.C`: `USER REQUESTED ABORT (timeIndex=<n>): ...` (232);
- `Time.C`: `stopAt` is `endTime`, `noWriteNow`, `writeNow` or `nextWrite`. v2406 has no
  wall-clock stop; OpenFOAM.org's `stopAtClockTime` function object prints
  `stopAtClockTime(timeIndex=<n>): stopping ...` (OpenFOAM-12 `stopAt.C` 109 to 136), and its
  `stopAtFile` the same with its own name.

A launcher's own lines, merged into the log when its stderr is: Slurm's `slurmstepd: error: ***
JOB|STEP <id> ON <node> CANCELLED AT <time> [DUE TO TIME LIMIT] ***`, PBS's `PBS: job killed:
walltime <s> exceeded limit <s>`, Open MPI's `mpirun noticed that process rank <r> ... exited on
signal <n>`, and the shell's `Killed`, `Terminated` or `Hangup` (TRD VER-5.16).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: The end conditions, in the words `sentence` gives them. `from_outside` are the clock's, the
#: launcher's and a signal's: never accepted as converged.
CONDITIONS = ("end_time", "residual_control", "run_time_control", "stop_at", "clock", "launcher",
              "signal", "crash", "not_ended", "unexplained", "ended")
OUTSIDE = frozenset({"clock", "launcher", "signal"})
#: The most of a quoted line a sentence carries (a launcher's line runs to about 100).
_QUOTE = 120

#: The solver's own word that SIMPLE's residualControl is declared: v2406's simpleControl.C:121
#: prints `SIMPLE: convergence criteria`; OpenFOAM.org prints `SIMPLE: Convergence criteria found`
#: (its committed logs: tests/fixtures/forks/foundation-10 and foundation-14,
#: steady_pitzdaily__healthy and __over_relaxation), and `... No convergence criteria found`
#: when there is none, which this does not match.
_SIMPLE_CRITERIA = re.compile(r"^SIMPLE: [Cc]onvergence criteria(?: found)?[ \t]*$",
                              re.MULTILINE)
#: A solver's own line that its residualControl was met (v2406's simpleControl.C:146 to 149;
#: OpenFOAM.org prints the same words): printed only when one is declared, so it shows it.
_CONVERGED = re.compile(r"^\w+ solution converged in \d+ iterations", re.MULTILINE)
#: The line before a solver's time loop (`parser._RE_LOOP_START`): where the last run segment of
#: an appended log begins (parser.py rule 3: a restart appended to a run that ended, crashed or
#: was killed is read as the run).
_LOOP_START = re.compile(r"^Starting time loop[ \t\r]*$", re.MULTILINE)
#: runTimeControl.C:104, printed once when the function object is built.
_RTC_BUILT = re.compile(r"^runTimeControl (\S+):[ \t]*$", re.MULTILINE)
#: runTimeControl.C:277, the one line that says its conditions ended the run.
_RTC_STOP = re.compile(r"^[ \t]+Stopping calculation[ \t]*$", re.MULTILINE)
#: controlDict's own declaration of one, as `as_run` searches it.
_RTC_DICT = re.compile(r"(\w+)\s*\{[^{}]*?\btype\s+runTimeControl\s*;")

#: (condition, pattern): a stop from outside, as the log quotes it. The last one in the log wins.
_OUTSIDE = (
    ("clock", re.compile(r"^.*\bCANCELLED AT \S+ DUE TO TIME LIMIT\b.*$", re.MULTILINE)),
    ("clock", re.compile(r"^.*\bPBS: job killed: walltime \d+ exceeded limit \d+.*$",
                         re.MULTILINE)),
    ("clock", re.compile(r"^stopAtClockTime\(timeIndex=\d+\): stopping.*$", re.MULTILINE)),
    ("launcher", re.compile(r"^.*slurmstepd: error: \*\*\* (?:JOB|STEP) \S+ ON \S+ CANCELLED AT "
                            r"\S+ \*\*\*.*$", re.MULTILINE)),
    ("launcher", re.compile(r"^USER REQUESTED ABORT \(timeIndex=\d+\).*$", re.MULTILINE)),
    ("launcher", re.compile(r"^stopAtFile\(timeIndex=\d+\): stopping.*$", re.MULTILINE)),
    ("launcher", re.compile(r"^.*mpirun noticed that process rank \d+ .*exited on signal "
                            r"(?:1|2|9|15)\b.*$", re.MULTILINE)),
    ("signal", re.compile(r"^sigStopAtWriteNow : setting up write and stop.*$", re.MULTILINE)),
    ("signal", re.compile(r"^(?:.*: line \d+: +\d+ +)?(?:Killed|Terminated|Hangup)(?: .*)?$",
                          re.MULTILINE)),
)


@dataclass(frozen=True)
class Stop:
    """The end condition that stopped a run, and the case's own stopping criteria.

    - `condition`: one of `CONDITIONS`;
    - `log`: the log's file name; `at`: the last time step the log reached (None: none read);
    - `end_time`: the case's endTime as the verdict read it (None: not read);
    - `evidence`: the log line or controlDict entry that names the condition, quoted;
    - `declared`: the case's own stopping criteria, as the solver printed them or controlDict
      declares them ("residualControl", "runTimeControl <name>"); `met`: whether one was shown
      met (None when none is declared)."""

    condition: str
    log: str
    at: float | None = None
    end_time: float | None = None
    evidence: str | None = None
    declared: tuple[str, ...] = ()
    met: bool | None = None

    @property
    def from_outside(self) -> bool:
        """Stopped by the clock, the launcher or a signal: never accepted as converged."""
        return self.condition in OUTSIDE

    @property
    def unexplained_unmet(self) -> bool:
        """Ended away from its endTime with no cause the log or controlDict states, and a
        declared criterion not shown met: insufficient (VER-40)."""
        return self.condition == "unexplained" and bool(self.declared) and self.met is False


def _declared(log_text: str, control_text: str) -> tuple[str, ...]:
    out = []
    if _SIMPLE_CRITERIA.search(log_text) or _CONVERGED.search(log_text):
        out.append("residualControl")
    names = list(dict.fromkeys(_RTC_BUILT.findall(log_text) + _RTC_DICT.findall(control_text)))
    if not names and re.search(r"\btype\s+runTimeControl\s*;", control_text):
        names = [""]
    out.extend(f"runTimeControl {n}".rstrip() for n in names)
    return tuple(out)


def _last_segment(log_text: str) -> str:
    """The log from the last solver's `Starting time loop` on (the whole log when it has none):
    the run segment the verdict's end is read from. An earlier segment of an appended restart
    (`solver >> log`) was stopped and restarted; its stop is not this run's."""
    starts = [m.start() for m in _LOOP_START.finditer(log_text)]
    return log_text[starts[-1]:] if starts else log_text


def _outside(log_text: str) -> tuple[str, str] | None:
    """The last stop from outside the log quotes, in its last run segment (`_last_segment`)."""
    found = None
    segment = _last_segment(log_text)
    for condition, pattern in _OUTSIDE:
        for m in pattern.finditer(segment):
            if found is None or m.start() > found[0]:
                found = (m.start(), condition, m.group(0).strip())
    return (found[1], found[2]) if found else None


def read(run, *, end_time: float | None, control_text: str = "", rel: float | None = None
         ) -> Stop | None:
    """The end condition that stopped `run` (`as_run.Run`, the verdict's), against `end_time`
    (the case's endTime as the verdict read it), with `control_text` (controlDict as
    `as_run.control_text` reads it; "" with no case). None without a run. First match wins: a
    crash the parser read; a stop from outside the log quotes; on a run that ended, the solver's
    own stop line, a `stopAt` other than endTime, endTime reached, else unexplained; a run that
    did not end is `not_ended`."""
    if run is None:
        return None
    from courant.events import EventKind
    from courant.spec import as_run, deck
    from courant.spec.model import DEFAULT_REL_TOL

    text = run.log_text
    declared = _declared(text, control_text)
    own = run.own_stop
    met = None
    if declared:
        met = bool((own and "solution converged in" in own.lower() and "residualControl"
                    in declared) or (_RTC_STOP.search(text) and any(
                        d.startswith("runTimeControl") for d in declared)))
    base = {"log": run.log_name, "at": run.last_time, "end_time": end_time,
            "declared": declared, "met": met}
    crash = next((e for e in run.events if e.kind is EventKind.CRASH), None)
    if crash is not None:
        p = crash.payload
        said = ("FOAM FATAL ERROR" if getattr(p, "foam_fatal", False) else
                getattr(p, "signal", None) or (f"exit code {p.return_code}"
                                               if getattr(p, "return_code", None) else None))
        return Stop("crash", evidence=said, **base)
    outside = _outside(text)
    if outside is not None:
        return Stop(outside[0], evidence=outside[1], **base)
    if not run.ended:
        return Stop("not_ended", **base)
    if own is not None and "solution converged in" in own.lower():
        return Stop("residual_control", evidence=own[:_QUOTE], **base)
    if own is not None and _RTC_STOP.search(text):
        return Stop("run_time_control", evidence="Stopping calculation", **base)
    stop = (deck.entry(control_text, "stopAt") or "endTime").strip().strip('"')
    if stop.lower() != "endtime":
        return Stop("stop_at", evidence=f"stopAt {stop}", **base)
    if end_time is None:
        return Stop("ended", **base)
    how, _, _ = as_run.end_against(run, end_time, rel=DEFAULT_REL_TOL if rel is None else rel,
                                   control_text=control_text, logged_only=True)
    if how == "reached":
        return Stop("end_time", **base)
    if how in ("before", "past"):
        return Stop("unexplained", **base)
    return Stop("ended", **base)


def of_inputs(inputs) -> Stop | None:
    """`read` on a verdict's inputs, parsed as the verdict parses them: for a caller outside a
    verdict. The parse is the gate's own (`courant.verify.run_stop`, `pipeline.parsed_run`, which
    `pipeline.run_pair` reads too), not a copy of it here (ARC-13: no module outside
    `courant/verify/` imports the pipeline's internals)."""
    from courant.verify import run_stop

    return run_stop(inputs)


def of_run(inputs, config, run) -> Stop | None:
    """`read` on the verdict's own `run` (`as_run.Run`) and configuration: the endTime the
    verdict read, and the case's controlDict as `as_run.control_text` reads it under the
    verdict's checks (`spec.read_whole`). The pipeline's one call. None for a log cut at the
    most Courant reads of one log (GATE-10, T-BIG-PARALLEL-READ, `RunInputs.log_cut`): the last
    step read is where Courant stopped reading, not where the run stopped."""
    if getattr(inputs, "log_cut", False):
        return None
    from pathlib import Path

    from courant.spec import as_run
    from courant.verify import checks

    # `cannot_tell`: a system/ that cannot be searched is read as no controlDict text, never a
    # traceback (this reading is VER-40's, behind --checks next; under it VER-5.21 says the
    # dictionary was not read).
    text = as_run.control_text(Path(inputs.case_dir),
                               checks.enabled(checks.SPEC_READ_WHOLE, inputs.checks),
                               cannot_tell=True) if inputs.case_dir else ""
    return read(run, end_time=getattr(config, "end_time", None), control_text=text)


def _t(v: float | None) -> str:
    from courant.spec.as_run import _fmt

    return f"t = {_fmt(v)}" if v is not None else "an unread time"


def _how(s: Stop) -> str:
    from courant.spec.as_run import _fmt

    at = _t(s.at)
    end = f"its endTime {_fmt(s.end_time)}" if s.end_time is not None else None
    where = ""
    if s.at is not None and s.end_time is not None:
        where = f", before {end}" if s.at < s.end_time else (f", past {end}" if s.at > s.end_time
                                                              else "")
    quoted = f" ('{s.evidence[:_QUOTE]}')" if s.evidence else ""
    c = s.condition
    if c == "end_time":
        return f"it reached {end} at {at}"
    if c == "residual_control":
        return f"its residualControl was met at {at}{quoted}{where}"
    if c == "run_time_control":
        named = next((d for d in s.declared if d.startswith("runTimeControl")), "runTimeControl")
        return f"its {named} was met at {at}{quoted}{where}"
    if c == "stop_at":
        return f"controlDict's {s.evidence} stopped it at {at}{where}"
    if c == "clock":
        return f"a wall-clock limit stopped it at {at}{quoted}"
    if c == "launcher":
        return f"the launcher stopped it at {at}{quoted}"
    if c == "signal":
        return f"a signal stopped it at {at}{quoted}"
    if c == "crash":
        return f"it crashed at {at}" + (f" ({s.evidence})" if s.evidence else "")
    if c == "not_ended":
        return f"the log stops at {at} before the solver's End and names no cause"
    if c == "unexplained":
        return f"it ended at {at}{where}, and neither the log nor controlDict names why"
    if end is not None:            # its last step's time not read: not compared with endTime
        return f"it ended at {at}; where that is against {end} was not read"
    return f"it ended at {at}; its endTime was not read"


def _criteria(s: Stop) -> str:
    if not s.declared:
        return "no stopping criterion of the case's own was read"
    named = ", ".join(s.declared)
    return f"the case's own stopping criteria ({named}) were {'met' if s.met else 'not met'}"


def sentence(stop: Stop) -> str:
    """The one sentence that names why the run stopped (`sentences.STOPPED`)."""
    from courant.verify import sentences

    return sentences.STOPPED.format(log=stop.log, how=_how(stop), criteria=_criteria(stop))


def held(stop: Stop | None) -> str | None:
    """What keeps the run from being accepted (VER-40), for `sentences.reading_not_read`; None
    when nothing does."""
    if stop is None:
        return None
    if stop.from_outside:
        return (f"the run's own end ({stop.log}: {_how(stop)}), so whether it converged is not "
                "shown")
    if stop.unexplained_unmet:
        return (f"why the run stopped ({stop.log}: {_how(stop)}; {_criteria(stop)})")
    return None


__all__ = ["CONDITIONS", "OUTSIDE", "Stop", "held", "of_inputs", "of_run", "read", "sentence"]
