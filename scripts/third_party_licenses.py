#!/usr/bin/env python
"""Write THIRD-PARTY-LICENSES.txt for the standalone binary, or check one (H-LICENSE).

    python scripts/third_party_licenses.py --bundle BUNDLE.json -o FILE   # what the spec runs
    python scripts/third_party_licenses.py [--extra mcp] [-o FILE]         # pyproject closure
    python scripts/third_party_licenses.py --check FILE [--bundle B | --extra X]

Two ways to say what the binary carries:

- `--bundle FILE` (the build): the JSON packaging/courant.spec writes after PyInstaller's
  analysis, `{"pure"|"scripts"|"binaries"|"datas": [[name, source path], ...]}`. Every bundled
  file is mapped to the installed distribution whose RECORD lists it; Courant's own files, the
  CPython standard library and libpython are set aside; a native library no wheel installed is
  listed with its licence, taken from the build host's /usr/share/licenses/<rpm package> when
  rpm owns it (or of a package built from the same source RPM, when the owner installs none),
  else from packaging/licenses/index.json. The OpenSSL the Linux build compiles from
  source into packaging/linux-python.lock's OPENSSL_PREFIX takes the table's OpenSSL 3 entry,
  by soname, with the lock's version and URL as its source. A bundled file that maps to nothing,
  or a native library that is in neither, fails the build; so does any bundled OpenSSL 1.x
  library, a wheel's own copy included (since 20 Nov 2026: its OpenSSL and SSLeay licences are
  widely held to be incompatible with GPL-3.0, under which each binary is conveyed). When the
  Linux build compiled CPython itself, its entry adds the notices of the code CPython
  incorporates (Doc/license.rst), which CPython's LICENSE leaves out.
- otherwise: the runtime closure of `courant-dev`'s `[project].dependencies` (and each
  `--extra`), followed recursively through installed metadata with environment markers evaluated
  for the running interpreter. For tests and local use.

For each distribution, in order of normalised name: its version, its licence (the SPDX
expression, else the `License` field, else the licence classifiers), its source on PyPI, and the
full text of every licence file it installed (its dist-info, and any LICENSE*, COPYING* or
NOTICE* its RECORD lists, so vendored code such as typer's copy of Click is covered). Then the
native libraries, CPython and PyInstaller's bootloader. foamlib is GPL-3.0-only, so the header
says each binary as a whole is conveyed under GPL-3.0-only; Courant's own code stays Apache-2.0.

Deterministic and offline: it reads installed metadata, pyproject.toml, the bundle file,
packaging/linux-python.lock, git's HEAD for a development version and, on an RPM host,
`rpm -qf`. `--check FILE` exits 1 when FILE
differs from what would be written.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import textwrap
import tomllib
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

from packaging.markers import Marker
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_NAME = "THIRD-PARTY-LICENSES.txt"
SOURCE_REPO = "https://github.com/courantdev/courant"
CONTACT = "hello@courant.dev"
TABLE = Path("packaging") / "licenses" / "index.json"
#: The Linux build's OpenSSL and CPython, built from source (packaging/linux-python.sh).
LOCK = Path("packaging") / "linux-python.lock"
#: The table entry the source-built OpenSSL must resolve to.
OPENSSL_3 = "openssl-3"
#: Where packaging/linux-python.sh keeps the CPython source's Doc/license.rst, under PYTHON_PREFIX.
CPYTHON_DOC_LICENSE = Path("share") / "doc" / "python" / "license.rst"
#: The heading in it from which the notices of the code CPython incorporates begin.
INCORPORATED = "Licenses and Acknowledgements for Incorporated Software"
SHARE_LICENSES = Path("/usr/share/licenses")
RULE = "=" * 79
THIN = "-" * 79
#: Licence files in a dist-info directory when the metadata names none (older wheels).
_DIST_INFO_NAME = re.compile(r"(?i)^(?:licen[cs]e|copying|notice|authors|copyright)(?:[._-].*)?$")
#: Licence files anywhere in a distribution's RECORD (vendored code carries its own).
_RECORD_NAME = re.compile(r"^(?:LICEN[CS]E|COPYING|NOTICE)(?:[._-].*)?$")
#: The GPL version 3 text, by its first two lines.
_GPL3 = re.compile(r"GNU GENERAL PUBLIC LICENSE\s+Version 3, 29 June 2007")
#: OpenSSL before 3.0 (1.0.x, 1.1.x, RHEL 7's .10): the OpenSSL and SSLeay licences, not
#: Apache-2.0. A build that bundles one fails (since 20 Nov 2026). auditwheel renames a
#: wheel's vendored copy libssl-<hash>.so.1.1; delocate keeps libssl.1.1.dylib.
_OLD_OPENSSL = re.compile(
    r"lib(?:ssl|crypto)(?:-[0-9a-f]+)?(?:\.so)?\.(?:1\.[01](?:\.\d+[a-z]*)*|10)(?:\.dylib)?")
#: An rpm package of OpenSSL before 3.0, by its name and version ("openssl-libs 1.1.1k-12.el8").
_OLD_OPENSSL_RPM = re.compile(r"openssl\S* [01]\.")
_LIBPYTHON = re.compile(r"(?:lib)?python\d(?:\.\d+)*[a-z]*(?:\.so|\.dylib)?(?:\.\d+)*|Python")
PYINSTALLER_URL = "https://github.com/pyinstaller/pyinstaller/blob/develop/COPYING.txt"
KINDS = ("pure", "scripts", "binaries", "datas")


class LicenceError(Exception):
    """The file cannot be written truthfully."""


def normalise(name: str) -> str:
    """PEP 503 normalised name."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _text(raw: str) -> str:
    """Licence text with Unix line ends, no trailing blanks, one final newline."""
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join(line.rstrip() for line in lines).strip("\n") + "\n"


