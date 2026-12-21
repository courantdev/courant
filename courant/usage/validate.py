"""The usage event's runtime check (TRD USE-1; T-USAGE-RECORD criterion C7).

`problems(event)` reads the packaged byte copy of `courant.usage/1`
(`courant/data/schemas/usage.1.json`, written by `scripts/package_data.py`, whose `--check` holds
it equal to the registry's) and interprets exactly the keywords T-USAGE-SCHEMA's criterion 11
allows. A schema that uses any other keyword is refused as a whole, so a keyword this module does
not read can never pass silently. No field, enumeration or pattern is written here: change the
file and the check changes (tests/unit/test_usage_event.py).

It also holds the size limit the schema cannot say: at most 1,024 bytes as compact UTF-8 JSON
(the usage spec §3). An event with any problem is not spooled.

Standard library only; it reads one file and opens nothing else.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from courant.data import DATA

#: The packaged schema the recorder checks against.
SCHEMA_FILE = DATA / "schemas" / "usage.1.json"
#: At most this many bytes, as compact UTF-8 JSON.
LIMIT = 1024

#: Annotations: read, never checked.
_ANNOTATIONS = {"$schema", "$id", "title", "description"}
#: The keywords this validator interprets (T-USAGE-SCHEMA criterion 11, less the annotations).
_CHECKED = {"type", "const", "enum", "pattern", "minimum", "maximum", "items", "maxItems",
            "uniqueItems", "properties", "required", "additionalProperties"}


class SchemaRefused(ValueError):
    """The schema uses a keyword this validator does not interpret."""


def compact(event: Any) -> bytes:
    """`event` as compact UTF-8 JSON: the bytes the size limit measures and the spool holds."""
    return json.dumps(event, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def fields(schema_file: str | Path | None = None) -> list[str]:
    """The event's fields, as the packaged schema's `properties` names them: the one list that
    `courant usage --help` shows."""
    path = Path(schema_file) if schema_file is not None else SCHEMA_FILE
    return sorted(json.loads(path.read_text(encoding="utf-8"))["properties"])


def problems(event: Any, schema_file: str | Path | None = None) -> list[str]:
    """Every reason `event` may not be spooled; [] when it may. Raises `SchemaRefused` for a
    schema with a keyword outside the subset."""
    path = Path(schema_file) if schema_file is not None else SCHEMA_FILE
    schema = json.loads(path.read_text(encoding="utf-8"))
    _check_keywords(schema, "(root)")
    out = list(_validate(event, schema, ""))
    try:
        size = len(compact(event))
    except (TypeError, ValueError) as exc:
        out.append(f"(root): not JSON ({exc.__class__.__name__})")
    else:
        if size > LIMIT:
            out.append(f"(root): {size} bytes, over the limit of {LIMIT}")
    return out


# --------------------------------------------------------------------------- the subset
def _check_keywords(node: Any, where: str) -> None:
    if not isinstance(node, dict):
        raise SchemaRefused(f"{where}: a schema must be an object")
    for key, value in node.items():
        if key in _ANNOTATIONS:
            continue
        if key not in _CHECKED:
            raise SchemaRefused(f"{where}: keyword {key!r} is not one this validator reads")
        if key == "properties":
            for name, sub in value.items():
                _check_keywords(sub, f"{where}/properties/{name}")
        elif key == "items" or (key == "additionalProperties" and not isinstance(value, bool)):
            _check_keywords(value, f"{where}/{key}")


# --------------------------------------------------------------------------- JSON's own values
def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_type(value: Any, name: str) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    if name == "number":
        return _is_number(value)
    if name == "integer":
        return _is_number(value) and (isinstance(value, int) or
                                      (math.isfinite(value) and float(value).is_integer()))
    raise SchemaRefused(f"unknown type {name!r}")


def _equal(a: Any, b: Any) -> bool:
    """JSON equality: `true` is not `1`, `1` is `1.0`."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _is_number(a) and _is_number(b):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def _at(where: str) -> str:
    return where or "(root)"


def _validate(value: Any, schema: dict, where: str):
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, n) for n in names):
            yield f"{_at(where)}: {value!r} is not of type {schema['type']!r}"
    if "const" in schema and not _equal(value, schema["const"]):
        yield f"{_at(where)}: {schema['const']!r} was expected"
    if "enum" in schema and not any(_equal(value, e) for e in schema["enum"]):
        yield f"{_at(where)}: {value!r} is not one of {schema['enum']!r}"
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        yield f"{_at(where)}: {value!r} does not match {schema['pattern']!r}"
    if _is_number(value):
        if "minimum" in schema and value < schema["minimum"]:
            yield f"{_at(where)}: {value!r} is less than the minimum of {schema['minimum']!r}"
        if "maximum" in schema and value > schema["maximum"]:
            yield f"{_at(where)}: {value!r} is greater than the maximum of {schema['maximum']!r}"
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            yield f"{_at(where)}: more than {schema['maxItems']} items"
        if schema.get("uniqueItems") and any(_equal(value[i], value[j])
                                             for i in range(len(value))
                                             for j in range(i + 1, len(value))):
            yield f"{_at(where)}: has non-unique elements"
        if "items" in schema:
            for i, item in enumerate(value):
                yield from _validate(item, schema["items"], f"{where}/{i}" if where else str(i))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for name in schema.get("required", []):
            if name not in value:
                yield f"{_at(where)}: {name!r} is a required property"
        for name, item in value.items():
            sub = f"{where}/{name}" if where else str(name)
            if name in props:
                yield from _validate(item, props[name], sub)
            elif schema.get("additionalProperties") is False:
                yield f"{_at(where)}: additional property {name!r} is not allowed"
            elif isinstance(schema.get("additionalProperties"), dict):
                yield from _validate(item, schema["additionalProperties"], sub)
