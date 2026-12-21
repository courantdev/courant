"""Read a real OpenFOAM case directory into a CaseConfig (live path).

Uses foamlib to parse the dictionaries that matter for diagnosis. Best-effort and
defensive: a missing file or key is skipped, never fatal — real cases vary. This is
what makes the live DockerRunner path work end to end (config_view over real files).
"""

from __future__ import annotations

import math
import os
import re
import stat
import zlib
from collections import Counter
from typing import TYPE_CHECKING, Any, cast

from courant.case import wordre
from courant.case.config import CaseConfig, LinearSolverSpec, phase_pseudonym, region_pseudonym
from courant.case.reads import kind as path_kind
from courant.case.reads import may_read, reading, reason, regular_file, unknown
from courant.spec.deck import INCLUDE_DIRECTIVES

if TYPE_CHECKING:
    from courant.forks import Pair


def _scalar(v):
    """Extract a float from foamlib's varied return types (number, dimensioned, tuple)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if hasattr(v, "value"):
        try:
            return float(v.value)  # foamlib Dimensioned
        except Exception:  # noqa: BLE001
            return None
    if isinstance(v, (tuple, list)) and v:
        last = v[-1]
        return float(last) if isinstance(last, (int, float)) else None
    return None


def _count(v) -> int | None:
    """A loop count (`nCorrectors` and the like) as an int, or None when the entry is not a finite
    number: `int()` of `inf` or `nan` raises, and the solver cannot read such a count as a label
    either, so the reader leaves it unread rather than ending in a traceback (the invariants test,
    `tests/invariants/test_inv6_readers.py`, mutant `fvSolution+huge`)."""
    s = _scalar(v)
    return int(s) if s is not None and math.isfinite(s) else None


def _tokens(v) -> str | None:
    """Render a scheme value (tuple of tokens or string) as a string."""
    if isinstance(v, (tuple, list)):
        return " ".join(str(t) for t in v)
    if v is None:
        return None
    return str(v)


def _get(f, *key):
    if isinstance(f, _Dictionary):
        return f.need(*(key[0] if len(key) == 1 and isinstance(key[0], tuple) else key))
    try:
        # no key: IndexError, caught below
        return f[key if len(key) > 1 else key[0]]  # pyright: ignore[reportGeneralTypeIssues]
    except Exception:  # noqa: BLE001 — missing key, or an unreadable file
        return None


#: The words OpenFOAM's `Switch` reads (`Switch.C`), each to its value.
_SWITCH = {"true": True, "on": True, "yes": True, "y": True, "t": True,
           "false": False, "off": False, "no": False, "n": False, "f": False, "none": False}


def _solver_log(v) -> float | None:
    """A solver entry's `log`, as a number (a word foamlib reads as a boolean counts as one), or
    None when it is not written or is not a number."""
    if isinstance(v, bool):
        return float(v)
    return _scalar(v)


def _switch(v) -> bool | None:
    """A `Switch` entry as OpenFOAM reads it, or None when absent or not a switch word."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    return _SWITCH.get(str(v).strip().lower()) if isinstance(v, str) else None


# ---------------------------------------------------------------- directives (TRD VER-3b)
#: Directive keys that set nothing the checks read: `#inputMode` changes how a repeated key is
#: read (its own rule, `deck.repeated_under_input_mode`); `#includeFunc` and `#includeModel` add
#: a function object or a model.
_INERT = frozenset({"#inputMode", "#includeFunc", "#includeModel"})
#: The include directives `deck.expand` follows inside the case: the deck's one list.
_FOLLOWED_INCLUDES = INCLUDE_DIRECTIVES


def _unexpanded(v) -> str | None:
    """The macro or directive a value is written as, when foamlib returns it unexpanded
    (`$nuVal`, `#calc "0.25*2"`, `(DimensionSet, '$nuVal')`), else None."""
    if isinstance(v, str):
        return v if v.startswith(("$", "#")) else None
    if isinstance(v, (tuple, list)):
        words = [x for x in v if isinstance(x, str)]
        for i, w in enumerate(words):
            if w.startswith(("$", "#")):
                return " ".join(words[i:])
    return None


def _entries_of(scope) -> list[tuple[str, object]]:
    """(key, value) of each entry of one dictionary level, in order, a repeated directive key
    (two `#include`s) once per occurrence. By `keys()`: a `FoamFile`'s own `items()` walks every
    level at once. Linear in the keys: one `getall` per repeated key, not one per occurrence
    (review 0.7.0, A1-3: 7,776 `#include`s left past the depth bound took minutes)."""
    if not hasattr(scope, "keys"):
        return []
    try:
        keys = [k for k in scope.keys() if k is not None]  # noqa: SIM118
    except Exception:  # noqa: BLE001
        return []
    counts = Counter(keys)
    every: dict[Any, list | None] = {}                  # a repeated key's values, read once
    out, seen = [], {}
    for k in keys:
        i = seen[k] = seen.get(k, -1) + 1
        try:
            if counts[k] > 1 and hasattr(scope, "getall"):
                if k not in every:
                    every[k] = None                     # stays None when `getall` raises
                    every[k] = list(scope.getall(k))
                values = every[k]
                v = values[i] if values is not None else None
            else:
                v = scope[k]
        except Exception:  # noqa: BLE001
            v = None
        out.append((str(k), v))
    return out


def _hiding(name: str) -> bool:
    """Whether a key foamlib returns is a directive that may set the entries around it: an
    include, a `$name;` dictionary merge, `#remove`, `#default`, ..."""
    return name.startswith("$") or (name.startswith("#") and name not in _INERT)


def _shown(name: str, value) -> str:
    if name.startswith("$") or value is None:
        return name
    words = value if isinstance(value, (tuple, list)) else (value,)
    return " ".join([name, *(str(w) for w in words)])


def _names(keys, name: str) -> bool:
    """Whether one of a dictionary's `keys` names `name` for certain: the lookup v2406 makes,
    `dictionary::csearch` (`wordre.csearch`, the one `deck.block` and the relaxation make; a
    third, `first_match` in declaration order, was here: T-FOLLOWUP-MINORS (5)). A quoted
    keyword is a regular expression the case wrote, matched with bounded work: Python's `re`
    backtracks exponentially on `"(a+)+b"` against a long name, holding the interpreter's lock,
    so `courant verify <case>` and `courant preflight` hung on a `$name;` in a solver entry
    (final review, 21 Oct 2026). A keyword the matcher does not evaluate is not taken to name
    it, so with none certain the `$name;` is noted as not read."""
    def key(k) -> tuple[str, bool]:
        text = str(k)
        quoted = len(text) > 1 and text[0] == text[-1] == '"'
        return (text[1:-1], True) if quoted else (text, False)

    hits, _ = wordre.csearch([key(k) for k in keys], name)
    return bool(hits)


class _Dictionary:
    """One case dictionary, for the values the checks read (TRD VER-3b).

    foamlib expands no macro and follows no include: it returns `$nuVal` as written and an
    `#include` as a key, and `_scalar` made the first None, so a viscosity of 0.5 behind a macro
    was a viscosity not checked, in silence. Every value is read through `need`, which notes it as
    not read when foamlib returns it unexpanded or a directive in its scope may set it (any
    directive when it is absent; one after it when it is written: OpenFOAM reads in order), and
    when its file writes it twice under an `#inputMode` other than merge. The value itself is
    returned as foamlib read it, so a verdict under the default checks moves on nothing (GATE-13);
    what was not read reaches `CaseConfig.unread_values` and "not assessed".

    With `follow` (`--checks next`, `case.directives`), a dictionary with such a value is read
    again as the solver reads it (`courant.spec.deck.expand`: its includes inside the case
    followed, its macros expanded), once, and only what still cannot be read is noted. A solver
    entry that merges another (`pFinal { $p; relTol 0; }`, as every tutorial writes it) inherits
    values the checks read on that entry, so the merge is not noted.
    """

    def __init__(self, raw, path: str, rel: str, case_dir: str, follow: bool,
                 merge_values: bool = False):
        self.raw, self.path, self.rel, self.case_dir, self.follow = raw, path, rel, case_dir, follow
        self.merge_values = merge_values                    # `case.merge_with_value`, `_inherited`
        self.expanded = None
        self._tried = False
        self._text: str | None = None
        self.hidden: list[tuple[str, str, str]] = []        # (where, kind, as written)

    @property
    def source(self):
        return self.expanded if self.expanded is not None else self.raw

    def text(self) -> str | None:
        if self._text is None:
            from pathlib import Path

            from courant.spec import deck

            try:
                self._text, _ = deck._read_text(Path(self.case_dir), self.rel)
            except OSError:             # a directory on the way cannot be searched (`Path.is_file`
                self._text = None       # raises): not read, as `_readable` already recorded
        return self._text

    def as_written(self) -> str | None:
        """The file's text as written, its comments kept (`courant.case.dictscan` reads them as
        the solver does, where `text` strips them without regard to strings), or None when it
        cannot be read. Read when asked, for TRD VER-13a under `--checks next` alone, and noted
        as `text` notes it (VER-14; MCP-3 asked first). A `.gz` (faSchemes opened as OpenFOAM
        opens it, `area_march_declared_steady`) is inflated by the mesh reader's one rule
        (`polymesh._raw`: its bound, and a `.gz` that does not inflate is not read); a plain
        file is read as it always was."""
        from pathlib import Path

        from courant.case.polymesh import _raw
        from courant.case.reads import reading

        try:
            with reading(self.path):
                return _raw(Path(self.path)).decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001 — outside the roots, gone, not a file: not read
            return None

    def expand(self) -> bool:
        """Read the dictionary as the solver reads it, once; whether that gave a dictionary."""
        if not self._tried:
            self._tried = True
            import warnings
            from pathlib import Path

            from foamlib import FoamFile

            from courant.spec import deck

            text = self.text()
            if text is not None:
                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")     # foamlib on a merged repeated key
                        from courant.case import foamguard

                        expanded = deck.expand(text, Path(self.path), Path(self.case_dir))
                        foamguard.check_text(expanded, Path(self.path).name)
                        self.expanded = FoamFile.loads(expanded)
                except Exception:  # noqa: BLE001 — what stays unread is noted as such
                    self.expanded = None
        return self.expanded is not None

    def need(self, *keys):
        """The value at `keys` as foamlib read it (None when absent), noting it when it was not
        read as the solver read it."""
        value, why = self._look(keys)
        if why is not None and self.follow and self.expand():
            value, why = self._look(keys)
        if why is not None:
            self.hidden.append(why)
        return value

    def scope(self, *keys):
        """The dictionary at `keys`, for a reader that reads each of its entries: under `follow`
        read as the solver reads it first, when anything in it is not as written; a directive
        among its entries is noted (an entry it may set is not read)."""
        if self.follow and _tainted(_get_quiet(self.source, *keys)):
            self.expand()
        found = self.need(*keys)
        for name, v in _entries_of(found):
            if _hiding(name) and not self._inherited(name, keys):
                self.hidden.append(("/".join(keys), "directive", _shown(name, v)))
        return found

    def _look(self, keys) -> tuple[Any, tuple[str, str, str] | None]:
        scope: Any = self.source
        value = None
        for depth, key in enumerate(keys):
            entries = _entries_of(scope)
            names = [k for k, _ in entries]
            at = names.index(key) if key in names else None
            for j, (name, v) in enumerate(entries):
                if (at is None or j > at) and _hiding(name) and \
                        not self._inherited(name, keys[:depth]):
                    try:
                        found = _walk(self.source, keys)
                    except Exception:  # noqa: BLE001
                        found = None
                    return found, ("/".join(keys[:depth + 1]), "directive", _shown(name, v))
            if at is None:
                return None, None
            try:
                scope = scope[key]
            except Exception:  # noqa: BLE001
                return None, None
            value = scope
        token = _unexpanded(value)
        if token is not None:
            return value, ("/".join(keys), "token", token)
        if "#inputMode" in _keys(self.source):
            from courant.spec import deck

            text = self.text()
            mode = deck.repeated_under_input_mode(text, tuple(keys)) if text else None
            if mode is not None:
                return value, ("/".join(keys), "inputMode", mode)
        return value, None

    def _inherited(self, name: str, scope_keys) -> bool:
        """A `$name;` in a solver entry naming another solver entry of the same `solvers`.

        With `merge_values` (`case.merge_with_value`, `--checks next`), only a merge that stands
        alone, which foamlib reads with no value: OpenFOAM's `$p` takes no `;`, so
        `{ $p tolerance 0.02; }` merges `p` and then reads `tolerance 0.02`, where foamlib reads one
        keyword `$p` whose value is `tolerance 0.02`, and the entry's own tolerance is gone. Such a
        merge is noted (deck-oracle DO-2, v2406's pimpleFoam movingCone). Without it, 0.7.0's: any
        merge naming a sibling is taken as read, so nothing says so."""
        if not name.startswith("$") or len(scope_keys) != 2 or scope_keys[0] != "solvers":
            return False
        if self.merge_values:
            entry = dict(_entries_of(_get_quiet(self.source, *scope_keys)))
            if entry.get(name) is not None:
                return False
        return _names([k for k, _ in _entries_of(_get_quiet(self.source, "solvers"))], name[1:])

    def report(self) -> str | None:
        """What was not read, in a sentence per cause, for `CaseConfig.unread_values`: local, it
        quotes what the case wrote (bounded, `_quoted`)."""
        groups: dict[tuple[str, str], list[str]] = {}
        for where, kind, shown in self.hidden:
            wheres = groups.setdefault((kind, shown), [])
            if where not in wheres:
                wheres.append(where)
        return "; ".join(self._sentence(kind, shown, wheres)
                         for (kind, shown), wheres in groups.items()) or None

    def keys_report(self, phases=()) -> str | None:
        """The same for `CaseConfig.unread_keys` and so the finding `case.unread_value`, which
        reaches the Evidence Bundle: the key paths the reader read and how each is written
        (`_kind`), never what was written (a macro's name, an include's path, an expression: the
        customer's text, which pattern scrubbing cannot recognise; the review of 21 Oct 2026). A
        key path is OpenFOAM's keywords and the entry names the case writes, as written (a
        solver entry's field or pattern, `solvers/U`), with every phase name in it, one of
        `phases`, written as its place in that list (`crudeOilX/nu` is `phase1/nu`,
        `solvers/alpha.crudeOilX/tolerance` is `solvers/alpha.phase1/tolerance`;
        `config.phase_pseudonym`, the final review of 0.6.0)."""
        groups: dict[str, list[str]] = {}
        for where, kind, shown in self.hidden:
            wheres = groups.setdefault(_kind(kind, shown), [])
            where = _pseudonymous(where, phases)
            if where not in wheres:
                wheres.append(where)
        return "; ".join(f"{', '.join(wheres)} ({kind})" for kind, wheres in groups.items()) \
            or None

    def _sentence(self, kind: str, shown: str, wheres: list[str]) -> str:
        what = ", ".join(wheres)
        verb = "is" if len(wheres) == 1 else "are"
        written = _quoted(shown)
        if kind == "inputMode":
            return (f"{what} {verb} written more than once under '#inputMode {written}', whose "
                    "rule Courant does not follow")
        if kind == "token":
            if not shown.startswith("$"):
                return f"{what} {verb} written as '{written}', which Courant does not evaluate"
            if self.follow:
                return f"{what} {verb} written as '{written}', a macro that could not be expanded"
            return (f"{what} {verb} written as '{written}', a macro the default checks do not "
                    "expand (--checks next does)")
        head = f"{what} may be set by '{written}', "
        directive = shown.split()[0]
        if directive in _FOLLOWED_INCLUDES:
            from pathlib import Path

            from courant.spec import deck

            inc = shown[len(directive):].strip().strip('"')
            _, why = deck.include_target(Path(self.path), inc, Path(self.case_dir))
            if why is not None:
                return head + f"which could not be followed: {why}"
        elif not directive.startswith("$"):
            return head + "which Courant does not follow"
        if self.follow:
            return head + "which could not be followed"
        return head + "which the default checks do not follow (--checks next does)"


