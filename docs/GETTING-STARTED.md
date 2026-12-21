# Getting started with Courant

Courant checks a finished or running OpenFOAM simulation and tells you three things:
- whether the result can be accepted, and why not;
- where the engineering answer stopped changing, and how much of the run came after;
- what it did not check.

It runs on your machine and reads files. It never edits your case and never runs a solver. Its
checks never use the network; the few commands whose purpose is a network call (`courant
update`, `courant doctor --models`, and a language model you name) say what they contact first,
and with usage on a command may start the usage sender, whose host (usage.courant.dev) the
first-run notice names. [NETWORK.md](NETWORK.md) lists them.

Version 1.1.0. Every figure quoted below carries its denominator; `courant verify --about` prints
the error rates measured for this version.

<!-- measured:begin -->
Accepts are given on the OpenFOAM versions Courant's error rates were measured on: **OpenFOAM v2312 (ESI) and OpenFOAM v2406 (ESI) and OpenFOAM v2412 (ESI) and OpenFOAM v2506 (ESI) and OpenFOAM v2512 (ESI) and OpenFOAM v2606 (ESI)**. On every other fork and version it reads, an accept is withheld (`insufficient`).
<!-- measured:end -->

<!-- Every bash block below is run by tests/integration/test_docs_commands.py on the demo data
that ships inside Courant and on a real run of each measured OpenFOAM version. A command exits
0 unless a "# exit N" note after it says otherwise. A block marked docs-skip cannot run in CI,
and says why. -->

## 1. Install

Either of these works. Neither needs root. Every route (pipx, uvx, pip into a new virtual
environment, and one for a machine with no network) is on [INSTALL.md](INSTALL.md).

<!-- docs-skip: installs from the package index, which CI does not reach -->
```bash
pip install 'courant-dev[mcp]'      # Python 3.11 or 3.12; the command is `courant`
```

The single-file binary needs no Python. It is attached, signed, to every release of
github.com/courantdev/courant:

<!-- docs-skip: downloads the installer from GitHub, which CI does not reach -->
```bash
curl -fsSL https://github.com/courantdev/courant/releases/latest/download/install.sh | sh
```

It checks the binary's SHA-256 against the release's `SHA256SUMS`, and the Ed25519 signature of
`SHA256SUMS` against the release key it carries. On macOS it verifies the signature with the
system's own JavaScript (`osascript`) and refuses if it cannot, unless
`COURANT_REQUIRE_SIGNATURE=0`; elsewhere it uses python3 with `cryptography` or OpenSSL 3. On
Linux with neither, it says that only the checksum was checked and how to check the signature by
hand; set `COURANT_REQUIRE_SIGNATURE=1` to make it refuse instead.

Check the install. This needs no account and no network:

```bash
courant demo
```

It shows four real OpenFOAM runs that ship inside Courant: a healthy one, one with a
timestep ten times too large, one with its viscosity in the wrong units (caught by preflight
before the solver would have run), and a steady run with a fixed iteration budget. It writes an
HTML report you can open.

## 2. Verify a run

```bash
courant verify ./my_case                   # a case directory: finds the solver log itself
courant verify log.simpleFoam              # or a log on its own
```

You get one of three verdicts (`courant.verdict/2`):

| Verdict | Exit code | Meaning |
|---|---|---|
| `accept` | 0 | No check failed, and the run produced enough output to be judged |
| `reject` | 2 | At least one check failed. Each reason gives the file it read, the method, the threshold and the value |
| `insufficient` | 3 | There was not enough to judge. The verdict carries one reason, `insufficient.<name>`, from a closed list, and the report says what was missing |

An unreadable input exits 4, and so does an unexpected internal error, with one line that names
the command and the version. `--debug` prints the traceback. Every report also lists **what was
not checked**, in fixed words. For example: "a single mesh was supplied, so discretisation error
was not quantified." It states its **basis** too: `validity` when no task specification was
given, `validity+conformance` when one was given with the SHA-256 it was locked under
(`--spec-sha256`) and matches it, and `validity+unlocked-spec` when it was given without a lock
or with one it does not match (a mismatch also makes the verdict `insufficient`, VER-5.8, unless
the run is already rejected on its own evidence), and `validity+extracted-spec` when a model
extracted it and nobody has confirmed it. Courant checks the hash, not
when it was recorded: lock the specification before the run.

