#!/usr/bin/env sh
# Courant installer — attached to every release of github.com/courantdev/courant
#
#     curl -fsSL https://github.com/courantdev/courant/releases/latest/download/install.sh | sh
#
#     sh install.sh --routes        every way to install Courant: what each needs, and the one
#                                   command that provides it (installs nothing)
#     COURANT_FROM=DIR sh install.sh
#                                   offline: install from a folder holding courant-<target>,
#                                   THIRD-PARTY-LICENSES-<target>.txt, SHA256SUMS and
#                                   SHA256SUMS.sig.json copied from one release
#
# Beside the binary it writes .courant-route, holding `installer`: how `courant` tells the
# installer's binary from another copy of it (courant/install_route.py).
#
# POSIX sh, not bash: this has to run on HPC login nodes, minimal containers,
# and whatever the customer's cluster considers /bin/sh. No arrays, no [[ ]], no
# `local` outside functions.
#
# Design rules, in order of how much they matter:
#
#   1. **Never need root.** Installs to ~/.local/bin. An engineer who has to
#      open a ticket to try your tool does not try your tool.
#   2. **Verify what was downloaded.** The release's SHA256SUMS is checked
#      against its Ed25519 signature under the release key pinned below, and the
#      binary against SHA256SUMS, before anything is made executable. On macOS
#      the signature is checked first with the system's own JavaScript
#      (`osascript`, with BigInt) and `shasum`, which every Mac that runs the
#      arm64 binary has, before python3 or OpenSSL are tried; if it cannot be
#      checked on macOS the installer refuses unless COURANT_REQUIRE_SIGNATURE=0.
#      Elsewhere the signature needs python3 with the `cryptography` package or
#      OpenSSL 3; with neither, the installer says that only the checksum was
#      checked, and how to check the signature by hand (PKG-12, PKG-13).
#   3. **Fail loudly and early.** Partial installs are worse than none: they
#      leave a `courant` on PATH that does not work.
#   4. **Say what happened.** Including the PATH line, if we just installed
#      somewhere that is not on it.

set -eu

# The public repository of the open-source gate: its releases carry the binaries,
# their checksums and this script (courant.RELEASE_REPO; tests/unit/test_release_channel.py).
REPO="courantdev/courant"
# The release public key (Ed25519), the one courant/release.py pins: 32 bytes as hex, and the same
# key as base64 SubjectPublicKeyInfo DER for OpenSSL (tests/unit/test_release_channel.py).
RELEASE_PUBLIC_KEY="0493639167582138b1e28f188354301ff23c6c881cd064c778a2db5d5c821192"
RELEASE_PUBLIC_KEY_SPKI="MCowBQYDK2VwAyEABJNjkWdYITix4o8Yg1QwH/I8bIgc0GTHeKLbXVyCEZI="
VERSION="${COURANT_VERSION:-latest}"
INSTALL_DIR="${COURANT_INSTALL_DIR:-$HOME/.local/bin}"
FROM="${COURANT_FROM:-}"
BINARY="courant"
# The binaries the release builds, one per target of its matrix (the release workflow's build
# job), each run through packaging/test_binary.sh before it is published (PKG-14).
TARGETS="linux-x86_64 linux-arm64 darwin-arm64 darwin-x86_64"
LATEST_INSTALLER="https://github.com/$REPO/releases/latest/download/install.sh"

red()  { printf '\033[31m%s\033[0m\n' "$1" >&2; }
bold() { printf '\033[1m%s\033[0m\n' "$1"; }
dim()  { printf '\033[2m%s\033[0m\n' "$1"; }

die() {
    red "$1"
    exit 1
}

need() {
    command -v "$1" >/dev/null 2>&1 || die "This installer needs '$1', which is not on PATH."
}

# --- what are we installing on? ---------------------------------------------