#: The most of what a case wrote the local sentence quotes.
_QUOTED = 60


def _phase_name(p) -> str:
    """One phase of `phases` as its name. multiphaseInterFoam writes each phase's dictionary in
    the list, `phases (water { nu 1e-06; ... } air { ... });`, which foamlib returns as
    (name, dictionary) pairs: the name is the pair's first. (Its `nu` there is not read:
    deck-oracle DO-1b.)"""
    if isinstance(p, tuple) and len(p) == 2 and isinstance(p[0], str) and hasattr(p[1], "keys"):
        return p[0]
    return str(p)


def _pseudonymous(where: str, phases) -> str:
    """`where`, a key path, with each of `phases` it names as a whole word (between characters
    that are not letters, digits or `_`: `alpha.water`, `water/nu`) written as its place in
    `phases` (`config.phase_pseudonym`)."""
    listed = [str(p) for p in phases or () if str(p)]
    if not listed:
        return where
    words = "|".join(re.escape(p) for p in sorted(listed, key=len, reverse=True))
    return re.sub(rf"(?<![A-Za-z0-9_])(?:{words})(?![A-Za-z0-9_])",
                  lambda m: phase_pseudonym(listed, m.group(0)), where)


def _kind(kind: str, shown: str) -> str:
    """How a value not read is written, in the finding's fixed vocabulary (`keys_report`):
    `macro` for a value written as `$name`; `directive` for one written as `#calc ...`, or set
    by a directive in its scope (an include, a `$name;` merge, `#remove`); `#inputMode` for a key
    written twice under it."""
    if kind == "token":
        return "macro" if shown.startswith("$") else "directive"
    return "#inputMode" if kind == "inputMode" else "directive"


def _quoted(shown: str) -> str:
    return shown if len(shown) <= _QUOTED else shown[:_QUOTED].rstrip() + "..."


def _keys(scope) -> list:
    try:
        return list(scope.keys()) if hasattr(scope, "keys") else []
    except Exception:  # noqa: BLE001
        return []


def _walk(src, keys):
    v = src
    for k in keys:
        v = v[k]
    return v


def _tainted(v) -> bool:
    """Whether anything in `v` is written through a directive or a macro."""
    if _unexpanded(v) is not None:
        return True
    return any(_hiding(k) or _tainted(x) for k, x in _entries_of(v))


def _get_quiet(src, *keys):
    try:
        return _walk(src, keys)
    except Exception:  # noqa: BLE001
        return None


#: The file whose presence makes a case multi-region: v2406's chtMultiRegionFoam reads its
#: regions from it (`regionProperties rp(runTime)`, createMeshes.H; src/meshTools/regionModel/
#: regionProperties/regionProperties.C reads `constant/regionProperties`), and each region reads
#: its own `system/<region>/fvSchemes`.
REGION_PROPERTIES = os.path.join("constant", "regionProperties")
#: A region's name as this reader accepts it: a word that names a directory under `constant/`,
#: never `.` or `..` or a path.
_REGION_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]{0,127}")
#: One group of `regions`: its kind (`fluid`, `solid`, ...) and the list of its region names.
_REGION_GROUP = re.compile(r"\s*(\w{1,64})\s*\(([^()]*)\)\s*")


def multi_region(case_dir: str | os.PathLike[str], solver: str | None, *,
                 pair: Pair | None) -> bool:
    """Whether a case is read as regions: the solver that ran is one that reads its case as
    regions (`courant.case.solvers.is_multi_region`: chtMultiRegionFoam,
    chtMultiRegionSimpleFoam, chtMultiRegionTwoPhaseEulerFoam, foamMultiRun) and the case holds
    `constant/regionProperties`. The one predicate of which case is read as regions
    (T-MULTI-REGION): the case reader and the heat reader ask it. A single-region solver beside
    a stray `regionProperties` never read it, so its case is read as one region. `solver` is the
    log's (`solvers.solver_exec`), else `controlDict`'s `application`; `pair` the (fork, version)
    pair the run was read as, or None (APL-8). (`mesh.solver_mesh` names no mesh beside any
    `regionProperties`, the conservative side, as the committed tests hold.)"""
    from courant.case.solvers import is_multi_region

    return is_multi_region(solver, pair=pair) and os.path.lexists(
        os.path.join(os.fspath(case_dir), REGION_PROPERTIES))


def application(case_dir: str | os.PathLike[str]) -> str | None:
    """`system/controlDict`'s `application`, as the case reader reads it (`read_case_config`),
    or None when the file is not there or cannot be read. Noted when read (VER-14); asked only
    under `case.regions.whole`, by `mesh.solver_mesh`, when no log names the solver."""
    from foamlib import FoamFile

    path = os.path.join(os.fspath(case_dir), "system", "controlDict")
    if not may_read(path) or not path_kind(path, stat.S_ISREG):
        return None
    try:
        f = FoamFile(path)
        _parse(f, path)
    except Exception:  # noqa: BLE001 - unreadable: no application read
        return None
    value = _get(f, "application")
    return str(value) if value is not None else None


def debug_switch(case_dir: str | os.PathLike[str], name: str) -> int | None:
    """`system/controlDict`'s `DebugSwitches/<name>`, the integer level the case sets for a
    class's debug switch, or None when the file, the dictionary or the entry is not there or the
    value is not an integer (a `$macro`, a directive). v2406 reads it at the solver's start and
    sets the class's switch from it (`Time::readDict`, src/OpenFOAM/db/Time/TimeIO.C lines 103
    to 115: `debug::debugObjects().setValues(*localDict, true)`). Noted when read (VER-14);
    asked only by TRD VER-39's sentence of a log with no residual history (`SolverPerformance`,
    `sentences.SOLVER_PERFORMANCE_OFF`), under `say.why`."""
    from foamlib import FoamFile

    path = os.path.join(os.fspath(case_dir), "system", "controlDict")
    if not may_read(path) or not path_kind(path, stat.S_ISREG):
        return None
    try:
        f = FoamFile(path)
        _parse(f, path)
    except Exception:  # noqa: BLE001 - unreadable: nothing read
        return None
    value = _get(f, "DebugSwitches", name)
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def momentum_predictor(case_dir: str | os.PathLike[str], loop: str) -> bool | None:
    """`system/fvSolution`'s `<loop>/momentumPredictor` (`loop` is `SIMPLE`, `PIMPLE` or `PISO`,
    the dictionary the solver's control reads), as a `Switch` (`_switch`); None when the file, the
    dictionary or the entry is not there, or the value is not a switch word (a `$macro`, a
    directive). Noted when read (VER-14); asked only by the reading check (APL-7, under
    `--checks next`), which supplies the default itself (`solvers.MOMENTUM_PREDICTOR_DEFAULT`,
    solutionControl.C's `getOrDefault("momentumPredictor", true)`)."""
    return loop_switch(case_dir, loop, "momentumPredictor")


def loop_switch(case_dir: str | os.PathLike[str], loop: str, keyword: str) -> bool | None:
    """`system/fvSolution`'s `<loop>/<keyword>` as a `Switch` (`_switch`), the one reader of a
    solution control's switch: `momentumPredictor` (`momentum_predictor`), and `frozenFlow`
    (TRD VER-30, the prescribed flow the reading check reads, `reading.prescribed_flow`). None
    when the file, the dictionary or the entry is not there, or the value is not a switch word;
    the caller supplies the source's default. Noted when read (VER-14)."""
    from foamlib import FoamFile

    path = os.path.join(os.fspath(case_dir), "system", "fvSolution")
    if not may_read(path) or not path_kind(path, stat.S_ISREG):
        return None
    try:
        f = FoamFile(path)
        _parse(f, path)
    except Exception:  # noqa: BLE001 - unreadable: nothing read
        return None
    return _switch(_get(f, loop, keyword))


def single_region_solver(case_dir: str | os.PathLike[str], solver: str | None, *,
                         pair: Pair | None) -> bool:
    """Whether a case beside a `regionProperties` was solved as one region
    (T-MULTI-REGION-2, `case.regions.whole`): the solver (the log's, else `application`) is one
    the gate knows (`solvers.is_known`, v2406's list) and does not read regions
    (`multi_region`). An unknown or in-house solver is not taken to be single-region."""
    from courant.case.solvers import is_known

    ran = solver or application(case_dir)
    return is_known(ran, "next", pair=pair) and not multi_region(case_dir, ran, pair=pair)


def regions_not_ruled_out(case_dir: str | os.PathLike[str], solver: str | None, *,
                          pair: Pair | None) -> bool:
    """Whether a case may have been solved as regions: it holds a `regionProperties` and its
    solver (the log's, else `application`) is not a known single-region one
    (`single_region_solver`). A multi-region solver is; so, on the conservative side, is an
    unknown or in-house solver; a stray file beside simpleFoam is not. Asked once per case by the
    specification reader under `--checks next` (`spec.as_run.AsRun.regions`), which passes the
    answer down: nothing else there tests for the file."""
    return os.path.lexists(os.path.join(os.fspath(case_dir), REGION_PROPERTIES)) and (
        not single_region_solver(case_dir, solver, pair=pair))


def read_region_properties(case_dir: str) -> dict[str, tuple[str, ...]] | None:
    """`constant/regionProperties` as v2406 reads it (regionProperties.C: the `regions` list of
    kinds, each followed by its regions' names), as `{"fluid": ("air",), "solid": ("plate",)}`
    in the file's order; None when the case has no such file (one region). Noted for the
    manifest once read (VER-14), confined (MCP-3).

    Raises `OSError` when it cannot be read, and `ValueError` when it is not read whole: a
    directive or a macro in it, no `regions` entry, a list that is not kinds and lists of names,
    a name that is not one directory's, or one region named twice. The caller says so (TRD
    VER-22). The one reader of the file's contents; T-MULTI-REGION is to fill
    `CaseConfig.regions` from it."""
    from courant.spec import deck

    path = os.path.join(case_dir, REGION_PROPERTIES)
    if not os.path.lexists(path):
        return None
    with reading(path), open(path, encoding="utf-8", errors="replace") as fh:
        text = deck.strip_comments(fh.read())
    if "#" in text or "$" in text:
        raise ValueError("a directive or a macro is written in it")
    raw = deck.entry(text, "regions")
    if raw is None or not (raw.startswith("(") and raw.endswith(")")):
        raise ValueError("no `regions` list")
    body, at, out = raw[1:-1], 0, {}
    seen: set[str] = set()
    while at < len(body.rstrip()):
        m = _REGION_GROUP.match(body, at)
        if m is None:
            raise ValueError("`regions` is not a list of kinds and lists of names")
        names = tuple(m.group(2).split())
        if not all(_REGION_NAME.fullmatch(n) for n in names) or seen & set(names) \
                or len(set(names)) != len(names):
            raise ValueError("a region's name is not a directory's, or is written twice")
        seen.update(names)
        out[m.group(1)] = out.get(m.group(1), ()) + names
        at = m.end()
    return out


