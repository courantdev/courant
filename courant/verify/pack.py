"""The evidence pack, v0: reproducible to the byte (TRD REP-4, REP-5, RRD RM-12).

    pack/
      verdict.json      the canonical verdict
      report.md         the evidence report
      inputs.manifest   sha256, bytes and path of every input, then how it was produced

Given the same inputs, a pack re-verifies to identical bytes. `check_pack`
proves it, or names the first thing that changed. That is what lets a
reviewer re-derive a verdict next year without trusting us.

Nor trusting the pack: its manifest is a claim by whoever handed it over
(REP-5). The reviewer names the run (`--root`), and the root decides how it is
judged wherever it can: a case directory is judged as one, so a pack of its
log alone is refused when `courant verify` reads anything else there; a log
goes with the sidecar the root holds for it (`sidecar_of`), or with none;
every listed file resolves under the root; and the listed lines must be the
re-derived verdict's inputs, line for line, so a pack that lists none is
refused. The reviewer may give the hash the specification was locked at
(`--spec-sha256`), and the pack is held to it.

What the pack still decides, and the OK line says: in a directory of runs (the
corpus), which log it judged, by a file name in printable ASCII directly under
the root; and, with no hash from the reviewer, whether it was judged against a
specification and at which locked hash.

A pack another courant version made is refused by version before any input is read (OPS-8,
OPS-10): this build cannot re-derive another version's bytes, so `check_pack` raises
`OtherVersion`, naming the version to re-derive it with (and its install line only when that
version is a published release), and never reports it as a difference.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import cast

from courant.verify import about
from courant.verify.render import render_markdown
from courant.verify.schema import ToolInfo, canonical_json
from courant.verify.verdict2 import SCHEMA_V1, AnyVerdict, in_schema

VERDICT, REPORT, MANIFEST = "verdict.json", "report.md", "inputs.manifest"


SPEC = "spec.json"

#: Every file a pack can hold, in the order `write_pack` writes them (the manifest last; its
#: signature, `packsig.SIG`, is written after it). The one list of the pack's names: `names_of`,
#: `packsig.own_names`, `packsig.foreign` and `write_pack` read it (review finding p-3).
PACK_NAMES = (VERDICT, REPORT, SPEC, MANIFEST)


def names_of(meta: dict) -> set[str]:
    """The files a pack whose manifest has this meta holds: every name in `PACK_NAMES` but
    spec.json, and spec.json when the meta names it (`pack_files` sets `meta["spec"]` exactly
    when it writes one)."""
    return {n for n in PACK_NAMES if n != SPEC or meta.get("spec") == SPEC}


def written_names(pack_dir: str | Path) -> set[str]:
    """The files an earlier pack in `pack_dir` wrote, as its manifest there claims them
    (`names_of`); the empty set where there is no manifest, or one that is a link or cannot be
    read as a pack's. Only these may be removed or counted as a pack's own (review finding
    p-1: a file is never removed on the strength of its name alone)."""
    path = Path(pack_dir) / MANIFEST
    if path.is_symlink() or not path.is_file():
        return set()
    try:
        _entries, meta = read_manifest(Path(pack_dir))
    except (ManifestError, OSError):
        return set()
    return names_of(meta)


def checks_of(verdict_doc: object) -> str:
    """The checks mode a verdict document says it was judged under (`tool.checks`, GATE-13):
    "next" when it says so, else "default". The one reading, for a pack's re-check and a
    record's (GATE-21: a pack and a record re-derive in their mode). The mark is in the bytes
    compared, so a claim that is not true of the run still fails the comparison."""
    tool = verdict_doc.get("tool") if isinstance(verdict_doc, dict) else None
    return "next" if isinstance(tool, dict) and tool.get("checks") == "next" else "default"


def log_read_limit_of(verdict_doc: object) -> int | None:
    """The log read limit a verdict document says it was read with (`tool.log_read_limit`,
    GATE-10 as amended 19 Dec 2026), or None for the default's: the one reading, for a pack's
    re-check and a record's, which re-derive with it as they do in their checks mode
    (`checks_of`). Anything but a whole number is handed on as it is, so the re-derivation refuses
    it (`ingest.log_read_limit`) and the check fails."""
    tool = verdict_doc.get("tool") if isinstance(verdict_doc, dict) else None
    return tool.get("log_read_limit") if isinstance(tool, dict) else None


def limit_refused(read_limit: object) -> str | None:
    """Why a pack's or a record's verdict cannot be re-derived with the log read limit it states
    (`log_read_limit_of`), or None: a stated limit `ingest.log_read_limit` refuses (below the
    default, not a size: a tampered verdict) fails the check in words, a MISMATCH, not an
    internal error (T-LOG-LIMIT's review)."""
    from courant.verify.ingest import InputError, log_read_limit

    try:
        log_read_limit(cast("str | int | None", read_limit))
    except InputError as exc:
        return f"its verdict states a log read limit Courant does not read with: {exc}"
    return None


#: The modes `checks_of` can read back from a verdict: a pack or a record is written only in one.
REDERIVED = ("default", "next")


def rederives(checks: str) -> bool:
    """Whether a pack or a record judged under `checks` re-derives in it (GATE-21): its verdict
    names the mode (`checks_of`). A `--checks 0.8.0` verdict carries no mark, as 0.8.0's default
    had none, so it would re-derive under the default and not match: `verify` and `gate` refuse
    to write either under it (review of GATE-17's promotion, finding 3)."""
    return checks in REDERIVED


def log_in_case(case: str | Path, log: str | Path) -> str:
    """The solver log named with `--log` (TRD VER-24) as a pack or a record carries it: its path
    relative to the case directory, so it re-derives under the case alone (GATE-21). A log
    outside the case cannot travel with them, and is refused (ValueError) before anything is
    read, by this one sentence on every surface. Outside is `carried_log`'s rule, the one a pack's
    and a record's re-check apply: a log in the case that is a link out of it is outside."""
    import os

    case_abs, log_abs = Path(os.path.abspath(case)), Path(os.path.abspath(log))
    if (not log_abs.is_relative_to(case_abs) or log_abs == case_abs
            or not carried_log(case_abs, log_abs.relative_to(case_abs).as_posix())):
        raise ValueError(f"the log {Path(log).name} lies outside the case directory "
                         f"{Path(case).name}, and a pack or a record is re-checked under the case "
                         "alone: put the log in the case, or give --log without --pack and "
                         "--record")
    return log_abs.relative_to(case_abs).as_posix()


def pack_files(verdict: AnyVerdict, target_name: str, case_json_name: str | None = None, *,
               spec_path: str | Path | None = None,
               spec_locked_sha256: str | None = None,
               spec_bytes: bytes | None = None, log: str | None = None) -> dict[str, bytes]:
    """The pack's files and their bytes, by name: the one implementation of what a pack holds,
    for `write_pack`, for `courant precheck` (GATE-14) and for the Verification Report's check of a
    pack (GATE-15). A specification is given by its path, or by its bytes (`spec_bytes`, the
    bytes already read and checked, so they are the bytes compared). `log` is the case's solver
    log named with `--log`, relative to the case (`log_in_case`): the meta then names it, and
    only then, so a pack without one keeps its bytes."""
    files = {VERDICT: verdict.to_json().encode(), REPORT: render_markdown(verdict).encode()}
    lines = [f"{sha}  {size}  {path}" for sha, size, path in _entries(verdict)]
    meta = {"tool": verdict.tool.name, "version": verdict.tool.version, "schema": verdict.schema_,
            "source": verdict.run.source, "target": target_name, "case_json": case_json_name,
            "error_rates": about.error_rates()}                 # GATE-12
    if log is not None:
        meta["log"] = log
    if verdict.tool.log_read_limit is not None:         # GATE-10: only then, so others keep bytes
        meta["log_read_limit"] = verdict.tool.log_read_limit
    if spec_bytes is None and spec_path is not None:
        spec_bytes = Path(spec_path).read_bytes()
    if spec_bytes is not None:
        files[SPEC] = spec_bytes
        meta["spec"] = SPEC
        if spec_locked_sha256:
            meta["spec_locked_sha256"] = spec_locked_sha256
    files[MANIFEST] = ("\n".join(lines) + "\n# meta " + canonical_json(meta)).encode()
    return files


def write_pack(verdict: AnyVerdict, out_dir: str | Path, target_name: str,
               case_json_name: str | None = None, *, spec_path: str | Path | None = None,
               spec_locked_sha256: str | None = None, log: str | None = None,
               sign_key=None) -> Path:
    """Write the pack. A task specification travels inside it, so the pack re-derives on its
    own; its hash is already bound into the verdict's conformance block. So does a named log's
    place in the case (`log`, `log_in_case`). With `sign_key` (a key `packsig.load_key` read),
    `pack.sig` is written last, over the files written in this run (TRD REC-4); a directory that
    holds anything a pack does not write is refused first (`packsig.refuse_foreign`,
    SignatureError), before a byte is written; a `spec.json` no earlier pack there wrote is such
    a thing. A `spec.json` an earlier pack wrote (its manifest names it, `written_names`) that
    this run does not write is removed, and so is a `pack.sig` this run does not write, so
    neither describes a pack it does not belong to; a `spec.json` no pack wrote is the user's
    and is left. Without a key, no other byte changes."""
    files = pack_files(verdict, target_name, case_json_name, spec_path=spec_path,
                       spec_locked_sha256=spec_locked_sha256, log=log)
    out = Path(out_dir)
    if out.is_symlink():                                 # SEC070-5: the pack stays where named
        raise OSError(f"the pack directory {out} is a symbolic link; name the directory itself")
    from courant.verify.packsig import SIG, refuse_foreign, sign_pack

    if sign_key is not None:
        refuse_foreign(out)
    earlier = written_names(out)                 # read before this run's manifest replaces it
    out.mkdir(parents=True, exist_ok=True)
    for name in PACK_NAMES:
        if name in files:
            _write(out / name, files[name])
    for stale in sorted(earlier - set(files)) + [SIG]:   # an earlier pack's, never this pack's
        if stale not in files and ((out / stale).is_symlink() or (out / stale).is_file()):
            (out / stale).unlink()
    if sign_key is not None:
        sign_pack(out, sign_key, names=list(files))
    return out


def _write(path: Path, data: bytes) -> None:
    """Write `path` without following a link there: a run's producer can plant one in the pack
    directory (`report.md` -> a start-up file), and the pack would write through it (security
    review 0.7.0, SEC070-5). A link is refused (OSError), never followed."""
    import os

    if path.is_symlink():
        raise OSError(f"{path} is a symbolic link; a pack writes its own files, not through one")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0),
                 0o644)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def _entries(verdict: AnyVerdict) -> list[tuple[str, int, str]]:
    """The manifest's lines for `verdict`: its inputs, in its order (one implementation, for
    the writer and the check)."""
    return [(f.sha256, f.bytes, f.path) for f in verdict.run.inputs]


