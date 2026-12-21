"""The Evidence Bundle — what the LLM actually sees (Tech Arch §3.3).

"The single most important data contract. The LLM never sees a raw 50,000-line log —
it sees a compact, reproducible bundle assembled deterministically on each event."

Because assembly is deterministic, the same failure always produces the same bundle,
making diagnoses reproducible and the eval harness meaningful. Token budget target
< 8k via downsampling (residual series) and digesting (config, event window).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import cast

from pydantic import BaseModel, ConfigDict, Field

from courant.case.config import CaseConfig
from courant.case.mesh import MeshQuality
from courant.diagnosis.findings import Finding, FindingSet
from courant.diagnosis.kb import KBMatch, KnowledgeBase
from courant.events import Event, EventKind, ResidualPayload

MAX_EVENT_WINDOW = 30
MAX_RESIDUAL_POINTS = 40


class CaseSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    solver: str | None = None
    cell_count: int | None = None
    key_dicts_digest: str = ""            # short deterministic hash of config_view


class PriorAttempt(BaseModel):
    model_config = ConfigDict(frozen=True)

    diff: str
    outcome: str                          # e.g. "still diverged", "converged"


class EvidenceBundle(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: str
    case_summary: CaseSummary
    config_view: dict = Field(default_factory=dict)
    mesh_quality: dict | None = None
    event_window: list[dict] = Field(default_factory=list)
    residual_series: dict[str, list[float]] = Field(default_factory=dict)
    residual_iterations: list[float] = Field(default_factory=list)
    prior_attempts: list[PriorAttempt] = Field(default_factory=list)
    det_findings: list[Finding] = Field(default_factory=list)
    kb_matches: list[KBMatch] = Field(default_factory=list)
    #: Allowlisted solver lines with their byte offsets. Not shown to the model
    #: (``log_window`` is the flat view it reads) — these exist so the console
    #: can resolve a Finding's ``log_offset`` back to the line that produced it,
    #: which is the difference between evidence and an assertion.
    log_lines: list[dict] = Field(default_factory=list)
    log_window: str = ""

    def to_llm_json(self) -> str:
        """Compact JSON the model is prompted with."""
        return json.dumps(self.model_dump(mode="json"), separators=(",", ":"))

    def approx_tokens(self) -> int:
        """Rough token estimate (~4 chars/token) for budget checks."""
        return len(self.to_llm_json()) // 4


def _downsample(values: Sequence[float], max_points: int) -> list[int]:
    """Indices of an evenly-strided sample that always includes first and last."""
    n = len(values)
    if n <= max_points:
        return list(range(n))
    stride = n / max_points
    idx = sorted({int(i * stride) for i in range(max_points)} | {0, n - 1})
    return idx


def _extract_residual_series(events: list[Event]) -> tuple[dict[str, list[float]], list[float]]:
    residual_events = [e for e in events if e.kind is EventKind.RESIDUAL]
    if not residual_events:
        return {}, []
    # Event's validator ties kind to payload type, so a RESIDUAL event carries a ResidualPayload.
    payloads = [cast(ResidualPayload, e.payload) for e in residual_events]
    # x-axis: iteration index (fallback to running count)
    xs_full = [
        (p.iteration if p.iteration is not None else i)
        for i, p in enumerate(payloads)
    ]
    idx = _downsample(xs_full, MAX_RESIDUAL_POINTS)
    fields: dict[str, list[float]] = {}
    for i in idx:
        for name in payloads[i].initial_residuals:
            fields.setdefault(name, [])
    # fill aligned series (NaN-safe: use None where missing -> filtered to float where present)
    series: dict[str, list[float]] = {name: [] for name in fields}
    for i in idx:
        res = payloads[i].initial_residuals
        for name, values in series.items():
            v = res.get(name)
            values.append(float(v) if v is not None else float("nan"))
    return series, [float(xs_full[i]) for i in idx]


def _event_window(events: list[Event]) -> list[dict]:
    window = events[-MAX_EVENT_WINDOW:]
    out = []
    for e in window:
        out.append({
            "seq": e.seq,
            "kind": e.kind.value,
            "severity": e.severity.value,
            "ts_sim": e.ts_sim,
            "payload": e.payload.model_dump(mode="json", exclude_none=True,
                                            exclude={"kind"}),
        })
    return out


def _config_view(config: CaseConfig | None) -> dict:
    if config is None:
        return {}
    # curated, non-empty subset. `unread_values` quotes what the case wrote (TRD VER-3b) and stays
    # on this machine: the bundle is what a model and the cloud are sent. `phases` lists the case
    # author's phase names only so that a finding can name a phase by its place in it
    # (`config.phase_pseudonym`); it stays here too.
    d = config.model_dump(mode="json", exclude_none=True, exclude={"unread_values", "phases"})
    return {k: v for k, v in d.items() if v not in ({}, [], None)}


def _digest(config_view: dict) -> str:
    """The short deterministic hash of a configuration view (`CaseSummary.key_dicts_digest`)."""
    return hashlib.sha256(json.dumps(config_view, sort_keys=True).encode()).hexdigest()[:12]


def assemble_bundle(
    run_id: str,
    events: list[Event],
    findings: FindingSet,
    kb: KnowledgeBase,
    config: CaseConfig | None = None,
    mesh: MeshQuality | None = None,
    log_text: str = "",
    cell_count: int | None = None,
    prior_attempts: list[PriorAttempt] | None = None,
    checks: str = "default",
) -> EvidenceBundle:
    """Deterministically assemble the Evidence Bundle from run artifacts. `checks` is
    `--checks` (GATE-13), for the knowledge base's configuration predicates."""
    config_view = _config_view(config)

    series, iters = _extract_residual_series(events)
    kb_matches = kb.query(findings=findings, log_text=log_text, config=config, top_k=5,
                          checks=checks)

    from courant.diagnosis.redact import (
        log_window_of,
        place_bundle_patches,
        place_bundle_regions,
        redact_log_lines,
        region_places,
        rename_words,
        residual_renames,
    )

    # the log is filtered once; the window is `redact_log_window` of the same lines (perf-070)
    log_lines = redact_log_lines(log_text)
    bundle = EvidenceBundle(
        run_id=run_id,
        log_lines=log_lines,
        log_window=log_window_of(log_lines),
        case_summary=CaseSummary(
            solver=config.solver if config else None,
            cell_count=cell_count or (mesh.n_cells if mesh else None),
            key_dicts_digest=_digest(config_view),
        ),
        config_view=config_view,
        mesh_quality=(mesh.model_dump(mode="json", exclude_none=True) if mesh else None),
        event_window=_event_window(events),
        residual_series=series,
        residual_iterations=iters,
        prior_attempts=prior_attempts or [],
        det_findings=list(findings),
        kb_matches=kb_matches,
    )
    # SEC-6 (T-REGION-KEYS-BUNDLE): a multi-region run's regions are the case author's words,
    # and its log carries them into the residual keys (`h@air`), the event window, a finding and
    # the kept log lines. The bundle is what a model and the cloud are sent, so each region is
    # written as its place: `regionProperties`' order when the case reader read it, else the
    # order the log first names them (`redact.region_places`). The findings the verdict reports
    # are not these copies, and keep the case's words.
    places = region_places(config.regions if config is not None else (), log_text,
                           list(series))
    sent = place_bundle_regions(bundle.model_dump(), places) if places else bundle.model_dump()
    # A field's name may be the case author's word (a function object's `field`, MPPICFoam's
    # cloud in `<cloud>:alpha`), so it crosses as `redact_text` gives it, as the kept log line it
    # came from does, two names never as one (`redact.key_crossings`): in the series' keys, the
    # event window, a finding (the review of T-SOLVES-LIBRARY, major 1), and the configuration's
    # maps keyed by field (its re-review, major A). After the regions are placed, so `h@region1`
    # keeps its field and its place. A name `redact_text` leaves alone is left alone.
    renames = residual_renames(sorted(_field_names(sent), key=str))
    if renames:
        for key in ("residual_series", "event_window", "config_view"):
            sent[key] = rename_words(sent[key], renames)
        sent["det_findings"] = [{**f, **{k: rename_words(f.get(k), renames)
                                         for k in _FINDING_WORDS if k in f}}
                                for f in sent["det_findings"]]
    # A patch's name is the case author's word too (`turbine_blade_root_v3`, or one shaped like a
    # host): it crosses as the one pseudonym the cloud's copy gives it (`redact.patch_crossings`,
    # `patch1`, `patch2`, ... in sorted-name order), in `boundary`'s keys (each keeping the place
    # its reader wrote), the patches the mesh names and a finding's text (pre-1.1.0; found in the
    # review of T-SOLVES-LIBRARY). Last, so a region inside a patch's name is already placed.
    patched = place_bundle_patches(sent)
    if not places and not renames and patched is sent:
        return bundle
    sent = patched
    # the digest is of the configuration that is sent, so it holds no region's name, no patch's
    # and no name renamed above
    sent["case_summary"]["key_dicts_digest"] = _digest(sent["config_view"])
    return EvidenceBundle.model_validate(sent)


