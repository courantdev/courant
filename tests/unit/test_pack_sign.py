"""A signed evidence pack, checked offline (TRD REC-4, T-PACK-SIGN; G-UNIT-PACK-SIGN).

Every key here is an Ed25519 key generated in the test's own temporary directory. Nothing is
signed for real and no network service is contacted: signing for real is S's.
"""

from __future__ import annotations

import gzip
import json
import shutil
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"


# ------------------------------------------------------------------------------ helpers
def _cli(*args, env: dict | None = None):
    from courant.cli.main import app

    return CliRunner().invoke(app, [str(a) for a in args], env=env)


def _new_key(where: Path) -> tuple[Path, str, bytes]:
    """(the key file, its public half as hex, its private half's raw bytes): a throwaway key."""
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
    raw = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    return path, public_key_hex(key), raw


def _runs(tmp: Path, *sids: str) -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
    for sid in sids:
        for ext in (".log.gz", ".case.json"):
            shutil.copy(CORPUS / f"{sid}{ext}", tmp / f"{sid}{ext}")
    return tmp


def _log_pack(tmp: Path, key: Path | None, sid: str = "icoFoam_cavity__healthy") -> tuple[Path, Path]:
    """(pack, root): `courant verify LOG --case-json SIDECAR --pack P [--sign-key K]`."""
    runs = _runs(tmp / "runs", sid)
    pack = tmp / "pack"
    args = ["verify", runs / f"{sid}.log.gz", "--case-json", runs / f"{sid}.case.json",
            "--pack", pack]
    if key is not None:
        args += ["--sign-key", key]
    res = _cli(*args)
    assert res.exit_code in (0, 2, 3), res.output
    return pack, runs


@pytest.fixture(scope="module")
def signed_case(tmp_path_factory):
    """A real case (the bundled pitzDaily run) judged against its drafted specification, packed
    and signed: (pack, case, public key hex). Its pack holds all four files and pack.sig."""
    from courant.data import extract_demo_case

    tmp = tmp_path_factory.mktemp("signed_case")
    key, public, _raw = _new_key(tmp / "keys")
    case = extract_demo_case(tmp / "demo")
    spec = tmp / "spec.json"
    assert _cli("spec", "init", case, "-o", spec, "--task", "demo").exit_code == 0
    pack = tmp / "pack"
    res = _cli("verify", case, "--spec", spec, "--pack", pack, "--sign-key", key)
    assert res.exit_code in (0, 2, 3), res.output
    return pack, case, public


def _flip(path: Path, i: int) -> bytes:
    data = path.read_bytes()
    path.write_bytes(data[:i] + bytes([data[i] ^ 0x01]) + data[i + 1:])
    return data


# ------------------------------------------------------------------------------ C1
def test_a_signed_pack_checks_offline(signed_case, monkeypatch):
    """C1: with every socket connection refused, `courant pack check` verifies the signature and
    re-derives the verdict, and exits 0."""
    pack, case, public = signed_case
    assert sorted(p.name for p in pack.iterdir()) == sorted(
        ["verdict.json", "report.md", "inputs.manifest", "spec.json", "pack.sig"])

    def refused(*_a, **_k):
        raise AssertionError("pack check opened a network connection")

    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket, "create_connection", refused)
    res = _cli("pack", "check", pack, "--root", case, "--public-key", public)
    assert res.exit_code == 0, res.output
    assert "signature verifies" in res.output and "re-derived byte for byte" in res.output


# ------------------------------------------------------------------------------ C2
def test_every_changed_byte_fails(signed_case, tmp_path):
    """C2: one byte XOR 0x01, at every position of every file in the pack and of pack.sig: the
    signature check fails for each one."""
    from courant.verify.packsig import check_signature

    pack0, _case, public = signed_case
    pack = tmp_path / "pack"
    shutil.copytree(pack0, pack)
    assert check_signature(pack, public)[0]
    tried = 0
    for f in sorted(pack.iterdir()):
        size = f.stat().st_size
        assert size > 0
        for i in range(size):
            original = _flip(f, i)
            ok, _why = check_signature(pack, public)
            f.write_bytes(original)
            assert not ok, f"{f.name} byte {i} changed and the signature still holds"
            tried += 1
    assert check_signature(pack, public)[0]
    assert tried == sum(p.stat().st_size for p in pack.iterdir())


@pytest.mark.parametrize("name", ["verdict.json", "report.md", "inputs.manifest", "spec.json",
                                  "pack.sig"])
