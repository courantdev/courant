#!/usr/bin/env bash
# Smoke-test a packaged Courant agent (Tech Bible §16, Phase B.4).
#
# Runs the real product loop through the real binary: a case directory, a log
# written live by a *separate* process, no network, no account, and — crucially
# — no Python on PATH. That last part is the whole point of shipping a binary,
# and it is the one thing `pytest` cannot check, because pytest is Python.
#
#     ./packaging/test_binary.sh dist/agent/courant
#
# Exits non-zero on the first failure. Wired into the release workflow so a
# broken binary cannot be published.

set -euo pipefail

BINARY="${1:-dist/agent/courant}"
if [[ ! -x "$BINARY" ]]; then
    echo "not an executable: $BINARY" >&2
    echo "build it first:  pyinstaller packaging/courant.spec --clean --noconfirm" >&2
    exit 2
fi
BINARY="$(cd "$(dirname "$BINARY")" && pwd)/$(basename "$BINARY")"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

pass=0
check() {
    local what="$1"; shift
    if "$@" >/dev/null 2>&1; then
        echo "  ok    $what"
        pass=$((pass + 1))
    else
        echo "  FAIL  $what" >&2
        exit 1
    fi
}

echo "Testing $BINARY"
echo

# Courant's own checks never count as use (TRD USE-4; usage: docs/NETWORK.md): the checks
# that inherit this shell run with usage off, and each `env -i` names the switch itself. The
# usage section at the end turns usage on against a sink of its own.
export COURANT_TELEMETRY=0

# --- 1. it runs at all, with nothing inherited from this shell --------------
# `env -i` is the real test: no PYTHONPATH, no VIRTUAL_ENV, no PATH to a
# Python. If the binary needs anything from the build machine, it dies here.
check "runs with an empty environment" \
    env -i HOME="$WORK" PATH=/usr/bin:/bin COURANT_TELEMETRY=0 "$BINARY" version
check "prints its own version, not (dev)" \
    bash -c "env -i HOME='$WORK' PATH=/usr/bin:/bin COURANT_TELEMETRY=0 '$BINARY' version | grep -qE '[0-9]+\.[0-9]+\.[0-9]+'"
check "reports itself as packaged" \
    bash -c "env -i HOME='$WORK' PATH=/usr/bin:/bin COURANT_TELEMETRY=0 '$BINARY' version | grep -q packaged"
check "help lists the verifier's commands" \
    bash -c "'$BINARY' --help | grep -q convergence && '$BINARY' --help | grep -q verify"

# --- 1b. TLS: the bundled OpenSSL loads, offline -----------------------------
# No command below imports ssl (only `courant update` and the model door reach HTTPS), so the
# packaging's self-check does (packaging/entrypoint.py): a verifying context from certifi's
# bundle, and on Linux the libssl and libcrypto the process mapped, which must come from the
# binary's own archive. The release job runs this with the build's OpenSSL moved aside.
set +e
tls="$(env -i HOME="$WORK" PATH=/usr/bin:/bin COURANT_TELEMETRY=0 COURANT_PACKAGING_SELFCHECK=tls "$BINARY" 2>&1)"
code=$?
set -e
sed 's/^/        /' <<<"$tls"
[[ $code -eq 0 ]] || { echo "  FAIL  the TLS self-check exited $code" >&2; exit 1; }
echo "  ok    TLS: the bundled ssl verifies with certifi's bundle, offline"
pass=$((pass + 1))
if [[ "$(uname -s)" == Linux ]]; then
    check "TLS: OpenSSL 3, loaded from the binary's own archive" \
        bash -c "grep -q '^ssl: OpenSSL 3\.' <<<\"\$1\" && grep -q '^selfcheck: libssl and libcrypto loaded from' <<<\"\$1\"" _ "$tls"
fi

