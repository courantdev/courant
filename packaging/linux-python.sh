#!/usr/bin/env bash
# The shared CPython the Linux binaries are built with, against OpenSSL 3 (since 20 Nov 2026).
#
#     bash packaging/linux-python.sh        # as root, inside rockylinux/rockylinux:8
#
# Why not dnf's python3.11: Rocky 8 links it to its OpenSSL 1.1.1, whose OpenSSL/SSLeay licence
# is widely held to be incompatible with GPL-3.0, and each binary is conveyed under GPL-3.0-only
# because it carries foamlib (NOTICE). OpenSSL 3 is Apache-2.0. Why still Rocky 8: the
# glibc floor stays 2.28 (RHEL 8 login nodes), and PyInstaller needs a shared libpython, which
# manylinux's static CPythons do not have (release.yml says more).
#
# What it does, from packaging/linux-python.lock and nothing else:
#   1. dnf installs the build dependencies only (below);
#   2. downloads the pinned OpenSSL LTS and CPython 3.11 sources and checks each SHA-256;
#   3. builds OpenSSL shared into OPENSSL_PREFIX, with a RUNPATH to its own lib;
#   4. builds CPython --enable-shared into PYTHON_PREFIX against that OpenSSL, with RUNPATHs to
#      both libraries, and creates /opt/build-venv from it;
#   5. fails unless `import ssl` reports OpenSSL 3, every extension the binary may import was
#      built, and no library carries an old-style DT_RPATH;
#   6. keeps the source's Doc/license.rst (the notices of the code CPython incorporates, which
#      its LICENSE leaves out) in PYTHON_PREFIX for scripts/third_party_licenses.py.
# Both prefixes are under /opt/courant-build, a path that exists only in the build container.
# PyInstaller copies each library with its RUNPATH unchanged on Linux, so the shipped _ssl,
# libssl and libcrypto still name these directories: no user's host has them, so the loader
# never finds a host OpenSSL there, and a RUNPATH (unlike an RPATH) comes after the
# LD_LIBRARY_PATH the PyInstaller bootloader points at the binary's own unpacked libraries.
# OpenSSL's compiled-in OPENSSLDIR and MODULESDIR are under the same prefix, so the binary reads
# no host openssl.cnf and loads no host provider from their default paths; like any OpenSSL it
# still honours OPENSSL_CONF and OPENSSL_MODULES when the user sets them.
# The network is used for dnf and the two pinned downloads only. Fixed flags, LC_ALL=C, no
# CFLAGS/LDFLAGS from the caller, SOURCE_DATE_EPOCH from the lock. LINUX_PYTHON_JOBS sets the
# make parallelism (default: nproc; a container limited with --cpus still reports the host's
# cores, so pass it there).
#
# Build dependencies, and what is left out on purpose:
#   gcc make            the compilers (gcc brings binutils, whose objdump the glibc check uses)
#   perl and perl(IPC::Cmd) perl(Data::Dumper) perl(File::Compare) perl(File::Copy)
#   perl(FindBin) perl(Time::Piece)   what OpenSSL 3's Configure and build scripts load, named
#                       by module so dnf picks the RHEL 8 package that has each
#   zlib bzip2 xz libffi sqlite expat (-devel)   zlib, _bz2, _lzma, _ctypes, _sqlite3, pyexpat
#   tar xz curl         to fetch and unpack the sources
#   findutils           find, for the RUNPATH check (the base image has none)
# Not readline or ncurses: nothing Courant imports needs the readline or curses modules (they
# serve the interactive interpreter), so CPython builds without them and the binary cannot
# carry them. Not tk, gdbm or libuuid either: tkinter is excluded by the spec, dbm is unused,
# and uuid falls back to pure Python.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
lockfile="$here/linux-python.lock"

die() { echo "linux-python: $*" >&2; exit 1; }

# One value of the lock: the line KEY=value, read as data (the lock is never sourced).
lock() {
  local v
  v="$(sed -n "s/^$1=//p" "$lockfile")"
  [ -n "$v" ] || die "$1 is not in $lockfile"
  printf '%s' "$v"
}

