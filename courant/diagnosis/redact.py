"""The trust boundary (Tech Bible §02).

Courant's central promise to a customer is one sentence:

    **Your mesh, geometry, and solution fields never leave your machine.**

An Evidence Bundle is the only thing that crosses, and this module is what makes
that promise true rather than merely intended. Every bundle passes through
``sanitize()`` on the way out of the agent, and the API re-checks on the way in —
defence in depth, because a patched or old client is exactly the case where a
leak would be silent.

Three classes of leak are handled:

  * **filesystem provenance** — absolute paths carry usernames, project
    codenames, and cluster layout. ``/scratch/acme-turbine-v3/…`` is a
    commercial disclosure even though it is "just a path".
  * **machine identity** — hostnames and usernames.
  * **bulk numeric payloads** — a long float array is how a mesh or a field
    would actually escape: not as a file, but smuggled inside a config value
    or an event payload.

What deliberately *does* cross: solver name, cell count, residual series
(downsampled), checker findings, mesh quality *metrics*, and config keys drawn
from a fixed allowlist.
"""

from __future__ import annotations

import re
from typing import Any, Literal

REDACTED = "<redacted>"

# Fields each bundle section may carry. Allowlists, not pattern-matching:
# there is no regex for "is this string a username or a hostname", so trying to
# *remove* identity is unwinnable. Naming what may cross is winnable.
#
# ``name`` is here deliberately. A case name is the user's own label for their
# own run, shown only to their own org, and the console is unusable without it.
# It is not a leak — but a *path* containing that same word is.
ALLOWED_CASE_SUMMARY_FIELDS: frozenset[str] = frozenset({
    "name", "solver", "cell_count", "proc_count", "key_dicts_digest",
})

# Mesh *metrics* cross; mesh geometry does not. Every field here is a scalar.
ALLOWED_MESH_FIELDS: frozenset[str] = frozenset({
    "max_skewness", "max_non_ortho", "max_aspect_ratio", "min_volume",
    "negative_volumes", "n_cells", "n_faces", "n_points", "checked", "ok",
})

# A bundle field carrying more numbers than this is not a residual series —
# it is a mesh or a solution field trying to cross.
MAX_NUMERIC_SEQUENCE = 512
MAX_STRING_LENGTH = 2_000
MAX_LOG_WINDOW_CHARS = 4_000
#: Enough to cover the run-up to a failure without becoming a log shipper.
MAX_LOG_LINES = 200

# Absolute POSIX paths (two or more segments) and Windows paths.
_ABS_PATH = re.compile(r"(?:[A-Za-z]:)?[\\/](?:[\w.\-@+]+[\\/]){1,}[\w.\-@+]*")
_HOME_PATH = re.compile(r"~[\w.\-]*[\\/][\w.\-\\/]*")
# user@host, common in MPI and scheduler chatter
_USER_AT_HOST = re.compile(r"\b[\w.\-]+@[\w.\-]+\.[A-Za-z]{2,}\b")
# A bare fully-qualified hostname: "gpu-node-47.acme-internal.net". This is a
# blocklist, and blocklists lose — which is why the *structural* defence is the
# solver-line allowlist in `_SOLVER_LINE_PATTERNS`, and this is only the second
# line for the one place that allowlist is deliberately opened (the FATAL error
# block, see `redact_log_window`).
#
# Shaped to miss OpenFOAM's own vocabulary, which is full of dotted tokens:
# two or more dots with a lowercase alphabetic final label, or one dot ending in
# a network TLD. `fvMatrix.C`, `log.simpleFoam`, `0.orig`, and `41.2` all survive;
# `gpu-node-47.acme-internal.net` and `login.hpc.local` do not.
_FQDN = re.compile(
    r"\b(?:[A-Za-z0-9\-]+\.){2,}[a-z]{2,24}\b"
    r"|\b[A-Za-z0-9\-]+\.(?:com|net|org|edu|gov|io|ai|dev|local|internal|lan|cloud)\b"
)
# Anything that looks like a credential, wherever it came from.
_SECRETISH = re.compile(
    r"\b(?:crt_[\w\-]{8,}|sk-[\w\-]{8,}|ghp_[\w]{8,}|AKIA[0-9A-Z]{12,})\b"
)


# Solver-output line shapes. A log window keeps only lines matching one of
# these; everything else — MPI banners, scheduler preamble, shell noise — is
# dropped. Those are precisely where bare hostnames and usernames live, and
# there is no regex for "is this token a username", so the only winnable rule
# is to name what may cross.
_SOLVER_LINE_PATTERNS = (
    re.compile(r"^\s*Time\s*=\s*[\d.eE+\-]+\s*$"),
    re.compile(r"smoothSolver|PCG|PBiCG|GAMG|DICPCG|DILUPBiCG", re.IGNORECASE),
    re.compile(r"Solving for \w+", re.IGNORECASE),
    re.compile(r"Courant Number", re.IGNORECASE),
    re.compile(r"continuity errors", re.IGNORECASE),
    re.compile(r"^\s*bounding \w+", re.IGNORECASE),
    re.compile(r"ExecutionTime|ClockTime"),
    re.compile(r"FOAM FATAL (ERROR|IO ERROR)", re.IGNORECASE),
    re.compile(r"^\s*(-->|#\d+\s)"),                    # FOAM error continuation
    re.compile(r"floating point exception|Segmentation fault", re.IGNORECASE),
    re.compile(r"^\s*(SIMPLE|PIMPLE|PISO) solution converged", re.IGNORECASE),
    re.compile(r"Final residual|Initial residual", re.IGNORECASE),
    re.compile(r"^\s*End\s*$"),
)

