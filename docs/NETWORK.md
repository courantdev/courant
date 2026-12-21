# What Courant contacts over the network

The rule (TRD SEC-1, USE-2): Courant never sends your runs, cases, logs, specifications,
verdicts, reports or packs anywhere. It sends usage counts by default: which command or tool
was used, the names of the options given, the exit code, Courant's version, the install route,
the OS and Python version, and a random install id, to usage.courant.dev, after telling you
once. Turn it off with `COURANT_TELEMETRY=0`, `DO_NOT_TRACK=1` or `courant usage off`.
`courant usage show` prints exactly what would be sent. Courant 1.0.0 and 1.0.1 sent nothing;
from 1.1.0 this is no longer true. No other command opens a network connection unless that is
its documented purpose, you ran it, and it names what it contacts before it does.

These tests in this repository hold this true:

- `tests/unit/test_public_network.py` runs `courant verify` on the demo runs that ship inside the
  package, in each of its outputs, with every socket and every new process refused but its own
  reading child (the process the time limit ends, which inherits the same refusals and whose
  attempts the test sees), and fails if it makes one. It then runs every visible command and every tool of the MCP server on the
  demo data with network connections refused, and fails if any of them tries to connect. The
  commands below that do contact something are run the same way: each must name its host first
  and then stop cleanly, or open no network connection of their own when the call would be
  refused anyway.
- `tests/unit/test_public_verdict_path.py` reads the code the verdict is made of: the gate, the
  checks it calls, and the commands and tools that read a run, with everything they import.
  No module of it imports a language-model client or a network library, names a model
  provider's endpoint, or starts a process (but for the workers `--jobs` asks for and the
  reading child the time limit ends, each running the verifier itself), and
  importing all of it loads no model client. A verdict is neither made by a model nor fetched
  over a network.
- `tests/unit/test_offline_surfaces.py` runs each of the three surfaces as a process of its own,
  with networking blocked before the first module of Courant loads (an audit hook, which no later
  code can remove, refuses every connection and name lookup and records what was tried), from an
  empty environment and an empty home directory: no account, no token, no key (a `.env` beside
  the checkout is not loaded, as the installed package has none), no proxy.
  `courant verify`, `courant gate`, `courant --version`, `courant --about` and `courant explain`
  on the command line; `courant-mcp` over stdio, driven by a scripted client that verifies a run
  and a case against its specification; and the GitHub Action's verify step, its own script and
  environment read from the action file, after an install step that did not happen. Each
  verifies as it does with the network on (the demo case against its own specification is
  `accept` on each, and on the command line its verdict JSON is the same byte for byte) and
  tries nothing: 0 connections, 0 lookups, no internet
  socket, no process but Python, no credentials read (`.env`, `.netrc` and token files among
  them), and neither the HTTP client nor a model provider's SDK loaded, recorded as each loads,
  in the reading child too (the
  MCP SDK itself imports the standard library's HTTP modules, for transports Courant does not
  offer).
  It also scans every module of the package for each place the code can reach the network (below)
  and fails on one this document does not list, and on a third-party telemetry or analytics
  client: no module imports one and the package depends on none. Courant's own usage counts
  (below) are sent by its own code, which this document lists.

The command line, the MCP server and the Action verify with no account and no token: none of
them has one to ask for.

## Commands that contact something

