"""Ed25519 signatures: the one implementation of signing and verifying (TRD OPS-7, SEC-5).

A release's checksums (`courant.release`) are signed with an Ed25519 key that is held outside
every repository and checked against the public key pinned in the build. The private key is read
from the file a path or an environment variable names, at the moment of signing, refused if it
lies inside a repository, and never logged, printed or copied: only its public half is written.

`cryptography` is imported only inside the functions that need it.
"""

from __future__ import annotations

import hashlib
import importlib
import os
from pathlib import Path


class SignatureError(ValueError):
    """A key or a signature that cannot be used. The message never contains key material."""


def require_cryptography(what: str) -> None:
    """Refuse, in one line, when this install has no `cryptography`: it is not a base dependency
    of courant-dev (the binary carries it; a plain `pip install courant-dev` may not), and
    without this the first signing call ends in a ModuleNotFoundError (T-PACK-SIGN review)."""
    try:
        importlib.import_module("cryptography.hazmat.primitives.asymmetric.ed25519")
    except ImportError:
        raise SignatureError(f"{what} needs the `cryptography` package, which this install does "
                             "not have: pip install 'cryptography>=42' into Courant's own "
                             "environment") from None


def file_entry(path: str | Path, label: str, key: str) -> dict:
    """One file of a signed directory: `{key: label, "bytes", "sha256"}`. The one rule both
    signed directories use, a private evaluation's `signature.json` (keyed by `path`) and an
    evidence pack's `pack.sig` (`courant.verify.packsig`, keyed by `name`)."""
    data = Path(path).read_bytes()
    return {key: label, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def changed_files(then: object, now: dict, key: str) -> str:
    """What differs between a signed block (`then`, as read from the signature file, so of any
    shape) and the block the files give now: the entries added, removed or changed, by `key`,
    comma-separated; "the signed block" when only the block's other fields differ."""
    listed = {f.get(key): f for f in then.get("files", []) if isinstance(f, dict)} \
        if isinstance(then, dict) and isinstance(then.get("files"), list) else {}
    held = {f[key]: f for f in now["files"]}
    names = sorted(str(n) for n in set(listed) | set(held) if listed.get(n) != held.get(n))
    return ", ".join(names) or "the signed block"


def repository_root(path: str | Path) -> Path | None:
    """The repository `path` lies in, if any (a parent holding `.git`, file or directory)."""
    p = Path(path).expanduser().resolve()
    for d in (p, *p.parents):
        if (d / ".git").exists():
            return d
    return None


def load_private(path: str | Path | None, env: str):
    """The Ed25519 private key at `path`, else at the file the variable `env` names."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    where = path or os.environ.get(env)
    if not where:
        raise SignatureError(f"no signing key: set {env} to the key file (H-SIGNING-KEY)")
    repo = repository_root(where)
    if repo is not None:
        raise SignatureError(f"refusing to read a signing key inside the repository at {repo}")
    where = Path(where).expanduser().resolve()
    try:
        key = load_pem_private_key(where.read_bytes(), password=None)
    except (OSError, ValueError, TypeError) as exc:
        # Never echo the file's content: only that it could not be read as a key.
        raise SignatureError(f"the signing key at {where} could not be read as an Ed25519 "
                             "private key") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise SignatureError("the signing key is not an Ed25519 key")
    return key


def public_key_hex(private_key) -> str:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def public_bytes(public_key: str | Path) -> bytes:
    """A published public key (32 bytes as hex, or a short file holding that) as raw bytes."""
    text = str(public_key)
    p = Path(text)
    if len(text) < 200 and p.is_file():
        text = p.read_text().strip()
    try:
        raw = bytes.fromhex(text.strip())
    except ValueError as exc:
        raise SignatureError("a public key is 32 bytes, hex") from exc
    if len(raw) != 32:
        raise SignatureError("a public key is 32 bytes, hex")
    return raw


def sign_with(key, data: bytes) -> tuple[str, str]:
    """(public key hex, signature hex) of `data` under a loaded private key."""
    return public_key_hex(key), key.sign(data).hex()


def sign_bytes(data: bytes, *, key_path: str | Path | None = None,
               env: str) -> tuple[str, str]:
    """(public key hex, signature hex) of `data` under the key `key_path` or `env` names."""
    return sign_with(load_private(key_path, env), data)


def public_bytes_hex(public_key: str) -> bytes:
    """A public key given as 32 bytes of hex, and only that: never a path. A pinned key read as a
    path let a file in the working directory, named after the key, supply a different key
    (security review 0.7.0, SEC070-1)."""
    try:
        raw = bytes.fromhex(str(public_key).strip())
    except ValueError as exc:
        raise SignatureError("a public key is 32 bytes, hex") from exc
    if len(raw) != 32:
        raise SignatureError("a public key is 32 bytes, hex")
    return raw


def verify_bytes(data: bytes, signature_hex: str, public_key: str) -> bool:
    """Whether `signature_hex` signs `data` under the public key, given as hex (never a path)."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        Ed25519PublicKey.from_public_bytes(public_bytes_hex(public_key)).verify(
            bytes.fromhex(signature_hex), data)
    except (InvalidSignature, ValueError, SignatureError):
        return False
    return True


__all__ = ["SignatureError", "changed_files", "file_entry", "load_private", "public_bytes",
           "public_bytes_hex", "public_key_hex", "repository_root", "require_cryptography",
           "sign_bytes", "sign_with", "verify_bytes"]
