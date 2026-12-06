"""Gather what the verifier reads, before anything is parsed (TRD VER-3).

Three sources: a case directory, a log file, or a log with a corpus sidecar
(`*.case.json`, the format of `certification/corpus/`). The ingest reads and
hashes files. It never writes, runs a process, or opens a socket (INV-5).

For a case directory the manifest is what the readers read (VER-14): each reader
notes its files at the line that reads them (`courant.case.reads`), and the
manifest hashes exactly those. Nothing here guesses which files matter.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import stat
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, cast

from courant.verify.schema import InputError, InputFile, RunInputs, manifest, merge

__all__ = ["InputError", "archive_kind", "from_case_dir", "from_log", "from_path", "lock_hash",
           "lock_of", "read_sidecar", "refuse_path", "sidecar_of", "with_spec", "wsl_form"]

#: What a lock is (VPA-ORDER-1): 64 hexadecimal digits, after strip and lower-case.
LOCK_HASH_REQUIRED = "the 64-hex SHA-256 the specification was locked at"


def lock_hash(value: str | None, flag: str = "--spec-sha256") -> str | None:
    """The hash a specification was locked at, normalised (stripped, lower-case), or None when
    none was given. Anything given that is not 64 hexadecimal digits, the empty string and
    whitespace included, is an InputError: an unset `$LOCK` must not drop the lock (VPA-ORDER-1,
    SEC070-18). The one validator of a lock, asked under `spec.lock_strict` (`lock_of`); the
    pattern is `courant.toml`'s own."""
    from courant.gate.config import _HEX64

    if value is None:
        return None
    locked = value.strip().lower()
    if not _HEX64.match(locked):
        shown = repr(value) if len(value) <= 80 else repr(value[:77] + "...")
        raise InputError(f"{flag} must be {LOCK_HASH_REQUIRED}, not {shown}")
    return locked


def lock_of(value: str | None, checks: str = "default") -> str | None:
    """The lock a `--spec-sha256` value asks for, under `checks`: the one reading of the option
    (`with_spec`, `courant verify`, `courant spec check`). With `spec.lock_strict` (`--checks
    next`), `lock_hash`. Without it, 0.7.0's: an empty value is no lock, and a blank or malformed
    one is kept, so a blank one is no lock (`policy.spec_void`) and a malformed one is VER-5.8."""
    from courant.verify.checks import SPEC_LOCK_STRICT, enabled

    if enabled(SPEC_LOCK_STRICT, checks):
        return lock_hash(value)
    return value.strip().lower() if value else None


def sidecar_of(log: str | Path) -> Path:
    """Where a log's corpus sidecar is, whether or not it is there: `<run>.case.json` beside it,
    `<run>` being the log's name without `.gz` and `.log`. The one pairing `--batch`, `courant
    gate` and `--check-pack` hold a log to."""
    log = Path(log)
    return log.with_name(log.name.removesuffix(".gz").removesuffix(".log") + ".case.json")


#: What an archive is, by its bytes (TRD VER-25): a zip's local-file, empty-archive or spanned
#: signature at offset 0, and a POSIX or GNU tar header's `ustar` at offset 257 (POSIX.1-1988).
_ZIP_MAGIC = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
_TAR_MAGIC, _TAR_AT = b"ustar", 257


