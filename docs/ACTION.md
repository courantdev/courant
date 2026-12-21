# Courant in CI: the GitHub Action

The Action runs `courant gate` on the runs a repository names: one verdict per run, one row per
run in the job summary, one evidence pack per run kept as a workflow artefact, and a check that
fails unless every run is accepted (by default). It needs no secret and no account, and makes no
network call but fetching the Courant release, uploading the artefacts and, unless its input
`usage` is `false`, sending the job's usage counts from a step of its own that always exits 0.

## Usage

From 1.0.0 the Action has a repository of its own, `courantdev/courant-action`, with a `v1` tag
that moves to each 1.x release:

```yaml
- uses: courantdev/courant-action@v1
  with:
    paths: runs/*
```

To pin it exactly, use a commit of that repository instead of the tag:

```yaml
- uses: courantdev/courant-action@<the commit you reviewed>
  with:
    paths: runs/*
```

The Action also lives in this repository and keeps working there. Its tag pins the Action's own
steps; its `courant-version` defaults to `latest`, so name the release too to pin what it installs:

```yaml
- uses: courantdev/courant/.github/actions/courant-gate@v1.1.0
  with:
    courant-version: 1.1.0
    paths: runs/*.log.gz
    spec: task/spec.json
    spec-sha256: ${{ vars.TASK_SPEC_SHA256 }}
```

Repositories rarely commit solver output, so a workflow usually runs or fetches the case in one
job, keeps its output as an artefact, and verifies it in the next (`outputs` names where).

## Inputs

| Input | What it is |
|---|---|
| `paths` | Case globs, case directories or solver logs (`.log`, `.log.gz`), relative to `working-directory`. Optional when `courant.toml` names them |
| `outputs` | Where each run's log and results are when they are not in the case |
| `spec` | The task specification (`courant.spec/1`) the runs were asked to meet |
| `spec-sha256` | The hash the specification was locked at. Required with `spec` |
| `log` | The solver log of the one case `paths` names, whatever it is called; it must lie inside the case |
| `fail-on` | `not-accept` (the default) fails on anything but accept; `reject` lets an insufficient run pass |
| `pack-store` | A path in the repository where each evidence pack is also kept |
| `courant-version` | The Courant release to install, such as `1.1.0`, or `latest` for the newest. A release named here is also required: the check refuses any other `courant`, with `install: false` too. In courantdev/courant-action the default is empty, which installs the release the action's tag or commit was written for; in this repository's copy the default is `latest`, so set `courant-version` there to pin the release |
| `config` | The settings file, when it is not `courant.toml` at the repository root |
| `working-directory` | The directory the globs are relative to |
| `install` | `false` uses the `courant` already on `PATH` |
| `checks` | `next` also runs the checks that ship behind a flag before they are on by default |
| `timeout` | Seconds to read one run before it is stopped (`0`: no limit); a stopped run has no verdict |
| `usage` | `false` turns off the usage counts the Usage counts step sends after the check; `COURANT_TELEMETRY: 0` in the job's `env` does the same. The check is the same either way |

## Outputs

`exit-code` (0 the check passes, 1 a run fails it, 4 something could not be judged, 64 an input
the command cannot take), `packs` (the evidence packs' directory), `artefact` (the name of the
workflow artefact this use uploaded), `document` (the path of `courant.gate/1`, the counts and each
run's verdict), and the counts `accept`, `reject`, `insufficient`, `insufficient-tier2`,
`unjudged` and `total`. Each run's tier and zone in the document, and the count
`insufficient-tier2` (runs insufficient only because their OpenFOAM version is one Courant reads
and has not measured; a run on such a version insufficient for another reason, such as a log cut
short, is counted in `insufficient`), are written with the default `checks`.

## The same check on any CI system

`courant gate` is the Action's logic and runs anywhere; `courant gate --json` prints
`courant.gate/1`. Without it, `courant verify --batch` writes one JUnit test per run, which any CI
system shows:

```bash
courant verify --batch runs/ --junit courant.xml     # exit 2: runs/ holds a rejected run
```

`reject` is a failed test, `insufficient` a skipped test, and an unreadable input an error.
Settings for both: [Configuration](CONFIG.md).