#: The file a phase system reads its phases from: v2406's twoPhaseEulerFoam and
#: multiphaseEulerFoam (`phaseSystem`, the `phases` word list), OpenFOAM.org's multiphaseEuler
#: alike. Each phase then reads its own `turbulenceProperties.<phase>` (`momentumTransport.<phase>`,
#: `IOobject::groupName`), and logs its own `Selecting` lines.
PHASE_PROPERTIES = os.path.join("constant", "phaseProperties")
#: One phase's name as this reader accepts it: a word, nothing a list or a dictionary is made of.
_PHASE_NAME = re.compile(r'[^\s(){}";$#]{1,128}')


def read_phase_properties(case_dir: str | os.PathLike[str]) -> tuple[str, ...] | None:
    """`constant/phaseProperties`' `phases` list as a phase system reads it (`phases (air
    particles);`), in the file's order; None when the case has no such file (no Euler phase
    system ran; DPMFoam and its kin name their continuous phase in transportProperties).
    Noted for the manifest once read (VER-14), confined (MCP-3). A phase's name is the case
    author's word: the caller compares it and never quotes it (`config.phase_pseudonym`).

    Raises `OSError` when it cannot be read, and `ValueError` when the list is not read whole: a
    directive or a macro at the file's top level (either may write `phases`), no `phases` entry,
    or one that is not a list of words. Unlike `read_region_properties`, which refuses a `#` or
    `$` anywhere, it refuses them at the top level only: a nested one cannot write `phases`. Asked by
    the specification reader under `spec.turbulence_block` (`spec.as_run.AsRun._per_phase`) and by
    the case fingerprint (`courant.case.fingerprint`, TRD APL-2)."""
    return read_phase_list(case_dir, PHASE_PROPERTIES)


def read_phase_list(case_dir: str | os.PathLike[str], rel: str) -> tuple[str, ...] | None:
    """The `phases` word list of the dictionary `rel` under the case, as `read_phase_properties`
    reads `constant/phaseProperties` (its one implementation): in the file's order; None when the
    file is not there. The case fingerprint asks it of `constant/thermophysicalProperties` too,
    where compressibleInterFoam and its kin list their phases (`phases (water air);`). Noted once
    read (VER-14), confined (MCP-3); raises `OSError` and `ValueError` as `read_phase_properties`
    does."""
    from courant.spec import deck

    path = os.path.join(os.fspath(case_dir), rel)
    if not os.path.lexists(path):
        return None
    with reading(path), open(path, encoding="utf-8", errors="replace") as fh:
        text = deck.strip_comments(fh.read())
    top = deck._top_level(text)
    if "#" in top or "$" in top:
        raise ValueError("a directive or a macro is written at its top level")
    raw = deck.entry(text, "phases")
    if raw is None or not (raw.startswith("(") and raw.endswith(")")):
        raise ValueError("no `phases` list")
    names = tuple(raw[1:-1].split())
    if not names or not all(_PHASE_NAME.fullmatch(n) for n in names):
        raise ValueError("`phases` is not a list of words")
    return names


def _ddt_read_whole(fs: _Dictionary, case_dir: str) -> bool:
    """TRD VER-13a, under `--checks next` only (`cfl.steady`): whether foamlib's reading of
    `ddtSchemes` in `system/fvSchemes` is the solver's, every entry, so that its `default` and
    its other entries (`CaseConfig.ddt_terms`) are the case's declaration
    (`CaseConfig.ddt_read_whole`). Asked right after `ddtSchemes/default` is read. The same rule
    is asked of `system/finite-area/faSchemes` (`area_march_declared_steady`, `fa.equations`).
    Yes only when every one of these holds, else no, and the run is judged as v0.5.0 judged it:

    - foamlib parsed the file as written (`fs.raw`), the reader did not read it again expanded
      (`fs.expanded`), and no value under `ddtSchemes` was noted as unread;
    - the case holds no `constant/regionProperties` (`REGION_PROPERTIES`): a multi-region case,
      whose regions read `system/<region>/fvSchemes`;
    - `courant.case.dictscan` follows all of the file, its comments and strings read as v2406's
      tokenizer reads them, and finds no `#` or `$` outside a comment or a string value: so no
      `#include`, followed or not (the review of hp6/final: under `--checks next` an include
      after `ddtSchemes { ddt(T) Euler; }` that writes `ddtSchemes { default steadyState; }` was
      expanded, foamlib kept the later block where v2406 merges the two, and a transient run's
      breach was spared), no `$name;` merge, no `#remove`, and no `#inputMode` in any
      dictionary of the file (the review of hp6/final: under `#inputMode protect` v2406 keeps the
      first of two `default`s, inputMode.C sets `entry::globalInputMode` for every entry read
      after it, and `_hiding` takes `#inputMode` for inert); nor a slash-scoped keyword
      (`ddtSchemes/ddt(T) Euler;` at the top level sets an entry of `ddtSchemes`, entryIO.C);
    - at the file's top level `ddtSchemes` is written once, as a dictionary, under that word,
      and no `select` is written: v2406's `schemesLookup::selectedDict` then reads the
      dictionary `select` names in place of the file's top level (schemesLookup.C,
      `readIfPresent("select", select, keyType::LITERAL)`, `subDict(select)`; the review of
      hp6/final);
    - inside `ddtSchemes` no keyword is written twice, quoted or not, and no entry is a
      dictionary. v2406 holds a keyword by its text, and which of two writings it keeps depends
      on the `#inputMode` in force (entryIO.C: merge and overwrite the later, protect the earlier,
      error neither); this replaces a test of foamlib's keys, which hold one copy and so could
      never see a second (the review of hp6/final);
    - foamlib's keywords, at the top level and in `ddtSchemes`, are the scan's, in order, as
      written: where the two readings of the file differ, foamlib's is not taken for the
      solver's.

    Linear in the file's length (`dictscan`): the review of hp6/final found the comment pattern
    `deck._read_text` strips with and `deck._repeated`'s entry pattern quadratic on hostile input
    (an unclosed comment, a keyword written many times inside a string), asked on every default
    `courant verify <case>`. Not asked under the default checks: the reader reads nothing for
    VER-13a there (`read_case_config`'s `steady_ddt`)."""
    from courant.case import dictscan

    if fs.raw is None or fs.expanded is not None:
        return False
    if any(where == "ddtSchemes" or where.startswith("ddtSchemes/") for where, _, _ in fs.hidden):
        return False
    if os.path.lexists(os.path.join(case_dir, REGION_PROPERTIES)):
        return False
    text = fs.as_written()
    found = dictscan.scan(text) if text is not None else None
    if found is None:
        return False
    top = found.at()
    if [e.key for e in top].count("FoamFile") > 1:
        return False
    top = [e for e in top if e.key != "FoamFile"]       # the header: foamlib lists no key for it
    words = [dictscan.unquoted(e.key) for e in top]
    if words.count("ddtSchemes") != 1 or "select" in words or \
            not any(e.key == "ddtSchemes" and e.dictionary for e in top):
        return False
    inner = found.at("ddtSchemes")
    names = [dictscan.unquoted(e.key) for e in inner]
    if len(names) != len(set(names)) or any(e.dictionary for e in inner):
        return False
    return ([k for k, _ in _entries_of(fs.raw)] == [e.key for e in top]
            and [k for k, _ in _entries_of(_get_quiet(fs.raw, "ddtSchemes"))]
            == [e.key for e in inner])


#: The word a braced block is replaced by for the re-parse (`_braced_read`), with its index; a
#: file that already writes it is not read this way.
_BRACED_MARK = "__courant_braced_"


def _schemes_file(rel: str) -> bool:
    """Whether `rel` is a case's `system/fvSchemes` or a region's `system/<region>/fvSchemes`."""
    parts = rel.replace(os.sep, "/").split("/")
    return parts[0] == "system" and parts[-1] == "fvSchemes" and len(parts) in (2, 3)


def _braced_read(d: _Dictionary) -> bool:
    """TRD VER-34, under `--checks next` only (`case.braced_values`): read a `fvSchemes` foamlib
    could not parse, whose `divSchemes` holds a value with one braced dictionary
    (`div(phi,Yi_h) Gauss multivariateSelection { O2 limitedLinear01 1; ... };`), and whether
    that gave a dictionary. Two reads, which must agree entry for entry:

    - `courant.case.dictscan.scan(braced=True)` follows all of the file, as v2406's tokenizer
      reads it (no `#`, no `$`; each block a dictionary of plain entries), every braced value
      lies directly in `divSchemes` (where a multi-variable convection scheme is read), and it
      finds at least one;
    - foamlib parses the file with each block replaced by a placeholder word, and each block
      alone; at the file's top level, in every dictionary of it and in every block, foamlib's
      keywords are the scan's, in order, as written (a keyword written twice, which foamlib
      holds once, is a disagreement), and each braced value ends in its placeholder.

    Then the file is read from that parse, each braced value rendered as its words and its block
    (`Gauss multivariateSelection { O2 limitedLinear01 1; ... }`, `courant.case.schemes` reads
    it), and noted as read (`as_written`, VER-14). Else nothing is read and the file stays in
    `CaseConfig.unreadable` (VER-5.21). The reading is held as `expanded`, so `_ddt_read_whole`
    answers no on it, as on any file read again."""
    import warnings
    from pathlib import Path

    from foamlib import FoamFile

    from courant.case import dictscan, foamguard

    text = d.as_written()
    if text is None or _BRACED_MARK in text:
        return False
    found = dictscan.scan(text, braced=True)
    if found is None or not found.blocks:
        return False
    braced = [e for e in found.entries if e.braced]
    if any(e.scope != ("divSchemes",) for e in braced):
        return False
    parts, inners, last = [], [], 0
    for k, (a, b) in enumerate(found.blocks):
        parts += [text[last:a], f" {_BRACED_MARK}{k} "]
        inners.append(text[a + 1:b - 1])
        last = b
    parts.append(text[last:])
    name = Path(d.path).name
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")             # foamlib on a merged repeated key
            normal = "".join(parts)
            foamguard.check_text(normal, name)
            outer = FoamFile.loads(normal)
            blocks = []
            for inner in inners:
                foamguard.check_text(inner, name)
                blocks.append(FoamFile.loads(inner))
    except Exception:  # noqa: BLE001 — not read: the file stays unreadable
        return False

    def keys(scope) -> list[str]:
        return [k for k, _ in _entries_of(scope) if k != "FoamFile"]

    if [e.key for e in found.at()].count("FoamFile") > 1:
        return False
    # The header (`FoamFile`), which foamlib lists as no keyword, is not compared.
    scopes = [()] + [(*e.scope, e.key) for e in found.entries
                     if e.dictionary and (*e.scope, e.key)[0] != "FoamFile"]
    for scope in scopes:
        want = [e.key for e in found.at(*scope) if scope or e.key != "FoamFile"]
        got = _get_quiet(outer, *scope) if scope else outer
        if keys(got) != want:
            return False
    for k, (e, block) in enumerate(zip(braced, blocks)):
        if keys(block) != [x.key for x in found.at(*e.scope, e.key)]:
            return False
        held = _get_quiet(outer, *e.scope)
        words = (_tokens(held.get(e.key)) or "").split() if isinstance(held, dict) else []
        if not words or words[-1] != f"{_BRACED_MARK}{k}":
            return False
        rendered = " ".join(f"{key} {_tokens(v)};" for key, v in _entries_of(block))
        held[e.key] = " ".join([*words[:-1], "{", rendered, "}"])
    d.expanded, d._tried = outer, True
    return True


#: The dictionaries every OpenFOAM solver reads before its first step. A case directory without
#: one is not the case as it ran (or has lost the file since), so the setup rules that read it
#: had nothing to read: `CaseConfig.missing` names it, and the verdict says so (VER-7).
REQUIRED = ("system/controlDict", "system/fvSchemes", "system/fvSolution")


def _readable(f, path: str, rel: str, unreadable: dict[str, str], missing: list[str], *,
              required: bool | None = None) -> bool:
    """Whether this file parses at all, recording the reason if not: absent (`missing`, for a
    dictionary in `REQUIRED`) or unreadable, two facts.

    A file that cannot be reached (a directory on the way that cannot be searched), opened, or
    that is not a regular file (a FIFO would block the read forever; `reads.regular_file`) is
    unreadable, as one that does not parse is. Only a path that does not exist is absent. The
    reason for an `OSError` is its type and its message, never the path: the verdict names the
    file by its case-relative name, wherever the case lives.

    Every `_get` below swallows its exception, which is right for a missing key
    and wrong for a file that cannot be parsed: the two are indistinguishable
    afterwards, so an unreadable `controlDict` produced a `CaseConfig` with no
    solver, no timestep and no write control — *silently*, exactly as though the
    case had chosen to omit them.

    That is reachable on real cases. `foamDictionary -set` rewrites a dictionary
    with its `#include` directives expanded, and OpenFOAM's own
    `pisoFoam/RAS/cavity` expands into `fields ( U { mean on; ... } );` — a list
    containing an inline dictionary, which foamlib cannot parse. Any case an
    engineer has edited with OpenFOAM's own tool can arrive in this state, and
    every controlDict-derived checker and KB predicate then reads nothing and
    says nothing about why.
    """
    try:
        _parse(f, path)
    except (FileNotFoundError, NotADirectoryError):
        if (rel in REQUIRED) if required is None else required:
            missing.append(rel)
        return False
    except OSError as exc:
        unreadable[rel] = f"{type(exc).__name__}: {exc.strerror or exc}"
        return False
    except Exception as exc:            # noqa: BLE001
        unreadable[rel] = _parse_failure(exc)
        return False
    return True


