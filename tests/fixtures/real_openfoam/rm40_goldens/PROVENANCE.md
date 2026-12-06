# Default-mode verdict documents of the committed RRD RM-40 cases, before T-GATE-READERS-1's code

One file per case under `tests/fixtures/real_openfoam/rm40/<case>/`: `<case>.default.json`, the
case's `courant verify --json` document under the default checks, as main's code gave it before
T-GATE-READERS-1's changes were merged (main at `09fc640f`, 0.8.1.dev0), on the fixtures as
committed with these files (the four interIsoFoam cases with their rebuilt `constant/polyMesh` and
`0/alpha.water`).

How each was written, on 28 Nov 2026: main's `courant/` exported with `git archive main courant`
into a scratch directory and put first on `PYTHONPATH`; the case copied to a temporary directory
and its `PROVENANCE.md` removed (as `tests/unit/test_rm40_reader_gaps.py` `_copy` does);
`verify_path(case).to_json()`; the volatile fields taken out as GATE-13's records take them out
(`scripts/gate13_baseline.py` `_normal`, the schema goldens' rule): the Courant version string
read as `VERSION`, and `tool.checks` dropped; every other field kept, ADP-1's `run.fork` and
`run.solver_version` included. Written with `json.dumps(doc, indent=1, sort_keys=True,
ensure_ascii=False)` and a newline.

`tests/unit/test_rm40_reader_gaps.py::test_default_document_is_the_pre_change_golden` compares
this tree's document, normalised the same way, with each file byte for byte.