| Command | Contacts | When | What is sent |
|---|---|---|---|
| `courant update` | github.com (the releases of `courantdev/courant`, and the download host GitHub redirects to) | A packaged binary, when you run it without `--check`. A pip installation and `--check` open no network connection of their own | It downloads the binary for your platform, the release's `SHA256SUMS` and its signature, and installs nothing unless the signature checks against the release key built in (OPS-7). Nothing about your runs |
| `courant doctor --models` | openrouter.ai | Only with `--models` | Requests for OpenRouter's public model and endpoint listings, without a key. Nothing about your runs |
| `courant test run --judge llm:<provider>:<model>` | openrouter.ai for `openrouter`; api.anthropic.com for `anthropic` (paid: refused unless `COURANT_ALLOW_PAID_LLM=1` is set) | Only with an `llm:` judge, and only once the model door lets that model judge (it must be measured for judging, RRD ARC-12). Until then the command stops with exit 3 and opens no network connection of its own | With your own API key: a request for the key's daily allowance, then each Courant Test task's text |
| `courant spec extract TASK` | The provider the model door chooses: openrouter.ai | Only when the door lets the call through. Until a model is measured for extraction (RRD RM-23), it stops with exit 4 and opens no network connection of its own | The task's text you gave it. With the default `--data customer`, only to an endpoint that retains nothing (ARC-9) |
| `courant usage flush` | usage.courant.dev (or the endpoint `COURANT_USAGE_ENDPOINT` names: `https://`, or `http://` to this machine) | When you run it with usage on. With usage off, or no allowed endpoint (a development version or an editable install sends nothing to usage.courant.dev), it says so and contacts nothing; in the GitHub Action's Usage counts step, with usage off, it prints nothing | The spooled `courant.usage/1` events, at most 100 in one request, each with the fields under Usage counts below; never a file, a path or a value |

Each of these prints the host before the first request, for example
`contacting openrouter.ai (openrouter) with your OPENROUTER_API_KEY`. The key's value is never
printed or logged.

With usage on, a recorded command may also start the same sender, `courant/usage/send.py`, as a
detached process when a send is due (TRD USE-7): at most once a day for a person; from each run
in CI; and in a container outside CI, from each run after the one that printed the notice, with
no daily wait. The command itself contacts nothing and never waits for it, and the first-run
notice names the host.

An Anthropic key that is not scoped to a workspace needs every request to name one. Set
`ANTHROPIC_WORKSPACE_ID` (in the environment or `.env`, like the key) and each request to
api.anthropic.com carries it as the `anthropic-workspace-id` header. Nothing else is added, and
its value is never printed or logged. Without it, such a key is answered HTTP 400
`invalid_request_error`, and the command stops with
`Anthropic rejected the request (HTTP 400, invalid_request_error): the key is not scoped to a workspace ...`:
a request the provider rejected is never scored as the model's answer (TRD ARC-19).

## Usage counts

From 1.1.0, Courant counts how it is used and sends those counts to usage.courant.dev, unless
you turn them off. One event is one use: one command line, one MCP tool call or one Action run.
It is a flat JSON object of the schema `courant.usage/1`, which ships inside the package; each
event is checked against it before it is written and again before it is sent. Every field is always present (`null` where it does not apply):

| Field | What it holds |
|---|---|
| `schema` | `"courant.usage/1"` |
| `event` | A random id for this event, so a batch sent twice is counted once |
| `install` | The random install id, kept in `usage.json` in your config directory; `null` in CI and in the Action |
| `day` | The UTC day the event was recorded; no time of day |
| `version` | Courant's version |
| `surface` | `cli`, `mcp` or `action` |
| `route` | How Courant was installed (below) |
| `command` | The command (`verify`, `spec init`), or the MCP tool (`verify_run`) |
| `options` | The names of the options given, never their values: `--spec cases/wing.json` is sent as `--spec` |
| `exit_code` | The command's exit code, which says whether a run was accepted, rejected or insufficient; `null` on the MCP surface |
| `verdict` | The MCP surface only: the verdict word of the tool's result, or `error`; `null` elsewhere |
| `os` | `darwin`, `linux`, `windows` or `other` |
| `arch` | `arm64`, `x86_64` or `other` |
| `python` | Python's major and minor version |
| `ci` | The CI system detected from its variables' presence, or `null` |
| `container` | Whether the process runs in a container |
| `repo` | In GitHub Actions only: a hash of the repository's numeric id; `null` elsewhere |
| `mcp_client` | The MCP surface only: the client's name from its `initialize` request, mapped to a fixed list |

The install route is one of `installer`, `binary`, `pipx`, `uvx`, `uv-tool`, `pip`, `source` or
`unknown`. `binary` is a packaged binary with no installer's mark beside it. That also covers
installs made with the 1.0.0 or 1.0.1 installer, which wrote no mark, and since updated with
`courant update`, which writes none; `binary` does not mean downloaded by hand.