The reasons an `insufficient` verdict can carry are a closed list, each with one sentence and
one rule:

| Code | Rule | Cause tag |
|---|---|---|
| `insufficient.no_output` | VER-5.1 | run |
| `insufficient.unrecognised_log` | VER-5.1 | fork |
| `insufficient.no_residuals` | VER-5.5 | run |
| `insufficient.no_time_markers` | VER-5.15 | run |
| `insufficient.truncated_log` | VER-5.16 | run |
| `insufficient.spec_hash_mismatch` | VER-5.8 | spec |
| `insufficient.spec_value_unreadable` | VER-5.9 | spec |
| `insufficient.unsupported_version` | VER-5.10 | fork |
| `insufficient.spec_invalid` | VER-5.11 | spec |
| `insufficient.spec_extracted_mismatch` | VER-5.12 | spec |
| `insufficient.spec_role_unresolved` | VER-5.13 | fork |
| `insufficient.time_scheme_unreadable` | VER-5.14 | fork |

The cause tag says what to change for the verdict to move: `run` the run's own output, `spec` the
task specification, `fork` the solver fork or version.

A log that stops before the solver's `End` is not called a crash unless it shows one: a fatal
error from the solver (`FOAM FATAL ERROR`, a floating-point exception, a segmentation fault) or a
non-finite residual is a `reject`. Otherwise the run may still be writing, the log may be a
window of a longer one, the run was stopped from outside (killed, or past its time limit), or
it crashed where the log cannot show it, and the verdict is `insufficient.truncated_log`.
OpenFOAM writes its fatal errors and stack traces to stderr, so they are in the log only when
stderr goes there too, as `runApplication` and `foamJob` send it
(`simpleFoam > log.simpleFoam 2>&1`). A run that crashed into a log of stdout alone
(`simpleFoam > log.simpleFoam`) leaves a log that just stops: `insufficient`, not `reject`,
unless a residual it wrote is non-finite. Verify it again once the solver has printed `End`.
With a specification, a case that set up a different problem is still a `reject`. Give the
solver a log of its own (`log.<solver>`): only an `End` after the log's last time step is the
solver's, so a utility's `End` written ahead of a cut solver's output in the same file leaves the
verdict `insufficient`.

The previous verdict names (`TRUSTWORTHY`, `NOT_TRUSTWORTHY`, `NOT_ASSESSABLE`,
`courant.verdict/1`) are kept through 1.x with `--schema 1`; the decision is the same.

Other outputs:

```bash
courant verify ./my_case --html report.html     # one self-contained file: open it, mail it
courant verify ./my_case --report md            # Markdown
courant verify ./my_case --json                 # canonical JSON, byte-identical on a re-run
courant verify ./my_case --schema 1 --json      # the previous verdict names
courant verify ./my_case --pack evidence/       # verdict + report + SHA-256 manifest of inputs
courant verify --check-pack evidence/ --root ./my_case   # anyone can re-derive it
courant verify --about                          # the error rates published for this version
```

`--about` prints the false accepts and false alarms measured for this version, each with its
denominator and confidence interval, the abstentions apart, and says so when a rate is not measured.
The HTML report's footer and the evidence pack's manifest carry the same rates. They are read
from the results that ship with Courant and are not part of the verdict, so a verdict's bytes do
not change when a results file does.

## 2b. Is it the problem that was asked? Verify against a task specification

