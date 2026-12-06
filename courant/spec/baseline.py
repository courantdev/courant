"""The reference's numerics as specification items (TRD APL-13, design D11).

Outside the envelope of measured fingerprints the rules of practice abstain (APL-3), and the
specification `courant spec init` drafts pins the problem (boundary values, properties, models,
run length) and no numerics. So a run with a reference could loosen its solver tolerance, raise
its `maxCo` or switch to an unbounded scheme and nothing would say so. With this, under
`--checks next` (`spec.baseline`), the reference's numerics are a baseline the run may not be
looser than:

- `courant spec init` (`draft_spec`) appends one item per value the solver reads (below),
  named `numerics <file>/<path>/<key>` (`item_name`), so a report groups them. A written value
  is drafted as written; an unwritten one at v2406's default (`solvers.V2406_DEFAULTS`, read from
  the pinned image's sources with the file and line), or, where that default was not read (an
  application v2406 does not build), as `default` (`DEFAULT_MARK`): a run that leaves it unwritten
  conforms, one that writes it is not checked (VER-5.9). A value the reader cannot evaluate is
  never drafted, never guessed.
- Conformance (`check_conformance`, same name) reads each item as the solver resolves it for its
  field (`resolve`) and compares it (`compare`): a SPEC-12 bound for an ordered value, the
  meaning of a switch, the scheme the solver builds. A run looser than its reference is a
  nonconformance (VER-5.7) citing the key, the reference's bound and the run's value.
- Only an item whose name is exactly the generated one, at one of these locations, is a baseline
  item (`kind`), and only under `next`; under the default every item is read as before.

What is drafted, for each field `<F>` the reference's solver solves (its log's `Solving for`
names, a component named as its field; else the fields the v2406 tables say its application's own
equations solve):

| Where | Value | Item |
|---|---|---|
| `solvers/<F>`; `<F>Final` on PIMPLE (every field, `fvMatrix::solverDict()`'s `select(isFinalIteration())`), and on PISO for the pressure only (`p.select(piso.finalInnerIter())`, icoFoam.C:144) | `tolerance`, `relTol` | `max` |
| the same | `maxIter`, `minIter` | `min` |
| `solvers/alpha.<phase>`, a solver of the general `alphaControls.H` | `nAlphaCorr`, `nAlphaSubCycles`, `cAlpha`, `nLimiterIter` `min`; `MULESCorr` one-way | |
| the loop (`PISO`, `PIMPLE`, `SIMPLE`) | `nCorrectors`, `nOuterCorrectors`, `nNonOrthogonalCorrectors` `min`; `momentumPredictor` one-way | |
| `SIMPLE`/`PIMPLE` `residualControl` | `<F>` or ESI's `<F> {tolerance; relTol;}` `max`; with none for `<F>`, `none` (`NONE_MARK`) | |
| `relaxationFactors` `fields`/`equations` | `<F>` (and `<F>Final` on PIMPLE, `fvMatrix::relax()`), a factor written | `max` |
| `controlDict` | `adjustTimeStep` (a solver that reads it), exact; `maxCo`, `maxAlphaCo`, `maxDeltaT` on an adaptive step, `deltaT` on a fixed one | `max` |
| `fvSchemes` | `div(phi,<F>)`; `default` and each `<F>` term of `ddtSchemes`, `gradSchemes`, `laplacianSchemes`, `snGradSchemes` | the scheme |

Not drafted: `divSchemes`' `default`, a macro variable (`turbulence`), a term of a model the
solver does not run, a pattern key, a relaxation factor the reference does not write (none is the
loosest), an unbounded default (`maxDeltaT`'s `GREAT`).

How the solver resolves each value (`solvers.BASELINE_CITATIONS`, file and line):
- a solver dictionary by `dictionary::csearch` (`deck.block`: `"(U|k|epsilon)"` names `k`), so a
  block split differently is compared per field; not found, the solver stops (not checked);
- `residualControl` by the first entry, in the order written, that names the field
  (`solutionControl::applyToField`, `convergence._first`); a run that has one the reference has
  not may stop early: always on SIMPLE, on PIMPLE when it runs more than one outer corrector;
- a relaxation factor by `csearch` in `equations` or `fields` (the flat form for equations), then
  the literal `default` (solution.C); none relaxes nothing (a factor of 1, the loosest); an
  equation factor of 0 or less relaxes nothing either. Pressure is not equation-relaxed;
- a scheme by `csearch`, else its section's `default` unless that is `none`
  (schemesLookupDetail.C); compared token by token, numbers as numbers, and in a convection term
  a trailing flux name after an interpolation scheme that reads nothing from its stream
  (`solvers.STREAM_IGNORING_SCHEMES`) is not part of it (`Gauss upwind phi` is `Gauss upwind`);
- a switch by v2406's `Switch` words (`solvers.SWITCH_WORDS`); `momentumPredictor` and `MULESCorr`
  are looser only when the reference has them on and the run off.

Read-only, deterministic, no network.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from courant.spec import deck

if TYPE_CHECKING:
    from courant.forks import Pair

PREFIX = "numerics "

FV_SOLUTION = "system/fvSolution"
CONTROL = "system/controlDict"
FV_SCHEMES = "system/fvSchemes"

#: The solution-control dictionaries and the correctors each reads, in the order drafted.
LOOP_KEYS = {
    "PISO": ("nCorrectors", "nNonOrthogonalCorrectors", "momentumPredictor"),
    "PIMPLE": ("nOuterCorrectors", "nCorrectors", "nNonOrthogonalCorrectors",
               "momentumPredictor"),
    "SIMPLE": ("nNonOrthogonalCorrectors", "momentumPredictor"),
}
#: A linear solver's own controls, and a VoF solver's phase-fraction controls.
SOLVER_KEYS = ("tolerance", "relTol", "maxIter", "minIter")
ALPHA_KEYS = ("nAlphaCorr", "nAlphaSubCycles", "cAlpha", "MULESCorr", "nLimiterIter")
#: The ordered values: at most the reference's (the rest of the ordered ones: at least).
MAX_KEYS = frozenset({"tolerance", "relTol", "maxCo", "maxAlphaCo", "maxDeltaT", "deltaT"})
#: Switches looser only one way (on in the reference, off in the run); and one compared exactly.
ONE_WAY = ("momentumPredictor", "MULESCorr")
EXACT_SWITCHES = ("adjustTimeStep",)
#: controlDict's time-step controls: on an adaptive step, on a fixed one.
ADAPTIVE_KEYS = ("maxCo", "maxAlphaCo", "maxDeltaT")
FIXED_KEYS = ("deltaT",)
RELAX_SCOPES = ("fields", "equations")
SCHEME_SECTIONS = ("ddtSchemes", "gradSchemes", "divSchemes", "laplacianSchemes",
                   "snGradSchemes")
#: The reference leaves the value at a default the reader has not read from the sources.
DEFAULT_MARK = "default"
#: No `residualControl` applies to the field in the reference.
NONE_MARK = "none"


def item_name(file: str, path, key: str) -> str:
    """The generated name of the baseline item at `file`, `path`, `key`."""
    return PREFIX + "/".join((Path(file).name, *path, key))


@dataclass(frozen=True)
class Read:
    """What the solver resolves one baseline item to in a case."""

    value: float | str | None
    file: str
    note: str | None = None             # why `value` is None
    basis: str | None = None            # how `value` was found, when not a written entry of its name
    written: bool = True                # the case writes it (not a default, not "nothing applies")
    absent: bool = False                # the key is not written (its default, or None)
    unread: bool = False                # absent, at a default the reader has not read
    no_looser: bool = False             # nothing applies, which is no looser than any bound
    early: bool | None = None           # a residualControl the reference has none for may end early


# ---------------------------------------------------------------- which items are the baseline
def kind(item) -> str | None:
    """Which baseline value `item` names (`solver`, `loop`, `control`, `relax`, `time`,
    `scheme`), or None: an item is a baseline item only when its name is exactly the generated
    one (`item_name`) and it names one of these locations (TRD APL-13, M5 of its review)."""
    if item.key is None or item.patch is not None or item.blocks is not None \
            or item.sha256 is not None or getattr(item, "fingerprint", None) is not None:
        return None
    path, key = tuple(item.path), item.key
    if item.name != item_name(item.file, path, key):
        return None
    if item.file == FV_SOLUTION:
        if len(path) == 2 and path[0] == "solvers" and key in (*SOLVER_KEYS, *ALPHA_KEYS):
            return "solver"
        if len(path) == 1 and path[0] in LOOP_KEYS and key in LOOP_KEYS[path[0]]:
            return "loop"
        if len(path) == 2 and path[0] in ("SIMPLE", "PIMPLE") and path[1] == "residualControl":
            return "control"
        if len(path) == 3 and path[0] in ("SIMPLE", "PIMPLE") and path[1] == "residualControl" \
                and key in ("tolerance", "relTol"):
            return "control"
        if len(path) == 2 and path[0] == "relaxationFactors" and path[1] in RELAX_SCOPES:
            return "relax"
    if item.file == CONTROL and not path and key in (*ADAPTIVE_KEYS, *FIXED_KEYS,
                                                     *EXACT_SWITCHES):
        return "time"
    if item.file == FV_SCHEMES and len(path) == 1 and path[0] in SCHEME_SECTIONS:
        return "scheme"
    return None


def is_baseline(item) -> bool:
    return kind(item) is not None


# ---------------------------------------------------------------- reading as the solver resolves
#: A keyword: a quoted string (a pattern) or a run of characters that ends no entry.
_KEYWORD = re.compile(r'"([^"\n]*)"|([^\s{};"]+)')
#: What ends an entry's value, or opens or closes a block, at the top level.
_END = re.compile(r"[;{}]")


@dataclass(frozen=True)
class _Token:
    text: str                           # the keyword, quotes off
    quoted: bool                        # a quoted keyword: a pattern
    written: str                        # as written, quotes on
    block: bool


def _tokens(scope: str) -> list[_Token]:
    """Every top-level keyword of `scope`, in the order written, as OpenFOAM reads a dictionary:
    a keyword, then either a block (`key { ... }`) or a value up to its `;` (`key value;`, which
    may run over several lines: pisoFoam/RAS/cavity's `div(phi,U)` does). A directive line
    (`#inputMode merge`) is passed over. One pass over the text."""
    t = deck._top_level(scope)
    n, p = len(t), 0
    out: list[_Token] = []
    while p < n:
        while p < n and t[p].isspace():
            p += 1
        if p >= n:
            break
        if t[p] == "#":                                 # a directive: to its line's end
            nl = t.find("\n", p)
            p = n if nl < 0 else nl + 1
            continue
        m = _KEYWORD.match(t, p)
        if m is None:                                   # a stray `;`, `{` or `}`
            p += 1
            continue
        quoted = m.group(1) is not None
        text = m.group(1) if quoted else m.group(2)
        end = _END.search(t, m.end())
        if end is None:
            break
        is_block = t[end.start()] == "{" and not t[m.end():end.start()].strip()
        out.append(_Token(text, quoted, f'"{text}"' if quoted else text, is_block))
        if t[end.start()] == "{":                       # its body is blanked: to its `}`
            close = t.find("}", end.start())
            p = n if close < 0 else close + 1
        else:
            p = end.end()
    return out


class _NotEvaluated(Exception):
    """A keyword pattern that may name the value is one the reader does not evaluate."""


class _Unread(Exception):
    """The value is not read, and never read as unwritten (the review of T-BASELINE-1, 29 Nov
    2026): its entry is written in a form the entry reader cannot take, or text `deck.expand` did
    not follow may write it. The message is the note; it names the key looked up, never the
    case's text."""


#: An include `deck.expand` left as written (outside the case, missing, `#includeEtc`, past its
#: bounds): it may write any key of its scope. `#includeFunc` and `#includeModel` write a function
#: object's entries, none of these.
_INCLUDE_LEFT = re.compile(r"(?:^|[\s;{}])#(?:include(?!Func\b|Model\b)\w*|sinclude)\b")


def _not_written(text: str, names, rel: str, key: str) -> None:
    """Raise `_Unread` when a scope on the way to `key` (the file's top level, then each block
    `names` leads through) holds an include or a `$name;` merge `deck.expand` left as written
    (a scoped `$..p;` or `$:solvers.p;`, a macro with no definition): that text may write `key`,
    so its absence does not decide the value."""
    scope: str | None = text
    for name in (None, *names):
        if name is not None:
            scope = deck.block(scope, name)
            if scope is None:
                return
        if _INCLUDE_LEFT.search(deck._top_level(scope)) or any(
                t.text.startswith("$") and not t.quoted for t in _tokens(scope)):
            raise _Unread(f"'{key}' may be written by an #include or a $ merge in {rel} that "
                          "the reader does not follow (outside the case, #includeEtc, or scoped)")


def _raw(scope: str, token: _Token, name: str) -> str:
    raw = deck.entry(scope, token.written)
    if raw is None:                     # `maxCo #eval{ 0.25 };`: a hit, not an absence
        raise _Unread(f"'{name}' is written in a form the reader does not evaluate (a value in "
                      "braces, or none)")
    return raw


def _entry(scope: str, name: str) -> str | None:
    """The raw value of the entry `name` names in `scope`, as `dictionary::csearch` finds it
    (`wordre.csearch`, a value's rule: the last writing stands), or None."""
    from courant.case import wordre

    entries = [t for t in _tokens(scope) if not t.block]
    hits, unsure = wordre.csearch([(t.text, t.quoted) for t in entries], name,
                                  dictionaries=False)
    if unsure:
        raise _NotEvaluated
    return _raw(scope, entries[hits[-1]], name) if hits else None


def _literal(scope: str, name: str) -> str | None:
    """The entry whose keyword's text is `name` (`findEntry(name, LITERAL)`), or None."""
    entries = [t for t in _tokens(scope) if not t.block and t.text == name]
    return _raw(scope, entries[-1], name) if entries else None


def _number(raw: str, solver: bool, whole: bool) -> tuple[float | None, str | None]:
    if deck._DIRECTIVE.search(raw) or "$" in raw:
        return None, "written as a directive or a macro the reader does not evaluate"
    value, _dims, note = deck.parse_value(raw, solver=solver, whole=whole)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value), None
    return None, note or "not a single number"