# --- 2. the server's dependencies are genuinely absent ----------------------
# If these are in the bundle the excludes in courant.spec have stopped working,
# and the agent is carrying a web server to an HPC login node.
for module in fastapi sqlalchemy uvicorn anthropic; do
    if "$BINARY" --help 2>&1 | grep -qi "$module"; then
        echo "  FAIL  $module leaked into the agent bundle" >&2
        exit 1
    fi
done
echo "  ok    server dependencies excluded from the bundle"
pass=$((pass + 1))

# --- 3. the v0.3 product, from packaged data only ----------------------------
# Run from an empty directory with an empty environment: nothing may come from the repository.
cd "$WORK"
check "--about reads the packaged certification" \
    bash -c "env -i HOME='$WORK' PATH=/usr/bin:/bin COURANT_TELEMETRY=0 '$BINARY' verify --about | grep -q 'false accepts 0 of 23'"
check "demo verifies four real runs offline" \
    bash -c "env -i HOME='$WORK' PATH=/usr/bin:/bin COURANT_TELEMETRY=0 '$BINARY' demo --keep '$WORK/demo' > '$WORK/demo.out' && grep -q '1,023 of 1,999 past convergence' '$WORK/demo.out'"
# (Not `demo | grep -q`: grep exits at the first match and the demo, still writing, dies of
# SIGPIPE before it writes the report the next check reads. That raced on CI's macOS runners.)
check "demo wrote a self-contained HTML report" test -s "$WORK/demo/report.html"
check "preflight catches the broken setup before the run" \
    bash -c "'$BINARY' preflight x --case-json '$WORK/demo/icoFoam_cavity__transport_units/icoFoam_cavity__transport_units.case.json'; test \$? -eq 2"
check "the audit totals the demo folder" \
    bash -c "'$BINARY' audit '$WORK/demo' | grep -q 'Untrusted'"
check "convergence on the demo case finds its stopping point" \
    bash -c "'$BINARY' convergence '$WORK/demo/pitzDaily_fixed_budget' | grep -q 'stopped changing at step 977'"
check "verify on a case directory carries the convergence block" \
    bash -c "'$BINARY' verify '$WORK/demo/pitzDaily_fixed_budget' --json | grep -q '\"converged_at_step\":977'"
check "the evidence pack re-derives byte for byte" \
    "$BINARY" verify --check-pack "$WORK/demo/pack" --root "$WORK/demo/pitzDaily_fixed_budget"
check "watch --once reads a finished run and ends with its verdict" \
    "$BINARY" watch "$WORK/demo/pitzDaily_fixed_budget" --once
check "the Courant Test runs from the packaged tasks" \
    bash -c "'$BINARY' test run --judge courant --split all | grep -q 'false accepts 0/23'"
check "a broken run exits 2" \
    bash -c "'$BINARY' verify '$WORK/demo/icoFoam_cavity__cfl_blowup/icoFoam_cavity__cfl_blowup.log.gz' --case-json '$WORK/demo/icoFoam_cavity__cfl_blowup/icoFoam_cavity__cfl_blowup.case.json'; test \$? -eq 2"
check "mcp starts, or names the missing extra without a traceback" \
    bash -c "'$BINARY' mcp --root '$WORK' </dev/null 2>&1 | grep -qv Traceback"
cd - >/dev/null

# --- 4. `courant watch` follows a log another process is writing --------------
CASE="$WORK/cavity"
cp -r "$ROOT/tests/fixtures/mini_case" "$CASE"

# A separate process writes the log while the binary follows it — the same
# arrangement as a real solve, and the only way to exercise the tailer.
(
    sleep 1
    exec 3>"$CASE/log.icoFoam"
    for i in 1 2 3 4 5; do
        printf 'Time = 0.0%d\n' "$i" >&3
        printf 'smoothSolver:  Solving for p, Initial residual = 1e-0%d, Final residual = 1e-9, No Iterations 12\n' "$((i + 2))" >&3
        printf 'ExecutionTime = %d.0 s  ClockTime = %d s\n\n' "$i" "$i" >&3
        sleep 0.1
    done
    for i in 1 2 3 4 5; do
        printf 'Time = 0.1%d\n' "$i" >&3
        printf 'Courant Number mean: %d0.0 max: %d00.0\n' "$i" "$i" >&3
        printf 'smoothSolver:  Solving for p, Initial residual = 1e+0%d, Final residual = 1e-1, No Iterations 200\n' "$i" >&3
        printf 'ExecutionTime = %d.0 s  ClockTime = %d s\n\n' "$((i + 5))" "$i" >&3
        sleep 0.1
    done
    exec 3>&-
) &
WRITER=$!