def _read(path: Path) -> str:
    return _text(path.read_text(encoding="utf-8", errors="replace"))


def _version(root: Path) -> str:
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', (root / "courant" / "__init__.py").read_text(),
                  re.MULTILINE)
    if not m:
        raise LicenceError("courant/__init__.py names no __version__")
    return m.group(1)


def _commit(root: Path) -> str | None:
    """The checkout's HEAD, for a development version (no tag names it)."""
    if shutil.which("git") is None:
        return None
    r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True,
                       timeout=30, check=False)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


# ------------------------------------------------------------------ the pyproject closure
def top_requirements(root: Path = ROOT, extras: tuple[str, ...] = ()) -> list[Requirement]:
    """The core dependencies of `courant-dev`, and those of each extra named."""
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    reqs = [Requirement(r) for r in project["dependencies"]]
    optional = project.get("optional-dependencies", {})
    for extra in extras:
        if extra not in optional:
            raise LicenceError(f"pyproject.toml has no extra {extra!r}")
        reqs += [Requirement(r) for r in optional[extra]]
    return reqs


def _applies(marker: Marker | None, extras: frozenset[str]) -> bool:
    """Whether a requirement's marker holds for this interpreter and the extras requested."""
    if marker is None:
        return True
    return any(marker.evaluate({"extra": e}) for e in sorted(extras | {""}))


def closure(reqs: list[Requirement]) -> dict[str, metadata.Distribution]:
    """{normalised name: installed distribution} of `reqs`, followed recursively."""
    found: dict[str, metadata.Distribution] = {}
    asked: dict[str, set[str]] = {}
    queue = [(r, frozenset()) for r in reqs]
    while queue:
        req, parent_extras = queue.pop(0)
        if not _applies(req.marker, parent_extras):
            continue
        key = normalise(req.name)
        want = set(req.extras)
        if key in found and want <= asked[key]:
            continue
        try:
            dist = found.get(key) or metadata.distribution(req.name)
        except metadata.PackageNotFoundError:
            raise LicenceError(f"{req.name} is in the closure and not installed") from None
        found[key] = dist
        asked.setdefault(key, set()).update(want)
        extras = frozenset(asked[key])
        for line in dist.requires or []:
            queue.append((Requirement(line), extras))
    return dict(sorted(found.items()))


