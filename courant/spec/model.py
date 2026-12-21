"""The task specification, `courant.spec/1` (PRD 2.0 P2-SPEC-1).

A specification names the values a task asked for and where each lives in the case:

    {
      "schema": "courant.spec/1",
      "task": "pitzDaily, inlet 10 m/s, k-epsilon",
      "items": [
        {"name": "inlet velocity", "file": "0/U", "patch": "inlet", "value": [10, 0, 0], "units": "m/s"},
        {"name": "nu", "file": "constant/transportProperties", "key": "nu", "value": 1e-05},
        {"name": "turbulence model", "file": "constant/turbulenceProperties",
         "path": ["RAS"], "key": "RASModel", "value": "kEpsilon", "modelling_choice": true},
        {"name": "geometry", "file": "constant/triSurface/body.stl", "sha256": "…"}
      ]
    }

Each item has exactly one locator: `patch` (a boundary value; `key` defaults to `value`),
`key` (an entry, inside the blocks named by `path`), `blocks: "cells"` (the cell counts of
every `hex` block in a blockMeshDict), `sha256` (the whole file's hash) or `fingerprint` (a
fact of the case's fingerprint, `courant.spec.fingerprint_items.SPEC_FACTS`, its value in words:
TRD APL-11). Values are compared at a relative tolerance (default 1%; directions to 1°);
cell counts, hashes and fingerprint facts exactly. An item marked `modelling_choice` is binding like any other: if the specification
names it, the case must match it.

A specification is locked by its file's SHA-256 before the run (`courant spec hash`); a
verdict records the hash, and a specification that no longer matches the locked hash makes
the verdict `NOT_ASSESSABLE` (P2-SPEC-3).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

SPEC_SCHEMA = "courant.spec/1"
DEFAULT_REL_TOL = 0.01
DEFAULT_ANGLE_TOL_DEG = 1.0


class SpecError(ValueError):
    """The specification could not be read or is not valid `courant.spec/1`."""


class SpecItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    file: str = Field(min_length=1)
    patch: str | None = None
    key: str | None = None
    path: tuple[str, ...] = ()
    blocks: Literal["cells"] | None = None
    sha256: str | None = None
    #: TRD APL-11: a fact of the case's fingerprint (`fingerprint_items.SPEC_FACTS`), read by
    #: `courant.case.fingerprint.read_kind`, not by the deck reader; `value` is its
    #: words (`courant.spec.fingerprint_items.fact_text`), compared exactly, under
    #: `--checks next` (`spec.fingerprint`). `file` names where the fact is declared.
    fingerprint: str | None = None
    value: float | tuple[float, ...] | str | None = None
    units: str | None = None
    #: OpenFOAM dimension set, 5 or 7 exponents; checked when the case writes one.
    dimensions: tuple[float, ...] | None = None
    rel_tol: float | None = Field(default=None, ge=0)
    abs_tol: float | None = Field(default=None, ge=0)
    angle_tol_deg: float | None = Field(default=None, ge=0)
    #: SPEC-12: a bound instead of a value, in the item's units (for `blocks: "cells"`, the
    #: total cell count). A value outside it is a nonconformance (VER-5.7). A bound that cannot
    #: be met (`min` above `max`) is not a schema error: it is an impossible specification
    #: (SPEC-9), judged `insufficient`.
    min: float | None = None
    max: float | None = None
    modelling_choice: bool = False

    @model_validator(mode="after")
    def _one_locator(self) -> SpecItem:
        kinds = [k for k, on in (("patch", self.patch is not None),
                                 ("key", self.key is not None and self.patch is None),
                                 ("blocks", self.blocks is not None),
                                 ("sha256", self.sha256 is not None),
                                 ("fingerprint", self.fingerprint is not None)) if on]
        if len(kinds) != 1:
            raise ValueError(f"item '{self.name}': give exactly one of patch, key, blocks, "
                             f"sha256 or fingerprint (got {', '.join(kinds) or 'none'})")
        if self.fingerprint is not None:
            from courant.spec.fingerprint_items import SPEC_FACTS

            if self.fingerprint not in SPEC_FACTS:
                raise ValueError(f"item '{self.name}': fingerprint is one of "
                                 f"{', '.join(SPEC_FACTS)}, not {self.fingerprint!r}")
            if self.path or self.bounded or not isinstance(self.value, str):
                raise ValueError(f"item '{self.name}': a fingerprint item takes its value in "
                                 "words (a string), and no path or bound")
        if self.path and self.patch is not None:
            raise ValueError(f"item '{self.name}': 'path' applies to a key, not a patch")
        if self.bounded:
            if self.value is not None:
                raise ValueError(f"item '{self.name}': give a value or a bound (min, max), "
                                 "not both")
            if self.sha256 is not None:
                raise ValueError(f"item '{self.name}': a sha256 item takes no bound")
        elif self.sha256 is None and self.value is None:
            raise ValueError(f"item '{self.name}': a value is required (or a bound: min, max)")
        if self.sha256 is not None and self.value is not None:
            raise ValueError(f"item '{self.name}': a sha256 item takes no value")
        if Path(self.file).is_absolute() or ".." in Path(self.file).parts:
            raise ValueError(f"item '{self.name}': file must be relative to the case and "
                             "inside it")
        return self

    @property
    def bounded(self) -> bool:
        """SPEC-12: the item states a bound instead of a value."""
        return self.min is not None or self.max is not None

    @property
    def exact(self) -> bool:
        return self.blocks is not None or self.sha256 is not None or self.fingerprint is not None

    @property
    def location(self) -> str:
        if self.patch is not None:
            return f"boundaryField/{self.patch}/{self.key or 'value'}"
        if self.blocks is not None:
            return "blocks: total hex cells" if self.bounded else "blocks: hex cell counts"
        if self.sha256 is not None:
            return "file SHA-256"
        if self.fingerprint is not None:
            return f"fingerprint: {self.fingerprint}"
        return "/".join([*self.path, self.key or ""])


class Provenance(BaseModel):
    """SPEC-7: where a specification came from. It lives inside the hashed content, so nobody
    can change it after the lock without changing the hash.

    A specification whose provenance names `extracted_by` without `confirmed_by` is never
    binding, whatever the lock says: it is judged on basis `validity+extracted-spec`, where a
    mismatch can only lower a verdict to `insufficient` (VER-5.12).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    #: The tool that drafted it from a task in words, e.g. "courant spec extract 0.9.0".
    extracted_by: str | None = None
    #: The model id the door answered with, and the UTC date of the extraction.
    model: str | None = None
    date: str | None = None
    #: The person who reviewed it (`courant spec confirm --by NAME`), and when.
    confirmed_by: str | None = None
    confirmed_date: str | None = None

    @property
    def extracted_unconfirmed(self) -> bool:
        return bool(self.extracted_by) and not self.confirmed_by