#: The allowlist above as one pattern, which `redact_log_lines` asks once per line instead of
#: thirteen times (perf-070). Each pattern keeps its own flags as an inline group, and a search for
#: an alternation finds a match exactly when one of its branches matches somewhere, so this admits
#: exactly the lines `any(p.search(line) for p in _SOLVER_LINE_PATTERNS)` admits; the patterns
#: stay the definition (tests/unit/test_perf070.py holds the two equal).
_SOLVER_LINE = re.compile("|".join(
    f"(?i:{p.pattern})" if p.flags & re.IGNORECASE else f"(?:{p.pattern})"
    for p in _SOLVER_LINE_PATTERNS))

_FATAL_MARKER = re.compile(r"FOAM FATAL (ERROR|IO ERROR)", re.IGNORECASE)
# Bounded: the reason and its provenance, not an unbounded tail of whatever
# followed the crash.
FATAL_BLOCK_LINES = 6


def redact_log_lines(text: str, *, max_lines: int = 200) -> list[dict]:
    """Keep only recognisable solver output, **with its byte offsets**.

    The offsets are the reason this returns structures rather than a string.
    A deterministic Finding records the ``log_offset`` it was established from,
    and the console's promise is that clicking an evidence chip shows *the line
    that produced it*. Filtering the log to a flat string throws away the only
    thing that can connect the two, and "trust me, a line like this existed"
    is not evidence.

    What crosses is still only what the allowlist admits. The offset is a
    number; it discloses nothing on its own.
    """
    if not text:
        return []
    from collections import deque

    from courant.watcher.parser import iter_lines

    # (offset, line) of the lines the allowlist admits. Which lines are admitted does not depend
    # on how a line redacts, so only the tail that is returned is redacted (perf-070): on a 10 MB
    # log that is 200 lines, not 100,000. Only that tail is held (T-LOG-LIMIT, GATE-10 as amended
    # 19 Dec 2026): the lines are read a piece at a time (`iter_lines`) and the last `max_lines`
    # admitted kept in a deque, never a list of every line (4.0 bytes per byte of log at the
    # profile's peak). `max_lines` of 0 or less returns every admitted line, as `kept[-0:]` did.
    kept: deque[tuple[int, str]] | list[tuple[int, str]] = (
        deque(maxlen=max_lines) if max_lines > 0 else [])
    error_block_remaining = 0
    offset = 0
    admitted = _SOLVER_LINE.search

    for line in iter_lines(text, keepends=True):
        start = offset
        offset += len(line.encode())
        stripped = line.rstrip("\n")

        # A FOAM FATAL ERROR is followed by its reason on the next few indented
        # lines ("Maximum number of iterations exceeded"). That is the single
        # most diagnostically valuable text in the whole log and matches no
        # solver pattern, so capture a bounded block after the marker and put
        # it through the ordinary path/identity redaction.
        if _FATAL_MARKER.search(stripped):
            kept.append((start, stripped))
            error_block_remaining = FATAL_BLOCK_LINES
            continue

        if error_block_remaining > 0:
            error_block_remaining -= 1
            if stripped.strip():
                kept.append((start, stripped))
            continue

        if admitted(stripped):
            kept.append((start, stripped))

    # Tail, not head: the lines nearest the failure are the useful ones.
    tail = kept if max_lines > 0 else kept[-max_lines:]
    return [{"offset": at, "text": redact_text(content)} for at, content in tail]


def redact_log_window(text: str, *, max_chars: int = 4_000) -> str:
    """The same filtered log as flat text — what the model is shown.

    The parser has already turned the diagnostically meaningful lines into
    structured Events; what survives here is the human-readable context an
    engineer would want to see quoted in a report — chiefly the FOAM FATAL
    ERROR block, which no Event captures in full.
    """
    return log_window_of(redact_log_lines(text), max_chars=max_chars)


def log_window_of(lines: list[dict], *, max_chars: int = 4_000) -> str:
    """`redact_log_window` from lines `redact_log_lines` already returned, so a caller that
    wants both filters the log once (perf-070)."""
    window = "\n".join(line["text"] for line in lines)
    return window[-max_chars:] if len(window) > max_chars else window


def redact_text(value: str) -> str:
    """Strip filesystem, identity, and credential material from free text.

    Paths collapse to their basename rather than vanishing: ``log.simpleFoam``
    is diagnostically useful, ``/scratch/acme-turbine-v3/`` is a disclosure.
    """
    if not value:
        return value

    text = _SECRETISH.sub(REDACTED, value)
    text = _USER_AT_HOST.sub(REDACTED, text)
    text = _HOME_PATH.sub(lambda m: m.group(0).rsplit("/", 1)[-1] or REDACTED, text)
    text = _ABS_PATH.sub(lambda m: m.group(0).replace("\\", "/").rsplit("/", 1)[-1]
                         or REDACTED, text)
    # Last, so it sees the basenames the path rules just produced rather than
    # whole paths.
    text = _FQDN.sub(REDACTED, text)

    return text[:MAX_STRING_LENGTH]


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def sanitize_value(value: Any, *, key: str | None = None) -> Any:
    """Recursively sanitise one bundle value."""
    if isinstance(value, str):
        return redact_text(value)

    if isinstance(value, dict):
        # A key can be a word of the log: a residual's name (`initial_residuals`), which the case
        # may have chosen (`residual_renames`). Two keys never cross as one (`key_crossings`).
        crossed = key_crossings(value)
        return {(crossed[k] if isinstance(k, str) else k): sanitize_value(v, key=k)
                for k, v in value.items()}

    if isinstance(value, (list, tuple)):
        # A long run of numbers is a field or a mesh, not a diagnostic.
        # Truncate rather than drop, so a residual series stays legible.
        if len(value) > MAX_NUMERIC_SEQUENCE and all(_is_number(v) for v in value):
            return list(value[:MAX_NUMERIC_SEQUENCE])
        return [sanitize_value(v) for v in value[:MAX_NUMERIC_SEQUENCE]]

    return value