def _word(raw: str, solver: bool) -> tuple[str | None, str | None]:
    if deck._DIRECTIVE.search(raw) or "$" in raw:
        return None, "written as a directive or a macro the reader does not evaluate"
    value, _dims, note = deck.parse_value(raw, text=True, solver=solver, whole=True)
    if isinstance(value, str):
        return " ".join(value.split()), None
    return None, note or "empty entry"


def _text(case: Path, rel: str, macros: bool) -> tuple[str | None, str | None]:
    text, why = deck._read_text(case, rel)
    if text is None:
        return None, why
    return (deck.expand(text, case / rel, case) if macros else text), None


def application(case_dir: str | Path, macros: bool = True) -> str | None:
    """`controlDict`'s `application`, read as the baseline reads every value."""
    text, _ = _text(Path(case_dir), CONTROL, macros)
    try:
        raw = _entry(text, "application") if text is not None else None
    except (_NotEvaluated, _Unread):
        return None
    return _word(raw, True)[0] if raw is not None else None


def _default_key(which: str, item) -> str | None:
    """The key of `item`'s value in a defaults table (`solvers.defaults`, `V2406_DEFAULTS`)."""
    if which == "solver":
        return ("alpha." if item.key in ALPHA_KEYS else "solver.") + item.key
    if which == "loop":
        if item.key in ("nNonOrthogonalCorrectors", "momentumPredictor"):
            return "loop." + item.key
        return f"{item.path[0]}.{item.key}"
    if which == "time":
        return "controlDict." + item.key
    return None