def _parse_failure(exc: BaseException) -> str:
    """Why a file foamlib was handed did not parse: its type and the first line of its message,
    160 characters at most (a message can quote the file)."""
    return f"{type(exc).__name__}: {str(exc).splitlines()[0][:160]}"


def _parse(f, path: str) -> None:
    """Parse a `FoamFile` once, noting `path` (the path the reader used, not foamlib's
    resolution of it) when the bytes were read (VER-14).

    foamlib reads lazily, and every `_get` swallows its exception, so this is the one place a
    read can be seen to succeed. A file that cannot be opened (`OSError`) is not noted; a file
    that was read and does not parse is noted, then the error propagates.
    """
    from courant.case import foamguard

    with reading(path):
        foamguard.check_path(path)      # foamlib in linear time (TRD VER-23)
        try:
            list(f.items())
        except KeyError:
            pass                        # parsed; simply has no entries we asked for


def _subdict_items(f, key):
    """Yield (name, value) for a subdict; empty if absent."""
    d = f.scope(*(key if isinstance(key, tuple) else (key,))) if isinstance(f, _Dictionary) \
        else _get(f, key)
    if d is None:
        return []
    try:
        return list(d.items())
    except Exception:  # noqa: BLE001
        return []


def _residual_control(fv) -> dict[str, dict[str, float]]:
    """`residualControl` per loop dictionary, as written: `{"SIMPLE": {key: tol}, ...}`.

    SIMPLE's entries are scalars (`p 1e-2;`) or a dictionary's `tolerance`, which
    `solutionControl::read` reads alike. PIMPLE's scalar entries are OpenFOAM.org's run
    criterion; ESI's per-field PIMPLE dictionaries (`p { tolerance 1e-4; relTol 0; }`) end the
    outer loop inside a time step and are not recorded. Which loop applies is the solver's
    (`solvers.residual_control_loop`), not this function's. Keys keep their quotes, so a
    regular expression stays one, and their order, because OpenFOAM applies the first entry
    that matches a field. A value that is not a number is left out.
    """
    out: dict[str, dict[str, float]] = {}
    for loop in ("SIMPLE", "PIMPLE"):
        entries: dict[str, float] = {}
        for key, value in _subdict_items(fv, (loop, "residualControl")):
            if hasattr(value, "get"):
                tol = _scalar(value.get("tolerance")) if loop == "SIMPLE" else None
            else:
                tol = _scalar(value)
            if tol is not None:
                entries[str(key)] = tol
        if entries:
            out[loop] = entries
    return out


def _fv_solution(fv) -> dict:
    """What `system/fvSolution` (or a region's) sets that the checks read: relaxation,
    the SIMPLE and PIMPLE correctors, `residualControl` and the linear solvers, each key set
    only when the file writes it. One reading, for the top level and for each region
    (T-MULTI-REGION)."""
    data: dict = {}
    relax: dict[str, float] = {}
    scopes: dict[str, str] = {}
    # What `solution::read` relaxes equations from (`CaseConfig.relaxation_equations`):
    # `equations`, or with neither sub-dictionary the flat entries. Read from the same values
    # as the flattened map, so nothing more is read and nothing more is noted.
    equations: dict[str, float | None] = {}
    rf = fv.scope("relaxationFactors")
    if rf is not None:
        # flatten nested fields/equations, or a flat mapping
        try:
            items = list(rf.items())
        except Exception:  # noqa: BLE001
            items = []
        nested = any(k in ("fields", "equations") and hasattr(v, "items") for k, v in items)
        for k, v in items:
            if k in ("fields", "equations"):
                try:
                    for kk, _vv in fv.scope("relaxationFactors", k).items():  # noqa: PERF102
                        s = _scalar(_get(fv, "relaxationFactors", k, kk))
                        if k == "equations":
                            equations[str(kk)] = s
                        if s is not None:
                            relax[kk] = s
                            scopes[kk] = k
                except Exception:  # noqa: BLE001, S110
                    pass
            else:
                s = _scalar(_get(fv, "relaxationFactors", k))
                if not nested:
                    equations[str(k)] = s
                if s is not None:
                    relax[k] = s
                    scopes[k] = ""
    if relax:
        data["relaxation_factors"] = relax
        data["relaxation_scopes"] = scopes
        data["relaxation_equations"] = equations
    for loop in ("SIMPLE", "PIMPLE"):
        nno = _count(_get(fv, loop, "nNonOrthogonalCorrectors"))
        if nno is not None:
            data["n_non_orthogonal_correctors"] = nno
        ncorr = _count(_get(fv, loop, "nCorrectors"))
        if ncorr is not None:
            data["n_correctors"] = ncorr
    nouter = _count(_get(fv, "PIMPLE", "nOuterCorrectors"))
    if nouter is not None:
        data["n_outer_correctors"] = nouter
    control = _residual_control(fv)
    if control:
        data["residual_control"] = control
    solvers = _solver_entries(fv)
    if solvers:
        data["linear_solvers"] = solvers
    return data


def _solver_entries(fv) -> dict[str, LinearSolverSpec]:
    """A solution dictionary's `solvers` block, entry by entry, as the checks read it (`solver`,
    `tolerance`, `relTol`, `log`): the one reader, of `system/fvSolution` (`_fv_solution`) and,
    under `fa.equations` (TRD APL-17 as amended 18 Dec 2026), of the finite-area
    `system/finite-area/faSolution` (`FA_SOLUTION`), a `solution` dictionary of the same form."""
    solvers: dict[str, LinearSolverSpec] = {}
    for field, spec in _subdict_items(fv, "solvers"):
        if not hasattr(spec, "get"):
            continue
        try:
            solvers[field] = LinearSolverSpec(
                field=field, solver=_tokens(_get(fv, "solvers", field, "solver")),
                tolerance=_scalar(_get(fv, "solvers", field, "tolerance")),
                rel_tol=_scalar(_get(fv, "solvers", field, "relTol")),
                log=_solver_log(_get(fv, "solvers", field, "log")))
        except Exception:  # noqa: BLE001, S110
            pass
    return solvers


#: The finite-area solution dictionary v2406 reads (TRD APL-17 as amended 18 Dec 2026): the
#: faMesh constructor builds `faSolution(faMesh::thisDb(), MUST_READ)` (faMesh.C), a `solution`
#: whose IOobject is `(dictName, time().system(), obr)` (solution.C), in the faMesh's registry,
#: whose directory for the default area region is `finite-area` (faMeshRegistry.C, faMesh.C's
#: `prefix_`). No fallback to `system/faSolution` is read there or in faMeshNew.C. The same
#: layout on v2412, v2512 and v2606.
FA_SOLUTION = "system/finite-area/faSolution"
#: The key a faSolution entry takes in `CaseConfig.linear_solvers` when fvSolution already holds
#: an entry of its name: both are kept, the volume one under its own key (`_area_solvers`).
FA_SOLUTION_KEY = "faSolution/{}"


#: The finite-area schemes dictionary v2406 reads, beside `FA_SOLUTION`: `faSchemes` is a
#: `schemesLookup` (faSchemes.H) built in the faMesh's registry, so `system/finite-area/faSchemes`;
#: `fam::ddt(vf)` asks `ddtScheme("ddt(" + vf.name() + ')')` first, then `default` (facDdt.C).
FA_SCHEMES = "system/finite-area/faSchemes"


def area_march_declared_steady(case_dir: str) -> bool:
    """TRD APL-17 as amended 18 Dec 2026 (`fa.equations`, behind `--checks next`): whether the
    case's `system/finite-area/faSchemes` declares the area march steady, by the rule the volume
    run's `system/fvSchemes` is held to (`checkers.declares_steady`, VER-13a), and by the same
    reader: the file opened as `read_case_config` opens a dictionary (`_readable`,
    `_Dictionary`), `ddtSchemes/default` and every other `ddtSchemes` entry steadyState
    (`checkers.steady_entries`: v2406 looks `ddt(Cs)` up before the default), and foamlib's
    reading of `ddtSchemes` the solver's (`_ddt_read_whole`: no `#include`, `$macro`,
    `#inputMode`, slash-scoped keyword, `select` or second `ddtSchemes`). The file is opened as
    OpenFOAM opens it (`reads.plain_or_gz`: `faSchemes`, else `faSchemes.gz`). No file, a file
    that does not parse, or anything not read whole is False: the time step is owed. Noted
    (VER-14)."""
    from foamlib import FoamFile

    from courant.case.reads import plain_or_gz
    from courant.diagnosis.checkers import steady_entries

    path = os.path.join(case_dir, FA_SCHEMES)
    if not (may_read(path) and may_read(path + ".gz")):
        return False
    path = plain_or_gz(path)       # as OpenFOAM opens it: faSchemes, else faSchemes.gz
    f = FoamFile(path)
    if not _readable(f, path, FA_SCHEMES, {}, [], required=False):
        return False
    fs = _Dictionary(f, path, FA_SCHEMES, case_dir, False)
    default = _tokens(_get(fs, "ddtSchemes", "default"))
    if default is None:
        return False
    terms = {str(k): _tokens(v) for k, v in _entries_of(_get_quiet(fs.raw, "ddtSchemes"))
             if k != "default"}
    return _ddt_read_whole(fs, case_dir) and steady_entries(default, terms)


def _area_solvers(data: dict, fa) -> None:
    """Add faSolution's solver entries (`_solver_entries`) to `data["linear_solvers"]`, each
    under the first key no entry already holds: its own name, else `FA_SOLUTION_KEY`'s, else
    that with ` #2`, ` #3`, ... Nothing fvSolution says (nor an area entry added before it) is
    ever written over, whatever its keys are (an fvSolution entry may be named
    `faSolution/Cs` too)."""
    entries = _solver_entries(fa)
    if not entries:
        return
    held = data.setdefault("linear_solvers", {})
    for key, spec in entries.items():
        name, n = key, 1
        while name in held:
            name = FA_SOLUTION_KEY.format(key) + (f" #{n}" if n > 1 else "")
            n += 1
        held[name] = spec


#: How `CaseConfig.unreadable` names the start-time directory when it cannot be listed or
#: searched (T-ZERO-UNLISTABLE): a directory, so with its slash, beside the files it names.
ZERO_DIR = "0/"

#: The turbulence dictionaries, in the order the case reader opens them (the first that opens is
#: read): OpenFOAM.org's `momentumTransport`, then ESI's `turbulenceProperties`.
TURBULENCE_FILES = ("constant/momentumTransport", "constant/turbulenceProperties")


def turbulence_entries(tf) -> dict:
    """What one turbulence dictionary (`TURBULENCE_FILES`, or a region's or a phase's copy) says,
    as `CaseConfig` holds it: `turbulence_type` (`simulationType`), `turbulence_model` and
    `turbulence_switch`, each only when written. The one reading of the file's entries, for the
    case reader and the case fingerprint (`courant.case.fingerprint`, TRD APL-2). `tf` is an
    opened dictionary (`_Dictionary` or a parsed `FoamFile`)."""
    data: dict = {}
    sim = _get(tf, "simulationType")
    if sim is not None:
        data["turbulence_type"] = str(sim)
    # `RASModel` / `LESModel`, which is what OpenFOAM actually calls
    # them. The key here was `model`, so `turbulence_model` has been
    # `None` on every RAS case in the corpus — `pisoFoam/RAS/cavity` and
    # `simpleFoam/pitzDaily` included — while `RASModel kEpsilon;` sat in
    # the dictionary being read. Found independently by two solver
    # families at once, and the asymmetry is telling: the fault injector
    # already writes `RAS/RASModel` correctly, so the writer and the
    # reader disagreed about the same key.
    model = (_get(tf, "RAS", "RASModel") or _get(tf, "LES", "LESModel")
             or _get(tf, "RAS", "model") or _get(tf, "LES", "model")
             or _get(tf, "model"))
    if model is not None:
        data["turbulence_model"] = str(model)
    # The model's own switch (`getOrDefault<Switch>("turbulence", true)`, RASModel.C and
    # LESModel.C): off, the model solves nothing (TRD VER-17a).
    block = {"RAS": "RAS", "LES": "LES"}.get(str(sim).strip().upper()) if sim else None
    switch = _switch(_get(tf, block, "turbulence")) if block else None
    if switch is not None:
        data["turbulence_switch"] = switch
    return data


