"""`courant doctor`: what a stranger needs before the first verdict (GATE-19).

Python (against the distribution's own `Requires-Python`), PATH, the install route, the MCP extra
and the supported-versions table as `courant.forks` read it (the measured set, each tier, and, when
the shipped table was refused, why: every accept is then withheld). Given a case, the fork and
version the gate reads there, read as `courant verify` reads it (in its child process, under its
one time limit, GATE-10), D3's tier and the zone. Rows that do not concern the gate are not shown.

It contacts nothing itself; only `--models`, which the user asks for by name, reads OpenRouter's
public model listing (no key) and names the host before it does (docs/NETWORK.md). Its network
row also reads whether usage counts are on, as `courant usage status` says it, and creates
nothing. The previous product's cloud account commands (`login`, `logout`,
`whoami`) and doctor's probe of its API are gone: there is no Courant account or API to sign in
to; the one Courant service is the usage endpoint, which doctor does not contact.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import sysconfig
from collections.abc import Mapping, Sequence
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from courant import DISTRIBUTION, __version__
from courant.cli import exits
from courant.install_route import editable_url, under
from courant.install_route import inputs as route_inputs
from courant.install_route import route as fine_route
from courant.verify import limit

console = Console()

#: One row of doctor's table: the label, ✓ (True), — (None) or ✗ (False), and the detail.
Row = tuple[str, "bool | None", str]

#: Where every route is listed, each with what it needs (the installer's `--routes`).
ROUTES = "sh install.sh --routes"

#: D3's tiers, as a row says them (`courant.forks.tier` decides which).
TIER_WORDS: dict[int | None, str] = {
    1: "a measured OpenFOAM version: the gate's error rates were measured on it",
    2: "read and not measured: an accept is withheld (insufficient, VER-5.10)",
    3: "not supported: an accept is withheld, and the verdict says the version is not supported",
    None: "the fork or the version was not read",
}
TIER_MARK: dict[int | None, bool | None] = {1: True, 2: None, 3: False, None: None}
#: An admitted candidate pair's tier (TRD ADP-13, `courant.forks.CANDIDATE`): judged as measured,
#: with no published error rate. Both rows that name it say this.
CANDIDATE_WORDS = ("tier 1 (candidate pair under measurement for this release: no published "
                   "error rate)")


def doctor(
    case: str = typer.Argument(
        None, show_default=False,
        help="a case directory or a solver log: also say the fork and version the gate reads "
             "there, its tier and its zone (read as courant verify reads it; the command itself "
             "writes nothing)"),
    checks: str = typer.Option(
        None, "--checks", show_default=False,
        help="with CASE: read it under these checks, as on courant verify ('default', the "
             "default, or 'next')"),
    log: str = typer.Option(
        None, "--log", help="with CASE: the case's solver log, as on courant verify"),
    timeout: float = typer.Option(
        None, "--timeout", min=0, show_default=False,
        help="with CASE, as on courant verify: " + limit.help_text()),
    models: bool = typer.Option(
        False, "--models",
        help="list the models the model door may call, and which of them OpenRouter's "
             "live listing has dropped, and exit. This reads OpenRouter's public model listing "
             "over the network, without a key; nothing else in doctor uses the network"),
    bundle: str = typer.Option(
        None, "--bundle",
        help="write a support bundle (courant.support/1: versions, platform, the command "
             "line, and a verdict if --verdict names one; no case data) to this file, and exit"),
    verdict: str = typer.Option(
        None, "--verdict", help="with --bundle: a verdict JSON file to include"),
    pseudonymise: bool = typer.Option(
        False, "--pseudonymise",
        help="with --bundle: replace the run id, patch names, file names and item names with "
             "stable pseudonyms and strip paths and hosts, so the bundle can be shared"),
) -> None:
    """Check what Courant needs on this machine (Python, PATH, the install route, the MCP extra,
    the supported OpenFOAM versions) and, given a case, the version, tier and zone the gate reads
    there. The first thing to run when something is off. Contacts nothing itself; only --models
    contacts OpenRouter."""
    if bundle:
        from courant.verify import support
        from courant.verify.schema import canonical_json

        try:
            out = Path(bundle)
            out.write_text(canonical_json(support.build(sys.argv, verdict, pseudonymise=pseudonymise)))
        except (ValueError, OSError) as exc:
            # One line on stderr, never wrapped (VER-10: every exit 4 prints one reason line).
            print(f"courant doctor: {exc}", file=sys.stderr)
            raise typer.Exit(exits.UNREADABLE) from exc
        console.print(f"support bundle written: {out} (not sent; Courant never sends a bundle)", markup=False)
        return
    if models:
        _show_models()
        return
    if case is None and (checks is not None or log is not None or timeout is not None):
        raise typer.BadParameter("--checks, --log and --timeout say how CASE is read: name a CASE")
    mode = checks if checks is not None else "default"
    if case is not None:
        _refuse_case(case, mode, log)

    rows = installation_rows()
    failed = None
    if case is not None:
        try:
            read = read_case(case, mode, log,
                             limit.DEFAULT_TIMEOUT if timeout is None else timeout)
        except (OSError, ValueError) as exc:          # InputError is a ValueError
            rows.append(("case", False, f"{case}: could not be read"))
            failed = " ".join(str(exc).split())
        else:
            if isinstance(read, limit.TimedOut):      # GATE-10: no verdict, so no case rows
                rows.append(("case", False, f"{case}: not read within the time limit"))
                failed = read.sentence()
            else:
                rows += case_rows(case, read, mode)
    _print(rows)
    if failed is not None:
        print(f"courant doctor: {case}: {failed}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)


def _refuse_case(case: str, mode: str, log: str | None) -> None:
    """Exit 4 with one line on stderr for a case doctor cannot be asked to read."""
    from courant.case.reads import is_file
    from courant.verify.checks import MODES

    why = None
    if mode not in MODES:
        why = f"--checks must be one of {', '.join(MODES)}, not {mode}"
    elif not os.path.lexists(case):
        why = f"no such path: {case}"
    elif log is not None and not is_file(log):         # VER-24: one --log on every surface
        why = f"no such log file: {log}"
    if why is not None:
        print(f"courant doctor: {why}", file=sys.stderr)
        raise typer.Exit(exits.UNREADABLE)


def _print(rows: Sequence[Row]) -> None:
    table = Table(show_header=False, box=None, padding=(0, 2, 0, 0))
    for label, ok, detail in rows:
        mark = "[green]✓[/green]" if ok else ("[yellow]—[/yellow]" if ok is None
                                              else "[red]✗[/red]")
        # Escaped: a detail such as "pip install 'courant-dev[mcp]'" is text, not markup.
        table.add_row(mark, escape(label), f"[dim]{escape(detail)}[/dim]")
    console.print(table)


# ---------------------------------------------------------------- the installation
def installation_rows() -> list[Row]:
    """The rows that describe this installation, in their order."""
    frozen = bool(getattr(sys, "frozen", False))
    route, route_ok, route_detail = install_route(**route_inputs())
    return [
        ("version", True, __version__),
        ("python", *python_row(requires_python(), tuple(sys.version_info[:3]), frozen=frozen,
                               executable=sys.executable)),
        ("PATH", *path_row(shutil.which("courant"), own_scripts(frozen), route=route)),
        ("install route", route_ok, route_detail),
        _mcp_row(),
        *versions_rows(),
        _foamlib_row(),
        _model_row(),
        # Said, because "does it phone home" is the question a security review asks first.
        ("network", True, _network_detail()),
    ]


def _network_detail() -> str:
    """The network row: doctor itself contacts nothing, and whether usage counts are on, in the words
    `courant usage status` prints, from the same function (`_describe` of `record.decide`).
    `decide` without `look` creates nothing and reads no more than the recorder would."""
    from courant.cli.commands.usage import _describe
    from courant.usage import record

    return (f"doctor itself contacted nothing; usage counts: "
            f"{_describe(record.decide(os.environ))}; the usage sender and the commands that "
            "contact something: docs/NETWORK.md")


def requires_python() -> str | None:
    """The Python versions this distribution supports, from its installed metadata (written from
    `pyproject.toml`'s `requires-python`, the one source); None where there is none to read."""
    from importlib import metadata

    try:
        return metadata.metadata(DISTRIBUTION).get("Requires-Python")
    except metadata.PackageNotFoundError:
        return None


_CLAUSE = re.compile(r"^\s*(>=|<=|==|!=|>|<)\s*(\d+(?:\.\d+)*)\s*$")
_COMPARE = {">=": tuple.__ge__, "<=": tuple.__le__, "==": tuple.__eq__, "!=": tuple.__ne__,
            ">": tuple.__gt__, "<": tuple.__lt__}


def _within(spec: str, version: tuple[int, ...]) -> bool | None:
    """Whether `version` meets every clause of a `Requires-Python` such as `>=3.11,<3.13`; None
    for a clause of another form (a wildcard, `~=`), which is not judged here."""
    for clause in spec.split(","):
        if not clause.strip():
            continue
        m = _CLAUSE.match(clause)
        if m is None:
            return None
        want = tuple(int(x) for x in m.group(2).split("."))
        width = max(len(want), len(version))
        have = tuple(version) + (0,) * (width - len(version))
        if not _COMPARE[m.group(1)](have, want + (0,) * (width - len(want))):
            return False
    return True


def python_row(requires: str | None, version: tuple[int, ...], *, frozen: bool,
               executable: str) -> tuple[bool | None, str]:
    """The python row: this interpreter against the distribution's `Requires-Python`."""
    shown = ".".join(str(n) for n in version)
    if frozen:
        return True, f"{shown}, bundled in the binary ({executable})"
    if not requires:
        return None, (f"{shown} ({executable}); the versions Courant supports were not read: "
                      f"no package metadata for {DISTRIBUTION}")
    within = _within(requires, version)
    if within is None:
        return None, f"{shown} ({executable}); Courant asks for Python {requires}, not judged here"
    if within:
        return True, f"{shown} ({executable}), within {requires}"
    return False, (f"{shown} ({executable}): Courant needs Python {requires}; the installer's "
                   f"binary brings its own ({ROUTES})")


def _user_install() -> bool:
    """Whether this distribution is installed in the user site (`pip install --user`)."""
    import site
    from importlib import metadata

    try:
        root = str(metadata.distribution(DISTRIBUTION).locate_file(""))
    except metadata.PackageNotFoundError:
        return False
    return under(root, site.getusersitepackages())


def own_scripts(frozen: bool, *, in_venv: bool | None = None,
                user_install: bool | None = None) -> list[str]:
    """The directories this installation's `courant` is in: the binary's own, or this Python's
    scripts directory, and its user scheme's only for a `--user` install outside a virtual
    environment (inside one this installation cannot be in the user site, and the user scheme's
    directory, ~/.local/bin on Linux, is where the installer's binary goes). Read from this
    process unless `in_venv` and `user_install` are given."""
    if frozen:
        return [os.path.dirname(sys.executable)]
    dirs = [sysconfig.get_path("scripts")]
    if in_venv is None:
        in_venv = os.path.realpath(sys.prefix) != os.path.realpath(sys.base_prefix)
    if not in_venv and (_user_install() if user_install is None else user_install):
        try:
            dirs.append(sysconfig.get_path("scripts", sysconfig.get_preferred_scheme("user")))
        except (KeyError, ValueError):                  # no user scheme on this platform
            pass
    return [d for d in dict.fromkeys(dirs) if d]


def path_row(found: str | None, own: Sequence[str], *, route: str) -> tuple[bool | None, str]:
    """The PATH row: whether the `courant` PATH finds (`found`) is this installation's."""
    here = own[0] if own else "this installation's scripts directory"
    if found is None:
        if route == "uv":
            return None, "courant is not on PATH: uvx runs it without putting it there"
        return False, f"courant is not on PATH; add {here} to PATH"
    # The file, not its directory: another `courant` may share this installation's directory.
    mine = {os.path.realpath(os.path.join(d, "courant" + suffix)) for d in own
            for suffix in ("", ".exe")}
    if os.path.realpath(found) in mine:
        return True, found
    return None, f"PATH finds {found} first; this installation's courant is in {here}"


#: Doctor's five words for the fine routes `courant.install_route.route` tells apart (GATE-19).
DOCTOR_WORD = {"installer": "installer", "binary": "installer", "uvx": "uv", "uv-tool": "uv",
               "pipx": "pipx", "pip": "pip", "source": "source"}


def install_route(*, frozen: bool, prefix: str, base_prefix: str, direct_url: str | None,
                  env: Mapping[str, str], marker: str | None = None,
                  ) -> tuple[str, bool | None, str]:
    """Which of the routes the installer lists (`ROUTES`) put Courant here, read from this
    process: (route, mark, detail). The route is `installer`, `source`, `pipx`, `uv` or `pip`:
    `courant.install_route.route`'s answer, mapped to doctor's words (`DOCTOR_WORD`)."""
    word = DOCTOR_WORD[fine_route(frozen=frozen, marker=marker, prefix=prefix,
                                  base_prefix=base_prefix, direct_url=direct_url, env=env)]
    if word == "installer":
        return "installer", True, "the installer's single-file binary; courant update replaces it"
    if word == "source":
        url = editable_url(direct_url) or {}
        return "source", True, (f"a source checkout, installed editable into {prefix} "
                                f"(from {url.get('url', 'a local directory')})")
    if word == "pipx":
        return "pipx", True, f"pipx, in {prefix}; pipx upgrade {DISTRIBUTION} updates it"
    if word == "uv":
        return "uv", True, f"uv, in {prefix}"
    if os.path.realpath(prefix) != os.path.realpath(base_prefix):
        return "pip", True, f"pip, in the virtual environment {prefix}"
    return "pip", None, (f"pip, into {prefix}, a Python that is not a virtual environment; every "
                         f"route installs Courant into an environment of its own ({ROUTES})")


def _mcp_row() -> Row:
    """The MCP extra, by the test `courant mcp` refuses on."""
    from courant.mcp import server

    if server.extra_missing():
        return "MCP extra", None, server.NEEDS_EXTRA
    return "MCP extra", True, "installed: courant mcp and courant-mcp can serve the gate's tools"


def _pair_order(pair) -> tuple[str, int, str]:
    digits = re.sub(r"\D", "", pair.version)
    return pair.fork, int(digits) if digits else -1, pair.version


def versions_rows() -> list[Row]:
    """The supported-versions table as `courant.forks` read it at import (ADP-6): the measured
    set and where it came from, or why there is none (a refused table, `forks.REFUSED`, or one
    naming no pair measured: every accept is then withheld), then each tier's pairs. The set the
    gate's error rates were measured on is `forks.rated()`; an admitted candidate pair (ADP-13)
    is named apart, in its own `candidate` row."""
    from courant import forks

    if forks.REFUSED is not None:
        head: Row = ("supported versions", False,
                     (f"the shipped table was refused: {forks.REFUSED}; measured: "
                      f"{forks.measured_label()}; every accept is withheld (VER-5.10)"))
    elif not forks.rated():
        head = ("supported versions", False,
                f"measured: {forks.measured_label()}; every accept is withheld (VER-5.10)")
    else:
        source = (f"the generated table {forks.VERSIONS}" if os.path.isfile(forks.VERSIONS)
                  else "the shipped certification record (this build ships no generated table)")
        head = ("supported versions", True, f"measured: {forks.measured_label()}, from {source}")
    tier2 = [forks.label(*p) or "" for p in sorted(forks.READ, key=_pair_order)
             if forks.tier(*p) == 2]
    rows = [
        head,
        ("tier 1", True if forks.rated() else None,
         f"{forks.measured_label()}: {TIER_WORDS[1]}" if forks.rated() else "none"),
    ]
    if forks.CANDIDATE is not None:
        rows.append(("candidate", None, f"{forks.label(*forks.CANDIDATE)}: {CANDIDATE_WORDS}"))
    return [
        *rows,
        ("tier 2", None, f"{', '.join(tier2) or 'none'}: {TIER_WORDS[2]}"),
        ("tier 3", None, ("every other version read (another fork, an older release, a dev "
                          f"build): {TIER_WORDS[3]}")),
    ]


def _foamlib_row() -> Row:
    # TRD VER-23: whether the gate (`case.foam_linear`, on by default from 1.0.0, GATE-17) can
    # read with foamlib in linear time, or reads with foamlib as it ships, and why.
    from courant.case import foamlinear

    foamlinear.install()                                # as `courant.case.foamguard` does
    return ("foamlib reader", foamlinear.INSTALLED,
            "linear (case.foam_linear; as foamlib ships under --checks 0.8.0)"
            if foamlinear.INSTALLED else f"as foamlib ships: {foamlinear.WHY_NOT}")


def _model_row() -> Row:
    # The reasoning model, as the model door decides it. On a customer laptop this is normally
    # none, and that is correct: the deterministic diagnoser is the floor. It is shown because
    # "why is it not using the LLM" is otherwise an invisible question, and a key alone is not
    # the answer: the door also needs a zero-data-retention model measured on diagnosis (ARC-9,
    # ARC-12). The published README promises that doctor says whether a key is set.
    from courant.config import Settings
    from courant.diagnosis.llm import DIAGNOSIS_CALL
    from courant.llm import default_door

    local = Settings()
    door = default_door()
    chosen = door.eligible(**DIAGNOSIS_CALL)
    if chosen:
        return "reasoning model", True, f"{chosen[0].provider} · {chosen[0].id}"
    if local.providers:
        return ("reasoning model", None,
                (f"{' · '.join(local.providers)} key set; diagnosis stays deterministic: "
                 f"{door.why_not(**DIAGNOSIS_CALL)}"))
    return "reasoning model", None, "no model provider configured; diagnosis is deterministic"


# ---------------------------------------------------------------- a case
def read_case(case: str, mode: str, log: str | None, seconds: float):
    """The verdict on `case` under `mode`, read as `courant verify` reads it: its own `_read`,
    in the child `limit.run_limited` ends at `seconds` (GATE-10); or the `limit.TimedOut` that
    says it was not read. Raises what reading the case raises."""
    from courant.case.reads import is_dir
    from courant.cli.commands.verify import _read
    from courant.verify.verdict2 import load_verdict

    root = case if is_dir(case) else str(Path(case).parent)   # the timeout names files in it
    read = limit.run_limited(_read, (case, None, mode, None, None, 2, False, log), seconds,
                             root=root)
    if isinstance(read, limit.TimedOut):
        return read
    return load_verdict(read[0])


def case_rows(case: str, verdict, mode: str) -> list[Row]:
    """The fork and version the gate read in `case` (`verdict`, from `read_case` under `mode`),
    D3's tier (`forks.tier`, the one decider) and the zone the verdict states (its `zone`, else
    its coverage's: never recomputed). A run of an admitted candidate pair (ADP-13) is tier 1
    with the candidate's words, `CANDIDATE_WORDS`: no published error rate covers it."""
    from courant import forks
    from courant.verify import coverage
    from courant.verify.checks import DECIDE_APPLICABILITY, enabled

    fork, version = verdict.run.fork, verdict.run.solver_version
    tier = forks.tier(fork, version)
    rows: list[Row] = [
        ("case", True, case),
        ("fork and version", True if fork and version else None,
         forks.label(fork, version) or "not read"),
        ("tier", None, CANDIDATE_WORDS) if forks.CANDIDATE is not None
        and (fork, version) == forks.CANDIDATE else
        ("tier", TIER_MARK[tier],
         f"{tier}: {TIER_WORDS[tier]}" if tier is not None else TIER_WORDS[None]),
    ]
    cov = verdict.coverage
    zone = verdict.zone if verdict.zone is not None else (cov.zone if cov is not None else None)
    if cov is None:
        why = (f"not assessed under --checks {mode}: --checks next decides applicability"
               if not enabled(DECIDE_APPLICABILITY, mode)
               else f"not stated by the verdict under --checks {mode}")
        rows.append(("zone", None, why))
    else:
        _, _, words = coverage.lines(verdict)[1].partition(": ")    # "Zone 2: Courant read ..."
        rows.append(("zone", True if zone == coverage.ZONE_MEASURED else None,
                     f"{zone}: {words}" if zone is not None else words))
    return rows


def _show_models() -> None:
    """`courant doctor --models`: the models the model door may call, and what OpenRouter's
    live listing says of them today.

    The allowlist is in the repository (courant/llm/allowlist.py), not discovered: free is
    decided by the list and the exact `:free` suffix, never by a price that reads "0" (ARC-6).
    Free ids are renamed and retired on OpenRouter's schedule, so the live listing, read
    without a key, marks every listed id it no longer serves or that is past its expiration
    date (ARC-10). A dropped id is a reason to refresh the allowlist, not to pick another
    model here.
    """
    from datetime import UTC, datetime

    from courant.llm import LISTING_HOST, LLMError, public_listing
    from courant.llm.allowlist import ALLOWLIST, READ_ON
    from courant.llm.policy import refresh

    dropped: dict[str, str] = {}
    live = False
    console.print(f"[dim]contacting {LISTING_HOST}: OpenRouter's public model listing, "
                  "without a key[/dim]\n")
    try:
        listing = public_listing()["models"]
        live = True
    except LLMError as exc:
        console.print(f"[yellow]Could not read OpenRouter's live listing[/yellow] "
                      f"({exc.message}); showing the committed allowlist only.\n")
    if live:
        today = datetime.now(UTC).date()
        _, gone = refresh(ALLOWLIST.get("openrouter", []), listing, today)  # pyright: ignore[reportPossiblyUnboundVariable]  # bound when live
        dropped = {entry["id"]: reason for entry, reason in gone}

    table = Table(box=None, padding=(0, 2, 0, 0))
    for column in ("provider", "model", "capabilities", "zdr", "measured", "expires", "today"):
        # The id is what a refresh or a pin needs verbatim, so it never wraps or truncates.
        table.add_column(column, style="cyan" if column == "model" else None,
                         no_wrap=column == "model")
    for provider, entries in ALLOWLIST.items():
        for entry in entries:
            measured = ", ".join(f"{task}: {run}" for task, run in entry["measured"].items())
            status = (f"[red]{dropped[entry['id']]}[/red]" if entry["id"] in dropped
                      else ("listed" if live and provider == "openrouter" else "—"))
            table.add_row(provider, entry["id"], ", ".join(entry["capabilities"]),
                          {True: "yes", False: "no", None: "unknown"}[entry["zdr"]],
                          measured or "not yet (ARC-12)", entry["expires"] or "—", status)

    console.print(f"[bold]The model door's allowlist[/bold], read {READ_ON} "
                  f"(courant/llm/allowlist.py)\n")
    console.print(table)
    console.print("\nCustomer data goes only to zdr: yes (ARC-9). A model diagnoses only once "
                  "it is measured on diagnosis (ARC-12). Paid models need S's "
                  "COURANT_ALLOW_PAID_LLM=1 and a caller that pins them.")
    if dropped:
        console.print("[yellow]Refresh the allowlist:[/yellow] "
                      "python scripts/llm_allowlist.py refresh")
