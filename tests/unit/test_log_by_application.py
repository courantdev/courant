"""TRD APL-10 (G-UNIT-LOG-APP): the solver's log is the application's, behind `--checks next`
(`log.by_application`).

RRD RM-39: `incompressible/icoFoam/elbow` was judged on `log.foamDataToFluent`. Its Allrun runs
`fluentMeshToFoam`, then `icoFoam`, then `foamMeshToFluent` and `foamDataToFluent`; the last
prints `Time = ` for each time it converts, is no known utility, and is the newest, so
`courant.cli.tail.find_log` ranked it level with the solve and took it. Under `next` `find_log`
ranks first the log whose `Exec` line names `system/controlDict`'s `application`, then one whose
`Exec` names a solver of the version's tables (VER-21), then as before. Under the default nothing
changes.

The logs and decks here are written by the tests in the shapes v2406 prints (the banner's
`Exec   :` and `nProcs :` lines, `Time = `, `Solving for`); no tutorial case is read (RM-40's
held-out populations are untouchable).
"""

from __future__ import annotations

import gzip
import os
from pathlib import Path

import pytest

from courant.case.reads import recording
from courant.cli.tail import choose_log, find_log
from courant.verify.checks import LOG_BY_APPLICATION, NEXT


def _banner(program: str, args: str = "", nprocs: int | None = None) -> list[str]:
    lines = ["/*---------------------------------------------------------------------------*\\",
             "| =========                 |                                                 |",
             "Build  : _abcdef-20240625 OPENFOAM=2406 version=2406",
             f"Exec   : {program}{(' ' + args) if args else ''}",
             "Date   : Nov 18 2026", "Host   : node0"]
    if nprocs:
        lines.append(f"nProcs : {nprocs}")
    return lines + ["", "Create time", ""]


def _solve(program: str, args: str = "", nprocs: int | None = None) -> str:
    out = _banner(program, args, nprocs) + ["Starting time loop", ""]
    for i in range(1, 4):
        out += [f"Time = {0.05 * i:g}", "",
                "Courant Number mean: 0.1 max: 0.4",
                ("smoothSolver:  Solving for Ux, Initial residual = 0.01, "
                 "Final residual = 1e-06, No Iterations 2"),
                ("DICPCG:  Solving for p, Initial residual = 0.01, "
                 "Final residual = 1e-07, No Iterations 9"),
                f"ExecutionTime = {0.01 * i:.2f} s  ClockTime = {i} s", ""]
    return "\n".join(out + ["End", ""])


def _converter(program: str) -> str:
    """A post-solve converter that prints `Time = ` for each time it reads, as foamDataToFluent
    does."""
    out = _banner(program)
    for t in ("0", "0.05", "0.1", "0.15"):
        out += [f"Time = {t}", "    Converting U", "    Converting p", ""]
    return "\n".join(out + ["End", ""])


def _no_loop(program: str) -> str:
    """A solver run with no time loop (potentialFoam): its banner ranks 1, below a solve."""
    return "\n".join(_banner(program) + ["Calculating potential flow",
                                          ("GAMG:  Solving for Phi, Initial residual = 1, "
                                           "Final residual = 0.001, No Iterations 9"),
                                          "End", ""])


def _utility(program: str) -> str:
    return "\n".join(_banner(program) + ["Reading mesh", "", "End", ""])


def _control_dict(application: str) -> str:
    return ("FoamFile\n{\n    version 2.0;\n    format ascii;\n    class dictionary;\n"
            "    object controlDict;\n}\n\n"
            f"application     {application};\nstartFrom startTime;\nstartTime 0;\n"
            "stopAt endTime;\nendTime 0.15;\ndeltaT 0.05;\nwriteControl timeStep;\n"
            "writeInterval 1;\n")