# ------------------------------------------------------------------ the bundled set
def file_owners() -> dict[str, metadata.Distribution]:
    """{real path: distribution} for every file an installed distribution's RECORD lists. The
    first distribution of a name on sys.path wins, as it does at import."""
    owners: dict[str, metadata.Distribution] = {}
    seen: set[str] = set()
    for dist in metadata.distributions():
        key = normalise(dist.metadata["Name"] or "")
        if not key or key in seen:
            continue
        seen.add(key)
        for f in dist.files or []:
            owners.setdefault(os.path.realpath(dist.locate_file(f)), dist)
    return owners


def _under(path: str, dirs: list[str]) -> bool:
    return any(path == d or path.startswith(d.rstrip(os.sep) + os.sep) for d in dirs)


def _stdlib_dirs() -> list[str]:
    paths = sysconfig.get_paths()
    return sorted({os.path.realpath(paths[k]) for k in ("stdlib", "platstdlib")})


def _cpython_framework(kind: str, name: str, real: str) -> bool:
    """A resource of the running CPython's macOS framework (`Python.framework/.../Info.plist`),
    which PyInstaller bundles beside the framework's `Python` library on a python.org build
    (GitHub's macos-15 runners): part of the CPython runtime, whose licence the file lists."""
    base = os.path.realpath(sys.base_prefix)
    return (kind == "datas" and name.startswith("Python.framework/")
            and "Python.framework" in Path(base).parts and _under(real, [base]))


def _own(kind: str, name: str, real: str, root: Path) -> bool:
    """Courant's own file: under this checkout, or the `courant` package (an editable install
    may point at another checkout)."""
    if _under(real, [os.path.realpath(root)]):
        return True
    if kind in ("pure", "scripts"):
        return name == "courant" or name.startswith("courant.")
    return kind == "datas" and name.startswith("courant/")


@dataclass
class Bundle:
    dists: dict[str, metadata.Distribution] = field(default_factory=dict)
    natives: list[tuple[str, str]] = field(default_factory=list)   # (bundled name, real path)


def classify(bundle: dict, root: Path = ROOT) -> Bundle:
    """Map every bundled file to its distribution; native libraries outside any wheel apart."""
    owners = file_owners()
    stdlib = _stdlib_dirs()
    out, problems = Bundle(), []
    for kind in KINDS:
        for name, src in bundle.get(kind, []):
            if not src or not os.path.isfile(src):
                continue                       # a namespace package: no file, no code
            real = os.path.realpath(src)
            # A distribution's RECORD decides first: a virtualenv may sit inside the checkout
            # (the main checkout's .venv, a CI build venv), and its packages are not Courant's.
            dist = owners.get(real)
            if dist is not None and normalise(dist.metadata["Name"]) != "courant-dev":
                out.dists[normalise(dist.metadata["Name"])] = dist
                continue
            if _own(kind, name, real, root):
                continue
            if _under(real, stdlib) and "site-packages" not in Path(real).parts:
                continue                       # the CPython standard library
            if _cpython_framework(kind, name, real):
                continue                       # the CPython runtime's framework resources
            if kind == "binaries":
                if _LIBPYTHON.fullmatch(os.path.basename(real)):
                    continue                   # the CPython runtime itself
                out.natives.append((name, real))
                continue
            problems.append(f"{kind} {name} ({src}) belongs to no installed distribution")
    if problems:
        raise LicenceError("bundled files with no distribution:\n  " + "\n  ".join(problems))
    out.dists = dict(sorted(out.dists.items()))
    out.natives.sort()
    return out


# ------------------------------------------------------------------ licences
def declared_licence(dist: metadata.Distribution) -> str:
    """The licence a distribution declares: its SPDX expression, else its `License` field (when
    it is one short line), else its licence classifiers."""
    meta = dist.metadata
    if meta.get("License-Expression"):
        return meta["License-Expression"].strip()
    lic = (meta.get("License") or "").strip()
    if lic and "\n" not in lic and len(lic) <= 120:
        return lic
    classifiers = [c.split("::")[-1].strip() for c in sorted(meta.get_all("Classifier") or [])
                   if c.startswith("License ::")]
    return "; ".join(dict.fromkeys(classifiers)) or "not stated in the metadata (see the text)"


