"""Which OpenFOAM discretisation schemes are bounded, in one place.

This module exists because the question "is this scheme bounded?" was answered
twice in the codebase, and the two answers disagreed.

The original rule was `"bounded" not in scheme and "upwind" not in scheme`, which
is wrong on the most common turbulence scheme OpenFOAM ships:
`div(phi,k) Gauss limitedLinear 1` contains neither word and `limitedLinear` is
*definitionally* a limited scheme. Both of OpenFOAM's turbulent tutorials use it.
The certification run of 30 Jul 2026 found this and it was fixed — in
`courant/diagnosis/checkers.py`. The copy in the knowledge base's
`unbounded_div` config predicate was missed, so the KB kept scoring
`NUM.UNBOUNDED_SCHEME` +2.0 on every RAS case for a scheme that is bounded, and
the next full matrix had that code in the wrong answer of eight of twelve
failing scenarios.

A fact about OpenFOAM with two implementations is a fact with two truth values.
There is now one.
"""

from __future__ import annotations

import re
from collections.abc import Callable

#: OpenFOAM's limited (bounded) surface-interpolation schemes, read from
#: `src/finiteVolume/interpolation/surfaceInterpolation/limitedSchemes` in v2406
#: rather than recalled. Lower-cased for matching.
BOUNDED_SCHEMES = frozenset({
    "limitedlinear", "limitedcubic", "limitedlinear01", "limitedcubic01",
    "vanleer", "vanalbada", "minmod", "muscl", "superbee", "ospre", "umist",
    "quick", "sfcd", "gamma", "limitwith", "limited", "limited01",
    "filteredlinear", "filteredlinear2", "filteredlinear3",
    "upwind", "linearupwind",
    # Courant- and region-blended schemes fall back to upwind where it matters,
    # which is the whole point of them.
    "coblended", "cellcoblended", "localblended", "limiterblended",
    "fixedblended", "blended", "outletstabilised", "lust",
})

#: The explicit keyword, still honoured — `bounded Gauss limitedLinear 1` is how
#: OpenFOAM's own steady tutorials write it.
BOUNDED_KEYWORD = "bounded"

#: `div(phi,<field>)` is convection of a transported quantity. Matching any
#: field rather than a hardcoded three: pisoFoam/RAS/cavity also transports
#: `omega`, `R` and `nuTilda`, and an unbounded scheme on those is just as real.
_RE_CONVECTION = re.compile(r"^div\(\s*phi\s*,", re.IGNORECASE)

_RE_WORDS = re.compile(r"[^a-z0-9]+")


def is_convection_term(term: str) -> bool:
    """Whether this `divSchemes` key discretises transport of a field."""
    return bool(_RE_CONVECTION.match(term.strip()))


#: The multi-variable selection scheme: one limited scheme per field, from a braced dictionary
#: in the value (v2406, src/finiteVolume/interpolation/surfaceInterpolation/multivariateSchemes/
#: multivariateSelectionScheme/multivariateSelectionScheme.C: `schemes_(schemeData)`, then
#: `limitedSurfaceInterpolationScheme<Type>::New(..., schemes_.lookup(field))` for each field).
MULTIVARIATE_SELECTION = "multivariateSelection"

#: The multi-variable independent scheme: one scheme per field from the same kind of braced
#: dictionary, but any surfaceInterpolationScheme, `linear` included (v2406,
#: multivariateSchemes/multivariateIndependentScheme/multivariateIndependentScheme.H:
#: `surfaceInterpolationScheme<Type>::New(..., schemes_.lookup(field.name()))`).
MULTIVARIATE_INDEPENDENT = "multivariateIndependent"

#: The v2406 multi-variable schemes that read a braced dictionary of one scheme per field.
MULTIVARIATE_DICT_SCHEMES = frozenset({MULTIVARIATE_SELECTION, MULTIVARIATE_INDEPENDENT})