def _unwritten(which: str, item, rel: str, app: str | None, *, pair: Pair | None,
               version_read: bool = False) -> Read:
    """`item`'s value when the case does not write it: v2406's default where the application is
    one v2406 builds that reads it (`solvers.defaults(pair=)`, with the file and line), asked
    with `pair`, the (fork, version) pair the case's run was read as (APL-8). Under
    `solvers.by_pair` (VER-21, amended) the table is the run's own version's: a pair with none
    reads no default, and the value is not read (`unread`), as for an application v2406 does not
    build. `version_read` (`text.version_read`, TRD ADP-12): on a run of another version than
    v2406 the note and the basis name the version whose table was read (`forks.cited`), or say
    the run's version's table was not read; a v2406 run keeps v2406's words."""
    from courant import forks
    from courant.case import solvers
    from courant.verify.sentences import VERSION_CITED

    key = _default_key(which, item)
    table = solvers.defaults(pair=pair)
    entry = table.get(key) if key and table is not None else None
    known = app is not None and solvers.is_known(app, "next", pair=pair)
    alpha = bool(key and key.startswith("alpha."))
    general = solvers.alpha_controls_general(pair=pair) if alpha else ()
    applies = known and (not alpha or solvers._base(app) in (general or ()))
    own = forks.v2406_words(pair, on=version_read)
    read_in = forks.answered_by(pair, table)
    if entry is None or not applies:
        named = app or "the application"
        if own:
            note = (f"'{item.key}' not written, and the default {named} reads it with is not one "
                    "the reader has read from v2406's sources")
        elif entry is not None and app is not None and (known is None or general is None):
            # the default was read; the version's solver table that says whether `app` reads it
            # was not (Foundation 12's, T-VER-TEXT's review)
            note = VERSION_CITED["baseline_solvers_unread"].format(
                key=item.key, app=named, version=forks.cited(read_in), source=entry[1],
                not_read=forks.cited(None))
        elif read_in is not None:
            note = VERSION_CITED["baseline_unlisted"].format(key=item.key, app=named,
                                                             version=forks.cited(read_in))
        else:
            note = VERSION_CITED["baseline_table_unread"].format(
                key=item.key, app=named, run=forks.run_label(pair), not_read=forks.cited(None))
        return Read(None, rel, note, written=False, absent=True, unread=True)
    value, source = entry
    if value == solvers.REQUIRED:
        return Read(None, rel, f"'{item.key}' not written, and required ({source}): the solver "
                               "stops without it", written=False, absent=True)
    if value == solvers.UNBOUNDED:
        return Read(math.inf, rel, basis=f"not written: unbounded (GREAT, {source})",
                    written=False, absent=True)
    shown = ("true" if value else "false") if isinstance(value, bool) else value
    basis = f"not written: v2406's default {shown} ({source})" if own else \
        VERSION_CITED["baseline_default"].format(version=forks.cited(read_in), shown=shown,
                                                 source=source)
    return Read(shown if isinstance(shown, str) else float(shown), rel, basis=basis,
                written=False, absent=True)