#: SPEC-14: what a quantity of interest is. It names the quantity; how it is read is its locator's.
QoiKind = Literal["force", "force_coefficient", "wall_shear", "skin_friction", "profile",
                  "mass_flow"]


class QoiUncertainty(BaseModel):
    """SPEC-14: the parts of ASME V&V 20's validation uncertainty, in the quantity's units (after
    `scale`), as the specification's author states them. Each part is a standard uncertainty (one
    standard deviation), as V&V 20 defines u_num, u_input and u_D; u_val = sqrt(u_num^2 +
    u_input^2 + u_D^2), and the comparison holds when |E| <= k u_val, `k` the coverage factor the
    author states (V&V 20's expanded uncertainty; k = 2 covers about 95% of a normal E). No part
    and no `k` has a default: one not stated is not taken as zero, nor as 1, and the quantity is
    then not compared on its uncertainty."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    numerical: float | None = Field(default=None, ge=0)        # u_num
    input: float | None = Field(default=None, ge=0)            # u_input
    reference: float | None = Field(default=None, ge=0)        # u_D
    k: float | None = Field(default=None, gt=0)                # the coverage factor

    @property
    def missing(self) -> tuple[str, ...]:
        names = (("numerical", "u_num"), ("input", "u_input"), ("reference", "u_D"), ("k", "k"))
        return tuple(short for name, short in names if getattr(self, name) is None)


class QoiProfile(BaseModel):
    """SPEC-14: a sampled line or surface the run wrote, `postProcessing/<function>/<time>/<file>`
    at the run's last time step (the log's, `as_run.Run.last_time`), its whitespace columns `x`
    (the coordinate) and `y` (the value), counted from 0. The columns are the
    specification's to state: a set writer's raw file has no header."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    function: str = Field(min_length=1)
    file: str = Field(min_length=1)
    x: int = Field(ge=0)
    y: int = Field(ge=0)

    @model_validator(mode="after")
    def _plain(self) -> QoiProfile:
        for part in (self.function, self.file):
            if part in (".", "..") or "/" in part or "\\" in part:
                raise ValueError(f"a profile's function and file are each one path part, "
                                 f"not {part!r}")
        if self.x == self.y:
            raise ValueError("a profile's x and y are different columns")
        return self