[ "$(id -u)" = 0 ] || die "run as root (inside rockylinux/rockylinux:8)"
grep -q '^VERSION_ID="8' /etc/os-release || die "this builds the RHEL 8 (glibc 2.28) floor; run it in rockylinux/rockylinux:8"

OPENSSL_VERSION="$(lock OPENSSL_VERSION)"
OPENSSL_URL="$(lock OPENSSL_URL)"
OPENSSL_SHA256="$(lock OPENSSL_SHA256)"
OPENSSL_PREFIX="$(lock OPENSSL_PREFIX)"
PYTHON_VERSION="$(lock PYTHON_VERSION)"
PYTHON_URL="$(lock PYTHON_URL)"
PYTHON_SHA256="$(lock PYTHON_SHA256)"
PYTHON_PREFIX="$(lock PYTHON_PREFIX)"
SOURCE_DATE_EPOCH="$(lock SOURCE_DATE_EPOCH)"
VENV=/opt/build-venv
JOBS="${LINUX_PYTHON_JOBS:-$(nproc)}"

export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH
unset CFLAGS CPPFLAGS CXXFLAGS LDFLAGS LIBS PKG_CONFIG_PATH PYTHONHOME PYTHONPATH

echo "linux-python: OpenSSL $OPENSSL_VERSION -> $OPENSSL_PREFIX; CPython $PYTHON_VERSION -> $PYTHON_PREFIX; make -j$JOBS"

dnf install -y -q \
  gcc make tar xz curl findutils \
  perl-interpreter 'perl(IPC::Cmd)' 'perl(Data::Dumper)' 'perl(File::Compare)' \
  'perl(File::Copy)' 'perl(FindBin)' 'perl(Time::Piece)' \
  zlib-devel bzip2-devel xz-devel libffi-devel sqlite-devel expat-devel

work="$(mktemp -d /tmp/linux-python.XXXXXX)"
trap 'rm -rf "$work"' EXIT

fetch() {   # URL SHA256 FILE
  curl -fsSL --proto '=https' --tlsv1.2 --retry 3 -o "$work/$3" "$1"
  echo "$2  $work/$3" | sha256sum -c --quiet - || die "$3: SHA-256 does not match $lockfile"
  echo "linux-python: $3 matches its pinned SHA-256"
}
fetch "$OPENSSL_URL" "$OPENSSL_SHA256" openssl.tar.gz
fetch "$PYTHON_URL" "$PYTHON_SHA256" python.tar.xz

# ---- OpenSSL: shared, its own lib on the RUNPATH (--enable-new-dtags: RHEL 8's ld writes an
# RPATH otherwise, which the loader searches before LD_LIBRARY_PATH). OPENSSLDIR is under the
# build-only prefix, so the binary reads no host OpenSSL configuration at its default path:
# RHEL 8's, RHEL 9's (which carries Red Hat-only directives an upstream OpenSSL rejects) and
# Debian's differ, and Courant's HTTPS goes through httpx, which trusts certifi's bundle. `install_sw` installs the libraries, headers and the
# openssl command, nothing in OPENSSLDIR and no manual pages.
mkdir "$work/openssl"
tar -xzf "$work/openssl.tar.gz" -C "$work/openssl" --strip-components=1
(
  cd "$work/openssl"
  ./Configure --prefix="$OPENSSL_PREFIX" --openssldir="$OPENSSL_PREFIX/ssl" --libdir=lib \
    shared no-tests "-Wl,-rpath,$OPENSSL_PREFIX/lib" -Wl,--enable-new-dtags
  make -s -j"$JOBS"
  make -s install_sw
)
"$OPENSSL_PREFIX/bin/openssl" version | grep -q "^OpenSSL $OPENSSL_VERSION " \
  || die "$OPENSSL_PREFIX/bin/openssl is not OpenSSL $OPENSSL_VERSION"