def archive_kind(path: Path) -> str | None:
    """What archive `path` is by its first bytes ("a tar archive", "a gzipped tar archive", "a
    zip archive"), or None: a solver log, gzipped or not, or anything else (TRD VER-25). Its
    name is never asked. A gzip member is opened only as far as the first tar header. A file
    that cannot be opened is None here: the read that follows says why (`_as_input_error`)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(_TAR_AT + len(_TAR_MAGIC))
        if head[:4] in _ZIP_MAGIC:
            return "a zip archive"
        if head[_TAR_AT:] == _TAR_MAGIC:
            return "a tar archive"
        if head[:2] == b"\x1f\x8b":
            with gzip.open(path, "rb") as fh:
                inner = fh.read(_TAR_AT + len(_TAR_MAGIC))
            if inner[_TAR_AT:] == _TAR_MAGIC:
                return "a gzipped tar archive"
    except (OSError, EOFError, zlib.error):
        return None
    return None


def refuse_archive(path: Path, checks: str = "default") -> None:
    """VER-25 (`input.archive`): an archive given where a run is read is an `InputError` of one
    line, naming it by its file name only, what it is, and what to do. Never parsed as a log
    (0.8.0 read a `.tar.gz` of a case as a gzipped log and could accept it)."""
    from courant.verify.checks import INPUT_ARCHIVE, enabled

    if not enabled(INPUT_ARCHIVE, checks):
        return
    what = archive_kind(path)
    if what is not None:
        raise InputError(f"{path.name} is {what}, not a case directory or a solver log: unpack "
                         "it and give the case directory")


#: A Windows path (`C:\...` or `C:/...`): a drive letter, a colon and a separator.
_WINDOWS = re.compile(r"\A([A-Za-z]):[\\/](.*)\Z", re.DOTALL)


def wsl_form(given: str) -> str | None:
    """The `/mnt/<drive>/...` form WSL2 mounts a Windows path `given` at, or None when `given` is
    not of the form `C:\\...` (PKG-15, R-INST-3)."""
    m = _WINDOWS.match(given)
    if m is None:
        return None
    rest = m.group(2).replace("\\", "/").strip("/")
    return f"/mnt/{m.group(1).lower()}" + (f"/{rest}" if rest else "")


def refuse_path(path: str | Path, checks: str = "default") -> None:
    """VER-25 (`input.archive`), before a path given as a run is read: a Windows path that is not
    there gets one line naming its `/mnt/c/...` form, and an archive is refused
    (`refuse_archive`). The one check `courant verify`, `preflight`, `precheck` and the MCP tools
    ask (`from_path`); a log a case directory holds is sniffed where it is read (`_read_text`)."""
    from courant.verify.checks import INPUT_ARCHIVE, enabled

    if not enabled(INPUT_ARCHIVE, checks):
        return
    given = os.fspath(path)
    wsl = wsl_form(given) if os.name != "nt" else None
    if wsl is not None and not os.path.lexists(given):
        raise InputError(f"{given} is a Windows path; under WSL2 the same place is {wsl}: give "
                         "that path")
    if os.path.isfile(given):
        refuse_archive(Path(given), checks)


def _read_text(path: Path, checks: str = "default") -> str:
    refuse_archive(path, checks)                    # VER-25: before anything decompresses it
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    return path.read_text(encoding="utf-8", errors="replace")


@contextmanager
def _as_input_error(path: Path) -> Iterator[None]:
    """A run log or sidecar that is there and cannot be read (it cannot be opened, it vanished
    or was swapped for a FIFO since it was found, a directory on the way cannot be searched, or a
    `.gz` is corrupt or truncated) is an `InputError` that names it by its file name (VER-14,
    T-MANIFEST-3): an input, not an internal error, so a batch reports it beside the other runs.
    The reason never names the absolute path (`reason`). An MCP-3 refusal (`OutsideRoot`) is
    never reworded: it passes through as it is. Put this outside `reading(path)`, so a file
    that could not be opened is not noted as read."""
    from courant.case.reads import OutsideRoot, reason

    try:
        yield
    except OutsideRoot:
        raise
    except zlib.error as exc:                   # `type(exc).__name__` is just "error"
        raise InputError(f"{path.name} could not be read: corrupt compressed data: {exc}") from exc
    except (OSError, EOFError) as exc:
        raise InputError(f"{path.name} could not be read: {reason(exc)}") from exc


def _is_file(path: Path) -> bool:
    """`Path.is_file`, with a path that cannot be told (a directory on the way cannot be
    searched) an `InputError` naming it, never a `PermissionError` (`reads.kind`)."""
    from courant.case.reads import kind, reason, unknown

    found = kind(path, stat.S_ISREG)
    if found is None:
        raise InputError(f"{path.name} could not be read: {reason(unknown(path))}")
    return found


def _double_int(text: str) -> int:
    """A JSON integer that a double can hold, else OverflowError (`read_sidecar`)."""
    v = int(text)
    float(v)
    return v


def read_sidecar(case_json: str | Path) -> dict:
    """A corpus sidecar (`*.case.json`), for `courant verify` and `courant preflight` alike. Only a
    regular file is opened: a FIFO would block the read forever."""
    case_json = Path(case_json)
    if not _is_file(case_json):
        raise InputError(f"no such case sidecar: {case_json}")
    with _as_input_error(case_json):
        data = case_json.read_bytes()
    try:
        # JSON is UTF-8 (RFC 8259), whatever the locale. An integer past a double's range is
        # refused here: the checks compare numbers as floats, and `float()` of it raises.
        meta = json.loads(data, parse_int=_double_int)
    except OverflowError as exc:
        raise InputError(f"{case_json.name} holds an integer too large to read as a number"
                         ) from exc
    except (ValueError, RecursionError) as exc:     # not JSON, not UTF-8, or nested too deep
        raise InputError(f"{case_json.name} is not valid JSON: {exc}") from exc
    if not isinstance(meta, dict):
        raise InputError(f"{case_json.name} is not a JSON object")
    return meta


def from_log(log_path: str | Path, case_json: str | Path | None = None, *,
             checks: str = "default") -> RunInputs:
    """A solver log's inputs. `checks` decides only whether an archive is refused (VER-25,
    `input.archive`); `from_path` sets the inputs' mode."""
    log_path = Path(log_path)
    if not _is_file(log_path):
        raise InputError(f"no such log file: {log_path}")
    with _as_input_error(log_path):
        text = _read_text(log_path, checks)
    inputs = [InputFile.of(log_path, log_path.name)]
    meta: dict = {}
    if case_json is not None:
        case_json = Path(case_json)
        meta = read_sidecar(case_json)
        inputs.append(InputFile.of(case_json, case_json.name))
    stem = log_path.name.removesuffix(".gz").removesuffix(".log")
    from pydantic import ValidationError

    try:
        return _log_inputs(meta, stem, text, log_path, inputs, case_json)
    except ValidationError as exc:          # INV6-F2: a sidecar field of the wrong JSON type
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        raise InputError(f"{case_json.name if case_json else log_path.name}: {where}: "
                         f"{first.get('msg')}") from exc