class QoiItem(BaseModel):
    """SPEC-14: a quantity of interest, its declared reference and how it is read.

    Exactly one locator: `monitor`, a column of a function object's table under `postProcessing/`
    named as `courant.converge.series.discover` names it (`<function>/<file stem>:<column>`, e.g.
    `forceCoeffs1/coefficient:Cd`, `outlet/surfaceFieldValue:sum(phi)`), its last row or the mean
    of its last `window` rows; or `profile`, a sampled set (`QoiProfile`), compared at each
    reference point. S = `scale` x the value read (Cf = 2 tau_w / U_inf^2: scale = 2 / U_inf^2).
    A tolerance is stated: a band (`rel_tol`, `abs_tol`: |E| <= max(abs_tol, rel_tol |D|)), V&V
    20's `uncertainty` (|E| <= k u_val), or both, when both must hold. No default: the tolerance is
    the author's. Every number is finite (`allow_inf_nan=False`): JSON readers take NaN and
    Infinity, and a NaN reference compares false with everything, so it would pass any run."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    name: str = Field(min_length=1)
    kind: QoiKind
    monitor: str | None = None
    statistic: Literal["last", "mean"] = "last"
    window: int | None = Field(default=None, ge=1)
    profile: QoiProfile | None = None
    scale: float = 1.0
    value: float | None = None
    reference: tuple[tuple[float, float], ...] | None = None
    rel_tol: float | None = Field(default=None, ge=0)
    abs_tol: float | None = Field(default=None, ge=0)
    uncertainty: QoiUncertainty | None = None
    #: Where the reference value comes from (a paper, a data set, an analytic solution).
    source: str = Field(min_length=1)
    #: The model variant the reference holds for, when it holds for one.
    model: str | None = None

    @model_validator(mode="after")
    def _one_locator(self) -> QoiItem:
        if (self.monitor is None) == (self.profile is None):
            raise ValueError(f"quantity '{self.name}': give exactly one of monitor or profile")
        if self.monitor is not None:
            if ":" not in self.monitor or "/" not in self.monitor.split(":", 1)[0]:
                raise ValueError(f"quantity '{self.name}': a monitor is named "
                                 "<function>/<file>:<column>, as discover names it")
            if self.value is None or self.reference is not None:
                raise ValueError(f"quantity '{self.name}': a monitor takes a value, "
                                 "not reference points")
        elif self.reference is None or not self.reference or self.value is not None:
            raise ValueError(f"quantity '{self.name}': a profile takes reference points "
                             "[[x, value], ...], not a value")
        if (self.statistic == "mean") != (self.window is not None):
            raise ValueError(f"quantity '{self.name}': a window (rows) goes with "
                             "statistic 'mean', and only with it")
        if self.profile is not None and self.statistic != "last":
            raise ValueError(f"quantity '{self.name}': a profile is read at the run's last "
                             "time step")
        if self.rel_tol is None and self.abs_tol is None and self.uncertainty is None:
            raise ValueError(f"quantity '{self.name}': state a tolerance: rel_tol, abs_tol or "
                             "uncertainty")
        return self

    @property
    def banded(self) -> bool:
        return self.rel_tol is not None or self.abs_tol is not None


class Spec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_: Literal["courant.spec/1"] = Field(alias="schema")
    task: str | None = None
    #: SPEC-7. Absent on a specification written by hand or drafted from a reference case.
    provenance: Provenance | None = None
    rel_tol: float = Field(default=DEFAULT_REL_TOL, ge=0)
    angle_tol_deg: float = Field(default=DEFAULT_ANGLE_TOL_DEG, ge=0)
    items: tuple[SpecItem, ...] = Field(min_length=1)
    #: SPEC-14: quantities of interest against declared references. Absent on every
    #: specification written before it, and left out of `to_json` when empty, so those read,
    #: write and hash as before.
    qoi: tuple[QoiItem, ...] = ()

    @model_validator(mode="after")
    def _unique_names(self) -> Spec:
        names = [i.name for i in self.items] + [q.name for q in self.qoi]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise ValueError(f"item names must be unique: {', '.join(dupes)}")
        return self

    def to_json(self) -> str:
        data = self.model_dump(mode="json", by_alias=True, exclude_none=True,
                               exclude_defaults=False)
        for item in data["items"]:
            for k in ("path",):
                if not item.get(k):
                    item.pop(k, None)
            if not item.get("modelling_choice"):
                item.pop("modelling_choice", None)
        if not data.get("qoi"):
            data.pop("qoi", None)
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def spec_sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_spec(path: str | Path) -> tuple[Spec, str]:
    """(spec, sha256 of the file). Raises SpecError with a sentence a user can act on."""
    path = Path(path)
    if not path.is_file():
        raise SpecError(f"no such specification: {path}")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SpecError(f"{path.name} could not be read: {exc.strerror or exc}") from exc
    try:
        data = json.loads(raw)          # bytes: JSON's own encoding detection (BOM, UTF-16)
    except UnicodeDecodeError as exc:
        raise SpecError(f"{path.name} is not text JSON can read: {exc}") from exc
    except (ValueError, RecursionError) as exc:    # JSONDecodeError; an int past int()'s limit
        raise SpecError(f"{path.name} is not valid JSON: {exc}") from exc
    try:
        spec = Spec.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        raise SpecError(f"{path.name} is not valid {SPEC_SCHEMA}: {where}: {first.get('msg')}") from exc
    return spec, hashlib.sha256(raw).hexdigest()