@wordre.bounded                                     # the case's keyword patterns (SPEC-2)
def read_case_config(case_dir: str, *, buoyancy: bool = True, directives: bool = False,
                     steady_ddt: bool = False, zero_unlisted: bool = False,
                     regions: bool = False, regions_whole: bool = False,
                     solver: str | None = None, merge_values: bool = False,
                     compressed: bool = False, patches: bool = False,
                     pair: Pair | None = None, braced: bool = False,
                     area: bool = False) -> CaseConfig:
    """The case's settings as the checks need them. A value its dictionary writes through a
    directive the reader did not follow is reported in `unread_values` (TRD VER-3b); with
    `directives` (`--checks next`) the dictionary is read as the solver reads it, its includes
    inside the case followed and its macros expanded, and only what still cannot be read is.
    `steady_ddt` (`--checks next`, `cfl.steady`, TRD VER-13a): `ddtSchemes`' other entries are
    read beside its `default` (`CaseConfig.ddt_terms`), and whether foamlib read it as the
    solver does (`CaseConfig.ddt_read_whole`); without it neither is read, so the default reads
    of `fvSchemes` what v0.5.0 read. `zero_unlisted` (`--checks next`, `case.zero_unlisted`, TRD
    VER-3): a `0/` that cannot be listed or searched is recorded in `unreadable` as `0/` and the
    rest of the configuration is kept; without it, a `0/` that cannot be listed raises, as in
    v0.6.0, and the caller has no configuration.

    `regions` (`--checks next`, `case.regions`, T-MULTI-REGION, TRD VER-3d): a multi-region case
    (`multi_region`, the one predicate: the solver that ran, `solver` from the log or else
    `controlDict`'s `application`, reads regions, and `constant/regionProperties` exists) is read
    as that solver reads it. `CaseConfig.regions` is the file's regions (`read_region_properties`,
    the one reader). The top level's `fvSchemes`, turbulence, transport and thermophysical
    dictionaries and `0/` are not read (the solver builds no default region, so a copy there is
    not what ran); of its `fvSolution` only what the solver reads there for the whole run that a
    check reads, `PIMPLE/nOuterCorrectors` (readPIMPLEControls.H, v2406). Each region's
    `system/<region>/fvSchemes` (divergence schemes) and `fvSolution` (`_fv_solution`) and the
    boundary conditions of `0/<region>/` are read, keyed `<name>@<region>` by the region's place
    (`config.region_pseudonym`). A region's `fvSchemes`, `fvSolution` or `0/<region>/` the case
    does not hold is `missing`; a `0/<region>/` that cannot be listed or searched is
    `unreadable` under `zero_unlisted`. A `regionProperties` that cannot be read whole, or names
    no region, is `unreadable`, and the case is read as one region. Without `regions` the case is
    read as v0.6.0 read it, `regionProperties` unopened.

    `regions_whole` (`--checks next`, `case.regions.whole`, T-MULTI-REGION-2, TRD VER-3e), with
    `regions`: the rest of each region as its solver reads it (`_read_region`): its
    `constant/<region>/thermophysicalProperties` (`CaseConfig.region_thermo`,
    `region_equation_of_state`), its correctors (`region_correctors`), the fields its solver
    must read (`region_fields`; one absent is `missing`), and a `0/<region>/` that cannot be
    listed or searched as `unreadable` without `zero_unlisted`. No region's `residualControl` is
    read: no ESI CHT solver reads one.

    `merge_values` (`--checks next`, `case.merge_with_value`, deck-oracle DO-2): a solver entry's
    `$name` merge written with a value (`{ $p tolerance 0.02; }`, which foamlib reads as one
    keyword) is noted as not read (`_Dictionary._inherited`).

    `compressed` (`--checks next`, `case.zero_compressed`, TRD VER-3f): a `0/` field file is read
    as OpenFOAM opens it (`reads.plain_or_gz`): `0/T`, else `0/T.gz`, named `T` either way, so a
    run written with `writeCompression on`, whose `setFields` left `0/T.gz` alone, keeps its
    boundary types under `T` and its held temperatures and `0/p` pressure. Without it a `.gz` is
    keyed by its file name (`T.gz`) and `0/T` and `0/p` are read plain only, as v0.7.0 read
    them (the field-oracle sweep, research/notes/field-oracle/FINDINGS.md, FO-1).

    `patches` (`--checks next`, `case.boundary_patches`, TRD VER-3g): `CaseConfig.boundary` is
    keyed by the mesh's patches, each given the type v2406 gives it (`_by_patch`): a pattern
    (`".*"`), a patch group (`wall`) and `#includeEtc "caseDicts/setConstraintTypes"` resolved,
    an `empty` patch the file does not name typed `empty`, and a key naming no patch dropped.
    Without it the keys of `boundaryField` are taken for patch names, as v0.7.0 took them (the
    field-oracle sweep, FO-2).

    `pair` (TRD APL-8): the (fork, version) pair the caller read the run as, or None; the solver
    lookups here take it (`multi_region`) and the configuration keeps it (`CaseConfig.pair`).

    `braced` (`--checks next`, `case.braced_values`, TRD VER-34): a `system/fvSchemes` (or a
    region's) foamlib cannot parse, whose `divSchemes` holds a value with one braced dictionary
    (`multivariateSelection { ... }`), is read whole when two reads agree entry for entry
    (`_braced_read`); else, and without it, it is `unreadable` as before.

    `area` (`--checks next`, `fa.equations`, TRD APL-17 as amended 18 Dec 2026): for a run whose
    solver solves only on the finite-area mesh (`solvers.solves_on_area_only`), the solver the
    verdict names (`solvers.run_solver`, the one rule: `solver`, the caller's reading of the
    log's Exec line, else `controlDict`'s `application`, so a `-noBanner` log is read as the
    verdict reads it), `system/finite-area/faSolution`'s
    solver entries are read with fvSolution's (`_solver_entries`) into `linear_solvers`
    (`_area_solvers`); the file is required, as the solver requires it. Without it, or for any
    other solver, the file is not opened."""
    from foamlib import FoamFile

    data: dict = {}
    unreadable: dict[str, str] = {}
    missing: list[str] = []
    opened: list[_Dictionary] = []
    ddt_read_whole = False                       # TRD VER-13a, `_ddt_read_whole`
    region_names: list[str] = []
    region_kinds: dict[str, str] = {}
    multi = False

    def open_file(rel, *, required: bool | None = None):
        p = os.path.join(case_dir, rel)
        if not may_read(p):             # MCP-3: asked before it is looked for
            return None
        f = FoamFile(p)                 # lazy: `_readable` reads it, and notes it (VER-14)
        failed: dict[str, str] = {}
        parsed = _readable(f, p, rel, failed, missing, required=required)
        d = _Dictionary(f if parsed else None, p, rel, case_dir, directives, merge_values)
        if not parsed and not (directives and d.expand()) and \
                not (braced and _schemes_file(rel) and _braced_read(d)):  # VER-34
            unreadable.update(failed)                          # `${name}` stops foamlib
            return None
        opened.append(d)
        return d

    # --- controlDict ---
    cd = open_file("system/controlDict")
    if cd is not None:
        data["solver"] = _get(cd, "application")
        data["delta_t"] = _scalar(_get(cd, "deltaT"))
        data["end_time"] = _scalar(_get(cd, "endTime"))
        adj = _get(cd, "adjustTimeStep")
        data["adjust_timestep"] = bool(adj) if adj is not None else None
        data["max_co"] = _scalar(_get(cd, "maxCo"))
        wc = _get(cd, "writeControl")
        data["write_control"] = str(wc) if wc is not None else None
        data["write_interval"] = _scalar(_get(cd, "writeInterval"))

    # --- the regions (T-MULTI-REGION, `regions`, under --checks next): only for a solver that
    # reads them (`multi_region`), and only when the file names one; a file that cannot be read
    # whole, or names none, is said, and the case is read as one region, nothing skipped ---
    if regions and multi_region(case_dir, solver or data.get("solver"), pair=pair):
        rel = REGION_PROPERTIES.replace(os.sep, "/")
        try:
            kinds = read_region_properties(case_dir)
            region_names = [r for listed in (kinds or {}).values() for r in listed]
            region_kinds = {r: kind for kind, listed in (kinds or {}).items() for r in listed}
            if not region_names:
                unreadable[rel] = "ValueError: it names no region"
        except OSError as exc:
            unreadable[rel] = reason(exc)
        except ValueError as exc:
            unreadable[rel] = f"ValueError: {exc}"
        multi = bool(region_names)
        if multi:
            data["regions"] = region_names

    # --- fvSchemes --- (a multi-region case's are its regions', `_read_region`)
    fs = open_file("system/fvSchemes") if not multi else None
    if fs is not None:
        ddt = _get(fs, "ddtSchemes", "default")
        data["ddt_scheme"] = _tokens(ddt)
        # VER-13a, under `--checks next` only (`steady_ddt`): the other entries, which a field's
        # lookup takes before `default` (`schemesLookup::lookupDetail::lookup`, src/OpenFOAM/
        # matrices/schemes/schemesLookupDetail.C), from the file as foamlib parsed it. Read
        # quietly, beside the default only: they can only keep a Courant number judged
        # (`checkers.steady_courant`), so nothing about them is noted and nothing else reads
        # them. A directive among them is kept as an entry, so it is not taken for steadyState.
        if steady_ddt and data["ddt_scheme"] is not None:
            data["ddt_terms"] = {str(k): _tokens(v) for k, v in
                                 _entries_of(_get_quiet(fs.raw, "ddtSchemes"))
                                 if k != "default"}
            # Whether that is every entry as the solver reads the file
            # (`CaseConfig.ddt_read_whole`), asked before anything else of it is read or noted.
            ddt_read_whole = _ddt_read_whole(fs, case_dir)
        div = {k: _tokens(v) for k, v in _subdict_items(fs, "divSchemes")}
        if div:
            data["div_schemes"] = {k: v for k, v in div.items() if v}

    # --- fvSolution ---
    fv = open_file("system/fvSolution")
    if fv is not None and not multi:
        data.update(_fv_solution(fv))
    elif fv is not None:
        # A multi-region solver reads the top level's fvSolution for what is the whole run's
        # (v2406, read in the pinned image): chtMultiRegionFoam's and
        # chtMultiRegionTwoPhaseEulerFoam's outer loop (readPIMPLEControls.H: `fvSolution
        # solutionDict(runTime)`, `PIMPLE/nOuterCorrectors`, default 1), the coupled energy field
        # and the energy-coupling loops (createCoupledRegions.H, loopControl). Of these the checks
        # read the outer correctors (VER-13: the Courant limit), so that alone is read here.
        nouter = _count(_get(fv, "PIMPLE", "nOuterCorrectors"))
        if nouter is not None:
            data["n_outer_correctors"] = nouter

    # --- faSolution (`area`, `fa.equations`, under --checks next): a finite-area-only solver's
    # own solution dictionary, read as fvSolution is ---
    if area and not multi:
        from courant.case.solvers import run_solver, solves_on_area_only

        named = run_solver(None, solver, data.get("solver"))
        if named and solves_on_area_only(named, pair=pair) is True:
            try:
                fa = open_file(FA_SOLUTION, required=True)
                if fa is not None:
                    _area_solvers(data, fa)
            except Exception as exc:  # noqa: BLE001 - said: the switch only adds (GATE-26)
                unreadable[FA_SOLUTION] = _parse_failure(exc)

    # --- each region's own (T-MULTI-REGION, `regions`, under --checks next) ---
    ran = solver or data.get("solver")
    for region in region_names:
        _read_region(data, region, region_pseudonym(region_names, region), open_file,
                     case_dir, unreadable=unreadable, missing=missing,
                     zero_unlisted=zero_unlisted,
                     whole=(region_kinds.get(region), ran) if regions_whole else None,
                     compressed=compressed, patches=patches, pair=pair)

    # --- turbulence --- (none at the top level of a multi-region case)
    for rel in (() if multi else TURBULENCE_FILES):
        tf = open_file(rel)
        if tf is not None:
            data.update(turbulence_entries(tf))
            break

    # --- transport --- (none at the top level of a multi-region case)
    tp = open_file("constant/transportProperties") if not multi else None
    if tp is not None:
        transport = {}
        for name in ("nu", "rho", "Pr", "Prt", "beta", "TRef"):
            val = _scalar(_get(tp, name))
            if val is not None:
                transport[name] = val
        if transport:
            data["transport"] = transport
        # Each phase's own `nu` (interFoam, `phases (water air);`): the solver reads it from the
        # phase's subdictionary, which the loop above does not look in (TRD PRE-6). Only a
        # Newtonian phase's (`transportModel Newtonian`, or none written): another model reads
        # its own coefficients, and a `nu` beside them is not its viscosity.
        phases = _get(tp, "phases")
        listed = [_phase_name(p) for p in phases] if isinstance(phases, (list, tuple)) else []
        if listed:                      # local; a finding names a phase by its place in it
            data["phases"] = listed
        per_phase: dict[str, float] = {}
        # A phase written with its dictionary in the list (`phases (water { ... });`) is read
        # from there by its solver, never from a block of its name beside the list: its `nu` is
        # not read here (deck-oracle DO-1b), so a stray `water { nu 1; }` is not taken for it.
        plain = [_phase_name(p) for p in phases if _phase_name(p) == str(p)] if listed else []
        for phase in plain:
            model = _get(tp, phase, "transportModel")
            if model is not None and str(model) != "Newtonian":
                continue
            val = _scalar(_get(tp, phase, "nu"))
            if val is not None:
                per_phase[phase] = val
        if per_phase:
            data["phase_nu"] = per_phase

    # --- boundary conditions (0/ field files) ---
    boundary: dict[str, dict[str, str]] = {}
    written: dict[str, list] | None = {} if patches else None   # each field's boundaryField
    zero = os.path.join(case_dir, "0")
    # A multi-region case's `0/` holds its regions' directories (`_read_region`); fields left at
    # its top level are not what the solver read.
    if not multi and os.path.isdir(zero) and may_read(zero):    # MCP-3: listed, so confined
        try:
            names = os.listdir(zero)
        except OSError as exc:
            # 0.6.0 (the default, GATE-13): the exception ends the reading, and the whole
            # configuration is lost. `zero_unlisted` (`case.zero_unlisted`, --checks next):
            # `0/` is a directory the reader could not read, said as one, and the rest stands.
            if not zero_unlisted:
                raise
            unreadable[ZERO_DIR] = reason(exc)
            names = []
        for fname, field in _zero_files(names, compressed):
            fpath = os.path.join(zero, fname)
            if not os.path.isfile(fpath):
                why = unknown(fpath)
                if why is not None:
                    # Listed, not searchable (mode 644): no file in it can be opened.
                    if zero_unlisted:
                        unreadable.setdefault(ZERO_DIR, reason(why))
                elif _says_unread():                     # there, and not a file (VER-27)
                    _not_a_file(fpath, field, boundary, written, unreadable=unreadable,
                                rel=f"0/{fname}", compressed=compressed)
                continue
            _boundary_types(fpath, field, boundary, written, unreadable=unreadable,
                            rel=f"0/{fname}")
    if written:
        boundary = _by_patch(case_dir, None, boundary, written)
    if boundary:
        data["boundary"] = boundary

    # --- thermophysicalProperties: the compressible and buoyant families ---
    #
    # `transport` was read only from `constant/transportProperties`, which
    # compressible and buoyant cases **do not have**. Their viscosity is `mu`,
    # not `nu`, and it lives at `mixture/transport/mu` in a differently shaped
    # file, with `Cp` under `mixture/thermodynamics`. Measured on real v2406
    # tutorials: `CaseConfig.from_foam(...).transport == {}` for both
    # `rhoPimpleFoam/RAS/cavity` and `buoyantPimpleFoam/hotRoom`.
    #
    # The consequence is a permanent blind spot rather than a false positive:
    # `nu_out_of_range` and the `physics.nu` finding cannot fire on any solver
    # in either family, so a units error in `mu` — the single most common
    # real mistake there is, and the exact fault `PHYS.TRANSPORT_UNITS` names —
    # was undetectable. Reported independently by both families.
    #
    # Reading `mu` did not close it on its own: the check still read `nu` only,
    # and the hard-proofing audit (21 Oct 2026) found a hotRoom with `mu`
    # 1.8e-10 accepted at grade A. `physics.nu` reads `mu` through the
    # density of the case's equation of state since TRD PRE-6, behind
    # `--checks next` until 0.6.0 (`courant.case.viscosity`); `rho` is read for
    # `rhoConst` for that.
    thermo = open_file("constant/thermophysicalProperties") if not multi else None
    if thermo is not None:
        properties: dict[str, float] = dict(data.get("transport") or {})
        values, eos = _thermo_values(thermo)
        for key, value in values.items():
            properties.setdefault(key, value)
        if properties:
            data["transport"] = properties
        if eos is not None:
            data["equation_of_state"] = eos
        p_ref = _scalar(_get(thermo, "pRef"))
        if p_ref is not None:
            data["pressure"] = p_ref

    # --- buoyancy (TRD VER-17): g, the fixed temperatures and the pressure the solver read ---
    # Without `buoyancy` (the gate under the default --checks, GATE-13) `constant/g` is not
    # read, so neither is the mesh: no gravity, no wall faces.
    gf = open_file("constant/g") if buoyancy else None
    if gf is not None:
        g = _vector(_get(gf, "value"))
        if g is not None:
            data["gravity"] = g
    # `0/` files as the boundary loop above reads them: one that cannot be read is absent.
    tf = _field_file(case_dir, "0/T", compressed) if not multi else None
    if tf is not None:
        data.update(_held_walls(case_dir, _fixed_values(tf), data.get("gravity"),
                                pair=pair))
    p = _uniform_field(case_dir, "0/p", compressed) if not multi else None
    if p is not None:
        data["pressure"] = p                         # the field the solver read wins over pRef

    # --- mesh motion (TRD VER-5a): whether constant/dynamicMeshDict moves the mesh. Read in both
    # modes for a line of reporting, never a verdict; a file that cannot be read is said so in
    # that line, not taken as a case dictionary that failed (`unreadable`).
    from courant.case.motion import read_mesh_motion

    motion = read_mesh_motion(case_dir)
    if motion is not None:
        data["mesh_motion"] = motion.by

    unread = {d.rel: why for d in opened if (why := d.report()) is not None}
    if unread:                                       # TRD VER-3b: what a directive hid
        data["unread_values"] = unread
        data["unread_keys"] = {d.rel: d.keys_report(data.get("phases") or ())
                               for d in opened if d.rel in unread}
    if unreadable:
        data["unreadable"] = unreadable
    if missing:
        data["missing"] = missing
    config = CaseConfig.from_dict({k: v for k, v in data.items() if v is not None})
    # Set here and nowhere else: `from_dict` never takes either from a dictionary (TRD VER-13a,
    # APL-8).
    if pair is not None:
        config = config.model_copy(update={"pair": pair})
    if ddt_read_whole:
        config = config.model_copy(update={"ddt_read_whole": True})
    return config