OUTPUT="$WORK/watch.out"
set +e
env -i HOME="$WORK" PATH=/usr/bin:/bin COURANT_TELEMETRY=0 \
    "$BINARY" watch "$CASE" --exit-on-fail --interval 0.2 --idle-timeout 3 \
    --start-timeout 10 >"$OUTPUT" 2>&1
code=$?
set -e
wait "$WRITER" 2>/dev/null || true

grep -q "is watching" "$OUTPUT" || { echo "  FAIL  never started watching"; cat "$OUTPUT"; exit 1; }
echo "  ok    followed a log written by another process"
grep -q "FAILING" "$OUTPUT"     || { echo "  FAIL  never flagged the divergence"; cat "$OUTPUT"; exit 1; }
[[ $code -eq 2 ]]               || { echo "  FAIL  --exit-on-fail exited $code, not 2"; cat "$OUTPUT"; exit 1; }
echo "  ok    flagged the divergence and exited 2 for the job script"
pass=$((pass + 2))

# --- 5. the binary is the open-source gate, and nothing else ------------------
# The private repository's commands (The Bench, private evaluations, the previous product)
# are not in the bundle (packaging/courant.spec builds from pyproject's public packages).
for command in bench eval copilot diagnose demo-fix fix-bench revert; do
    if "$BINARY" "$command" --help >/dev/null 2>&1; then
        echo "  FAIL  the private command '$command' is in the binary" >&2
        exit 1
    fi
done
echo "  ok    no private command in the binary"
pass=$((pass + 1))

# --- 6. the usage sender runs from the binary ---------------------------------
# T-USAGE-HARDEN H7 (TRD USE-7, USE-5): a recorded command in CI starts a detached sender, which
# for the binary is the binary itself (`courant usage flush --background`). Started with
# PYINSTALLER_RESET_ENVIRONMENT=1 it unpacks its own bundle; without it, it would reuse the
# parent's `_MEI` directory, deleted when the parent exits, and post nothing. Run as a person
# would: an empty environment, a temporary HOME, GITHUB_ACTIONS=true (a send is due from each CI
# run) and the endpoint at a loopback sink this section starts. The sink is Python: python3 on
# this shell's PATH, else RHEL 8's /usr/libexec/platform-python (the Python dnf runs on). Rocky 8,
# the Linux release container, has only the second, and it is outside the PATH=/usr/bin:/bin
# every check gives the binary, so nothing is installed there and the binary still finds no
# Python. A runner with neither skips this section and says so; it never passes silently. The
# release job sets COURANT_REQUIRE_USAGE_SINK=1, and there a missing interpreter fails instead.
SINK_PYTHON="$(command -v python3 || true)"
if [[ -z "$SINK_PYTHON" && -x /usr/libexec/platform-python ]]; then
    SINK_PYTHON=/usr/libexec/platform-python
fi
if [[ -z "$SINK_PYTHON" && "${COURANT_REQUIRE_USAGE_SINK:-}" == 1 ]]; then
    echo "  FAIL  the usage sender runs from the binary: no python3 or /usr/libexec/platform-python on this runner for the loopback sink, and COURANT_REQUIRE_USAGE_SINK=1 requires the check" >&2
    exit 1
elif [[ -z "$SINK_PYTHON" ]]; then
    echo "  SKIP  the usage sender runs from the binary: no python3 or /usr/libexec/platform-python on this runner for the loopback sink"