def licence_files(dist: metadata.Distribution) -> list[tuple[str, str]]:
    """[(path, text)] of every licence file the distribution installed: its dist-info's, and
    each LICENSE*, COPYING* or NOTICE* anywhere in its RECORD. A text identical to one already
    listed is named, not repeated."""
    paths: dict[str, Path | None] = {}
    for f in dist.files or []:
        parts = Path(str(f)).parts
        if not parts or f.suffix in (".py", ".pyc"):
            continue
        in_info = parts[0].endswith(".dist-info")
        inner = Path(*parts[1:]).as_posix() if in_info and len(parts) > 1 else str(f)
        if (in_info and (inner.startswith("licenses/")
                         or (len(parts) == 2 and _DIST_INFO_NAME.match(parts[1])))) \
                or (not in_info and _RECORD_NAME.match(parts[-1])):
            paths[inner if in_info else Path(str(f)).as_posix()] = Path(dist.locate_file(f))
    for entry in dist.metadata.get_all("License-File") or []:
        for candidate in (f"licenses/{entry}", entry):
            if candidate not in paths and dist.read_text(candidate) is not None:
                paths[candidate] = None       # read through read_text below
                break
    out: list[tuple[str, str]] = []
    seen: dict[str, str] = {}
    for name in sorted(paths):
        p = paths[name]
        text = _read(p) if p is not None else _text(dist.read_text(name) or "")
        if not text.strip():
            continue
        if text in seen:
            out.append((name, f"(the same text as {seen[text]})\n"))
            continue
        seen[text] = name
        out.append((name, text))
    return out


def _rpm(path: str) -> dict | None:
    """What rpm says owns `path` (name, version, source RPM, licence), or None off an RPM host."""
    if shutil.which("rpm") is None:
        return None
    r = subprocess.run(["rpm", "-qf", "--qf",
                        "%{NAME}\\t%{VERSION}-%{RELEASE}\\t%{SOURCERPM}\\t%{LICENSE}", path],
                       capture_output=True, text=True, timeout=30, check=False)
    fields = r.stdout.strip().split("\t")
    if r.returncode != 0 or len(fields) != 4:
        return None
    return dict(zip(("name", "version", "sourcerpm", "license"), fields))


def _upstream(sourcerpm: str) -> str:
    """A source RPM's name and upstream version, without its release:
    gcc-8.5.0-22.el8_10.src.rpm -> gcc-8.5.0."""
    return sourcerpm.removesuffix(".src.rpm").rsplit("-", 1)[0]


def _rpm_siblings(sourcerpm: str) -> list[str]:
    """The installed packages built from the same upstream source as `sourcerpm` (the same
    source package name and version, any release), by name ([] off an RPM host)."""
    if shutil.which("rpm") is None:
        return []
    r = subprocess.run(["rpm", "-qa", "--qf", "%{NAME}\\t%{SOURCERPM}\\n"], capture_output=True,
                       text=True, timeout=60, check=False)
    want = _upstream(sourcerpm)
    return sorted({name for name, _, src in (line.partition("\t")
                                             for line in r.stdout.splitlines())
                   if src and _upstream(src) == want})


def _rpm_licence_dir(rpm: dict, share: Path) -> tuple[str, str] | None:
    """(package, how it relates) whose licence directory under `share` covers the rpm package:
    its own, else that of a package built from the same upstream source (Rocky 8's libstdc++
    installs none; libgcc, from the same gcc 8.5.0 source, installs GCC's, though dnf may have
    updated it to a later release of that source)."""
    if (share / rpm["name"]).is_dir():
        return rpm["name"], ""
    for sibling in _rpm_siblings(rpm["sourcerpm"]):
        if (share / sibling).is_dir():
            return sibling, (f" ({sibling} is built from the same upstream source, "
                             f"{_upstream(rpm['sourcerpm'])})")
    return None


@dataclass
class Native:
    name: str
    libs: list[str]
    licence: str
    source: str
    texts: list[tuple[str, str]]
    origin: str


def load_table(root: Path = ROOT) -> list[dict]:
    return json.loads((root / TABLE).read_text(encoding="utf-8"))["libraries"]


