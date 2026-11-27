"""Entry point for the frozen agent binary.

A separate file rather than pointing PyInstaller at ``courant/cli/main.py``: the
frozen binary needs a little setup that an installed package does not, and doing
it here keeps that out of the module people import.

``COURANT_PACKAGING_SELFCHECK=tls courant`` runs the packaging's TLS self-check
instead of the CLI and exits: it imports ``ssl`` and ``hashlib`` (OpenSSL), builds
a verifying TLS context from certifi's bundle, prints the OpenSSL version and, on
Linux, the libssl and libcrypto files the process mapped, and fails unless they
come from the binary's own unpacked archive. Offline: it contacts nothing.
``packaging/test_binary.sh`` runs it, because no tested command imports ``ssl``
(HTTPS is reached only by ``courant update`` and the model door).
"""

from __future__ import annotations

import multiprocessing
import os
import sys


def tls_selfcheck() -> int:
    """0 when the bundled OpenSSL loads and verifies with certifi's bundle, else 1."""
    import hashlib
    import ssl

    import certifi

    context = ssl.create_default_context(cafile=certifi.where())
    print(f"ssl: {ssl.OPENSSL_VERSION}")
    print(f"certifi: {len(context.get_ca_certs())} CA certificates")
    print(f"hashlib: sha256 from {hashlib.sha256.__module__}")
    if context.verify_mode != ssl.CERT_REQUIRED or not context.get_ca_certs():
        print("selfcheck: the context does not verify against certifi's bundle")
        return 1
    if sys.platform.startswith("linux"):
        home = os.path.realpath(getattr(sys, "_MEIPASS", sys.prefix))
        with open("/proc/self/maps", encoding="utf-8", errors="replace") as maps:
            mapped = {f[5].strip() for f in (line.split(None, 5) for line in maps) if len(f) == 6}
        loaded = sorted(p for p in mapped
                        if os.path.basename(p).startswith(("libssl.so", "libcrypto.so")))
        for path in loaded:
            print(f"loaded: {path}")
        outside = [p for p in loaded if not os.path.realpath(p).startswith(home + os.sep)]
        if len(loaded) < 2 or outside:
            print(f"selfcheck: libssl and libcrypto are not both from {home}: "
                  f"{', '.join(outside) or 'not loaded'}")
            return 1
        print(f"selfcheck: libssl and libcrypto loaded from the binary's own archive ({home})")
    return 0


def main() -> int:
    # Without this, any library that starts a process re-executes the frozen
    # binary as if it were a fresh `courant` invocation — the classic
    # PyInstaller fork bomb. Costs nothing when nothing forks.
    multiprocessing.freeze_support()

    if os.environ.get("COURANT_PACKAGING_SELFCHECK") == "tls":
        return tls_selfcheck()

    from courant.cli.main import app

    app()
    return 0


if __name__ == "__main__":
    sys.exit(main())