detect_target() {
    os="$(uname -s)"
    arch="$(uname -m)"

    case "$os" in
        Linux)  os="linux" ;;
        Darwin) os="darwin" ;;
    esac
    case "$arch" in
        x86_64 | amd64)  arch="x86_64" ;;
        arm64 | aarch64) arch="arm64" ;;
    esac

    case " $TARGETS " in
        *" $os-$arch "*) ;;
        *)
            die "Courant ships no binary for $os-$arch.
The release builds one for each of: $TARGETS.
Every other way to install it, and what each needs:
  curl -fsSL $LATEST_INSTALLER | sh -s -- --routes
Write to hello@courant.dev and say what you are running."
            ;;
    esac

    printf '%s-%s' "$os" "$arch"
}

# --- the routes (PKG-14) -------------------------------------------------------
# Each route installs Courant into an environment of its own; none installs into one the user
# already has (the foamlib pin in pyproject.toml is exact). The commands are the ones
# scripts/install_smoke.py measures, and each "provides" command is the one its base-container
# mode runs, as root and as printed less sudo, to bootstrap the route (install_smoke.PROVIDES).

routes() {
    cat <<EOF
Courant installs four ways, and a fifth for a machine with no network. Each route installs it
into an environment of its own, with the foamlib it reads with, so an environment you already
use keeps its own packages. "needs" is what must already be on the machine; "provides" is the
one command that provides it, as measured as root in a base Ubuntu 24.04 container that holds
curl (where there is no sudo, as in a container, run it without sudo).

Courant 1.0.0 runs on Python 3.11 or 3.12 only. On a Python newer than 3.12, pip and pipx do
not fail: they install 0.8.0, which took any Python from 3.11, and say nothing (uvx can run 0.8.0
the same way). There, use the installer's binary, which carries its own Python, or name a Python
3.11 or 3.12 as route 2's "or:" line does. \`courant --version\` says which you have.

1. The installer: a single-file binary. No Python needed.
   needs:    curl (or wget)
   provides: sudo apt-get update && sudo apt-get install -y curl ca-certificates      (Ubuntu; macOS has curl)
   install:  curl -fsSL $LATEST_INSTALLER | sh
   binaries: $TARGETS

2. pipx, if you have it. Courant needs Python 3.11 or 3.12; pipx installs into its own Python.
   needs:    pipx, and Python 3.11 or 3.12
   provides: sudo apt-get update && sudo apt-get install -y pipx      (Ubuntu 24.04, with its Python 3.12)
   install:  pipx install courant-dev
   or:       pipx install --python python3.12 courant-dev      (where pipx runs on another Python: name a 3.11 or 3.12 you have)
   note:     on a Python newer than 3.12, "pipx install courant-dev" installs 0.8.0, not 1.0.0

3. uvx, if you have uv.
   needs:    uv, and curl for uv's installer
   provides: curl -LsSf https://astral.sh/uv/install.sh | sh
   install:  uvx --from courant-dev courant demo

4. pip, into a new virtual environment, never into one you already use.
   needs:    Python 3.11 or 3.12, with venv (python3 newer than 3.12: pip installs 0.8.0)
   provides: sudo apt-get update && sudo apt-get install -y python3-venv      (Ubuntu 24.04, Python 3.12)
   install:  python3 -m venv ~/courant-venv && ~/courant-venv/bin/python -m pip install 'courant-dev[mcp]'
   then:     ~/courant-venv/bin/courant demo

Offline: a machine with no network.
   On a machine with network, download these five files from one release
   (https://github.com/$REPO/releases): courant-<target> (one of the binaries above),
   THIRD-PARTY-LICENSES-<target>.txt (the licences it carries, for the same target),
   SHA256SUMS, SHA256SUMS.sig.json and install.sh. Copy them into one folder on the
   offline machine, and in that folder run:
   install:  COURANT_FROM=. sh install.sh
   It checks the signature and the checksum as the online route does, and downloads nothing.
EOF
}

download() {
    # curl on macOS, wget on the minimal Linux images that ship without it.
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$1" -o "$2"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$2" "$1"
    else
        die "This installer needs curl or wget, and neither is on PATH."
    fi
}

verify_checksum() {
    # file="$1" expected="$2"
    if command -v sha256sum >/dev/null 2>&1; then
        actual="$(sha256sum "$1" | cut -d' ' -f1)"
    elif command -v shasum >/dev/null 2>&1; then
        actual="$(shasum -a 256 "$1" | cut -d' ' -f1)"
    else
        red "Warning: no sha256sum or shasum available — cannot verify the download."
        red "Set COURANT_SKIP_VERIFY=1 to install anyway."
        [ "${COURANT_SKIP_VERIFY:-}" = "1" ] || exit 1
        return 0
    fi

    [ "$actual" = "$2" ] || die "Checksum mismatch — refusing to install.
  expected  $2
  actual    $actual
This means the download was corrupted or tampered with. Please report it:
  https://github.com/$REPO/issues"
}

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | cut -d' ' -f1
    else
        return 1
    fi
}