def _case(tmp_path: Path, logs: list[tuple[str, str]], application: str | None = None) -> Path:
    """A case whose logs are written oldest first; `application` in its controlDict."""
    case = tmp_path / "case"
    (case / "system").mkdir(parents=True)
    if application is not None:
        (case / "system" / "controlDict").write_text(_control_dict(application))
    for i, (name, text) in enumerate(logs):
        path = case / name
        if name.endswith(".gz"):
            path.write_bytes(gzip.compress(text.encode(), mtime=0))
        else:
            path.write_text(text)
        os.utime(path, (1_000_000 + 10 * i, 1_000_000 + 10 * i))     # later in the list is newer
    return case


ELBOW = [("log.fluentMeshToFoam", _utility("fluentMeshToFoam")),
         ("log.icoFoam", _solve("icoFoam")),
         ("log.foamMeshToFluent", _utility("foamMeshToFluent")),
         ("log.foamDataToFluent", _converter("foamDataToFluent"))]


def test_the_name_shipped_behind_next_and_is_on_by_default_from_0_8_0():
    """Behind `--checks next` after 0.7.0, promoted at 0.8.0 (GATE-13; S, 25 Nov 2026)."""
    from courant.verify import checks

    assert checks.PROMOTED[LOG_BY_APPLICATION] == "0.8.0" and LOG_BY_APPLICATION not in NEXT
    assert LOG_BY_APPLICATION == "log.by_application" and checks.enabled(LOG_BY_APPLICATION)


# ---------------------------------------------------------------- RM-39's elbow
@pytest.mark.usefixtures("checks_as_070")
def test_elbow_default_keeps_the_converter_as_0_7_0_did(tmp_path):
    """Pinned: the default's ranking is 0.7.0's, the finding RM-39 measured."""
    case = _case(tmp_path, ELBOW, application="icoFoam")
    assert find_log(case).name == "log.foamDataToFluent"
    assert find_log(case, finished=True).name == "log.foamDataToFluent"


def test_elbow_next_takes_the_applications_log(tmp_path):
    case = _case(tmp_path, ELBOW, application="icoFoam")
    assert find_log(case, checks="next").name == "log.icoFoam"
    assert find_log(case, checks="next", finished=True).name == "log.icoFoam"


@pytest.mark.usefixtures("checks_as_070")
def test_elbow_without_a_control_dict_takes_the_versions_solver(tmp_path):
    """No `application` read: a log whose `Exec` is one of the version's solvers still comes
    before a converter that is none (APL-10's second rank)."""
    case = _case(tmp_path, ELBOW, application=None)
    assert find_log(case).name == "log.foamDataToFluent"
    assert find_log(case, checks="next").name == "log.icoFoam"


# ---------------------------------------------------------------- the application comes first
@pytest.mark.usefixtures("checks_as_070")
def test_among_solver_runs_the_newest_wins_and_a_stale_application_is_recorded(tmp_path):
    """The copied cavity: controlDict still says icoFoam, the case was then run with pimpleFoam
    without editing it. The newer solve is the run; the application decides only against logs
    that are no solver run (review of T-SOLVER-LOG-APP, M2). That the application names an
    older solve is kept, for a later node to say."""
    case = _case(tmp_path, [("log.icoFoam", _solve("icoFoam")),
                            ("log.pimpleFoam", _solve("pimpleFoam"))], application="icoFoam")
    assert find_log(case).name == find_log(case, checks="next").name == "log.pimpleFoam"
    choice = choose_log(case, checks="next", finished=True)
    assert choice.log.name == "log.pimpleFoam" and choice.application == "icoFoam"
    assert choice.application_log.name == "log.icoFoam"
    assert choose_log(case).application is None and choose_log(case).application_log is None


def test_the_elbows_choice_records_no_other_solve(tmp_path):
    case = _case(tmp_path, ELBOW, application="icoFoam")
    choice = choose_log(case, checks="next")
    assert choice.log.name == "log.icoFoam" and choice.application_log is None


