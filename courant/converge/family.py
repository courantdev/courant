"""A mesh family read from run directories (TRD CONV-16): the IO half of `gci`.

    from courant.converge.family import study
    result = study(["fine", "medium", "coarse"], ["forceCoeffs/coefficient:Cd"])
    result["quantities"]["forceCoeffs/coefficient:Cd"]["gci_fine_21"]

Each run's cell count, total volume and solved directions are `courant.case.mesh.
read_mesh_quality`'s (checkMesh's log when the case has one, else `constant/polyMesh` through
its one gate); its patches are `polymesh.read_boundary`'s; its solver, turbulence model,
`fvSchemes` and boundary-condition types are `CaseConfig.from_foam`'s (spec-m2 M2-7a to M2-7c);
a quantity is the last sample of the monitor `series.discover` names `<object>/<file stem>:
<column>`, and not read when that sample is not finite. Read-only (INV-5).

A wedge mesh's refined directions are not read: checkMesh's "solution (non-empty) directions"
counts the wedge's direction (v2406 `polyMesh::calcDirections` drops only `empty` directions
from `solutionD`, `wedge` ones from `geometricD` alone; tests/fixtures/real_openfoam/wedge_pipe/
flow/log.checkMesh prints 3 solution and 2 geometric directions), and without a log the mesh
files' gate refuses a wedge. Without a `wedge` patch the two counts are the same.

Command line, JSON out: `python -m courant.converge.family DIR DIR DIR -q ID [-q ID] [--formal-order P]`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

from courant.converge.gci import Member, assess_study

#: What a study never checks, in every result (spec-m2 M2-7h: not claimed as checked).
NOT_CHECKED = (
    ("a quantity is its monitor's last sample: whether each run converged, and time averages "
     "of transient runs, are not checked"),
    ("the meshes themselves are not inspected: that the refinement is systematic is read from "
     "cell counts, volumes, directions and patches only"),
)
WEDGE = ("a wedge mesh: its refined directions are not read (checkMesh's solution directions "
         "count the wedge's)")


def _topology(case: Path) -> tuple[tuple[str, str], ...] | None:
    from courant.case.polymesh import read_boundary
    from courant.case.reads import plain_or_gz

    path = Path(plain_or_gz(str(case / "constant" / "polyMesh" / "boundary")))
    try:
        patches = read_boundary(path)
    except Exception:  # noqa: BLE001 — missing, binary or malformed: not read, said so
        return None
    return tuple(sorted((p.name, p.type) for p in patches if p.type != "processor"))


def _setup(case: Path) -> dict[str, object] | None:
    """The set-up the runs must share (`gci.SETUP`), as `CaseConfig.from_foam` reads it; a key
    the case does not let it read is None."""
    from courant.case.config import CaseConfig
    from courant.spec.check import case_pair

    try:
        # The pair each run was read as (APL-8), from its own log's banner, as `courant spec`
        # reads a case with no run given (`spec.check.case_pair`); None when unread.
        c = CaseConfig.from_foam(str(case), buoyancy=False, pair=case_pair(case))
    except Exception:  # noqa: BLE001 — unreadable dictionaries: not read, said so
        return None
    schemes = None
    if "system/fvSchemes" not in c.missing and (c.ddt_scheme or c.div_schemes):
        schemes = (c.ddt_scheme, tuple(sorted(c.div_schemes.items())))
    bcs = tuple(sorted((patch, f, t) for patch, fields in c.boundary.items()
                       for f, t in fields.items()))
    return {"solver": c.solver,
            "turbulence model": (c.turbulence_type, c.turbulence_model)
            if c.turbulence_type else None,
            "fvSchemes": schemes,
            "boundary condition types": bcs or None}


def read_member(case_dir: str | Path, quantities: Sequence[str]) -> Member:
    """One run of the family. What cannot be read is None (or absent), never a traceback."""
    from courant.case.mesh import read_mesh_quality
    from courant.converge.series import discover

    case = Path(case_dir)
    try:
        q = read_mesh_quality(str(case), polymesh=True, by_solver=False, pair=None)
    except Exception:  # noqa: BLE001 — read_mesh_quality never raises; held to it here too
        q = None
    topology = _topology(case)
    dirs = q.solution_directions if q is not None else None
    wedge = topology is not None and any(t == "wedge" for _, t in topology)
    values, sources, unread = {}, {}, {}
    try:
        monitors = {m.id: m for m in discover(case).monitors}
    except Exception:  # noqa: BLE001 — an unreadable postProcessing/: no quantity read
        monitors = {}
    for name in quantities:
        m = monitors.get(name)
        if m is None:
            unread[name] = "no monitor of that id"
        elif m.not_assessable:
            unread[name] = f"the monitor is not assessable: {m.not_assessable}"
        elif not m.values:
            unread[name] = "the monitor has no sample"
        elif not math.isfinite(m.values[-1]):
            unread[name] = ("the monitor's last sample is not finite (the run did not finish "
                            "cleanly)")
        else:
            values[name], sources[name] = m.values[-1], m.source
    return Member(label=case.name or str(case), n_cells=q.n_cells if q is not None else None,
                  total_volume=q.total_volume if q is not None else None,
                  directions=sum(dirs) if dirs and not wedge else None,
                  directions_why=WEDGE if wedge else None, topology=topology,
                  quantities=values, sources=sources, unread=unread, setup=_setup(case))


def study(case_dirs: Sequence[str | Path], quantities: Sequence[str], *,
          formal_order: float | None = None) -> dict:
    """CONV-16 on three or more run directories of one case: `gci.assess_study`'s result."""
    members = [read_member(d, quantities) for d in case_dirs]
    out = assess_study(members, quantities, formal_order=formal_order)
    out["sources"] = {m.label: dict(m.sources) for m in members}
    out["not_checked"] = list(NOT_CHECKED)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    import argparse
    import json

    ap = argparse.ArgumentParser(prog="python -m courant.converge.family",
                                 description="Observed order, extrapolated value and GCI "
                                 "(Celik et al. 2008) over a mesh family. Judges no run.")
    ap.add_argument("cases", nargs="+", help="Three or more run directories of one case.")
    ap.add_argument("-q", "--quantity", action="append", required=True,
                    help="A monitor id, <object>/<file stem>:<column>. Repeatable.")
    ap.add_argument("--formal-order", type=float, default=None)
    args = ap.parse_args(argv)
    result = study(args.cases, args.quantity, formal_order=args.formal_order)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0 if result["status"] == "ASSESSED" else 3


if __name__ == "__main__":
    raise SystemExit(main())