# ---------------------------------------------------------------------------
# Residual names (the review of T-SOLVES-LIBRARY, major 1)
# ---------------------------------------------------------------------------
#
# A residual's name is the solver's word where the solver chose it (`p`, `U.air`, `h@air` once
# its region is placed), and the case author's where the case chose it: a function object's
# `field` (scalarTransport's), MPPICFoam's cloud (`-cloud <word>`, printed as `<cloud>:alpha` and
# read under `log.scoped_names`, TRD VER-46). An OpenFOAM `word` may hold dots, so such a name can
# be shaped like a hostname, and it reached the bundle as a key of `residual_series` and of an
# event's `initial_residuals`, where the kept log line it came from crosses through `redact_text`.
# Every residual name crosses as `redact_text` gives it (`node47.acme.internal:alpha` ->
# `<redacted>:alpha`), wherever the bundle carries it, two names never as one (`key_crossings`,
# the re-review's minor C); a name it leaves alone moves no byte.


def _numbered(crossed: str, n: int) -> str:
    """`crossed` told apart as its `n`th: `<redacted>` -> `<redacted>2` (`<redacted>2:alpha`),
    after the last `REDACTED` it holds; `#n` appended when it holds none."""
    at = crossed.rfind(REDACTED)
    if at < 0:
        return f"{crossed}#{n}"
    at += len(REDACTED)
    return f"{crossed[:at]}{n}{crossed[at:]}"


def key_crossings(names) -> dict[str, str]:
    """{name: what crosses for it} for every string of `names`: `redact_text`'s, and never one
    two names share (the re-review of T-SOLVES-LIBRARY, minor C). A name `redact_text` leaves
    alone crosses as itself and keeps its place; each name it changes, in sorted order, takes
    the first of `crossed`, `_numbered(crossed, 2)`, `_numbered(crossed, 3)`, ... that no other
    name crosses as (`node47.acme.internal` and `node48.acme.internal` -> `<redacted>` and
    `<redacted>2`; `h@fluid.zone` and `p_rgh@fluid.zone` likewise), so no series or entry is
    merged into another's key. Deterministic, and what crosses is crossed again as itself."""
    named = [n for n in dict.fromkeys(names) if isinstance(n, str)]
    crossed = {n: redact_text(n) for n in named}
    taken = {n for n in named if crossed[n] == n}
    out = {n: n for n in taken}
    for name in sorted(n for n in named if n not in taken):
        candidate, n = crossed[name], 2
        while candidate in taken:
            candidate, n = _numbered(crossed[name], n), n + 1
        taken.add(candidate)
        out[name] = candidate
    return out


def residual_renames(names) -> dict[str, str]:
    """{name: what crosses for it} for each residual name of `names` that `redact_text` changes,
    two names never crossing as one (`key_crossings`); empty, and nothing is rewritten, when it
    changes none."""
    return {n: c for n, c in key_crossings(names).items() if c != n}


def rename_words(value: Any, renames: dict[str, str]) -> Any:
    """`value` with each name of `renames` written as what crosses for it, in every string and
    every dictionary key, longest name first."""
    if not renames:
        return value
    if isinstance(value, str):
        for raw in sorted(renames, key=len, reverse=True):
            value = value.replace(raw, renames[raw])
        return value
    if isinstance(value, dict):
        return {rename_words(k, renames): rename_words(v, renames) for k, v in value.items()}
    if isinstance(value, list):
        return [rename_words(v, renames) for v in value]
    if isinstance(value, tuple):
        return tuple(rename_words(v, renames) for v in value)
    return value


def _allowlist(section: dict, allowed: frozenset[str]) -> dict:
    """Keep only named fields, sanitising the values that remain."""
    return {
        key: sanitize_value(value, key=key)
        for key, value in (section or {}).items()
        if key in allowed
    }


#: Fields of `CaseConfig` that may cross, and how each is treated.
#:
#: **Scalars and OpenFOAM-vocabulary maps.** Keys here are either fixed
#: (`delta_t`) or drawn from OpenFOAM's own closed grammar — `div(phi,U)` is a
#: term name, `U`/`p`/`".*"` are field names, `nu` is a property name. None of
#: them is customer-authored text.
CONFIG_FIELDS_VERBATIM: frozenset[str] = frozenset({
    "solver", "delta_t", "end_time", "adjust_timestep", "max_co",
    "write_control", "write_interval",
    "ddt_scheme", "div_schemes",
    "relaxation_factors", "relaxation_scopes", "linear_solvers",
    "n_non_orthogonal_correctors", "n_correctors", "n_outer_correctors",
    "residual_control",                 # field name or pattern -> tolerance, like relaxation
    "turbulence_type", "turbulence_model", "turbulence_switch", "transport",
})

