"""A signed evidence pack (TRD REC-4): `pack.sig`, checked offline.

`pack.sig` (`courant.pack-signature/1`) is canonical JSON:

    {"schema": "courant.pack-signature/1",
     "signed": {"algorithm": "ed25519", "files": [{"name", "bytes", "sha256"}, ...]},
     "public_key": <32 bytes, hex>, "signature": <64 bytes, hex>}

The signature is over the canonical JSON of `signed`: the size and SHA-256 of every file in the
pack (`verdict.json`, `report.md`, `inputs.manifest`, and `spec.json` when there is one), exactly
the files `write_pack` wrote in that run (`own_names`: the manifest's meta names `spec.json`
when there is one). A check holds the signed names to that set, so a file left in the directory
by an earlier run is never covered, and a pack directory that holds anything else is refused
before a signed pack is judged or written (`foreign`; a spec.json is the pack's only where the
manifest there names it). The
manifest names every input by its hash and the tool's version; the verdict names its checks mode
and the specification's hash. So one signature covers the pack and, through it, the inputs.

Signing and verifying are `courant.signing`'s, the one implementation the release checksums use,
and so is each file's entry and the list of what changed since signing (`file_entry`,
`changed_files`, shared with a private evaluation's `signature.json`). The two
signed directories differ on purpose in what they hold: an evaluation's directory has a `packs/`
tree, covered through its manifest, so it signs the regular files beside the report; a pack is
flat, so anything in it that is not a regular file (a link, a directory) is refused. A pack also
names its files by `name`, an evaluation by `path`.

Signing and checking need the `cryptography` package; an install without it is told so in one
line (`signing.require_cryptography`), never with an internal error.

The key and the public key:
the key is an Ed25519 key held outside every repository, read at the moment of signing from the
file `--sign-key` or `COURANT_PACK_SIGNING_KEY` names, and never printed. Verifying reads the
pack and the public key the reviewer names (hex, never a path), and nothing else: no network.

A valid signature says the holder of that key wrote these bytes. It does not say the verdict is
right: `courant pack check` also re-derives the verdict from the inputs (`pack.check_pack`).
"""

from __future__ import annotations

import json
from pathlib import Path

from courant import signing
from courant.verify.schema import canonical_json

SIG = "pack.sig"
SIG_SCHEMA = "courant.pack-signature/1"
ALGORITHM = "ed25519"
KEY_ENV = "COURANT_PACK_SIGNING_KEY"


def load_key(path: str | Path | None = None):
    """The pack signing key at `path`, else at the file `COURANT_PACK_SIGNING_KEY` names, read as
    the release key is (`signing.load_private`: refused inside a repository, never printed).
    None when neither names one: the pack is then written unsigned, as before REC-4."""
    import os

    if not path and not os.environ.get(KEY_ENV):
        return None
    signing.require_cryptography("signing a pack")
    return signing.load_private(path, KEY_ENV)


def _signed(pack: Path, names=None) -> dict:
    """What a signature covers: the named files (`names`, as `write_pack` wrote them), else every
    entry of the pack directory but `pack.sig`, by name, size and SHA-256. An entry that is a
    link or not a regular file is refused (SignatureError): a pack holds its own files and
    nothing else."""
    files = []
    paths = (sorted(pack.iterdir(), key=lambda p: p.name) if names is None
             else [pack / n for n in sorted(names)])
    for p in paths:
        if p.name == SIG:
            continue
        if p.is_symlink() or not p.is_file():
            raise signing.SignatureError(f"{p.name} is a link or not a file; a pack holds only "
                                         "its own files")
        files.append(signing.file_entry(p, p.name, "name"))
    return {"algorithm": ALGORITHM, "files": files}


def own_names(pack: Path) -> set[str]:
    """The pack's own files, as its manifest says `write_pack` wrote them: verdict.json,
    report.md, inputs.manifest, and spec.json when the manifest's meta names it. Raises
    `pack.ManifestError` or OSError when the manifest cannot be read."""
    from courant.verify.pack import names_of, read_manifest

    _entries, meta = read_manifest(pack)
    return names_of(meta)


def foreign(pack_dir: str | Path) -> list[str]:
    """The entries of a pack directory that no pack wrote there, sorted; [] for a directory not
    there. A pack's own are `pack.PACK_NAMES` and pack.sig, but spec.json only where the
    manifest there names it (`pack.written_names`): a spec.json no pack wrote is the user's
    (review finding p-1). A signed pack is written only where this is empty: its signature then
    covers the whole directory, and `pack check` passes on the pack just written."""
    from courant.verify.pack import PACK_NAMES, SPEC, written_names

    pack = Path(pack_dir)
    if pack.is_symlink() or not pack.is_dir():
        return []
    ours = ({n for n in PACK_NAMES if n != SPEC} | written_names(pack)) | {SIG}
    return sorted(p.name for p in pack.iterdir() if p.name not in ours)