A person's `courant verify` on a laptop, installed with pipx:

```json
{"schema": "courant.usage/1", "event": "8f14e45fceea167a5a36dedd4bea2543",
 "install": "3b5d5c3712955042212316173ccf37be", "day": "2026-12-20", "version": "1.1.0",
 "surface": "cli", "route": "pipx", "command": "verify",
 "options": ["--json", "--spec", "--spec-sha256"], "exit_code": 2, "verdict": null,
 "os": "darwin", "arch": "arm64", "python": "3.12", "ci": null, "container": false,
 "repo": null, "mcp_client": null}
```

Never in an event: a path, a file, directory or case name, anything read from a case or a log,
a specification or a hash of one, an option's value, an error message, a host or user name, an
address, the time of day, an environment variable's value, an account, a key or a token.

**When it is sent.** The first recorded command of an install id prints this line once, on
stderr, after the command's own output (stdout is the same with usage on and off):

```text
courant: sends usage counts to usage.courant.dev (command, option names, exit code, version, OS; never files, paths or values). Off: COURANT_TELEMETRY=0, DO_NOT_TRACK=1 or `courant usage off`. docs/NETWORK.md
```

For a person, the run that prints it sends nothing: its event waits in the spool on this
machine and goes with a later run, so turning usage off before running Courant again sends
nothing at all. After that, events are sent at most once a day, by the detached sender
described above. In CI, where there is no install id, each run prints the line and sends its
own events. Outside CI, a container is treated as a person until the line has been shown: the
run that prints it (its first, the notice run) sends nothing and keeps its event, and each later
run in the same container sends, with no daily wait. So a container that runs a single command
with a fresh home sends no event. The MCP server writes the same line to its stderr when it starts, if the install
id has not been shown it. The GitHub Action's own Usage counts step prints this line in the
job's log on every run:

```text
courant: usage counts for this job (command, input names, exit code, version, OS, a hash of this repository's id) sent to usage.courant.dev. Off: set COURANT_TELEMETRY: 0 in the job's env, or the input usage: false. docs/NETWORK.md
```

**Turning it off, and seeing it.** Any one of these turns usage off, and nothing turns it back
on over another:

- `COURANT_TELEMETRY=0` (or `false`, `off`, `no`) in the environment;
- `DO_NOT_TRACK=1` in the environment;
- `courant usage off`, which writes the choice to `usage.json` and deletes the spool, so it holds
  for an MCP server a client starts or a scheduled job; `courant usage on` undoes it;
- in the GitHub Action, the input `usage: false`.

With usage off, nothing is spooled, printed or sent. `courant usage status` says whether usage is
on and which switch decided, the install id, and how many events wait in the spool;
`courant doctor` says the same in its network row. `courant usage show` prints the spooled events
exactly as they will be sent. `courant usage reset` deletes the install id and the spool, so the
next event starts a new id. A development version or an editable install sends nothing to
usage.courant.dev. On Linux, a process with no network route (a container started with
`--network none`, for example) records nothing.

**What the endpoint keeps.** usage.courant.dev keeps no IP address: it reads a request's address
only to limit how often one address may post, as a salted hash that expires within the hour,
and logs nothing. Cloudflare, which hosts it, sees each request's address as any web host does.
Send your install id (from `courant usage status`) to hello@courant.dev and its events are
deleted. Otherwise events are kept 13 months.


## Commands that open no network connection of their own

`courant verify` (including `--batch`, `--pack`, `--check-pack`, `--record`, `--about`),
`courant gate`, `courant spec init`, `hash`, `check`, `confirm` and `lock`, `courant
convergence`, `courant preflight`, `courant audit`, `courant precheck` (and `--check`;
it writes the archive for you to send yourself), `courant report` (it reads a pre-check
archive or an evidence pack and writes the report on this machine), `courant pack check` (it
checks a pack's signature against the public key you name and re-derives its verdict from the run
on this machine), `courant watch`, `courant test build`,
`courant test run` with the `courant` or `constant:` judges, `courant demo`, `courant mcp` and
`courant-mcp` (the server talks to its client over stdin and stdout only), `courant doctor`
(given a case too, and `--bundle`, which writes a file for you to send yourself), `courant explain`,
`courant history` (and `--html`: the page it writes links your local reports and loads nothing),
`courant pack check` (it checks a pack's signature against the public key you name and re-derives
its verdict on this machine), `courant usage` (`status`, `show`, `on`, `off`, `reset`: they read and write the local usage file
and spool), `courant version`, and the top-level `courant --version` and `courant --about`.