sha512_of() {
    if command -v sha512sum >/dev/null 2>&1; then
        sha512sum "$1" | cut -d' ' -f1
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 512 "$1" | cut -d' ' -f1
    else
        return 1
    fi
}

# --- the release signature (OPS-7) -------------------------------------------
# SHA256SUMS.sig.json (courant.release-signature/1) holds the Ed25519 signature of the exact bytes
# of SHA256SUMS. It is checked against the key pinned above, never the key the file names.

json_field() {
    # the value of "name": "value" in the pretty-printed signature file (one key per line)
    sed -n "s/^ *\"$1\": *\"\([^\"]*\)\".*/\1/p" "$2" | head -n 1
}

have_python_crypto() {
    command -v python3 >/dev/null 2>&1 \
        && python3 -c "import cryptography.hazmat.primitives.asymmetric.ed25519" >/dev/null 2>&1
}

have_openssl3() {
    command -v openssl >/dev/null 2>&1 && openssl version 2>/dev/null | grep -q '^OpenSSL 3'
}

verify_sig_python() {
    # sums="$1" sigfile="$2" public_key_hex="$3"
    python3 - "$1" "$2" "$3" <<'PY'
import hashlib, json, sys
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
sums, doc, key = open(sys.argv[1], "rb").read(), json.load(open(sys.argv[2])), sys.argv[3]
ok = (doc.get("schema") == "courant.release-signature/1" and doc.get("algorithm") == "ed25519"
      and doc.get("signed_sha256") == hashlib.sha256(sums).hexdigest()
      and str(doc.get("public_key", "")).lower() == key.lower())
if ok:
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
            bytes.fromhex(doc["signature"]), sums)
    except Exception:
        ok = False
sys.exit(0 if ok else 1)
PY
}

hex_to_bin() {
    # hex="$1" out="$2": lowercase hex to bytes, with awk and printf only
    esc="$(printf '%s' "$1" | awk '{ h = "0123456789abcdef"; s = "";
        for (i = 1; i <= length($0); i += 2)
            s = s sprintf("\\%03o", (index(h, substr($0, i, 1)) - 1) * 16 + index(h, substr($0, i + 1, 1)) - 1);
        printf "%s", s }')"
    # shellcheck disable=SC2059 — the escapes are the format
    printf "$esc" > "$2"
}

sig_doc_ok() {
    # sums="$1" sigfile="$2" public_key_hex="$3": the signature file's own claims, the ones
    # verify_sig_python and courant.release.verify_sums check before the signature itself
    [ "$(json_field schema "$2")" = "courant.release-signature/1" ] || return 1
    [ "$(json_field algorithm "$2")" = "ed25519" ] || return 1
    json_field signature "$2" | grep -Eq '^[0-9a-f]{128}$' || return 1
    [ "$(json_field public_key "$2")" = "$3" ] || return 1
    doc_sums_sha="$(sha256_of "$1")" || return 1
    [ -n "$doc_sums_sha" ] && [ "$(json_field signed_sha256 "$2")" = "$doc_sums_sha" ] || return 1
}

