"""VER-36 (T-ITER-MARKER): a solver's own step marker, read by solver, behind `--checks next`
until 1.1.0, on by default from it (T-UNSEEN-PROMOTE: RRD RM-45's `step_marker` set met), off
under `--checks 0.8.0` and 1.0.x's default (`checks_as_100`).

Four v2406 solvers print their step as other than a line beginning `Time =` (the pinned image's
sources, v2406, v2512 and v2606 alike): electrostaticFoam `Iteration = ` (electrostaticFoam.C:60),
solidDisplacementFoam and solidEquilibriumDisplacementFoam `Iteration: ` (solidDisplacementFoam.C:71,
solidEquilibriumDisplacementFoam.C:72), and shallowWaterFoam ` Time = ` behind one blank
(`"\\n Time = "`, shallowWaterFoam.C:67). Their logs hold residuals and no line beginning
`Time =`, so the gate read them as a log whose time markers were destroyed (VER-5.15). Under
`log.step_marker` the log of such a solver, named by its Exec line, is read with its own marker;
every other log keeps `Time =`.

The logs are built on a real v2406 run's banner (`cavity_converged.log`), with the print order
of each solver's own sources: its createFields' lines, its loop's opening line, the step line,
the solves, `ExecutionTime`, `End`. Each has a twin, the same text with `Time = ` for the
marker, which is how any other solver prints the same step.
"""

from __future__ import annotations

import gzip
import re
from pathlib import Path

import pytest

from courant import forks
from courant.case import solvers
from courant.events import EventKind
from courant.events.time_markers import log_step_marker
from courant.verify import checks, verify_path
from courant.watcher.exitcode import verdict_exit_code
from courant.watcher.parser import LogParser

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "tests/fixtures/real_openfoam/cavity_converged.log"
#: A real simpleFoam run (v2406, the certification's monitored pitzDaily, as shipped).
SIMPLE = ROOT / "certification/monitored/simpleFoam_pitzDaily__shipped/log.simpleFoam"

ELECTRO = "electrostaticFoam"
SOLID = "solidDisplacementFoam"
SOLID_EQ = "solidEquilibriumDisplacementFoam"
SHALLOW = "shallowWaterFoam"


def _banner(program: str) -> str:
    """The real v2406 banner, to its `// * *` line, with `program` on its Exec line."""
    text = REAL.read_text()
    head = text[:text.index("// * * ")]
    head = re.sub(r"^Exec   : .*$", f"Exec   : {program}", head, flags=re.MULTILINE)
    return head + "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n"


def _electro(steps: int = 40, *, end: bool = True, marker: str = "Iteration = ") -> str:
    """An electrostaticFoam log in the order its sources print: createFields.H's four lines,
    "Starting iteration loop", then per step the step line (timeName), the phi and rho solves
    (chargedWire's fvSolution: PCG/DIC on phi, smoothSolver on rho), `ExecutionTime`."""
    out = [_banner(ELECTRO), "Create time\n\nCreate mesh for time = 0\n\n",
           "Reading physicalProperties\n\nReading field phi\n\nReading field rho\n\n",
           "Calculating field rhoFlux\n\n\nStarting iteration loop\n\n"]
    for i in range(1, steps + 1):
        t = f"{i * 5e-05:g}"
        r = 0.5 ** i
        out.append(f"{marker}{t}\n\n"
                   f"DICPCG:  Solving for phi, Initial residual = {r:g}, "
                   f"Final residual = {r * 0.1:g}, No Iterations 4\n"
                   f"smoothSolver:  Solving for rho, Initial residual = {r:g}, "
                   f"Final residual = {r * 0.1:g}, No Iterations 1\n"
                   f"ExecutionTime = {i * 0.01:.2f} s  ClockTime = 0 s\n\n")
    if end:
        out.append("End\n\n")
    return "".join(out)


