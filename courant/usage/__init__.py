"""Usage counts: what Courant records about its own use (TRD §50, USE-1 to USE-6;
the usage spec).

- `record`: the command line's recorder, called once by `courant/cli/main.py` after a command's
  exit code is fixed. It spools one validated `courant.usage/1` event and prints the notice.
- `state`: `usage.json` (the install id, the notice day, `courant usage off`) and the spool.
- `environment`: the switches, CI and container classification, the Linux `/proc` rule, and the
  platform names.
- `validate`: the event's check against the packaged schema and the 1,024-byte limit.
- `notice`: the first-run notice, as S worded it.

- `send`: the sender (T-USAGE-SEND): the endpoint rule, when a send is due, the detached
  process a recorded command starts, and the one `POST` it makes.

- `entry`: the `courant-mcp` console script and the start of `courant mcp` (T-USAGE-MCP): it
  starts the sender through `send.start_if_due` when `record.serving` says a send may come from
  this start, before the server serves, then runs the server. The server itself records through
  `record.note` and never imports `send` or `entry`.

`send` is the one module here that sends or starts a process; it imports its HTTP client inside a
function. `entry` is the one other module that imports `send`: it is a launcher, never imported
by the verdict path (`tests/unit/test_public_verdict_path.py`). The others open no socket, load
no HTTP client and start no process. No module here reads a case.
"""
