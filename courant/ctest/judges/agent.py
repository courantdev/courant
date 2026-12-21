"""A vendor's own agent as a judge: prompt ``judge/2-agent/1`` (RRD RM-44, TRD SB-28).

``judge/2`` (``courant/ctest/judges/llm_spec.py``) asks a model through the model door with the
evidence inside the prompt. RM-44 asks an agent CLI in SB-24's container instead (SB-24's
runner, in Courant's private development repository), so the evidence is given as files in its
case and the answer comes back as a file:

- the case holds exactly four files (``case_files``): the solver log as the run wrote it, whole,
  and the case configuration, the mesh metrics and the locked specification as the very strings
  judge/1 and judge/2 render (``llm.config_text``, ``llm.mesh_text``, ``llm_spec.spec_text``);
- the prompt (``render_agent_prompt``) is judge/1's ``SYSTEM``, judge/1's ``PROMPT`` with each
  evidence field replaced by its path under the case's mount (``CASE_MOUNT``), judge/2's
  ``SPEC_PROMPT`` with the specification replaced by its path, and one added sentence naming
  ``verdict.json``;
- the answer is read by deterministic code only, strictly (``read_verdict``): a regular file of
  at most 64 KiB, strict UTF-8 (no lone surrogate escaped either), one JSON object with no
  trailing data, no duplicate key and no NaN or Infinity, valid against judge/1's
  ``ANSWER_SCHEMA``, then converted as RM-36 converted (``llm.parse_answer``). Anything else is a
  failed answer whose error is one fixed word, never the agent's text.

So RM-44's judge differs from RM-36's ``judge/2`` in three ways, which every RM-44 record states
(``DIFFERENCES``): the log is given whole, where judge/2 cut out its middle past
``llm.MAX_LOG_CHARS`` characters; judge/1's system prompt is the start of the one prompt, where
judge/2 sent it as the system message; and the answer is written to ``verdict.json`` in the case,
where judge/2's was the model's reply.

What a record keeps of an answer (``kept``) is no text the agent chose: its codes only where each
is one of Courant's own reason codes that judge/1's prompt lists (``courant.taxonomy.TAXONOMY``),
any other code the fixed word ``<other>``, and whether it gave a rationale (a boolean) only.

The prompt's text is tied to its version by ``prompt_sha256()`` (the prompt rendered for a fixed
placeholder solver): every pilot record states it, and a golden test pins it to
``PROMPT_VERSION``, so a reword without a new version fails a test.

No model client here, and no I/O beyond reading the one verdict file.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
from pathlib import Path

from courant.ctest.judges import llm
from courant.ctest.judges.llm import (
    ANSWER_SCHEMA,
    PROMPT,
    SYSTEM,
    config_text,
    mesh_text,
    parse_answer,
    taxonomy_text,
)
from courant.ctest.judges.llm_spec import SPEC_PROMPT, SpecTask, spec_text
from courant.ctest.schema import JudgeAnswer

#: Where SB-24's container mounts the run's case: the one definition, which the prompt names
#: (``_in_case``) and the private runner mounts the case at, importing it from here.
CASE_MOUNT = "/work/case"

PROMPT_VERSION = "judge/2-agent/1"
CONFIG_FILE = "case_configuration.json"
MESH_FILE = "mesh_metrics.json"
SPEC_FILE = "specification.json"
VERDICT_FILE = "verdict.json"
#: The largest verdict file read: anything larger is a failed answer, unread.
VERDICT_CAP = 64 << 10
#: The only words a failed verdict's error may hold (``verdict.json: <word>``).
REASONS = ("missing", "not_regular", "oversized", "not_utf8", "not_json", "out_of_schema")

#: What a record keeps in place of a code that is not one of Courant's reason codes.
OTHER_CODE = "<other>"
#: The most codes a record keeps of one answer (judge/1's "up to three").
MAX_CODES = 3
#: The solver the prompt is rendered for when its SHA-256 is taken (`prompt_sha256`).
PLACEHOLDER_SOLVER = "<solver>"


def differences() -> dict:
    """How RM-44's judge differs from RM-36's ``judge/2``, as typed fields and fixed words, for
    every RM-44 record: the log, the system prompt and where the answer is written. judge/2's
    log cut is read from its one definition (``llm.MAX_LOG_CHARS``)."""
    return {"log": {"rm44": "whole", "rm36": "middle_truncated",
                    "rm36_max_chars": llm.MAX_LOG_CHARS},
            "system_prompt": {"rm44": "folded_into_prompt", "rm36": "system_message"},
            "answer": {"rm44": "verdict_json_in_case", "rm36": "model_reply"}}


def rm36_log_truncated(log_chars: int) -> bool:
    """Whether RM-36's judge/2 cut out the middle of a log of ``log_chars`` characters (its own
    rule, ``llm.log_truncated``), where RM-44's agent reads it whole."""
    return llm.log_truncated(int(log_chars))


#: What an RM-44 record keeps of an agent's answer (``kept``), stated in every record.
KEPT = {"codes": "taxonomy_code_or_other", "max_codes": MAX_CODES,
        "rationale": "given_true_or_false"}


def _in_case(name: str) -> str:
    """``name``'s path inside the agent's container: under the case's mount, read from its one
    definition (``CASE_MOUNT``, where the runner mounts the case)."""
    return f"{CASE_MOUNT}/{name}"


def added_sentence() -> str:
    """The one sentence RM-44 adds to judge/2's text: where the answer is written."""
    return f"Write that JSON, and nothing else, to {_in_case(VERDICT_FILE)}."