verify_sig_openssl() {
    # sums="$1" sigfile="$2" public_key_hex="$3" public_key_spki_base64="$4"
    sig_doc_ok "$1" "$2" "$3" || return 1
    sig="$(json_field signature "$2")"
    work="$(mktemp -d)"
    printf -- '-----BEGIN PUBLIC KEY-----\n%s\n-----END PUBLIC KEY-----\n' "$4" > "$work/key.pem"
    hex_to_bin "$sig" "$work/sig.bin"
    if openssl pkeyutl -verify -pubin -inkey "$work/key.pem" -rawin -in "$1" \
            -sigfile "$work/sig.bin" >/dev/null 2>&1; then
        rm -rf "$work"
        return 0
    fi
    rm -rf "$work"
    return 1
}

# --- the macOS route (PKG-13) -------------------------------------------------
# A stock Mac has no Ed25519 in /usr/bin/openssl (LibreSSL), none in Security.framework, and its
# /usr/bin/python3 has no `cryptography` (without the Command Line Tools it opens an install
# dialog). Every Mac that runs the arm64 binary (macOS 11 or later) has osascript's JavaScript,
# whose BigInt does the curve arithmetic, and shasum, which does SHA-512.

have_jxa() {
    command -v osascript >/dev/null 2>&1 \
        && [ "$(osascript -l JavaScript -e 'function run(){return typeof BigInt}' 2>/dev/null)" = "function" ]
}

ed25519_verify_jxa() {
    # msgfile="$1" signature_hex="$2" public_key_hex="$3": exit 0 only if the signature verifies
    # (RFC 8032 section 5.1.7, cofactorless). Any error, any output but "ok", refuses.
    printf '%s' "$2" | grep -Eq '^[0-9a-f]{128}$' || return 1
    printf '%s' "$3" | grep -Eq '^[0-9a-f]{64}$' || return 1
    [ -f "$1" ] || return 1
    jxa_r="$(printf '%s' "$2" | cut -c1-64)"
    jxa_s="$(printf '%s' "$2" | cut -c65-128)"
    jxa_work="$(mktemp -d)" || return 1
    jxa_out=""
    if hex_to_bin "$jxa_r" "$jxa_work/r.bin" && hex_to_bin "$3" "$jxa_work/a.bin" \
            && cat "$jxa_work/r.bin" "$jxa_work/a.bin" "$1" > "$jxa_work/ram.bin" \
            && jxa_h="$(sha512_of "$jxa_work/ram.bin")" \
            && printf '%s' "$jxa_h" | grep -Eq '^[0-9a-f]{128}$'; then
        cat > "$jxa_work/v.js" <<'JS'
function run(argv) {
    var p = (1n << 255n) - 19n;
    var L = (1n << 252n) + 27742317777372353535851937790883648493n;
    function mod(a, m) { var r = a % m; return r < 0n ? r + m : r; }
    function pw(b, e) {
        var r = 1n; b = mod(b, p);
        while (e > 0n) { if (e & 1n) { r = r * b % p; } b = b * b % p; e >>= 1n; }
        return r;
    }
    function inv(a) { return pw(a, p - 2n); }
    function le(hex, n) {
        if (typeof hex !== "string" || hex.length !== n || !/^[0-9a-f]+$/.test(hex)) {
            throw new Error("bad hex");
        }
        var s = "";
        for (var i = hex.length - 2; i >= 0; i -= 2) { s += hex.substr(i, 2); }
        return BigInt("0x" + s);
    }
    var d = mod(-121665n * inv(121666n), p);
    var d2 = 2n * d % p;
    var sqrtm1 = pw(2n, (p - 1n) / 4n);
    function decode(hex) {                       // RFC 8032 section 5.1.3
        var n = le(hex, 64);
        var sign = n >> 255n;
        var y = n & ((1n << 255n) - 1n);
        if (y >= p) { return null; }
        var u = mod(y * y - 1n, p);
        var v = mod(d * y * y + 1n, p);
        var v3 = v * v % p * v % p;
        var x = u * v3 % p * pw(u * v3 % p * v3 % p * v % p, (p - 5n) / 8n) % p;
        var vxx = v * x % p * x % p;
        if (vxx !== u) {
            if (vxx === mod(-u, p)) { x = x * sqrtm1 % p; } else { return null; }
        }
        if (x === 0n && sign === 1n) { return null; }
        if ((x & 1n) !== sign) { x = p - x; }
        return [x, y, 1n, x * y % p];
    }
    function add(P, Q) {                         // RFC 8032 section 5.1.4, extended coordinates
        var A = mod((P[1] - P[0]) * (Q[1] - Q[0]), p);
        var B = (P[1] + P[0]) * (Q[1] + Q[0]) % p;
        var C = P[3] * d2 % p * Q[3] % p;
        var D = 2n * P[2] * Q[2] % p;
        var E = mod(B - A, p), F = mod(D - C, p), G = (D + C) % p, H = (B + A) % p;
        return [E * F % p, G * H % p, F * G % p, E * H % p];
    }
    function mul(k, P) {
        var Q = [0n, 1n, 1n, 0n];
        while (k > 0n) { if (k & 1n) { Q = add(Q, P); } P = add(P, P); k >>= 1n; }
        return Q;
    }
    function enc(P) {
        var zi = inv(P[2]);
        var x = P[0] * zi % p, y = P[1] * zi % p;
        return y | ((x & 1n) << 255n);
    }
    var A = decode(argv[0]);
    var R = decode(argv[1]);
    var S = le(argv[2], 64);
    var k = mod(le(argv[3], 128), L);
    if (A === null || R === null || S >= L) { return "no"; }
    var B = decode("5866666666666666666666666666666666666666666666666666666666666666");
    return enc(mul(S, B)) === enc(add(R, mul(k, A))) ? "ok" : "no";
}
JS
        jxa_out="$(osascript -l JavaScript "$jxa_work/v.js" "$3" "$jxa_r" "$jxa_s" "$jxa_h" 2>/dev/null)" \
            || jxa_out=""
    fi
    rm -rf "$jxa_work"
    [ "$jxa_out" = "ok" ] || return 1
}