def read_lock(root: Path = ROOT) -> dict[str, str]:
    """{KEY: value} of packaging/linux-python.lock (its `KEY=value` lines), {} without one."""
    path = root / LOCK
    if not path.is_file():
        return {}
    return dict(re.findall(r"^([A-Z][A-Z0-9_]*)=(\S+)$", path.read_text(encoding="utf-8"),
                           re.MULTILINE))


def _refuse_old_openssl(natives: list[tuple[str, str]],
                        others: list[tuple[str, str]] = ()) -> None:
    """Fail on any OpenSSL 1.x library (since 20 Nov 2026), whatever would provide its text:
    each of `others` (every bundled binary, a wheel's own vendored copy included) by its file
    name, and each native library outside any wheel by its file name or its rpm package."""
    old = [real for name, real in others
           if _OLD_OPENSSL.fullmatch(os.path.basename(name))
           or _OLD_OPENSSL.fullmatch(os.path.basename(real))]
    for _, real in natives:
        rpm = _rpm(real)
        if _OLD_OPENSSL.fullmatch(os.path.basename(real)) or (
                rpm and _OLD_OPENSSL_RPM.match(f"{rpm['name']} {rpm['version']}")):
            old.append(real)
    if old:
        raise LicenceError(
            "the binary bundles OpenSSL 1.x, whose OpenSSL and SSLeay licences are widely held "
            "to be incompatible with GPL-3.0, under which each binary is conveyed; build it "
            "against OpenSSL 3 (on Linux, packaging/linux-python.sh builds it):\n  "
            + "\n  ".join(sorted(set(old))))


def _table_name(real: str) -> str:
    """The name a native library is matched by in the table: its file name, or for an OpenSSL 3
    provider module (`ossl-modules/legacy.dylib`, which PyInstaller's cryptography hook bundles
    from a Homebrew OpenSSL on GitHub's macos-15-intel runners) the directory with it, since
    `legacy.dylib` alone names nothing."""
    path = Path(real)
    return f"{path.parent.name}/{path.name}" if path.parent.name == "ossl-modules" else path.name


def native_entries(natives: list[tuple[str, str]], root: Path = ROOT,
                   share: Path | None = None, lock: dict[str, str] | None = None) -> list[Native]:
    """One entry per package that provides bundled native libraries outside any wheel."""
    _refuse_old_openssl(natives)
    table = load_table(root)
    share = SHARE_LICENSES if share is None else share
    lock = read_lock(root) if lock is None else lock
    prefix = lock.get("OPENSSL_PREFIX")
    groups: dict[str, Native] = {}
    missing = []
    for _, real in natives:
        base = os.path.basename(real)
        if prefix and _under(real, [prefix]):
            # The OpenSSL packaging/linux-python.sh built from the lock's source: the table's
            # OpenSSL 3 text, found by soname, and the lock's tarball as its source.
            entry = next((e for e in table if re.fullmatch(e["match"], base)), None)
            if entry is None or entry["key"] != OPENSSL_3:
                raise LicenceError(f"{real} is under {prefix} ({LOCK.as_posix()}'s "
                                   f"OPENSSL_PREFIX) and is not an OpenSSL 3 library (by "
                                   f"soname, {TABLE.as_posix()} entry {OPENSSL_3})")
            if "lock:openssl" not in groups:
                groups["lock:openssl"] = Native(
                    f"OpenSSL {lock['OPENSSL_VERSION']}", [], entry["license"],
                    f"{lock['OPENSSL_URL']} (SHA-256 {lock['OPENSSL_SHA256']}, pinned in "
                    f"{LOCK.as_posix()}), built from that source on the build host",
                    [(f"packaging/licenses/{entry['text']}",
                      _read(root / TABLE.parent / entry["text"]))],
                    entry["origin"])
            groups["lock:openssl"].libs.append(base)
            continue
        rpm = _rpm(real)
        found = _rpm_licence_dir(rpm, share) if rpm else None
        if found:
            pkg, why = found
            files = sorted(p for p in (share / pkg).rglob("*") if p.is_file())
            key = f"rpm:{rpm['name']}"
            if key not in groups:
                groups[key] = Native(
                    f"{rpm['name']} {rpm['version']}", [], rpm["license"],
                    f"the source RPM {rpm['sourcerpm']}, from the build host distribution's "
                    "source repositories",
                    [(p.relative_to(share).as_posix(), _read(p)) for p in files],
                    f"{share}/{pkg} on the build host{why}")
            groups[key].libs.append(base)
            continue
        entry = next((e for e in table if re.fullmatch(e["match"], _table_name(real))), None)
        if entry is None:
            missing.append(real)
            continue
        key = f"table:{entry['key']}"
        if key not in groups:
            groups[key] = Native(entry["name"], [], entry["license"], entry["source"],
                                 [(f"packaging/licenses/{entry['text']}",
                                   _read(root / TABLE.parent / entry["text"]))],
                                 entry["origin"])
        groups[key].libs.append(base)
    if missing:
        raise LicenceError("bundled native libraries with no licence text (no wheel, no "
                           f"{share}/<package>, no entry in {TABLE}):\n  " + "\n  ".join(missing))
    for g in groups.values():
        g.libs = sorted(set(g.libs))
    return [groups[k] for k in sorted(groups)]


