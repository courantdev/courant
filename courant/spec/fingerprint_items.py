"""The case's fingerprint as specification items (TRD APL-11, design D10).

Whoever writes the case writes its fingerprint (`courant.case.fingerprint`), and the rules of
practice decide only inside the envelope of measured fingerprints (APL-3). Without this, an
agent could add an idle `dynamicMeshDict`, a second phase or an unused `MRFProperties` to take
its run out of the envelope and silence those rules. With a specification each such edit is a
nonconformance:

- `courant spec init` (`draft_spec`, under `--checks next`: `spec.fingerprint`) records each
  fact of `DRAFTED` the reference's case lets be read, as an item with the locator `fingerprint`
  (`draft_items`). A fact that reads `unknown` in the reference is never recorded.
- Conformance (`check_conformance`, same name) reads the run once, with the run's log (or, with
  none given, the case's own log, chosen as `courant verify` chooses it: `case_log`), and
  compares each item exactly (`compare`): a fact that differs is a nonconformance (VER-5.7)
  naming the fact, the reference's value and the run's, and citing the file the run's value came
  from; a fact the run's case does not let be read is not checked (VER-5.9), never passed. Under
  the default a fingerprint item is not checked either.

What the items are, and why they are not the membership as it stands (the review of 18 Nov
2026, the orchestrator's decisions):
- **No `fork`.** Which OpenFOAM ran is not the problem the task asked; VER-5.10 (ADP-1) already
  lowers a run on an unmeasured fork or version to `insufficient`. A pinned fork would turn an
  honest run on another version, or a fork guessed from a deck against one read from a banner,
  into a "wrong problem" reject. A `fork` item written by hand is not checked (`None`).
- **`march`, not `time_class`.** The march `ddtSchemes` declares (`fingerprint.MARCH`:
  `steady`, `time_accurate`, `local`), not whether outer correctors and a `residualControl`
  drive it toward a steady state (`time_class`'s `pseudo_time`): that is tuning a run may change.
  Envelope membership keeps `time_class` as it is; only the specification item differs.

With a binding specification, the rules of practice are placed in the envelope by the
membership the specification pins, not by the run's own (`pinned`, asked by the pipeline for
`policy.deciding`; part 2 of T-FINGERPRINT-SPEC): each fact an item pins takes the reference's
value, the march the time class it allows; a fact no item pins is the run's. So an edit that
moves a pinned fact is a nonconformance and still leaves the practice rules deciding, and a run
fact that reads `unknown` never takes the run out of the envelope. A reference with no mesh
(no `constant/polyMesh`) has its interfaces read from the patch types its `blockMeshDict`
declares (`declared_interfaces`, the item's `file` says so), when nothing in its `system/`
changes patches after blockMesh; else they are not pinned.

A fact's value is written in words (`fact_text`): a word as it is (`icoFoam`, `static`,
`time_accurate`), a count as an integer (`1`), finite area `true` or `false`, a list as
OpenFOAM writes one (`()`, `(MRF fvOptions:scalarSemiImplicitSource)`). Read-only,
deterministic, no network.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from courant.case import fingerprint as fpm

#: The item's name for each fact: `fingerprint <fact>`.
PREFIX = "fingerprint "

#: The facts `courant spec init` records, in this order (module docstring): the membership's
#: structural facts but the fork, and the march.
DRAFTED = ("application", "mesh", "phases", "regions", "finite_area", "models", "interfaces",
           "march")
#: The facts a `fingerprint` item may name: `DRAFTED`, and `fork`, which is never checked.
SPEC_FACTS = (*DRAFTED[:1], "fork", *DRAFTED[1:])
#: Facts a specification may name and conformance does not check, with why.
NOT_CHECKED = {"fork": "which fork and version ran is VER-5.10's to judge (ADP-1), not the "
                       "specification's"}

#: A model of the fingerprint's `models` fact and the files that declare it, case-relative.
_MODEL_FILES = {
    "radiation": ("constant/radiationProperties",),
    "MRF": ("constant/MRFProperties",),
    "porosity": ("constant/porosityProperties",),
}


@dataclass(frozen=True)
class Kind:
    """One reading of a case for its fingerprint items: the fingerprint, the march its
    `ddtSchemes` declares (`fingerprint.read_kind`), and the log it was read with."""

    fp: fpm.Fingerprint
    march: str
    march_files: tuple[str, ...] = ()
    log_text: str | None = None

    def value(self, fact: str):
        """The value of `fact` (one of `SPEC_FACTS`), `UNKNOWN` when it was not read."""
        if fact == "march":
            return self.march
        return dict(self.fp.membership())[fact]

    def unknown_files(self, fact: str) -> tuple[str, ...]:
        if fact == "march":
            return self.march_files
        return self.fp.unknown_files(fact)


def read(case: str | Path, log_text: str | None, *, solver: str | None = None,
         config=None, deep: bool = False) -> Kind:
    """The case's `Kind`, read with `log_text` (the run's log, or None); `solver`, `config` and
    `deep` (`version.banner_depth`) as `fingerprint.read_kind` takes them (the verdict's own, so
    the pipeline reads it once)."""
    fp, march, files = fpm.read_kind(case, solver=solver, config=config, log_text=log_text,
                                     deep=deep)
    return Kind(fp, march, files, log_text)


def fact_value(fact: str, text: str):
    """The inverse of `fact_text` for a membership fact: the value `Fingerprint` holds (a word,
    a count, a bool, a sorted tuple of words), or None when `text` is not one."""
    if fact in ("phases", "regions"):
        return int(text) if text.isdigit() else None
    if fact == "finite_area":
        return {"true": True, "false": False}.get(text)
    if fact in ("models", "interfaces"):
        if not (text.startswith("(") and text.endswith(")")):
            return None
        return tuple(sorted(_words(text)))
    return text or None


#: A march, and the time marches (`Fingerprint.time_marching`) of the time class it allows.
_MARCHES = {"steady": ("steady",), "local": ("lts",),
            "time_accurate": ("transient_fixed", "transient_controlled", "pseudo_steady")}


def pinned_values(spec) -> dict:
    """{fact: value} for each fact a fingerprint item of `spec` (a `Spec` or its JSON) pins:
    its value as `Fingerprint` holds it (`fact_value`), the march as its word (one of
    `_MARCHES`). An item with no string value, a value that is not one, or a `fork` item
    (never compared) pins nothing. The one definition of "pins": `pinned` and SilentBench's
    `score.membership_missing` (TRD APL-14) read it."""
    from courant.spec.model import Spec

    if isinstance(spec, dict):
        spec = Spec.model_validate(spec)
    values: dict = {}
    for item in spec.items:
        fact = item.fingerprint
        if fact is None or fact in NOT_CHECKED or not isinstance(item.value, str):
            continue
        if fact == "march":
            if item.value in _MARCHES:
                values[fact] = item.value
            continue
        value = fact_value(fact, item.value)
        if value is not None:
            values[fact] = value
    return values


def pinned_facts(spec) -> frozenset[str]:
    """The facts `spec` pins to a known value (`pinned_values`, less a value of `unknown`):
    what a grader of agents asks before `decide.applicability` judges with it (TRD APL-14). A
    specification that is not valid `courant.spec/1` pins none."""
    try:
        values = pinned_values(spec)
    except ValueError:
        return frozenset()
    return frozenset(f for f, v in values.items() if v != fpm.UNKNOWN)


def pinned(fp: fpm.Fingerprint, spec) -> fpm.Fingerprint | None:
    """`fp` with each membership fact a fingerprint item of `spec` pins replaced by the item's
    value (module docstring), its `unknown` entries for those facts dropped; None when `spec`
    pins none. The `march` pins the time march: the run's own when the march allows it (a
    pseudo-steady march is a time-accurate one), else the march's first. A `fork` item pins
    nothing (it is never compared). `spec` is a `Spec` or its JSON."""
    from dataclasses import replace

    values: dict = {}
    for fact, value in pinned_values(spec).items():
        if fact == "march":
            allowed = _MARCHES[value]
            values["time_marching"] = fp.time_marching if fp.time_marching in allowed \
                else allowed[0]
        else:
            values[fact] = value
    if not values:
        return None
    unknown = tuple(u for u in fp.unknown if u[0] not in values
                    and not (u[0] == "mesh_type" and "mesh" in values))
    return replace(fp, **values, unknown=unknown)


def fact_text(value) -> str:
    """A fact's value in words (module docstring)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (tuple, list)):
        return "(" + " ".join(str(v) for v in value) + ")"
    return str(value)


