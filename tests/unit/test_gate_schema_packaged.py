"""`courant.gate/1` ships in the package (TRD GATE-22, ARC-15, PKG-5): the document `courant gate`
builds from its rows (`courant.gate.run.document`, what `courant gate --json` writes) validates
against the schema in `courant/data/schemas/`, beside the verdict's, so a user of the public
package can check it without this repository's schema registry.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")

from courant.data import DATA
from courant.gate.config import load_config
from courant.gate.run import document, run_gate

ROOT = Path(__file__).resolve().parents[2]
GATE_REPO = ROOT / "tests" / "fixtures" / "gate-repo"
SCHEMA = DATA / "schemas" / "gate.1.json"


def _validator():
    schema = json.loads(SCHEMA.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    return schema, jsonschema.Draft202012Validator(schema)


def test_the_gate_schema_is_packaged():
    schema, _ = _validator()
    assert schema["$id"] == "urn:courant:gate:1"
    assert schema["properties"]["schema"] == {"const": "courant.gate/1"}


def test_a_gate_document_validates_against_the_packaged_schema():
    """The fixture repository's real icoFoam runs, through `run_gate`, as JSON text and back."""
    _, validator = _validator()
    doc = json.loads(json.dumps(document(run_gate(GATE_REPO,
                                                  load_config(GATE_REPO / "courant.toml")))))
    assert doc["schema"] == "courant.gate/1" and len(doc["runs"]) == doc["counts"]["total"] == 2
    assert not [e.message for e in validator.iter_errors(doc)]
    # Closed at the top level and in the counts: a key the schema does not name is an error.
    assert list(validator.iter_errors({**doc, "extra": 1}))
    assert list(validator.iter_errors({**doc, "counts": {**doc["counts"], "skipped": 0}}))
