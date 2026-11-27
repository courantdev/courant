#!/usr/bin/env python
"""Confirm a built Linux binary carries OpenSSL 3 and no other OpenSSL (since 20 Nov 2026).

    python packaging/check_openssl.py dist/agent/courant
    python packaging/check_openssl.py --glibc-max 2.28 dist/agent/courant

Reads the binary's own PyInstaller archive, the files the bootloader unpacks and loads, rather
than the build host: what is checked is what ships. Exits 1 unless

- the archive carries libssl.so.3 and libcrypto.so.3 (OpenSSL 3's sonames), and no other
  libssl or libcrypto (libssl.so.1.1, libssl.so.10, ...);
- libcrypto.so.3 carries an "OpenSSL 3." version banner;
- no bundled shared object names an OpenSSL 1.x library it needs (libssl.so.1.1,
  libcrypto.so.10, ...) or carries an OpenSSL 1.x version banner (a static copy);
- no bundled shared object has an absolute DT_RPATH (searched before the LD_LIBRARY_PATH the
  bootloader points at the unpacked libraries, so a host's library at that path would win), or
  an absolute DT_RUNPATH other than packaging/linux-python.lock's build-only prefixes.

Each version banner found is printed, so the log says which OpenSSL each library carries
(cryptography's wheel links its own OpenSSL 3 statically; that is Apache-2.0 too).

With --glibc-max X.Y it checks the glibc floor of every bundled shared object instead: each
GLIBC_2.N version it requires must be at most X.Y. (objdump on the binary itself sees only the
PyInstaller bootloader.)

Needs PyInstaller, which the build environment has.
"""

from __future__ import annotations

import re
import struct
import sys
from pathlib import Path, PurePosixPath

#: Any OpenSSL shared library, by file name.
_LIBRARY = re.compile(r"lib(?:ssl|crypto)(?:[.-].*)?")
#: OpenSSL 3's sonames, the only OpenSSL libraries allowed.
_THREE = re.compile(r"lib(?:ssl|crypto)\.so\.3")
#: A shared object, by file name (libssl.so.3, libcrypto.so.1.0.2k, _ssl.cpython-311-....so).
_SHARED = re.compile(r".*\.so(?:\.[0-9A-Za-z]+)*")
#: An OpenSSL version banner as OPENSSL_VERSION_TEXT writes it: "OpenSSL 3.5.9 30 Sep 2026",
#: "OpenSSL 1.1.1k  FIPS 25 Mar 2021", RHEL 7's "OpenSSL 1.0.2k-fips  26 Jan 2017".
_BANNER = re.compile(rb"OpenSSL (\d+)\.(\d+)\.(\d+)[a-z]{0,2}(?:-[A-Za-z]+)?(?: +[A-Za-z-]+)? +"
                     rb"\d{1,2} [A-Z][a-z]{2} \d{4}")
#: A needed-library name of OpenSSL before 3 (1.0.x, 1.1.x, RHEL 7's .10).
_OLD_NEEDED = re.compile(rb"lib(?:ssl|crypto)\.so\.(?:1\.[01](?:\.\d+[a-z]*)*|10)\x00")
#: A glibc symbol version a shared object requires, as its dynamic string table holds it.
_GLIBC = re.compile(rb"(?<=\x00)GLIBC_2\.(\d+)(?:\.\d+)?(?=\x00)")
#: packaging/linux-python.lock, whose prefixes are the only absolute RUNPATHs allowed.
LOCK = Path(__file__).resolve().with_name("linux-python.lock")

_DT_NULL, _DT_STRTAB, _DT_RPATH, _DT_RUNPATH = 0, 5, 15, 29
_PT_LOAD, _PT_DYNAMIC = 1, 2


def build_prefixes(lock: Path = LOCK) -> list[str]:
    """The lib directories of the lock's OPENSSL_PREFIX and PYTHON_PREFIX."""
    values = dict(re.findall(r"^([A-Z][A-Z0-9_]*)=(\S+)$", lock.read_text(), re.MULTILINE))
    return sorted(f"{values[k].rstrip('/')}/lib" for k in ("OPENSSL_PREFIX", "PYTHON_PREFIX")
                  if k in values)


def search_paths(data: bytes) -> dict[str, list[str]]:
    """{"RPATH": [...], "RUNPATH": [...]} of a little-endian ELF64 shared object (both Linux
    targets, x86_64 and aarch64); {} for anything else."""
    if data[:6] != b"\x7fELF\x02\x01":
        return {}
    try:
        phoff, = struct.unpack_from("<Q", data, 0x20)
        phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
        loads, dynamic = [], None
        for i in range(phnum):
            p_type, _, p_offset, p_vaddr, _, p_filesz = struct.unpack_from(
                "<IIQQQQ", data, phoff + i * phentsize)
            if p_type == _PT_LOAD:
                loads.append((p_vaddr, p_offset, p_filesz))
            elif p_type == _PT_DYNAMIC:
                dynamic = (p_offset, p_filesz)
        if dynamic is None:
            return {}
        entries = []
        for off in range(dynamic[0], dynamic[0] + dynamic[1], 16):
            tag, val = struct.unpack_from("<qQ", data, off)
            if tag == _DT_NULL:
                break
            entries.append((tag, val))
        strtab = next((v for t, v in entries if t == _DT_STRTAB), None)
        base = next((off + strtab - vaddr for vaddr, off, size in loads
                     if strtab is not None and vaddr <= strtab < vaddr + size), None)
        if base is None:
            return {}
        out: dict[str, list[str]] = {}
        for tag, val in entries:
            if tag in (_DT_RPATH, _DT_RUNPATH):
                end = data.index(b"\x00", base + val)
                key = "RPATH" if tag == _DT_RPATH else "RUNPATH"
                out.setdefault(key, []).extend(
                    p for p in data[base + val:end].decode("utf-8", "replace").split(":") if p)
        return out
    except (struct.error, ValueError):
        return {}