#: The endings of a backup by name: OpenFOAM's own (`fileName::isBackup`, which its directory
#: listing skips) and `.orig`, a copy kept by hand (as `courant spec init` lists `0/`).
_BACKUP_ENDINGS = ("~", ".bak", ".BAK", ".old", ".save", ".orig")


def never_a_field(name: str) -> bool:
    """Whether a `0/` file named `name` is one no solver opens as a field: a dot file
    (`.DS_Store`, an editor's swap file) or a backup by name (`U~`, `p.orig`, `T.bak`), gzipped
    or not. A solver opens each field by its own name, so what such a file holds decides nothing
    it read; VER-5.21 does not rule on one (T-IN-REFUSE's review). The listing still reads it."""
    name = name.removesuffix(".gz")
    return name.startswith(".") or name.endswith(_BACKUP_ENDINGS)


def _zero_files(names, compressed: bool) -> list[tuple[str, str]]:
    """(file name, field name) of each listed `0/` file, in the listing's order. With
    `compressed` (`case.zero_compressed`, VER-3f) a field is named as OpenFOAM names it: `T.gz`
    is the field `T`, read only when there is no plain `T` beside it, which OpenFOAM opens
    first (`reads.plain_or_gz`). Without it each file is its own field, `T.gz` included (v0.7.0)."""
    if not compressed:
        return [(n, n) for n in names]
    listed = set(names)
    return [(n, n.removesuffix(".gz")) for n in names
            if not (n.endswith(".gz") and n.removesuffix(".gz") in listed)]


def _says_unread() -> bool:
    """Whether the reader says what 1.0.0 says of a `0/` field that is there and was not read,
    beyond what 0.8.0 said (TRD VER-27, T-REL-REVIEW reader-1): a `.gz` that does not inflate, and
    an entry in a field's place that is not a regular file (`_not_a_file`). Under 1.0.0's reading:
    the guard (`case.foam_guard`, `foamguard.asked`) with the linear foamlib (`case.foam_linear`,
    `foamlinear.active`), the two switches every caller sets from its one mode
    (`foamguard.guarded(on, linear=...)`) that 1.0.0 runs together and `--checks 0.8.0` does not
    (0.8.0 ran the guard alone). So `--checks 0.8.0` passes them over, as 0.8.0 did."""
    from courant.case import foamguard, foamlinear

    return foamguard.asked() and foamlinear.active()


def _not_a_file(fpath: str, fname: str, boundary: dict[str, dict[str, str]],
                written: dict[str, list] | None = None, *, unreadable: dict[str, str],
                rel: str, compressed: bool) -> None:
    """A listed `0/` entry that is not a regular file and whose kind can be told (`reads.kind`),
    under 1.0.0's reading (`_says_unread`; T-REL-REVIEW reader-1, TRD VER-27). A directory is no
    field file (`0/include/`, which a field `#include`s; `0/uniform/`) and is passed over. One with a
    regular `.gz` beside it (with `compressed`) is that field, read from the `.gz` (named
    `rel + ".gz"`), as OpenFOAM's regular-file test opens it whatever stands at `rel`. Anything else is said in `unreadable[rel]`, by why it cannot be opened (a link
    loop, a dangling link, a FIFO, a socket, a device): OpenFOAM could not open it either, so the
    field the run started from is not the one on disk."""
    if not may_read(fpath):                             # MCP-3: asked before it is looked at
        return
    gz = f"{fpath}.gz"
    if compressed and not fpath.endswith(".gz") and may_read(gz) and os.path.isfile(gz):
        # OpenFOAM's isFile is a regular-file test: whatever stands at `fpath` (a dangling link,
        # a FIFO, a directory), it opens the `.gz` (T-REL-REVIEW reader-1's check).
        _boundary_types(gz, fname, boundary, written, unreadable=unreadable, rel=f"{rel}.gz")
        return
    if os.path.isdir(fpath):
        return
    try:
        regular_file(fpath)
    except OSError as exc:
        unreadable.setdefault(rel, reason(exc))
    except ValueError:                  # a path the system cannot take (an embedded NUL)
        return


def _boundary_types(fpath: str, fname: str, boundary: dict[str, dict[str, str]],
                    written: dict[str, list] | None = None, *,
                    unreadable: dict[str, str] | None = None, rel: str = "") -> None:
    """Each patch's boundary condition type in one field file into `boundary` (patch -> field ->
    type): the one reading of a `0/` field file's types, for the top level and for a region. A
    file that cannot be read or parsed adds nothing (noted once read, VER-14). With `written`
    (`case.boundary_patches`), the file's `boundaryField` entries as written, in order, go into
    `written[fname]` for `_by_patch`. Under `case.foam_guard` (`foamguard.asked`, TRD VER-23,
    the guard's review M6) a file foamlib cannot parse (its `FoamFileDecodeError`, or bytes that
    are not text), one nested past Python's recursion limit (`RecursionError`) and one that
    exists and cannot be opened (an `OSError` but `FileNotFoundError`: a file that vanished is
    absent) are also said: `unreadable[rel]`, as a dictionary that does not parse is
    (`case.unreadable_dict`; VER-5.21 under `case.unread_dict`), so a `0/T` cut mid-write, or
    left unreadable, is not passed over in silence (T-FOAMGUARD-2's review; T-IN-REFUSE). Nothing
    else is said here: an error in Courant's own reading after the parse is not the file's.
    Without the guard it adds nothing, as in 0.7.0. Under 1.0.0's reading (`_says_unread`) a
    `.gz` that does not inflate (cut mid-write, `EOFError`; corrupt, `zlib.error`) is said as a
    file that does not parse (T-REL-REVIEW reader-1); `--checks 0.8.0` passes it over, as 0.8.0
    did."""
    from foamlib import FoamFile, FoamFileDecodeError

    from courant.case import foamguard

    try:
        ff = FoamFile(fpath)
        _parse(ff, fpath)               # VER-14: noted once read, parsed or not
    except (FoamFileDecodeError, UnicodeDecodeError, RecursionError) as exc:
        if unreadable is not None and foamguard.asked():    # it does not parse
            unreadable.setdefault(rel, _parse_failure(exc))
        return
    except (EOFError, zlib.error) as exc:   # a `.gz` cut or corrupt mid-write (T-REL-REVIEW)
        if unreadable is not None and _says_unread():
            unreadable.setdefault(rel, _parse_failure(exc))
        return
    except FileNotFoundError:           # gone since it was listed: absent, nothing to say
        return
    except OSError as exc:
        if unreadable is not None and foamguard.asked():    # there, and not opened
            unreadable.setdefault(rel, reason(exc))
        return
    except Exception:  # noqa: BLE001 - not read, as 0.7.0
        return
    try:
        for patch, spec in _subdict_items(ff, "boundaryField"):
            t = _tokens(spec.get("type")) if hasattr(spec, "get") else None
            if t:
                boundary.setdefault(patch, {})[fname] = t
        field = _get_quiet(ff, "boundaryField") if written is not None else None
        if field is not None:                           # no boundaryField: not a field (`_by_patch`)
            written[fname] = None if _written_twice(fpath) else _entries_of(field)
    except Exception:  # noqa: BLE001 - Courant's own reading after the parse: nothing said
        return


def region_fields(solver: str | None, kind: str | None, *,
                  pair: Pair | None) -> tuple[str, ...]:
    """The fields a region of `kind` must hold at its start for `solver` (the solver tables'
    `solvers.region_fields`, asked with the run's (fork, version) pair, APL-8), or () when they
    say nothing, or have no table for the pair (nothing is then required, as for a solver they do
    not list)."""
    from courant.case import solvers

    return solvers.region_fields(solver, kind, pair=pair) or ()


#: What a thermophysicalProperties sets that the checks read: `mixture/<group>/<key>`.
_THERMO_KEYS = (("transport", ("mu", "Pr")), ("thermodynamics", ("Cp", "Hf")),
                ("specie", ("molWeight",)), ("equationOfState", ("rho",)))


def _thermo_values(thermo) -> tuple[dict[str, float], str | None]:
    """A thermophysicalProperties' values the checks read (`_THERMO_KEYS`) and its
    `thermoType/equationOfState`: the one reading, for the case's own file and each region's
    (T-MULTI-REGION-2, the review, B1)."""
    eos = _get(thermo, "thermoType", "equationOfState")
    return _mixture_values(thermo, _THERMO_KEYS), (str(eos) if eos is not None else None)


def _mixture_values(thermo, groups) -> dict[str, float]:
    """`mixture/<group>/<key>` for each (group, keys) of `groups`, each a finite scalar
    (`_scalar`) or left out: the one reading of a thermophysicalProperties' values, for
    `_THERMO_KEYS` (`_thermo_values`) and `_THERMO_LAW_KEYS` (`thermo_reading`) alike."""
    values: dict[str, float] = {}
    for group, keys in groups:
        for key in keys:
            value = _scalar(_get(thermo, "mixture", group, key))
            if value is not None:
                values[key] = value
    return values