def _solid(steps: int = 30, *, marker: str = "Iteration: ", program: str = SOLID) -> str:
    """A solidDisplacementFoam log in its sources' order: the property and field lines, then
    "Calculating displacement field", and per step the step line (runTime.value()), the D
    correctors (GAMG on D), calculateStress.H's line, `ExecutionTime`."""
    out = [_banner(program), "Create time\n\nCreate mesh for time = 0\n\n",
           "Reading mechanical properties\n\nPlane Stress\n\n",
           "Calculating Lame's coefficients\n\nReading thermal properties\n\n",
           "Reading field D\n\nCalculating stress field sigmaD\n\n",
           "Calculating explicit part of div(sigma) divSigmaExp\n\n",
           "\nCalculating displacement field\n\n"]
    for i in range(1, steps + 1):
        r = 0.6 ** i
        out.append(f"{marker}{i}\n\n"
                   f"GAMG:  Solving for Dx, Initial residual = {r:g}, Final residual = "
                   f"{r * 0.01:g}, No Iterations 3\n"
                   f"GAMG:  Solving for Dy, Initial residual = {r:g}, Final residual = "
                   f"{r * 0.01:g}, No Iterations 3\n"
                   f"Max sigmaEq = {30000 + i}\n"
                   f"ExecutionTime = {i * 0.01:.2f} s  ClockTime = 0 s\n\n")
    out.append("End\n\n")
    return "".join(out)


def _shallow(steps: int = 30, *, end: bool = True, marker: str = " Time = ") -> str:
    """A shallowWaterFoam log in its sources' order (v2406 shallowWaterFoam.C, createFields.H,
    CourantNo.H, pimpleControl.C), with squareBump's fvSolution (PCG/DIC on h, smoothSolver on
    hU, 3 outer correctors) and deltaT 0.1: pimpleControl's line, createFields' lines,
    "Starting time loop", then per step the step line (`"\\n Time = " << timeName()`), its
    two Courant lines (lower-case `number`, as CourantNo.H prints them), per outer corrector
    `PIMPLE: iteration` and the hUx, hUy and h solves, `ExecutionTime`."""
    out = [_banner(SHALLOW), "Create time\n\nCreate mesh for time = 0\n\n",
           ("\nPIMPLE: no residual control data found. Calculations will employ 3 corrector "
            "loops\n\n"),
           "\nReading gravitationalProperties\nReading field h\n\n",
           "Reading field h0 if present\n\nCreating field hU\n\nReading field U\n\n",
           "Creating field hTotal for post processing\n\n",
           "Reading/calculating face flux field phi\n\nCreating Coriolis Force\n",
           "\nStarting time loop\n\n"]
    for i in range(1, steps + 1):
        t = f"{i * 0.1:g}"
        r = 0.7 ** i
        out.append(f"\n{marker}{t}\n\n"
                   f"Courant number mean: {0.01 * i:g} max: {0.02 * i:g}\n"
                   f"Gravity wave Courant number max: 0.5\n")
        for k in range(1, 4):
            q = r * 0.1 ** (k - 1)
            out.append(f"PIMPLE: iteration {k}\n"
                       f"smoothSolver:  Solving for hUx, Initial residual = {q:g}, "
                       f"Final residual = {q * 0.1:g}, No Iterations 2\n"
                       f"smoothSolver:  Solving for hUy, Initial residual = {q:g}, "
                       f"Final residual = {q * 0.1:g}, No Iterations 2\n"
                       f"DICPCG:  Solving for h, Initial residual = {q:g}, "
                       f"Final residual = {q * 0.01:g}, No Iterations 5\n")
        out.append(f"ExecutionTime = {i * 0.01:.2f} s  ClockTime = 0 s\n\n")
    if end:
        out.append("End\n\n")
    return "".join(out)


def _twin(text: str, marker: str) -> str:
    """The same log with `Time = ` where the solver printed its own marker."""
    return re.sub(rf"^{re.escape(marker)}", "Time = ", text, flags=re.MULTILINE)


def _steps(events):
    return [e.payload for e in events if e.kind is EventKind.RESIDUAL]