def test_pack_check_exits_5_on_a_changed_byte(signed_case, tmp_path, name):
    """C2 through the command: one changed byte in the middle of each file is exit 5, MISMATCH."""
    pack0, case, public = signed_case
    pack = tmp_path / "pack"
    shutil.copytree(pack0, pack)
    _flip(pack / name, (pack / name).stat().st_size // 2)
    res = _cli("pack", "check", pack, "--root", case, "--public-key", public)
    assert res.exit_code == 5, res.output
    assert res.output.startswith("MISMATCH")


# ------------------------------------------------------------------------------ C3
def test_an_added_or_removed_file_fails(signed_case, tmp_path):
    from courant.verify.packsig import check_signature

    pack0, _case, public = signed_case
    added = tmp_path / "added"
    shutil.copytree(pack0, added)
    (added / "note.txt").write_text("added after signing\n")
    ok, why = check_signature(added, public)
    assert not ok and "note.txt" in why
    removed = tmp_path / "removed"
    shutil.copytree(pack0, removed)
    (removed / "report.md").unlink()
    ok, why = check_signature(removed, public)
    assert not ok and "report.md" in why
    linked = tmp_path / "linked"
    shutil.copytree(pack0, linked)
    (linked / "report.md").unlink()
    (linked / "report.md").symlink_to(pack0 / "report.md")
    ok, why = check_signature(linked, public)
    assert not ok and "report.md" in why


# ------------------------------------------------------------------------------ C4
def test_another_key_fails(signed_case, tmp_path):
    """C4: the reviewer's key decides. A pack re-signed with another key fails against the named
    key, and passes only against its own, which the reviewer did not name."""
    from courant.signing import load_private
    from courant.verify.packsig import KEY_ENV, check_signature, sign_pack

    pack0, _case, public = signed_case
    pack = tmp_path / "pack"
    shutil.copytree(pack0, pack)
    other, other_public, _ = _new_key(tmp_path / "other")
    sign_pack(pack, load_private(other, KEY_ENV))
    ok, why = check_signature(pack, public)
    assert not ok and "different key" in why
    assert check_signature(pack, other_public)[0]


def test_an_unsigned_pack_fails(tmp_path):
    """C4: no pack.sig is not a pass: `pack check` checks a signed pack."""
    pack, runs = _log_pack(tmp_path, key=None)
    assert not (pack / "pack.sig").exists()
    _key, public, _ = _new_key(tmp_path / "keys")
    res = _cli("pack", "check", pack, "--root", runs, "--public-key", public)
    assert res.exit_code == 5, res.output
    assert "pack.sig" in res.output and "not signed" in res.output


# ------------------------------------------------------------------------------ C5
def test_signature_holds_and_rederivation_fails(tmp_path):
    """C5: the signature alone is not the check. An input changed under the root, with the pack
    untouched, fails the re-derivation; so does a tampered verdict re-signed with the right key
    (whoever holds the key cannot sign a verdict the inputs do not give)."""
    from courant.signing import load_private
    from courant.verify.packsig import KEY_ENV, check_signature, sign_pack

    key, public, _ = _new_key(tmp_path / "keys")
    pack, runs = _log_pack(tmp_path, key)
    assert _cli("pack", "check", pack, "--root", runs, "--public-key", public).exit_code == 0

    log = runs / "icoFoam_cavity__healthy.log.gz"
    original = log.read_bytes()
    text = gzip.decompress(original).decode()
    log.write_bytes(gzip.compress(text.replace("Courant Number mean: 0", "Courant Number mean: 9",
                                               1).encode()))
    assert check_signature(pack, public)[0]
    res = _cli("pack", "check", pack, "--root", runs, "--public-key", public)
    assert res.exit_code == 5 and "input changed" in res.output, res.output
    log.write_bytes(original)

    verdict = pack / "verdict.json"
    verdict.write_text(verdict.read_text().replace('"accept"', '"reject"', 1))
    sign_pack(pack, load_private(key, KEY_ENV))
    assert check_signature(pack, public)[0]
    res = _cli("pack", "check", pack, "--root", runs, "--public-key", public)
    assert res.exit_code == 5 and "verdict differs" in res.output, res.output


# ------------------------------------------------------------------------------ C6
def test_signing_moves_no_byte(tmp_path):
    """C6: the signed pack's files are the unsigned pack's bytes plus pack.sig; `verify
    --check-pack` still passes on it; and with no key no pack.sig is written."""
    key, _public, _ = _new_key(tmp_path / "keys")
    unsigned, _runs_u = _log_pack(tmp_path / "u", key=None)
    signed, runs_s = _log_pack(tmp_path / "s", key)
    assert sorted(p.name for p in unsigned.iterdir()) == ["inputs.manifest", "report.md",
                                                           "verdict.json"]
    assert sorted(p.name for p in signed.iterdir()) == ["inputs.manifest", "pack.sig",
                                                         "report.md", "verdict.json"]
    for name in ("inputs.manifest", "report.md", "verdict.json"):
        assert (unsigned / name).read_bytes() == (signed / name).read_bytes(), name
    res = _cli("verify", "--check-pack", signed, "--root", runs_s)
    assert res.exit_code == 0, res.output
    doc = json.loads((signed / "pack.sig").read_text())
    assert doc["schema"] == "courant.pack-signature/1" and doc["signed"]["algorithm"] == "ed25519"
    assert [f["name"] for f in doc["signed"]["files"]] == ["inputs.manifest", "report.md",
                                                            "verdict.json"]


def test_signing_is_deterministic(tmp_path):
    """Ed25519 is deterministic: the same pack signed twice with one key has the same pack.sig."""
    key, _public, _ = _new_key(tmp_path / "keys")
    a, _ = _log_pack(tmp_path / "a", key)
    b, _ = _log_pack(tmp_path / "b", key)
    assert (a / "pack.sig").read_bytes() == (b / "pack.sig").read_bytes()


# ------------------------------------------------------------------------------ C7
def test_key_inside_a_repository_is_refused(tmp_path):
    """C7: as the release key, a signing key inside a repository is refused: exit 4, one line,
    before anything is judged or written."""
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    key, _public, _ = _new_key(repo / "keys")
    runs = _runs(tmp_path / "runs", "icoFoam_cavity__healthy")
    pack = tmp_path / "pack"
    res = _cli("verify", runs / "icoFoam_cavity__healthy.log.gz", "--case-json",
               runs / "icoFoam_cavity__healthy.case.json", "--pack", pack, "--sign-key", key)
    assert res.exit_code == 4, res.output
    assert "inside the repository" in res.stderr
    assert len([ln for ln in res.stderr.splitlines() if ln.strip()]) == 1
    assert not pack.exists()


def test_a_sign_key_needs_a_pack(tmp_path):
    key, _public, _ = _new_key(tmp_path / "keys")
    runs = _runs(tmp_path / "runs", "icoFoam_cavity__healthy")
    res = _cli("verify", runs / "icoFoam_cavity__healthy.log.gz", "--sign-key", key)
    assert res.exit_code == 4 and "--sign-key needs --pack" in res.stderr, res.output


def test_the_private_key_is_never_printed(tmp_path):
    """C7: neither the key file's text nor its raw private bytes appear in any output or file."""
    key, public, raw = _new_key(tmp_path / "keys")
    pem = key.read_text()
    pack, runs = _log_pack(tmp_path, key)
    res = _cli("pack", "check", pack, "--root", runs, "--public-key", public)
    seen = res.output + "".join(p.read_text() for p in pack.iterdir())
    for secret in (raw.hex(), pem.strip().splitlines()[1]):
        assert secret not in seen
    assert public in (pack / "pack.sig").read_text()


def test_the_variable_names_the_key(tmp_path):
    """C7: COURANT_PACK_SIGNING_KEY names the key as --sign-key does; the option wins."""
    key, public, _ = _new_key(tmp_path / "keys")
    runs = _runs(tmp_path / "runs", "icoFoam_cavity__healthy")
    pack = tmp_path / "pack"
    res = _cli("verify", runs / "icoFoam_cavity__healthy.log.gz", "--case-json",
               runs / "icoFoam_cavity__healthy.case.json", "--pack", pack,
               env={"COURANT_PACK_SIGNING_KEY": str(key)})
    assert res.exit_code == 0, res.output
    assert (pack / "pack.sig").is_file()
    assert _cli("pack", "check", pack, "--root", runs, "--public-key", public).exit_code == 0


# ------------------------------------------------------------------------------ C8
def test_batch_packs_are_signed(tmp_path):
    """C8: `--batch --pack --sign-key` signs every pack it writes, and each one checks."""
    key, public, _ = _new_key(tmp_path / "keys")
    runs = _runs(tmp_path / "runs", "icoFoam_cavity__healthy", "icoFoam_cavity__cfl_blowup")
    packs = tmp_path / "packs"
    res = _cli("verify", "--batch", runs, "--pack", packs, "--sign-key", key)
    assert res.exit_code in (0, 2), res.output
    written = sorted(p for p in packs.iterdir() if p.is_dir())
    assert len(written) == 2
    for pack in written:
        assert (pack / "pack.sig").is_file()
        res = _cli("pack", "check", pack, "--root", runs, "--public-key", public)
        assert res.exit_code == 0, res.output


# ------------------------------------------------------------------------------ C9, C10
def test_pack_check_exit_codes(tmp_path):
    """C9: 4 for a public key that is not 32 bytes of hex (one line on stderr); 4 for a pack
    another courant version made, refused by version after its signature holds."""
    from courant.signing import load_private
    from courant.verify.packsig import KEY_ENV, sign_pack

    key, public, _ = _new_key(tmp_path / "keys")
    pack, runs = _log_pack(tmp_path, key)
    res = _cli("pack", "check", pack, "--root", runs, "--public-key", "zz")
    assert res.exit_code == 4 and "32 bytes, hex" in res.stderr, res.output
    assert len([ln for ln in res.stderr.splitlines() if ln.strip()]) == 1

    manifest = pack / "inputs.manifest"
    from courant import __version__

    manifest.write_text(manifest.read_text().replace(f'"version":"{__version__}"',
                                                     '"version":"0.0.1"'))
    sign_pack(pack, load_private(key, KEY_ENV))
    res = _cli("pack", "check", pack, "--root", runs, "--public-key", public)
    assert res.exit_code == 4 and "0.0.1" in res.stderr, res.output


def test_a_public_key_is_hex_never_a_path(tmp_path, monkeypatch):
    """C10 (SEC070-1): a file in the working directory named after a key is never read as one."""
    key, public, _ = _new_key(tmp_path / "keys")
    pack, runs = _log_pack(tmp_path, key)
    _other, other_public, _ = _new_key(tmp_path / "other")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pinned").write_text(public)
    res = _cli("pack", "check", pack, "--root", runs, "--public-key", "pinned")
    assert res.exit_code == 4, res.output
    res = _cli("pack", "check", pack, "--root", runs, "--public-key", other_public)
    assert res.exit_code == 5 and "different key" in res.output, res.output


# ------------------------------------------------------------------------------ review fixes
def _hide_cryptography(monkeypatch):
    """As on a plain `pip install courant-dev`, which need not carry `cryptography`."""
    import sys

    for name in [n for n in sys.modules if n == "cryptography" or n.startswith("cryptography.")]:
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setitem(sys.modules, "cryptography", None)
    monkeypatch.setitem(sys.modules, "cryptography.hazmat.primitives.asymmetric.ed25519", None)


def test_without_cryptography_signing_says_so_in_one_line(tmp_path, monkeypatch):
    """Review finding: `cryptography` is not a base dependency. `verify --pack --sign-key` exits 4
    with one line naming the package, before anything is judged; never an internal error."""
    key, _public, _raw = _new_key(tmp_path / "keys")
    runs = _runs(tmp_path / "runs", "icoFoam_cavity__healthy")
    _hide_cryptography(monkeypatch)
    res = _cli("verify", runs / "icoFoam_cavity__healthy.log.gz", "--case-json",
               runs / "icoFoam_cavity__healthy.case.json", "--pack", tmp_path / "pack",
               "--sign-key", key)
    assert res.exit_code == 4, res.output
    assert "cryptography" in res.stderr and "internal error" not in res.output
    assert len([ln for ln in res.stderr.splitlines() if ln.strip()]) == 1
    assert not (tmp_path / "pack").exists()


def test_without_cryptography_pack_check_says_so_in_one_line(signed_case, monkeypatch):
    """The same for `courant pack check`: exit 4, one line naming the package, not the public
    key's fault and not an internal error."""
    pack, case, public = signed_case
    _hide_cryptography(monkeypatch)
    res = _cli("pack", "check", pack, "--root", case, "--public-key", public)
    assert res.exit_code == 4, res.output
    assert "cryptography" in res.stderr and "internal error" not in res.output
    assert len([ln for ln in res.stderr.splitlines() if ln.strip()]) == 1
    assert "--public-key" not in res.stderr