def _sub_schemes(scheme: str) -> list[tuple[str, str]] | None:
    """The (field, scheme) entries of a multi-variable scheme written with its block
    (`Gauss multivariateSelection { O2 limitedLinear01 1; h limitedLinear 1; }`, as the case
    reader renders a braced value under TRD VER-34; `multivariateIndependent` the same way); an
    entry with no scheme has an empty string. None when `scheme` is not one."""
    open_, close = scheme.find("{"), scheme.rfind("}")
    if open_ < 0 or close < open_ or not MULTIVARIATE_DICT_SCHEMES & set(scheme[:open_].split()):
        return None
    out = []
    for entry in scheme[open_ + 1:close].split(";"):
        words = entry.split(None, 1)
        if words:
            out.append((words[0], words[1].strip() if len(words) > 1 else ""))
    return out


#: A keyword that is one OpenFOAM word (v2406 `word::valid`: no whitespace, quote, `/`, `;` or
#: brace), not a `$` expansion or a `#` directive.
_PLAIN_KEY = re.compile(r"[^\s\"'/;{}$#][^\s\"'/;{}]*")


def _only_name(key: str) -> str | None:
    """The one name a block keyword can be found by, or None when it may be found by others.

    `schemes_.lookup(field)` is `dictionary::csearch` (`courant.case.wordre.csearch`): first the
    keyword whose text is the name, quoted or not, then the quoted keywords as patterns that must
    match the name in full (`wordRe`). A plain word is found by its own text only. A quoted
    keyword with no regular-expression metacharacter (`"b"`) is too: its pattern matches its text
    and nothing else (`wordre.is_literal`). Any other quoted keyword (`"(b|ha|hau)"`) is a
    pattern that may match a field the solver solves, and anything else (a `$` expansion, a `#`
    directive) may stand for entries not written here: None for both (the review of
    T-BRACED-SOLVED, 18 Dec 2026)."""
    from courant.case import wordre

    if len(key) >= 2 and key[0] == key[-1] == '"':
        inner = key[1:-1]
        return inner if _PLAIN_KEY.fullmatch(inner) and wordre.is_literal(inner) else None
    return key if _PLAIN_KEY.fullmatch(key) else None


def _looked_up(scheme: str, subs: list[tuple[str, str]],
               unsolved: Callable[[str], bool] | None) -> list[tuple[str, str]]:
    """The entries of a `multivariateSelection` block the judged solver can look up (TRD VER-34,
    amended 18 Dec 2026): v2406's multivariateSelectionScheme.C looks up a scheme only for each
    field of the solver's `fieldTable` (`schemes_.lookup(iter()->name())`), so an entry found
    only by one name (`_only_name`) that `unsolved` says the solver never solves is left out. A
    pattern keyword is never left out: the solver may find it for a field it solves. Every entry
    where `unsolved` is None, for `multivariateIndependent` (the requirement names
    `multivariateSelection`), and where no entry would be left: a block that names none of the
    solver's fields is judged whole, as before."""
    if unsolved is None or MULTIVARIATE_SELECTION not in scheme[:scheme.find("{")].split():
        return subs
    kept = []
    for key, s in subs:
        name = _only_name(key)
        if name is None or not unsolved(name):
            kept.append((key, s))
    return kept or subs


def is_bounded_scheme(scheme: str, *, unsolved: Callable[[str], bool] | None = None) -> bool:
    """Whether this discretisation is bounded/limited.

    Word-wise rather than substring: `linear` is a substring of `limitedLinear`,
    so a naive `in` test would call the genuinely unbounded `Gauss linear`
    bounded and miss the real thing.

    A multi-variable scheme written with its block (`multivariateSelection` or
    `multivariateIndependent`, TRD VER-34) is bounded only if it names at least one scheme and
    every scheme it names is: one bounded name in the block must not stand for a `linear` beside
    it, and a `bounded` before it does not bound the schemes inside. Any other value with a
    braced block (`Gauss linear { x upwind; }`) is not known to be bounded: the words in the
    block are not the scheme the solver runs.

    `unsolved` (TRD VER-34, amended 18 Dec 2026), when given, says of a field name whether the
    judged solver is known never to solve it (`never_solves`); a `multivariateSelection` entry of
    such a field is not judged (`_looked_up`).
    """
    subs = _sub_schemes(scheme)
    if subs is not None:
        subs = _looked_up(scheme, subs, unsolved)
        return bool(subs) and all(s and is_bounded_scheme(s) for _, s in subs)
    if "{" in scheme or "}" in scheme:
        return False
    lowered = scheme.lower()
    if BOUNDED_KEYWORD in lowered:
        return True
    return any(word in BOUNDED_SCHEMES for word in _RE_WORDS.split(lowered) if word)