def resolve(case_dir: str | Path, item, *, macros: bool = True, solver: bool = True,
            whole: bool = True, app: str | None = None, pair: Pair | None,
            version_read: bool = False) -> Read:
    """The value the solver applies for `item` (a baseline item, `kind`) in this case. Never
    raises: a value it cannot read is `None` with a note. `app`: the case's application, when
    the caller has read it (else it is read here, when an unwritten value needs its default).
    `pair`: the (fork, version) pair the case's run was read as, or None, which an unwritten
    value's default is asked with (APL-8). `version_read`: `text.version_read` under the
    verdict's mode, which that default's citation follows (TRD ADP-12, `_unwritten`)."""
    case = Path(case_dir)
    rel = item.file
    which = kind(item)
    if which is None:
        return Read(None, rel, "not a numerics baseline item")
    try:
        text, why = _text(case, rel, macros)
        if text is None:
            return Read(None, rel, why)
        mode = deck.repeated_under_input_mode(text, (*item.path, item.key))
        if mode:
            return Read(None, rel, f"written more than once under #inputMode {mode}, whose rule "
                                   "the reader does not follow")
        for name in (*item.path, item.key):
            directive = deck._entry_directive(text, name)
            if directive:
                return Read(None, rel, f"'{name}' is named by a #{directive} directive, which "
                                       "the reader does not follow")
        read = _RESOLVERS[which](text, item, rel, solver, whole)
        if read.absent and read.value is None and not read.unread and read.note is None:
            _not_written(text, item.path, rel, item.key)
            read = _unwritten(which, item, rel, app if app is not None
                              else application(case, macros), pair=pair,
                              version_read=version_read)
        if which == "control" and read.early is not None and item.path[0] == "PIMPLE":
            outer = resolve(case, _probe(FV_SOLUTION, ("PIMPLE",), "nOuterCorrectors"),
                            macros=macros, solver=solver, whole=whole, app=app, pair=pair,
                            version_read=version_read)
            many = outer.value is not None and float(outer.value) > 1
            read = Read(read.value, rel, read.note, basis=read.basis if many else (
                f"{read.basis}; with {outer.value if outer.value is not None else 'unread'} "
                "outer corrector(s) it cannot end the outer loop early"), early=many)
        return read
    except (_NotEvaluated, deck.KeywordNotEvaluated):
        return Read(None, rel, deck.not_evaluated(rel))
    except _Unread as exc:
        return Read(None, rel, str(exc))
    except Exception as exc:                            # noqa: BLE001 - a reader limit, not a verdict
        from courant.case import reads

        return Read(None, rel, f"unreadable: {reads.reason(exc)}")