## Where the code can reach the network

Every module of the package that imports a network library (an HTTP client, a model provider's
SDK, the Docker SDK, `socket`, `ssl`, `urllib.request` and the like), opens a connection or a
server, or starts `curl`, `wget` or `docker pull`, and nothing else.
`tests/unit/test_offline_surfaces.py` finds them by reading the code, and fails when a file is
missing here or listed here and no longer reaches anything. Each file in the first table imports
its library inside the function the command calls, so loading Courant loads none of them.

| File | Reaches | When | Why |
|---|---|---|---|
| `courant/cli/commands/update.py` | github.com, with httpx | `courant update` on a packaged binary, without `--check` | To download the release you asked for, its `SHA256SUMS` and the signature, and check them before installing |
| `courant/usage/send.py` | usage.courant.dev, with httpx (or the endpoint `COURANT_USAGE_ENDPOINT` names) | After a recorded command when a send is due, in a detached process of its own; and `courant usage flush` | To send the spooled `courant.usage/1` events, in one request with no redirect followed and no proxy |
| `courant/llm/openrouter.py` | openrouter.ai, with httpx | `courant doctor --models`; an `llm:openrouter:` judge or `courant spec extract`, once the model door lets the model through | The public model listing, and the model you named, with your own key |
| `courant/llm/anthropic.py` | api.anthropic.com, with Anthropic's SDK | An `llm:anthropic:` judge, only with `COURANT_ALLOW_PAID_LLM=1` and once the door lets the model through | The model you named, with your own key |
| `courant/config.py` | Your machine's Docker daemon, with the Docker SDK (its own socket, or `DOCKER_HOST` if you set one) | No public command: `courant doctor` no longer asks it (1.0.0). Only a caller of `Settings.docker_ready()` asks whether the daemon is running | To say whether Docker is usable for a solve; nothing is sent but the daemon's ping |


## Outside the commands

- The installer, `curl -fsSL https://github.com/courantdev/courant/releases/latest/download/install.sh | sh`, downloads the
  binary, `SHA256SUMS` and its signature from the releases of github.com/courantdev/courant, and
  checks the signature. On macOS it verifies the signature
  with the system's own JavaScript (`osascript`) and refuses if it cannot, unless
  `COURANT_REQUIRE_SIGNATURE=0`; elsewhere it uses python3 with `cryptography` or OpenSSL 3 (on
  Linux it says when neither is, and that only the checksum was checked). The GitHub Action
  runs the same installer from its own repository; the check it then runs contacts nothing, and
  its own Usage counts step sends the job's usage counts to usage.courant.dev unless the input
  is `usage: false` or the job's env turns usage off (`COURANT_TELEMETRY: 0`, `DO_NOT_TRACK: 1`).
- Installing with pip downloads the `courant-dev` package from the package index you use.
  PyPI's `courant` is an unrelated project: install `courant-dev`. The command is `courant`.

## For a privacy page

> Courant runs on your machine. It never sends your runs, cases, results, files or paths
> anywhere. From version 1.1.0 it sends usage counts to usage.courant.dev unless you turn them
> off (`COURANT_TELEMETRY=0`, `DO_NOT_TRACK=1` or `courant usage off`): the command, the option
> names, the exit code, the version, the install route, the OS and Python version, a random
> install id, and in GitHub Actions a hash of the repository's numeric id. Our endpoint keeps no
> IP address; Cloudflare, which hosts it, sees each request's address as any web host does. We
> keep the events 13 months, and delete an install id's events on request. Other commands contact
> the network only when you run them, and each names the host first.