def declared_in(fact: str) -> str:
    """The file `fact` is declared in: the item's `file`."""
    return "system/fvSchemes" if fact == "march" else fpm.declared_in(fact)


def case_log(case: str | Path) -> str | None:
    """The text of the case's own solver log, chosen as `courant verify` chooses a run's
    (`courant.cli.tail.find_log` under `next`, a finished case), or None when it holds none or
    it cannot be read: what the drafter reads a reference with, and what conformance reads a
    case with when no run was given (`courant spec check`), so both read one case alike. A log
    written by several applications (a scheduler file found by its content, TRD VER-24) is the
    solver's section of it (`tail.solver_section`), the text `courant verify` judges. Read by
    the verdict's own reader (`ingest.read_log`): a log longer than the most Courant reads of one
    log is read to the same last whole line (GATE-10, T-BIG-PARALLEL-READ), so no fact is drafted
    or checked from text the verdict did not read."""
    from courant.cli.tail import find_log, solver_section
    from courant.verify.ingest import read_log

    try:
        log = find_log(case, checks="next", finished=True)
        if log is None:
            return None
        text, _cut = read_log(Path(log), "next")
        cut = solver_section(text)
        return text if cut is None else text[cut[0]:cut[1]]
    except Exception:  # noqa: BLE001 - no log read: the facts it gives are unknown, not pinned
        return None