# --------------------------------------------------------------------------- 1. the table
def test_the_markers_are_the_sources_three():
    assert solvers.V2406_STEP_MARKER == {
        ELECTRO: "Iteration = ", SOLID: "Iteration: ", SOLID_EQ: "Iteration: ",
        SHALLOW: " Time = "}
    pairs = (forks.V2406, forks.Pair("esi", "v2512"), forks.Pair("esi", "v2606"))
    for pair in pairs:
        assert solvers.step_marker(ELECTRO, pair=pair) == "Iteration = "
        assert solvers.step_marker(SOLID, pair=pair) == "Iteration: "
        assert solvers.step_marker(SOLID_EQ, pair=pair) == "Iteration: "
        assert solvers.step_marker(SHALLOW, pair=pair) == " Time = "
        for other in ("simpleFoam", "icoFoam", "laplacianFoam", "blockMesh", None, ""):
            assert solvers.step_marker(other, pair=pair) is None
    # a solver named with its directory, as an Exec line may write it
    assert solvers.step_marker("/opt/bin/electrostaticFoam", pair=forks.V2406) == "Iteration = "


def test_a_pair_with_no_table_knows_no_marker():
    for pair in (None, forks.Pair("foundation", "12"), forks.Pair("esi", "v1912")):
        assert solvers.step_marker(ELECTRO, pair=pair) is None
        assert solvers.step_marker(SHALLOW, pair=pair) is None


# --------------------------------------------------------------------------- 2. one reading
def test_the_marker_is_the_exec_lines_solvers():
    assert checks.LOG_STEP_MARKER == "log.step_marker"
    assert checks.LOG_STEP_MARKER not in checks.NEXT
    assert checks.PROMOTED[checks.LOG_STEP_MARKER] == "1.1.0"
    assert checks.enabled(checks.LOG_STEP_MARKER)
    text = _electro()
    assert log_step_marker(text, "next") == "Iteration = "
    assert log_step_marker(_solid(), "next") == "Iteration: "
    assert log_step_marker(_shallow(), "next") == " Time = "
    assert log_step_marker(text, "default") == "Iteration = "
    assert log_step_marker(text, "0.8.0") is None
    # another solver's Exec line, or none: no marker, whatever the text prints
    assert log_step_marker(text.replace(f"Exec   : {ELECTRO}", "Exec   : simpleFoam"),
                           "next") is None
    assert log_step_marker(re.sub(r"^Exec .*\n", "", text, flags=re.MULTILINE), "next") is None
    # the last Exec line naming a solver decides (blockMesh then the solver, in one log)
    both = _banner("blockMesh") + "End\n\n" + text
    assert log_step_marker(both, "next") == "Iteration = "
    # a banner with no version read (no pair): no table, no marker
    unread = re.sub(r"^(Build|\|.*Version).*\n", "", text, flags=re.MULTILINE)
    assert forks.pair_of(forks.read(unread, deep=True)) is None
    assert log_step_marker(unread, "next") is None


# --------------------------------------------------------------------------- 3. the parser
@pytest.mark.parametrize("make,marker", [(_electro, "Iteration = "), (_solid, "Iteration: "),
                                         (_shallow, " Time = ")])
def test_the_parser_reads_the_marker_as_a_step(make, marker):
    text = make()
    off = _steps(LogParser("r").parse_text(text))
    assert all(p.iteration is None for p in off)              # as before: no step numbered
    on = LogParser("r", step_marker=marker).parse_text(text)
    twin = LogParser("r").parse_text(_twin(text, marker))
    assert [(e.kind, e.payload, e.ts_sim) for e in on] == \
        [(e.kind, e.payload, e.ts_sim) for e in twin]
    steps = _steps(on)
    want = list(range(1, len(steps) + 1))
    if make is _shallow:
        # A whole time (`Time = 1`) is read as the step's index, as on any `Time =` log
        # (parser.py, "steady solvers print integer 'Time'"): the twin's numbering, unchanged.
        want = [int(p.time) if p.time == int(p.time) else n for n, p in enumerate(steps, 1)]
        assert want[9] == 1 and want[10] == 11
    assert [p.iteration for p in steps] == want
    first = {_electro: 5e-05, _solid: 1.0, _shallow: 0.1}[make]
    assert steps[0].time == pytest.approx(first)


