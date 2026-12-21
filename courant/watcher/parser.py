"""Log/residual parser — raw OpenFOAM solver output -> structured Events.

This is the Watcher's parsing layer (Master Tech Architecture §8.1): a regex +
state-machine parser that turns solver stdout into typed Events. It is streaming:
feed it chunks as they arrive from the sandbox, and it yields Events as complete
information becomes available, buffering partial trailing lines.

It NEVER emits free-form prose — only structured fields, with byte offsets back
into the raw log for provenance. Anomaly detection over residual *history*
(slope, plateau, wall stall) lives in ``anomaly.py``; this module handles the
per-line facts and per-line NaN/Inf divergence.
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from courant.events import (
    ContinuityErrors,
    CrashPayload,
    DivergencePayload,
    Event,
    EventKind,
    ResidualPayload,
    Severity,
    WarnPayload,
)
from courant.forks import V2406

if TYPE_CHECKING:
    from typing import TypeGuard

# --- Regexes (compiled once) ------------------------------------------------

_RE_TIME = re.compile(r"^Time = (\S+)")
#: The **bulk** Courant number, and only that one.
#:
#: `(?<![A-Za-z] )` is the whole fix. Multiphase and compressible solvers print
#: more than one Courant number per step, and this pattern matched every one of
#: them by substring — so on `interFoam` the line
#:
#:     Interface Courant Number mean: 0.0421794 max: 0.762621
#:
#: matched, landed in the same step as the bulk reading that preceded it, and
#: **overwrote it**. Measured on a real `damBreak` run: the parser reported a
#: peak Courant of 1.11447, which is the interface peak exactly; the true bulk
#: peak was 1.24333. Every CFL check, the stability verdict, and the timestep
#: the fix proposer computes were all reading the wrong number on every VOF
#: case — and reading one that stays *low* while the bulk number is the one that
#: breaks a solve, so it fails silently and in the dangerous direction.
#:
#: The interface number is a real control (`maxAlphaCo`) and deserves its own
#: reading eventually. Conflating the two is what could not stand.
_RE_COURANT = re.compile(
    r"(?<![A-Za-z] )Courant Number mean:\s*(\S+)\s+max:\s*(\S+)")
_RE_DELTAT = re.compile(r"^deltaT = (\S+)")
#: A mesh-motion solver's solve (src/fvMotionSolver: the displacement solvers solve
#: `cellDisplacement`, the velocity solvers `cellMotionU`, a component solver one component of
#: either; `courant.case.solvers.NON_FLOW_FAMILIES["motion"]`), which `mesh.update()` runs in a
#: rhoCentralFoam pass before its central line (`central_courant`, rule (1)).
_RE_MOTION_SOLVE = re.compile(r"Solving for (?:cellDisplacement|cellMotionU)\w*,")
#: `[\w.]+`, not `\w+`. OpenFOAM field names contain dots — `alpha.water`,
#: `alpha.air`, `U.air`, `T.solid` — and `\w` excludes `.`, so
#:
#:     smoothSolver:  Solving for alpha.water, Initial residual = 0.0095, ...
#:
#: never matched. On a real `interFoam/damBreak` run the parser produced 121
#: residual steps carrying `p_rgh` and `pcorr` and nothing else: the phase
#: fraction — the field that *is* the free surface, and the whole point of a VOF
#: solve — was invisible. `worst_final_residual` then reported 5.3e-04 from the
#: pressure alone and called the run converged while `alpha.water` sat above
#: 1e-02 throughout.
#:
#: Every multiphase and multi-region solver OpenFOAM ships names fields this way.
#:
#: The field-name pattern is one constant, `FIELD_NAME`, which every residual-line regex here and
#: `courant.verify.reading._RESIDUAL_LINE` are built from (TRD VER-46). `SCOPED_FIELD_NAME` adds
#: `:`, for the scoped names a library prints (`IOobject::scopedName`: MPPIC's packing model solves
#: `kinematicCloud:alpha`, Implicit.C:52 and :215); read only under `log.scoped_names`
#: (`LogParser(scoped=True)`, behind `--checks next`). `@` is in neither, so it stays the region
#: separator alone (`REGION_SEPARATOR`).
FIELD_NAME = r"[\w.]+"
SCOPED_FIELD_NAME = r"[\w.:]+"
_RE_RESIDUAL = re.compile(
    r"Solving for (" + FIELD_NAME + r"),\s*Initial residual = (\S+),\s*Final residual = (\S+),"
    r"\s*No Iterations (\d+)"
)
#: `_RE_RESIDUAL` reading a scoped name too (`log.scoped_names`).
_RE_SCOPED_RESIDUAL = re.compile(_RE_RESIDUAL.pattern.replace(FIELD_NAME, SCOPED_FIELD_NAME))
#: The region headers v2406's multi-region solvers print before solving a region (read from
#: `chtMultiRegionFoam.C`, `chtMultiRegionSimpleFoam.C`, `chtMultiRegionTwoPhaseEulerFoam.C` and
#: their `solveFluid.H`, `solveSolid.H`): `Solving for fluid region bottomAir`, `Solving for
#: solid region heater`. Every `Solving for <field>` line after one, up to the next header or the
#: next `Time =`, is that region's.
_REGION_HEADER = r"^[ \t]*Solving for (?:fluid|solid) region (\S+)[ \t]*$"
_RE_REGION = re.compile(_REGION_HEADER)
_RE_REGION_IN_TEXT = re.compile(_REGION_HEADER, re.MULTILINE)
#: The coupled energy solve, `Solving energy coupled regions`: one matrix across the coupled
#: regions, and in chtMultiRegionSimpleFoam each fluid region's pressure solve follows it with no
#: region header of its own. A residual printed there belongs to no region the log names.
_COUPLED_HEADER = r"^[ \t]*Solving energy coupled regions"
_RE_COUPLED = re.compile(_COUPLED_HEADER)
_RE_COUPLED_IN_TEXT = re.compile(_COUPLED_HEADER, re.MULTILINE)
#: `compressibleCourantNo.C` (chtMultiRegionFoam/fluid): `Region: bottomAir Courant Number mean:
#: 0.01 max: 0.3`, one line per fluid region. `_RE_COURANT` never matched it (the region name
#: precedes "Courant"), so v0.5.0 read no Courant number from a CHT log.
_RE_REGION_COURANT = re.compile(
    r"^Region: (\S+) Courant Number mean:\s*(\S+)\s+max:\s*(\S+)")
#: cavitatingFoam's own Courant line (v2406 applications/solvers/multiphase/cavitatingFoam/
#: CourantNo.H:59-62): `phi Courant Number mean: <mean> max: <max> acoustic max: <acoustic>`,
#: printed before every step (cavitatingFoam.C:77) and the one setDeltaT.H:39 divides `maxCo` by
#: (`maxCo/(CoNum + SMALL)`; the acoustic number against `maxAcousticCo`, a control of its own,
#: is not the step's Courant number). `_RE_COURANT`'s lookbehind refuses it ("phi" is a word
#: before the space), so before TRD VER-30 no Courant number was read from a cavitatingFoam log.
#: Read as the step's bulk Courant number under `phi_courant` (`reader.rm40_gaps`).
_RE_PHI_COURANT = re.compile(
    r"^phi Courant Number mean:\s*(\S+)\s+max:\s*(\S+)\s+acoustic max:\s*\S+")
#: rhoCentralFoam's own Courant line (v2406 applications/solvers/compressible/rhoCentralFoam/
#: centralCourantNo.H: `Info<< "Mean and max Courant Numbers = " << meanCoNum << " " << CoNum`),
#: the mean and the max of the wave-speed Courant number (`amaxSf`: |U| + c), computed with
#: `runTime.deltaTValue()` (centralCourantNo.H:38, 41; printed at 44). rhoCentralFoam.C (tag
#: OpenFOAM-v2406) prints it once each pass of its time loop, after setDeltaT.H (91, whose
#: `deltaT =` is setDeltaT.H:50), `++runTime` (93) and `mesh.update()` (96), at 184, and just
#: before its `Time =` (193): so it is the Courant number of the step that `Time =` opens, taken
#: with that step's own deltaT (unlike CourantNo.H's line, printed before setDeltaT.H with the
#: step just taken). Read as that step's under `central_courant` (TRD VER-30, part 2,
#: `log.central_courant`; P-LOG-SECTIONS; T-READERS-2-REAL). Under local time stepping (`if
#: (LTS)`, 186 to 191) it is computed with controlDict's deltaT, not a step's. `_RE_COURANT`
#: does not match it ("Courant Numbers =", not "Courant Number mean:").
_RE_CENTRAL_COURANT = re.compile(r"^Mean and max Courant Numbers = (\S+) (\S+)")

#: The (fork, version) pairs, as `courant.forks.Pair` holds them, whose rhoCentralFoam print order
#: was read from that version's rhoCentralFoam.C and seen on that version's own real runs (TRD
#: ADP-3: a log signature's form per fork and version, read from that version's sources;
#: ADP-3(b): one real run per fork per reader before it decides), each cited where it is listed:
#: each prints setDeltaT.H's `deltaT =` (an adaptive step), the mesh's update and motion, the
#: central line, then `Time =`, so each central value is the Courant number of the step whose
#: `Time =` follows it (`LogParser`, `central_courant`, rule (1)). On a pair not here, and on a
#: log whose pair was not read, the central line is not read (`central_order_read`; APL-8: a
#: pair whose table was not read answers "not known", never v2406's), and the reading check owes
#: "the Courant number the solver printed" (`courant.verify.reading`, item (d)).
#:
#: Read from source alone, so not here until one real rhoCentralFoam run of each is read
#: (ADP-3(b); T-READERS-2-REAL, open): Foundation 7 to 10, each read at the head
#: of its release's repository (github.com/OpenFOAM/OpenFOAM-<n>), not at each patch, print
#: v2406's order. OpenFOAM-7 (63349425), rhoCentralFoam.C: setDeltaT.H 76, runTime++ 77,
#: mesh.update() 80, centralCourantNo.H 161, `Time =` 169. OpenFOAM-8 (a86b07b9) and OpenFOAM-9
#: (d87800e1): 77, 78, 81, 162, 170. OpenFOAM-10 (89f925dc): setDeltaT.H 76, mesh.update() 79,
#: runTime++ 81, mesh.move() 84, centralCourantNo.H 165, `Time =` 173. Foundation 11 and 14
#: (heads 9cbf94f3, 50c794f9) ship `bin/rhoCentralFoam` as a script that runs `foamRun -solver
#: shockFluid`, whose `correctCoNum` prints `Courant Number mean: ... max:` (shockFluid.C:59 in
#: 11, :62 in 14), read as CourantNo.H's line is, so neither prints the central line. Not read
#: at all: ESI before v2406 and after it (v2412 and later: no ESI source tree on this machine),
#: Foundation 12, 13 and dev, and every other fork.
CENTRAL_ORDER_READ: frozenset[tuple[str, str]] = frozenset({
    # Tag OpenFOAM-v2406, rhoCentralFoam.C: setDeltaT.H 91, ++runTime 93, mesh.update() 96,
    # centralCourantNo.H 184, `Time =` 193 (T-READERS-2-REAL; RM-40's six kept logs, real runs).
    tuple(V2406),
})


def central_order_read(pair: tuple[str, str] | None) -> bool:
    """Whether rhoCentralFoam's print order was read from `pair`'s sources
    (`CENTRAL_ORDER_READ`), so its central line is read under `central_courant`; False for a
    pair not read and for None (a log whose fork or version was not read)."""
    return pair is not None and tuple(pair) in CENTRAL_ORDER_READ


#: The line a v2406 solver prints before its time loop (`Info<< "\nStarting time loop\n"`;
#: rhoCentralFoam.C, icoFoam.C, pimpleFoam.C): a utility prints none.
_RE_LOOP_START = re.compile(r"^Starting time loop[ \t\r]*$")
#: OpenFOAM.org's `foamMultiRun` (v11 on) prints no region header. Its `regionSolvers` sets
#: `Sout.prefix()`, which `prefixOSstream` writes at the start of every line (read on 21 Oct 2026
#: from OpenFOAM-11's and OpenFOAM-12's `regionSolvers.C`, `foamMultiRun.C` and
#: `prefixOSstream.C`): while a region's solver runs, the region's name padded with spaces to one
#: more character than the longest region name; elsewhere in the time loop
#: (`setGlobalPrefix`), that many spaces, the `Time =`, `deltaT =` and `ExecutionTime =` lines
#: among them. The banner and the setup, written before the regions' solvers exist, carry none.
#: The first `Time =` behind blanks gives the width.
_RE_PREFIXED_TIME = re.compile(r"^( +)Time = \S")
#: A prefix, once its width is known: a region's name and its padding, or blanks.
_RE_PREFIX = re.compile(r"^(\S*) +$")
#: The separator between a field and its region in a residual key under `regions=True`: `h@heater`.
#: `@` is outside both field-name patterns the residual lines are read with (`FIELD_NAME`,
#: `[\w.]+`, and `SCOPED_FIELD_NAME`, `[\w.:]+`), so no field read from a log carries one, and a
#: suffix keeps the field's own name first: `alpha.water@fluid` is still a volume fraction to
#: `is_volume_fraction`.
REGION_SEPARATOR = "@"
#: The volume fraction an MPPIC packing model solves for its cloud (`PackingModels/Implicit/
#: Implicit.C:52`, `IOobject::scopedName(owner().name(), "alpha")`, solved at :215;
#: `tests/fixtures/solvers/v2406-library.json`'s `selectable.packingModel`, `{word}:alpha`): the
#: cloud's `word`, the scope separator, `alpha`. Read only under `log.scoped_names`.
_PACKING_FRACTION = re.compile(FIELD_NAME + r":alpha")


def is_volume_fraction(field: str) -> bool:
    """Whether a residual key is a volume fraction's, whose initial residual tracks how far the
    fraction moved rather than how far the solution is from its equations, so no flow bar and
    no slope fit judges it (`verification.convergence`, `watcher.anomaly`, `live.engine`): a
    phase's (`alpha.water`, `alpha.air@fluid`, multiphaseInterFoam's `alphas`) or a packing
    model's (`kinematicCloud:alpha`, TRD VER-46). Still read, named and judged otherwise: a NaN
    in one is a divergence like any other. The one predicate; no reader keeps its own. The live
    engine reads it too, so its phase test is now case-insensitive (`Alpha.water`), where its
    own `_phase` was not."""
    lowered = field.lower()
    return (lowered.startswith("alpha.") or lowered == "alphas"
            or _PACKING_FRACTION.fullmatch(field.split(REGION_SEPARATOR, 1)[0]) is not None)
#: TRD VER-44 (`log.regions.coupled`, behind `--checks next`): the place a coupled energy solve's
#: residual is keyed under, `h@(coupled regions)`. OpenFOAM's `word` holds no blank and no
#: parenthesis, so it is never a region's name, and the trust boundary takes no word of it for one
#: (`redact.region_places` skips a key with a blank; `support._keyed_regions` reads a word).
COUPLED_PLACE = "(coupled regions)"


def _is_energy(name: str) -> bool:
    """Whether a printed name is the thermo's energy, `{energy}` as the solver tables read it
    (`solvers.names_field`, the one reading: h, e, ha or ea)."""
    from courant.case.solvers import names_field

    return bool(names_field("{energy}", name))


def regions_in(text: str) -> tuple[str, ...]:
    """The regions a multi-region log names in its headers, in the order they first appear."""
    return tuple(dict.fromkeys(m.group(1) for m in _RE_REGION_IN_TEXT.finditer(text)))


def has_coupled_solve(text: str) -> bool:
    """Whether the log has a coupled energy solve, whose residuals no region header names."""
    return _RE_COUPLED_IN_TEXT.search(text) is not None


#: `_RE_REGION_COURANT` and `_RE_PREFIXED_TIME` anywhere in a log, for `names_regions`.
_RE_REGION_COURANT_IN_TEXT = re.compile(_RE_REGION_COURANT.pattern, re.MULTILINE)
_RE_PREFIXED_TIME_IN_TEXT = re.compile(_RE_PREFIXED_TIME.pattern, re.MULTILINE)


def names_regions(text: str | None) -> bool:
    """Whether a log shows a multi-region run in any way this parser reads one: ESI's region
    headers (`regions_in`), its coupled energy solve, its `Region: <name> Courant Number` lines
    (compressibleCourantNo.C; a window of the log may hold one with no header), or a `Time =`
    behind foamMultiRun's prefix (`_RE_PREFIXED_TIME`). Every Courant number a multi-region log
    gives is read from such a line, so a log this says no of gave none of a region's (TRD
    VER-13a, `checkers.steady_courant`)."""
    t = text or ""
    return bool(regions_in(t) or has_coupled_solve(t)
                or _RE_REGION_COURANT_IN_TEXT.search(t) or _RE_PREFIXED_TIME_IN_TEXT.search(t))


#: A foamMultiRun residual line behind a region's prefix: the region's name, the padding, then the
#: linear solver's own line (`bottomAir DILUPBiCGStab:  Solving for h, Initial residual = ...`).
#: Its prefix names its region whether or not the prefix's width is known yet.
_RE_PREFIXED_RESIDUAL = re.compile(r"^(\S+) +\S+:\s+Solving for " + FIELD_NAME
                                   + r",\s*Initial residual")
#: `_RE_PREFIXED_RESIDUAL` reading a scoped name too: what `log_regions` reads, whatever the mode
#: (a superset, so the trust boundary can only learn more places to redact; `:` makes no place).
_RE_SCOPED_PREFIXED_RESIDUAL = re.compile(
    _RE_PREFIXED_RESIDUAL.pattern.replace(FIELD_NAME, SCOPED_FIELD_NAME))
#: The lines foamMultiRun writes behind the blank prefix that the trust boundary keeps, any of
#: which gives the prefix's width: `Time =`, `deltaT =`, `ExecutionTime =`, `End`.
_RE_BLANK_PREFIXED = re.compile(r"^( +)(?:Time = \S|deltaT = |ExecutionTime = |End[ \t]*$)")


#: T-LOG-LIMIT: how much of a log `iter_lines` splits at once, in characters.
LINE_PIECE = 1 << 20


def line_pieces(text: str, chunk: int = LINE_PIECE):
    """`text` in pieces of about `chunk` characters, each ending just after a "\\n" (the last
    piece at the end of `text`), whose concatenation is `text`: the one rule by which a long log
    is walked a piece at a time (`iter_lines`, `courant.diagnosis.kb.words_found`; T-LOG-LIMIT,
    GATE-10 as amended 19 Dec 2026). A "\\n" ends a line for `str.splitlines` whatever comes
    before it (a "\\r\\n" stays whole, its "\\r" before the cut), and no plain word of the
    knowledge base holds one, so no line and no word spans two pieces."""
    pos, n = 0, len(text)
    while pos < n:
        cut = pos + chunk
        if cut >= n:
            end = n
        else:
            nl = text.find("\n", cut - 1)
            end = n if nl == -1 else nl + 1
        yield text[pos:end]
        pos = end


def iter_lines(text: str, keepends: bool = False, *, chunk: int = LINE_PIECE):
    """`text.splitlines(keepends)`'s items, one piece of about `chunk` characters at a time
    (`line_pieces`), so a reader of a long log holds one piece's lines, never a list of every line
    (T-LOG-LIMIT, GATE-10 as amended 19 Dec 2026); the items are the same, in order."""
    for piece in line_pieces(text, chunk):
        yield from piece.splitlines(keepends)


def log_regions(text: str | None) -> tuple[str, ...]:
    """Every region a multi-region log names, in any way this parser reads one, in the order the
    log first names them: an ESI region header (`Solving for fluid region air`), a `Region: air
    Courant Number` line, the region in foamMultiRun's prefix of a residual line
    (`_RE_SCOPED_PREFIXED_RESIDUAL`, a scoped name read too), and of a Courant line once a line
    behind the blank prefix has given the prefix's width (`_RE_BLANK_PREFIXED`, `_RE_PREFIX`, as `LogParser` reads it under
    `multirun`). A window of the log (the 200 lines the trust boundary keeps of a run with many
    regions) may hold no `Time =` line, so the width is not taken from that line alone (the
    review of T-REGION-KEYS-BUNDLE). Read from the text whatever the mode and the solver, so the
    trust boundary knows every name the lines it keeps may carry
    (`courant.diagnosis.redact.region_places`). A one-region log names none."""
    names: dict[str, None] = {}
    width = None
    for line in iter_lines(text or ""):                 # T-LOG-LIMIT: no list of every line
        m = (_RE_REGION.match(line) or _RE_REGION_COURANT.match(line)
             or _RE_SCOPED_PREFIXED_RESIDUAL.match(line))
        if m:
            names.setdefault(m.group(1))
            continue
        if width is None:
            m = _RE_BLANK_PREFIXED.match(line)
            if m is not None:
                width = len(m.group(1))
            continue
        head = _RE_PREFIX.match(line[:width])
        if head is not None and head.group(1) and _RE_COURANT.search(line[width:]):
            names.setdefault(head.group(1))
    return tuple(names)


#: The command line as v2406 prints it in its banner (argList.C: `"Exec   : " << commandLine_`,
#: the arguments as given, joined by spaces).
_RE_EXEC = re.compile(r"^Exec[ \t]*:", re.MULTILINE)
#: A region named on that command line: `-region <name>` (addRegionOption.H, read by
#: getRegionOption.H), `-regions <names>` or `-allRegions` (addAllRegionOptions.H).
_RE_EXEC_REGION = re.compile(
    r"^Exec[ \t]*:[^\n]*?[ \t]-(?:region|regions|allRegions)(?![^ \t\r\n])", re.MULTILINE)
#: The line every v2406 solver prints before it reads its case (createTime.H: `Info<< "Create
#: time\n"`), after its banner.
_RE_CREATE_TIME = re.compile(r"^Create time[ \t\r]*$", re.MULTILINE)
#: A mesh created for a region other than the default (createMesh.H, createNamedMesh.H: `Create
#: mesh`, then ` <region>` when `polyMesh::regionName(regionName)` is not empty, then ` for time
#: = `). createDynamicFvMesh.H, pimpleFoam's, prints `Create mesh for time = ` whatever the
#: region, so this line alone does not show one.
_RE_NAMED_MESH = re.compile(r"^Create mesh \S+ for time = ", re.MULTILINE)


def default_region_run(text: str | None) -> bool:
    """Whether a log shows a run of its case's default region from the run's start: it holds the
    solver's command line (`_RE_EXEC`) and its `Create time` line (`_RE_CREATE_TIME`), no command
    line in it names a region (`_RE_EXEC_REGION`), and no mesh is created for a named region
    (`_RE_NAMED_MESH`). Such a run read the case's top-level `system/fvSchemes`, not a region's
    (whether it read the content the file holds now, this does not say: `reread_fvschemes`): a
    solver run on region `<name>` reads `system/<name>/fvSchemes` (schemesLookup.C:
    `IOobject(dictName, obr.time().system(), obr, ...)`; IOobject.C, `path()`:
    `instance()/db_.dbDir()`; polyMesh.C, `dbDir()`: the region's name, empty for the default
    region). A window of a log, or one
    without its banner (argList.C prints it only when `bannerEnabled()`, an `infoDetailLevel`
    above 0), does not show it (TRD VER-13a, `checkers.steady_courant`; the review of
    hp6/final)."""
    t = text or ""
    return bool(_RE_EXEC.search(t) and _RE_CREATE_TIME.search(t)
                and not _RE_EXEC_REGION.search(t) and not _RE_NAMED_MESH.search(t))


#: What v2406 prints when the solver reads a watched dictionary again during its run
#: (src/OpenFOAM/db/regIOobject/regIOobjectRead.C, `regIOobject::readIfModified`:
#: `"    Re-reading object " << name() << " from file " << fName`, then, when a file it includes
#: changed, `" because of modified file "`). With controlDict's `runTimeModifiable` on,
#: `Time::readModifiedObjects` (TimeIO.C) asks every registered object
#: (`objectRegistry::readModifiedObjects`, objectRegistry.C), and `fvSchemes` is watched
#: (schemesLookup.C: MUST_READ becomes READ_MODIFIED, then `addWatch()`). It is printed through
#: `Info`, as the banner is (messageStream.C, `stream()`; argList.C), so a log that holds the
#: banner holds this line when the file was read again.
_REREAD = "Re-reading object "


def reread_fvschemes(text: str | None) -> bool:
    """Whether a log says the solver read a `fvSchemes` again during the run: a line on which
    `_REREAD` is followed by `fvSchemes` (the dictionary's own name, fvSchemes.H, or a file it
    names). The run's steps before that line ran on the file as it was then, so the file as it
    is now is not shown to be what they read (TRD VER-13a, `checkers.steady_courant`; the review
    of 5e2a8d5). Linear in the log's length: each line is looked at once."""
    t = text or ""
    at = t.find(_REREAD)
    while at != -1:
        end = t.find("\n", at)
        end = len(t) if end == -1 else end
        if "fvSchemes" in t[at:end]:
            return True
        at = t.find(_REREAD, end)
    return False


