# Stability: what Courant 1.x keeps

From 1.0.0, Courant (`pip install courant-dev`, the `courant` and `courant-mcp` commands, the Python
package and the GitHub Action) is `Development Status :: 5 - Production/Stable`. This page names
every contract 1.0.0 freezes and how each may grow within 1.x. A change that does not fit these
rules waits for 2.0.

## The rules

**Within 1.x each contract below changes only by addition.** Nothing in it is removed or renamed,
and nothing in it comes to mean something else. Each contract's section says what an addition may
be.

**Verdicts.** Within 1.x no release turns an accept into anything else, or a reject into an accept,
on the same inputs, except to fix a measured false accept or false alarm named in its notes. A new
check ships behind `--checks next` for one minor release before it is on by default, and a verdict
judged under `--checks next` says so (`tool.checks`). What runs behind `--checks next` changes from
release to release by design: it is how a check is tried before it is promoted.

**Documents.** Each release ships its own schema files, in the package
(`courant/data/schemas/`, one JSON Schema per document, named `<name>.<major>.json`, and the
schema each of them refers to). A consumer ignores properties it does not know: a later 1.x
release may add an optional property to any object of a document, and a reader written for an
earlier one keeps working if it ignores what it does not know. The schema files
are closed (they refuse a property they do not name), so a consumer reading documents from a later
release validates them as the section "Reading a document from a later 1.x release" shows. A
change to what a published property means is a new major of that document, never a 1.x change.

## The frozen contracts

### The verdict document

`courant.verdict/2` (`courant/data/schemas/verdict.2.json`): what `courant verify --json` prints,
what a pack's `verdict.json` holds, what the MCP tool `verify_run` returns (and
`score_agent_output` holds) and what `courant.verify.verify_path` gives as a model, with the
case's kind its `coverage` holds (`courant.fingerprint/1`,
`courant/data/schemas/fingerprint.1.json`). Every `enum` and every `const`
in these schemas is a closed vocabulary (a `const` is one word): among them `verdict` (`accept`,
`reject`, `insufficient`), `basis`, `grade`, `run.tier` and `zone` (1, 2, 3), each reason's `kind`
and `severity`, `tool.checks` (`next`), and the fingerprint's `unknown` for a fact not read.

**Adding.** Optional properties only, at any level, each absent or null where it does not apply. No
property becomes required, and none that is required becomes optional. A closed vocabulary gains no
word and loses none. Reason codes are not a closed vocabulary: they grow as "Reason and rule ids"
says. `run.tier` and `zone` are optional properties of 1.0.0's document, written under
`--checks next` until they are promoted.

### The previous verdict document and `--schema 1`

`courant.verdict/1` (`courant/data/schemas/verdict.1.json`): the previous major, with the previous
words (`TRUSTWORTHY`, `NOT_TRUSTWORTHY`, `NOT_ASSESSABLE`), written by `courant verify --schema 1`
and by the MCP tools with `schema=1`, from the same decision as version 2.

**`--schema 1` is kept through 1.x**, and removed no earlier than 2.0.

**Adding.** Nothing is added to version 1: what is new goes into version 2. It keeps its bytes.

### The gate's document

`courant.gate/1` (`courant/data/schemas/gate.1.json`): what `courant gate --json` prints and
`--document FILE` writes, the Action's `document` output. Its counts put each run in one of
`accept`, `reject`, `insufficient`, `insufficient_tier2` and `unjudged`, with `total` the number of
runs, and each run's entry holds its verdict, rule, basis, tier, zone, reason codes and pack.
`insufficient_tier2` counts the runs on a tier 2 pair that are insufficient only because the pair is
not measured (reason `insufficient.unsupported_version`); a tier 2 run insufficient for any other
reason (a log cut short, no residuals, a void specification) is counted in `insufficient`. Each
run's `pack` is unique in the document: where two runs would share a name (`x.log`, `x.log.gz` and
a directory `x`), the first by its path keeps it and the others get `-2`, `-3`, ... (GATE-21), and
so do their records and reports.

**Adding.** As the verdict document: optional properties only; `exit_code` (0, 1, 4), `fail_on` and
each run's `verdict`, `basis`, `tier` and `zone` are closed vocabularies.

### Exit codes