def _probe(file: str, path: tuple[str, ...], key: str, value=0.0):
    from courant.spec.model import SpecItem

    return SpecItem(name=item_name(file, path, key), file=file, path=path, key=key, value=value)


#: Read with `_unwritten` (the resolver leaves `value` None, `absent`, no note).
_ABSENT = Read(None, "", written=False, absent=True)


def _descend(text: str, path) -> tuple[str | None, str | None]:
    scope = text
    for name in path:
        scope = deck.block(scope, name)
        if scope is None:
            return None, f"no '{name}' dictionary"
    return scope, None


def _value(raw: str, key: str, rel: str, solver: bool, whole: bool) -> Read:
    if key in (*ONE_WAY, *EXACT_SWITCHES):
        word, note = _word(raw, solver)
        return Read(word, rel, note)
    value, note = _number(raw, solver, whole)
    return Read(value, rel, note)


def _with_file(read: Read, rel: str) -> Read:
    return Read(read.value, rel, read.note, read.basis, read.written, read.absent, read.unread,
                read.no_looser, read.early)


def _solver(text: str, item, rel: str, solver: bool, whole: bool) -> Read:
    scope, _why = _descend(text, item.path)
    if scope is None:
        return Read(None, rel, f"no solver dictionary for {item.path[1]}: the solver stops when "
                               "it solves it")
    raw = _entry(scope, item.key)
    if raw is None:
        return _with_file(_ABSENT, rel)
    return _value(raw, item.key, rel, solver, whole)


def _loop(text: str, item, rel: str, solver: bool, whole: bool) -> Read:
    scope, why = _descend(text, item.path)
    if scope is None:
        return Read(None, rel, f"{why}: the solver stops without it")
    raw = _entry(scope, item.key)
    if raw is None:
        return _with_file(_ABSENT, rel)
    return _value(raw, item.key, rel, solver, whole)


def _control_hit(scope: str, field: str) -> _Token | None:
    """The `residualControl` entry or block that applies to `field`: the first, in the order
    written, whose keyword names it (`solutionControl::applyToField`)."""
    from courant.verification.convergence import _first

    tokens = _tokens(scope)
    hit, unsure = _first([t.written for t in tokens], field)
    if unsure:
        raise _NotEvaluated
    return tokens[hit] if hit is not None else None


def _control(text: str, item, rel: str, solver: bool, whole: bool) -> Read:
    loop, field = item.path[0], (item.key if len(item.path) == 2 else item.path[2])
    scope, why = _descend(text, (loop,))
    if scope is None:
        return Read(None, rel, f"{why}: the solver stops without it")
    controls = deck.block(scope, "residualControl")
    hit = _control_hit(controls, field) if controls is not None else None
    if hit is None:
        _not_written(text, (loop, "residualControl"), rel, field)
        return Read(None, rel, written=False, no_looser=True,
                    basis=f"no residualControl applies to {field}: the solver does not stop on "
                          "it early")
    if item.value == NONE_MARK:
        shown = "a dictionary" if hit.block else deck.entry(controls, hit.written)
        return Read(shown, rel, basis=f"residualControl {hit.written} applies to {field}",
                    early=True)
    if len(item.path) == 2:
        if hit.block:
            return Read(None, rel, f"the residualControl for {field} is a dictionary, not a "
                                   "value")
        raw = deck.entry(controls, hit.written)
    else:
        if not hit.block:
            return Read(None, rel, f"the residualControl for {field} is a value, not a "
                                   "dictionary")
        raw = _literal(deck.block(controls, hit.text) or "", item.key)
        if raw is None:
            return Read(None, rel, f"no '{item.key}' in the residualControl for {field}")
    if raw is None:
        return Read(None, rel, f"the residualControl for {field} could not be read")
    value, note = _number(raw, solver, whole)
    return Read(value, rel, note)


