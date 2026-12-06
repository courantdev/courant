"""T-REL-REVIEW (OPS-13), the reader squad: TRD VER-5.21 (VER-27) and VER-30.

reader-1: under the 1.0.0 default (`case.unread_dict`) a `0/` field that is there and was not
read is named, VER-5.21, as a plain `0/U` cut mid-write already is: a `.gz` cut mid-write
(`EOFError`) or corrupt (`zlib.error`), and an entry in a field's place that is not a regular file
OpenFOAM could open (a link loop, a dangling link with no `.gz` that `reads.plain_or_gz` would
open instead, a FIFO), at the top level and in a region's `0/<region>/`. A directory in `0/`
(`include/`, `uniform/`) is no field file and is not ruled on. `--checks 0.8.0` reads as 0.8.0
read: each of these accepted there, with nothing said.

reader-2: the region-field reader behind `reader.rm40_gaps` reads one file per field, as
OpenFOAM opens it (`reads.plain_or_gz`): `T`, and `T.gz` only when there is no `T`.

reader-3: `courant spec check --checks` names its three modes and says the case's own solver log
is read for its version and fingerprint.

Every case is built from committed real solver output (the converged rhoSimpleFoam duct and the
converged chtMultiRegionSimpleFoam plate).
"""

from __future__ import annotations

import gzip
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from courant.verify import verify_path

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "tests" / "fixtures" / "real_openfoam"
DUCT = REAL / "duct" / "converged"
CHT = REAL / "cht_plate" / "converged"


def _unpacked(src: Path, dst: Path) -> Path:
    """A committed case, its gzipped solver log written out as the solver wrote it."""
    shutil.copytree(src, dst, symlinks=True)
    for lg in dst.glob("log.*.gz"):
        (dst / lg.name[:-3]).write_bytes(gzip.decompress(lg.read_bytes()))
        lg.unlink()
    return dst


def _doc(case: Path, checks: str = "default") -> dict:
    return json.loads(verify_path(case, checks=checks).to_json())


def _unread(doc: dict) -> str | None:
    return next((r["value"] for r in doc["reasons"]
                 if r["code"] == "insufficient.dictionary_unread"), None)