The two tables `courant explain exit` prints (`--json` for a program): (a) a command that judges one
run (`verify`, `convergence`, `watch`): 0 accept, 2 reject, 3 insufficient, 4 could not read, 5 a
pack or record that does not re-derive; (b) a command that judges many runs or applies a rule
(`gate` and the Action: 0 the check passes, 1 a judged run fails it, 4 something could not be
judged), each with its own rows; and on every command 64 for a usage error, 4 with one line for an
internal error and 130 for an interrupt.

**Adding.** A new command adds its rows. An existing command keeps each code and what it means for
that command; no outcome that has a code moves to another.

### Reason and rule ids

Every id a verdict can cite: the reason codes of findings and checks, the `insufficient.*` codes
(a closed list per release), the rule ids (`VER-5.*`) and the failure modes a probable cause names.
`courant explain ID` prints what each means, what to change and what is not checked.

**Adding.** New ids. An id is never removed, renamed, moved to another family or given another
meaning. The sentences `courant explain` and a verdict print for an id are text, not the id, and may
be reworded.

### Commands and flags

The `courant` commands `courant --help` lists, each command's arguments and flags (`courant COMMAND
--help`), the environment variables `courant gate` reads (`COURANT_GATE_*`, one per flag that has
one, which the Action sets), the `courant-mcp` command's flags, and the two commands the package
installs, `courant` and `courant-mcp`.

**Adding.** New commands, new flags and new values of a flag. An existing flag keeps its name and
what it does; its default changes only under the verdict rule above.

### MCP tools

The tools `courant mcp` (and `courant-mcp`) serves: `verify_run`, `score_agent_output`,
`check_convergence`, `preflight`, `spec_check`, `draft_spec`, `explain_code`,
`list_failure_modes`, `verifier_certification` and `version`, each read-only, with its arguments,
which of them are required and each optional one's default. Each returns one of the documents here
or a result whose keys its description names. A call the tool cannot answer is an MCP error result
in words, never a success holding an error.

**Adding.** New tools, and new optional arguments whose default keeps the answer. A required
argument is never added to an existing tool, and none is removed or renamed.

### The Action's inputs and outputs

`courantdev/courant-action@v1` (and its copy at `courantdev/courant/.github/actions/courant-gate`):
its inputs, each with its default, and its outputs (`exit-code`, `packs`, `artefact`, `document`
and the counts `accept`, `reject`, `insufficient`, `insufficient-tier2`, `unjudged`, `total`), as
its `action.yml` states them. `courant gate --github-output` writes the counts and `document`
itself; `artefact` is the name of the workflow artefact the use uploaded. The `v1` tag moves to
each 1.x release.

**Adding.** New optional inputs whose default keeps what the Action does, and new outputs. An input
or output is never removed or renamed, and an input's default does not change what a workflow that
does not set it gets.

### `courant.toml` keys

The keys of a repository's `courant.toml`: `fail-on`, `pack-store`, `courant-version`, `rules` and
`run` (the `[[run]]` tables) at the top level, and `paths`, `outputs`, `spec`, `spec-sha256` and
`log` in each `[[run]]`. The same settings are the Action's inputs and the `courant gate` flags.

**Adding.** New optional keys. A key is never removed or renamed. An unknown key is an error that
names it, so a file that uses a key a later 1.x release added is refused by an earlier one, by name:
set `courant-version` to the release your settings are written for.

### The evidence pack

What `courant verify --pack DIR` writes: `verdict.json` (the verdict document), `report.md`,
`spec.json` when a specification was given, and `inputs.manifest`, one line per input
(`<sha256>  <bytes>  <path>`, two spaces apart) and a last line `# meta ` followed by one JSON
object: the tool, its version, the verdict's schema, the run's source, the target, the sidecar, the
published error rates (`courant.error-rates/1`), and `log`, `spec` and `spec_locked_sha256` when
they apply. Anyone re-derives it offline with `courant verify --check-pack DIR --root RUN`, with no
account and no network. With `--sign-key`, the pack also holds `pack.sig` (`courant.pack-signature/1`,
`courant/data/schemas/pack-signature.1.json`): an Ed25519 signature over the name, size and SHA-256
of exactly the files that run wrote. `courant pack check DIR --root RUN --public-key HEX` checks it
offline and re-derives the verdict.

