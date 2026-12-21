"""Knowledge Base — curated failure taxonomy with signatures + canonical fixes.

Tech Arch §6: "The KB is organized around a curated taxonomy. Each entry carries a
signature (log/mesh/config patterns), a deterministic test, canonical fixes ordered
by cost, and reference cases. Hand-authored first for quality, then grown from real
runs."

MVP retrieval is **deterministic signature matching**, not embeddings — auditable
and dependency-free, matching the control-plane ethos. Three signals combine:
  * finding_ids   — which checker Findings indicate this entry,
  * log_patterns  — regexes over the raw log,
  * config_predicates — named predicates over CaseConfig.

The ``KnowledgeBase`` is the ``query_kb`` tool the LLM calls, and its matches feed
the Evidence Bundle. An embedding/pgvector retriever can be added behind the same
interface once a real corpus exists (§16), without changing callers.
"""

from __future__ import annotations

import re
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field

from courant.case.config import CaseConfig
from courant.case.schemes import judged_unbounded
from courant.case.viscosity import kinematic
from courant.diagnosis.findings import FindingSet
from courant.taxonomy import EscalationTier, get as taxo_get


class CanonicalFix(BaseModel):
    model_config = ConfigDict(frozen=True)

    description: str
    tier: EscalationTier
    diff_hint: str = ""          # human-readable template of the change


class KBSignature(BaseModel):
    model_config = ConfigDict(frozen=True)

    finding_ids: list[str] = Field(default_factory=list)   # checker finding ids
    log_patterns: list[str] = Field(default_factory=list)  # regexes over raw log
    config_predicates: list[str] = Field(default_factory=list)  # named predicates


class KBEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    code: str                    # taxonomy code
    signature: KBSignature
    canonical_fixes: list[CanonicalFix]
    reference_cases: list[str] = Field(default_factory=list)

    @property
    def title(self) -> str:
        return taxo_get(self.code).title

    @property
    def summary(self) -> str:
        return taxo_get(self.code).summary


class KBMatch(BaseModel):
    code: str
    score: float
    why: list[str]               # human-readable reasons the signature matched
    canonical_fixes: list[CanonicalFix]


def _undamped(factors):
    from courant.diagnosis.checkers import undamped_relaxation  # the one test (T-RELAX-RHO)

    return undamped_relaxation(factors)


# Named config predicates the signatures can reference. Each takes the case and `--checks`
# (GATE-13), so a predicate that restates a checker's question asks it in the checker's mode:
# under `next` the steady test has two answers (`is_steady`, `marches_to_steady_state`; TRD VER-21,
# VER-19), and the ranking must not answer it differently from the checks inside one verdict.
CONFIG_PREDICATES: dict[str, Callable[..., bool]] = {
    # 1.0 and steady-only, matching `SchemeToleranceChecker`. At >= 0.9 with no
    # solver gate this scored `NUM.OVER_RELAXATION` +2.0 on `simpleFoam/pitzDaily`
    # and `interFoam/damBreak` — two unmodified tutorials that ship those values
    # and converge fine. See the checker for the argument. Steady as `scheme.relaxation` asks
    # it, `is_steady(checks)`: a local-time-stepping case is not steady there.
    "relaxation_high": lambda c, checks="default": c.is_steady(checks) and bool(
        _undamped(c.relaxation_factors)),
    # Not marching to a steady state, as `scheme.fixed_dt` asks it: under `next` a
    # local-time-stepping case's step is per cell, set from maxCo, whatever adjustTimeStep says.
    "fixed_dt_no_adaptivity": lambda c, checks="default": (
        c.adjust_timestep is False and not c.marches_to_steady_state(checks)),
    # `CaseConfig.is_laminar`, in the checker's mode (VER-17a: a RAS or LES case whose
    # `turbulence` switch is off, under `next`).
    "laminar": lambda c, checks="default": c.is_laminar(checks),
    # `courant.case.viscosity.kinematic`, `physics.nu`'s own definition, in the checker's mode:
    # v0.5.0's reading under the default, every viscosity the solver reads under `next` (PRE-6).
    "nu_out_of_range": lambda c, checks="default": (
        (v := kinematic(c, checks)) is not None and v.out_of_range),
    # `CaseConfig.overconstrained_patches`, the checker's own definition, in the checker's mode:
    # under `next` the pressure the solver solves, `p_rgh` when the case has it (PRE-5).
    "overconstrained_pu": lambda c, checks="default": bool(c.overconstrained_patches(checks)),
    # Shared with the checker rather than reimplemented. This predicate carried
    # the *original* rule — `"bounded" not in s and "upwind" not in s` — for a
    # full phase after the checker's copy was corrected, so it went on scoring
    # `NUM.UNBOUNDED_SCHEME` +2.0 on every RAS case for `limitedLinear`, a
    # definitionally limited scheme. Nothing noticed, because nothing tested the
    # two implementations against each other. See `courant/case/schemes.py`. In the checker's
    # mode, as `scheme.unbounded_div` reads it (`judged_unbounded`, TRD VER-34 amended).
    "unbounded_div": lambda c, checks="default": bool(judged_unbounded(c, checks)),
}