def reread_any(text: str | None) -> bool:
    """Whether a log says the solver read any watched dictionary again during the run (`_REREAD`
    anywhere): the values it read at the start were then not the ones the whole run used (TRD
    VER-47, `courant.case.reynolds._fed`). One search, linear in the log's length."""
    return _REREAD in (text or "")


_RE_CONTINUITY = re.compile(
    r"time step continuity errors :\s*sum local = (\S+),\s*global = (\S+),"
    r"\s*cumulative = (\S+)"
)
_RE_BOUNDING = re.compile(r"^bounding (\w+),\s*min:\s*(\S+)\s*max:\s*(\S+)(?:\s*average:\s*(\S+))?")
_RE_EXECTIME = re.compile(r"ExecutionTime = (\S+) s\s+ClockTime = (\S+) s")
_RE_FOAM_FATAL = re.compile(r"FOAM FATAL (?:IO )?ERROR")

#: OpenFOAM's own banner, printed by **every** run whose build traps FPEs — the
#: default:
#:
#:     trapFpe: Floating point exception trapping enabled (FOAM_SIGFPE).
#:
#: It announces that trapping is *on*, not that anything went wrong. Matching it
#: as a crash gave a 100% false-positive rate on real solves: a healthy cavity
#: case emitted CRASH at line 18, before the time loop started. Checked first
#: and always, because the words it contains are the words a crash uses.
_RE_FPE_BANNER = re.compile(r"trapFpe:|trapping enabled|FOAM_SIGFPE")