class OtherVersion(Exception):
    """The pack was made by another courant version (`made_by`), so this build cannot re-derive
    its bytes: refused by version, not called changed (OPS-8, OPS-10)."""

    def __init__(self, made_by: str, message: str):
        super().__init__(message)
        self.made_by = made_by


def _other_version(made_by: str) -> OtherVersion:
    from courant import DISTRIBUTION, __version__
    from courant.release import ReleaseError, is_release

    try:
        release = is_release(made_by)
    except ReleaseError:
        release = False
    how = (f"(pip install {DISTRIBUTION}=={made_by})" if release
           else "(a development version, not published)")
    return OtherVersion(made_by, f"the pack was made by courant {made_by} and this is "
                                 f"{__version__}, which cannot re-derive another version's bytes: "
                                 f"re-derive it with courant {made_by} {how}")


class ManifestError(ValueError):
    """A manifest line that does not parse: the pack is not one this tool wrote (SEC070-8)."""


def read_manifest(pack: Path) -> tuple[list[tuple[str, int, str]], dict]:
    try:
        text = (pack / MANIFEST).read_text()
    except UnicodeDecodeError as exc:                   # this tool writes a manifest as text
        raise ManifestError(f"{MANIFEST} is not text") from exc
    return parse_manifest(text)


def parse_manifest(text: str) -> tuple[list[tuple[str, int, str]], dict]:
    """(entries, meta) of a manifest's text: the one parser, for a pack on disk and for a pack
    inside a pre-check archive (GATE-14). Raises `ManifestError` on a line that does not parse."""
    entries, meta = [], {}
    for i, line in enumerate(text.splitlines(), 1):
        try:
            if line.startswith("# meta "):
                meta = json.loads(line[len("# meta "):])
                if not isinstance(meta, dict):
                    raise ValueError("meta is not an object")
            elif line.strip():
                sha, size, path = line.split("  ", 2)
                entries.append((sha, int(size), path))
        except (ValueError, RecursionError) as exc:
            raise ManifestError(f"{MANIFEST} line {i} does not parse") from exc
    return entries, meta