def _relax(text: str, item, rel: str, solver: bool, whole: bool) -> Read:
    scope_name, field = item.path[1], item.key
    nothing = Read(1.0, rel, written=False,
                   basis=f"no relaxation factor applies to {field}: the solver relaxes nothing "
                         "(a factor of 1)")
    factors = deck.block(text, "relaxationFactors")
    if factors is None:
        _not_written(text, (), rel, field)
        return nothing
    blocks = {t.text for t in _tokens(factors) if t.block}
    if "fields" in blocks or "equations" in blocks:
        scope, names = deck.block(factors, scope_name) or "", ("relaxationFactors", scope_name)
    elif scope_name == "equations":
        scope, names = factors, ("relaxationFactors",)  # the flat entries relax equations
    else:
        return Read(None, rel, "a flat relaxationFactors' field factors are not read")
    raw = _entry(scope, field)
    basis = None
    if raw is None:
        _not_written(text, names, rel, field)
        raw = _literal(scope, "default")
        basis = "relaxationFactors' default" if raw is not None else None
    if raw is None:
        return nothing
    value, note = _number(raw, solver, whole)
    if value is not None and scope_name == "equations" and value <= 0.0:
        return Read(1.0, rel, written=False,
                    basis=f"an equation factor of {value:g} relaxes nothing (a factor of 1)")
    return Read(value, rel, note, basis=basis)


def _time(text: str, item, rel: str, solver: bool, whole: bool) -> Read:
    raw = _entry(text, item.key)
    if raw is None:
        return _with_file(_ABSENT, rel)
    return _value(raw, item.key, rel, solver, whole)


def _scheme(text: str, item, rel: str, solver: bool, whole: bool) -> Read:
    scope, why = _descend(text, item.path)
    if scope is None:
        return Read(None, rel, f"{why}: the solver stops without it")
    raw, basis = (_literal(scope, "default") if item.key == "default"
                  else _entry(scope, item.key)), None
    if raw is None:
        _not_written(text, item.path, rel, item.key)
    if raw is None and item.key != "default":
        fallback = _literal(scope, "default")
        if fallback is not None and _word(fallback, solver)[0] != "none":
            raw, basis = fallback, f"no entry names {item.key}: the {item.path[0]} default"
    if raw is None:
        return Read(None, rel, f"no scheme for {item.key} and no default: the solver stops when "
                               "it needs one")
    word, note = _word(raw, solver)
    return Read(word, rel, note, basis=basis)


_RESOLVERS = {"solver": _solver, "loop": _loop, "control": _control, "relax": _relax,
              "time": _time, "scheme": _scheme}


# ---------------------------------------------------------------- comparing
def switch(word) -> bool | None:
    """What an OpenFOAM `Switch` word switches (v2406's words, case as written), or None."""
    from courant.case.solvers import SWITCH_WORDS

    return SWITCH_WORDS.get(str(word).strip()) if word is not None else None


_FLOAT = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _div_flux(term: str) -> str | None:
    """The flux of a convection term `div(<flux>,<field>)`, or None."""
    m = re.fullmatch(r"div\(([^,()]+),[^()]+\)", term)
    return m.group(1) if m else None


def scheme_tokens(text: str, term: str) -> tuple:
    """The scheme as the solver builds it: its words unquoted, numbers as numbers; in a
    convection term, a trailing flux name after an interpolation scheme whose flux constructor
    reads nothing from its stream (`solvers.STREAM_IGNORING_SCHEMES`) is dropped."""
    from courant.case.solvers import STREAM_IGNORING_SCHEMES

    out: list = [float(w) if _FLOAT.fullmatch(w) else w
                 for w in (deck.word(t) for t in str(text).split())]
    flux = _div_flux(term)
    if flux is not None and "Gauss" in out:
        at = out.index("Gauss")
        if at + 2 < len(out) and out[at + 1] in STREAM_IGNORING_SCHEMES \
                and out[at + 2:] == [flux]:
            out = out[:at + 2]
    return tuple(out)


def compare(item, read: Read) -> tuple[bool | None, str | None, str | None, str | None]:
    """(conforms, the run's value as shown, a note, the basis) for one baseline item."""
    from courant.spec.check import _bound, _fmt, within

    basis = read.basis
    if item.value == DEFAULT_MARK:
        if read.absent:
            return True, None, None, ("not written, as in the reference: both at the solver's "
                                      "default")
        shown = None if read.value is None else str(_fmt(read.value)) \
            if not isinstance(read.value, str) else read.value
        return None, shown, (f"the reference leaves {item.key} at a default the reader has not "
                             f"read from the sources; the case writes {shown}"), basis
    if item.value == NONE_MARK:
        if read.no_looser:
            return True, None, None, basis
        if read.early is None:
            return None, None, read.note, basis
        shown = str(read.value) if read.value is not None else None
        note = None if not read.early else (
            f"a residualControl for {item.key} the reference does not have ({shown}): the run "
            "may stop early")
        return not read.early, shown, note, basis
    if read.value is None:
        return (True, None, None, basis) if read.no_looser else (None, None, read.note, basis)
    if item.bounded:
        if not isinstance(read.value, float):
            return None, read.value, "a bound applies to a number; the case holds text", basis
        shown = "GREAT" if math.isinf(read.value) else _fmt(read.value)
        ok = within(item, read.value)
        note = None if ok else (f"{item.key} {shown} in the case, {_bound(item)} specified: "
                                "looser than the reference")
        return ok, shown, note, basis
    if item.key in (*ONE_WAY, *EXACT_SWITCHES):
        want, got = switch(item.value), switch(read.value)
        if want is None or got is None:
            return None, str(read.value), f"{item.key} is not a switch the reader knows", basis
        ok = (got or not want) if item.key in ONE_WAY else want == got
        note = None if ok else f"{item.key} {read.value} in the case, {item.value} specified"
        return ok, str(read.value), note, basis
    shown = " ".join(str(read.value).split())
    ok = scheme_tokens(item.value, item.key) == scheme_tokens(read.value, item.key)
    note = None if ok else f"{item.key} '{shown}' in the case, '{item.value}' specified"
    return ok, shown, note, basis