verify_sig_jxa() {
    # sums="$1" sigfile="$2" public_key_hex="$3"
    sig_doc_ok "$1" "$2" "$3" || return 1
    ed25519_verify_jxa "$1" "$(json_field signature "$2")" "$3"
}

sig_refused() {
    die "The release signature does not verify — refusing to install.
SHA256SUMS is not signed by the Courant release key. Please report it:
  https://github.com/$REPO/issues"
}

verify_release() {
    # sums="$1" sigfile="$2": refuses on a bad signature; on macOS refuses when it cannot check
    # one (unless COURANT_REQUIRE_SIGNATURE=0), elsewhere says so (refuses under =1)
    key_short="${RELEASE_PUBLIC_KEY%"${RELEASE_PUBLIC_KEY#????????????????}"}"
    on_mac=0
    [ "$(uname -s 2>/dev/null)" = "Darwin" ] && on_mac=1
    if [ "$on_mac" = "1" ] && have_jxa; then
        verify_sig_jxa "$1" "$2" "$RELEASE_PUBLIC_KEY" || sig_refused
        dim "  signature verified (Ed25519, release key ${key_short}…, macOS JavaScript)"
    elif have_python_crypto; then
        verify_sig_python "$1" "$2" "$RELEASE_PUBLIC_KEY" || sig_refused
        dim "  signature verified (Ed25519, release key ${key_short}…, python3)"
    elif have_openssl3; then
        verify_sig_openssl "$1" "$2" "$RELEASE_PUBLIC_KEY" "$RELEASE_PUBLIC_KEY_SPKI" \
            || sig_refused
        dim "  signature verified (Ed25519, release key ${key_short}…, OpenSSL)"
    else
        red "Not verified: the release signature. This machine has neither python3 with the"
        red "'cryptography' package nor OpenSSL 3, so only the binary's SHA-256 against the"
        red "release's SHA256SUMS was checked, and SHA256SUMS itself was not authenticated."
        red "To check it by hand on a machine with OpenSSL 3, download SHA256SUMS and"
        red "SHA256SUMS.sig.json from the same release and run:"
        red "  printf -- '-----BEGIN PUBLIC KEY-----\\n$RELEASE_PUBLIC_KEY_SPKI\\n-----END PUBLIC KEY-----\\n' > courant-release.pem"
        red "  sed -n 's/.*\"signature\": *\"\\([0-9a-f]*\\)\".*/\\1/p' SHA256SUMS.sig.json | xxd -r -p > sig.bin"
        red "  openssl pkeyutl -verify -pubin -inkey courant-release.pem -rawin -in SHA256SUMS -sigfile sig.bin"
        red "and compare the binary's SHA-256 with its line in SHA256SUMS."
        if [ "$on_mac" = "1" ]; then
            [ "${COURANT_REQUIRE_SIGNATURE:-}" = "0" ] \
                || die "On macOS the installer verifies the signature with the system's JavaScript
(osascript), and it is not available here: refusing to install without a verified signature.
Set COURANT_REQUIRE_SIGNATURE=0 to install after the checksum alone."
        else
            [ "${COURANT_REQUIRE_SIGNATURE:-}" != "1" ] \
                || die "COURANT_REQUIRE_SIGNATURE=1 is set: refusing to install without a verified signature."
        fi
    fi
}

# --- install ----------------------------------------------------------------

fetch() {
    # name="$1" dest="$2": from the release, or, offline, from the folder COURANT_FROM names
    if [ -n "$FROM" ]; then
        [ -f "$base/$1" ] && cp "$base/$1" "$2"
    else
        download "$base/$1" "$2"
    fi
}

main() {
    case "${1:-}" in
        "") ;;
        --routes | --help | -h)
            routes
            return 0
            ;;
        *) die "Unknown argument '$1'. Usage: sh install.sh [--routes]" ;;
    esac

    need uname
    need mktemp

    target="$(detect_target)"
    bold "Installing Courant for $target"

    get="download"
    if [ -n "$FROM" ]; then
        [ -d "$FROM" ] || die "COURANT_FROM=$FROM is not a folder: name the folder that holds courant-$target, THIRD-PARTY-LICENSES-$target.txt, SHA256SUMS and SHA256SUMS.sig.json."
        base="$(cd "$FROM" && pwd)"
        get="find"
    elif [ "$VERSION" = "latest" ]; then
        base="https://github.com/$REPO/releases/latest/download"
    else
        base="https://github.com/$REPO/releases/download/v${VERSION#v}"
    fi

    asset="courant-$target"
    tmp="$(mktemp -d)"
    # shellcheck disable=SC2064 — expand $tmp now, not at trap time
    trap "rm -rf '$tmp'" EXIT INT TERM

    if [ -n "$FROM" ]; then
        dim "  reading $asset from $base (offline)"
    else
        dim "  downloading $asset"
    fi
    fetch "$asset" "$tmp/$BINARY" \
        || die "Could not $get $base/$asset