#: `boundary` maps **patch name** -> {field: bcType}. Patch names *are*
#: customer-authored — `turbine_blade_root_v3` names a product — so they are
#: replaced with stable pseudonyms while the contents cross intact.
#:
#: Nothing is lost by that. The only questions the server asks of `boundary` are
#: shape questions: does any patch fix both `p` and `U`, is there an inlet with
#: no turbulence specification. `CONFIG_PREDICATES["overconstrained_pu"]` is
#: literally `any(... for f in c.boundary.values())` — it never reads a name.
#: The agent keeps the real names locally, so the finding the engineer reads
#: still says `inlet`.
CONFIG_FIELD_PSEUDONYMISED: str = "boundary"

#: `unreadable` maps a case-relative path (`system/controlDict` — fixed names,
#: not customer text) to a parser message. The message is the risk: a parser is
#: entitled to quote the line it choked on. Truncated hard and run through
#: `redact_text` like any other free text.
CONFIG_FIELD_REASONS: str = "unreadable"

#: `regions` are region names, customer-authored in a multi-region case.
CONFIG_FIELD_REGIONS: str = "regions"


def sanitize_config_view(config: dict, *, places: list[str] | None = None) -> dict:
    """Enforce the trust boundary over the case configuration.

    **This is written in `CaseConfig`'s vocabulary, and that is the whole
    point.** It used to be written in OpenFOAM's camelCase *dictionary* keys —
    `maxCo`, `deltaT`, `divSchemes` — while `config_view` is
    `CaseConfig.model_dump()`, whose keys are the model's snake_case *field*
    names. The intersection of the two was exactly ``{"solver"}``, and only by
    coincidence: "solver" was on the list for `fvSolution`.

    So every Evidence Bundle that crossed the boundary arrived carrying no case
    configuration whatsoever. Not a leak — the opposite, and silent. All four KB
    config predicates were unreachable server-side, and the fix proposer read a
    solver only because `case_summary` carries it separately.

    Nothing caught it because the security suite's fixture writes `config_view`
    in camelCase — a shape the product never produces. The gate certified a
    fixture rather than the artefact. That is the same failure the real-solver
    certification exists to catch, arriving here in the layer we trust most,
    which is why `TestTheBoundaryIsTestedAgainstTheRealArtefact` now runs an
    actual `CaseConfig` through this function.

    `CaseConfig` is itself a closed, curated model — it cannot hold arbitrary
    OpenFOAM content — so it *is* the allowlist for the top level. What still
    needs naming is the content of its free-form maps, whose keys come from the
    customer's case. See the four constants above.

    `places` (T-REGION-KEYS-BUNDLE): the order the bundle's regions are written by
    (`sanitize_bundle`, `_received_places`), so `regions` and a region's dictionary in
    `unreadable` take the places its residual keys do; without it, the configuration's own
    `regions`, in their order.
    """
    out: dict = {}
    if places is None:
        regions = (config or {}).get(CONFIG_FIELD_REGIONS)
        places = [str(r) for r in regions] if isinstance(regions, list) else []
    for key, value in (config or {}).items():
        if key in CONFIG_FIELDS_VERBATIM:
            out[key] = sanitize_value(value, key=key)

        elif key == CONFIG_FIELD_PSEUDONYMISED and isinstance(value, dict):
            # Each patch as `patch_crossings` writes it, the one rule the model's prompt
            # follows too (`place_bundle_patches`), in sorted-name order.
            crossed = boundary_crossings(str(name) for name in value)
            out[key] = {
                crossed[str(name)]: sanitize_value(fields, key=key)
                for name, fields in sorted(value.items())
            }

        elif key == CONFIG_FIELD_REASONS and isinstance(value, dict):
            # A region's dictionary is named by its directory (`system/<region>/fvSolution`,
            # T-MULTI-REGION): the region's name is the case author's word, so it crosses as
            # its place, as the regions themselves do below (`config.region_place_path`).
            out[key] = {
                _place_path(places, path): redact_text(str(reason))[:MAX_REASON_LENGTH]
                for path, reason in value.items()
                if _is_case_relative(path)
            }

        elif key == CONFIG_FIELD_REGIONS and isinstance(value, list):
            # How many regions there are is the diagnostic ("this is a
            # multi-region case"); what they are called is not. Pseudonyms
            # rather than a bare count, so the value keeps `CaseConfig`'s shape
            # and the server can rebuild the model from what it received.
            lookup = _Placer(places).lookup
            out[key] = [lookup.get(str(r), "a region") for r in value]

    return out


#: A parser message may quote the line it choked on. Short enough to carry the
#: location and the exception type, short enough not to carry a dictionary.
MAX_REASON_LENGTH = 120


def _is_case_relative(path: Any) -> bool | Literal[""]:
    """Whether this is one of the case-relative names the reader produces (truthy or falsy;
    an empty name gives "").

    `system/controlDict`, `constant/transportProperties`. An absolute path or a
    traversal is not something the reader emits, so its presence means something
    else wrote this field and it does not cross.
    """
    return (isinstance(path, str) and path
            and not path.startswith(("/", "\\", "~"))
            and ".." not in path and ":" not in path)