else
    USAGE="$WORK/usage-sender"
    mkdir -p "$USAGE/home" "$USAGE/posts"
    "$SINK_PYTHON" - "$USAGE/posts" 2>"$USAGE/sink.err" <<'PY' &
import http.server
import os
import socketserver
import sys
import time
from pathlib import Path

out = Path(sys.argv[1])


class Sink(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0))
        n = len(list(out.glob("post-*.json")))
        tmp = out / f".post-{n}.tmp"
        tmp.write_bytes(body)
        os.replace(tmp, out / f"post-{n}.json")
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass


class Server(http.server.HTTPServer):
    def server_bind(self):
        # HTTPServer's own server_bind asks socket.getfqdn("127.0.0.1"), a reverse DNS lookup
        # that macOS sends to the network. On CI's macOS runners the sink never wrote its port
        # (release.yml trial build, 21 Dec 2026), probably because the lookup outlasted the wait
        # below. The sink needs no server name, so it binds without the lookup.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


server = Server(("127.0.0.1", 0), Sink)
server.timeout = 0.5
(out / ".port").write_text(str(server.server_address[1]))
os.replace(out / ".port", out / "port")
end = time.monotonic() + 60                  # the sink ends itself; the section also kills it
while time.monotonic() < end:
    server.handle_request()
PY
    SINK=$!
    for _ in $(seq 1 300); do [[ -s "$USAGE/posts/port" ]] && break; sleep 0.1; done
    if [[ ! -s "$USAGE/posts/port" ]]; then
        kill "$SINK" 2>/dev/null || true
        echo "  FAIL  the loopback sink for the usage sender never started" >&2
        cat "$USAGE/sink.err" >&2
        exit 1
    fi
    PORT="$(cat "$USAGE/posts/port")"
    set +e
    (cd "$USAGE" && env -i HOME="$USAGE/home" PATH=/usr/bin:/bin GITHUB_ACTIONS=true \
        COURANT_USAGE_ENDPOINT="http://127.0.0.1:$PORT/v1/events" \
        "$BINARY" explain cfl.max >"$USAGE/explain.out" 2>&1)
    code=$?
    set -e
    if [[ $code -ne 0 ]]; then
        kill "$SINK" 2>/dev/null || true
        echo "  FAIL  courant explain cfl.max exited $code with usage on" >&2
        cat "$USAGE/explain.out" >&2
        exit 1
    fi
    # The CLI has exited; its detached sender posts within 15 s, or not at all.
    for _ in $(seq 1 150); do [[ -e "$USAGE/posts/post-0.json" ]] && break; sleep 0.1; done
    sleep 1                                  # a second request, if any, would land here
    kill "$SINK" 2>/dev/null || true
    wait "$SINK" 2>/dev/null || true
    set +e
    verdict="$("$SINK_PYTHON" - "$USAGE/posts" 2>&1 <<'PY'
import json
import sys
from pathlib import Path

posts = sorted(Path(sys.argv[1]).glob("post-*.json"))
if len(posts) != 1:
    sys.exit(f"the sink received {len(posts)} POSTs, not 1")
events = json.loads(posts[0].read_bytes())
if not events or not isinstance(events, list):
    sys.exit("the POST held no events")
wrong = [(e.get("route"), e.get("surface")) for e in events
         if (e.get("route"), e.get("surface")) != ("binary", "cli")]
if wrong:
    sys.exit(f"events with route/surface {wrong}, not binary/cli")
print(f"{len(events)} event(s), route binary, surface cli")
PY
)"
    code=$?
    set -e
    if [[ $code -ne 0 ]]; then
        echo "  FAIL  the usage sender from the binary: $verdict" >&2
        cat "$USAGE/sink.err" >&2
        exit 1
    fi
    echo "  ok    the usage sender runs from the binary: one POST after the CLI exited ($verdict)"
    pass=$((pass + 1))
fi

echo
echo "$pass checks passed — $BINARY is shippable."