# --------------------------------------------------------------------------- 4. the verdict
@pytest.mark.parametrize("make,marker", [(_electro, "Iteration = "), (_solid, "Iteration: "),
                                         (lambda: _solid(program=SOLID_EQ), "Iteration: "),
                                         (_shallow, " Time = ")])
def test_a_marker_log_is_judged_as_its_time_twin_under_next(tmp_path, make, marker):
    text = make()
    log, twin = tmp_path / "run.log", tmp_path / "twin.log"
    log.write_text(text)
    twin.write_text(_twin(text, marker))
    got, want = verify_path(log, checks="next"), verify_path(twin, checks="next")
    assert (got.verdict, got.rule, got.grade) == (want.verdict, want.rule, want.grade)
    assert got.rule != "VER-5.15"


@pytest.mark.usefixtures("checks_as_100")
def test_under_1_0_xs_default_no_marker_is_read():
    assert checks.NEXT[checks.LOG_STEP_MARKER] == "1.1.0"
    assert not checks.enabled(checks.LOG_STEP_MARKER)
    assert log_step_marker(_electro(), "default") is None
    assert log_step_marker(_electro(), "next") == "Iteration = "


@pytest.mark.parametrize("make,marker", [(_electro, "Iteration = "), (_solid, "Iteration: "),
                                         (_shallow, " Time = ")])
def test_the_default_judges_a_marker_log_as_next_does(tmp_path, make, marker):
    """From 1.1.0 the default reads the marker: the verdict `next` gives, its time twin's."""
    log, twin = tmp_path / "run.log", tmp_path / "twin.log"
    log.write_text(make())
    twin.write_text(_twin(make(), marker))
    got, nxt, want = verify_path(log), verify_path(log, checks="next"), verify_path(twin)
    assert (got.verdict, got.rule, got.grade) == (nxt.verdict, nxt.rule, nxt.grade) == \
        (want.verdict, want.rule, want.grade)
    assert got.rule != "VER-5.15"


@pytest.mark.parametrize("make", [_electro, _solid, _shallow])
def test_1_0_xs_default_reads_a_marker_log_as_before(tmp_path, monkeypatch, make):
    from tests.conftest import apply_checks_as_100

    log = tmp_path / "run.log"
    log.write_text(make())
    v = verify_path(log, checks="0.8.0")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.15")
    apply_checks_as_100(monkeypatch)
    v = verify_path(log)
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.15")
    monkeypatch.setattr(checks, "enabled", _all_but(checks.enabled, checks.LOG_STEP_MARKER))
    v = verify_path(log, checks="next")
    assert (v.verdict, v.rule) == ("insufficient", "VER-5.15")


def _all_but(enabled, name):
    """`enabled` with `name` off in every mode: `next` with the switch alone off."""
    def wrapped(n, mode="default"):
        return False if n == name else enabled(n, mode)
    return wrapped


# --------------------------------------------------------------------------- 5. every other log
def test_a_stray_marker_line_in_another_solvers_log_changes_nothing():
    real = SIMPLE.read_text()
    first = real.index("\nTime = ") + 1
    stray = real[:first] + "Iteration = 7\n\n" + real[first:]
    stray = stray.replace("\nTime = 2\n", "\nIteration: 2\nTime = 2\n", 1)
    assert log_step_marker(stray, "next") is None
    p = LogParser("r", step_marker=log_step_marker(stray, "next"))
    assert [(e.kind, e.payload) for e in p.parse_text(stray)] == \
        [(e.kind, e.payload) for e in LogParser("r").parse_text(stray)]
    # and its verdict is the same in both modes' readings of the end
    assert verdict_exit_code(stray, None, "next") == verdict_exit_code(stray, None, "default")