A run can converge beautifully and still answer the wrong question: an inlet doubled, a
viscosity tripled, gravity rotated, the geometry scaled. Nothing in its log says so. When the
task is on record (an AI agent's task usually is, though sometimes only as a prompt), Courant checks
every value the task names against the case.

```bash
courant spec init ./reference_case -o spec.json --task "pitzDaily, inlet 10 m/s, k-epsilon"
courant spec hash spec.json              # lock it before the run; keep the hash
courant verify ./agent_case --spec spec.json --spec-sha256 <hash>
```

`courant spec init` drafts the specification from the case the task is written against:
boundary-condition parameters, material properties, gravity, end time, mesh scale, and, marked
as modelling choices, the solver, the turbulence model and the mesh cell counts. Review it,
delete what the task leaves open, and lock it.

The verdict then adds a conformance block, and:
- a named value that does not match makes the verdict `reject` (rule VER-5.7), with the file,
  the value found and the value asked for; so does a named patch that is certainly not in the
  case: absent from `constant/polyMesh/boundary` (groups included) and from the field file;
- a named value that cannot be read makes an otherwise clean run `insufficient`
  (`insufficient.spec_value_unreadable`, VER-5.9);
- a specification that no longer matches its locked hash makes it `insufficient`
  (`insufficient.spec_hash_mismatch`, VER-5.8), and the check is void.

`courant spec check ./case --spec spec.json` runs the conformance check alone. It needs no
log, so it works before the solver spends anything. Measured on real OpenFOAM runs (RRD
RM-18): of 20 runs with the right physics and the wrong input, a verdict without a
specification rejected 8; against the specification, 20. What a specification does not name
is not checked, and the report says so.

Each value is read from the file the specification names. Six kinds of item are also in what
ran: the solver in the log's `Exec` line, the end time in `stopAt` and the log's
last step, the turbulence model in its `turbulence` switch, a value under `0/` in the time
directory the run started from, a boundary value in its patch's type (the solver applies only
the entries its type reads), and the mesh cells and scale in `constant/polyMesh`. Since 0.7.0
(`courant verify` and `courant spec check`) they are checked against that too:
a deck run by another solver, a run that ended early, a model switched off, a run restarted from
an edited later time, a lid switched to `zeroGradient` with its old `value` left behind, or a
mesh scaled after `blockMesh` no longer conforms, and a mesh refined after it, a mesh that cannot
be read whole (binary, compressed), or a log with no `Exec` line, leaves the item not checked
(TRD SPEC-13; the measurements above were made before 0.6.0, reading the deck alone). `courant
spec init` drafts for it, leaving out the blockMeshDict items the reference's own mesh does not
give. Without a specification that names it, a verdict whose run ended away from its endTime says
so under "not checked".

## 3. Before the run: preflight

```bash
courant preflight ./my_case
```

This checks what no timestep can change before the solver spends anything:
- the viscosity's units (the top-level `nu` of `constant/transportProperties`, each interFoam
  phase's `nu`, and a `mu` through the case's density);
- linear-solver tolerances;
- relaxation on a steady loop;
- boundaries that fix both pressure and velocity (`p`, and the `p_rgh` of interFoam and the
  buoyant solvers);
- mesh quality, when `checkMesh` output exists, and the cell aspect ratio from
  `constant/polyMesh` when it does not.

`SETUP_FAULT` exits 2, with the file and value for each fault. On the corpus it caught 8 of 23
broken setups and flagged 0 of 8 good ones. Everything that needs the run is listed as not
checked, and so is each dictionary the case does not hold or that could not be read. A directory
with no case dictionary in it, such as the parent of the case or an empty directory, is
`NOT_ASSESSABLE` and exits 3; a path that does not exist is an input error and exits 4.

## 3b. Where did the answer stop changing?

Add a function object that writes the quantity you care about. For example, forces or force
coefficients, a surface average, or probes. Then:

```bash
courant convergence ./my_case
```

```
  1  Answer       forceCoeffs1/coefficient:Cd: value 0.0128 at step 1,011, 0.0128 at the end (step 2,000)
  2  Change       0.03 counts after the stopping point (limit 1 count)
  3  Iterations   989 of 1,999 past convergence (49.5%)
  4  Wall clock   60 s of 120 s past convergence (solver ClockTime)
  5  Core-hours   0.0667 past convergence (4 ranks, nProcs in the log, x wall clock)
```

(Illustrative output; your numbers come from your run.)