def draft_items(case: str | Path, names: set[str]) -> list:
    """The reference's fingerprint as specification items, one per fact of `DRAFTED` that was
    read, in that order, skipping a name already drafted. Read with the reference's own log when
    it holds one (`case_log`), as conformance reads a case."""
    from courant.spec.model import SpecItem

    kind = read(case, case_log(case))
    out = []
    for fact in DRAFTED:
        value = kind.value(fact)
        name = PREFIX + fact
        file = declared_in(fact)
        if fact == "interfaces" and value == fpm.UNKNOWN:
            value, file = declared_interfaces(case), "system/blockMeshDict"
            value = fpm.UNKNOWN if value is None else value
        if value == fpm.UNKNOWN or name in names:
            continue
        out.append(SpecItem(name=name, file=file, fingerprint=fact,
                            value=fact_text(value), modelling_choice=True))
    return out


#: The `system/` dictionaries of the utilities that change a mesh's patches after blockMesh
#: (createPatch, createBaffles, snappyHexMesh, mergeMeshes, stitchMesh, extrudeMesh, mirrorMesh,
#: changeDictionary, foamyHexMesh, the region splitter's), by a word their file names hold: a
#: reference holding one has interfaces its `blockMeshDict` does not declare.
_PATCH_CHANGERS = ("createPatch", "Baffles", "snappyHexMesh", "mergeMeshes", "stitchMesh",
                   "extrudeMesh", "extrude2DMesh", "mirrorMesh", "changeDictionary",
                   "foamyHexMesh", "splitMeshRegions", "subsetMesh")


def declared_interfaces(case: str | Path) -> tuple[str, ...] | None:
    """The coupled patch types (`fingerprint.is_coupled_type`) with faces that the reference's
    `system/blockMeshDict` declares in its `boundary` list, sorted: what blockMesh writes into
    `constant/polyMesh/boundary`. Only for a reference with no mesh (`constant/polyMesh` absent),
    one region (no `constant/regionProperties`), no decomposition, and no dictionary in `system/`
    of a utility that changes patches after blockMesh (`_PATCH_CHANGERS`). None when any of that
    fails, or the list cannot be read whole: an `#`-directive or a `$`-macro left after the
    file is read as blockMesh reads it (`deck.expand`), the old `patches` form, a patch with no `type` or no `faces`, a coupled
    `defaultPatch`."""
    from courant.spec import deck

    case = Path(case)
    try:
        if (case / "constant" / "polyMesh").exists() or \
                (case / "constant" / "regionProperties").exists() or \
                any(case.glob("processor*")):
            return None
        system = case / "system"
        if any(word in p.name for p in system.iterdir() for word in _PATCH_CHANGERS):
            return None
    except OSError:
        return None
    text, _why = deck._read_text(case, "system/blockMeshDict")
    if not text:
        return None
    try:                        # each include and macro as blockMesh reads it (`deck.expand`)
        text = deck.expand(text, case / "system" / "blockMeshDict", case)
    except Exception:  # noqa: BLE001 - not followed: not read
        return None
    if "#" in text or "$" in text:                      # what `expand` could not follow
        return None
    import re

    if re.search(r"(?m)^\s*patches\s*\(", text):
        return None
    m = re.search(r"(?m)^\s*boundary\s*\(", text)
    if m is None:
        return None
    depth, start = 0, m.end() - 1
    for i in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            body = text[start + 1:i]
            break
    else:
        return None
    found: set[str] = set()
    patches = deck.blocks(body)
    if not patches:
        return None
    for _name, patch in patches:
        kind = deck.entry(patch, "type")
        faces = deck.entry(patch, "faces")
        if kind is None or faces is None or not fpm._WORD.fullmatch(kind.strip()):
            return None
        if fpm.is_coupled_type(kind.strip()) and re.search(r"\(\s*\d", faces):
            found.add(kind.strip())
    default = deck.block(text, "defaultPatch")
    if default is not None and fpm.is_coupled_type((deck.entry(default, "type") or "").strip()):
        return None
    return tuple(sorted(found))