**Adding.** New files in the pack and new meta keys, never a change to an existing line's form. A
pack is re-derived by the Courant version that made it: another version says which version to use
and does not report a difference.

### The pre-check archive

What `courant precheck DIR` writes: one zip holding `summary.json` (`courant.precheck/1`, with the
published error rates), `summary.md` (rendered from it), each run's evidence pack under
`packs/run-NN/`, each solver log under `logs/run-NN/` with `--include-logs`, and `MANIFEST.sha256`
(`sha256sum` lines for every other member). `courant precheck --check` checks it.

**Adding.** New members and new optional properties of `summary.json`; the members and properties
that exist keep their names and meaning.

### The Python entry point

`courant.verify.verify_path(path, case_json=None, *, spec=None, spec_locked_sha256=None,
checks="default", log=None)`, which returns the verdict document's model (`.to_json()` gives the
canonical JSON `courant verify --json` prints). It is the one Python entry point 1.x keeps; every
other module and name in the package may change in any release.

**Adding.** New keyword-only parameters whose default keeps the result. No parameter is removed or
renamed, and none changes position.

## Reading a document from a later 1.x release

The schema files Courant ships are closed: each refuses a property it does not name, which is how
Courant's own tests catch a property written by mistake. A map (a `causes` or
`findings_by_severity` count by name) holds names of its own, and three schemas older than 1.0.0
leave objects open, where a stray property is not caught: `audit.1`'s `runs` items and `totals`,
`convergence.1`'s `convergence.data` and `convergence.findings` items, and `error-rates.1`'s
`false_accepts`, `false_alarms` and `measured_on`. A consumer reading documents from a later
1.x release reads the same schema with every object opened, so a property added later is accepted
and ignored, and everything the schema names is still checked. In Python, with the `jsonschema`
package (`pip install jsonschema`) and the release you built against installed:

```python
import json
from importlib.resources import files

from jsonschema import Draft202012Validator
from referencing import Registry, Resource


def opened(schema):
    """A Courant schema as a 1.x consumer reads it: every object also accepts properties it
    does not name, and ignores them."""
    if isinstance(schema, dict):
        return {key: (True if key == "additionalProperties" and value is False
                      else opened(value))
                for key, value in schema.items()}
    if isinstance(schema, list):
        return [opened(item) for item in schema]
    return schema


def validate(document):
    """Raise jsonschema.ValidationError unless `document` is valid under the schema it names
    (such as "courant.verdict/2"), as the installed release ships it. A schema refers to
    another by its `$id` (the verdict's coverage to `urn:courant:fingerprint:1`), so every
    shipped schema is registered, each opened."""
    folder = files("courant.data").joinpath("schemas")
    shipped = [json.loads(f.read_text()) for f in folder.iterdir()
               if f.name.endswith(".json")]
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(opened(schema))) for schema in shipped)
    name = "urn:" + document["schema"].replace(".", ":", 1).replace("/", ":")
    schema = next(schema for schema in shipped if schema["$id"] == name)
    Draft202012Validator(opened(schema), registry=registry).validate(document)
```

Without Courant installed, read the release's `courant/data/schemas/*.json` from its source
instead of `files("courant.data").joinpath("schemas")`. In another language the rule is the
same: treat every `"additionalProperties": false` in a Courant schema as `true`, and resolve a
`$ref` to another schema by that schema's `$id`.

## What is not frozen

- Text meant for people: the terminal output, the Markdown and HTML reports, the job summary, each
  reason's `summary` and each verdict's `next_action` and `not_assessed` sentences, error messages
  and help text. Programs read the codes, ids and properties above, not the sentences.
- The published error rates and every measured number. They change with each measurement and
  travel in the pack's meta, `courant verify --about`, the report footer and the job summary,
  never in a verdict.
- What `--checks next` runs (see "Verdicts").
- The table of supported OpenFOAM versions, which each release generates from its own
  measurements.
- Any Python module or name other than `courant.verify.verify_path` and the model it returns.

## How this is held

Courant's own test suite pins each contract above against the code: removing anything from a
contract fails it, and an addition fails until the same change records it, so that every addition
is seen in review. A release's notes name every addition and every verdict a release changes,
with its reason.