def resolve_macros(div_schemes: dict[str, str], depth: int = 8) -> dict[str, str]:
    """Expand `$name` references, the way OpenFOAM reads the dictionary.

    `simpleFoam/T3A` writes `turbulence bounded Gauss linearUpwind grad;` once, and every
    turbulence term as `div(phi,k) $turbulence;`. Unexpanded, `$turbulence` read as a scheme
    with no bounding in it, and an unmodified tutorial was told its schemes were unbounded.
    That was the first fresh case run, and nothing in the corpus wrote a macro. Only
    same-dictionary references are resolved. An unresolved one is left as written, and
    `is_bounded_scheme` then treats it as not known to be bounded, as before.
    """
    out = dict(div_schemes)
    for _ in range(depth):
        changed = False
        for term, scheme in out.items():
            s = str(scheme).strip()
            if s.startswith("$"):
                ref = s[1:].strip().rstrip(";").strip()
                if ref in out and str(out[ref]).strip() != s:
                    out[term] = out[ref]
                    changed = True
        if not changed:
            break
    return out


def unbounded_convection_schemes(div_schemes: dict[str, str], *,
                                 unsolved: Callable[[str], bool] | None = None) -> dict[str, str]:
    """The convection terms in this case discretised without bounding (macros expanded);
    `unsolved` as `is_bounded_scheme` takes it."""
    resolved = resolve_macros(div_schemes)
    return {term: scheme for term, scheme in resolved.items()
            if is_convection_term(term) and not is_bounded_scheme(scheme, unsolved=unsolved)}


def never_solves(solver: str | None, field: str, checks: str = "default", *, pair,
                 phases=None) -> bool:
    """Whether the tables of `pair` show that `solver` never solves `field` (TRD VER-34, amended
    18 Dec 2026). True only on a positive reading: the solver's table is read
    (`solvers.solved_fields`, in the mode `checks`) and complete (no library leaves it open);
    `solvers.residual_kind` places the name nowhere (not its own field, not a turbulence field,
    not a non-flow family, not a possible specie: `UNKNOWN`); and no field a case-selected
    object can solve (`solvers.selectable_fields`, such as PDRFoam's XiModel `Xi`) matches it.
    False wherever the tables cannot say: no solver, a solver not read, a pair with no table."""
    from courant.case import solvers

    fields = solvers.solved_fields(solver, checks, pair=pair)
    if fields is None or not fields.complete:
        return False
    if solvers.residual_kind(solver, field, pair=pair, phases=phases,
                             checks=checks) != solvers.UNKNOWN:
        return False
    selectable = solvers.selectable_fields(pair=pair)
    if selectable is None:
        return False
    return not any(solvers.names_field(t, field, phases) is not False for t in selectable)


def judged_unbounded(config, checks: str = "default") -> dict[str, str]:
    """The convection terms of `config` (a `CaseConfig`) a check names unbounded, in the mode
    `checks`: the one answer `scheme.unbounded_div`, the knowledge base's `unbounded_div` and
    the bounding checker's suggestion read. Under `case.braced_values` (the switch a braced
    block is read under, TRD VER-34 and its 18 Dec 2026 amendment) a `multivariateSelection`
    entry of a field the configuration's solver never solves on its pair (`never_solves`) is not
    judged; otherwise every entry is, as before."""
    from courant.verify.checks import CASE_BRACED_VALUES, enabled

    div_schemes = getattr(config, "div_schemes", None) or {}
    unsolved = None
    if enabled(CASE_BRACED_VALUES, checks):
        solver = getattr(config, "solver", None)
        pair = getattr(config, "pair", None)
        phases = getattr(config, "phases", None)

        def unsolved(field: str) -> bool:
            return never_solves(solver, field, checks, pair=pair, phases=phases)
    return unbounded_convection_schemes(div_schemes, unsolved=unsolved)