def _file_name(name: object) -> bool:
    """A bare file name a reviewer reads as it is on disk: printable ASCII with no space at either
    end (no zero-width or control character), no directory part, not `.` or `..`, not absolute,
    on any platform."""
    return (isinstance(name, str) and name not in ("", ".", "..") and name.isascii()
            and name.isprintable() and name == name.strip()
            and not any(sep in name for sep in ("/", "\\")))


def _sidecar_problem(root: Path, log: str, named: str | None) -> str | None:
    """Why a log pack's sidecar is not the one the root holds for its log, or None. The root's is
    `sidecar_of(log)` when it is there, else none: a pack neither leaves it out nor names another."""
    from courant.verify.ingest import sidecar_of

    side = sidecar_of(root / log)
    held = side.name if side.is_file() else None
    if named == held:
        return None
    if named is None:
        return (f"the pack judged {log} without its sidecar: the root holds {held}, the sidecar "
                f"of {log}, and a log is checked with the sidecar the root holds for it")
    if held is None:
        return (f"the pack names its sidecar as {named!r}, and the root holds no {side.name}, the "
                f"only sidecar {log} is checked with")
    return f"the pack names its sidecar as {named!r}; the root's sidecar for {log} is {held}"


def _case_reads(root: Path) -> list[str] | None:
    """The files `courant verify` reads when it judges `root` as a case directory, or None when
    it cannot judge it as one (no solver log in it: a directory of runs, like the corpus). A
    case directory whose solver log cannot be read is a case directory all the same: its
    `InputError` propagates (T-MANIFEST-3), never None. A directory that is not a run by the one
    rule (`batch.run_at`) is a directory of runs, never a case: under `log.by_content` (on by
    default from 1.0.0, GATE-17) `from_case_dir` would pick one of the corpus's loose logs by
    its banner and judge the directory as that case."""
    from courant.cli.tail import find_log
    from courant.verify.batch import run_at
    from courant.verify.ingest import InputError, from_case_dir

    if run_at(root) is None:
        return None
    try:
        return [f.path for f in from_case_dir(root).inputs]
    except InputError:
        if find_log(root, finished=True) is None:
            return None
        raise