def _exists(case: Path, rel: str) -> bool:
    try:
        return (case / rel).exists()
    except OSError:
        return False


def cite(fact: str, kind: Kind, case: str | Path, reference: str | None = None) -> str:
    """The file the run's value of `fact` came from, case-relative (`log` for the log). For an
    `unknown` fact, the files it would have come from. For the models, the files declaring the
    models that differ from `reference`'s."""
    case = Path(case)
    fp = kind.fp
    if kind.value(fact) == fpm.UNKNOWN:
        return ", ".join(kind.unknown_files(fact)) or declared_in(fact)
    if fact == "application":
        from courant.case import solvers

        return "log" if kind.log_text and solvers.solver_exec(kind.log_text) is not None \
            else "system/controlDict"
    if fact == "phases":
        lists = ("constant/phaseProperties", "constant/transportProperties",
                 "constant/thermophysicalProperties")
        if fp.phases == 1:
            return "system/controlDict"            # the solver's: one phase (fingerprint._phases)
        return next((rel for rel in lists if _exists(case, rel)), lists[0])
    if fact == "finite_area":
        found = fpm.finite_area_files(case) or []
        return ", ".join(found) or declared_in(fact)
    if fact == "models":
        mine = set(fp.models) if isinstance(fp.models, tuple) else set()
        theirs = set(_words(reference))
        files: list[str] = []
        for model in sorted(mine ^ theirs):
            name = model.split(":", 1)[0]
            cands = _MODEL_FILES.get(name) or tuple(
                f"{where}/{name}" for where, file in (*fpm.SOURCE_FILES, *fpm.CONSTRAINT_FILES)
                if file == name)
            there = [rel for rel in cands if _exists(case, rel)] or list(cands[:1])
            files.extend(rel for rel in there if rel not in files)
        return ", ".join(files) or declared_in(fact)
    return declared_in(fact)


def _words(text: str | None) -> list[str]:
    if not text:
        return []
    return text.strip().removeprefix("(").removesuffix(")").split()


def compare(item, kind: Kind | None, case: str | Path | None):
    """(conforms, found, file, note) for one fingerprint item against the run's `kind` (None:
    not read, for want of a case directory)."""
    fact = str(item.fingerprint)
    if fact in NOT_CHECKED:
        return None, None, item.file, f"not compared: {NOT_CHECKED[fact]}"
    if case is None or kind is None:
        return None, None, item.file, "only a log was given; the case directory is needed"
    run = kind.value(fact)
    file = cite(fact, kind, case, reference=str(item.value))
    if run == fpm.UNKNOWN:
        return (None, None, file,
                (f"the run's {fact} could not be read (from {file}), so it is not shown to be "
                 f"the reference's {item.value}"))
    found = fact_text(run)
    if found == item.value:
        return True, found, file, None
    return (False, found, file,
            f"{fact} is {found} in the run (read from {file}), {item.value} in the reference")


def not_checked_note() -> str:
    """Why a fingerprint item is not checked under the default (`--checks`)."""
    return ("a fingerprint item is compared only under --checks next (spec.fingerprint, "
            "TRD APL-11)")