# ---------------------------------------------------------------- drafting
def _zero_fields(case: Path) -> list[str]:
    names = set()
    for d in ("0", "0.orig"):
        if (case / d).is_dir():
            for p in (case / d).iterdir():
                name = p.name.removesuffix(".gz")
                if p.is_file() and not name.startswith(".") and not name.endswith(".orig"):
                    names.add(name)
    return sorted(names)


def _field_of(name: str, printed: list[str]) -> str:
    """The field a log's `Solving for <name>` solves: OpenFOAM prints a vector's or a tensor's
    solve one component at a time, `psi.name() + componentNames[cmpt]`
    (`solvers.COMPONENTS`, fvMatrixSolve.C), and looks its solver dictionary up by the field's
    name. `Ux` is `U` (`convergence._openfoam_name`); otherwise a name is a component when the
    log prints at least two components of one type for the same stem (planarContraction's
    `sigmaxx`, `sigmaxy`, ... are `sigma`); else it is its own field."""
    from courant.case.solvers import COMPONENTS
    from courant.verification.convergence import _openfoam_name

    if _openfoam_name(name) != name:
        return _openfoam_name(name)
    for kind_ in ("tensor", "symmTensor", "vector"):
        comps = COMPONENTS[kind_]
        for c in sorted(comps, key=len, reverse=True):
            stem = name[:-len(c)]
            if stem and name.endswith(c) and sum(
                    1 for p in printed if p.startswith(stem) and p[len(stem):] in comps) >= 2:
                return stem
    return name


def solved_fields(case: Path, application_: str | None, log_text: str | None, *,
                  pair: Pair | None) -> list[str]:
    """The fields the reference's solver solves: its log's `Solving for` names
    (`watcher.parser`'s residual line; a component named as its field, `_field_of`); else those
    its application's own equations solve (`courant.case.solvers.solved_fields`, the generated
    v2406 tables, asked with `pair`): each that the tables name outright, and each `0/` field
    they place there."""
    if log_text:
        from courant.watcher.parser import _RE_RESIDUAL

        printed = list(dict.fromkeys(m.group(1) for m in _RE_RESIDUAL.finditer(log_text)))
        named = list(dict.fromkeys(_field_of(n, printed) for n in printed))
        if named:
            return named
    if not application_:
        return []
    from courant.case import solvers

    own = solvers.solved_fields(application_, pair=pair)
    if own is None and solvers.is_known(application_, "next", pair=pair) is None:
        # The pair has no table (APL-8): not known is not "solves nothing", so every field the
        # reference places under `0/` is drafted (the review of T-VER-TABLES, finding 2).
        return _zero_fields(case)
    if own is None:
        return []
    named = [f for f in own.fields if not re.search(r"[{\[]", f)]
    named += [f for f in _zero_fields(case)
              if solvers.residual_kind(application_, f, pair=pair) == solvers.SOLVED]
    return list(dict.fromkeys(named))


def _loops(text: str, application_: str | None, *, pair: Pair | None) -> list[str]:
    """The solution-control dictionaries the reference's solver reads: its own (the generated
    `V2406_MOMENTUM_PREDICTOR` table names it), else every one the reference writes."""
    from courant.case.solvers import _base, momentum_predictor

    loops = momentum_predictor(pair=pair) or {}         # a pair with no table: none named
    if application_ and _base(application_) in loops:
        return [loops[_base(application_)]]
    out = []
    for loop in LOOP_KEYS:
        try:
            if deck.block(text, loop) is not None:
                out.append(loop)
        except deck.KeywordNotEvaluated:
            continue
    return out


def _term_field(term: str) -> str | None:
    """The field a scheme term names last (`grad(U)`, `laplacian(nuEff,U)`, `ddt(rho,U)`)."""
    m = re.fullmatch(r"\w+\((.*)\)", term)
    if m is None:
        return None
    depth, last = 0, 0
    for i, ch in enumerate(m.group(1)):
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            last = i + 1
    return m.group(1)[last:].strip()