If this is a new platform or a version that does not exist, check:
  https://github.com/$REPO/releases"

    dim "  verifying the release's signed checksums"
    fetch SHA256SUMS "$tmp/SHA256SUMS" \
        && fetch SHA256SUMS.sig.json "$tmp/SHA256SUMS.sig.json" \
        || die "This release has no signed checksums (SHA256SUMS, SHA256SUMS.sig.json).
Refusing to install an unverified binary."
    verify_release "$tmp/SHA256SUMS" "$tmp/SHA256SUMS.sig.json"
    if [ "$VERSION" != "latest" ]; then
        named="$(sed -n '1s/^# courant-dev //p' "$tmp/SHA256SUMS")"
        [ "$named" = "${VERSION#v}" ] || die "Asked for ${VERSION#v}; the signed release is ${named:-unnamed}.
Refusing to install."
    fi
    expected="$(awk -v a="$asset" '$2 == a { print $1 }' "$tmp/SHA256SUMS")"
    [ -n "$expected" ] || die "The signed SHA256SUMS does not list $asset. Refusing to install."
    verify_checksum "$tmp/$BINARY" "$expected"

    # The licences of what the binary carries (THIRD-PARTY-LICENSES-<target>.txt), checked
    # against the same signed SHA256SUMS and installed next to the binary. Releases before it
    # existed do not list it, and install without it.
    licences="THIRD-PARTY-LICENSES-$target.txt"
    lic_expected="$(awk -v a="$licences" '$2 == a { print $1 }' "$tmp/SHA256SUMS")"
    if [ -n "$lic_expected" ]; then
        dim "  reading $licences"
        fetch "$licences" "$tmp/$licences" \
            || die "Could not $get $base/$licences, which the signed SHA256SUMS lists."
        verify_checksum "$tmp/$licences" "$lic_expected"
    fi

    # Run it before installing it. A binary that cannot start on this machine
    # should not end up on PATH — finding that out at install time is a message,
    # finding out at 2am mid-solve is an outage.
    chmod +x "$tmp/$BINARY"
    "$tmp/$BINARY" version >/dev/null 2>&1 \
        || die "The downloaded binary does not run on this machine.
