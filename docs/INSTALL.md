# Install Courant

Courant installs four ways, and a fifth for a machine with no network. No route needs an account.
Each installs Courant into an environment of its own, with the foamlib it reads cases with, so an
environment you already use keeps its own packages. `sh install.sh --routes` prints the same
routes, from the installer itself.

Linux and macOS. The release builds a binary for four targets: `linux-x86_64`, `linux-arm64`,
`darwin-arm64` and `darwin-x86_64`. Windows (native or WSL) is not tested.

## Which route

| You have | Use |
|---|---|
| Neither Python 3.11 or 3.12, nor pipx, nor uv | 1, the installer: it needs curl only |
| pipx, and Python 3.11 or 3.12 | 2 |
| uv | 3 |
| Python 3.11 or 3.12 with venv | 4 |
| No network on the machine | Offline |

"Needs" is what must already be on the machine; "provides" is the one command that provides it on
Ubuntu (as root in a container, run it without `sudo`).

**On a Python newer than 3.12.** Courant 1.0.0 runs on Python 3.11 and 3.12 only. On a newer
Python, `pip install courant-dev` and `pipx install courant-dev` do not fail: they install 0.8.0,
which took any Python from 3.11, with 0.8.0's default and exit codes, and say nothing (uvx can run
0.8.0 the same way). `courant --version` says which you have. There, use route 1 (the binary
carries its own Python), or name a Python 3.11 or 3.12, as in route 2:
`pipx install --python python3.12 courant-dev`.

## 1. The installer: a single-file binary, no Python

- Needs: curl (or wget). Provides (Ubuntu; macOS has curl):
  `sudo apt-get update && sudo apt-get install -y curl ca-certificates`

<!-- docs-skip: downloads the installer from GitHub, which CI does not reach -->
```bash
curl -fsSL https://github.com/courantdev/courant/releases/latest/download/install.sh | sh
```

The installer checks the binary's SHA-256 against the release's `SHA256SUMS`, and the Ed25519
signature of `SHA256SUMS` against the release key it carries. On macOS it verifies the signature
with the system's own JavaScript (`osascript`) and refuses if it cannot, unless
`COURANT_REQUIRE_SIGNATURE=0`; elsewhere it uses python3 with `cryptography` or OpenSSL 3. On
Linux with neither, it says that only the checksum was checked and how to check the signature by
hand; `COURANT_REQUIRE_SIGNATURE=1` makes it refuse instead. `courant update` later installs
nothing unless the signature verifies against the key built into the binary.

The binary includes foamlib, which is GPL-3.0-only, so each binary as a whole is conveyed under
GPL-3.0-only and carries `THIRD-PARTY-LICENSES.txt`. The Python package is Apache-2.0.

## 2. pipx

- Needs: pipx, and Python 3.11 or 3.12 (Courant runs on no other). Provides (Ubuntu 24.04, with
  its Python 3.12):
  `sudo apt-get update && sudo apt-get install -y pipx`

pipx installs into the Python it runs on. Where that is 3.11 or 3.12 (Ubuntu 24.04's is 3.12):

<!-- docs-skip: installs from the package index, which CI does not reach -->
```bash
pipx install courant-dev
```

Where pipx runs on another Python (a pipx from Homebrew or from a recent Linux distribution may
run on a newer one, and there `pipx install courant-dev` installs 0.8.0, not 1.0.0, without a
word), name a Python 3.11 or 3.12 you have:

<!-- docs-skip: installs from the package index, which CI does not reach -->
```bash
pipx install --python python3.12 courant-dev
```

## 3. uvx

- Needs: uv, and curl for uv's installer. Provides: `curl -LsSf https://astral.sh/uv/install.sh | sh`

<!-- docs-skip: fetches the package from the package index, which CI does not reach -->
```bash
uvx --from courant-dev courant demo
```

uvx picks the release the Python it uses takes, so on a Python newer than 3.12 it can give you
0.8.0 (above).

## 4. pip, into a new virtual environment

Never into an environment you already use. Courant runs on Python 3.11 or 3.12; where `python3`
is newer, pip installs 0.8.0 (above), so name `python3.12` or `python3.11` in its place.

- Needs: Python 3.11 or 3.12, with venv. Provides (Ubuntu 24.04, Python 3.12):
  `sudo apt-get update && sudo apt-get install -y python3-venv`

<!-- docs-skip: builds a virtual environment and installs from the package index -->
```bash
python3 -m venv ~/courant-venv && ~/courant-venv/bin/python -m pip install 'courant-dev[mcp]'
~/courant-venv/bin/courant demo
```

The distribution is named `courant-dev` (PyPI's `courant` is an unrelated project); the import
package and the commands are `courant` and `courant-mcp`. The `mcp` extra is what `courant mcp`
needs ([MCP](MCP.md)).

## Offline: a machine with no network

On a machine with network, download these five files from one release
(https://github.com/courantdev/courant/releases): `courant-<target>` (one of the four binaries
above), `THIRD-PARTY-LICENSES-<target>.txt` (for the same target), `SHA256SUMS`,
`SHA256SUMS.sig.json` and `install.sh`. Copy them into one folder on the offline machine, and in
that folder run:

<!-- docs-skip: installs a binary from a folder a release's files were copied to -->
```bash
COURANT_FROM=. sh install.sh
```

It checks the signature and the checksum as the online route does, and downloads nothing.

## Check the install

```bash
courant doctor
courant demo
```

`courant doctor` says which Python and which install route it found, whether `courant` on your
`PATH` is this installation, whether the MCP extra is installed, and the supported OpenFOAM
versions ([Supported versions](VERSIONS.md)). It opens no network connection of its own.
`courant demo` judges four real OpenFOAM runs that ship inside Courant, on this machine. Next:
[your own case](QUICKSTART.md).