# ---- CPython: shared libpython (PyInstaller refuses a static one), linked to that OpenSSL with
# its RUNPATH (--with-openssl-rpath=auto; --enable-new-dtags makes every rpath a RUNPATH),
# libpython's own RUNPATH, the system expat and libffi so
# each is listed with its own licence. No PGO or LTO: they run the test suite and are not
# deterministic. OPT is CPython's default without -g: the binary carries libpython and every
# extension unstripped (strip breaks macOS signatures, so the spec never strips), and the debug
# information made the linux-arm64 binary 54.6 MB against 43.8 MB without it (19 Nov 2026).
mkdir "$work/python"
tar -xJf "$work/python.tar.xz" -C "$work/python" --strip-components=1
(
  cd "$work/python"
  ./configure --prefix="$PYTHON_PREFIX" --enable-shared \
    --with-openssl="$OPENSSL_PREFIX" --with-openssl-rpath=auto \
    --with-system-expat --with-system-ffi --with-ensurepip=install \
    OPT="-DNDEBUG -fwrapv -O3 -Wall" LDFLAGS="-Wl,-rpath,$PYTHON_PREFIX/lib -Wl,--enable-new-dtags"
  make -s -j"$JOBS"
  make -s install
  # CPython's LICENSE has the PSF, BeOpen, CNRI and CWI terms only; the notices of the code it
  # incorporates (libmpdec in _decimal, SipHash, dtoa, the blake2 and SHA-3 code, ...) are in
  # Doc/license.rst, from the same checked tarball.
  install -D -m 644 Doc/license.rst "$PYTHON_PREFIX/share/doc/python/license.rst"
)

# No old-style DT_RPATH anywhere: it would be searched before LD_LIBRARY_PATH, so a bundled
# library could load a host's copy from its path. readelf is binutils', which gcc brings.
rpath="$(find "$OPENSSL_PREFIX" "$PYTHON_PREFIX" -type f \( -name '*.so*' -o -perm -u+x \) \
  -exec sh -c 'readelf -d "$1" 2>/dev/null | grep -q "(RPATH)" && echo "$1"' _ {} \;)"
[ -z "$rpath" ] || die "built with a DT_RPATH (not RUNPATH): $rpath"
echo "linux-python: RUNPATH of _ssl: $(readelf -d "$(find "$PYTHON_PREFIX" -name '_ssl.*.so')" | sed -n 's/.*(RUNPATH).*\[\(.*\)\]/\1/p')"

py="$PYTHON_PREFIX/bin/python${PYTHON_VERSION%.*}"
"$py" - "$PYTHON_VERSION" "$OPENSSL_PREFIX" <<'PY' || die "the built CPython fails its checks (above)"
import platform, ssl, sys
want, prefix = sys.argv[1], sys.argv[2]
assert platform.python_version() == want, platform.python_version()
print("linux-python: ssl.OPENSSL_VERSION =", ssl.OPENSSL_VERSION)
assert ssl.OPENSSL_VERSION.startswith("OpenSSL 3."), ssl.OPENSSL_VERSION
assert ssl.get_default_verify_paths().openssl_cafile.startswith(prefix + "/"), \
    ssl.get_default_verify_paths()
# Every extension the binary may import; CPython's build skips one whose library is missing and
# still succeeds.
import _bz2, _ctypes, _decimal, _hashlib, _lzma, _sqlite3, _ssl  # noqa: F401
import pyexpat, zlib  # noqa: F401
PY
echo "linux-python: OpenSSL linked by _ssl:"
ldd "$("$py" -c 'import _ssl; print(_ssl.__file__)')" | grep -E 'lib(ssl|crypto)'
ldd "$("$py" -c 'import _ssl; print(_ssl.__file__)')" | grep -E 'lib(ssl|crypto)' \
  | grep -v "=> $OPENSSL_PREFIX/lib/" && die "_ssl links an OpenSSL outside $OPENSSL_PREFIX"

"$py" -m venv "$VENV"
"$VENV/bin/python" -c "import ssl; print(ssl.OPENSSL_VERSION)" | grep -q '^OpenSSL 3\.' \
  || die "$VENV does not report OpenSSL 3"
echo "linux-python: $VENV ready ($("$VENV/bin/python" -c 'import sys, ssl; print(sys.version.split()[0], "with", ssl.OPENSSL_VERSION)'))"