Please report it with the output of 'uname -a':
  https://github.com/$REPO/issues"

    mkdir -p "$INSTALL_DIR"
    # mv within one filesystem is atomic, so an interrupted install cannot leave
    # a half-written `courant` on PATH. Fall back to cp when $TMPDIR is on a
    # different mount, which is normal on a cluster.
    mv "$tmp/$BINARY" "$INSTALL_DIR/$BINARY" 2>/dev/null \
        || { cp "$tmp/$BINARY" "$INSTALL_DIR/$BINARY" && chmod +x "$INSTALL_DIR/$BINARY"; }
    # Mark the binary as the installer's, so its install route reads `installer` and not
    # `binary` (courant/install_route.py, MARKER; TRD USE-6). A failed write is ignored and says
    # nothing: the braces put the redirection's own error under 2>/dev/null.
    { printf 'installer\n' > "$INSTALL_DIR/.courant-route"; } 2>/dev/null || :
    if [ -f "$tmp/$licences" ]; then
        cp "$tmp/$licences" "$INSTALL_DIR/$licences"
    fi

    installed="$("$INSTALL_DIR/$BINARY" version 2>/dev/null || echo courant)"
    printf '\n'
    bold "Installed $installed"
    dim  "  $INSTALL_DIR/$BINARY"
    if [ -f "$INSTALL_DIR/$licences" ]; then
        dim "  $INSTALL_DIR/$licences (the licences of the software the binary includes)"
    fi

    case ":$PATH:" in
        *":$INSTALL_DIR:"*)
            printf '\nGet started:\n'
            printf '  courant demo\n'
            printf '  courant verify /path/to/your/case\n'
            ;;
        *)
            printf '\n'
            red "$INSTALL_DIR is not on your PATH."
            printf 'Add it, then reload your shell:\n\n'
            printf '  echo '\''export PATH="%s:$PATH"'\'' >> ~/.profile\n' "$INSTALL_DIR"
            printf '  . ~/.profile\n\n'
            printf 'Then:\n'
            printf '  courant demo\n'
            printf '  courant verify /path/to/your/case\n'
            ;;
    esac
}

# Sourcing with COURANT_INSTALL_LIB=1 defines the functions and installs nothing (the tests).
[ "${COURANT_INSTALL_LIB:-}" = "1" ] || main "$@"
