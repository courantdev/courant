# Changelog

Each release's full notes are published with the release, at
https://github.com/courantdev/courant/releases.

## 1.0.1

- **Two more OpenFOAM versions are measured, OpenFOAM v2512 (ESI) and OpenFOAM v2606 (ESI)**, so
  an accept is possible on them: each was admitted on its own committed fixtures, certification
  matrix, healthy-run bar and kinds of case ([docs/VERSIONS.md](docs/VERSIONS.md)). An accept is
  still given only on a measured version; OpenFOAM v2412 (ESI) and the other tier 2 versions stay
  read and not measured ([docs/VERSIONS.md](docs/VERSIONS.md) has the tiers).
- **Each measured ESI version reads its own solver tables**, generated from that version's
  sources. OpenFOAM v2406's are unchanged.
- **The error rates travel with the verdict by study.** The report footer, `courant verify
  --about` and `courant precheck` state the healthy-run rates of each measured version, each
  with its denominator and upper bound, and name the Courant each was measured on.
- **`COURANT_CANDIDATE_PAIR`**, the setting the maintainers measure a candidate version with, is
  refused with one line unless the release names that version as a candidate: exit 64 from
  `verify`, `audit`, `convergence`, `watch`, `precheck` and `gate`, and exit 4 from the MCP
  server's start-up.

No exit code, verdict name or report name changes.

## 1.0.0

The contracts below are frozen for 1.x from 1.0.0.

- **Exit codes are two tables**, printed by `courant explain exit`. A usage error is 64 on every
  command (it was 2, the code of reject). `courant mcp` and `courant-mcp` refuse to start with
  exit 4 (it was 2). `courant watch --once` on a run still going exits 3 (it was 0). Every exit 4
  prints one reason line on stderr.
- **`courant report` writes the Verification Report**, renamed because Courant does not
  validate a result against experiment.
- **`courant explain CODE`** explains every reason, `insufficient.*` code, rule id and failure
  mode from one registry, also behind the MCP tool `explain_code`.
- **`courant doctor`** checks what a stranger needs: Python, `PATH`, the install route, the MCP
  extra and the supported versions; given a case, the fork and version it reads there, the tier
  and the zone. It contacts nothing.
- **`courant history`** lists the verdicts recorded with `--record` and writes one static page
  that links them. Local files only.
- **The default is 1.0.0's gate.** The checks the release notes name leave `--checks next` and
  are on by default: each verdict states its tier and zone; on a kind of case outside the
  measured ones a rule of practice withholds the accept instead of rejecting
  ([docs/CHECKS.md](docs/CHECKS.md)); and an accept is withheld on every OpenFOAM version that
  is not measured: only OpenFOAM v2406 (ESI) is measured, and on every other version Courant
  reads, or a run whose version it could not read, the verdict is at best `insufficient`
  ([docs/VERSIONS.md](docs/VERSIONS.md)). `--checks 0.8.0` gives 0.8.0's default verdict, and `--checks next`
  the checks still behind a flag.
- **`courant gate --json`** prints `courant.gate/1`, the counts and each run's verdict, tier and
  zone, with insufficient runs on an OpenFOAM version read and not measured counted apart.
- **`courant mcp --print-config --client`** prints the configuration for Claude Code, Codex or
  Cursor; the server has ten read-only tools.
- **The GitHub Action** takes `log`, `checks` and `timeout`, and leaves the counts and the path of
  `courant.gate/1` as outputs; it has a repository of its own, `courantdev/courant-action`, with a
  `v1` tag.
- **Supported versions** are a generated table with tiers ([docs/VERSIONS.md](docs/VERSIONS.md)).
- **`--schema 1`** (the previous verdict names) is kept through 1.x.

## 0.8.0 and earlier

See each release's notes at https://github.com/courantdev/courant/releases.
