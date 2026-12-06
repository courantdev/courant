"""T-REL-REVIEW log-1 (TRD VER-24's section, P-LOG-SECTIONS): a child process's banner and its own
`End`, after which the solver goes on (its next `Time =` line, a FOAM FATAL ERROR, a stack trace, a
signal line), ends nothing: the solver's section is not cut at the child's banner, so the solver's
own crash is read and the run is rejected (VER-5.2) from a case directory under the default, as the
same log given as the path is.

Built from the committed real solve `tests/fixtures/real_openfoam/duct/converged` (rhoSimpleFoam,
v2406): its log through step 60, then a child (`foamDictionary`, a `systemCall` function object's
utility writing to the solver's stdout: its banner, its output and its `End`), then the solver's
`Time = 61` and its crash (A3: a sigFpe stack trace; A2: a FOAM FATAL ERROR block), the review's
two shapes. The legitimate cuts (a utility before or after the solver, a child at the last write
then a utility, a killed solver then a utility) are tested in `test_rm40_rejudged.py` and
`test_log_by_content.py` and keep their verdicts.
"""

from __future__ import annotations

import gzip
import shutil
from pathlib import Path

import pytest

from courant.cli.tail import solver_section
from courant.verify import verify_path
from courant.watcher.parser import starts_section

ROOT = Path(__file__).resolve().parents[2]
DUCT = ROOT / "tests" / "fixtures" / "real_openfoam" / "duct" / "converged"
LOG = gzip.decompress((DUCT / "log.rhoSimpleFoam.gz").read_bytes()).decode()

#: The log through step 60's `ExecutionTime` line.
_AT = LOG.index("ExecutionTime", LOG.index("\nTime = 60\n"))
HEAD = LOG[:LOG.index("\n", _AT) + 1]
#: The solver's own banner, through `Create time`, as the child's (another program's `Exec :`).
_BANNER = LOG[:LOG.index("Create time\n") + len("Create time\n")]
CHILD = (_BANNER.replace("Exec   : rhoSimpleFoam",
                         "Exec   : foamDictionary -entry deltaT -value system/controlDict")
         + "\n1\nEnd\n\n")
assert CHILD.count("Exec   : foamDictionary") == 1

STACK = ("\nTime = 61\n\n"
         "#0  Foam::error::printStack(Foam::Ostream&) at ??:?\n"
         "#1  Foam::sigFpe::sigHandler(int) at ??:?\n"
         "#2  ? in /lib64/libc.so.6\n"
         "Floating point exception (core dumped)\n")
FATAL = ("\nTime = 61\n\n\n"
         "--> FOAM FATAL ERROR: (openfoam-2406)\n"
         "    Maximum number of iterations exceeded\n\n"
         "    From Foam::scalar Foam::species::thermo<Thermo, Type>::T(...) const\n\n"
         "FOAM exiting\n\n")
SHAPES = {"A3-signal": STACK, "A2-fatal": FATAL}


def _case(tmp: Path, log: str) -> Path:
    case = tmp / "duct"
    shutil.copytree(DUCT, case, ignore=shutil.ignore_patterns("log.*"))
    (case / "log.rhoSimpleFoam").write_text(log)
    return case


@pytest.mark.parametrize("shape", list(SHAPES))
def test_a_childs_end_then_the_solvers_crash_is_not_a_section_end(shape):
    log = HEAD + CHILD + SHAPES[shape]
    at = log.index("Exec   : foamDictionary")
    assert not starts_section(log, at, len(log))
    assert solver_section(log) is None


@pytest.mark.parametrize("shape", list(SHAPES))
def test_a_case_directory_is_rejected_as_its_log_given_as_the_path(tmp_path, shape):
    """The review's A2 and A3: rejected VER-5.2 under the default from the case directory (was
    insufficient VER-5.16, the solver's crash dropped with the child's section), as under 0.8.0
    and as the log given as the path."""
    case = _case(tmp_path, HEAD + CHILD + SHAPES[shape])
    for path in (case, case / "log.rhoSimpleFoam"):
        for checks in ("default", "next", "0.8.0"):
            v = verify_path(path, checks=checks)
            assert (v.verdict, v.rule) == ("reject", "VER-5.2"), (path.name, checks)


@pytest.mark.parametrize("after", [
    "",                                                     # the log ends at the utility's End
    "\n\n",
    "Finalising parallel run\n",                            # a parallel run's closing line
    "[node01:4711] 3 more processes have sent help message help-mpi.txt\n",
])
def test_a_utility_whose_end_is_all_that_follows_still_starts_a_section(after):
    """The safe side kept: a solver killed mid-run, then a utility printing its own `End` (and
    nothing of the solver after it): the section ends at the utility's banner."""
    log = HEAD + CHILD + after
    at = log.index("Exec   : foamDictionary")
    assert starts_section(log, at, len(log))
    start, end, _ = solver_section(log)
    assert (start, end) == (0, len(HEAD))


def test_a_utility_before_the_next_application_still_starts_a_section():
    """A utility run before the solver (its `End`, then the solver's banner box): the box's lines
    above the solver's `Exec :` are not the utility's application going on."""
    utility = CHILD
    log = utility + LOG
    at = log.index("Exec   : foamDictionary")
    stop = log.index("Exec   : rhoSimpleFoam")
    assert starts_section(log, at, stop)
    start, end, _ = solver_section(log)
    assert (start, end) == (len(utility), len(log))