def test_a_stray_marker_line_after_a_marker_solver_is_not_read_by_another_solver(tmp_path):
    """A log of blockMesh, then the marker solver, then simpleFoam: the last Exec line naming a
    solver is simpleFoam's, so `Time =` is the marker and the `Iteration` lines are not read."""
    text = _electro(5) + SIMPLE.read_text()
    assert log_step_marker(text, "next") is None


# --------------------------------------------------------------------------- 6. the end
def test_a_utility_end_before_a_cut_marker_run_is_not_its_end():
    cut = _banner("blockMesh") + "\nEnd\n\n" + _electro(10, end=False)
    whole = _banner("blockMesh") + "\nEnd\n\n" + _electro(10)
    assert verdict_exit_code(cut, None, "next") is None
    assert verdict_exit_code(whole, None, "next") == 0
    # the default from 1.1.0 reads it as `next` does
    assert verdict_exit_code(cut, None, "default") is None
    assert verdict_exit_code(whole, None, "default") == 0
    # under 0.8.0's default and 1.0.x's, as before: any `End` (no `Time =` step in the log)
    assert verdict_exit_code(cut, None, "0.8.0") == 0
    from tests.conftest import apply_checks_as_100

    with pytest.MonkeyPatch.context() as mp:
        apply_checks_as_100(mp)
        assert verdict_exit_code(cut, None, "default") == 0


def test_a_utility_end_before_a_cut_shallow_water_run_is_not_its_end():
    """shallowWaterFoam's ` Time = ` line is a step to VER-3a's end whatever the switch
    (`_TIME_STEP` reads a blank-prefixed `Time =`); under `next` its marker says the same."""
    cut = _banner("blockMesh") + "\nEnd\n\n" + _shallow(10, end=False)
    whole = _banner("blockMesh") + "\nEnd\n\n" + _shallow(10)
    assert verdict_exit_code(cut, None, "next") is None
    assert verdict_exit_code(whole, None, "next") == 0


def test_a_shallow_water_marker_reads_no_other_log():
    """Another solver's log with a blank-prefixed `Time =` (foamMultiRun's lines behind their
    prefix) keeps its reading: the marker is shallowWaterFoam's only, by its Exec line."""
    real = SIMPLE.read_text()
    stray = real.replace("\nTime = 2\n", "\n Time = 2\nTime = 2\n", 1)
    assert log_step_marker(stray, "next") is None


def test_a_cut_marker_run_is_not_accepted_under_next(tmp_path):
    log = tmp_path / "run.log"
    log.write_text(_banner("blockMesh") + "\nEnd\n\n" + _electro(40, end=False))
    assert verify_path(log, checks="next").verdict != "accept"


# --------------------------------------------------------------------------- 7. the log found
def test_a_marker_run_ranks_as_a_solve_under_next(tmp_path):
    """A case holding the marker solver's log and a newer log of an application that is no known
    utility and prints `Time =` (a converter): under `next` the solve is chosen; its rank is a
    solve's (2), where by the default it was an unknown's (1)."""
    import os

    from courant.cli import tail

    case = tmp_path / "case"
    case.mkdir()
    solve = case / f"log.{ELECTRO}"
    solve.write_text(_electro())
    conv = case / "log.foamDataToSomething"
    conv.write_text(_banner("foamDataToSomething") + "Time = 0.001\n\nTime = 0.002\n\nEnd\n")
    os.utime(solve, (1_000_000, 1_000_000))
    os.utime(conv, (2_000_000, 2_000_000))
    assert tail._rank_head(solve, solve.read_text(), tail._UTILITIES) == 1
    assert tail._rank_head(solve, solve.read_text(), tail._UTILITIES,
                           step_marker=True) == 2
    assert tail.find_log(case, checks="next") == solve


def test_a_gz_marker_log_reads_the_same(tmp_path):
    log = tmp_path / "log.electrostaticFoam.gz"
    log.write_bytes(gzip.compress(_electro().encode()))
    plain = tmp_path / "plain.log"
    plain.write_text(_twin(_electro(), "Iteration = "))
    got, want = verify_path(log, checks="next"), verify_path(plain, checks="next")
    assert (got.verdict, got.rule) == (want.verdict, want.rule)