def carried_log(root: Path, log: object) -> bool:
    """Whether `log`, as a pack or a record carries it (`log_in_case`), names a file in the case
    `root` with every link followed (`_under`). The one rule for writing a named log into a pack
    or a record and for re-checking either (GATE-21)."""
    return isinstance(log, str) and _under(root, log) and (root / log).is_file()


def _under(root: Path, rel: str) -> bool:
    """`rel` names a file under `root` with every link followed: relative, no `..`, and not
    leaving the root through a link (the same resolution as MCP-3's confinement)."""
    from courant.case.reads import Confinement, OutsideRoot

    if "\0" in rel or Path(rel).is_absolute() or ".." in Path(rel).parts:
        return False
    try:
        Confinement([root]).check(root / rel)
    except (OutsideRoot, OSError):
        return False
    return True


def _difference(listed: list[tuple[str, int, str]], read: list[tuple[str, int, str]]) -> str:
    """How the manifest's lines differ from the inputs the re-derived verdict read."""
    by_listed, by_read = {e[2]: e for e in listed}, {e[2]: e for e in read}
    for path in sorted(by_listed.keys() | by_read.keys()):
        if path not in by_listed:
            return f"{path} was read and is not listed"
        if path not in by_read:
            return f"{path} is listed and was not read"
        if by_listed[path] != by_read[path]:
            return f"{path} is listed with other bytes than were read"
    return "its lines are not the verdict's inputs line for line"