def _gz_cut(field: Path) -> None:
    """`field` written compressed and cut to half its bytes, the plain file gone."""
    data = gzip.compress(field.read_bytes(), mtime=0)
    field.with_name(field.name + ".gz").write_bytes(data[: len(data) // 2])
    field.unlink()


def _gz_corrupt(field: Path) -> None:
    """`field` written compressed with one byte of its deflate stream flipped (`zlib.error`)."""
    data = bytearray(gzip.compress(field.read_bytes(), mtime=0))
    data[10] ^= 0xFF
    field.with_name(field.name + ".gz").write_bytes(bytes(data))
    field.unlink()


def _loop(field: Path) -> None:
    field.unlink()
    field.symlink_to(field.name)                        # a link to itself: ELOOP


def _dangling(field: Path) -> None:
    field.unlink()
    field.symlink_to("gone")


def _fifo(field: Path) -> None:
    field.unlink()
    os.mkfifo(field)


SHAPES = [
    ("gz_cut", _gz_cut, ".gz (does not parse)"),
    ("gz_corrupt", _gz_corrupt, ".gz (does not parse)"),
    ("loop", _loop, " (could not be opened: Too many levels of symbolic links)"),
    ("dangling", _dangling, " (could not be opened: No such file or directory)"),
    ("fifo", _fifo, " (could not be opened: a FIFO, not a regular file)"),
]


@pytest.fixture(scope="module")
def duct(tmp_path_factory) -> Path:
    return _unpacked(DUCT, tmp_path_factory.mktemp("duct") / "duct")


@pytest.fixture(scope="module")
def duct_080(duct) -> dict:
    return _doc(duct, "0.8.0")


@pytest.mark.parametrize("name,change,said", SHAPES, ids=[s[0] for s in SHAPES])
def test_a_top_level_zero_field_not_read_is_named(duct, duct_080, tmp_path, name, change, said):
    """reader-1: each shape in place of `0/U` is VER-5.21 under the default, the file named; under
    `--checks 0.8.0` the verdict document is the healthy case's, as 0.8.0 gave it."""
    case = _unpacked(duct, tmp_path / name)
    zero = case / "0"
    assert not (zero / "U.gz").exists()
    change(zero / "U")
    doc = _doc(case)
    assert (doc["verdict"], doc["rule"]) == ("insufficient", "VER-5.21"), doc["not_assessed"]
    assert _unread(doc) == f"0/U{said}"
    old = _doc(case, "0.8.0")
    assert old["verdict"] == duct_080["verdict"] == "accept"
    assert old["not_assessed"] == duct_080["not_assessed"]
    assert old["reasons"] == duct_080["reasons"]


def test_a_dangling_link_beside_its_gz_reads_the_gz(duct, tmp_path):
    """reader-1, as `reads.plain_or_gz` decides: a dangling `0/U` with `0/U.gz` beside it is the
    field OpenFOAM reads from `0/U.gz`, so nothing is named, and a `0/U.gz` that does not parse is
    named in its place."""
    case = _unpacked(duct, tmp_path / "beside")
    u = case / "0" / "U"
    u.with_name("U.gz").write_bytes(gzip.compress(u.read_bytes(), mtime=0))
    _dangling(u)
    doc = _doc(case)
    assert doc["verdict"] == "accept", (doc["rule"], doc["not_assessed"])
    assert "0/U.gz" in {i["path"] for i in doc["run"]["inputs"]}
    gz = case / "0" / "U.gz"
    gz.write_bytes(gz.read_bytes()[: gz.stat().st_size // 2])
    doc = _doc(case)
    assert doc["rule"] == "VER-5.21" and _unread(doc) == "0/U.gz (does not parse)"


def test_a_directory_in_zero_is_not_ruled_on(duct, tmp_path):
    """A directory in `0/` is no field file (`0/include/`, which a field `#include`s, or
    `0/uniform/`): it keeps the healthy case's accept."""
    case = _unpacked(duct, tmp_path / "dirs")
    (case / "0" / "include").mkdir()
    (case / "0" / "include" / "initialConditions").write_text("flowVelocity (1 0 0);\n")
    (case / "0" / "uniform").mkdir()
    assert _doc(case)["verdict"] == "accept"


@pytest.fixture(scope="module")
def cht(tmp_path_factory) -> Path:
    return _unpacked(CHT, tmp_path_factory.mktemp("cht") / "cht")


@pytest.fixture(scope="module")
def cht_docs(cht) -> tuple[dict, dict]:
    return _doc(cht), _doc(cht, "0.8.0")


#: VER-5.21's line under "not checked" (`sentences.DICTIONARIES_NOT_READ`), said whatever rule
#: decided: on this case VER-5.17 decides first, the run being insufficient already.
NOT_READ = "Case dictionaries that exist and could not be read"


@pytest.mark.parametrize("name,change,said", SHAPES, ids=[s[0] for s in SHAPES])
def test_a_region_zero_field_not_read_is_named(cht, cht_docs, tmp_path, name, change, said):
    """reader-1 in `_read_region`: the same shapes in place of `0/air/U` are named as the
    top level's are, the region by its place; `--checks 0.8.0` is unchanged."""
    base, base_080 = cht_docs
    assert not any(s.startswith(NOT_READ) for s in base["not_assessed"])
    case = _unpacked(cht, tmp_path / name)
    change(case / "0" / "air" / "U")
    doc = _doc(case)
    lines = [s for s in doc["not_assessed"] if s.startswith(NOT_READ)]
    assert len(lines) == 1 and lines[0].endswith(f"/U{said}."), doc["not_assessed"]
    assert doc["verdict"] != "accept"
    old = _doc(case, "0.8.0")
    assert (old["verdict"], old["rule"]) == (base_080["verdict"], base_080["rule"])
    assert old["not_assessed"] == base_080["not_assessed"]


# ---------------------------------------------------------------- reader-2: one file per field
def test_region_reader_reads_the_plain_file_before_its_gz(tmp_path):
    """reader-2: with `3000/air/T` plain beside `3000/air/T.gz`, the region reader reads `T`, as
    OpenFOAM and `reads.plain_or_gz` do, and lists only `T` as read."""
    from courant.verification._fluid_reader import read_fields

    case = _unpacked(CHT, tmp_path / "cht")
    air = case / "3000" / "air"
    text = gzip.decompress((air / "T.gz").read_bytes()).decode()
    head, sep, rest = text.partition("internalField")
    assert sep
    # every internal value of the plain copy set to 250 K, the stale `.gz` left beside it
    count_at = rest.index("(")
    n = int(rest[:count_at].split()[-1])
    end = rest.index(")", count_at)
    (air / "T").write_text(head + sep + rest[:count_at].rsplit(None, 1)[0] + f" {n}\n("
                           + "\n".join(["250"] * n) + "\n" + rest[end:])
    data = read_fields(str(case), region_fields=True)
    assert np.all(data.regions["air"]["T"] == 250.0)
    assert "3000/air/T" in data.regions_read
    assert "3000/air/T.gz" not in data.regions_read
    assert "3000/air/T.gz" not in data.regions_unread


# ---------------------------------------------------------------- reader-3: the help
def test_spec_check_help_names_the_modes_and_the_log_read():
    from typer.testing import CliRunner

    from courant.cli.main import app

    res = CliRunner().invoke(app, ["spec", "check", "--help"], env={"COLUMNS": "200"})
    assert res.exit_code == 0, res.output
    said = " ".join(res.output.replace("│", " ").split())
    assert "'0.8.0'" in said and "'default'" in said and "'next'" in said, said
    assert "No log is read here" not in said
    assert "solver log is read for its OpenFOAM version and fingerprint" in said, said


# ------------------------------------------------- the check's cases (T-REL-REVIEW reader check)
@pytest.mark.parametrize("kind", ["fifo", "dir"])
def test_a_region_gz_beside_a_non_regular_entry_is_read(tmp_path, kind):
    """OpenFOAM's isFile is a regular-file test: with a FIFO or a directory at `3000/air/T`, it
    opens `T.gz`. So the region reader reads the `.gz`, and a bad value in it is still judged."""
    from courant.verification._fluid_reader import read_fields

    case = _unpacked(CHT, tmp_path / "cht")
    air = case / "3000" / "air"
    if kind == "fifo":
        os.mkfifo(air / "T")
    else:
        (air / "T").mkdir()
    data = read_fields(str(case), region_fields=True)
    assert "3000/air/T.gz" in data.regions_read
    assert "T" in data.regions["air"]


@pytest.mark.parametrize("kind", ["fifo", "dir"])
def test_a_zero_gz_beside_a_non_regular_entry_is_the_field(duct, tmp_path, kind):
    """A FIFO or a directory at `0/U` with a healthy `0/U.gz` beside it: OpenFOAM reads the
    `.gz`, so the healthy run keeps its accept and `0/U.gz` is read."""
    case = _unpacked(duct, tmp_path / "beside")
    u = case / "0" / "U"
    u.with_name("U.gz").write_bytes(gzip.compress(u.read_bytes(), mtime=0))
    u.unlink()
    if kind == "fifo":
        os.mkfifo(u)
    else:
        u.mkdir()
    doc = _doc(case)
    assert doc["verdict"] == "accept", (doc["rule"], doc["not_assessed"])
    assert "0/U.gz" in {i["path"] for i in doc["run"]["inputs"]}
