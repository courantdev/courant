# Troubleshooting

Start with `courant doctor`: it says which Python and install route it found, whether `courant`
on your `PATH` is this installation, whether the MCP extra is installed, and the supported
OpenFOAM versions. `courant doctor ./my_case` adds the fork, version, tier and zone it reads in a
case. It opens no network connection of its own.

```bash
courant doctor
courant explain exit
```

`courant explain exit` prints every command's exit codes, frozen for 1.x
([Stability](STABILITY.md)). Exit 4 means Courant
could not do what was asked, and every exit 4 prints one line on stderr saying why (a command that
judges many runs prints it beside its report). An exit 4 is never a verdict. The line and the
table below say what to do.

## Every exit 4, and what to do

| Command | Exit 4 when | What to do |
|---|---|---|
| `verify` | the inputs could not be read, or an option was refused | Read the one line: it names the file or the option. A case directory needs its solver log: name one with another name or place with `--log FILE`. A read stopped at the time limit names the limit and the file being read: raise it with `--timeout SECONDS` (0: no limit) |
| `convergence` | the inputs could not be read, or an option was refused | Check the path is the case directory. A case directory that holds its solver log but no function object's output under `postProcessing/` (forces, a surface average, probes) is not 4 but 3 (not assessable): add one and run the case again; with no solver log either it is 4, and `--log` names the log |
| `watch` | no such case or log, or no solver log in it | Point it at the case directory the solver writes its log into, or at the log itself |
| `gate` | something could not be judged: a configuration error, a pattern that matches no run, a run with no output, an unreadable input | The line says why or how many. Check `courant.toml` (an unknown key is named, [Configuration](CONFIG.md)), that `paths` match runs from the working directory, and that `outputs` holds each run's log |
| `verify --batch` | no run is rejected or insufficient, and one could not be read; or no run was found | The line says how many runs could not be read. Check the directory holds case directories or logs (`.log`, `.log.gz`) |
| `audit` | no run is rejected or insufficient, and one could not be read; or no run was found | As for `verify --batch`: check the directory holds runs |
| `precheck` | no run was found, an option was refused, or the archive is not a readable zip | Point it at the folder that holds the runs; for `--check`, the archive `courant precheck` wrote, whole |
| `preflight` | the inputs could not be read, or an option was refused | The path must exist; a directory with no case dictionary in it is not 4 but 3 (not assessable) |
| `spec check` | the inputs could not be read, or an option was refused | Check the case path and that `--spec` names a `courant.spec/1` file |
| `spec init` | the inputs could not be read, or an option was refused | Point it at a reference case directory with `system/` and `constant/` |
| `spec hash` | the inputs could not be read, or an option was refused | Check the specification file exists and is JSON |
| `spec extract` | no task file, a refused option, or no model may extract it | Extraction by a model stays off until a model is measured for it: write the specification with `courant spec init` from a reference case instead |
| `spec confirm` | the inputs could not be read, or an option was refused | Check the specification file, and that `--date` is `YYYY-MM-DD` |
| `spec lock` | the inputs could not be read, or an option was refused | Check the specification file exists and is JSON |
| `report` | not an archive or a pack this build reads, or an option was refused | Give it the folder `verify --pack` wrote or the archive `precheck` wrote. A pack or archive whose evidence fails its own check is 5, not 4 |
| `pack check` | the public key is not 32 bytes of hex, this install has no `cryptography` package, or another courant version made the pack | Give `--public-key` as the signer's 64 hex characters, never a file name. Without `cryptography`, install it into Courant's own environment: `pip install 'cryptography>=42'`. A pack another version made is re-checked with that version, as the line names |
| `history` | a path does not exist, or the page would be written over a record or report it lists or through a link, or could not be written | Name existing record files or folders, and write `--html` to a new file |
| `explain` | no entry has this id | Copy the code as the verdict prints it (`residual.not_converged`, `insufficient.no_output`, `VER-5.3`); `courant explain exit` for the exit codes |
| `mcp` | a start-up refusal: no `--root` where the default would be `/`, the home directory or one that holds it, or the MCP extra is missing | Name the directories the agent may read with `--root DIR`. Install the extra: `pip install 'courant-dev[mcp]'` into Courant's own environment ([MCP](MCP.md)) |
| `doctor` | the support bundle could not be written, or the case named does not exist or could not be read | Write `--bundle` to a writable path; check the case path |
| every command | an internal error: one line naming the command and the version | Run it again with `--debug` for the traceback, and [report it](WRONG-VERDICT.md) with that output |

A usage error (an unknown option, a missing argument, a value of the wrong type) exits 64 on every
command, never 2, so a mistyped flag in a CI job is never read as a rejected run.

## A verdict you did not expect

- **`insufficient`**: the verdict carries one `insufficient.*` code. `courant explain` that code
  says what was missing and what to change. `insufficient.unsupported_version` means the run is
  on an OpenFOAM version Courant has not measured ([Supported versions](VERSIONS.md)).
- **`reject` on a run you believe is right**: `courant explain` each reason's code. If the gate is
  wrong, [report it](WRONG-VERDICT.md) with the evidence pack.
- **A log that stops before the solver's `End`**: not called a crash unless it shows one. Send the
  solver's stderr into its log (`simpleFoam > log.simpleFoam 2>&1`) so a fatal error is in it.

Each code's entry is generated from the one registry the verdict, `courant explain` and the MCP
tool `explain_code` read, so the three never disagree. Every entry, with the exit tables, is on
one page: the [code reference](CODES.md).