#: A log pattern that is only plain words, alternatives at the top level: letters, digits, space,
#: `_`, `-`, `:`, `,` and the escaped dot `\\.`. None of these is a regex metacharacter there.
_PLAIN_WORDS = re.compile(r"(?:[A-Za-z0-9 _\-:,]|\\\.)+(?:\|(?:[A-Za-z0-9 _\-:,]|\\\.)+)*")


def plain_words(pattern: str) -> tuple[str, ...] | None:
    """The lowercased words a plain-words log pattern is an alternation of, or None.

    For such a pattern and an ASCII log, `re.search(pattern, log, re.IGNORECASE)` finds a match
    exactly when one word is a substring of `log.lower()`: a search for an alternation matches
    where one of its branches does; every branch is a literal of ASCII characters; and on ASCII
    text IGNORECASE compares two ASCII characters by their ASCII lower case, which is what
    `str.lower` gives (the Unicode-only equivalences, such as the Kelvin sign with `k`, need a
    non-ASCII character in the log). tests/unit/test_perf070.py holds the two equal on every
    committed log."""
    if not _PLAIN_WORDS.fullmatch(pattern):
        return None
    return tuple(w.replace("\\.", ".").lower() for w in pattern.split("|"))


#: T-LOG-LIMIT: how much of a log `words_found` lowercases at once, in characters.
WORD_PIECE = 1 << 20


def words_found(log_text: str, words, *, chunk: int = WORD_PIECE) -> frozenset[str]:
    """The `words` that are substrings of `log_text.lower()`, found by lowercasing one piece of
    about `chunk` characters at a time (`courant.watcher.parser.line_pieces`), never a lowered
    copy of the whole log (T-LOG-LIMIT, GATE-10 as amended 19 Dec 2026). Each piece ends just
    after a "\\n", and no plain word holds one (`_PLAIN_WORDS`), so no word spans two pieces;
    `str.lower` maps one character at a time on the ASCII logs it is asked of (`query`), so each
    piece lowers as it does in the whole."""
    from courant.watcher.parser import line_pieces

    left, found = set(words), set()
    for piece in line_pieces(log_text, chunk):
        if not left:
            break
        low = piece.lower()
        hit = {w for w in left if w in low}
        found |= hit
        left -= hit
    return frozenset(found)