It exits 0 when the answer converged and 2 when it did not reach a fixed point. A case with
no monitor under `postProcessing/` is `NOT_ASSESSABLE` and exits 3: its residuals are reported,
and they are not a substitute.

What it reads and how it judges:
- **What it reads.** Monitors under `postProcessing/`: `forceCoeffs`, `forces`,
  `surfaceFieldValue`, `volFieldValue` and `probes`. Restarts across start-time folders are
  merged.
- **The default monitors.** The totals each function object writes, not their pressure/viscous
  or front/rear splits. Choose your own with `--monitor '*:Cd'`.
- **Tolerances.** Coefficients are judged to 1 count (1e-4) and everything else to 1% of its
  scale. Change this with `--tol Cd=5e-5` or `--tol-rel 'areaAverage(p)=0.002'`.
  <!-- claims-ok: 1% is a tolerance setting, not a measured result -->
- **Steady runs** are judged on whether each monitor reached a fixed point.
- **A limit cycle under a steady solver** is named as one, and no saving is claimed for it.
- **Transient runs** are reported for reference. Add `--transient-average` when your answer is
  a time-average; Courant then judges the mean's confidence interval.
- **Prices.** `--cost-per-core-hour 0.05` prices the core-hours, and `--ccf-ghz` adds FIA
  allocation unit hours.

`courant verify` on a case directory shows the same result in a CONVERGENCE block, beside the
verdict. It does not change the verdict (policy rule VER-5.4b is off).

## 4. While it runs

```bash
courant watch ./my_case
```

This prints a line when the state changes: RUNNING, FAILING (a crash, a non-finite residual,
or the worst residual three orders of magnitude above its best and above 0.1), or CONVERGED (on a steady run with monitors). When
the solver prints `End`, it prints the full verdict and exits with its code. It is read-only:
it never stops your run. To act on it, use your own job script:

<!-- docs-skip: needs a solver and a Slurm scheduler to act on -->
```bash
simpleFoam > log.simpleFoam 2>&1 &
courant watch . --exit-on-fail || scancel "$SLURM_JOB_ID"
```

On a case directory with a setup fault, `watch` is FAILING before the first timestep. On
Courant's corpus no healthy run was ever flagged (0 of 8). Courant does not claim to predict a
crash: without a setup fault, the alarm fires when the run fails.

## 4b. A folder of runs: the compute audit

```bash
courant audit ./runs --cost-per-core-hour 0.05 --html audit.html   # exit 2: runs/ holds rejected runs
```

For every run, the audit gives the verdict, the convergence and the preflight result; its exit
code is the worst run's, as for `verify --batch`. Then it totals, from the logs alone:
- the core-hours spent on results that cannot be trusted;
- the core-hours after the answer stopped changing;
- the core-hours on setups that were broken before they started.

Each total has its denominator, and the cost is shown only at your rate.

## 4c. A pre-check you send: the evidence, not the case

```bash
courant precheck ./runs --redact-paths -o precheck.zip
courant precheck --check precheck.zip      # what the receiver runs
courant report precheck.zip -o report.html   # the Verification Report, from the archive alone
```

`precheck` judges every run under `./runs` and writes one archive on your machine (without
`-o`, `courant-precheck-<date>-<digest>.zip` in the current directory):
- an evidence pack per run: `verdict.json`, `report.md`, `inputs.manifest`;
- `summary.json` and `summary.md`;
- `MANIFEST.sha256`.

No log, deck, mesh or field file goes in unless you add `--include-logs`. `--redact-paths`
replaces each run's name with a label and keeps the label map beside the archive, not in it.
A run that cannot be read is a row that says why, so the row count is the number of runs found.
The command itself sends no file and opens no network connection, and the archive stays where
it is until you send it. Usage counts may be sent after it ([NETWORK.md](NETWORK.md)).

`--check` re-reads an archive on the receiver's side: every member against the manifest, every
verdict and the summary against their schemas, and every pack against its row. Exit 0 means
intact; exit 5 names the first mismatch.

## 5. In CI

```bash
courant verify --batch runs/ --junit courant.xml     # exit 2: runs/ holds rejected runs
```