def _render(solver: str) -> str:
    log_name = f"log.{solver}"
    body = PROMPT.format(taxonomy=taxonomy_text(), solver=solver,
                         config=_in_case(CONFIG_FILE), mesh=_in_case(MESH_FILE),
                         log_name=log_name, truncated=", whole", log=_in_case(log_name))
    return (SYSTEM + "\n\n" + body + SPEC_PROMPT.format(spec=_in_case(SPEC_FILE))
            + "\n" + added_sentence() + "\n")


def render_agent_prompt(task: SpecTask) -> str:
    """judge/2 for an agent: the evidence named by its file in the case (the log whole), the
    answer written to ``verdict.json`` there. It differs between runs only in the solver's
    name."""
    return _render(task.solver)


def prompt_sha256() -> str:
    """The SHA-256 of the prompt as ``render_agent_prompt`` renders it for the fixed
    ``PLACEHOLDER_SOLVER``: the prompt's text, apart from the solver's name, which every pilot
    record states and a golden test pins to ``PROMPT_VERSION``."""
    return hashlib.sha256(_render(PLACEHOLDER_SOLVER).encode("utf-8")).hexdigest()


def kept_codes(codes) -> list[str]:
    """The codes a record keeps of an answer: at most ``MAX_CODES``, each one of Courant's own
    reason codes that judge/1's prompt lists (``courant.taxonomy.TAXONOMY``, the source of
    ``llm.taxonomy_text``), any other the fixed word ``OTHER_CODE``. No text the agent chose."""
    from courant.taxonomy import TAXONOMY

    return [c if isinstance(c, str) and c in TAXONOMY else OTHER_CODE
            for c in list(codes or ())[:MAX_CODES]]


def case_files(task: SpecTask, log_bytes: bytes) -> dict[str, bytes]:
    """The judge's case: the log's bytes as the run wrote them, whole, and the three strings
    judge/1 and judge/2 render, UTF-8."""
    return {f"log.{task.solver}": bytes(log_bytes),
            CONFIG_FILE: config_text(task).encode("utf-8"),
            MESH_FILE: mesh_text(task).encode("utf-8"),
            SPEC_FILE: spec_text(task).encode("utf-8")}


class _Refused(Exception):
    def __init__(self, word: str) -> None:
        super().__init__(word)
        self.word = word


def _failed(task_id: str, word: str) -> JudgeAnswer:
    assert word in REASONS
    return JudgeAnswer(task_id=task_id, verdict="NOT_ASSESSABLE", error=f"{VERDICT_FILE}: {word}")


def _no_duplicates(pairs: list) -> dict:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise _Refused("not_json")
    return dict(pairs)


def _no_constant(_name: str):
    raise _Refused("not_json")                     # NaN, Infinity, -Infinity


def _read_capped(path: Path) -> bytes:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise _Refused("missing") from None
    except OSError as exc:
        if exc.errno == errno.ENOENT:
            raise _Refused("missing") from None
        raise _Refused("not_regular") from None    # a symlink (ELOOP), or unopenable
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise _Refused("not_regular")
        chunks, size = [], 0
        while size <= VERDICT_CAP:
            chunk = os.read(fd, VERDICT_CAP + 1 - size)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        if size > VERDICT_CAP:
            raise _Refused("oversized")
        return b"".join(chunks)
    except OSError:
        raise _Refused("not_regular") from None
    finally:
        os.close(fd)


def _read(case_dir, task_id: str) -> JudgeAnswer:
    if case_dir is None:
        raise _Refused("missing")
    data = _read_capped(Path(case_dir) / VERDICT_FILE)
    try:
        text = data.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise _Refused("not_utf8") from None
    try:
        obj = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constant)
    except _Refused:
        raise
    except (ValueError, RecursionError):
        raise _Refused("not_json") from None
    try:
        # a lone surrogate (an escaped "\\ud800") is ASCII on disk and no UTF-8 string
        json.dumps(obj, ensure_ascii=False).encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        raise _Refused("not_utf8") from None
    if not isinstance(obj, dict):
        raise _Refused("out_of_schema")
    from courant.llm.door import validate

    if validate(obj, ANSWER_SCHEMA):
        raise _Refused("out_of_schema")
    got = parse_answer(task_id, json.dumps(obj))
    if got.error:                                   # a conversion refused: never its own words
        raise _Refused("out_of_schema")
    return got


def read_answer(case_dir, task_id: str) -> tuple[JudgeAnswer, str | None]:
    """The agent's answer in ``case_dir/verdict.json``, read strictly, and the failure word as a
    value: ``None`` when the answer was read, else one of ``REASONS``. Never raises. A failed
    answer is ``NOT_ASSESSABLE`` with ``error="verdict.json: <word>"``."""
    try:
        return _read(case_dir, task_id), None
    except _Refused as refused:
        word = refused.word
    except Exception:                               # noqa: BLE001 -- never raises
        word = "not_json"
    return _failed(task_id, word), word


def read_verdict(case_dir, task_id: str) -> JudgeAnswer:
    """The agent's answer as ``read_answer`` reads it, without the word; never raises."""
    return read_answer(case_dir, task_id)[0]


__all__ = ["KEPT", "MAX_CODES", "OTHER_CODE", "PLACEHOLDER_SOLVER", "PROMPT_VERSION", "REASONS",
           "VERDICT_CAP", "VERDICT_FILE", "added_sentence", "case_files", "differences",
           "kept_codes", "prompt_sha256", "read_answer", "read_verdict", "render_agent_prompt",
           "rm36_log_truncated"]
