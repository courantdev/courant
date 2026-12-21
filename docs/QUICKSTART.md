# Quickstart: your own case, in the first hour

This page takes one OpenFOAM case of yours from install to a verdict you can send. `./my_case` is
your case directory after its solve (its `system/`, `constant/`, time directories and the solver
log). Every command reads files and none edits the case or runs a solver. None uses the network
but for the usage counts Courant sends by default (what each event holds: [Network](NETWORK.md)),
which never hold a file, a path or a value (off with `COURANT_TELEMETRY=0`, `DO_NOT_TRACK=1` or `courant usage off`; [Network](NETWORK.md)).

## 1. Install, and check the machine

Install by any route on [Install](INSTALL.md), then:

```bash
courant doctor
courant doctor ./my_case     # the OpenFOAM fork and version read here, its tier and zone
```

If the tier is 1, Courant can accept the run. If it is 2 or 3, it judges the run and withholds an
accept ([Supported versions](VERSIONS.md)).

## 2. Before a solve: the setup

```bash
courant preflight ./my_case
```

`preflight` checks what no timestep can change: the viscosity's units, linear-solver tolerances,
relaxation on a steady loop, boundaries that fix both pressure and velocity, and mesh quality.
It exits 0 when it finds no setup fault, 2 on a setup fault (with its file and value), and 3
when it found nothing it could assess. Run it before the solver spends anything.

## 3. After the solve: the verdict, with its evidence

```bash
courant verify ./my_case --pack evidence
courant report evidence -o report.html
```

`verify` finds the solver log in the case and prints `accept` (exit 0), `reject` (2) or
`insufficient` (3), each reason with the file it read, the method, the threshold and the value,
and what was not checked. A log with another name or elsewhere (a scheduler's `slurm-*.out`) is
named with `--log FILE`. `--pack evidence` writes the evidence pack: `verdict.json`, `report.md`
and `inputs.manifest`, the SHA-256 of every file the verdict read. `courant report` turns the pack
into the Verification Report, one HTML file you can open or send, and its Markdown.

Anyone holding the case can re-derive the pack: `courant verify --check-pack evidence --root
./my_case` exits 0 when it matches and 5 when it does not.

Every code in a verdict is explained by `courant explain CODE`: what it means, what to change and
what is not checked; the [code reference](CODES.md) holds every entry
([Troubleshooting](TROUBLESHOOTING.md)).

## 4. Is it the problem that was asked? A task specification

A run can converge and still solve the wrong problem: an inlet doubled, a viscosity tripled. Draft
the specification from the case the task is written against (the reference case), not from the
run being judged, which would conform to itself. Review it, delete what the task leaves open, and
lock it by its hash before the run:

```bash
courant spec init ./reference_case -o spec.json
courant spec hash spec.json
courant verify ./agent_case --spec spec.json --spec-sha256 <hash>
```

Every value the specification names is checked against the case: a value that does not match is
a `reject` with the file, the value found and the value asked for; a specification that no longer
matches its hash makes the verdict `insufficient`. `<hash>` is what `courant spec hash` printed.

## 5. A folder of runs to send: the pre-check

```bash
courant precheck ./my_case -o precheck.zip
courant precheck --check precheck.zip
```

`precheck` judges every run under the folder and writes one archive: an evidence pack per run and
a summary, with no log, mesh or field file unless you add `--include-logs`. `--redact-paths`
replaces run names with labels. It does not send the archive; it stays where it is until you send it.

## 6. Keep a history

```bash
courant verify ./my_case --record records/my_case.json
courant history records --html history.html
```

`--record` writes a verified record (`courant.record/1`); `courant history` lists every record it
finds (case, date, version read, verdict, reasons, report) and writes one static page that links
them. Reads local files only.

Next: [what is checked](CHECKS.md), [the agent tools](MCP.md), [the GitHub Action](ACTION.md).