# ---------------------------------------------------------------------------
# Regions (T-REGION-KEYS-BUNDLE, SEC-6)
# ---------------------------------------------------------------------------
#
# A multi-region case's region names are the case author's words (`bottomAir`, or a product's
# name), and a multi-region log carries them where the bundle's allowlists let solver output
# through: VER-20's residual keys (`h@air`, `LogParser(regions=True)`) in `residual_series`, the
# event window and a finding's field and detail; the kept log lines (`Solving for fluid region
# air`, `Region: air Courant Number ...`, foamMultiRun's `air   smoothSolver: ...`); the
# bundle's own `config_view` (`regions`, a region's dictionary path). Each crosses as its place,
# `region1`, `region2`, ..., named by the one helper the case reader and `sanitize_config_view`
# use (`courant.case.config.region_pseudonym`).
#
# The case reader already writes its own words by place (`U@region1`, `system/region2/fvSchemes`
# in a finding; T-MULTI-REGION), so a place is never mapped again where the reader wrote it: a
# case author's name that looks like a place (`regions (fluid (region0) solid (region1))`) would
# otherwise turn the fluid's `@region1` into the solid's (the review of 56f4cd7, major 1). Words
# that came from the log alone (`_LOG_SECTIONS`, the findings of `checkers.LOG_CHECKERS`) carry
# raw names only, and every name is mapped there; elsewhere a name shaped like a place is left
# as the reader wrote it.

#: A place, as `region_pseudonym` writes one.
_PLACE = re.compile(r"region([1-9]\d*)")
#: Of a finding, the fields that are text about the run (its id, checker and codes are fixed).
_FINDING_TEXT = ("title", "detail", "field", "location")
#: At most this many regions are given a place; any name past them crosses as "a region"
#: (`region_pseudonym` of a name not listed), so a received bundle cannot make the work grow
#: with the places it names.
MAX_PLACES = MAX_NUMERIC_SEQUENCE
_ALNUM_RUN = re.compile(r"[A-Za-z0-9]+")
#: A place not yet given to a name (`_received_places`): no path segment or word is it.
_FREE = "\x00"


def region_places(regions=(), log_text: str | None = "", keys=()) -> list[str]:
    """The regions of a run in the order their places are given (`region_pseudonym(places,
    name)`): the regions `constant/regionProperties` names, in its order, when the case reader
    read it (`CaseConfig.regions`, `case.regions`), so a residual key's place is the one the case
    reader's own keys give the region (`U@region1`); then every other region the log names, in
    the order the log first names it (`watcher.parser.log_regions`: a region header, a `Region:
    <name> Courant Number` line, foamMultiRun's prefix); then any other region a residual key in
    `keys` carries (`h@air`), in their order. When no `regionProperties` was read (a log verified
    alone, a case under the default) the log's own order of first appearance gives every place:
    deterministic, and possibly not the order `regionProperties` would have given."""
    from courant.watcher.parser import REGION_SEPARATOR, log_regions

    listed = [str(r) for r in regions or ()]
    seen = set(listed)
    out = list(listed)
    keyed = (str(k).rpartition(REGION_SEPARATOR)[2] for k in keys or ()
             if REGION_SEPARATOR in str(k))
    for name in (*log_regions(log_text), *keyed):
        if name and name not in seen and not any(c.isspace() for c in name):
            seen.add(name)
            out.append(name)
    return out


def _is_place(name: str) -> bool:
    return _PLACE.fullmatch(name) is not None


class _Words:
    """Each name of `lookup` written as `lookup[name]`, in a string: wherever it stands as a word
    (not inside a longer run of letters and digits: `h@air`, `system/air/fvSolution`,
    `air_to_plate` all map, `airfoil` does not), found by one linear scan of the string's
    letter-and-digit runs and a dictionary, whatever the number of names. The regions'
    (`_Placer`) and the patches' (`place_bundle_patches`) one way to write a name in text."""

    def __init__(self, lookup: dict[str, str]):
        self.lookup = {n: w for n, w in lookup.items() if n}
        #: name by its first run of letters and digits: (name, characters before that run),
        #: longest name first.
        self.index: dict[str, list[tuple[str, int]]] = {}
        for name in sorted(self.lookup, key=len, reverse=True):
            run = _ALNUM_RUN.search(name)
            if run is not None:
                self.index.setdefault(run.group(0), []).append((name, run.start()))

    def text(self, s: str) -> str:
        if not self.lookup or not s:
            return s
        return self._words(s)

    def _words(self, s: str) -> str:
        out, last = [], 0
        for m in _ALNUM_RUN.finditer(s):
            if m.start() < last:
                continue
            for name, lead in self.index.get(m.group(0), ()):
                start, end = m.start() - lead, m.start() - lead + len(name)
                if (start >= last and s.startswith(name, start)
                        and not (start and _is_word_char(s[start - 1]))
                        and not (end < len(s) and _is_word_char(s[end]))):
                    out += [s[last:start], self.lookup[name]]
                    last = end
                    break
        return "".join([*out, s[last:]])

    def walk(self, v: Any) -> Any:
        if isinstance(v, str):
            return self.text(v)
        if isinstance(v, dict):
            return {(self.text(k) if isinstance(k, str) else k): self.walk(x)
                    for k, x in v.items()}
        if isinstance(v, list):
            return [self.walk(x) for x in v]
        if isinstance(v, tuple):
            return tuple(self.walk(x) for x in v)
        return v


