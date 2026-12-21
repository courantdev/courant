"""A pack removes or signs only what a pack wrote (TRD REC-4; T-REL-REVIEW-1-1-0 fix round,
findings p-1, p-2, p-3).

p-1: a `spec.json` in the pack directory that no earlier pack wrote (the manifest there does not
name it, or there is no manifest) is the user's: a run without `--spec` leaves it, byte for byte;
with a signing key it is foreign, refused in one line, exit 4, before anything is written.

p-2: `courant verify --batch ... --pack DIR --sign-key KEY` holds each run's pack directory to the
same rule before anything is judged or written: one line, exit 4, every pack directory unchanged,
never an internal error; with or without a courant.toml.

p-3: the pack's names are defined once (`pack.PACK_NAMES`, `pack.names_of`): the names a written
pack's manifest claims (`packsig.own_names`) are exactly the files `pack_files` gave it.

Every key is an Ed25519 key generated in the test's own temporary directory.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"
SIDS = ("icoFoam_cavity__healthy", "buoyantPimpleFoam_hotRoom__healthy")


def _cli(*args):
    from courant.cli.main import app

    return CliRunner().invoke(app, [str(a) for a in args])


def _new_key(where: Path) -> Path:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
    )

    where.mkdir(parents=True, exist_ok=True)
    path = where / "pack_signing_key.pem"
    path.write_bytes(Ed25519PrivateKey.generate().private_bytes(
        Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    return path


def _demo(tmp: Path) -> tuple[Path, Path]:
    from courant.data import extract_demo_case

    case = extract_demo_case(tmp / "demo")
    spec = tmp / "spec.json"
    assert _cli("spec", "init", case, "-o", spec, "--task", "demo").exit_code == 0
    return case, spec


def _tree(d: Path) -> dict[str, bytes]:
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*"))
            if p.is_file()}


def _runs(tmp: Path) -> Path:
    runs = tmp / "runs"
    runs.mkdir()
    for sid in SIDS:
        for ext in (".log.gz", ".case.json"):
            shutil.copy(CORPUS / f"{sid}{ext}", runs / f"{sid}{ext}")
    return runs


# ------------------------------------------------------------------------------------- p-1


def test_a_users_spec_json_beside_no_pack_is_left_unchanged(tmp_path):
    """The finding's scenario: `courant spec init ref -o spec.json` in evidence/, then `courant
    verify ./case --pack evidence/` without --spec. The hand-reviewed spec.json stays."""
    case, spec = _demo(tmp_path)
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    mine = evidence / "spec.json"
    shutil.copy(spec, mine)
    before = mine.read_bytes()
    res = _cli("verify", case, "--pack", evidence)
    assert res.exit_code in (0, 2, 3), res.output
    assert mine.read_bytes() == before
    assert (evidence / "verdict.json").is_file()


def test_a_spec_json_the_earlier_manifest_does_not_name_is_left(tmp_path):
    """An earlier pack without a specification, then a spec.json put beside it: the next run
    without --spec leaves it (the manifest there never claimed it)."""
    case, spec = _demo(tmp_path)
    evidence = tmp_path / "evidence"
    assert _cli("verify", case, "--pack", evidence).exit_code in (0, 2, 3)
    shutil.copy(spec, evidence / "spec.json")
    before = (evidence / "spec.json").read_bytes()
    assert _cli("verify", case, "--pack", evidence).exit_code in (0, 2, 3)
    assert (evidence / "spec.json").read_bytes() == before


def test_a_spec_json_an_earlier_pack_wrote_is_removed_unsigned(tmp_path):
    """The rule ship-3 needs still holds without a key: the earlier pack's manifest names its
    spec.json, so a run without --spec removes it."""
    case, spec = _demo(tmp_path)
    evidence = tmp_path / "evidence"
    assert _cli("verify", case, "--spec", spec, "--pack", evidence).exit_code in (0, 2, 3)
    assert (evidence / "spec.json").is_file()
    assert _cli("verify", case, "--pack", evidence).exit_code in (0, 2, 3)
    assert not (evidence / "spec.json").exists()


def test_signing_beside_an_unclaimed_spec_json_is_refused(tmp_path):
    """With a key, a spec.json no pack wrote is foreign: one line, exit 4, nothing written, and
    the file is unchanged."""
    case, spec = _demo(tmp_path)
    key = _new_key(tmp_path / "keys")
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    shutil.copy(spec, evidence / "spec.json")
    before = _tree(evidence)
    res = _cli("verify", case, "--pack", evidence, "--sign-key", key)
    assert res.exit_code == 4, res.output
    assert "spec.json" in res.stderr and "internal error" not in res.output
    assert len([ln for ln in res.stderr.splitlines() if ln.strip()]) == 1, res.stderr
    assert _tree(evidence) == before


# ------------------------------------------------------------------------------------- p-2


@pytest.mark.parametrize("toml", [False, True], ids=["no-toml", "courant-toml"])
def test_batch_signing_into_a_pack_directory_with_a_foreign_entry_is_refused(tmp_path, toml):
    """The finding's scenario: a signed batch, run again after Finder put a .DS_Store in one
    run's pack directory. One line, exit 4, no internal error, and every pack directory is as it
    was: no pack is rewritten before the refusal."""
    key = _new_key(tmp_path / "keys")
    runs = _runs(tmp_path)
    batch = runs
    if toml:
        batch = tmp_path
        (tmp_path / "courant.toml").write_text('[[run]]\npaths = ["runs/*.log.gz"]\n')
    packs = tmp_path / "packs"
    args = ["verify", "--batch", batch, "--pack", packs, "--sign-key", key, "--no-cache"]
    first = _cli(*args)
    assert first.exit_code == 0, first.output
    dirs = sorted(p.name for p in packs.iterdir())
    assert len(dirs) == 2 and all((packs / d / "pack.sig").is_file() for d in dirs), dirs
    (packs / dirs[-1] / ".DS_Store").write_bytes(b"\0finder\0")
    before = _tree(packs)
    res = _cli(*args)
    assert res.exit_code == 4, res.output
    assert "internal error" not in res.output and ".DS_Store" in res.stderr, res.stderr
    assert len([ln for ln in res.stderr.splitlines() if ln.strip()]) == 1, res.stderr
    assert _tree(packs) == before


# ------------------------------------------------------------------------------------- p-3


@pytest.mark.parametrize("with_spec", [False, True], ids=["no-spec", "spec"])
def test_own_names_of_a_written_pack_are_the_files_pack_files_gave(tmp_path, with_spec):
    from courant.verify import verify_path
    from courant.verify.pack import PACK_NAMES, names_of, pack_files, read_manifest, write_pack
    from courant.verify.packsig import own_names

    case, spec = _demo(tmp_path)
    v = verify_path(case, spec=spec if with_spec else None)
    kw = {"spec_path": spec} if with_spec else {}
    files = pack_files(v, case.name, **kw)
    out = write_pack(v, tmp_path / "pack", case.name, **kw)
    _entries, meta = read_manifest(out)
    assert own_names(out) == set(files) == names_of(meta)
    assert set(files) <= set(PACK_NAMES)
    assert ("spec.json" in files) is with_spec
    assert sorted(p.name for p in out.iterdir()) == sorted(files)