#: What an actual fatal signal looks like in the log. Measured against a real
#: SIGFPE from a diverged icoFoam run (exit 136), not inferred:
#:
#:     [stack trace]
#:     #1  Foam::sigFpe::sigHandler(int) in …/libOpenFOAM.so
#:
#: `Foam::sig*::sigHandler` is the handler actually firing. `[stack trace]` is
#: the block header OpenFOAM prints for any fatal signal, so it also covers
#: SIGSEGV and SIGABRT. The bare phrase "Floating point exception" is the
#: *shell's* message and lands in the log only when stderr is merged into it —
#: kept for that case, and only when the banner has been ruled out.
_RE_FATAL_SIGNAL = re.compile(
    r"Foam::sig(?:Fpe|Segv|Int|Quit)::sigHandler"
    r"|Floating point exception"
    r"|Segmentation fault"
)

#: The block header OpenFOAM prints before any fatal-signal backtrace. Handled
#: separately from the patterns above because it says *that* a signal fired
#: without saying which — the naming frame follows it.
_RE_STACK_TRACE_HEADER = re.compile(r"\[stack trace\]")

#: TRD VER-38 (b): OpenFOAM's warning that a type was registered twice in a run-time selection
#: table (a library loaded twice, or two libraries naming one type). runTimeSelectionTables.H
#: writes it to `std::cerr` and then calls `error::safePrintStack`, whose `[stack trace]` is no
#: fatal signal: the run goes on. Read only under `LogParser(duplicate_entry=True)`.
_RE_DUPLICATE_ENTRY = re.compile(r"^Duplicate entry \S+ in runtime table \S+")

#: Which signal, when the log says. Ordered: the handler name is definitive, the
#: shell message is a fallback.
_RE_SIGNAL_NAME = [
    (re.compile(r"sigFpe::sigHandler|Floating point exception"), "SIGFPE"),
    (re.compile(r"sigSegv::sigHandler|Segmentation fault"), "SIGSEGV"),
]


def _signal_name(line: str) -> str:
    """Name the signal from the log line, defaulting to a truthful unknown."""
    for pattern, name in _RE_SIGNAL_NAME:
        if pattern.search(line):
            return name
    # `[stack trace]` alone says a fatal signal fired without saying which. The
    # honest answer is that we do not know, not a guess at the most common one:
    # the diagnosis reads this field.
    return "FATAL"


def _to_float(token: str) -> float | None:
    """Parse an OpenFOAM numeric token, tolerating nan/inf/(nan)/-nan etc."""
    t = token.strip().strip("()")
    try:
        return float(t)
    except ValueError:
        low = t.lower()
        if "nan" in low:
            return math.nan
        if "inf" in low:
            return math.inf if not low.startswith("-") else -math.inf
        return None


def _is_bad(x: float | None) -> TypeGuard[float]:
    return x is not None and (math.isnan(x) or math.isinf(x))