def _log_inputs(meta, stem, text, log_path, inputs, case_json) -> RunInputs:
    return RunInputs(
        run_id=meta.get("scenario_id") or stem,
        log_text=text, log_name=log_path.name,
        config_view=meta.get("config"), mesh_view=meta.get("mesh"),
        inputs=tuple(sorted(inputs, key=lambda f: f.path)),
        source="corpus" if case_json else "log",
        solver_hint=meta.get("solver"),
    )


def _no_solver_log(case_dir: Path, checks: str) -> InputError:
    """VER-24: the "no solver log" refusal, with what was looked for and the option that names
    the log. Its first words are 0.8.0's."""
    from courant.cli.tail import utility_logs
    from courant.verify.checks import LOG_BY_CONTENT, enabled

    utilities = utility_logs(case_dir, checks=checks, finished=True)
    only = (f"; only utility logs ({', '.join(utilities)}), which are not the run's output"
            if utilities else "")
    looked = "log.* and *.log in the case directory, and log.*.gz"
    if enabled(LOG_BY_CONTENT, checks):
        looked += (", and every file of the case directory and of its logs/ (gzipped or not) "
                   "whose first 4 MiB hold an OpenFOAM banner")
    return InputError(f"no solver log (log.<solver>) found in {case_dir}{only}. Looked for "
                      f"{looked}. Name the solver's log with --log FILE")


def _section(text: str, name: str, checks: str) -> tuple[str, tuple[str, ...]]:
    """VER-24 (`log.by_content`): a case directory's log as the parser is to read it, and what the
    verdict says of it. A log written by several applications is cut to the solver's section
    (`tail.solver_section`); any other log, and every log by default, is read whole. A log given
    as the path is read whole: closing a log's sections is P-LOG-SECTIONS'
    (`log.central_courant`). Under `verdict.tier` (ADP-1 as amended, T-VER-TIER) a cut log whose
    banners name more than one pair says so where the cut is made, naming the banner that
    decided, the solver section's (`forks.sections_line`, read before the cut)."""
    from courant.cli.tail import solver_section
    from courant.verify import sentences
    from courant.verify.checks import LOG_BY_CONTENT, VERDICT_TIER, enabled

    cut = solver_section(text) if enabled(LOG_BY_CONTENT, checks) else None
    if cut is None:
        return text, ()
    start, end, programs = cut
    from courant.case.solvers import exec_lines

    solver = next(e.program for e in exec_lines(text[start:end]))
    said = (sentences.log_section(name, programs, solver, text.count("\n", 0, start) + 1),)
    if enabled(VERDICT_TIER, checks):
        from courant import forks

        said += tuple(line for line in (forks.sections_line(text),) if line)
    return text[start:end], said