class _Placer(_Words):
    """Each name of `places` written as its place, in a string, as `_Words` writes a name. A
    region header keeps its kind word (`Solving for solid region solid` -> `Solving for solid
    region region2`). `places_only`: leave a name shaped like a place as it is (text the case
    reader wrote by place)."""

    def __init__(self, places: list[str], *, places_only: bool = False):
        from courant.case.config import region_pseudonym

        listed = list(places[:MAX_PLACES])
        lookup: dict[str, str] = {}
        for name in listed:
            if name and name != _FREE and name not in lookup:
                lookup[name] = region_pseudonym(listed, name)
        for name in places[MAX_PLACES:]:
            if name:
                lookup.setdefault(name, region_pseudonym((), name))
        if places_only:
            lookup = {n: p for n, p in lookup.items() if not _is_place(n)}
        super().__init__(lookup)

    def text(self, s: str) -> str:
        if not self.lookup or not s:
            return s
        from courant.watcher.parser import _RE_REGION

        out = []
        for line in s.splitlines(keepends=True):
            m = _RE_REGION.match(line)
            if m and m.group(1) in self.lookup:
                out.append(line[:m.start(1)] + self.lookup[m.group(1)] + line[m.end(1):])
            else:
                out.append(self._words(line))
        return "".join(out)


def _is_word_char(c: str) -> bool:
    return c.isascii() and c.isalnum()


def _place_path(places: list[str], path: str) -> str:
    """A case-relative path with each segment naming a region written as its place:
    `config.region_place_path`, and "a region" for a name past `MAX_PLACES`."""
    from courant.case.config import region_place_path, region_pseudonym

    out = region_place_path(places[:MAX_PLACES], path)
    over = set(places[MAX_PLACES:])
    return "/".join(region_pseudonym((), s) if s in over else s
                    for s in out.split("/")) if over else out