#: What a solver prints of a step, as `_StepBuilder.solver_data` counts it: a residual, a Courant
#: number (each line the parser reads as one), a continuity line. A utility prints none.
_STEP_OUTPUT_IN_TEXT = (
    _RE_RESIDUAL, _RE_COURANT, _RE_CONTINUITY,
    *(re.compile(r.pattern, re.MULTILINE)
      for r in (_RE_CENTRAL_COURANT, _RE_REGION_COURANT, _RE_PHI_COURANT)))
_RE_LOOP_START_IN_TEXT = re.compile(_RE_LOOP_START.pattern, re.MULTILINE)
#: The line an application prints last (argList's `End`), one per application.
_RE_END_IN_TEXT = re.compile(r"^End[ \t\r]*$", re.MULTILINE)
#: The running application's next `Time =` line (behind foamMultiRun's blanks too), as it prints
#: it after a child's `End` when it goes on (`_goes_on`, T-REL-REVIEW log-1).
_RE_GOES_ON_IN_TEXT = re.compile(r"^ *Time = \S", re.MULTILINE)


def starts_section(log_text: str, at: int, stop: int) -> bool:
    """P-LOG-SECTIONS (TRD VER-30, part 2), the parser's section rule read over a log's text:
    whether the banner whose `Exec :` line starts at `at` starts an application after the one
    running, so that one's section ends there (`courant.cli.tail.solver_section`, VER-24). Read
    in the text from `at` to `stop` (the next `Exec :` line, or the log's end). It does when its
    own `Starting time loop` follows (the parser closes a step there and nowhere else), or when
    nothing of a step follows (`_STEP_OUTPUT_IN_TEXT`, what `_StepBuilder.solver_data` counts)
    and at most one `End`. It does not when the running application's step output goes on after
    it, or two `End` lines follow (the child's, then its own: an application prints one): a
    child process's banner written mid-run (a `systemCall` function object), which starts
    nothing in the parser either. A solver killed mid-run, then a utility printing its own `End`
    (reconstructPar), ends at the utility's banner: its `End` is never read as the solver's. Nor
    does it when the running application goes on after the one `End` (`_goes_on`: its next
    `Time =`, a FOAM FATAL ERROR, a stack trace, a signal line; T-REL-REVIEW log-1): that `End`
    was a child's, and what follows it is the solver's own, its crash included."""
    text = log_text[at:stop]
    if _RE_LOOP_START_IN_TEXT.search(text):
        return True
    if any(r.search(text) for r in _STEP_OUTPUT_IN_TEXT):
        return False
    ends = list(_RE_END_IN_TEXT.finditer(text))
    if len(ends) == 1 and _goes_on(text[ends[0].end():]):
        return False
    return len(ends) < 2


def _goes_on(after_end: str) -> bool:
    """Whether the text after an application's `End` holds the running application's own output
    (`starts_section`): a `Time =` line, a FOAM FATAL ERROR, a `[stack trace]`, a fatal signal
    line (not the `trapFpe:` banner line, whose words a crash uses). A utility prints none of
    these after its own `End`; blanks, a parallel run's closing lines and the next banner's box
    are none of them."""
    if _RE_GOES_ON_IN_TEXT.search(after_end):
        return True
    return any(_RE_FOAM_FATAL.search(ln) or _RE_STACK_TRACE_HEADER.search(ln)
               or (_RE_FATAL_SIGNAL.search(ln) and not _RE_FPE_BANNER.search(ln))
               for ln in after_end.split("\n"))


def _starts_application(line: str) -> bool:
    """Whether `line` is one an application's start prints (`central_courant`, rule (3)): its
    `Exec :` banner line, its `Create time` (the first of a `-noBanner` log), its `Starting time
    loop`."""
    return bool(_RE_LOOP_START.match(line) or _RE_EXEC.match(line)
                or _RE_CREATE_TIME.match(line))


@dataclass
class _StepBuilder:
    """Accumulates one solver time-step until its boundary is reached."""

    time: float | None = None
    iteration: int | None = None
    initial_residuals: dict[str, float] = field(default_factory=dict)
    first_initial_residuals: dict[str, float] = field(default_factory=dict)
    final_residuals: dict[str, float] = field(default_factory=dict)
    solver_iterations: dict[str, int] = field(default_factory=dict)
    courant_mean: float | None = None
    courant_max: float | None = None
    #: `central_courant`: a central Courant number printed for a step whose `Time =` the log does
    #: not hold, set aside on the last step the log opened (`ResidualPayload.courant_pre_step`).
    courant_pre_step: float | None = None
    continuity: ContinuityErrors | None = None
    delta_t: float | None = None
    exec_time: float | None = None
    clock_time: float | None = None
    _has_data: bool = False
    #: Whether a `Time =` line opened this step (a step opened at the log's start or at an
    #: application's start holds what was printed before the application's first `Time =`).
    _opened: bool = False
    #: `central_courant`, rule (4): a `Time =` with no central value before it, read right after
    #: an application's `Exec :` or `Create time` and before any `Starting time loop`, opened
    #: this step, so it may be another application's (a utility's, a child's) rather than a step
    #: of the series; known at the next `Time =` or application start (`LogParser._unopen`,
    #: `LogParser._confirm`).
    _tentative: bool = False
    #: Each field's first-solve line in this step, by its byte offset in the log (the line
    #: `first_initial_residuals` was read from). Not in the payload: `LogParser.first_solve_at`.
    first_offsets: dict[str, int] = field(default_factory=dict)

    def to_payload(self) -> ResidualPayload:
        return ResidualPayload(
            time=self.time,
            iteration=self.iteration,
            initial_residuals=dict(self.initial_residuals),
            first_initial_residuals=dict(self.first_initial_residuals),
            final_residuals=dict(self.final_residuals),
            solver_iterations=dict(self.solver_iterations),
            courant_mean=self.courant_mean,
            courant_max=self.courant_max,
            courant_pre_step=self.courant_pre_step,
            continuity=self.continuity,
            delta_t=self.delta_t,
            exec_time=self.exec_time,
            clock_time=self.clock_time,
        )

    def solver_data(self) -> bool:
        """Whether the step holds anything a solver printed of a step: a residual, a Courant
        number (or one set aside), a continuity line. A utility's `Time = 0` holds none."""
        return bool(self.initial_residuals or self.final_residuals
                    or self.courant_max is not None or self.courant_pre_step is not None
                    or self.continuity is not None)

    def holds(self) -> bool:
        """Whether the step holds anything but its time: solver data, a `deltaT =`, an
        `ExecutionTime`, a Courant mean."""
        return self.solver_data() or any(
            v is not None for v in (self.delta_t, self.exec_time, self.clock_time,
                                    self.courant_mean))

    def take(self, other: _StepBuilder) -> None:
        """Read `other`'s content, all but its time, into this step, as if its lines had been
        read here after this step's own (`central_courant`, rule (4))."""
        self.initial_residuals.update(other.initial_residuals)
        for name, value in other.first_initial_residuals.items():
            self.first_initial_residuals.setdefault(name, value)
        for name, at in other.first_offsets.items():
            self.first_offsets.setdefault(name, at)
        self.final_residuals.update(other.final_residuals)
        self.solver_iterations.update(other.solver_iterations)
        if other.courant_mean is not None or other.courant_max is not None:
            self.courant_mean, self.courant_max = other.courant_mean, other.courant_max
        if other.courant_pre_step is not None:
            prev, value = self.courant_pre_step, other.courant_pre_step
            self.courant_pre_step = (value if prev is None else math.nan
                                     if math.isnan(prev) or math.isnan(value)
                                     else max(prev, value))
        for name in ("continuity", "delta_t", "exec_time", "clock_time"):
            if getattr(other, name) is not None:
                setattr(self, name, getattr(other, name))
        self._has_data = self._has_data or other.holds()


#: How many of the last residual steps keep their first-solve line offsets
#: (`LogParser.first_solve_at`): the residual judgement reads the last step with a flow residual,
#: and keeping every step would hold a dictionary per step of a long log.
FIRST_SOLVE_STEPS = 64

#: TRD ADP-3: the forks whose log grammar this parser was written from and is tested on, as
#: `courant.forks` reads `run.fork` (the ESI fork's and the Foundation fork's committed fixture
#: logs). A log whose banner names another fork (foam-extend, `forks.read`'s other projects) is in
#: a grammar no reader of Courant's was proved on: it is not read as solver output (VER-5.1).
GRAMMARS: frozenset[str] = frozenset({"esi", "foundation"})


def reads_fork(fork: str | None) -> bool:
    """Whether this parser reads the log grammar of `fork` (`GRAMMARS`); a fork not read (None)
    is not taken for another one, so it is read as before."""
    return fork is None or fork in GRAMMARS