def _mode_of(pack: Path) -> tuple[str, object]:
    """The checks a pack's verdict says it ran (`checks_of`), and the log read limit it was read
    with (`log_read_limit_of`). A `--checks next` verdict states its coverage (TRD APL-5), so it
    is re-derived in its own mode, and with its own limit. An unreadable verdict is "default",
    with the default's limit."""
    try:
        doc = json.loads((pack / VERDICT).read_text())
    except (OSError, ValueError):
        return "default", None
    return checks_of(doc), log_read_limit_of(doc)


def check_pack(pack_dir: str | Path, root: str | Path, *,
               spec_sha256: str | None = None) -> tuple[bool, str]:
    """Re-verify a pack from its inputs under `root`. (identical, message).

    `root` is the run the reviewer names, and `spec_sha256`, when given, the hash the reviewer
    locked the specification at; the pack is held to both (REP-5), and the OK line says how the
    run was judged. The verdict is re-derived in the schema the pack was written in (its
    manifest's `schema`), so a `courant.verdict/1` pack still checks byte for byte (ARC-16)."""
    from courant.spec import spec_sha256 as sha_of
    from courant.verify import InputError, verify_path

    pack, root = Path(pack_dir), Path(root)
    if not root.is_dir():
        return False, f"the root is not a directory: {root}"
    try:
        entries, meta = read_manifest(pack)
    except ManifestError as exc:
        return False, f"the manifest cannot be read: {exc}"
    except OSError as exc:
        return False, f"the manifest cannot be read: {type(exc).__name__}"
    # OPS-8, OPS-10: a verdict carries the version that made it, so another version cannot
    # re-derive its bytes. Decided before any input is read, and refused by version (never a
    # difference); the one comparison of a pack's version with this build's.
    from courant import __version__

    made_by = meta.get("version")
    if made_by and made_by != __version__:
        raise _other_version(str(made_by))
    case_dir = meta.get("source") == "case_dir"
    target, sidecar = meta.get("target"), meta.get("case_json") or None
    named = []                                          # the files a log pack verifies
    if not case_dir:                                    # a case pack verifies the root itself
        for name, what in ((target, "its log"), (sidecar, "its sidecar")):
            if name is None and what == "its sidecar":
                continue
            if not _file_name(name):
                return False, (f"the pack names {what} as {name!r}: a pack names it by a file "
                               "name in printable ASCII, directly under the root, and only that "
                               "file is verified")
            named.append(name)
        problem = _sidecar_problem(root, cast(str, target), sidecar)   # _file_name passed: a str
        if problem:
            return False, problem
    log = meta.get("log")
    if log is not None and (not case_dir or not carried_log(root, log)):
        return False, (f"the pack names its log as {log!r}: a pack names a case's log by its path "
                       "in the case, a file under the root")
    if meta.get("spec") and not _file_name(meta["spec"]):
        return False, (f"the pack names its specification as {meta['spec']!r}: a pack names it "
                       "by a file name in printable ASCII, inside the pack")
    if not entries:
        return False, ("the manifest lists no inputs: nothing ties the pack's verdict to a run "
                       "under the root")
    for rel in [*named, *(rel for _sha, _size, rel in entries)]:
        if not _under(root, rel):
            return False, (f"input outside the root: {rel} does not resolve to a file under the "
                           "root; a pack is checked only on files under it")
    if not case_dir and not (root / cast(str, target)).is_file():  # the files hashed are read
        missing = not (root / cast(str, target)).exists()
        return False, (f"the pack names its log as {target!r}, which is "
                       f"{'missing' if missing else 'not a file'} under the root")
    for sha, size, rel in entries:
        p = root / rel
        if not p.is_file():
            return False, f"input missing: {rel}"
        data = p.read_bytes()
        if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
            return False, f"input changed: {rel} (sha256 {hashlib.sha256(data).hexdigest()[:12]} != {sha[:12]})"
    # SEC070-9: what the meta claims about the tool is this tool's, or the pack is not its.
    if meta.get("tool") != ToolInfo.model_fields["name"].default or meta.get("error_rates") != about.error_rates():
        return False, ("the manifest's tool or published error rates are not this tool's: "
                       "the pack claims something courant did not write")
    spec = pack / meta["spec"] if meta.get("spec") else None
    if spec is not None and not spec.is_file():
        return False, f"the pack names a specification that is missing: {meta['spec']}"
    carried = sha_of(spec) if spec is not None else None
    locked = (meta.get("spec_locked_sha256") or "").strip().lower() or None
    given = spec_sha256.strip().lower() if spec_sha256 else None
    if given:                                           # the reviewer's lock, not the pack's
        if carried is None:
            return False, (f"the pack carries no specification, and the specification was locked "
                           f"at {given[:12]}: its verdict was not judged against the task")
        if carried != given:
            return False, (f"the pack's specification is not the one locked: its sha256 is "
                           f"{carried[:12]}, and the specification was locked at {given[:12]}")
        if locked != given:
            return False, ("the pack's verdict was judged against its specification "
                           + (f"locked at {locked[:12]}" if locked else "not locked")
                           + f", and the specification was locked at {given[:12]}")
    if not case_dir:                                    # a case directory is judged as one
        try:
            reads = _case_reads(root) or ()
        except InputError as exc:
            return False, (f"the root is a case directory, and `courant verify` cannot judge it: "
                           f"{exc}")
        extra = sorted(set(reads) - {rel for _sha, _size, rel in entries})
        if extra:
            more = f" and {len(extra) - 3} more" if len(extra) > 3 else ""
            return False, (f"the root is a case directory: `courant verify` reads "
                           f"{', '.join(extra[:3])}{more} there, which this log pack's verdict "
                           "did not; a case directory is re-verified from its own pack "
                           "(courant verify CASE --pack DIR)")
    mode, read_limit = _mode_of(pack)
    if meta.get("log_read_limit") != read_limit:        # GATE-10: the manifest names the verdict's
        return False, ("the manifest's log read limit is not the one its verdict was read with: "
                       f"{meta.get('log_read_limit')!r} and {read_limit!r}")
    if (refused := limit_refused(read_limit)) is not None:
        return False, refused
    if case_dir:
        verdict = verify_path(root, spec=spec, spec_locked_sha256=locked, checks=mode,
                              log=None if log is None else root / log, log_read_limit=read_limit)
        what, scope = f"the case directory {root}", [] if log is None else [f"its log {log}"]
    else:
        cj = root / sidecar if sidecar else None
        verdict = verify_path(root / cast(str, target), cj, spec=spec, spec_locked_sha256=locked,
                              checks=mode, log_read_limit=read_limit)
        what = f"{target} under {root}"
        scope = [f"a log with its sidecar {sidecar}" if sidecar else "a log, no sidecar"]
    scope.append("no specification" if carried is None else (
        f"specification {carried[:12]}, " + ("locked at the hash you gave" if given
                                             else "locked at the hash the pack carries"
                                             if locked else "not locked")))
    verdict = in_schema(verdict, 1 if meta.get("schema") == SCHEMA_V1 else 2)
    if _entries(verdict) != entries:
        return False, ("the manifest is not the inputs the verdict read: "
                       + _difference(entries, _entries(verdict)))
    fresh = verdict.to_json()
    stored = (pack / VERDICT).read_text()
    if fresh != stored:
        for i, (a, b) in enumerate(zip(fresh, stored)):
            if a != b:
                return False, f"verdict differs at byte {i}: ...{stored[max(0, i - 40):i + 40]!r}"
        return False, "verdict differs in length"
    if render_markdown(verdict) != (pack / REPORT).read_text():
        return False, "report.md does not match the verdict"
    return True, (f"identical: {what} re-verified ({', '.join(scope)}), {len(entries)} inputs "
                  "re-hashed, verdict re-derived byte for byte")