def refuse_foreign(pack_dir: str | Path) -> None:
    """SignatureError, in one sentence naming what is there, when `foreign` is not empty."""
    found = foreign(pack_dir)
    if found:
        shown = ", ".join(found[:3]) + (f" and {len(found) - 3} more" if len(found) > 3 else "")
        raise signing.SignatureError(
            f"the pack directory {Path(pack_dir).name} holds {shown}, which no pack wrote there; a "
            "signed pack is written to a directory that holds only its own files: name an "
            "empty or new directory")


def _message(block: dict) -> bytes:
    return canonical_json(block).encode()


def sign_pack(pack_dir: str | Path, key, names=None) -> Path:
    """Write `pack.sig` with a loaded key (`load_key`) over `names`, the files `write_pack` wrote
    in this run; with none given, over the pack's own set as its manifest names it
    (`own_names`)."""
    from courant.verify.pack import _write

    pack = Path(pack_dir)
    block = _signed(pack, own_names(pack) if names is None else names)
    public, signature = signing.sign_with(key, _message(block))
    doc = {"schema": SIG_SCHEMA, "signed": block, "public_key": public, "signature": signature}
    _write(pack / SIG, canonical_json(doc).encode())
    return pack / SIG


def check_signature(pack_dir: str | Path, public_key: str) -> tuple[bool, str]:
    """(ok, why): `pack.sig` is a signature, under the public key the reviewer names, over the
    pack's files exactly as they are. Any byte changed in a file, in the manifest or in pack.sig
    itself, a file added or removed, or another key, fails. `public_key` is 32 bytes of hex and
    never a path; one that is not, or an install without `cryptography`, raises SignatureError
    (the caller's exit 4)."""
    want = signing.public_bytes_hex(public_key).hex()
    signing.require_cryptography("checking a pack's signature")
    pack = Path(pack_dir)
    sig = pack / SIG
    if sig.is_symlink() or not sig.is_file():
        return False, f"{SIG} is not present: the pack is not signed"
    raw = sig.read_bytes()
    try:
        doc = json.loads(raw.decode("utf-8"))
        canonical = isinstance(doc, dict) and canonical_json(doc).encode() == raw
    except (UnicodeDecodeError, ValueError, RecursionError):
        doc, canonical = None, False
    if not canonical or doc.get("schema") != SIG_SCHEMA or set(doc) != {
            "schema", "signed", "public_key", "signature"}:
        return False, f"{SIG} is not a {SIG_SCHEMA} document as courant writes it"
    block, key, signature = doc["signed"], doc["public_key"], doc["signature"]
    if not isinstance(block, dict) or block.get("algorithm") != ALGORITHM:
        return False, f"{SIG} is not an Ed25519 signature"
    if key != want:
        return False, (f"{SIG} was signed with a different key than the one you named "
                       f"({str(key)[:16]}, not {want[:16]})")
    try:
        lower = isinstance(signature, str) and bytes.fromhex(signature).hex() == signature
    except ValueError:
        lower = False
    if not lower or not signing.verify_bytes(_message(block), signature, want):
        return False, "the signature does not verify"
    from courant.verify.pack import ManifestError

    try:
        now = _signed(pack)
        own = own_names(pack)
    except (signing.SignatureError, ManifestError, OSError) as exc:
        return False, str(exc) if isinstance(exc, (signing.SignatureError, ManifestError)) \
            else f"the pack cannot be read: {type(exc).__name__}"
    files = block.get("files")
    signed = {f.get("name") for f in files if isinstance(f, dict)} \
        if isinstance(files, list) else set()
    if signed != own:
        return False, (f"the signature covers {', '.join(sorted(map(str, signed))) or 'nothing'}"
                       f", and the pack's own files are {', '.join(sorted(own))}")
    if now != block:
        return False, f"changed since signing: {signing.changed_files(block, now, 'name')}"
    return True, (f"signature verifies: {len(now['files'])} files signed by key {want[:16]}")


__all__ = ["ALGORITHM", "KEY_ENV", "SIG", "SIG_SCHEMA", "check_signature", "foreign", "load_key",
           "own_names", "refuse_foreign", "sign_pack"]