def draft_items(case_dir: str | Path, names: set[str], *, macros: bool = True,
                solver: bool = True, whole: bool = True, pair: Pair | None) -> list:
    """The reference's numerics (module docstring), named `numerics <file>/<location>`. `names`:
    the draft's names so far, which these never repeat (each one drafted is added). `pair`: the
    (fork, version) pair the reference was read as (`check.draft_spec`'s one reading of it),
    which every solver lookup here takes, the defaults' included (APL-8)."""
    from courant.case import solvers as tables
    from courant.spec.fingerprint_items import case_log
    from courant.spec.model import SpecItem
    from courant.verification.convergence import _PRESSURE

    case = Path(case_dir)
    items: list = []
    app = application(case, macros)
    known = app is not None and tables.is_known(app, "next", pair=pair)
    fields = solved_fields(case, app, case_log(case), pair=pair)

    def put(path: tuple[str, ...], key: str, *, bound: str | None = None,
            from_default: bool = False) -> Read | None:
        """Draft the value at `path`/`key`: as written; with `from_default`, also when unwritten
        (at its v2406 default, or `DEFAULT_MARK` where that default is not read)."""
        file = CONTROL if not path else FV_SCHEMES if path[0] in SCHEME_SECTIONS else FV_SOLUTION
        name = item_name(file, path, key)
        if name in names:
            return None
        read = resolve(case, _probe(file, path, key), macros=macros, solver=solver,
                       whole=whole, app=app, pair=pair)
        if read.value is None:
            if read.unread and from_default:
                value: dict = {"value": DEFAULT_MARK}
            else:
                return read
        elif not (read.written or from_default):
            return read
        elif bound is not None:
            if not isinstance(read.value, float) or math.isinf(read.value):
                return read
            value = {bound: read.value}
        else:
            value = {"value": str(read.value)}
        names.add(name)
        items.append(SpecItem(name=name, file=file, path=path, key=key, **value))
        return read

    def ordered(key: str) -> str:
        return "max" if key in MAX_KEYS else "min"

    fv_text, _ = _text(case, FV_SOLUTION, macros)
    loops = _loops(fv_text or "", app, pair=pair) if fv_text is not None else []
    if fv_text is not None:
        for field in fields:
            finals = (f"{field}Final",) if "PIMPLE" in loops or (
                "PISO" in loops and field in _PRESSURE) else ()
            for name in (field, *finals):
                for key in SOLVER_KEYS:
                    put(("solvers", name), key, bound=ordered(key), from_default=True)
            general = tables.alpha_controls_general(pair=pair)   # None: not known, drafted
            if field.startswith("alpha.") and app is not None \
                    and (general is None or tables._base(app) in general):
                for key in ALPHA_KEYS:
                    put(("solvers", field), key, bound=None if key in ONE_WAY else "min",
                        from_default=True)
        for loop in loops:
            for key in LOOP_KEYS[loop]:
                put((loop,), key, bound=None if key in ONE_WAY else "min", from_default=True)
        for loop in (lp for lp in loops if lp in ("SIMPLE", "PIMPLE")):
            try:
                scope = deck.block(fv_text, loop)
                controls = deck.block(scope, "residualControl") if scope else None
            except deck.KeywordNotEvaluated:
                continue
            if scope is None:
                continue
            for field in fields:
                try:
                    hit = _control_hit(controls, field) if controls is not None else None
                except (_NotEvaluated, deck.KeywordNotEvaluated):
                    continue
                if hit is None:
                    name = item_name(FV_SOLUTION, (loop, "residualControl"), field)
                    if name not in names:
                        names.add(name)
                        items.append(SpecItem(name=name, file=FV_SOLUTION,
                                              path=(loop, "residualControl"), key=field,
                                              value=NONE_MARK))
                elif hit.block:
                    for key in ("tolerance", "relTol"):
                        put((loop, "residualControl", field), key, bound="max")
                else:
                    put((loop, "residualControl"), field, bound="max")
        for scope_name in RELAX_SCOPES:
            for field in fields:
                if scope_name == "equations" and field in _PRESSURE:
                    continue                    # never equation-relaxed (module docstring)
                for name in (field, f"{field}Final") if "PIMPLE" in loops else (field,):
                    put(("relaxationFactors", scope_name), name, bound="max")

    adjust = resolve(case, _probe(CONTROL, (), "adjustTimeStep", "x"), macros=macros,
                     solver=solver, whole=whole, app=app, pair=pair)
    # None (a pair with no table, APL-8): whether the solver reads adjustTimeStep is not known,
    # which is not "it does not": the reference's own switch and step bounds are drafted, an
    # unwritten one as `default` (the review of T-VER-TABLES, finding 2).
    honours = tables.honours_adjust_time_step(app, "next", pair=pair) if known else known
    if honours is not False:
        put((), "adjustTimeStep", from_default=True)
    adaptive = honours is not False and switch(adjust.value) is True
    if adaptive:
        put((), "maxCo", bound="max", from_default=True)
        alpha_co = tables.max_alpha_co(pair=pair)
        if alpha_co is None or tables._base(app) in alpha_co:
            put((), "maxAlphaCo", bound="max")
        put((), "maxDeltaT", bound="max", from_default=True)
    elif known or switch(adjust.value) is not True:
        put((), "deltaT", bound="max")      # a fixed step; an unread solver's switch on: unknown

    sch_text, _ = _text(case, FV_SCHEMES, macros)
    for section in SCHEME_SECTIONS if sch_text is not None else ():
        try:
            scope = deck.block(sch_text, section)
        except deck.KeywordNotEvaluated:
            continue
        if scope is None:
            continue
        if section == "divSchemes":
            for field in fields:
                put((section,), f"div(phi,{field})")
            continue
        put((section,), "default")
        for token in _tokens(scope):
            if not token.block and not token.quoted and token.text != "default" \
                    and _term_field(token.text) in fields:
                put((section,), token.text)
    return items