class KnowledgeBase:
    """Deterministic signature-match retrieval over hand-authored entries."""

    # scoring weights per matching signal
    W_FINDING = 3.0
    W_LOG = 2.0
    W_CONFIG = 2.0
    W_SUGGEST = 1.0

    #: How much a matching finding counts, by its severity.
    #:
    #: Every finding used to count 3.0 whatever its severity, which meant *two
    #: INFO findings outranked one CRITICAL*. On a real diverging pisoFoam case
    #: that is exactly what happened: `bounding.k` and `bounding.epsilon` are
    #: INFO and together scored BC.TURB_INLET at 7.0, above NUM.CFL_VIOLATION at
    #: 6.0 — so a Courant blow-up was blamed on the turbulence inlet condition.
    #: Bounding of k and epsilon is a *symptom* of divergence at least as often
    #: as a cause of it, which is exactly what INFO severity records. The scoring
    #: should not discard the judgement the checker already made.
    #:
    #: **Only INFO is demoted, on purpose.** The first attempt also promoted
    #: CRITICAL to 2.0, which is more principled-looking and measurably worse:
    #: `cfl.max` is CRITICAL and a Courant excursion is a common *secondary*
    #: symptom, so doubling it made NUM.CFL_VIOLATION win four cases it should
    #: have lost and cost 13 points of top-1. Demoting INFO alone fixes the real
    #: case and leaves everything that already worked untouched.
    #:
    #: A steeper spread scored better still on The Bench at `info=0.34` — and
    #: that was rejected. Tuning a constant to a knife edge on 15 fixtures
    #: authored against the *old* scoring is fitting the fixtures, not the world,
    #: which is the circularity the real-solver certification exists to escape.
    SEVERITY_WEIGHT = {"critical": 1.0, "warn": 1.0, "info": 0.5}

    def __init__(self, entries: list[KBEntry]):
        self.entries = {e.code: e for e in entries}
        self._compiled = {
            e.code: [re.compile(p, re.I) for p in e.signature.log_patterns]
            for e in entries
        }
        self._words = {
            e.code: [plain_words(p) for p in e.signature.log_patterns]
            for e in entries
        }
        #: Every plain word any log pattern is an alternation of (`words_found`).
        self.log_words = frozenset(w for ws in self._words.values() for t in ws if t for w in t)

    def _log_hit(self, code: str, i: int, log_text: str, lowered: frozenset[str] | None) -> bool:
        """Whether log pattern `i` of `code` matches `log_text` anywhere, as `re.search` with
        IGNORECASE says. A pattern of plain words on an ASCII log is asked as a substring of the
        lowercased log instead, which gives the same answer (`plain_words`) at a fraction of the
        cost on a 10 MB log (perf-070); anything else is the regex."""
        words = self._words[code][i]
        if words is not None and lowered is not None:
            return any(w in lowered for w in words)
        return self._compiled[code][i].search(log_text) is not None

    def query(self, findings: FindingSet | None = None, log_text: str = "",
              config: CaseConfig | None = None, top_k: int = 5,
              checks: str = "default") -> list[KBMatch]:
        """The entries whose signatures match, best first. `checks` is `--checks` (GATE-13),
        for the configuration predicates."""
        finding_ids = findings.ids if findings else set()
        suggested = set((findings.suggested_codes() if findings else []))
        # The plain words in the lowercased log, asked once (`words_found`; T-LOG-LIMIT).
        lowered = (words_found(log_text, self.log_words)
                   if log_text and log_text.isascii() else None)

        matches: list[KBMatch] = []
        for code, entry in self.entries.items():
            score = 0.0
            why: list[str] = []
            sig = entry.signature

            hit_findings = [fid for fid in sig.finding_ids if fid in finding_ids]
            if hit_findings:
                detail = []
                for fid in hit_findings:
                    hit = findings.get(fid) if findings else None
                    severity = hit.severity.value if hit is not None else "warn"
                    weight = self.SEVERITY_WEIGHT.get(severity, 1.0)
                    score += self.W_FINDING * weight
                    detail.append(f"{fid}({severity[:4]}×{weight:g})")
                why.append("findings " + ", ".join(detail))

            for i in range(len(self._compiled[code])):
                if log_text and self._log_hit(code, i, log_text, lowered):
                    score += self.W_LOG
                    why.append(f"log~/{sig.log_patterns[i]}/")

            if config is not None:
                for pred in sig.config_predicates:
                    fn = CONFIG_PREDICATES.get(pred)
                    if fn and fn(config, checks):
                        score += self.W_CONFIG
                        why.append(f"config:{pred}")

            if code in suggested:
                score += self.W_SUGGEST
                why.append("finding-suggested")

            if score > 0:
                matches.append(KBMatch(code=code, score=score, why=why,
                                       canonical_fixes=entry.canonical_fixes))

        matches.sort(key=lambda m: m.score, reverse=True)
        return matches[:top_k]

    def get(self, code: str) -> KBEntry | None:
        return self.entries.get(code)

    def __len__(self) -> int:
        return len(self.entries)
