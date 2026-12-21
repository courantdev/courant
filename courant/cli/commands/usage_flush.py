"""`courant usage flush`: send the spooled usage events now (TRD USE-7; the usage spec
§7.3, §7.5, §11; T-USAGE-SEND C9).

It runs the sender (`courant.usage.send.run`) in the foreground, whatever `last_attempt` says, and
writes `last_attempt`. Before the request it names the host on stderr; afterwards it prints one
line on stdout with the sent, kept and dropped counts. With usage off, or no allowed endpoint, it
says so and contacts nothing. In the Action's "Usage counts" step (`environment.surface` is
`action`), with usage off for any reason `record.decide` gives, it prints nothing, as the step does
under `usage: false`: the step holds no copy of the switch (the review of T-REL-REVIEW-1-0-2's C4
fixes). There, with usage on and an allowed endpoint, it first writes the Action's notice
(`notice.ACTION_NOTICE`) once on stderr (T-USAGE-ACTION C5). It exits 0 in every case and records nothing (`usage` is one of the
commands `courant/cli/main.py` does not record).

`--background` is the frozen binary's sender (C2's argv, `courant usage flush --background`): the
same run, writing nothing to any stream. It is not a declared option, so it stays out of the
help and the flag pin: `Command` takes it out of the arguments before click parses the rest, and
click's own usage errors (exit 64) hold for everything else.

This module sends, so it is classified apart from `courant usage`'s other subcommands
(`MAY_REACH_OUT` in tests/unit/test_public_verdict_path.py), and `courant/cli/commands/usage.py`
does not import it: `courant/cli/main.py` registers it on the `usage` group.
"""

from __future__ import annotations

import os
import sys

import typer
from typer.core import TyperCommand

#: The hidden argument of the frozen sender.
BACKGROUND = "--background"


class Command(TyperCommand):
    """`flush`'s command: `--background` (before any `--`) is taken out of the arguments and
    noted in the context, so it is no declared option and click parses the rest as usual."""

    def parse_args(self, ctx, args):
        args = list(args)
        end = args.index("--") if "--" in args else len(args)
        if BACKGROUND in args[:end]:
            ctx.meta[BACKGROUND] = True
            args = [a for a in args[:end] if a != BACKGROUND] + args[end:]
        return super().parse_args(ctx, args)


def _err(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def flush(ctx: typer.Context,
          foreground: bool = typer.Option(True, "--foreground",
                                          help="Send now and say what was done (the default)."),
          timeout: float = typer.Option(10.0, "--timeout", min=1.0, max=10.0, metavar="S",
                                        help="End the request after S seconds (1 to 10).")
          ) -> None:
    """Send the spooled usage events now, in one request to the usage endpoint
    (usage.courant.dev, or COURANT_USAGE_ENDPOINT). It names the host first, then prints how many
    events were sent, kept for a later send, and dropped. With usage off it contacts nothing."""
    del foreground                          # the default; --background is the other way
    background = bool(ctx.meta.get(BACKGROUND))

    from courant.cli.commands.usage import _describe as describe
    from courant.usage import environment, notice, record, send

    if background:
        send.run(timeout)
        return

    found = record.decide(os.environ)
    if not found.on:
        if environment.surface(os.environ) != environment.ACTION:   # the Action's step: silent
            print(f"usage: {describe(found)}; nothing was sent and nothing was contacted")
        return
    url = send.current_endpoint(os.environ)
    if url is None:
        print("usage: no allowed endpoint (a development version or an editable install sends "
              f"nothing to the default, and {send.ENDPOINT_VARIABLE} must be https:// or "
              "http:// to this machine); nothing was contacted")
        return
    if environment.surface(os.environ) == environment.ACTION:
        notice.show(sys.stderr, notice.ACTION_NOTICE)   # the Action's Usage counts step (C5)
    send.write_last_attempt()
    result = send.run(timeout,
                      announce=lambda host: _err(f"contacting {host} (usage counts)"))
    line = f"usage: {result.sent} sent, {result.kept} kept, {result.dropped} dropped"
    if result.skipped == "busy":
        line += " (another sender is running; nothing was contacted)"
    elif result.skipped == "nothing to send":
        line += " (nothing to send)"
    elif result.attempted and result.status is None:
        line += " (the endpoint could not be reached; the events are kept)"
    elif result.attempted and send.refused(result.status):
        line += f" (the endpoint refused the batch with {result.status}; it was dropped)"
    elif result.attempted and result.sent == 0:
        line += f" (the endpoint answered {result.status}; the events are kept)"
    print(line)