def cpython_licence() -> tuple[str, str]:
    """(where, text) of the running CPython's LICENSE.txt, read as UTF-8."""
    stdlib = Path(sysconfig.get_paths()["stdlib"])
    major_minor = f"{sys.version_info.major}.{sys.version_info.minor}"
    candidates = [stdlib / "LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt",
                  stdlib.parent / "LICENSE.txt"]
    for share in (SHARE_LICENSES, Path("/usr/share/doc")):
        for d in sorted(share.glob(f"python{major_minor}*")) + sorted(share.glob("python3*")):
            candidates += [d / "LICENSE", d / "LICENSE.txt"]
    for c in candidates:
        if c.is_file():
            return c.name, _read(c)
    raise LicenceError("the CPython licence (LICENSE.txt) was not found; looked in "
                       + ", ".join(str(c) for c in candidates))


def cpython_source(py_version: str, root: Path = ROOT) -> str:
    """Where the source of this CPython is: the distribution's source RPM when rpm owns the
    standard library, the lock's tarball when packaging/linux-python.sh built it, else
    python.org."""
    rpm = _rpm(str(Path(sysconfig.get_paths()["stdlib"]) / "os.py"))
    if rpm:
        return (f"the build host distribution's source RPM {rpm['sourcerpm']}, from its source "
                "repositories")
    lock = read_lock(root)
    if _lock_built_python(py_version, lock):
        return (f"{lock['PYTHON_URL']} (SHA-256 {lock['PYTHON_SHA256']}, pinned in "
                f"{LOCK.as_posix()})")
    return f"https://www.python.org/downloads/release/python-{py_version.replace('.', '')}/"


def _lock_built_python(py_version: str, lock: dict[str, str]) -> bool:
    """Whether the running CPython is the one packaging/linux-python.sh built from the lock."""
    return bool(lock.get("PYTHON_PREFIX") and lock.get("PYTHON_VERSION") == py_version
                and os.path.realpath(sys.base_prefix) == os.path.realpath(lock["PYTHON_PREFIX"]))


def cpython_incorporated(py_version: str, root: Path = ROOT) -> list[tuple[str, str]]:
    """[(where, text)]: the notices of the code CPython incorporates (libmpdec, SipHash, dtoa,
    ...), the section of its Doc/license.rst from INCORPORATED on, when packaging/linux-python.sh
    built the running CPython and kept that file; [] for any other CPython. CPython's LICENSE
    leaves these notices out."""
    lock = read_lock(root)
    if not _lock_built_python(py_version, lock):
        return []
    path = Path(lock["PYTHON_PREFIX"]) / CPYTHON_DOC_LICENSE
    if not path.is_file():
        raise LicenceError(f"{path} is missing: packaging/linux-python.sh keeps the CPython "
                           "source's Doc/license.rst there, for the notices of the code it "
                           "incorporates")
    text = _read(path)
    at = text.find(INCORPORATED)
    if at < 0:
        raise LicenceError(f"{path} has no section {INCORPORATED!r}")
    return [(f"Doc/license.rst of the CPython source: {INCORPORATED}", text[at:])]