def test_a_newer_solve_of_another_solver_is_the_run_whatever_the_application(tmp_path):
    case = _case(tmp_path, [("log.pimpleFoam", _solve("pimpleFoam")),
                            ("log.scalarTransportFoam", _solve("scalarTransportFoam"))],
                 application="pimpleFoam")
    assert find_log(case).name == find_log(case, checks="next").name == (
        "log.scalarTransportFoam")
    assert choose_log(case, checks="next").application_log.name == "log.pimpleFoam"


def test_a_solve_outranks_a_known_solvers_run_with_no_time_loop(tmp_path):
    """Review M1: log.potentialFoam (a v2406 solver, no time loop: banner rank 1) must not beat
    a newer diverged solve of an in-house solver (rank 2). Solver or not breaks ties only among
    logs of equal rank."""
    case = _case(tmp_path, [("log.potentialFoam", _no_loop("potentialFoam")),
                            ("log.myFoam", _solve("myFoam"))])
    assert find_log(case).name == find_log(case, checks="next").name == "log.myFoam"
    case2 = _case(tmp_path / "two", [("log.potentialFoam", _no_loop("potentialFoam")),
                                     ("log.myFoam", _solve("myFoam"))], application="myFoam")
    assert find_log(case2, checks="next").name == "log.myFoam"


def test_a_gzipped_solve_outranks_a_plain_known_solvers_run_with_no_time_loop(tmp_path):
    case = _case(tmp_path, [("log.potentialFoam", _no_loop("potentialFoam")),
                            ("log.myFoam.gz", _solve("myFoam"))])
    assert find_log(case, finished=True).name == "log.myFoam.gz"
    assert find_log(case, checks="next", finished=True).name == "log.myFoam.gz"


def test_a_custom_application_is_named_by_its_control_dict(tmp_path):
    """An in-house solver is in no table, but the case names it."""
    case = _case(tmp_path, [("log.myInHouseFoam", _solve("myInHouseFoam")),
                            ("log.foamDataToFluent", _converter("foamDataToFluent"))],
                 application="myInHouseFoam")
    assert find_log(case, checks="next").name == "log.myInHouseFoam"


@pytest.mark.usefixtures("checks_as_070")
def test_an_application_not_named_like_a_solver_is_a_solver_run(tmp_path):
    """`myCode` does not end in Foam: the case's controlDict says it is what ran, so it is a
    solver run and outranks a converter of equal rank."""
    case = _case(tmp_path, [("log.myCode", _solve("myCode")),
                            ("log.foamDataToFluent", _converter("foamDataToFluent"))],
                 application="myCode")
    assert find_log(case).name == "log.foamDataToFluent"                       # 0.7.0
    assert find_log(case, checks="next").name == "log.myCode"


def test_an_application_whose_log_is_absent_falls_to_the_versions_solver(tmp_path):
    case = _case(tmp_path, ELBOW, application="pimpleFoam")
    assert find_log(case, checks="next").name == "log.icoFoam"


def test_an_application_whose_log_is_absent_and_no_solver_log_ranks_as_before(tmp_path):
    case = _case(tmp_path, [("log.fluentMeshToFoam", _utility("fluentMeshToFoam")),
                            ("log.foamDataToFluent", _converter("foamDataToFluent"))],
                 application="icoFoam")
    assert find_log(case, checks="next").name == "log.foamDataToFluent"
    assert find_log(case).name == "log.foamDataToFluent"


def test_a_utility_log_is_never_the_runs_whatever_the_application_says(tmp_path):
    """A known utility ranks 0 in either mode; naming it the application does not make it a
    solve."""
    case = _case(tmp_path, [("log.blockMesh", _utility("blockMesh"))], application="blockMesh")
    assert find_log(case, checks="next") is None
    assert find_log(case) is None