def _log_name(log: Path, case_dir: Path) -> str:
    """The log as the manifest and the verdict name it: case-relative (`slurm-4711.out`,
    `logs/solve.txt`), or, for a log given outside the case (`--log`), relative to it
    (`../out/slurm-4711.out`), so the name is the same wherever the two live."""
    import os

    return Path(os.path.relpath(os.path.abspath(log), os.path.abspath(case_dir))).as_posix()


def from_case_dir(case_dir: str | Path, *, checks: str = "default",
                  log: str | Path | None = None) -> RunInputs:
    """A case directory's inputs. `checks` is `--checks` (GATE-13), decided here because it
    decides what is read: with "next", a case with no checkMesh log has its aspect ratio
    computed from `constant/polyMesh` (VER-7a), and `constant/g` and, for a case with gravity,
    the wall faces are read for the regime check (VER-17). Under the default neither is read,
    so the manifest is v0.5.0's.

    `log` (`--log FILE`, `courant.toml`'s `log`; TRD VER-24) names the solver's log instead of
    finding it. It may lie outside the case directory; the manifest then lists it by its path
    relative to the case (`_log_name`)."""
    from courant.case.foamguard import guarded
    from courant.case.mesh import read_mesh_quality
    from courant.case.reads import reading, recording, unreadable_dir
    from courant.case.solvers import solver_exec
    from courant.cli.tail import choose_log, find_log
    from courant.forks import by_pair
    from courant.verify.checks import (
        BANNER_DEPTH,
        CASE_MERGE_WITH_VALUE,
        FOAM_GUARD,
        FOAM_LINEAR,
        LOG_BY_CONTENT,
        SOLVERS_BY_PAIR,
        enabled,
    )

    enabled("", checks)                                 # refuse an unknown mode first

    case_dir = Path(case_dir)
    if not case_dir.is_dir():
        raise InputError(f"no such case directory: {case_dir}")
    # A directory that cannot be listed or searched says so, not that it holds no solver log
    # (GATE-14, T-PRECHECK-2 C1, C2), and `find_log` never meets it.
    why = unreadable_dir(case_dir)
    if why is not None:
        raise InputError(f"{case_dir.name} {why}")
    if log is not None and not _is_file(Path(log)):
        raise InputError(f"no such log file: {log}")
    notes: tuple[str, ...] = ()
    with recording(case_dir) as reads, guarded(enabled(FOAM_GUARD, checks),
                                               linear=enabled(FOAM_LINEAR, checks)), \
            by_pair(enabled(SOLVERS_BY_PAIR, checks)):  # APL-8: the case reader's lookups
        if log is None and not enabled(LOG_BY_CONTENT, checks):
            # notes every log it ranked; a `log.*.gz` only when no plain log is the solve's
            # (T-GZ-CASE)
            log = find_log(case_dir, checks=checks, finished=True)
            if log is None:
                raise _no_solver_log(case_dir, checks)
        elif log is None:                               # VER-24: found by content
            choice = choose_log(case_dir, checks=checks, finished=True)
            if choice.log is None:
                raise _no_solver_log(case_dir, checks)
            log = choice.log
            if choice.passed_over:
                from courant.verify import sentences

                notes = (sentences.logs_passed_over(
                    [_log_name(p, case_dir) for p in choice.passed_over]),)
        log = Path(log)
        with _as_input_error(log), reading(log):        # hashed once, with the rest
            text = _read_text(log, checks)
        log_name = _log_name(log, case_dir)
        text, said = _section(text, log_name, checks)
        notes += said

        from courant import forks

        # APL-8: the case reader's and the mesh reader's solver lookups take the (fork, version)
        # pair the log's banner gives: `forks.read` of the log alone, as the parser's
        # (`pipeline.parser_for`), because it reads no file, so the manifest is what it was. With
        # a banner it is the verdict's own pair; the verdict reads the run whole (`pipeline`).
        banner = forks.read(text, deep=enabled(BANNER_DEPTH, checks))
        pair = forks.pair_of(banner)
        ran = solver_exec(text)
        if banner.fork is None and banner.version is None and enabled(SOLVERS_BY_PAIR, checks):
            # Under `solvers.by_pair` a pair decides what the tables answer, so with no banner the
            # case is read by the verdict's own pair, from the headers of the files the run wrote
            # (`pipeline.run_pair`: the same files the verdict reads, so the manifest is the
            # same), never as a pair with no table while the verdict judges a measured run (the
            # review of T-VER-TABLES, finding 1). Its parse asks the solver as the verdict does:
            # the log's, else `controlDict`'s `application` (the configuration's `solver`, which
            # no pair decides). Under the default the pair decides nothing.
            from courant.case._foam_reader import application
            from courant.verify.pipeline import run_pair

            pair = run_pair(RunInputs(
                run_id=case_dir.name, log_text=text, log_name=log_name, source="case_dir",
                solver_hint=None if ran is not None else application(case_dir),
                case_dir=str(case_dir.resolve()),
                checks=cast(Literal["default", "next", "0.8.0"], checks)))
        config_view = None
        try:
            from courant.case.config import CaseConfig

            config_view = CaseConfig.from_foam(
                str(case_dir), buoyancy=enabled("physics.laminar_regime", checks),
                directives=enabled("case.directives", checks),
                steady_ddt=enabled("cfl.steady", checks),           # VER-13a, behind next
                zero_unlisted=enabled("case.zero_unlisted", checks),
                regions=enabled("case.regions", checks),            # VER-3d, behind next
                regions_whole=enabled("case.regions.whole", checks),  # VER-3e, behind next
                merge_values=enabled(CASE_MERGE_WITH_VALUE, checks),  # DO-2, behind next
                compressed=enabled("case.zero_compressed", checks),  # VER-3f, behind next
                patches=enabled("case.boundary_patches", checks),   # VER-3g, behind next
                solver=ran.program if ran is not None else None,
                pair=pair,
            ).model_dump(mode="json")
        except Exception:                               # noqa: BLE001
            config_view = None                          # recorded as not assessed
        # Notes the checkMesh log it parsed, or the polyMesh files it computed the aspect from.
        mesh = read_mesh_quality(str(case_dir), log_text=text,
                                 polymesh=enabled("mesh.aspect_ratio.polymesh", checks),
                                 regions=(config_view or {}).get("regions") or None,
                                 by_solver=enabled("case.regions.whole", checks),  # VER-3e
                                 pair=pair)

    return RunInputs(
        run_id=case_dir.name, log_text=text, log_name=log_name,
        config_view=config_view,
        mesh_view=mesh.model_dump(mode="json") if mesh is not None else None,
        inputs=merge(manifest(case_dir, reads.paths()), _outside(log, log_name)),
        source="case_dir", case_dir=str(case_dir.resolve()),
        checks=cast(Literal["default", "next", "0.8.0"], checks),  # enabled() refused any other mode
        log_notes=notes,
    )