`reject` is a failed test, `insufficient` is a skipped test, and an unreadable input is an
error. Any CI system that reads JUnit (GitHub Actions, GitLab, Jenkins, Azure) shows each run as
a test. The batch exit code is 2 if any run is rejected, otherwise 3 if any is insufficient,
otherwise 4 if any is unreadable.

## 6. For AI agents (MCP)

<!-- docs-skip: starts a server that waits for an agent on stdio; tests/unit/test_mcp_e2e.py drives it end to end -->
```bash
courant mcp --root ~/runs
```

The server offers ten read-only tools, confined to the directories you name:
- `verify_run`;
- `score_agent_output`;
- `check_convergence`;
- `preflight`;
- `spec_check`;
- `draft_spec` (returns the draft and its hash; the tool itself writes nothing, and usage counts
  may be recorded and sent after it, [NETWORK.md](NETWORK.md));
- `explain_code`;
- `list_failure_modes`;
- `verifier_certification`;
- `version`.

A tool that cannot do its work answers with an MCP error result saying why, in the words the CLI
prints. The transport is stdio: the agent's host starts the server as its own process, and a
network transport is not offered.

A case that holds a link leaving those directories is refused like a path outside them, whether
or not anything exists where the link leads and whether or not a tool would read it, and so is a
link to a directory that holds the case (such as `..`). The error names the link, never where it
leads; name the directory the link points into with another `--root` to allow it. With no
`--root` the directory is the current one, except `/`, your home directory and any directory that
holds it (such as `/Users` or `/home`), where the server will not start until you name one.

`verify_run` and `score_agent_output` return `courant.verdict/2`, or the previous major with
`schema=1`. `score_agent_output` is advice to the agent, not a certification: given the task
specification and whether the agent is about to report success, it returns the verdict, the
task class, and whether the run is a *silent error* (it executed, the agent would report
success, and the gate rejects it) or an *unverified success* (the same, with `insufficient`).

To configure your client, print the settings for the directories you want it to read:

```bash
courant mcp --print-config --root ~/runs
```

`--client claude-code`, `--client codex` or `--client cursor` prints one client's configuration
([MCP.md](MCP.md)).

For Claude Code that is a single command:

<!-- docs-skip: needs the claude CLI, which CI does not have -->
```bash
claude mcp add courant -- courant mcp --root ~/runs
```

An agent that runs a simulation can then check its own result before it reports success.

## 7. What Courant does not do

- It does not make a solver faster. It shows where compute was spent after the answer was
  known, or after the run had already failed.
- It does not quantify discretisation error from a single mesh, or compare against
  experiments. Both appear under "not checked".
- It does not verify Fluent, STAR-CCM+ or any solver but OpenFOAM. It does not accept a run on an
  OpenFOAM version it reads and has not measured, nor one whose version it cannot read: any
  such version, ESI or Foundation, is judged and its accept
  withheld ([VERSIONS.md](VERSIONS.md)).
- It does not edit a case. Its `NEXT` line says what you could do (one sentence per reason);
  it applies nothing.

## 8. When something looks wrong

`courant doctor` first; then [TROUBLESHOOTING.md](TROUBLESHOOTING.md) for every exit 4, and
`courant explain CODE` for every code a verdict cites. A verdict you believe is wrong: send us the
evidence pack and the output of `courant version` ([WRONG-VERDICT.md](WRONG-VERDICT.md)).

Or write a support bundle and send us that. It holds the versions, the platform, the command line
and, if you name one, a verdict. It contains file names, hashes and check values. It does not
contain your mesh, geometry or field data, and Courant never sends it, nor any run, by itself:
apart from usage counts (off with `COURANT_TELEMETRY=0`, [NETWORK.md](NETWORK.md)), what leaves
the machine is what you send. If the run id, patch names or file names are your own words, add
`--pseudonymise`: they become `run1`, `patch1`, `file1` and the like, and paths and hostnames are
stripped.

```bash
courant doctor --bundle support.json --verdict evidence/verdict.json --pseudonymise
```