def _place_config(view: dict, places: list[str], every: _Placer, unplaced: _Placer) -> dict:
    """`config_view` with only the case author's raw words placed: `regions`, the `unreadable`
    paths (`_place_path`) and the raw part of a key the case reader wrote by place (a patch's
    name in `inlet@region1`); the reader's `@regionN` suffixes as it wrote them; any other word
    shaped like a place left alone."""
    from courant.watcher.parser import REGION_SEPARATOR

    def key(k):
        if not isinstance(k, str):
            return k
        base, at, suffix = k.rpartition(REGION_SEPARATOR)
        if at and (_is_place(suffix) or suffix == "a region"):
            return every.text(base) + at + suffix
        return unplaced.text(k)

    def walk(v):
        if isinstance(v, str):
            return unplaced.text(v)
        if isinstance(v, dict):
            return {key(k): walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v

    out = {}
    for k, v in view.items():
        if k == CONFIG_FIELD_REGIONS and isinstance(v, list):
            out[k] = [every.lookup.get(r, r) if isinstance(r, str) else r for r in v]
        elif k == CONFIG_FIELD_REASONS and isinstance(v, dict):
            out[k] = {(_place_path(places, p) if isinstance(p, str) else p): walk(x)
                      for p, x in v.items()}
        else:
            out[k] = walk(v)
    return out


#: The sections of a bundle whose words all came from the log (residual keys, events, lines).
_LOG_SECTIONS = ("residual_series", "log_window")


def place_bundle_regions(bundle: dict, places: list[str], *, config: bool = True) -> dict:
    """An Evidence Bundle (as a dictionary) with each region of `places` written as its place
    wherever the run's own words reach it: the residual series' keys, the event window's
    payloads, the kept log lines and window, a finding's text, a prior attempt, and (`config`)
    `config_view` (`_place_config`). Words the case reader wrote by place stay as it wrote them:
    a finding of a checker that reads the configuration, and the configuration's keyed entries,
    are placed only where a name is not shaped like a place. Ids, codes, numbers and the case's
    name are left as they are."""
    if not places:
        return dict(bundle)
    from courant.diagnosis.checkers import LOG_CHECKERS

    every, unplaced = _Placer(places), _Placer(places, places_only=True)
    out = dict(bundle)
    for key in _LOG_SECTIONS:
        if key in out:
            out[key] = every.walk(out[key])

    def each(key, fields, placer):
        if isinstance(out.get(key), list):
            out[key] = [{**x, **{f: placer(x)(x[f]) for f in fields if f in x}}
                        if isinstance(x, dict) else x for x in out[key]]

    each("event_window", ("payload",), lambda x: every.walk)
    each("log_lines", ("text",), lambda x: every.walk)
    each("prior_attempts", ("diff", "outcome"), lambda x: every.walk)
    each("det_findings", _FINDING_TEXT,
         lambda x: every.walk if x.get("checker") in LOG_CHECKERS else unplaced.walk)
    if config and isinstance(out.get("config_view"), dict):
        out["config_view"] = _place_config(out["config_view"], places, every, unplaced)
    return out


# ---------------------------------------------------------------------------
# Patch names (pre-1.1.0; found in the review of T-SOLVES-LIBRARY)
# ---------------------------------------------------------------------------
#
# A patch's name is the case author's word (`turbine_blade_root_v3`; an OpenFOAM `word` may hold
# dots and hyphens, so `gpu-node-47.acme-internal.net` is one). The cloud's copy of `boundary` has
# named each patch `patch1`, `patch2`, ... in sorted-name order since 0.5.0
# (`sanitize_config_view`), but the model's prompt is the bundle `assemble_bundle` builds, which
# carried the names as the case wrote them: `boundary`'s keys, a finding's text
# (`bc.overconstrained`) and `mesh_quality`'s `zero_area_patches`. One rule names a patch in both
# (`patch_crossings`); a key the case reader wrote by place (`inlet@region1`) keeps its place
# (`boundary_crossings`).

#: A patch as `patch_crossings` writes one.
_PATCH = re.compile(r"patch[1-9]\d*")
#: Of a finding, the fields that may name a patch (its `field` is a field's name).
_PATCH_FINDING_TEXT = ("title", "detail", "location")


def patch_crossings(names) -> dict[str, str]:
    """{patch name: what crosses for it} for every string of `names`: `patch1`, `patch2`, ... in
    sorted-name order, as the cloud has always numbered them, never one two names share. A name
    already written so (`patch7`) crosses as itself, so what crosses is crossed again as itself
    (the agent sanitises and the API sanitises again); every other name takes the lowest number
    no name holds. Deterministic, whatever order the names come in."""
    named = sorted({n for n in names if isinstance(n, str)})
    out = {n: n for n in named if _PATCH.fullmatch(n)}
    taken = set(out)
    k = 0
    for name in named:
        if name in taken:
            continue
        k += 1
        while f"patch{k}" in taken:
            k += 1
        out[name] = f"patch{k}"
    return out


def _patch_split(key: str) -> tuple[str, str]:
    """(the patch's name, the place the case reader wrote after it: `@region1`, `@a region`, or
    "") of a `boundary` key (`_place_config` reads the same suffix)."""
    from courant.watcher.parser import REGION_SEPARATOR

    base, at, suffix = key.rpartition(REGION_SEPARATOR)
    if at and (_is_place(suffix) or suffix == "a region"):
        return base, at + suffix
    return key, ""


def boundary_crossings(keys) -> dict[str, str]:
    """{`boundary` key: what crosses for it}: its patch as `patch_crossings` writes it, then the
    place the case reader wrote after it (`turbine_root@region1` -> `patch1@region1`). A
    pseudonym holds no `@`, so two keys never cross as one."""
    split = {k: _patch_split(k) for k in keys if isinstance(k, str)}
    crossed = patch_crossings(base for base, _ in split.values())
    return {k: crossed[base] + at for k, (base, at) in split.items()}


def _strings(v: Any, words: _Words) -> Any:
    """`v` with every string in it (not a dictionary's key) written by `words`."""
    if isinstance(v, str):
        return words.text(v)
    if isinstance(v, dict):
        return {k: _strings(x, words) for k, x in v.items()}
    if isinstance(v, list):
        return [_strings(x, words) for x in v]
    if isinstance(v, tuple):
        return tuple(_strings(x, words) for x in v)
    return v


def place_bundle_patches(bundle: dict) -> dict:
    """A dumped Evidence Bundle with each patch written as what crosses for it (`patch_crossings`
    over the patches `config_view`'s `boundary` and `mesh_quality`'s `zero_area_patches` name):
    `boundary`'s keys, in the order read, each keeping the place its reader wrote
    (`boundary_crossings`); `zero_area_patches`; and the name wherever it stands as a word in a
    finding's text, the event window, the kept log lines and window, a prior attempt, and the
    configuration's `unreadable` reasons and `unread_keys`. `bundle` itself when every patch
    crosses as itself."""
    view = bundle.get("config_view")
    view = view if isinstance(view, dict) else None
    boundary = (view or {}).get(CONFIG_FIELD_PSEUDONYMISED)
    boundary = boundary if isinstance(boundary, dict) else None
    mesh = bundle.get("mesh_quality")
    empty = mesh.get("zero_area_patches") if isinstance(mesh, dict) else None
    empty = list(empty) if isinstance(empty, (list, tuple)) else None
    split = {k: _patch_split(k) for k in boundary or {} if isinstance(k, str)}
    crossed = patch_crossings([*(base for base, _ in split.values()), *(empty or ())])
    renames = {n: c for n, c in crossed.items() if n != c}
    if not renames:
        return bundle
    words = _Words(renames)
    out = dict(bundle)
    if view is not None:
        placed = dict(view)
        if boundary is not None:
            placed[CONFIG_FIELD_PSEUDONYMISED] = {
                (crossed[split[k][0]] + split[k][1] if k in split else k): fields
                for k, fields in boundary.items()}
        for key in (CONFIG_FIELD_REASONS, "unread_keys"):
            if isinstance(placed.get(key), dict):
                placed[key] = _strings(placed[key], words)
        out["config_view"] = placed
    if empty is not None and isinstance(mesh, dict):
        out["mesh_quality"] = {**mesh, "zero_area_patches": [
            crossed[p] if isinstance(p, str) else p for p in empty]}
    if "log_window" in out:
        out["log_window"] = _strings(out["log_window"], words)

    def each(key, fields):
        if isinstance(out.get(key), list):
            out[key] = [{**x, **{f: _strings(x[f], words) for f in fields if f in x}}
                        if isinstance(x, dict) else x for x in out[key]]

    each("event_window", ("payload",))
    each("log_lines", ("text",))
    each("prior_attempts", ("diff", "outcome"))
    each("det_findings", _PATCH_FINDING_TEXT)
    return out


def _received_places(bundle: dict) -> list[str]:
    """The places a received bundle's regions are written by (`sanitize_bundle`), from the bundle
    as the boundary caps it: its configuration's `regions` (the first `MAX_PLACES`), the regions
    its kept log lines name, the regions in its residual keys and events and a finding's field
    (`region_places`). A name already written as a place keeps it while it is within the names'
    count (a bundle this client assembled is so written, and sanitising it again changes
    nothing); the others take the free places, lowest first, in their order; a `regionK` past
    the count is an ordinary name. Names past `MAX_PLACES` take none."""
    from courant.watcher.parser import REGION_SEPARATOR

    regions = (bundle.get("config_view") or {}).get(CONFIG_FIELD_REGIONS)
    regions = [r for r in regions[:MAX_PLACES] if isinstance(r, str)] \
        if isinstance(regions, list) else []
    lines = [str(x.get("text", "")) for x in bundle.get("log_lines") or [] if isinstance(x, dict)]
    log = "\n".join([*lines, str(bundle.get("log_window") or "")])
    # Any key a received bundle holds, None included; only the strings are read below.
    keys: dict[Any, None] = dict.fromkeys(bundle.get("residual_series") or {})
    for event in bundle.get("event_window") or []:
        payload = event.get("payload") if isinstance(event, dict) else None
        if isinstance(payload, dict):
            keys[payload.get("field")] = None
            for part in payload.values():
                if isinstance(part, dict):
                    keys.update(dict.fromkeys(k for k in part if REGION_SEPARATOR in str(k)))
    keys.update(dict.fromkeys(f.get("field") for f in bundle.get("det_findings") or []
                              if isinstance(f, dict)))
    names = region_places(regions, log, [k for k in keys if isinstance(k, str)])
    count = min(len(names), MAX_PLACES)
    slots = [_FREE] * count
    for name in names:
        m = _PLACE.fullmatch(name)
        if m and len(m.group(1)) <= len(str(count)) and int(m.group(1)) <= count:
            slots[int(m.group(1)) - 1] = name
    fixed = set(slots)
    free = iter([i for i, s in enumerate(slots) if s == _FREE])
    over = []
    for name in names:
        if name in fixed:
            continue
        at = next(free, None)
        if at is None:
            over.append(name)
        else:
            slots[at] = name
    return slots + over


def sanitize_bundle(bundle: dict) -> dict:
    """Enforce the trust boundary over a serialised Evidence Bundle.

    Takes and returns a plain dict so it can run on the agent (before send) and
    in the API (on receive) without either side importing the other's models.
    """
    clean = dict(bundle)

    # Section allowlists rather than pattern scrubbing: a bare hostname
    # ("gpu-node-47.acme-internal.net") or a bare username ("shivanshu") in an
    # unexpected field cannot be recognised by regex, so the only safe rule is
    # to name what may cross and drop everything else.
    clean["case_summary"] = _allowlist(
        bundle.get("case_summary") or {}, ALLOWED_CASE_SUMMARY_FIELDS
    )
    if bundle.get("mesh_quality") is not None:
        clean["mesh_quality"] = _allowlist(
            bundle["mesh_quality"], ALLOWED_MESH_FIELDS
        )

    # Events are structured, but payloads can carry a raw log line.
    window = clean.get("event_window") or []
    clean["event_window"] = [sanitize_value(e) for e in window[:200]]

    # Residual series: downsample rather than drop — the shape is the evidence.
    series = clean.get("residual_series") or {}
    # Its keys are residual names, which the case may have chosen (`residual_renames`); two
    # never cross as one (`key_crossings`).
    crossed = key_crossings(str(field) for field in series)
    clean["residual_series"] = {
        crossed[str(field)]: [float(x) for x in values[:MAX_NUMERIC_SEQUENCE]]
        for field, values in series.items()
        if isinstance(values, (list, tuple))
    }
    clean["residual_iterations"] = [
        float(x) for x in (clean.get("residual_iterations") or [])[:MAX_NUMERIC_SEQUENCE]
    ]

    clean["det_findings"] = [sanitize_value(f) for f in (clean.get("det_findings") or [])]
    clean["prior_attempts"] = [
        sanitize_value(a) for a in (clean.get("prior_attempts") or [])
    ]

    if isinstance(clean.get("log_window"), str):
        clean["log_window"] = redact_log_window(
            clean["log_window"], max_chars=MAX_LOG_WINDOW_CHARS
        )

    # Already-sanitised lines pass through the same allowlist again rather than
    # being trusted: this function runs on the agent *and* on the API, and the
    # second pass is the one that has to assume the first never happened.
    if isinstance(clean.get("log_lines"), list):
        clean["log_lines"] = [
            {"offset": int(line.get("offset", 0)),
             "text": redact_text(str(line.get("text", "")))}
            for line in clean["log_lines"][:MAX_LOG_LINES]
            if isinstance(line, dict)
        ]

    # Last, over what the rules above let through: a region crosses as its place (SEC-6,
    # T-REGION-KEYS-BUNDLE). A bundle this client assembled is already so written
    # (`assemble_bundle`); one from a client that did not write them is, here. The places are
    # read from the capped sections, and the configuration's `regions` and `unreadable` take
    # the same ones (the review of 56f4cd7, minor 3).
    config = bundle.get("config_view") or {}
    places = _received_places({**clean, "config_view": config})
    clean["config_view"] = sanitize_config_view(config, places=places)
    return place_bundle_regions(clean, places, config=False)


# ---------------------------------------------------------------------------
# Verification — used by the release-gate test and by the API on receive
# ---------------------------------------------------------------------------


def find_leaks(payload: Any, canaries: list[str]) -> list[str]:
    """Return the canary strings that appear anywhere in ``payload``.

    Case-insensitive: a Windows path or a shouted hostname is the same leak.
    """
    haystack = _flatten(payload).lower()
    return [c for c in canaries if c and c.lower() in haystack]


def _flatten(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(f"{k} {_flatten(v)}" for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return " ".join(_flatten(v) for v in value)
    return str(value)


def assert_no_absolute_paths(payload: Any) -> list[str]:
    """Absolute paths that survived sanitisation. Empty means clean."""
    text = _flatten(payload)
    return [m.group(0) for m in _ABS_PATH.finditer(text)
            if m.group(0).count("/") >= 2 or "\\" in m.group(0)]