def pyinstaller_licence() -> tuple[str, list[tuple[str, str]]]:
    """(version or '', [(path, text)]) of PyInstaller, whose bootloader the binary carries."""
    try:
        dist = metadata.distribution("pyinstaller")
    except metadata.PackageNotFoundError:
        return "", []
    return dist.version, licence_files(dist)


# ------------------------------------------------------------------ the file
def _entry(title: str, rows: list[tuple[str, str]], texts: list[tuple[str, str]]) -> list[str]:
    out = [RULE, title]
    out += [f"{k}: {v}" for k, v in rows]
    for name, text in texts:
        out += [THIN, f"[{name}]", "", text.rstrip("\n")]
    out.append("")
    return out


def render(root: Path = ROOT, extras: tuple[str, ...] = (), bundle: dict | None = None) -> str:
    """The whole file, as text: from the bundled set when `bundle` is given, else from the
    pyproject closure."""
    version = _version(root)
    natives: list[Native] = []
    if bundle is not None:
        _refuse_old_openssl([], [(name, os.path.realpath(src))
                                 for name, src in bundle.get("binaries", []) if src])
        found = classify(bundle, root)
        dists = found.dists
        natives = native_entries(found.natives, root)
    else:
        dists = closure(top_requirements(root, extras))
    dists = {k: d for k, d in dists.items() if k != "pyinstaller"}   # its own entry, below
    if "foamlib" not in dists:
        raise LicenceError("foamlib is not in the set: the header's GPL-3.0 terms would not hold")
    entries = []
    for key, dist in dists.items():
        texts = licence_files(dist)
        if not texts:
            raise LicenceError(f"{dist.metadata['Name']} {dist.version} installed no licence text")
        entries.append((key, dist, declared_licence(dist), texts))
    if not any(_GPL3.search(t) for *_, texts in entries for _, t in texts):
        raise LicenceError("the GPL version 3 text is not among the licence texts")
    py_where, py_text = cpython_licence()
    py_version = platform.python_version()
    pi_version, pi_texts = pyinstaller_licence()

    if bundle is not None:
        what = (f"the {len(entries)} Python distributions PyInstaller bundled from the build "
                "environment, listed below, each with the full text of its licence"
                + (f", and the {sum(len(n.libs) for n in natives)} native libraries it bundled "
                   "from the build host outside any wheel" if natives else ""))
    else:
        scope = "core dependencies" + (f" and of the extra(s) {', '.join(extras)}"
                                       if extras else "")
        what = (f"the runtime closure of the Python package `courant-dev`'s {scope}: the "
                f"{len(entries)} distributions listed below, each with the full text of its "
                "licence")
    if ".dev" in version or "+" in version:
        commit = _commit(root)
        where = (f"at the commit {commit}" if commit
                 else "at the commit this binary was built from")
    else:
        where = f"at the release tag v{version}"
    pi_source = "https://github.com/pyinstaller/pyinstaller" + (
        f" (tag v{pi_version})" if pi_version else "")
    paragraphs = [
        ("What the binary contains. Each `courant` binary built by packaging/courant.spec is one "
         "file that carries Courant's own code (Apache License 2.0; LICENSE and NOTICE in "
         f"{SOURCE_REPO}), the CPython {py_version} runtime (PSF License), PyInstaller's "
         f"bootloader (GPL-2.0-or-later with the bootloader exception) and {what}."),
        ("The terms of the binary. The binary contains foamlib, which is licensed GPL-3.0-only. "
         "Each binary as a whole is therefore conveyed under the GNU General Public License, "
         "version 3 only (GPL-3.0-only); its text is reproduced in foamlib's entry below. "
         "Courant's own code remains licensed under the Apache License 2.0, which is compatible "
         "with GPL-3.0, and every other component keeps its own licence, given below."),
        (f"Where the corresponding source is. Courant's source is at {SOURCE_REPO} {where}. "
         "The source of each listed distribution is at its PyPI page, and of each native "
         "library where its entry says (`Source:`). CPython's source is at "
         f"{cpython_source(py_version, root)}; PyInstaller's at {pi_source}. On request "
         f"({CONTACT}), Courant will mirror the source distributions of the GPL-licensed "
         "components listed here."),
        ("The Python package. `courant-dev` on PyPI is Courant's own code only, under the Apache "
         "License 2.0: it depends on these distributions but does not include them, and pip "
         "installs each one under its own licence."),
    ]
    lines = ["Courant: third-party software in the standalone binary", RULE, ""]
    for para in paragraphs:
        lines += textwrap.wrap(para, width=79, break_long_words=False, break_on_hyphens=False)
        lines.append("")
    lines += [RULE, "Contents (name, version, licence)", THIN]
    lines += [f"{dist.metadata['Name']} {dist.version}: {lic}" for _, dist, lic, _ in entries]
    lines += [f"{n.name} (native: {', '.join(n.libs)}): {n.licence}" for n in natives]
    lines += [f"CPython {py_version}: PSF-2.0 (Python Software Foundation License)",
              "PyInstaller bootloader"
              + (f" {pi_version}" if pi_version else "")
              + ": GPL-2.0-or-later WITH Bootloader-exception", ""]
    for _, dist, lic, texts in entries:
        name = dist.metadata["Name"]
        lines += _entry(f"{name} {dist.version}",
                        [("License", lic),
                         ("Source",
                          f"https://pypi.org/project/{normalise(name)}/{dist.version}/#files")],
                        texts)
    for n in natives:
        lines += _entry(f"{n.name} (native library: {', '.join(n.libs)})",
                        [("License", n.licence), ("Source", n.source), ("Text from", n.origin)],
                        n.texts)
    lines += _entry(f"CPython {py_version} (the Python runtime)",
                    [("License", "PSF-2.0 (Python Software Foundation License)"),
                     ("Source", cpython_source(py_version, root))],
                    [(py_where, py_text), *cpython_incorporated(py_version, root)])
    if pi_texts:
        lines += _entry(f"PyInstaller {pi_version} (its bootloader is in the binary)",
                        [("License", "GPL-2.0-or-later WITH Bootloader-exception"),
                         ("Source", f"https://pypi.org/project/pyinstaller/{pi_version}/#files")],
                        pi_texts)
    else:
        lines += _entry("PyInstaller (its bootloader is in the binary)",
                        [("License", "GPL-2.0-or-later WITH Bootloader-exception"),
                         ("Text", PYINSTALLER_URL)],
                        [("note", ("PyInstaller was not installed where this file was written. Its "
                                   "bootloader is licensed\nunder the GNU General Public License "
                                   "version 2 or later, with an exception that\nallows the "
                                   "bootloader to be distributed in programs under any licence. "
                                   f"The full\ntext is at {PYINSTALLER_URL}\n"))])
    return "\n".join(lines).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-o", "--output", type=Path, help="write here (default: standard output)")
    ap.add_argument("--check", type=Path, metavar="FILE",
                    help="exit 1 unless FILE is exactly what would be written")
    ap.add_argument("--bundle", type=Path, metavar="FILE",
                    help="the bundled set packaging/courant.spec writes after its analysis")
    ap.add_argument("--extra", action="append", default=[],
                    help="with no --bundle: also the closure of this pyproject extra")
    args = ap.parse_args(argv)
    try:
        bundle = (json.loads(args.bundle.read_text(encoding="utf-8"))
                  if args.bundle is not None else None)
        text = render(ROOT, tuple(sorted(set(args.extra))), bundle)
    except (LicenceError, OSError, ValueError) as exc:
        print(f"third_party_licenses: {exc}", file=sys.stderr)
        return 1
    if args.check is not None:
        if not args.check.is_file() or args.check.read_bytes() != text.encode():
            print(f"third_party_licenses: {args.check} differs from what would be written",
                  file=sys.stderr)
            return 1
        print(f"third_party_licenses: {args.check} is current")
        return 0
    if args.output is None:
        sys.stdout.write(text)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(text.encode())
        print(f"third_party_licenses: wrote {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
