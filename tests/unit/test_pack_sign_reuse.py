"""A signed evidence pack written into a directory used before (TRD REC-4; T-REL-REVIEW-1-1-0,
finding ship-3).

`pack.sig` covers exactly the files `write_pack` wrote in this run, and `pack check` holds a
signature to the pack's own set (verdict.json, report.md, inputs.manifest, and spec.json when the
manifest's meta names it). A `spec.json` or `pack.sig` this run does not write is removed, so a
stale specification is never signed and a stale signature never outlives the pack it signed. A
signing key and a pack directory that holds anything but a pack's own files are refused in one
line, exit 4, before anything is judged or written.

Every key is an Ed25519 key generated in the test's own temporary directory.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"
SID = "icoFoam_cavity__healthy"


def _cli(*args):
    from courant.cli.main import app

    return CliRunner().invoke(app, [str(a) for a in args])


def _new_key(where: Path) -> tuple[Path, str]:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import (
        Encoding,
        NoEncryption,
        PrivateFormat,
    )

    from courant.signing import public_key_hex

    key = Ed25519PrivateKey.generate()
    where.mkdir(parents=True, exist_ok=True)
    path = where / "pack_signing_key.pem"
    path.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    return path, public_key_hex(key)


def _demo(tmp: Path) -> tuple[Path, Path]:
    from courant.data import extract_demo_case

    case = extract_demo_case(tmp / "demo")
    spec = tmp / "spec.json"
    assert _cli("spec", "init", case, "-o", spec, "--task", "demo").exit_code == 0
    return case, spec


def _signed_names(pack: Path) -> list[str]:
    return [f["name"] for f in json.loads((pack / "pack.sig").read_text())["signed"]["files"]]


def test_a_stale_spec_is_removed_and_never_signed(tmp_path):
    """(a): a signed run with a specification, then a signed run without one, into the same
    directory: the second pack holds no spec.json, its signature names none, and it checks."""
    key, public = _new_key(tmp_path / "keys")
    case, spec = _demo(tmp_path)
    pack = tmp_path / "pack"
    res = _cli("verify", case, "--spec", spec, "--pack", pack, "--sign-key", key)
    assert res.exit_code in (0, 2, 3), res.output
    assert (pack / "spec.json").is_file() and "spec.json" in _signed_names(pack)
    res = _cli("verify", case, "--pack", pack, "--sign-key", key)
    assert res.exit_code in (0, 2, 3), res.output
    assert not (pack / "spec.json").exists()
    assert sorted(_signed_names(pack)) == ["inputs.manifest", "report.md", "verdict.json"]
    res = _cli("pack", "check", pack, "--root", case, "--public-key", public)
    assert res.exit_code == 0, res.output


def test_a_signature_must_cover_the_packs_own_set(tmp_path):
    """A signature over fewer files than the pack holds (spec.json left out of a pack whose
    manifest names it) does not verify, even when every signed byte is unchanged."""
    from courant.signing import load_private
    from courant.verify.packsig import KEY_ENV, check_signature, sign_pack

    key, public = _new_key(tmp_path / "keys")
    case, spec = _demo(tmp_path)
    pack = tmp_path / "pack"
    assert _cli("verify", case, "--spec", spec, "--pack", pack, "--sign-key", key
                ).exit_code in (0, 2, 3)
    assert check_signature(pack, public)[0]
    sign_pack(pack, load_private(key, KEY_ENV),
              names=["verdict.json", "report.md", "inputs.manifest"])
    ok, why = check_signature(pack, public)
    assert not ok and "spec.json" in why, why


def test_an_unsigned_run_removes_an_earlier_signature(tmp_path):
    """(c): a signed run, then an unsigned one, into the same directory: no pack.sig is left
    to describe files it did not sign, and the command's line names no signature."""
    key, _public = _new_key(tmp_path / "keys")
    runs = tmp_path / "runs"
    runs.mkdir()
    for ext in (".log.gz", ".case.json"):
        shutil.copy(CORPUS / f"{SID}{ext}", runs / f"{SID}{ext}")
    pack = tmp_path / "pack"
    args = ["verify", runs / f"{SID}.log.gz", "--case-json", runs / f"{SID}.case.json",
            "--pack", pack]
    assert _cli(*args, "--sign-key", key).exit_code in (0, 2, 3)
    assert (pack / "pack.sig").is_file()
    res = _cli(*args)
    assert res.exit_code in (0, 2, 3), res.output
    assert not (pack / "pack.sig").exists()
    assert "pack.sig" not in res.output
    assert sorted(p.name for p in pack.iterdir()) == ["inputs.manifest", "report.md",
                                                      "verdict.json"]


def test_signing_into_a_directory_of_other_things_is_refused_before_judging(tmp_path):
    """(b): `--sign-key` and a pack directory that holds anything but a pack's own files (here,
    a batch's per-run packs) is one line, exit 4, and nothing is written there."""
    key, _public = _new_key(tmp_path / "keys")
    runs = tmp_path / "runs"
    runs.mkdir()
    for ext in (".log.gz", ".case.json"):
        shutil.copy(CORPUS / f"{SID}{ext}", runs / f"{SID}{ext}")
    packs = tmp_path / "packs"
    (packs / "run-a").mkdir(parents=True)
    (packs / "run-a" / "verdict.json").write_text("{}\n")
    res = _cli("verify", runs / f"{SID}.log.gz", "--case-json", runs / f"{SID}.case.json",
               "--pack", packs, "--sign-key", key)
    assert res.exit_code == 4, res.output
    assert "run-a" in res.stderr and "internal error" not in res.output
    assert len([ln for ln in res.stderr.splitlines() if ln.strip()]) == 1, res.stderr
    assert sorted(p.name for p in packs.iterdir()) == ["run-a"]


def test_write_pack_refuses_a_foreign_entry_before_writing_when_signing(tmp_path):
    """The same rule at `write_pack`, for every caller (batch, gate): refused before a byte is
    written, never after the pack's files are on disk."""
    import pytest

    from courant.signing import SignatureError, load_private
    from courant.verify import verify_path
    from courant.verify.pack import write_pack
    from courant.verify.packsig import KEY_ENV

    key, _public = _new_key(tmp_path / "keys")
    log = CORPUS / f"{SID}.log.gz"
    v = verify_path(log, CORPUS / f"{SID}.case.json")
    out = tmp_path / "pack"
    (out / "sub").mkdir(parents=True)
    with pytest.raises(SignatureError, match="sub"):
        write_pack(v, out, log.name, f"{SID}.case.json", sign_key=load_private(key, KEY_ENV))
    assert sorted(p.name for p in out.iterdir()) == ["sub"]


def test_pack_sig_validates_against_the_schema_the_package_ships(tmp_path):
    """Finding ship-2: `courant.pack-signature/1` ships in the package (`courant/data/schemas/`),
    so STABILITY's validation path runs on a `pack.sig` from an installed wheel."""
    from importlib.resources import files

    from jsonschema import Draft202012Validator

    shipped = files("courant.data").joinpath("schemas", "pack-signature.1.json")
    assert shipped.is_file(), "courant.pack-signature/1 is not in the package"
    schema = json.loads(shipped.read_text())
    key, _public = _new_key(tmp_path / "keys")
    case, spec = _demo(tmp_path)
    pack = tmp_path / "pack"
    assert _cli("verify", case, "--spec", spec, "--pack", pack, "--sign-key", key
                ).exit_code in (0, 2, 3)
    Draft202012Validator(schema).validate(json.loads((pack / "pack.sig").read_text()))