def test_a_post_process_run_of_the_application_is_not_its_solve(tmp_path):
    case = _case(tmp_path, [("log.simpleFoam", _solve("simpleFoam")),
                            ("log.wallHeatFlux", _solve("simpleFoam", "-postProcess -func w"))],
                 application="simpleFoam")
    assert find_log(case, checks="next").name == "log.simpleFoam"


# ---------------------------------------------------------------- a parallel case
@pytest.mark.usefixtures("checks_as_070")
def test_a_parallel_case_takes_the_parallel_solve(tmp_path):
    case = _case(tmp_path, [("log.blockMesh", _utility("blockMesh")),
                            ("log.decomposePar", _converter("decomposePar")),
                            ("log.simpleFoam", _solve("simpleFoam", "-parallel", 4)),
                            ("log.reconstructPar", _converter("reconstructPar")),
                            ("log.foamDataToFluent", _converter("foamDataToFluent"))],
                 application="simpleFoam")
    assert find_log(case, checks="next").name == "log.simpleFoam"
    assert find_log(case).name == "log.foamDataToFluent"                       # 0.7.0


def test_a_parallel_case_without_a_converter_is_unchanged(tmp_path):
    case = _case(tmp_path, [("log.decomposePar", _converter("decomposePar")),
                            ("log.simpleFoam", _solve("simpleFoam", "-parallel", 4)),
                            ("log.reconstructPar", _converter("reconstructPar"))],
                 application="simpleFoam")
    assert find_log(case).name == find_log(case, checks="next").name == "log.simpleFoam"


# ---------------------------------------------------------------- a gzipped log, `finished`
@pytest.mark.usefixtures("checks_as_070")
def test_a_gzipped_application_log_is_not_hidden_by_a_plain_converter(tmp_path):
    """`finished` (courant verify, packs, the pre-check): the application's log kept as
    `log.icoFoam.gz`, a plain converter's beside it."""
    case = _case(tmp_path, [("log.icoFoam.gz", _solve("icoFoam")),
                            ("log.foamDataToFluent", _converter("foamDataToFluent"))],
                 application="icoFoam")
    assert find_log(case, finished=True).name == "log.foamDataToFluent"         # 0.7.0
    assert find_log(case, checks="next", finished=True).name == "log.icoFoam.gz"
    assert find_log(case, checks="next").name == "log.foamDataToFluent"         # live: no .gz


def test_a_plain_application_solve_reads_no_gz(tmp_path):
    case = _case(tmp_path, [("log.icoFoam", _solve("icoFoam")),
                            ("log.foamDataToFluent.gz", _converter("foamDataToFluent"))],
                 application="icoFoam")
    with recording(case) as reads:
        assert find_log(case, checks="next", finished=True).name == "log.icoFoam"
    assert not any(p.endswith(".gz") for p in reads.paths())


# ---------------------------------------------------------------- the reading of controlDict
@pytest.mark.usefixtures("checks_as_070")
def test_control_dict_is_read_only_under_next_and_noted_in_the_manifest(tmp_path):
    case = _case(tmp_path, ELBOW, application="icoFoam")
    with recording(case) as reads:
        find_log(case, finished=True)
    assert not any(p.endswith("controlDict") for p in reads.paths())
    with recording(case) as reads:
        find_log(case, checks="next", finished=True)
    assert any(p.endswith(os.path.join("system", "controlDict")) for p in reads.paths())


def test_an_unreadable_control_dict_is_no_application(tmp_path):
    """A controlDict that cannot be parsed names no application; the version's solver still
    comes first."""
    case = _case(tmp_path, ELBOW, application=None)
    (case / "system" / "controlDict").write_text("application icoFoam\n{{{ not a dictionary")
    assert find_log(case, checks="next").name == "log.icoFoam"


def test_a_control_dict_that_is_a_directory_is_no_application(tmp_path):
    case = _case(tmp_path, ELBOW, application=None)
    (case / "system" / "controlDict").mkdir()
    assert find_log(case, checks="next").name == "log.icoFoam"
