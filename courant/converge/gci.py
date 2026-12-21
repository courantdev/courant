"""Grid convergence from a mesh family (TRD CONV-16): Celik et al.'s (2008) procedure.

Index 1 is the finest mesh. Members are sorted by representative cell size h ascending before
any formula is applied, whatever order they were given in, and r_21 = h_2/h_1, r_32 = h_3/h_2
(Celik Step 3). With four or more members the three finest are used and the rest reported.

    eps_21 = phi_2 - phi_1        eps_32 = phi_3 - phi_2        s = sign(eps_32 / eps_21)
    q(p)   = ln((r_21^p - s) / (r_32^p - s))                     Celik eq. (3b)
    p      = |ln|eps_32 / eps_21| + q(p)| / ln r_21              eq. (3a), fixed-point iteration
    phi_ext^21  = (r_21^p phi_1 - phi_2) / (r_21^p - 1)          eq. (4)
    e_a^21      = |(phi_1 - phi_2) / phi_1|                      eq. (5)
    e_ext^21    = |(phi_ext^21 - phi_1) / phi_ext^21|            eq. (6)
    GCI_fine^21 = Fs e_a^21 / (r_21^p - 1)                        eq. (7), Fs = 1.25

The asymptotic-range ratio is the NASA GRC tutorial's A = GCI^32 / (r_21^p GCI_fine^21), about 1
in the asymptotic range. The arithmetic here reads no file and no clock; `family.py` reads runs.

This never judges a run. A study is `ASSESSED` or `NOT_ASSESSABLE`, each with its reason.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

CONVENTION = "index 1 is the finest mesh"
METHOD = "Celik, Ghia, Roache & Freitas (2008), J. Fluids Eng. 130(7) 078001"
ASSESSED = "ASSESSED"
NOT_ASSESSABLE = "NOT_ASSESSABLE"

#: Celik eq. (7) hard-codes 1.25 for three or more grids.
FS_LICENSED = 1.25
#: Roache's factor for a weaker licence (NASA GRC: two grids); used here when r <= 1.3 or the
#: observed order leaves the band around a stated formal order.
FS_CAUTIOUS = 3.0
#: Celik Step 2: r above 1.3 is desirable ("based on experience, and not on formal derivation").
R_RECOMMENDED = 1.3
#: Courant's floor: at or below it the ratio of differences is dominated by round-off, so the
#: family is not a refinement study (spec-m2 M2-11).
R_FLOOR = 1.1
#: A in [0.90, 1.10] reads as in the asymptotic range (spec-m2 M2-32).
ASYMPTOTIC_BAND = (0.90, 1.10)
#: With a formal order p_f, the observed p is in band when 0.5 <= p <= 1.25 p_f (spec-m2 M2-25).
ORDER_BAND = (0.5, 1.25)
#: Domain volumes agree when within this fraction of the finest member's (spec-m2 M2-7d).
VOLUME_TOL = 1e-3
#: A difference at or below this times the largest |phi| is round-off (spec-m2 M2-46b).
ETA = 1e-12
#: A finest-pair difference at or below this times the largest |phi| is computed, and its ratio
#: is round-off-sensitive (spec-m2 M2-46c): the factor is raised.
SMALL_DIFFERENCE = 1e-6
#: |phi_1| below this times the values' range: the relative measures are dominated by the small
#: denominator (spec-m2 M2-46e); the absolute index leads and the factor is raised.
NEAR_ZERO = 1e-3
#: An uneven sequence (spec-m2 M2-46j): r_21 and r_32 differ by more than this factor, or either
#: is outside UNEVEN_RANGE. Computed; the factor is raised.
UNEVEN_FACTOR = 2.0
UNEVEN_RANGE = (1.0, 8.0)
TOL = 1e-10
MAX_ITER = 100


@dataclass(frozen=True)
class Order:
    p: float | None
    iterations: int
    relax: float
    outcome: str                         # converged | not_converged | domain_error


def _iterate(term: float, s: float, r21: float, r32: float, relax: float) -> Order:
    lnr21 = math.log(r21)
    p = term / lnr21                     # Celik: "initial guess equal to the first term"
    for k in range(MAX_ITER):
        try:
            a, b = r21 ** p - s, r32 ** p - s
        except OverflowError:            # p ran away: the iteration diverges, never a traceback
            return Order(None, k + 1, relax, "not_converged")
        if a <= 0.0 or b <= 0.0 or not (math.isfinite(a) and math.isfinite(b)):
            return Order(None, k + 1, relax, "domain_error")
        p_new = abs(term + math.log(a / b)) / lnr21
        p_new = p + relax * (p_new - p)
        if abs(p_new - p) <= TOL * max(1.0, abs(p)):
            return Order(p_new, k + 1, relax, "converged")
        p = p_new
    return Order(None, MAX_ITER, relax, "not_converged")


def observed_order(eps21: float, eps32: float, r21: float, r32: float) -> Order:
    """Celik eq. (3) by fixed-point iteration from the first term; retried once with relaxation
    0.5 when it does not converge (spec-m2 M2-23). `p` is None when neither attempt converges."""
    ratio = eps32 / eps21
    s = math.copysign(1.0, ratio)
    term = math.log(abs(ratio))
    first = _iterate(term, s, r21, r32, 1.0)
    return first if first.outcome == "converged" else _iterate(term, s, r21, r32, 0.5)


def _no(reason: str, **data) -> dict:
    return {"status": NOT_ASSESSABLE, "reason": reason, **data}


def estimate(h: Sequence[float], phi: Sequence[float], *,
             formal_order: float | None = None) -> dict:
    """Celik's three-grid procedure on one quantity: `h[i]` and `phi[i]` are one member's cell
    size and value, in any order. Never raises on numbers; a case the procedure cannot answer is
    `NOT_ASSESSABLE` with its reason, and no order or index is given."""
    pairs = sorted(zip(h, phi), key=lambda x: x[0])
    base = {"convention": CONVENTION, "method": METHOD, "n_members": len(pairs),
            "h": [x[0] for x in pairs], "phi": [x[1] for x in pairs]}
    if len(pairs) < 3:
        return _no("fewer than three meshes", **base)
    if not all(math.isfinite(a) and math.isfinite(b) for a, b in pairs):
        return _no("a size or a value is not finite", **base)
    (h1, f1), (h2, f2), (h3, f3) = pairs[:3]
    base["members_used"] = [1, 2, 3]
    if h1 <= 0.0 or not h1 < h2 < h3:
        return _no("the meshes are not distinct", **base)
    r21, r32 = h2 / h1, h3 / h2
    base.update(r_21=r21, r_32=r32)
    if min(r21, r32) <= R_FLOOR:
        return _no(f"a refinement ratio is at or below {R_FLOOR}", **base)
    if f1 * f3 < 0.0:
        return _no("the quantity changes sign under refinement (finest and coarsest differ in "
                   "sign): it has not converged in a sense a relative error can state "
                   "(spec-m2 M2-46f)", regime="sign_change", **base)
    eps21, eps32 = f2 - f1, f3 - f2
    scale = max(abs(f1), abs(f2), abs(f3))
    if abs(eps21) <= ETA * scale or abs(eps32) <= ETA * scale:
        return _no("the value changed by no more than round-off between meshes: an exact "
                   "solution or oscillatory convergence, which three meshes cannot tell apart",
                   **base)
    big_r = eps21 / eps32
    base["R"] = big_r
    if big_r >= 1.0:
        return _no("the differences grow under refinement (monotonic divergence)",
                   regime="monotonic_divergence", **base)
    if big_r <= -1.0:
        return _no("the differences grow under refinement (oscillatory divergence)",
                   regime="oscillatory_divergence", **base)
    regime = "monotonic_convergence" if big_r > 0.0 else "oscillatory_convergence"
    order = observed_order(eps21, eps32, r21, r32)
    base.update(regime=regime, order={"iterations": order.iterations, "relax": order.relax,
                                      "outcome": order.outcome})
    if order.p is None:
        return _no("the observed order's fixed-point iteration did not converge", **base)
    p = order.p
    if p <= 0.0:
        return _no("the observed order is not positive", p=p, **base)
    rp21, rp32 = r21 ** p, r32 ** p
    e_a = abs((f1 - f2) / f1) if f1 else None
    e_a32 = abs((f2 - f3) / f2) if f2 else None
    # A = GCI^32 / (r_21^p GCI_fine^21): the factor of safety cancels, so A is known before it.
    a_ratio = ((e_a32 / (rp32 - 1.0)) / (rp21 * e_a / (rp21 - 1.0))
               if e_a and e_a32 is not None else None)
    asymptotic = None if a_ratio is None else ASYMPTOTIC_BAND[0] <= a_ratio <= ASYMPTOTIC_BAND[1]
    lo, hi = min(f1, f2, f3), max(f1, f2, f3)
    reasons = []
    if min(r21, r32) <= R_RECOMMENDED:
        reasons.append(f"a refinement ratio is at or below {R_RECOMMENDED} (Celik Step 2)")
    if formal_order is not None and not (
            ORDER_BAND[0] <= p <= ORDER_BAND[1] * formal_order):
        reasons.append(f"the observed order is outside [{ORDER_BAND[0]}, "
                       f"{ORDER_BAND[1]} x {formal_order!r}]")
    if asymptotic is False:
        reasons.append(f"not in the asymptotic range: A is outside [{ASYMPTOTIC_BAND[0]}, "
                       f"{ASYMPTOTIC_BAND[1]}] (spec-m2 M2-33)")
    if abs(eps21) <= SMALL_DIFFERENCE * scale:
        reasons.append(f"the finest pair differs by at most {SMALL_DIFFERENCE} of the values: "
                       "the ratio of differences is round-off-sensitive (spec-m2 M2-46c)")
    near_zero = f1 != 0.0 and abs(f1) < NEAR_ZERO * (hi - lo)
    if near_zero:
        reasons.append(f"the finest value is below {NEAR_ZERO} of the values' range: the "
                       "relative measures are dominated by it (spec-m2 M2-46e)")
    if (max(r21, r32) / min(r21, r32) > UNEVEN_FACTOR
            or not all(UNEVEN_RANGE[0] <= r <= UNEVEN_RANGE[1] for r in (r21, r32))):
        reasons.append(f"an uneven sequence: r_21 and r_32 differ by more than a factor of "
                       f"{UNEVEN_FACTOR}, or one is outside [{UNEVEN_RANGE[0]}, "
                       f"{UNEVEN_RANGE[1]}] (spec-m2 M2-46j)")
    fs = FS_CAUTIOUS if reasons else FS_LICENSED
    phi_ext = (rp21 * f1 - f2) / (rp21 - 1.0)
    abs21 = fs * abs(f1 - f2) / (rp21 - 1.0)
    e_ext = abs((phi_ext - f1) / phi_ext) if phi_ext else None
    gci21 = fs * e_a / (rp21 - 1.0) if e_a is not None else None
    gci32 = fs * e_a32 / (rp32 - 1.0) if e_a32 is not None else None
    notes = []
    if regime == "oscillatory_convergence":
        notes.append("oscillatory convergence: the differences change sign (Celik Step 3)")
    if asymptotic is False:
        notes.append("not in the asymptotic range: A is outside "
                     f"[{ASYMPTOTIC_BAND[0]}, {ASYMPTOTIC_BAND[1]}], so the extrapolated value "
                     "rests on an assumption the data does not support; the error band is "
                     f"reported with the larger factor of safety, {FS_CAUTIOUS}")
    if f1 == 0.0:
        notes.append("the finest value is zero: only the absolute index is given")
    elif near_zero:
        notes.append("the finest value is near zero: read the absolute index first")
    return {**base, "status": ASSESSED, "reason": None, "p": p,
            "formal_order": formal_order, "phi_ext_21": phi_ext, "e_a_21": e_a,
            "e_ext_21": e_ext, "gci_fine_21": gci21, "gci_32": gci32,
            "gci_absolute_21": abs21, "asymptotic_ratio": a_ratio, "asymptotic": asymptotic,
            "oscillation_bound": (0.5 * (hi - lo) / abs(f1) if f1 else None)
            if regime == "oscillatory_convergence" else None,
            "factor_of_safety": fs, "factor_of_safety_reasons": reasons, "notes": notes}


# ------------------------------------------------------------------ the study
@dataclass(frozen=True)
class Member:
    """One run of the family, as read (`family.read_member`) or given."""
    label: str
    n_cells: int | None
    total_volume: float | None = None
    directions: int | None = None        # solved directions, D in h = (V/N)^(1/D)
    topology: tuple[tuple[str, str], ...] | None = None    # (patch, type), sorted
    quantities: Mapping[str, float] = field(default_factory=dict)
    sources: Mapping[str, str] = field(default_factory=dict)
    #: Why `directions` is None, when the reader knows (a wedge mesh, say).
    directions_why: str | None = None
    #: A named quantity that was not read on this run, and why.
    unread: Mapping[str, str] = field(default_factory=dict)
    #: The set-up the runs must share (spec-m2 M2-7a to M2-7c): `SETUP` key to a comparable
    #: value, None where it was not read. None (the default) when no set-up was read at all.
    setup: Mapping[str, object] | None = None


#: The set-up a family's runs must share, beyond the mesh (spec-m2 M2-7a, M2-7b, M2-7c).
SETUP = ("solver", "turbulence model", "fvSchemes", "boundary condition types")


def _not_systematic(members: Sequence[Member]) -> list[str]:
    why = []
    if len(members) < 3:
        why.append(f"a family needs three or more runs; {len(members)} given")
    for m in members:
        if not m.n_cells:
            why.append(f"{m.label}: the cell count was not read")
        if m.directions is None:
            why.append(f"{m.label}: {m.directions_why or 'the solution directions were not read'}")
        if m.topology is None:
            why.append(f"{m.label}: the patches were not read")
    if why:
        return why
    if len({m.directions for m in members}) > 1:
        why.append("the runs solve different numbers of directions")
    if len({m.topology for m in members}) > 1:
        why.append("the runs' patch names or types differ")
    for key in SETUP:
        values = [(m.setup or {}).get(key) for m in members]
        if all(v is not None for v in values) and len(set(values)) > 1:
            why.append(f"the runs differ in {key} (spec-m2 M2-7)")
    if len({m.n_cells for m in members}) < len(members):
        why.append("two runs have the same cell count")
    vols = [m.total_volume for m in members]
    if all(v is not None for v in vols):
        ref = max(vols, key=abs)
        if ref and max(abs(v - ref) for v in vols) > VOLUME_TOL * abs(ref):
            why.append(f"the domain volumes differ by more than {VOLUME_TOL} of the largest")
    return why


def _not_compared(members: Sequence[Member]) -> list[str]:
    """The set-up keys not compared because some run's was not read (spec-m2 M2-7h: what is not
    checked is never claimed as checked)."""
    out = []
    for key in SETUP:
        unread = [m.label for m in members if (m.setup or {}).get(key) is None]
        if unread:
            out.append(f"{key}: not read on {', '.join(unread)}, so not compared")
    return out


def sizes(members: Sequence[Member]) -> tuple[list[float], str]:
    """h per member, and its basis: (V/N)^(1/D) when every volume is known, else (1/N)^(1/D),
    whose ratios are the cell-count ratios (V cancels when it is the same on every member)."""
    if all(m.total_volume for m in members):
        return [(m.total_volume / m.n_cells) ** (1.0 / m.directions) for m in members], \
            "domain_volume"
    return [(1.0 / m.n_cells) ** (1.0 / m.directions) for m in members], "cell_count"


def assess_study(members: Sequence[Member], quantities: Sequence[str], *,
                 formal_order: float | None = None) -> dict:
    """The family's systematic checks, then `estimate` on each named quantity. `NOT_ASSESSABLE`
    when the family is not systematic or no quantity could be estimated; never a run verdict."""
    out: dict = {"schema": "courant.gci/1", "convention": CONVENTION, "method": METHOD,
                 "judges_runs": False, "quantities": {}}
    why = _not_systematic(members)
    if not why:
        h, basis = sizes(members)
        order = sorted(range(len(members)), key=lambda i: h[i])
        ratios = [h[order[k + 1]] / h[order[k]] for k in range(len(order) - 1)]
        out["h_basis"] = basis
        out["members"] = [{"index": k + 1, "label": members[i].label,
                           "n_cells": members[i].n_cells, "h": h[i],
                           "total_volume": members[i].total_volume}
                          for k, i in enumerate(order)]
        out["refinement_ratios"] = ratios
        if any(r <= R_FLOOR for r in ratios):
            why.append(f"a refinement ratio between consecutive runs is at or below {R_FLOOR}")
    out["not_systematic"] = why
    out["not_compared"] = _not_compared(members)
    if why:
        out["status"], out["reason"] = NOT_ASSESSABLE, "the family is not systematic"
        for q in quantities:
            out["quantities"][q] = _no("the family is not systematic")
        return out
    for q in quantities:
        missing = [m.label + (f" ({m.unread[q]})" if q in m.unread else "")
                   for m in members if q not in m.quantities]
        if missing:
            out["quantities"][q] = _no(f"the quantity was not read on {', '.join(missing)}")
            continue
        out["quantities"][q] = estimate(h, [m.quantities[q] for m in members],
                                        formal_order=formal_order)
    assessed = any(v["status"] == ASSESSED for v in out["quantities"].values())
    out["status"] = ASSESSED if assessed else NOT_ASSESSABLE
    out["reason"] = None if assessed else "no named quantity could be estimated"
    return out
