# What Courant contacts over the network

The rule (TRD SEC-1): no Courant command opens a network connection unless that is its
documented purpose, you ran it, and it names what it contacts before it does. Courant has no
account, no telemetry and no service of its own: nothing is sent to Courant, ever.

These tests in this repository hold this true:

- `tests/unit/test_public_network.py` runs `courant verify` on the demo runs that ship inside the
  package, in each of its outputs, with every socket and every new process refused but its own
  reading child (the process the time limit ends, which inherits the same refusals and whose
  attempts the test sees), and fails if it makes one. It then runs every visible command and every tool of the MCP server on the
  demo data with network connections refused, and fails if any of them tries to connect. The
  commands below that do contact something are run the same way: each must name its host first
  and then stop cleanly, or contact nothing at all when the call would be refused anyway.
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
  and fails on one this document does not list, and on telemetry: no module imports a telemetry or
  analytics client and the package depends on none.

The command line, the MCP server and the Action verify with no account and no token: none of
them has one to ask for.

## Commands that contact something

| Command | Contacts | When | What is sent |
|---|---|---|---|
| `courant update` | github.com (the releases of `courantdev/courant`, and the download host GitHub redirects to) | A packaged binary, when you run it without `--check`. A pip installation and `--check` contact nothing | It downloads the binary for your platform, the release's `SHA256SUMS` and its signature, and installs nothing unless the signature checks against the release key built in (OPS-7). Nothing about your runs |
| `courant doctor --models` | openrouter.ai | Only with `--models` | Requests for OpenRouter's public model and endpoint listings, without a key. Nothing about your runs |
| `courant test run --judge llm:<provider>:<model>` | openrouter.ai for `openrouter`; api.anthropic.com for `anthropic` (paid: refused unless `COURANT_ALLOW_PAID_LLM=1` is set) | Only with an `llm:` judge, and only once the model door lets that model judge (it must be measured for judging, RRD ARC-12). Until then the command stops with exit 3 and contacts nothing | With your own API key: a request for the key's daily allowance, then each Courant Test task's text |
| `courant spec extract TASK` | The provider the model door chooses: openrouter.ai | Only when the door lets the call through. Until a model is measured for extraction (RRD RM-23), it stops with exit 4 and contacts nothing | The task's text you gave it. With the default `--data customer`, only to an endpoint that retains nothing (ARC-9) |

Each of these prints the host before the first request, for example
`contacting openrouter.ai (openrouter) with your OPENROUTER_API_KEY`. The key's value is never
printed or logged.

An Anthropic key that is not scoped to a workspace needs every request to name one. Set
`ANTHROPIC_WORKSPACE_ID` (in the environment or `.env`, like the key) and each request to
api.anthropic.com carries it as the `anthropic-workspace-id` header. Nothing else is added, and
its value is never printed or logged. Without it, such a key is answered HTTP 400
`invalid_request_error`, and the command stops with
`Anthropic rejected the request (HTTP 400, invalid_request_error): the key is not scoped to a workspace ...`:
a request the provider rejected is never scored as the model's answer (TRD ARC-19).


## Commands that contact nothing

`courant verify` (including `--batch`, `--pack`, `--check-pack`, `--record`, `--about`),
`courant gate`, `courant spec init`, `hash`, `check`, `confirm` and `lock`, `courant
convergence`, `courant preflight`, `courant audit`, `courant precheck` (and `--check`;
it writes the archive for you to send yourself), `courant report` (it reads a pre-check
archive or an evidence pack and writes the report on this machine), `courant watch`, `courant test build`,
`courant test run` with the `courant` or `constant:` judges, `courant demo`, `courant mcp` and
`courant-mcp` (the server talks to its client over stdin and stdout only), `courant doctor`
(given a case too, and `--bundle`, which writes a file for you to send yourself), `courant explain`,
`courant history` (and `--html`: the page it writes links your local reports and loads nothing),
`courant version`, and the top-level `courant --version` and `courant --about`.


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
  runs the same installer from its own repository; the check it then runs contacts nothing.
- Installing with pip downloads the `courant-dev` package from the package index you use.
  PyPI's `courant` is an unrelated project: install `courant-dev`. The command is `courant`.

## For a privacy page

> Courant runs on your machine and has no account, no telemetry and no service of its own; it
> never sends your runs, cases or results anywhere. Its checks open no network connection. Only
> these contact the network, only when you run them, and each names the host first:
> `courant update` downloads a release from github.com; `courant doctor --models` reads
> OpenRouter's public model list; and a language model you choose (an `llm:` judge for the
> Courant Test, or `courant spec extract`) sends that task's text to the model provider with
> your own API key.