def _outside(log: Path, name: str) -> tuple[InputFile, ...]:
    """VER-24: a log given outside the case directory (`--log`), which the case's recording does
    not list, as its manifest entry (named relative to the case); () for a log inside it."""
    return (InputFile.of(log, name),) if name.startswith("../") else ()


def from_path(path: str | Path, case_json: str | Path | None = None, *,
              checks: str = "default", log: str | Path | None = None) -> RunInputs:
    """The inputs at `path`, to be verified under `checks` (GATE-13; `RunInputs.checks`). `log`
    (`--log`, VER-24) names a case directory's solver log; a `path` that is itself a log is
    refused with it."""
    from courant.case.reads import kind, reason, unknown

    refuse_path(path, checks)                       # VER-25: a Windows path, an archive
    path = Path(path)
    if (is_dir := kind(path)) is None:              # a directory on the way cannot be searched
        raise InputError(f"{path.name} could not be read: {reason(unknown(path))}")
    if is_dir:
        return from_case_dir(path, checks=checks, log=log)
    if log is not None:
        raise InputError(f"--log names a case directory's solver log; {path.name} is not a "
                         "case directory (give the case, or the log alone)")
    inputs = from_log(path, case_json, checks=checks)
    return inputs if checks == "default" else inputs.model_copy(update={"checks": checks})


def with_spec(inputs: RunInputs, spec_path: str | Path,
              locked_sha256: str | None = None) -> RunInputs:
    """The same inputs, plus the task specification the run was asked to satisfy.

    `locked_sha256` is the hash the specification was locked at before the run; a file that
    no longer matches it makes the verdict NOT_ASSESSABLE (PRD 2.0 P2-SPEC-3).
    """
    from courant.spec import SpecError, load_spec

    try:
        spec, sha = load_spec(spec_path)
    except SpecError as exc:
        raise InputError(str(exc)) from exc
    locked = lock_of(locked_sha256, inputs.checks)
    return inputs.model_copy(update={
        "spec": spec.model_dump(mode="json", by_alias=True),
        "spec_sha256": sha, "spec_locked_sha256": locked})