#: What TRD VER-42's Reynolds bound (`courant.case.reynolds.thermo_law`) reads of the same file
#: beside `_THERMO_KEYS`, as `mixture/<group>/<key>`: sutherland's `As` and `Ts`
#: (sutherlandTransportI.H) and incompressiblePerfectGas's own `pRef` (incompressiblePerfectGas.C).
_THERMO_LAW_KEYS = (("transport", ("As", "Ts")), ("equationOfState", ("pRef",)))
#: The `thermoType` words it reads (basicThermoTemplates.C prints them as the file writes them).
THERMO_WORDS = ("type", "mixture", "transport", "thermo", "equationOfState", "specie", "energy")


def thermo_reading(text: str) -> tuple[dict[str, float], str | None, dict[str, float],
                                       dict[str, str]]:
    """A `thermophysicalProperties` text read as the case reader reads the file (T-LAMINAR-SCOPE,
    the review): foamlib's parse, each value through `_Dictionary.need` and `_scalar`. Returns
    (`_thermo_values`'s values, its equation of state, `_THERMO_LAW_KEYS`' values, the
    `thermoType` words). The first two are what `CaseConfig.transport` and `equation_of_state`
    take from the file, so `physics.nu` and VER-42's bound read one fluid through one reader.
    Raises when foamlib cannot parse the text (the caller gives no number)."""
    from foamlib import FoamFile

    from courant.case import foamguard

    foamguard.check_text(text, "thermophysicalProperties")
    thermo = _Dictionary(FoamFile.loads(text), "", "constant/thermophysicalProperties", "",
                         False)
    values, eos = _thermo_values(thermo)
    law = _mixture_values(thermo, _THERMO_LAW_KEYS)
    words = {k: w for k in THERMO_WORDS if isinstance(w := _get(thermo, "thermoType", k), str)}
    return values, eos, law, words


def _uniform_field(case_dir: str, rel: str, compressed: bool = False) -> float | None:
    """A start field's uniform internal value (`0/p`, `0/<region>/p`), or None. With `compressed`
    (`case.zero_compressed`, VER-3f) from the file OpenFOAM opens (`_field_file`)."""
    pf = _field_file(case_dir, rel, compressed)
    return _uniform(_get(pf, "internalField")) if pf is not None else None


def _region_correctors(fv, kind: str | None, solver: str | None, *,
                       pair: Pair | None) -> dict[str, int]:
    """A region's correctors as its solver reads them (T-MULTI-REGION-2, the review, M4): from
    the solver's loop dictionary alone (`solvers.region_loop`, asked with the run's pair, APL-8),
    an unwritten one at its default (`nNonOrthogonalCorrectors` 0; a PIMPLE fluid's
    `nCorrectors` 1). {} for a solver the tables list no loop for."""
    from courant.case import solvers

    loop = solvers.region_loop(solver, pair=pair)
    if loop is None or kind not in ("fluid", "solid"):
        return {}
    names = {"n_non_orthogonal_correctors": ("nNonOrthogonalCorrectors", 0)}
    if loop == "PIMPLE" and kind == "fluid":
        names["n_correctors"] = ("nCorrectors", 1)
    out = {}
    for key, (name, default) in names.items():
        v = _get(fv, loop, name)
        if _scalar(v) is None:
            out[key] = default                  # unwritten: the solver's default
        elif (n := _count(v)) is None:
            return {}                           # written, and not a finite count: not read
        else:
            out[key] = n
    return out


def _read_region_thermo(data: dict, region: str, tag: str, open_file, case_dir: str,
                        required: bool, compressed: bool = False) -> None:
    """A region's `constant/<region>/thermophysicalProperties`, as the viscosity check reads it
    (`courant.case.viscosity`), into `region_thermo[tag]` and `region_equation_of_state[tag]`
    (`_thermo_values`, the case's own reading), with the region's pressure `p`, its
    `0/<region>/p` uniform internal field: an ESI CHT solver's thermo reads that field, and no
    reference pressure from this file (`createFluidFields.H`). `required`: the region's solver
    reads the file (`missing` when absent); a region in OpenFOAM.org's layout
    (`constant/<region>/physicalProperties`) is not required to hold this one."""
    # OpenFOAM.org's layout: the region's thermo is its `physicalProperties`, so a
    # thermophysicalProperties beside it is not what the solver read and is not opened (the
    # re-review of T-MULTI-REGION-2). Not read for a viscosity either: the region is said in
    # 0.7.0's words. (An ESI solver beside a stray physicalProperties and no
    # thermophysicalProperties could not have started; that `missing` is not said: open.)
    if path_kind(os.path.join(case_dir, "constant", region, "physicalProperties"),
                 stat.S_ISREG):
        return
    thermo = open_file(f"constant/{region}/thermophysicalProperties", required=required)
    if thermo is None:
        return
    values, eos = _thermo_values(thermo)
    p = _uniform_field(case_dir, f"0/{region}/p", compressed)
    if p is not None:
        values["p"] = p
    if values:
        data.setdefault("region_thermo", {})[tag] = values
    if eos is not None:
        data.setdefault("region_equation_of_state", {})[tag] = eos


def _written_twice(fpath: str) -> bool:
    """Whether a key of the file's `boundaryField` is written more than once, or the file cannot
    be scanned for it. foamlib keeps the last writing at its own place, where v2406 merges it into
    the first, which keeps its place (`#inputMode merge`; `wordre.csearch`), so the order its
    entries give is not the solver's: such a field is not resolved (`_resolved`)."""
    from pathlib import Path

    from courant.spec import deck

    try:
        with reading(fpath):
            if fpath.endswith(".gz"):
                raw = deck._gunzip(Path(fpath))         # bounded, the one decompression
            else:
                with open(fpath, encoding="utf-8", errors="replace") as fh:
                    raw = fh.read()
        bf = deck.block(deck.strip_comments(raw), "boundaryField")
        keys = [k for k, _, _ in deck._quoted_blocks(bf)] if bf is not None else []
    except Exception:  # noqa: BLE001 — not scanned: not resolved
        return True
    return len(keys) != len(set(keys))


#: The entries `#includeEtc "caseDicts/setConstraintTypes"` writes, in its order (v2406's
#: etc/caseDicts/setConstraintTypes, read in the pinned image): each a literal key naming a
#: constraint type, which is the group every patch of that type is in (polyPatch.C `addGroup`),
#: holding that type.
SET_CONSTRAINT_TYPES = ("cyclic", "cyclicAMI", "cyclicACMI", "cyclicSlip", "empty",
                        "nonuniformTransformCyclic", "processor", "processorCyclic",
                        "symmetryPlane", "symmetry", "wedge", "overset")
#: The types whose patches v2406 puts in a group of the type's name (`type_groups`).
_TYPE_GROUPS = frozenset({"wall", *SET_CONSTRAINT_TYPES})


def _mesh_patches(case_dir: str, region: str | None) -> list[tuple[str, str, frozenset]] | None:
    """(name, type, groups) of each patch of `constant[/<region>]/polyMesh/boundary`, in order:
    its groups are its `inGroups` (`reynolds._patch_groups`, the one reading of them) and the
    group v2406 adds by its type, `wall` for a wall (wallPolyPatch.C) and its own type for a
    constraint patch (polyPatch.C `addGroup`), not a `patch`'s. (`reynolds._roots_and_meshes`
    adds every patch's type, over-approximating on purpose: it refuses wherever a group may apply.)
    None when the file cannot be read whole (absent, binary, a directive in it)."""
    from pathlib import Path

    from courant.case import polymesh
    from courant.case.reads import plain_or_gz
    from courant.case.reynolds import _patch_groups

    rel = os.path.join("constant", *((region,) if region else ()), "polyMesh", "boundary")
    path = os.path.join(case_dir, rel)
    if not may_read(path):                              # MCP-3
        return None
    path = plain_or_gz(path)
    try:
        listed = polymesh.read_boundary(path)
        groups = polymesh._read(Path(path), _patch_groups)
    except Exception:  # noqa: BLE001 — not read whole: the keys stay as written
        return None
    if groups is None or [n for n, _ in groups] != [p.name for p in listed]:
        return None
    return [(p.name, p.type, words | type_groups(p.type)) for p, (_, words) in zip(listed, groups)]


def type_groups(patch_type: str | None) -> frozenset[str]:
    """The group v2406 puts a patch in by its type: `wall` for a wall (wallPolyPatch.C) and its
    own type for a constraint patch (polyPatch.C `addGroup`; the types `SET_CONSTRAINT_TYPES`
    names), none for a `patch`. The one rule, for the polyMesh's patches (`_mesh_patches`) and
    the finite-area patches (`courant.case.area_courant`)."""
    return frozenset({patch_type} & _TYPE_GROUPS) if patch_type else frozenset()


def resolved_entries(entries: list | None, mesh: list[tuple[str, str, frozenset]], *,
                     union: bool = False) -> dict[str, list[tuple[str | None, object]]] | None:
    """{patch: [(type, entry), ...]}: the `boundaryField` entry each patch of `mesh` ((name,
    type, groups), in order) takes, as v2406's `GeometricBoundaryField::readField` gives it
    (read in the pinned image): 1. a dictionary entry whose unquoted key is the patch's name;
    2. one whose unquoted key names one of its groups, the last written first; 3. `empty` for an
    `empty` patch (no entry: `(empty, None)`); else the entry `dictionary::findDict` finds by
    its name (`wordre.csearch`: its text, quoted or not, then the patterns). A key naming no
    patch gives nothing; a patch no entry reaches is absent. `#includeEtc
    "caseDicts/setConstraintTypes"` is its entries (`SET_CONSTRAINT_TYPES`, each `{type: <it>}`)
    in its place. Each list holds the one entry found, except with `union`: where a pattern
    tried before the one found is not evaluated (`wordre.csearch`'s unsure), every such
    pattern's entry joins it, so the list holds whatever OpenFOAM may have taken (an upper
    bound, `courant.case.area_courant`). None when the entries cannot be read so: any other
    directive or a `$name;` merge, a pattern the matcher does not evaluate (without `union`), or
    `entries` None (a key written twice: `_written_twice`). The one reading of which entry a
    patch takes: `_resolved` (its type) and the area Courant number (its value) ask it."""
    from courant.case import wordre

    if entries is None:
        return None

    # (text, quoted, type, the entry: a dictionary, or None)
    flat: list[tuple[str, bool, str | None, object]] = []
    for key, value in entries:
        if key == "#includeEtc" and str(value).strip().strip('"') == "caseDicts/setConstraintTypes":
            flat += [(t, False, t, {"type": t}) for t in SET_CONSTRAINT_TYPES]
            continue
        if key.startswith(("#", "$")):
            return None
        quoted = len(key) > 1 and key[0] == key[-1] == '"'
        is_dict = hasattr(value, "get")
        flat.append((key[1:-1] if quoted else key, quoted,
                     _tokens(value.get("type")) if is_dict else None,
                     value if is_dict else None))
    out: dict[str, list[tuple[str | None, object]]] = {}
    names = {name for name, _, _ in mesh}
    for text, quoted, ptype, entry in flat:                 # 1. its own name
        if entry is not None and not quoted and text in names:
            out[text] = [(ptype, entry)]                    # a later writing merges over it
    for text, quoted, ptype, entry in reversed(flat):       # 2. its groups, the last first
        # `polyBoundaryMesh::indices(key, true)`: a key that names a patch names that patch alone
        # (set in 1.), never the group of the same name.
        if entry is not None and not quoted and text not in names:
            for name, _, groups in mesh:
                if name not in out and text in groups:
                    out[name] = [(ptype, entry)]
    keys = [(text, quoted) for text, quoted, _, _ in flat]
    for name, mesh_type, _ in mesh:                         # 3. empty, then findDict
        if name in out:
            continue
        if mesh_type == "empty":
            out[name] = [("empty", None)]
            continue
        hits, unsure = wordre.csearch(keys, name)
        if unsure and not union:
            return None
        found = [(flat[hits[-1]][2], flat[hits[-1]][3])] if hits and flat[hits[-1]][3] \
            is not None else []
        found += [(flat[i][2], flat[i][3]) for i in unsure if flat[i][3] is not None]
        if found:
            out[name] = found
    return {name: out[name] for name, _, _ in mesh if name in out}


def _resolved(entries: list | None,
              mesh: list[tuple[str, str, frozenset]]) -> dict[str, str] | None:
    """{patch: type} for each mesh patch one field's `boundaryField` entries give a type, as
    v2406's `GeometricBoundaryField::readField` gives it (`resolved_entries`, the one reading:
    its entry's `type`). None where that is None."""
    got = resolved_entries(entries, mesh)
    if got is None:
        return None
    return {name: found[0][0] for name, found in got.items() if found[0][0]}


def _by_patch(case_dir: str, region: str | None, boundary: dict[str, dict[str, str]],
              written: dict[str, list | None]) -> dict[str, dict[str, str]]:
    """`boundary` (patch -> field -> type, keys as written) keyed by the mesh's patches as v2406
    resolves each field's entries (`_resolved`), in the mesh's order (TRD VER-3g,
    `case.boundary_patches`). A field whose entries cannot be resolved keeps its keys as written;
    with no mesh read whole, `boundary` is returned as it is."""
    mesh = _mesh_patches(case_dir, region)
    if mesh is None:
        return boundary
    out: dict[str, dict[str, str]] = {name: {} for name, _, _ in mesh}
    for field, entries in written.items():
        got = _resolved(entries, mesh)
        if got is None:
            for patch, fields in boundary.items():
                if field in fields:
                    out.setdefault(patch, {})[field] = fields[field]
            continue
        for patch, ptype in got.items():
            out[patch][field] = ptype
    return {patch: fields for patch, fields in out.items() if fields}


