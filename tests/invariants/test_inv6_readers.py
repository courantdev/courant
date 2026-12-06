"""Invariant 6: every reader refuses or reads, never crashes (and never hangs), on mutated real
dictionaries and field files taken from tests/fixtures (`readerfuzz.mutant`).

The mutants run in a child process (`python -m tests.invariants.readerfuzz`), which prints when
it starts and ends each one; a mutant that has not ended within `BUDGET_S` is a hang: the child
is killed and the run resumes at the next mutant. A hang is a failure like a traceback: a gate
that never answers is a gate the run goes around.

The child reads with foamlib in linear time in both modes (`courant.case.foamlinear`,
`case.foam_linear` switched on for the lane, `readerfuzz._with_the_guard`): a list cut
mid-write, on which foamlib 1.7.10 hangs under the default until the minor after 0.8.0 (A6-1),
fails with foamlib's own error. A `:shipped` lane runs the readers as they ship, foamlib as it
ships, and counts a crash, not a hang (A6-1).
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading

import pytest

from tests.invariants import gen

BUDGET_S = 20.0
N_READERS_FAST, N_READERS_SLOW = 150, 5000
N_VERIFY_FAST, N_VERIFY_SLOW = 40, 2000


def _pump(proc, lines: queue.Queue) -> None:
    for ln in proc.stdout:
        lines.put(ln)
    lines.put(None)


def run_lane(lane: str, start: int, stop: int, budget: float = BUDGET_S):
    """{k: "ok" | "crash: ..." | "hang"} for mutants start..stop of a lane."""
    out: dict[int, str] = {}
    k = start
    while k < stop:
        proc = subprocess.Popen([sys.executable, "-m", "tests.invariants.readerfuzz", lane,
                                 str(k), str(stop)], cwd=gen.ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True,
                                env={**os.environ, "PYTHONHASHSEED": "0"})
        lines: queue.Queue = queue.Queue()
        threading.Thread(target=_pump, args=(proc, lines), daemon=True).start()
        current = None
        while True:
            try:
                ln = lines.get(timeout=budget)
            except queue.Empty:                       # the current mutant did not end in time
                proc.kill()
                proc.wait()
                out[current] = "hang"
                k = current + 1
                break
            if ln is None:                            # the child ended
                proc.wait()
                if current is None:
                    raise RuntimeError(f"the fuzz child ended before mutant {k} "
                                       f"({proc.returncode})")
                if current not in out:                # it died inside a mutant
                    out[current] = f"crash: the process ended ({proc.returncode})"
                k = current + 1
                break
            rec = json.loads(ln)
            if "start" in rec:
                current = rec["k"]
            elif rec.get("ok"):
                out[rec["k"]] = "ok"
            else:
                out[rec["k"]] = f"crash: {rec['crash']} at {rec['where']}"
    return out


def _failures(out):
    from tests.invariants.readerfuzz import mutant

    return [f"{mutant(k)[0]}: {why}" for k, why in sorted(out.items()) if why != "ok"]


#: Mutants that read correctly but take longer than `BUDGET_S`, waived by S for 1.0.0 (4 Dec
#: 2026), each with why. They are run again alone under `SLOW_BUDGET_S` and must then end with a
#: read or a refusal: a crash, or no end within that budget, still fails. Fixed in 1.0.1
#: (graph/proposals.yaml, T-READ-ONCE), when this list empties.
#:
#: readers 3077, `system/fvSolution` of mixer_moving with about 250,000 nested parentheses
#: (503 KB): the lane reads the file about 5,000 times (every flag, both modes, every drafted
#: item, the baseline draft), linear each time; 19.5 s at 0.8.0, 25 s at 1.0.0. `courant verify`
#: on it takes 0.7 s, `courant spec init` 0.5 s, `courant spec init --checks next` 10.6 s.
KNOWN_SLOW: dict[str, frozenset[int]] = {"readers": frozenset({3077})}
SLOW_BUDGET_S = 120.0


def _check(lane: str, n: int):
    out = run_lane(lane, 0, n)
    assert len(out) == n, f"{n - len(out)} mutants were never run"
    for k in sorted(KNOWN_SLOW.get(lane, frozenset()) & set(range(n))):
        if out[k] == "hang":
            out.update(run_lane(lane, k, k + 1, budget=SLOW_BUDGET_S))
    bad = _failures(out)
    assert not bad, f"{len(bad)} of {n} mutants crashed or hung:\n" + "\n".join(bad[:20])


def test_the_readers_refuse_or_read():
    _check("readers", N_READERS_FAST)


#: The shipped default (foamlib as it ships, `case.foam_linear` off): a mutant foamlib 1.7.10
#: hangs on is A6-1, open until the promotion, so a hang is not counted here; a crash is.
N_SHIPPED_FAST, BUDGET_SHIPPED_S = 60, 5.0


@pytest.mark.parametrize("lane", ["readers", "verify"])
def test_the_shipped_readers_never_crash(lane):
    out = run_lane(f"{lane}:shipped", 0, N_SHIPPED_FAST, budget=BUDGET_SHIPPED_S)
    assert len(out) == N_SHIPPED_FAST, f"{N_SHIPPED_FAST - len(out)} mutants were never run"
    crashed = [f for f in _failures(out) if "crash" in f]
    hung = sum(1 for why in out.values() if why == "hang")
    assert not crashed, (f"{len(crashed)} of {N_SHIPPED_FAST} mutants crashed ({hung} hung, "
                         f"A6-1):\n" + "\n".join(crashed[:20]))


@pytest.mark.slow
def test_the_readers_refuse_or_read_at_scale():
    _check("readers", N_READERS_SLOW)


def test_the_gate_gives_a_verdict_or_an_input_error():
    _check("verify", N_VERIFY_FAST)


@pytest.mark.slow
def test_the_gate_gives_a_verdict_or_an_input_error_at_scale():
    _check("verify", N_VERIFY_SLOW)
