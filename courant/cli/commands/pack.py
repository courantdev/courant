"""`courant pack check`: a signed evidence pack, checked on this machine (TRD REC-4).

    courant verify ./case --pack ./pack --sign-key ~/.courant/pack_signing_key.pem
    courant pack check ./pack --root ./case --public-key <64 hex characters>

It checks `pack.sig` against the public key you name (hex, never a path) over every file in the
pack, then re-derives the verdict from the inputs under `--root` byte for byte, as `courant verify
--check-pack` does. Both must hold.

Exit codes:
- 0 the signature verifies and the verdict re-derives byte for byte
- 4 the public key is not 32 bytes of hex, this install has no `cryptography` package to check
  a signature with, or another courant version made the pack (refused by version): one line
  says which
- 5 the pack is not signed, a byte of it or of its signature changed, it was signed with another
  key, or the verdict does not re-derive

Reads the pack and the run only: no account, no key material but the public key you name. The
command itself opens no network connection; usage counts may be recorded and sent after it
(docs/NETWORK.md).
"""

from __future__ import annotations

import sys

import typer

from courant.cli import exits
from courant.cli.guard import guarded

app = typer.Typer(help="Check a signed evidence pack on this machine (pack.sig, TRD REC-4).",
                  no_args_is_help=True, add_completion=False)


@app.callback()
def pack() -> None:
    """Check a signed evidence pack on this machine (pack.sig, TRD REC-4)."""
    # A group of one command: the callback keeps `courant pack check` a subcommand, as typer
    # would otherwise run `check` as `courant pack` itself.


@app.command("check")
@guarded("pack check")
def check(
    pack: str = typer.Argument(..., help="The pack directory (verdict.json, report.md, inputs.manifest, pack.sig)."),
    root: str = typer.Option(None, "--root", help="Where the pack's inputs live: the case directory, or the directory holding the log (default: cwd)."),
    public_key: str = typer.Option(..., "--public-key", help="The signer's Ed25519 public key, 32 bytes as hex (never a path)."),
    spec_sha256: str = typer.Option(None, "--spec-sha256", help="The hash the specification was locked at; the pack's specification must be that one."),
    debug: bool = typer.Option(False, "--debug", help="Print the traceback of an internal error."),
) -> None:
    """Verify a pack's signature on this machine, then re-derive its verdict byte for byte."""
    from courant.signing import SignatureError, public_bytes_hex
    from courant.verify.pack import OtherVersion, check_pack
    from courant.verify.packsig import check_signature

    try:
        public_bytes_hex(public_key)
    except SignatureError as exc:
        print(f"courant pack check: --public-key: {exc}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from None
    try:
        ok, message = check_signature(pack, public_key)
    except SignatureError as exc:                       # no `cryptography` in this install
        print(f"courant pack check: {exc}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from None
    if not ok:
        print("MISMATCH " + message)
        raise typer.Exit(exits.MISMATCH)
    print("OK       " + message)
    try:
        ok, message = check_pack(pack, root or ".", spec_sha256=spec_sha256)
    except OtherVersion as exc:                         # OPS-10: refused by version, not changed
        print("REFUSED  " + str(exc), file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE) from None
    print(("OK       " if ok else "MISMATCH ") + message)
    raise typer.Exit(exits.OK if ok else exits.MISMATCH)