def _read_region(data: dict, region: str, tag: str, open_file, case_dir: str, *,
                 unreadable: dict[str, str], missing: list[str],
                 zero_unlisted: bool = False,
                 whole: tuple[str | None, str | None] | None = None,
                 compressed: bool = False, patches: bool = False,
                 pair: Pair | None = None) -> None:
    """One region of a multi-region case into `data` (T-MULTI-REGION, `regions`): its
    `system/<region>/fvSchemes` divergence schemes and `system/<region>/fvSolution`
    (`_fv_solution`), each required (`missing` when absent), and the boundary condition types of
    the field files in `0/<region>/`. Every key gets `@<tag>`, the region's place
    (`config.region_pseudonym`), so a key names no region: `U@region1`, `inlet@region1`.

    Only what the setup rules read is merged: the relaxation factors and their scopes, the
    linear solvers, the divergence schemes and the boundary types.

    `whole` (`case.regions.whole`, TRD VER-3e): (the region's kind in `regionProperties`, the
    solver that ran). With it, also the region's correctors (`region_correctors[tag]`), its
    thermophysical model (`_read_region_thermo`), each field `region_fields` says its solver
    must read and `0/<region>/` does not hold (`missing`, `0/<region>/<field>`), and a
    `0/<region>/` that cannot be listed or searched as `unreadable` without `zero_unlisted`. Not
    read in any mode: a region's `residualControl` (no ESI CHT solver reads one:
    chtMultiRegionSimpleFoam loops on `runTime.loop()`, chtMultiRegionFoam on `runTime.run()`)
    and a fluid's turbulence dictionary (no check reads a model per region).

    `compressed` (`case.zero_compressed`, VER-3f): `0/<region>/`'s files named by their field, the
    region's `p` read from its `.gz` too. `patches` (`case.boundary_patches`, VER-3g): its boundary
    types keyed by the patches of `constant/<region>/polyMesh/boundary` (`_by_patch`)."""
    def keyed(entries: dict) -> dict:
        return {f"{k}@{tag}": v for k, v in entries.items()}

    fs = open_file(f"system/{region}/fvSchemes", required=True)
    if fs is not None:
        div = {k: v for k, v in ((k, _tokens(v)) for k, v in _subdict_items(fs, "divSchemes"))
               if v}
        if div:
            data.setdefault("div_schemes", {}).update(keyed(div))
    fv = open_file(f"system/{region}/fvSolution", required=True)
    if fv is not None:
        part = _fv_solution(fv)
        for key in ("relaxation_factors", "relaxation_scopes", "relaxation_equations"):
            if key in part:
                data.setdefault(key, {}).update(keyed(part[key]))
        solvers = part.get("linear_solvers") or {}
        if solvers:
            data.setdefault("linear_solvers", {}).update(
                {f"{k}@{tag}": s.model_copy(update={"field": f"{k}@{tag}"})
                 for k, s in solvers.items()})
        correctors = _region_correctors(fv, *whole, pair=pair) if whole is not None else {}
        if correctors:
            data.setdefault("region_correctors", {})[tag] = correctors
    if whole is not None:
        kind, ran = whole
        # Required where `region_fields` knows the solver's region (an ESI CHT solver builds the
        # region's thermo from it); elsewhere (foamMultiRun's `physicalProperties`) read if there.
        _read_region_thermo(data, region, tag, open_file, case_dir,
                            required=bool(region_fields(ran, kind, pair=pair)),
                            compressed=compressed)
    zero_said = zero_unlisted or whole is not None
    # `0/<region>/` (the review of T-MULTI-REGION, M1): one that is not there is `missing`; one
    # that cannot be searched or listed, or whose files cannot be reached, is `unreadable` under
    # `zero_unlisted` (`case.zero_unlisted`, T-ZERO-UNLISTABLE's rule), never passed over in
    # silence. Recorded by its path; a finding names the region by its place.
    zero = os.path.join(case_dir, "0", region)
    rel = f"0/{region}/"
    there = path_kind(zero)
    if there is None:
        if zero_said:
            unreadable.setdefault(rel, reason(cast(OSError, unknown(zero))))
        return
    if not there:
        missing.append(rel)
        return
    if not may_read(zero):                              # MCP-3: listed, so confined like a read
        return
    try:
        listed = sorted(os.listdir(zero))
    except OSError as exc:
        if zero_said:
            unreadable.setdefault(rel, reason(exc))
        return
    found: dict[str, dict[str, str]] = {}
    searchable = True
    written: dict[str, list] | None = {} if patches else None
    for fname, field in _zero_files(listed, compressed):
        fpath = os.path.join(zero, fname)
        is_regular = path_kind(fpath, stat.S_ISREG)
        if is_regular is None:                          # listed, not searchable
            searchable = False
            if zero_said:
                unreadable.setdefault(rel, reason(cast(OSError, unknown(fpath))))
        if is_regular:
            _boundary_types(fpath, field, found, written, unreadable=unreadable,
                            rel=f"{rel}{fname}")
        elif is_regular is False and _says_unread():   # there, and not a file (VER-27)
            _not_a_file(fpath, field, found, written, unreadable=unreadable,
                        rel=f"{rel}{fname}", compressed=compressed)
    if written:
        found = _by_patch(case_dir, region, found, written)
    if found:
        data.setdefault("boundary", {}).update(keyed(found))
    # The fields the region's solver must read (`region_fields`): one `0/<region>/` does not list
    # is `missing`. Only on a listing that could be searched: an entry whose kind cannot be told
    # is said above, not taken for absent.
    if whole is not None and searchable:
        missing.extend(f"{rel}{name}" for name in region_fields(whole[1], whole[0], pair=pair)
                       if name not in listed and f"{name}.gz" not in listed)


def _field_file(case_dir: str, rel: str, compressed: bool = False):
    """A `0/` field file, parsed and noted (VER-14), or None when it is missing or unreadable.
    With `compressed` (`case.zero_compressed`, VER-3f) the file OpenFOAM opens: `rel`, else its
    `.gz` (`reads.plain_or_gz`)."""
    from foamlib import FoamFile

    from courant.case.reads import plain_or_gz

    path = os.path.join(case_dir, rel)
    if compressed and may_read(path):                   # MCP-3: asked before it is looked for
        path = plain_or_gz(path)
    if not os.path.isfile(path):
        return None
    try:
        f = FoamFile(path)
        _parse(f, path)
    except Exception:  # noqa: BLE001
        return None
    return f


def _numbers(v) -> list[float] | None:
    """Every number in a field value as foamlib returns it (a scalar, a list or an array)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return [float(v)]
    try:
        values = [float(x) for x in v]
    except (TypeError, ValueError):
        return None
    return values or None


def _vector(v) -> tuple[float, float, float] | None:
    values = _numbers(getattr(v, "value", v))
    return cast("tuple[float, float, float]", tuple(values)) \
        if values is not None and len(values) == 3 else None


def _uniform(v) -> float | None:
    values = _numbers(v)
    return values[0] if values is not None and len(set(values)) == 1 else None


def _fixed_values(tf) -> dict[str, list[float]]:
    """{patch: its values} for every `fixedValue` patch of a scalar field file: one value when
    uniform, one per face when a list (as `setFields` writes it)."""
    out: dict[str, list[float]] = {}
    for patch, spec in _subdict_items(tf, "boundaryField"):
        if not hasattr(spec, "get") or _tokens(spec.get("type")) != "fixedValue":
            continue
        values = _numbers(spec.get("value"))
        if values is not None:
            out[str(patch)] = values
    return out


def _held_walls(case_dir: str, fixed: dict[str, list[float]], gravity, *,
                pair: Pair | None) -> dict:
    """`fixed_temperature_range`, and the boxes of the hottest and coldest held wall faces (TRD
    VER-17). The mesh files are read only for a case with a gravity vector and more than one held
    temperature, through `solver_polymesh` (the mesh the solver read, within the cost bounds).
    With the mesh, only `wall` patches count, and every value must match the patch's faces."""
    import math

    values = [v for vs in fixed.values() for v in vs]
    if not values:
        return {}
    out: dict = {"fixed_temperature_range": (min(values), max(values))}
    if not gravity or not any(gravity) or len(set(values)) < 2:
        return out
    from courant.case.mesh import solver_polymesh

    mesh = solver_polymesh(case_dir, pair=pair)
    if mesh is None:
        return out
    walls = {p.name: p for p in mesh.boundary if p.type == "wall"}
    held = {name: vs for name, vs in fixed.items() if name in walls}
    faces: list[tuple[float, tuple[float, float, float]]] = []
    for name, vs in held.items():
        p = walls[name]
        if len(vs) not in (1, p.n):
            return out                       # values that do not match the faces
        centres = mesh.face_centres[p.start:p.start + p.n]
        faces += [(vs[0] if len(vs) == 1 else vs[i],
                   cast("tuple[float, float, float]", tuple(float(x) for x in c)))
                  for i, c in enumerate(centres)]
    temps = [t for t, _ in faces]
    if not temps:
        return {}                                   # no wall is held at a temperature
    if not all(math.isfinite(t) for t in temps):
        return out
    lo, hi = min(temps), max(temps)

    def box(t):
        pts = [c for v, c in faces if v == t]
        return (tuple(min(c[k] for c in pts) for k in range(3)),
                tuple(max(c[k] for c in pts) for k in range(3)))

    return {"fixed_temperature_range": (lo, hi), "hot_faces_box": box(hi),
            "cold_faces_box": box(lo)}


def patch_entries(case_dir: str | os.PathLike[str], rel: str, compressed: bool = False
                  ) -> dict[str, dict[str, object]] | None:
    """{patch key: {"type", "value", "supersonic"}} of a `0/` field file's `boundaryField`, as
    written (the file's keys, not resolved against the mesh), read through `_field_file` (guarded,
    noted, VER-14); None when the file is missing or cannot be read. `value` is every number of
    the entry's `value` (`_numbers`): one for a uniform scalar, three for a uniform vector;
    `supersonic` its `Switch` (freestreamPressureFvPatchScalarField.C reads it). TRD APL-3
    (T-APPLIES-1): what `bc.overconstrained`'s condition reads of an inlet and of a freestream."""
    f = _field_file(os.fspath(case_dir), rel, compressed)
    if f is None:
        return None
    out: dict[str, dict[str, object]] = {}
    for patch, spec in _subdict_items(f, "boundaryField"):
        if not hasattr(spec, "get"):
            continue
        value = spec.get("value")
        out[str(patch)] = {"type": _tokens(spec.get("type")),
                           "value": _numbers(getattr(value, "value", value)),
                           "supersonic": _switch(spec.get("supersonic"))}
    return out


#: A directive or a macro in a dictionary's text: foamlib does not expand them, so what it reads
#: of such a file need not be what the solver read.
_DIRECTIVE_OR_MACRO = re.compile(r"(?m)^\s*#\s*\w|\$")


def janaf_gas(case_dir: str | os.PathLike[str]) -> dict[str, object] | None:
    """TRD VER-38 (a): the JANAF gas of a case's own `constant/thermophysicalProperties`, as
    `regime.janaf_cp` reads it (`Tlow`, `Thigh`, `Tcommon`, `low`, `high`, `molWeight`), or
    None. Only a file read whole by foamlib (no directive or macro in its text), whose
    `thermoType` names `thermo janaf` and `equationOfState perfectGas` (gamma = Cp / (Cp - R)
    holds of a perfect gas only), with `mixture/thermodynamics`' three temperatures and seven
    coefficients in each set all numbers, and `mixture/specie/molWeight` a finite number above
    zero (the review of T-READER-NOACCEPT: `molWeight 0` divided by zero). Read through
    `_field_file` (guarded and noted, VER-14). What cannot be read shows nothing."""
    case = os.fspath(case_dir)
    rel = "constant/thermophysicalProperties"
    path = os.path.join(case, rel)
    if not may_read(path) or not os.path.isfile(path):
        return None
    try:
        with reading(path), open(path, encoding="utf-8", errors="replace") as fh:
            if _DIRECTIVE_OR_MACRO.search(fh.read()):
                return None
    except OSError:
        return None
    f = _field_file(case, rel)
    if f is None:
        return None
    if _tokens(_get(f, "thermoType", "thermo")) != "janaf" or \
            _tokens(_get(f, "thermoType", "equationOfState")) != "perfectGas":
        return None
    gas: dict[str, object] = {}
    for key in ("Tlow", "Thigh", "Tcommon"):
        value = _get(f, "mixture", "thermodynamics", key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        gas[key] = float(value)
    for key, name in (("low", "lowCpCoeffs"), ("high", "highCpCoeffs")):
        values = _numbers(_get(f, "mixture", "thermodynamics", name))
        if values is None or len(values) != 7:
            return None
        gas[key] = tuple(values)
    mw = _get(f, "mixture", "specie", "molWeight")
    if isinstance(mw, bool) or not isinstance(mw, (int, float)) \
            or not math.isfinite(float(mw)) or float(mw) <= 0:
        return None                      # R = R_universal / molWeight needs molWeight > 0
    gas["molWeight"] = float(mw)
    return gas
