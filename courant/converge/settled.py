"""A settled answer before an accept (TRD CONV-15, T-SETTLED).

Four criteria, each its own switch behind `--checks next` (`courant.verify.checks`), each able
only to hold a provisional accept as `insufficient` (`courant.verify.policy.apply_settled`):

- `settled.mser`: MSER-5 puts the end of the initial transient past the series' half and the
  last window still moves (`CONV.MONOTONE_DRIFT`, `transient.mser5`). The block runs MSER-5 on a
  declared time average only: on a converged steady series there is no variance left to
  truncate, and its tail guard fires on 11 of the 15 counted monitors of the two healthy
  fixed-budget runs in `certification/monitored/` (T3A and pitzDaily), so it is not run there.
- `settled.window_change`: the trailing window's drift is above its bar, the answer moved after
  its stopping point, or it diverged (`steady.Drift`, `assess._delta`).
- `settled.uncertainty`: the autocorrelation tests: a limit cycle under a steady solver, an
  iteration oscillation above the tolerance, a time average not stationary or with its
  batch-means interval wider than the tolerance (`steady.oscillation`, `transient.batch_means`).
- `settled.iterative_error`: an iterative-error estimate in the manner of Eca and Hoekstra,
  above the monitor's own tolerance (`iterative_error`, steady monitors only). It reads what the
  steady block read (`assess.SteadyRead`): the same samples, the same tolerance in the
  monitor's units (`assess._limit`, CONV-8), and one period's means where the block judged an
  iteration oscillation by them (CONV-6c). The geometric remainder holds only for a monotone
  approach. Where the falling differences change sign (an oscillating approach, where each
  difference is up to twice the deviation), u_it is half the window's range, the usual bound
  for oscillatory convergence.

The first three read the convergence block's own FAIL findings: one fact, one implementation.
Only monitors that count enter (CONV-7a: a transient run without a declared time average enters
nothing; `Convergence.counted`). Pure: arithmetic on what `assess` was handed.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from courant.converge import steady as st
from courant.converge.assess import FAIL, Convergence, SteadyRead
from courant.verify.checks import (
    SETTLED_ITERATIVE_ERROR,
    SETTLED_MSER,
    SETTLED_UNCERTAINTY,
    SETTLED_WINDOW_CHANGE,
)

#: The criteria, in the order a held line names them.
CRITERIA = (SETTLED_MSER, SETTLED_WINDOW_CHANGE, SETTLED_UNCERTAINTY, SETTLED_ITERATIVE_ERROR)

#: The block's FAIL findings each criterion reads, in words.
WORDS: dict[str, dict[str, str]] = {
    SETTLED_MSER: {
        "CONV.MONOTONE_DRIFT": ("MSER-5 puts the end of its initial transient past its series' "
                                "half, and its last window still moves"),
    },
    SETTLED_WINDOW_CHANGE: {
        "CONV.NOT_CONVERGED": "its trailing-window drift is above its bar",
        "CONV.ANSWER_MOVED": "it moved after its stopping point by more than its tolerance",
        "CONV.DIVERGED": "it diverged",
    },
    SETTLED_UNCERTAINTY: {
        "CONV.UNSTEADY_STEADY": "a limit cycle under a steady solver",
        "CONV.ITERATION_OSCILLATION": "an iteration oscillation above its tolerance",
        "CONV.NOT_STATIONARY": "its time average is not stationary",
        "CONV.CI_TOO_WIDE": "its time average's interval is wider than its tolerance",
    },
}
_ANY_CODE = frozenset(code for words in WORDS.values() for code in words)
#: A monitor the block did not judge: nothing is said of it here.
_UNJUDGED = frozenset({"NOT_ASSESSABLE", "INSUFFICIENT_DATA", "EXCLUDED"})

FIT_MIN = 20            # non-zero differences the fit needs
SLOPE_SIGMAS = 2.0      # the fitted decay must be below zero by this many standard errors
METHOD_ITERATIVE = ("Eca & Hoekstra: least-squares fit of ln|q(n) - q(n-1)| over the trailing "
                    "window (one period's means under an iteration oscillation); the geometric "
                    "remainder d(n) r / (1 - r) where the differences keep one sign, half the "
                    "window's range where they change sign")
#: How an estimate was made: the monotone geometric remainder, or the oscillatory half range.
GEOMETRIC, HALF_RANGE = "geometric remainder", "half range"


@dataclass(frozen=True, slots=True)
class IterativeError:
    """u_it of one monitor: the change still to come, extrapolated, or None and why not."""
    estimate: float | None
    reason: str | None = None
    slope: float | None = None          # b in ln d = a + b n
    slope_se: float | None = None
    fit_sd: float | None = None         # residual standard deviation of the fit, in ln units
    n_fit: int = 0
    window: int = 0
    smooth: int = 1                     # samples per point fitted (one period's mean, CONV-6c)
    form: str | None = None             # GEOMETRIC or HALF_RANGE, where estimated


def _period_means(win: Sequence[float], smooth: int) -> list[float]:
    """Means of consecutive periods of `smooth` samples, the last ending at the window's end,
    as the block reads an iteration oscillation (`assess._converged`)."""
    w = len(win)
    k = w // smooth
    return [math.fsum(win[w - (k - j) * smooth:w - (k - j - 1) * smooth]) / smooth
            for j in range(k)]


def iterative_error(values: Sequence[float], smooth: int = 1) -> IterativeError:
    """u_it over the trailing window (`steady.window_width`), on each sample, or on one
    period's means where `smooth` > 1 (the block's reading of an iteration oscillation,
    CONV-6c). Falling differences of one sign give the geometric remainder; falling
    differences that change sign (an oscillating approach, each difference up to twice the
    deviation) give half the window's range. Not estimated (None) with fewer than
    `steady.WINDOW_FLOOR` samples, fewer than `FIT_MIN` non-zero differences, or differences
    not falling (b + 2 se(b) >= 0: a round-off plateau, a drift, a cycle). A window with no
    change at all gives 0."""
    n = len(values)
    if n < st.WINDOW_FLOOR:
        return IterativeError(None, "too few samples", smooth=smooth)
    w = st.window_width(n)
    win = list(values[n - w:])
    if smooth > 1:
        win = _period_means(win, smooth)
    diffs = [(float(i), win[i] - win[i - 1]) for i in range(1, len(win))]
    nonzero = [(x, d) for x, d in diffs if d != 0.0]
    pos = [(x, math.log(abs(d))) for x, d in nonzero]
    if not pos:
        return IterativeError(0.0, window=w, smooth=smooth)
    k = len(pos)
    if k < FIT_MIN:
        return IterativeError(None, "too few changes", n_fit=k, window=w, smooth=smooth)
    mx = math.fsum(x for x, _ in pos) / k
    my = math.fsum(y for _, y in pos) / k
    sxx = math.fsum((x - mx) * (x - mx) for x, _ in pos)
    b = math.fsum((x - mx) * (y - my) for x, y in pos) / sxx
    a = my - b * mx
    ss = math.fsum((y - a - b * x) * (y - a - b * x) for x, y in pos)
    sd = math.sqrt(ss / (k - 2))
    se = sd / math.sqrt(sxx)
    if not b + SLOPE_SIGMAS * se < 0.0:
        return IterativeError(None, "differences not falling", b, se, sd, k, w, smooth)
    if any((d > 0.0) != (nonzero[0][1] > 0.0) for _, d in nonzero):
        return IterativeError((max(win) - min(win)) / 2.0, None, b, se, sd, k, w, smooth,
                              HALF_RANGE)
    r = math.exp(b)
    last = math.exp(a + b * (len(win) - 1))
    return IterativeError(last * r / (1.0 - r), None, b, se, sd, k, w, smooth, GEOMETRIC)


@dataclass(frozen=True, slots=True)
class Unsettled:
    criterion: str
    monitor: str
    detail: str


def _fmt(x: float) -> str:
    return f"{x:.3g}"


def unsettled(conv: Convergence, criteria: Iterable[str]) -> tuple[Unsettled, ...]:
    """What each criterion in `criteria` finds not settled, monitor by monitor. Nothing when the
    block's status does not enter the verdict (CONV-7a, CONV-12)."""
    asked = set(criteria)
    on = [c for c in CRITERIA if c in asked]
    if not on or not conv.counted:
        return ()
    rows = conv.data.get("monitors") or {}
    failed: dict[str, list] = {}
    for f in conv.findings:
        if f.severity == FAIL and f.monitor is not None and f.code in _ANY_CODE:
            failed.setdefault(f.monitor, []).append(f)
    out: list[Unsettled] = []
    for mid in sorted(rows):
        row = rows[mid]
        if not row or not row.get("counts") or row.get("verdict") in _UNJUDGED:
            continue
        codes = [f.code for f in failed.get(mid, ())]
        for c in on:
            if c == SETTLED_ITERATIVE_ERROR:
                read: SteadyRead | None = conv.steady.get(mid)
                if conv.regime == "transient" or read is None:
                    continue
                est = iterative_error(read.values, read.smooth)
                if est.estimate is not None and est.estimate > read.limit:
                    means = (f", read as means over {est.smooth} samples (one period of its "
                             f"iteration oscillation)" if est.smooth > 1 else "")
                    how = (f"by an Eca-Hoekstra extrapolation over its last {est.window} "
                           f"samples" if est.form == GEOMETRIC else
                           f"as half the range of its last {est.window} samples, whose "
                           f"differences change sign")
                    out.append(Unsettled(c, mid, (
                        f"iterative error {_fmt(est.estimate)} {how}{means}, above its "
                        f"tolerance {_fmt(read.limit)}")))
                continue
            hit = [code for code in codes if code in WORDS[c]]
            if not hit and c == SETTLED_WINDOW_CHANGE and not codes \
                    and row.get("verdict") == "NOT_CONVERGED":
                hit = ["CONV.NOT_CONVERGED"]       # a transient prefix search that found no stop
            if hit:
                out.append(Unsettled(c, mid, WORDS[c][hit[0]]))
    return tuple(out)


#: Monitors named per criterion in a held line; the rest are counted.
NAMED = 3


def held(found: Sequence[Unsettled]) -> list[str]:
    """One item per criterion that found something, for `sentences.reading_not_read`."""
    items = []
    for c in CRITERIA:
        mine = [u for u in found if u.criterion == c]
        if not mine:
            continue
        said = ", ".join(f"{u.monitor} ({u.detail})" for u in mine[:NAMED])
        more = f", and {len(mine) - NAMED} more" if len(mine) > NAMED else ""
        items.append(f"a settled answer ({c}): {said}{more}")
    return items
