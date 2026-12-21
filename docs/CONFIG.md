# Configuration: `courant.toml`

Courant needs no configuration to verify a run. `courant.toml`, at the repository root, tells
`courant gate` and the GitHub Action which runs to verify and how the check passes. Its keys are
frozen for 1.x: a later release may add a key, never remove or rename one.

```toml
fail-on = "not-accept"
pack-store = "evidence"

[[run]]
paths = ["runs/*.log.gz"]

[[run]]
paths = ["cases/inlet"]
spec = "specs/inlet.json"
spec-sha256 = "4bda16efc2156fe68769be3e67c43440a9771f9ce539c7bfdefe2c8d43abc035"
```

## The top level

| Key | What it is |
|---|---|
| `fail-on` | `not-accept` (the default): the check fails on anything but accept. `reject`: an insufficient run passes, and the summary says so. A void or invalid specification, a run with no output and an unreadable input fail the check either way |
| `pack-store` | A path inside the repository; each run's evidence pack is copied there |
| `courant-version` | Optional: the gate refuses to run under any other Courant version |
| `rules` | Reserved; leave it out |

## Each `[[run]]` group

| Key | What it is |
|---|---|
| `paths` | Required. Case globs, relative to the repository root: case directories or solver logs (`.log`, `.log.gz`) |
| `outputs` | Where each run's log and results are when the repository does not hold them: a directory with one entry per run name (`outputs/<name>/`, `outputs/<name>.log` or `outputs/<name>.log.gz`). A run with no output there fails the check |
| `spec` | The task specification (`courant.spec/1`) the runs were asked to meet |
| `spec-sha256` | Required with `spec`: the 64 hexadecimal digits it was locked at (`courant spec hash`) |
| `log` | The solver log of the one case `paths` names, whatever it is called and wherever it is; not with `outputs` |

An unknown key is an error that names it and the keys allowed, and the gate exits 4: a misspelt
key never becomes a silent default.

## The same settings elsewhere

The Action's inputs and `courant gate`'s options add one more `[[run]]` group and override the
top-level keys ([the Action](ACTION.md)). Every `courant gate` option but `--jobs`, `--cache` and
`--debug` can also be set as an environment variable `COURANT_GATE_<OPTION>`, which is how the
Action passes its inputs.

| Environment variable | What it does |
|---|---|
| `COURANT_CACHE_DIR` | Where `courant verify --batch` and `courant gate --cache` keep the verdict cache (else `$XDG_CACHE_HOME/courant/verdicts` where that variable is an absolute path, else `~/.cache/courant/verdicts`; a relative `XDG_CACHE_HOME` is ignored, as the XDG Base Directory spec says) |
| `COURANT_DEBUG=1` | Print the traceback of an internal error, as `--debug` does |
| `COURANT_REQUIRE_SIGNATURE` | For the installer: `1` refuses a binary whose signature it cannot check (Linux), `0` installs after the checksum alone where it cannot (macOS) ([Install](INSTALL.md)) |

```bash
courant gate --help
```