class LogParser:
    """Streaming parser. One instance per run.

    Usage::

        parser = LogParser(run_id="r1")
        for event in parser.feed(chunk):
            ...
        for event in parser.close(return_code=rc):
            ...
    """

    def __init__(self, run_id: str, start_seq: int = 0, *, regions: bool = False,
                 multirun: bool = False, region_courant_first: bool = False,
                 phi_courant: bool = False, central_courant: bool = False,
                 pair: tuple[str, str] | None = None, step_marker: str | None = None,
                 duplicate_entry: bool = False, coupled: bool = False, scoped: bool = False):
        """`regions` (TRD VER-20; `log.regions`, behind `--checks next` in the verdict): key each
        residual by the region the log names for it, `<field>@<region>`, so a multi-region
        log's regions are never merged; take a step's Courant number as the largest region's,
        as `compressibleMultiRegionCourantNo.H` takes it for the time step; and store no
        residual from a coupled energy solve, which no region header names (a NaN there is
        still a divergence), but its energy line under `coupled`. Off, a multi-region log parses as v0.5.0 parsed it: one set of
        fields, a field's last solve in a step standing for every region that solves it.

        `multirun` (with `regions`): the run is OpenFOAM.org's `foamMultiRun`, whose lines name
        their region in a prefix rather than a header (`_RE_PREFIXED_TIME`). Each line is read
        behind its prefix, under the region it names. Before the first `Time =` the width is not
        known, and no Courant number is read there: the setup's and the first step's pre-solve,
        which belong to no numbered step.

        `region_courant_first` (with `regions`; TRD VER-20, `log.regions.courant`, behind
        `--checks next`): a `Region: <name> Courant Number` line is never read by the bulk
        pattern, so it is always its region's. Off, the bulk pattern is tried first, and its
        lookbehind refuses only a letter (A to Z, a to z) before the space: a region whose name
        does not end in one (`fluid1`, `fluid_2`, `fluid.`) resets the step's Courant number to
        its own, so the step reads the largest over that region and those printed after it
        (review of 0.7.0, A5-1).

        `phi_courant` (TRD VER-30, `reader.rm40_gaps`, behind `--checks next`): cavitatingFoam's
        `phi Courant Number mean: ... max: ... acoustic max: ...` (`_RE_PHI_COURANT`) is read as
        the step's Courant number, its mean and max. Off, it is not read, as before.

        `central_courant` (TRD VER-30, part 2, `log.central_courant`, behind `--checks next`;
        P-LOG-SECTIONS): three rules, each reading only what the solver printed.
        (1) rhoCentralFoam's `Mean and max Courant Numbers` line (`_RE_CENTRAL_COURANT`) is read
        as the Courant number of the step the next `Time =` opens (`_central_next` until then),
        on a run whose (fork, version) print order was read: `pair`, the log's own (fork,
        version) (`courant.forks.pair_of`), in `CENTRAL_ORDER_READ` (`central_order_read`, asked
        here and nowhere else). With no pair, or a pair not read, the line is not read and rules
        (1) and (2) do nothing. v2406 prints, each pass (tag OpenFOAM-v2406, checked on RRD
        RM-40's kept logs by T-READERS-2-REAL): setDeltaT.H's `deltaT =` when the step adapts,
        the mesh's update (a moving mesh's motion solve and its residual), the central line
        computed with the step just set, then `Time =`; the first pass too (on an adaptive step
        setDeltaT.H, with `CoNum = 0`, set the step before the number was computed), so every
        value is its step's and counts, adaptive or fixed (T-GATE-READERS-2 had assumed the
        central line before `deltaT =`, and set the first value aside: no version read prints
        that order). What a pass prints before its `Time =` is that step's, every pass alike,
        with its central value: `deltaT =`, the motion solver's residual, all of it. For the
        first pass that is everything printed after the application's start
        (`_section_start`; `Starting time loop` when the log has it) and before its first `Time
        =` (the review of 156e58a5, blocking: deciding this on whether the step held solver data
        left a moving mesh's motion residual a step with no time before step 1, whose Courant
        number `cfl.absurd_at_start` then never read), and what the step pending held at that
        start, which no `Time =` opened, goes into the same step: a previous application's
        solves in the same log (potentialFoam's `Phi`), output printed before the loop (the
        review of 98b6a769, blocking: left a step of its own, with no time and no Courant
        number, it opened the series and silenced `cfl.absurd_at_start`). For every later pass
        it is what is printed after the last step's `ExecutionTime` line and before the `Time
        =`, from the first line only a pass prints before its central line (`deltaT =`, a
        motion solve, `_RE_MOTION_SOLVE`), or else from the central line: what comes before
        that is the last step's own, its function objects' output, which v2406's Time::run()
        prints after that step's `ExecutionTime` and before the next pass (the review of
        98b6a769; and of f43006f5: filed into the last step whole, the first step held two
        passes' motion solves and the last step none). Those lines are held (`_held`) from that
        `ExecutionTime` until it is known whose they are: at a `Time =` after a central line,
        the last step's own are read into it and the pass's into the step that `Time =` opens;
        at a `Time =` with no central line before it (every solver but rhoCentralFoam), at
        another `ExecutionTime`, an application's start or the log's end, all into the last
        step, read then in their order, so such a log's events are the ones read without
        holding. A line read while held that emits an event (a NaN residual, a bounding
        warning) emits it when the lines are given a step, with that step's time: the last
        step's for its own lines, none yet for a pass's pre-`Time =` output (as for the first
        pass's). What a window of a log (no application start read) holds before its first
        `Time =` is left a step of its own, unless it holds nothing a solver printed of a step
        and no `ExecutionTime` (a pass's `deltaT =` alone). A foamMultiRun log (`multirun`)
        holds nothing (no pair read prints both).
        (2) A value with no `Time =` after it is set aside: the one v2406 can print so is the
        last of a run that stopped (killed, a signal) or a log cut between centralCourantNo.H's
        print (rhoCentralFoam.C:184) and its step's `Time =` (193), where nothing but the
        local-time-step branch runs. That step was never opened in the log (no time, no solve),
        so the value is kept as `courant_pre_step` on the last step the log opened, never as
        `courant_max`, and no reader of the series sees it (one rule, here: the fifth review of
        0.8.0). Set aside at the log's end, at the next application's start, or when a second
        central line comes before a `Time =`. A log that stops there has no `End`.
        (3) An application's start closes the series (`_section_start`): its `Exec :` banner line
        or its `Create time` (the first line of a `-noBanner` log), and its `Starting time loop`.
        At any of them a pending step that holds nothing a solver printed of a step
        (`_StepBuilder.solver_data`: a utility's `Time = 0`, topoSet's or decomposePar's) is
        dropped. At `Starting time loop`, the solver's own word that its loop begins, a pending
        step a `Time =` opened (the last step of a run the restart is appended to, ended,
        crashed or killed) is emitted, and a new step begins, taking any
        Courant line read into the old one since the new application's `Exec :` or `Create time`
        (a setInitialDeltaT.H solver's pre-loop line is the new run's, not the old step's); a
        step no `Time =` opened (what a solver prints before its loop: that pre-loop line,
        interFoam's `pcorr` solve) is left as it is, as 0.8.0 reads it (where the central line
        is read and a central line comes before the first `Time =`, rule (1) takes it into the
        first pass's step).
        A step holding solver data is never dropped, and nothing but `Starting time loop` closes
        one, so a banner a child process writes mid-run (a `systemCall` function object) starts
        nothing; a banner read in a solver's first pass (after its `Starting time loop`, before
        its first `Time =`) drops nothing the pass printed (a `deltaT =`): it is a child's.
        (4) Where the central line is read, another application's `Time =` opens no step of the
        series (the review of 1b832860; open item (9) of 98b6a769's): a `Time =` with no central
        value before it, read after an application's `Exec :` or `Create time` and before any
        `Starting time loop` (a utility prints none; a child's `postProcess` prints `Time = 0`
        inside the solver's run), opens a tentative step, and the step pending, if no `Time =`
        opened it (a previous application's solves, potentialFoam's `Phi`), is carried, neither
        emitted nor dropped. Which it was is read from what follows. A central value before the
        next `Time =` (the solver whose central line is read prints one before each of its own
        `Time =` lines), or an application's start while the tentative step holds no solver data
        (topoSet's, decomposePar's `Time = 0`), makes it another application's: no step, its
        `Time =` counting none; what it holds besides its time (the solver's `deltaT =`, a motion
        solve, printed after the other application's output) is a step no `Time =` opened, after
        what was carried. The steps carried stay carried across an application's start, until a
        `Time =` that is not itself tentative: with a central value they go, with what is
        pending, into the step it opens (rule (1)'s first pass); with none, each is emitted as
        its own step, where it was emitted before rule (4). So the first residual step of the
        section judged is the first pass that carries the solver's central value, and
        `cfl.absurd_at_start` reads it, whatever ran or printed a `Time =` before it, in the
        same log or inside the run. Otherwise (a `Time =` with no central value next, the log's
        end, an application's start while it holds solver data) it is a step of the series, and
        what it carried is emitted first; an event read while steps are carried (a NaN, a
        bounding warning, a crash) emits them first. So a log with no central line reads event
        for event as before rule (4). Limits,
        stated: a utility printing two `Time =` lines (decomposePar over two times) has its first
        taken for a step of the series (the second comes with no central value), so what it
        carried opens the series, as before rule (4); a solver whose Courant line follows its
        `Time =` (every one but rhoCentralFoam) prints no central value, so rule (4) never takes
        its first step for another's, and a previous application's solves still open its series.
        Off, none of the four: the series runs across applications as 0.8.0 reads it.

        `step_marker` (TRD VER-36, `log.step_marker`, behind `--checks next`): the words the log's
        solver prints its step with in place of `Time = ` (`time_markers.log_step_marker`, which
        `courant.verify.pipeline.parser_for` passes: electrostaticFoam's `Iteration = `, the
        solid-displacement solvers' `Iteration: `, shallowWaterFoam's ` Time = `). A line that begins with them is read as the
        `Time =` line with the same value, by every rule above. None (every other log), as
        before.

        `coupled` (with `regions`; TRD VER-44, `log.regions.coupled`, behind `--checks next`): the
        first residual line after each `Solving energy coupled regions` header whose field is
        the thermo's energy (`solvers.names_field("{energy}", ...)`: h, e, ha or ea) is stored as
        `<field>@(coupled regions)` (`COUPLED_PLACE`), apart from every region. v2406 solves the
        assembled matrix once and prints one line for it, named after the first fluid's energy
        (chtMultiRegionFoam.C:134-135, fvScalarMatrix.C:257-289). What is taken resets at each
        coupled header and at `Time =`. Every other line before the next region header or `Time
        =` (chtMultiRegionSimpleFoam's header-less p_rgh, radiation's G) is unattributed, as
        before. A NaN or Inf there is a divergence of the field as printed (`h`), either way.
        Off, nothing after a coupled header is stored, as before.

        `scoped` (TRD VER-46, `log.scoped_names`, behind `--checks next`): a residual line's field
        is read as `SCOPED_FIELD_NAME`, `[\\w.:]+`, so a scoped name a library prints
        (`kinematicCloud:alpha`) is a residual key like any other. Off, `FIELD_NAME`, and such a
        line is dropped, as before."""
        self.run_id = run_id
        #: The residual line read (`scoped`): `_RE_SCOPED_RESIDUAL`, else `_RE_RESIDUAL`.
        self._re_residual = _RE_SCOPED_RESIDUAL if scoped else _RE_RESIDUAL
        self._step_marker = step_marker or None
        self._regions = regions
        self._multirun = regions and multirun
        #: The settings it was built with, read by the verdict's sentences so the pipeline keeps no
        #: second copy (`courant.verify.pipeline.parser_for`, the one place they are set).
        self.keyed = regions
        self.multirun_solver = multirun
        #: Whether a coupled energy solve's line is stored (`coupled`, with `regions`).
        self.coupled_energy = regions and coupled
        self._region_courant_first = regions and region_courant_first
        self._phi_courant = phi_courant
        #: Read by `courant.verify.pipeline.parser_for`'s callers, as `keyed` is.
        self.central_courant = central_courant
        #: Whether rhoCentralFoam's central line is read (rules (1) and (2)): under the switch,
        #: on a run whose print order was read (`central_order_read` of `pair`, the log's own
        #: (fork, version), which `parser_for` passes). Rule (3) is the switch's alone.
        self.central_line = central_courant and central_order_read(pair)
        #: The lines a later pass printed since the last step's `ExecutionTime`, with their
        #: offsets, held until the next `Time =` says whose they are (rule (1)); None when none
        #: are held. Only where the central line is read, and never on a foamMultiRun log.
        self._held: list[tuple[str, int]] | None = None
        #: How many lines were held when the last central line was read while lines were held:
        #: the pass's lines end there at the latest (rule (1), `_file_held_as_pass`).
        self._held_central_at: int | None = None
        #: The central Courant number (mean, max) read since the last `Time =`: the step's the
        #: next `Time =` opens (`central_courant`, rule (1)); set aside if none comes (rule (2)).
        self._central_next: tuple[float | None, float | None] | None = None
        #: Whether the pending step is one no `Time =` opened, read since an application's start
        #: (`_section_start`) and before its first `Time =`: its first pass's output, with what
        #: the step held at that start (a previous application's solves, output printed before
        #: the loop), which that `Time =` takes whole after a central line (rule (1)). False once
        #: a `Time =` is read, and when a `Time =` opened the step pending at the start.
        self._first_pass = False
        #: Rule (4): whether a `Time =` read now with no central value before it may be another
        #: application's: one read after an `Exec :` or `Create time` and before a `Starting
        #: time loop` or another `Time =`. Only where the central line is read.
        self._after_start = False
        #: Rule (4): whether a `Starting time loop` was read and no `Time =` since (the solver's
        #: first pass is under way, so a banner read now is a child's).
        self._loop_open = False
        #: Rule (4): the steps pending, which no `Time =` opened, each when a tentative step was
        #: opened (`_StepBuilder._tentative`), in their order: neither emitted nor dropped until
        #: a `Time =` with or without a central value says whether they go with the first pass.
        self._carry: list[_StepBuilder] = []
        #: The pending step an application's `Exec :` or `Create time` kept (it held solver
        #: data), with the Courant number it held then (`central_courant`, rule (3)).
        self._kept_at_start: tuple[_StepBuilder, float | None, float | None] | None = None
        self._region: str | None = None      # the region the last header or prefix named
        self._coupled = False                # inside a coupled energy solve, this step
        self._coupled_taken = False          # its energy line was stored (`coupled`)
        #: Residual lines inside a coupled energy solve that were not stored (`regions=True`).
        self.unattributed = 0
        #: Coupled energy lines stored as `<field>@(coupled regions)` (`coupled`, VER-44).
        self.coupled_stored = 0
        #: The width of foamMultiRun's prefix, once read (`multirun`); None until then.
        self.prefix_width: int | None = None
        #: Whether a region's own Courant number was read (`regions=True`): the verdict says the
        #: step's is the largest region's only when one was.
        self.region_courant = False
        #: TRD APL-5: for each of the last `FIRST_SOLVE_STEPS` residual steps emitted, by its
        #: event's `seq`, the byte offset of each field's first-solve line (the line its
        #: `first_initial_residuals` entry was read from; residualControl compares that solve).
        #: A contract reason cites the line that misses its criterion from here. Read beside the
        #: events, as `prefix_width` is; the events are unchanged.
        self.first_solve_at: dict[int, dict[str, int]] = {}
        self._seq = start_seq
        self._offset = 0                 # byte offset of next unconsumed char
        self._buf = ""                   # partial trailing line
        self._step = _StepBuilder()
        self._iter_index = 0             # global step counter
        self._foam_fatal_seen = False
        self._crash_emitted = False      # dedupe inline crash vs close() crash
        self._stack_trace_at: int | None = None   # a deferred [stack trace]
        #: TRD VER-38 (b) (`reader.noaccept`, behind `--checks next` in the verdict): a `[stack
        #: trace]` line directly after OpenFOAM's `Duplicate entry <key> in runtime table
        #: <table>` warning (`_RE_DUPLICATE_ENTRY`) sets no crash; each one passed over is
        #: counted in `duplicate_entry_traces`, which the verdict reads. A signal frame inside
        #: it, a FOAM FATAL ERROR, any other `[stack trace]`, a non-zero exit code still crash.
        self.duplicate_entry = duplicate_entry
        self.duplicate_entry_traces = 0
        self._after_duplicate = False
        #: TRD ADP-3: of the log's non-blank lines from its first `Time =` on (the time loop;
        #: the banner and the setup before it are no step's), those a pattern here read and
        #: those it did not (`recognised_share`). Counted beside the events, which they change
        #: in nothing, whatever the settings.
        self.lines_read = 0
        self.lines_unread = 0
        self._in_loop = False
        self._unread: bool | None = None

    # -- public API ---------------------------------------------------------

    def feed(self, text: str) -> list[Event]:
        """Feed a chunk of raw log text; returns Events ready to emit."""
        buf = self._buf + text
        events: list[Event] = []
        # One moving index, and the remainder is kept once at the end.
        # Re-slicing the buffer after every line copied the whole rest of it
        # 110,061 times on a 10 MB log: 40 of the 44 seconds `courant verify`
        # took on the largest certified run (TRD PERF-1).
        pos = 0
        while True:
            nl = buf.find("\n", pos)
            if nl == -1:
                break
            line = buf[pos:nl]
            line_offset = self._offset
            # advance offset by the consumed bytes (line + newline)
            self._offset += len(line.encode("utf-8")) + 1
            pos = nl + 1
            events.extend(self._consume_line(line, line_offset))
        self._buf = buf[pos:]
        return events

    def close(self, return_code: int | None = None) -> list[Event]:
        """Flush the final in-progress step and, if the run failed, emit CRASH."""
        events: list[Event] = []
        # flush trailing partial line as a full line (best effort)
        if self._buf:
            events.extend(self._consume_line(self._buf, self._offset))
            self._offset += len(self._buf.encode("utf-8"))
            self._buf = ""
        events.extend(self._release_held())   # the log's end: the last step's (rule (1))
        if self._step._tentative:             # rule (4): no central `Time =` came after it
            events.extend(self._confirm(self._step))
        events.extend(self._flush_carry())
        self._set_aside_central()
        if self._step._has_data:
            events.append(self._emit(EventKind.RESIDUAL, self._step.to_payload()))
            self._step = _StepBuilder()
        # A stack trace whose frames never named a signal is still a crash.
        # Reported as FATAL rather than guessed at: the diagnosis reads this.
        if self._stack_trace_at is not None and not self._crash_emitted:
            self._crash_emitted = True
            events.append(
                self._emit(
                    EventKind.CRASH,
                    CrashPayload(signal="FATAL", tag="fatal_signal"),
                    severity=Severity.ERROR,
                    log_offset=self._stack_trace_at,
                )
            )
            self._stack_trace_at = None

        if return_code not in (None, 0) and not self._crash_emitted:
            events.append(
                self._emit(
                    EventKind.CRASH,
                    CrashPayload(return_code=return_code, tag="nonzero_exit"),
                    severity=Severity.ERROR,
                )
            )
        return events

    def parse_text(self, text: str, return_code: int | None = 0) -> list[Event]:
        """Convenience: parse a complete log string in one call."""
        events = self.feed(text)
        events.extend(self.close(return_code=return_code))
        return events

    @property
    def recognised_share(self) -> float | None:
        """TRD ADP-3: the share of the time loop's non-blank lines this parser read
        (`lines_read`), None when the log has no `Time =` line, so no time loop to count."""
        counted = self.lines_read + self.lines_unread
        return self.lines_read / counted if counted else None

    # -- internals ----------------------------------------------------------

    def _emit(self, kind: EventKind, payload, severity: Severity = Severity.INFO,
              log_offset: int | None = None) -> Event:
        ev = Event(
            run_id=self.run_id,
            seq=self._seq,
            kind=kind,
            severity=severity,
            payload=payload,
            ts_sim=self._step.time,
            log_offset=log_offset,
        )
        if kind is EventKind.RESIDUAL and self._step.first_offsets:
            # The step being emitted is `self._step` (both callers emit it before replacing it).
            self.first_solve_at[self._seq] = dict(self._step.first_offsets)
            if len(self.first_solve_at) > FIRST_SOLVE_STEPS:
                del self.first_solve_at[next(iter(self.first_solve_at))]
        self._seq += 1
        return ev

    def _behind_prefix(self, line: str) -> str | None:
        """A foamMultiRun line read behind its prefix, which names the line's region (`None`
        for blanks); None for a line not read at all."""
        if self.prefix_width is None:
            m = _RE_PREFIXED_TIME.match(line)
            if m is None:
                return None if _RE_COURANT.search(line) else line
            self.prefix_width = len(m.group(1))
        head = _RE_PREFIX.match(line[:self.prefix_width])
        if head is None:
            return line                  # written with no prefix (an error message): as it is
        self._region = head.group(1) or None
        return line[self.prefix_width:]

    def _take_region_courant(self, co: float | None) -> None:
        """One region's Courant number: the solver's own CoNum for the step is the largest over
        its fluid regions. No mean is merged: the regions' means are of different meshes."""
        if co is None:
            return
        prev = self._step.courant_max
        self._step.courant_max = (co if prev is None else math.nan
                                  if math.isnan(prev) or math.isnan(co) else max(prev, co))
        self._step._has_data = True
        self.region_courant = True

    def _section_start(self, line: str) -> list[Event] | None:
        """`central_courant`, rule (3): at an application's start (`Exec :`, `Create time`,
        `Starting time loop`) a pending step with no solver data is dropped; at `Starting time
        loop` a pending step a `Time =` opened is emitted and a new one begun. None when `line`
        starts no application; else the events emitted (none or one)."""
        if not _starts_application(line):
            return None
        loop = bool(_RE_LOOP_START.match(line))
        events: list[Event] = []
        if self._step._tentative:
            # Rule (4): an application starts while the step a tentative `Time =` opened is
            # pending. Holding no solver data, it was the application's before (a utility's
            # `Time = 0`) and is no step of the series: what it holds besides its time is a step
            # no `Time =` opened (rule (3) below drops it if it holds no solver data), and what
            # it carried stays carried. Holding some, it is a step of the series.
            if self._step.solver_data():
                events.extend(self._confirm(self._step))
            else:
                self._step = self._unopen(self._step, keep_carry=True)
        # Rule (2): a central value no `Time =` followed is the last application's, which
        # stopped before that step's `Time =`; never the new application's first step's.
        self._set_aside_central()
        step = self._step
        # Rule (4): a banner read in a solver's first pass, after its `Starting time loop` and
        # before its first `Time =`, is a child's: what the pass printed so far (`deltaT =`) is
        # still the pass's, not dropped.
        child = self._loop_open and not loop and not step._opened
        if self.central_line and not self._multirun:
            self._after_start = not loop
            self._loop_open = loop or self._loop_open
        if not step.solver_data() and not child:
            if step._opened:
                self._iter_index -= 1     # its `Time =` counted no step: the next is numbered
            self._step = _StepBuilder()
        elif loop and step._opened:
            new = _StepBuilder()
            kept = self._kept_at_start
            if kept is not None and kept[0] is step and \
                    (step.courant_mean, step.courant_max) != kept[1:]:
                # A Courant line read since the new application's start is its own (the line a
                # setInitialDeltaT.H solver prints before its loop): the new step takes it, and
                # the step closed gets back what it held.
                new.courant_mean, new.courant_max = step.courant_mean, step.courant_max
                new._has_data = True
                step.courant_mean, step.courant_max = kept[1], kept[2]
            events.append(self._emit(EventKind.RESIDUAL, step.to_payload()))
            self._step = new
        elif not loop:
            # A step kept at an `Exec :` or `Create time`: what it holds now, so a restart's
            # `Starting time loop` can tell it from what the new application printed since.
            self._kept_at_start = (step, step.courant_mean, step.courant_max)
        # Rule (1): what is printed from here to the first `Time =` is the first pass's, whenever
        # no `Time =` opened the step pending: what that step holds (a previous application's
        # solves, potentialFoam's; output printed before the loop) goes with the first pass's
        # into its step, which the series then starts with (the review of 98b6a769, blocking).
        self._first_pass = not self._step._opened
        return events

    def _unopen(self, step: _StepBuilder, keep_carry: bool = False) -> _StepBuilder:
        """`central_courant`, rule (4): the tentative `step` was opened by another application's
        `Time =` (a utility's, a child's), so it is no step of the series and its `Time =`
        counted none. What it holds besides its time (the solver's `deltaT =` or motion solve
        printed after the other application's output) is read into a step no `Time =` opened,
        which is returned: after the steps carried (`_take_carry`), or alone with the carried
        steps kept (`keep_carry`, at an application's start: a `Time =` has yet to say whose
        they are)."""
        self._iter_index -= 1
        new = _StepBuilder() if keep_carry else self._take_carry()
        new.take(step)
        return new

    def _take_carry(self) -> _StepBuilder:
        """`central_courant`, rule (4): the steps carried, read in their order into one step no
        `Time =` opened (a new one when none is carried), which the first pass takes."""
        carry, self._carry = self._carry, []
        new = carry[0] if carry else _StepBuilder()
        for other in carry[1:]:
            new.take(other)
        return new

    def _flush_carry(self) -> list[Event]:
        """`central_courant`, rule (4): the steps carried are steps of the series after all:
        each is emitted, in its order, as it was emitted before rule (4)."""
        carry, self._carry, events = self._carry, [], []
        current = self._step
        try:
            for step in carry:
                self._step = step                      # `_emit` reads the step being emitted
                events.append(self._emit(EventKind.RESIDUAL, step.to_payload()))
        finally:
            self._step = current
        return events

    def _confirm(self, step: _StepBuilder) -> list[Event]:
        """`central_courant`, rule (4): the tentative `step` is a step of the series after all,
        so the steps it carried (no `Time =` opened them) are emitted first, as they were when
        its `Time =` was read before rule (4)."""
        step._tentative = False
        return self._flush_carry()

    def _before_event(self) -> list[Event]:
        """`central_courant`, rule (4): a line that emits an event (a NaN residual, a bounding
        warning, a crash) read while steps are carried makes them steps of the series (and a
        tentative step pending one too), so they are emitted before that event, where they were
        emitted before rule (4)."""
        if not self._carry:
            return []
        return self._confirm(self._step) if self._step._tentative else self._flush_carry()

    def _set_aside_central(self) -> None:
        """`central_courant`, rule (2): a central value read with no `Time =` after it (the run
        stopped, or the log was cut, before the step it was printed for opened) is kept apart on
        the step pending, the last the log opened: `courant_pre_step`, read by no reader of the
        series. Two such on one step keep the larger (a NaN kept)."""
        if self._central_next is None:
            return
        value, self._central_next = self._central_next[1], None
        if value is None:
            return
        prev = self._step.courant_pre_step
        self._step.courant_pre_step = (value if prev is None else math.nan
                                       if math.isnan(prev) or math.isnan(value)
                                       else max(prev, value))
        self._step._has_data = True

    def _read_counted(self, line: str, offset: int) -> list[Event]:
        """One line read (`_read_line`), and counted (ADP-3) once the time loop has begun. Every
        line is read here once, when it is read: at once, or when the lines held are given their
        step (`_release_held`, `_file_held_as_pass`), so holding moves no count."""
        self._unread = None
        events = self._read_line(line, offset)
        if self._in_loop and self._unread is not False:
            if self._unread:
                self.lines_unread += 1
            else:
                self.lines_read += 1
        return events

    def _consume_line(self, line: str, offset: int) -> list[Event]:
        """One line. While a later pass's lines are held (`_held`, `central_courant`, rule (1)):
        a central line is read at once (whose the held lines are depends on it), its place among
        them noted; a `Time =` after one gives the pass's to the step it opens and the rest to
        the last step (`_file_held_as_pass`); a `Time =` with none,
        an `ExecutionTime` or an application's start gives them to the last step, read in their
        order (`_release_held`), before the line itself is read (after an application's start
        that left the last step pending, a child's banner, the lines after it are held again);
        any other line is held."""
        if self._step_marker is not None and line.startswith(self._step_marker):
            line = "Time = " + line[len(self._step_marker):]     # VER-36: the solver's own step
        if self._held is None:
            return self._read_counted(line, offset)
        if _RE_CENTRAL_COURANT.match(line):
            self._held_central_at = len(self._held)     # where the pass's lines end, at most
            return self._read_counted(line, offset)
        time = _RE_TIME.match(line)
        starts = not time and _starts_application(line)
        if time and self._central_next is not None:
            events = self._file_held_as_pass()
        elif time or starts or _RE_EXECTIME.search(line):
            events = self._release_held()
        else:
            self._held.append((line, offset))
            return []
        step = self._step
        events.extend(self._read_counted(line, offset))
        if starts and self._step is step and step._opened:
            # Rule (3): a banner that started nothing (a child process's, written mid-run by a
            # `systemCall` function object): what follows is still the next pass's, held again.
            self._held = []
        return events

    def _release_held(self) -> list[Event]:
        """The lines held since the last step's `ExecutionTime`, read into that step in their
        order, as if never held (no central line came before the next `Time =`)."""
        if self._held is None:
            return []
        held, self._held, events = self._held, None, []
        self._held_central_at = None
        for line, offset in held:
            events.extend(self._read_counted(line, offset))
        return events

    def _file_held_as_pass(self) -> list[Event]:
        """`central_courant`, rule (1): a central line came after the last step's `ExecutionTime`
        and before this `Time =`, so the held lines from the first one only a pass prints before
        its central line (`deltaT =`, a motion solve), or else from the central line's place, are
        this pass's; those before it are the last step's own (its function objects', which
        v2406's Time::run() executes after that step's `ExecutionTime`). The last step takes its
        own and is emitted, and the pass's are read into a new step, which the `Time =` about to
        be read opens, as the first pass's output is. When the last step is a tentative one
        (rule (4)), it was another application's: the held lines are read into it, in their
        order, and the `Time =` takes them with what it holds."""
        if self._step._tentative:
            return self._release_held()
        held, self._held, events = self._held or [], None, []
        limit, self._held_central_at = self._held_central_at or 0, None
        split = next((i for i, (line, _) in enumerate(held[:limit])
                      if _RE_DELTAT.match(line) or _RE_MOTION_SOLVE.search(line)), limit)
        for line, offset in held[:split]:
            events.extend(self._read_counted(line, offset))
        if self._step._has_data:
            events.append(self._emit(EventKind.RESIDUAL, self._step.to_payload()))
        self._step, self._first_pass = _StepBuilder(), True
        for line, offset in held[split:]:
            events.extend(self._read_counted(line, offset))
        return events

    def _read_line(self, line: str, offset: int) -> list[Event]:
        events: list[Event] = []

        if self._multirun:
            line = self._behind_prefix(line)  # pyright: ignore[reportAssignmentType]  # None: skip
            if line is None:
                return events

        if self.duplicate_entry:                # VER-38 (b): the line right after the warning
            after, self._after_duplicate = self._after_duplicate, bool(
                _RE_DUPLICATE_ENTRY.match(line))
            if after and line.strip() == "[stack trace]":
                self.duplicate_entry_traces += 1
                return events

        if self.central_courant:
            started = self._section_start(line)
            if started is not None:
                return started

        # New time-step boundary: flush the previous step first.
        m = _RE_TIME.match(line)
        if m:
            central, self._central_next = self._central_next, None
            prev, first_pass, self._first_pass = self._step, self._first_pass, False
            after_start, self._after_start, self._loop_open = self._after_start, False, False
            # Rule (4): a `Time =` with no central value right after another application's
            # start may be that application's: the step it opens is tentative, and the step
            # pending, if no `Time =` opened it, is carried, neither emitted nor dropped yet.
            tentative = after_start and central is None
            if prev._tentative:
                # The solver whose central line is read prints it before each of its own `Time
                # =` lines, so a step a `Time =` with none opened, right after another
                # application's start, was that application's when a central value comes now:
                # no step of the series; what it holds goes with this pass, and so does what it
                # carried. With no central value it was a step of the series.
                if central is not None:
                    prev, first_pass = self._unopen(prev), True
                else:
                    events.extend(self._confirm(prev))
            elif self._carry and not tentative:
                # Steps carried across an application's start (the tentative step was another
                # application's): a central value now gives them to this pass; none, to the
                # series, each a step of its own, as before rule (4).
                if central is not None and not prev._opened:
                    merged = self._take_carry()
                    merged.take(prev)
                    prev, first_pass = merged, True
                else:
                    events.extend(self._flush_carry())
            # `central_courant`, rule (1): a pass's output before its `Time =` (the first pass's
            # since the application's start; a later pass's since the last step's `ExecutionTime`,
            # read into a new step by `_file_held_as_pass`: `deltaT =`, a moving mesh's motion
            # solve, the central line) is the step's this line opens; it is not a step of its
            # own, and nor is what the step pending held at the application's start. In a
            # window of a log (no start read), only a step holding nothing a solver printed of
            # a step (`deltaT =` alone) and no `ExecutionTime` is taken so: what else it holds
            # may be an earlier step's.
            carried = central is not None and not prev._opened and (
                first_pass or (prev.exec_time is None and prev.clock_time is None
                               and not prev.solver_data()))
            if tentative and not prev._opened and prev._has_data:
                self._carry.append(prev)              # rule (4), above
            elif prev._has_data and not carried:
                events.append(self._emit(EventKind.RESIDUAL, prev.to_payload()))
            self._step = prev if carried else _StepBuilder()
            self._step._tentative = tentative
            if central is not None:
                self._step.courant_mean, self._step.courant_max = central
            self._step._opened = True
            self._in_loop = True
            self._iter_index += 1
            self._region, self._coupled, self._coupled_taken = None, False, False
            val = _to_float(m.group(1))
            self._step.time = val
            # steady solvers print integer 'Time' = iteration index
            if val is not None and float(val).is_integer():
                self._step.iteration = int(val)
            else:
                self._step.iteration = self._iter_index
            self._step._has_data = True
            return events

        m = _RE_DELTAT.match(line)
        if m:
            self._step.delta_t = _to_float(m.group(1))
            self._step._has_data = True
            return events

        m = _RE_COURANT.search(line)
        if m and self._region_courant_first and _RE_REGION_COURANT.match(line):
            m = None                     # a region's line: read below, under `self._regions`
        if m:
            if self._multirun and self._region is not None:
                self._take_region_courant(_to_float(m.group(2)))     # behind a region's prefix
            else:
                self._step.courant_mean = _to_float(m.group(1))
                self._step.courant_max = _to_float(m.group(2))
                self._step._has_data = True
            return events

        if self._phi_courant:
            m = _RE_PHI_COURANT.match(line)
            if m:
                self._step.courant_mean = _to_float(m.group(1))
                self._step.courant_max = _to_float(m.group(2))
                self._step._has_data = True
                return events

        if self.central_line:
            m = _RE_CENTRAL_COURANT.match(line)
            if m:
                # Rule (1): the step's the next `Time =` opens. Rule (2): one before it with no
                # `Time =` between (never so in v2406's order) opened no step: set aside.
                self._set_aside_central()
                self._central_next = (_to_float(m.group(1)), _to_float(m.group(2)))
                return events

        if self._regions:
            m = _RE_REGION.match(line)
            if m:
                self._region, self._coupled = m.group(1), False
                return events
            if _RE_COUPLED.match(line):
                self._region, self._coupled, self._coupled_taken = None, True, False
                return events
            m = _RE_REGION_COURANT.match(line)
            if m:
                self._take_region_courant(_to_float(m.group(3)))
                return events

        m = self._re_residual.search(line)
        if m:
            fieldname, init_s, final_s, iters_s = m.groups()
            init = _to_float(init_s)
            fin = _to_float(final_s)
            if self._regions and self._region is not None:
                fieldname = f"{fieldname}{REGION_SEPARATOR}{self._region}"
            key = fieldname
            if self._regions and self._coupled:
                if self.coupled_energy and not self._coupled_taken and _is_energy(fieldname):
                    # VER-44: the assembled matrix's one line, apart from every region.
                    self._coupled_taken = True
                    self.coupled_stored += 1
                    key = f"{fieldname}{REGION_SEPARATOR}{COUPLED_PLACE}"
                else:
                    # No region the log names: stored under none, never merged into one.
                    self.unattributed += 1
                    key = None
            if key is not None:
                # T-LOG-LIMIT: one string per name, not a new one each step (equal strings)
                key = sys.intern(key)
                if init is not None:
                    self._step.initial_residuals[key] = init
                    self._step.first_initial_residuals.setdefault(key, init)
                    self._step.first_offsets.setdefault(key, offset)
                if fin is not None:
                    self._step.final_residuals[key] = fin
                if len(iters_s) <= 19:      # a label (64 bits at most); past Python's
                    # 4,300-digit `int()` limit a longer one would end the read
                    self._step.solver_iterations[key] = int(iters_s)
                self._step._has_data = True
            # per-line divergence: a NaN/Inf residual is an immediate red flag
            if _is_bad(init) or _is_bad(fin):
                events.extend(self._before_event())
                events.append(
                    self._emit(
                        EventKind.DIVERGENCE,
                        DivergencePayload(
                            field=fieldname,
                            residual=init if _is_bad(init) else fin,
                            is_nan=(_is_bad(init) and math.isnan(init))
                            or (_is_bad(fin) and math.isnan(fin)),
                            is_inf=(_is_bad(init) and math.isinf(init))
                            or (_is_bad(fin) and math.isinf(fin)),
                        ),
                        severity=Severity.ERROR,
                        log_offset=offset,
                    )
                )
            return events

        m = _RE_CONTINUITY.search(line)
        if m:
            self._step.continuity = ContinuityErrors(
                sum_local=_to_float(m.group(1)),
                **{"global": _to_float(m.group(2))},
                cumulative=_to_float(m.group(3)),
            )
            self._step._has_data = True
            return events

        m = _RE_BOUNDING.match(line)
        if m:
            events.extend(self._before_event())
            events.append(
                self._emit(
                    EventKind.WARN,
                    WarnPayload(category="bounding", field=m.group(1), count=1,
                                minimum=_to_float(m.group(2)), maximum=_to_float(m.group(3)),
                                average=_to_float(m.group(4)) if m.group(4) else None),
                    severity=Severity.WARN,
                    log_offset=offset,
                )
            )
            return events

        m = _RE_EXECTIME.search(line)
        if m:
            self._step.exec_time = _to_float(m.group(1))
            self._step.clock_time = _to_float(m.group(2))
            self._step._has_data = True
            if self.central_line and not self._multirun and self._step._opened:
                self._held = []          # rule (1): the next pass's, if a central line comes
            return events

        if _RE_FOAM_FATAL.search(line):
            self._foam_fatal_seen = True
            self._crash_emitted = True
            events.extend(self._before_event())
            events.append(
                self._emit(
                    EventKind.CRASH,
                    CrashPayload(foam_fatal=True, tag="foam_fatal"),
                    severity=Severity.ERROR,
                    log_offset=offset,
                )
            )
            return events

        # The banner wins. It contains the same words a real crash does, and it
        # is present on every healthy run, so it has to be excluded before the
        # crash patterns are consulted rather than after.
        if _RE_FPE_BANNER.search(line):
            return events

        if _RE_STACK_TRACE_HEADER.search(line):
            # The header says a fatal signal fired; the frame naming *which* one
            # is a line or two below it. Remember the offset and wait — emitting
            # here would permanently record "FATAL" for a crash the log
            # identifies precisely, and events are immutable once emitted.
            if not self._crash_emitted and self._stack_trace_at is None:
                self._stack_trace_at = offset
            return events

        if _RE_FATAL_SIGNAL.search(line):
            # A stack trace is many lines; one CRASH per run is the fact.
            if self._crash_emitted:
                return events
            self._crash_emitted = True
            events.extend(self._before_event())
            events.append(
                self._emit(
                    EventKind.CRASH,
                    CrashPayload(signal=_signal_name(line), tag="fatal_signal"),
                    severity=Severity.ERROR,
                    # The header, not this frame: it is where the failure starts
                    # in the log, and it is the line a reader wants shown.
                    log_offset=self._stack_trace_at
                    if self._stack_trace_at is not None else offset,
                )
            )
            self._stack_trace_at = None
            return events

        # No pattern read it: counted unread (ADP-3) unless it is blank (`False`: not counted).
        self._unread = bool(line.strip())
        return events


def parse_log_file(path: str, run_id: str, return_code: int | None = 0) -> list[Event]:
    """Parse a complete log file from disk into Events."""
    with open(path, "r", errors="replace") as fh:
        text = fh.read()
    return LogParser(run_id=run_id).parse_text(text, return_code=return_code)