#: A finding's fields that may quote a field's name (`assemble_bundle`).
_FINDING_WORDS = ("title", "detail", "field", "location")
#: `config_view`'s maps keyed by a field's name (`CaseConfig`): what fvSolution solves, relaxes
#: and stops on.
_FIELD_KEYED = ("linear_solvers", "relaxation_factors", "relaxation_scopes",
                "relaxation_equations")


def _field_names(sent: dict) -> set:
    """The names of fields a dumped bundle carries where the case may have chosen them: the
    residual series' keys, each event's residual keys and `field`, each finding's `field`, and the
    configuration's field-keyed maps (`_FIELD_KEYED`, each linear solver's `field`, each
    `residual_control` loop's keys, each patch's fields in `boundary`)."""
    names = set(sent.get("residual_series") or {})
    for event in sent.get("event_window") or []:
        for key, part in (event.get("payload") or {}).items():
            if isinstance(part, dict):
                names.update(part)
            elif key == "field":
                names.add(part)
    names.update(f.get("field") for f in sent.get("det_findings") or [] if f.get("field"))
    view = sent.get("config_view") or {}
    for key in _FIELD_KEYED:
        if isinstance(view.get(key), dict):
            names.update(view[key])
    for spec in (view.get("linear_solvers") or {}).values():
        if isinstance(spec, dict) and spec.get("field"):
            names.add(spec["field"])
    for group in ("residual_control", "boundary"):
        for part in (view.get(group) or {}).values():
            if isinstance(part, dict):
                names.update(part)
    return names