def path_problems(name: str, data: bytes, allowed: list[str]) -> list[str]:
    """An absolute RPATH entry, or an absolute RUNPATH entry outside `allowed`, in one object."""
    bad = []
    paths = search_paths(data)
    for p in paths.get("RPATH", []):
        if not p.startswith("$ORIGIN"):
            bad.append(f"{name} has the DT_RPATH {p}, searched before the binary's own libraries")
    for p in paths.get("RUNPATH", []):
        if not p.startswith("$ORIGIN") and p.rstrip("/") not in allowed:
            bad.append(f"{name} has the DT_RUNPATH {p}, not a build-only prefix")
    return bad


def problems(entries: dict[str, bytes], allowed: list[str] | None = None,
             ) -> tuple[list[str], list[str]]:
    """(report lines, problems) for the archive entries {name: bytes} (shared objects only are
    read); `allowed` is the absolute RUNPATHs allowed (default: the lock's prefixes)."""
    allowed = build_prefixes() if allowed is None else allowed
    report, bad = [], []
    shared = {n: d for n, d in entries.items() if _SHARED.fullmatch(PurePosixPath(n).name)}
    openssl = sorted(n for n in shared if _LIBRARY.fullmatch(PurePosixPath(n).name))
    report.append("OpenSSL libraries in the archive: " + (", ".join(openssl) or "none"))
    for base in ("libssl.so.3", "libcrypto.so.3"):
        if not any(PurePosixPath(n).name == base for n in openssl):
            bad.append(f"{base} is not in the archive")
    for name in openssl:
        if not _THREE.fullmatch(PurePosixPath(name).name):
            bad.append(f"{name} is not OpenSSL 3 (soname)")
    for name in sorted(shared):
        data = shared[name]
        banners = sorted({m.group(0).decode() for m in _BANNER.finditer(data)})
        if banners:
            report.append(f"{name}: {'; '.join(' '.join(b.split()) for b in banners)}")
        for m in _BANNER.finditer(data):
            if int(m.group(1)) < 3:
                bad.append(f"{name} carries {' '.join(m.group(0).decode().split())}")
        for m in _OLD_NEEDED.finditer(data):
            bad.append(f"{name} needs {m.group(0)[:-1].decode()}")
        if PurePosixPath(name).name == "libcrypto.so.3" and not any(
                int(m.group(1)) == 3 for m in _BANNER.finditer(data)):
            bad.append(f"{name} carries no OpenSSL 3 version banner")
        bad += path_problems(name, data, allowed)
    for name in openssl:
        paths = search_paths(shared[name])
        report.append(f"{name}: RUNPATH {':'.join(paths.get('RUNPATH', [])) or 'none'}, "
                      f"RPATH {':'.join(paths.get('RPATH', [])) or 'none'}")
    return report, sorted(set(bad))


def glibc_problems(entries: dict[str, bytes], maximum: tuple[int, int],
                   ) -> tuple[list[str], list[str]]:
    """(report lines, problems): each shared object requiring a glibc newer than `maximum`."""
    floor, worst, bad = (2, 0), "", []
    for name in sorted(entries):
        if not _SHARED.fullmatch(PurePosixPath(name).name):
            continue
        versions = {(2, int(m.group(1))) for m in _GLIBC.finditer(entries[name])}
        if not versions:
            continue
        top = max(versions)
        if top > floor:
            floor, worst = top, name
        if top > maximum:
            bad.append(f"{name} requires GLIBC_{top[0]}.{top[1]}, above "
                       f"{maximum[0]}.{maximum[1]}")
    report = [f"highest glibc version a bundled library requires: GLIBC_{floor[0]}.{floor[1]}"
              + (f" ({worst})" if worst else "")]
    return report, bad


def archive_entries(binary: str) -> dict[str, bytes]:
    """{name: bytes} of every shared object in the PyInstaller binary's archive (its binary
    entries: libraries and extension modules; symbolic links and data are not read)."""
    from PyInstaller.archive.readers import PKG_ITEM_BINARY, CArchiveReader

    archive = CArchiveReader(binary)
    return {name: archive.extract(name) for name, entry in archive.toc.items()
            if entry[-1] == PKG_ITEM_BINARY and _SHARED.fullmatch(PurePosixPath(name).name)}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    glibc = None
    if len(args) == 3 and args[0] == "--glibc-max" and re.fullmatch(r"2\.\d+", args[1]):
        glibc = (2, int(args[1].split(".")[1]))
        args = args[2:]
    if len(args) != 1 or args[0].startswith("-"):
        print("usage: check_openssl.py [--glibc-max 2.N] BINARY", file=sys.stderr)
        return 2
    entries = archive_entries(args[0])
    report, bad = problems(entries) if glibc is None else glibc_problems(entries, glibc)
    print("\n".join(report))
    if bad:
        for b in bad:
            print(f"::error::{b}")
        return 1
    print("OpenSSL 3 only: confirmed" if glibc is None
          else f"glibc floor of every bundled library: at most 2.{glibc[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
