"""The error rate travels with the verdict (TRD GATE-12).

`--about`, the HTML footer, the pack manifest and the Action's summary name the Courant version
and the rates published for it: false accepts and false alarms (RRD RM-01's definitions), the
abstentions apart, each with its denominator and 95% interval, and the non-accept rate on healthy
runs where it is measured. Every figure is read from the packaged results
(`courant/data/certification.json`, a byte copy of the measured result RM-01; INV-7, CERT-3). None
is typed here, and none is written into the verdict, so a verdict's bytes do not change when a
results file does.

The non-accept rate on healthy runs is read from the packaged supported-versions table
(`courant/data/versions.json`, through `forks.healthy_runs`, the loader `forks.measured_set`
uses), and stated only when that table was written for the tree the stated error rates were
measured on: its `tree_sha256` is the results' `courant_sha256` (GATE-12 and CERT-3 as amended 7
Dec 2026). That binding covers the table, not each figure in it: a study may have been judged at
an earlier tree than the one the table was written for (a release study's figures carried onto a
later release's table by its re-judge, CERT-12 (d), are the earlier release's). So each pair's
figures are stated as this tree's only when the row's own `healthy_run.judged_at.tree_sha256`
(the study's tree, written by the generator from the study's record) is the results'
`courant_sha256`; otherwise the pair is named with the courant version the row records it was
measured at (`judged_at.version`), or as judged on another tree, or with its tree not recorded,
never as this tree's. It is stated by study: one line per study, its name and description as the
rows carry them (`healthy_run.study`, `healthy_run.describes`, copied by the generator from the
study's own record), with each pair it measured among the pairs the error rates cover
(`forks.rated()`), never a candidate's or a tier 2 row's: `n of N` healthy runs not accepted and
`n of N` rejected, each with the upper end of its 95% interval. No study's name, description,
version or figure is typed here. A
pair whose row holds no result is named not measured, a row with figures and no description is
named not stated, on a line of its own; any other table gives one not-stated sentence, no figure.

A version with no measured rates says so: the packaged results name the verifier version they
were measured on, and a different version is not given that version's rates. One exception
(OPS-10): a development version above the measured release states that release's rates, named as
that release's, and stays `measured: False`; it adds no key, so the published release's reader of
`courant.error-rates/1` still reads it.

After the rates, `--about` (text and Markdown) and the HTML footer say how to reach Courant with no
account (PUB-7): where to report a wrong verdict and what to attach, where to report a security
problem privately, and where to ask for paid help. One implementation, `reach_sentences`, and only
routes already published; a route not yet given is `None` and prints nothing. The routes are not
part of `courant.error-rates/1`, so no pack, archive or verdict carries them.
"""

from __future__ import annotations

SCHEMA = "courant.error-rates/1"

#: The public issue route: the package's issue tracker, held equal to `pyproject.toml`'s
#: `Issues`. Written here once; the registry's `codes.ASK_FOR_A_PAIR` is this value, so this
#: module never reads the registry (GATE-20).
ISSUES = "https://github.com/courantdev/courant/issues"
#: The contact address, as the pre-check, the installer and SECURITY.md publish it.
CONTACT = "hello@courant.dev"
#: The Sprint payment link (PUB-7's paid-help line). Not given yet: `None` prints nothing.
PAYMENT_LINK: str | None = None
#: The opt-in notice list for releases and security fixes (PUB-7). Not given yet: `None` prints
#: nothing.
NOTICE_LIST: str | None = None

#: The non-accept rate on healthy runs when no packaged table is bound to the packaged results
#: (`_healthy_note`): no figure and no study, since none is known to hold for this tree.
_NOT_STATED = ("not stated for this build; no supported-versions table packaged with it was "
               "written for the tree its error rates were measured on, so no share of healthy "
               "runs this gate does not accept is given")
#: The same, bound, when no pair the error rates cover holds a measured result.
_NOT_MEASURED = ("not measured; no pair the error rates cover holds a measured result on healthy "
                 "runs")


def _rate(card: dict, key: str) -> dict | None:
    r = card.get(key)
    if not r:
        return None
    out = {k: r[k] for k in ("n", "of", "lo", "hi") if k in r}
    return out if {"n", "of"} <= set(out) else None


def error_rates() -> dict:
    """The rates published for this build, as data (`courant.error-rates/1`)."""
    from courant import __version__
    from courant.data import certification

    data = certification()
    doc: dict = {"schema": SCHEMA, "courant_version": __version__, "measured": False,
                 "non_accept_rate_healthy": None, "non_accept_rate_note": _NOT_STATED}
    if data is None:
        doc["note"] = "This build carries no certification results."
        return doc
    measured_on = data.get("verifier_version")
    doc["measured_on"] = {"verifier_version": measured_on, "tag": data.get("tag"),
                          "date": data.get("date"), "corpus": data.get("corpus"),
                          "policy": data.get("policy"),
                          # what this build read: the packaged copy of RM-01's result
                          "source": "courant/data/certification.json"}
    card = (data.get("scorecard") or {}).get("all") or {}
    far, frr, abstain = _rate(card, "far"), _rate(card, "frr"), _rate(card, "abstain")
    if measured_on != __version__:
        if far is not None and frr is not None and _leads_from(measured_on, __version__):
            doc.update(false_accepts=far, false_alarms=frr, abstentions=abstain,
                       non_accept_rate_note=_healthy_note(data),
                       note=(f"No error rates are measured for courant {__version__}, a "
                             f"development version; the rates stated are courant "
                             f"{measured_on}'s, the last measured release."))
            return doc
        doc["note"] = (f"No error rates are measured for courant {__version__}; the published "
                       f"results are for courant {measured_on}.")
        return doc
    if far is None or frr is None:
        doc["note"] = "The packaged results do not state this build's error rates."
        return doc
    doc.update(measured=True, false_accepts=far, false_alarms=frr, abstentions=abstain,
               non_accept_rate_note=_healthy_note(data))
    return doc


def _count(r: object) -> tuple[int, int] | None:
    """`(n, of)` of a row's `non_accepts` or `rejects`, when both are integers; else None."""
    if not isinstance(r, dict):
        return None
    n, of = r.get("n"), r.get("of")
    if any(not isinstance(x, int) or isinstance(x, bool) for x in (n, of)):
        return None
    return n, of


def _upper(r: dict) -> str:
    u = r.get("upper")
    if not isinstance(u, (int, float)) or isinstance(u, bool):
        return ""
    return f" (95% upper bound {100 * u:.2f}%)"


def _pair_figures(label: str, run: dict, bound: str) -> str:
    """One pair's figures as its row carries them: what they were judged on unless it is the
    `bound` tree (`forks.judged_on`, the one implementation `healthy_words` also calls), then not
    accepted, then rejected."""
    from courant import forks

    na, rj = run["non_accepts"], run.get("rejects")
    n, of = _count(na)
    out = f"{label}{forks.judged_on(run, bound)}, {n} of {of} healthy runs not accepted{_upper(na)}"
    if _count(rj) is None:
        return out + ", the number rejected not stated"
    n, of = _count(rj)
    return out + f" and {n} of {of} rejected{_upper(rj)}"


def _healthy_note(data: dict) -> str:
    """The non-accept rate on healthy runs for the results `data`, from the packaged table
    (`forks.healthy_runs`): `_NOT_STATED` unless the table's `tree_sha256` is a string equal to
    the results' `courant_sha256`. Bound: one line per study (sorted by the rows' `study`, then
    `describes`), naming the study and its description as the rows carry them and, for each of
    its pairs in `sorted(forks.rated())`, the pair's figures, the pair named with what they were
    judged on unless that is the bound tree (`forks.judged_on`, the row's own `judged_at`); then,
    each on a line of its own, a
    pair with no result (not measured) and a pair with figures but no study name or description
    (not stated). `_NOT_MEASURED` when no rated pair holds a result. Lines joined by `"\n"`."""
    from courant import forks

    try:
        tree, runs = forks.healthy_runs()
    except (ValueError, OSError):
        return _NOT_STATED
    bound = data.get("courant_sha256")
    if not isinstance(tree, str) or not isinstance(bound, str) or tree != bound:
        return _NOT_STATED
    studies: dict[tuple[str, str], list[str]] = {}
    alone: list[str] = []
    held = False
    for pair in sorted(forks.rated()):
        label = forks.label(*pair) or str(pair)
        run = runs.get(pair)
        if not isinstance(run, dict) or _count(run.get("non_accepts")) is None:
            alone.append(f"{label}: not measured, its row holds no result on healthy runs")
            continue
        held = True
        study, describes = run.get("study"), run.get("describes")
        if not isinstance(study, str) or not isinstance(describes, str):
            alone.append(f"{label}: not stated, its row holds figures without the name and "
                         "description of the study that measured them")
            continue
        studies.setdefault((study, describes), []).append(_pair_figures(label, run, bound))
    if not held:
        return _NOT_MEASURED
    lines = [f'{study}, "{describes}": ' + "; ".join(parts)
             for (study, describes), parts in sorted(studies.items())]
    return "\n".join(lines + alone)


def _leads_from(measured_on: object, version: str) -> bool:
    """True when `version` is a development version above the release `measured_on` (OPS-10):
    only then are that release's rates stated, as that release's."""
    from courant.release import ReleaseError, is_release, version_key

    try:
        return (isinstance(measured_on, str) and is_release(measured_on)
                and not is_release(version)
                and version_key(measured_on) < version_key(version))
    except ReleaseError:
        return False


def _pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def _ratio(r: dict) -> str:
    s = f"{r['n']} of {r['of']}"
    if "lo" in r and "hi" in r:
        s += f" (95% interval {_pct(r['lo'])}–{_pct(r['hi'])})"
    return s


def sentences(doc: dict | None = None) -> list[str]:
    """The rates as plain sentences, one fact each, for `--about` and the Markdown summary."""
    doc = doc or error_rates()
    ver = doc["courant_version"]
    if not doc["measured"] and doc.get("false_accepts") and doc.get("false_alarms") \
            and (doc.get("measured_on") or {}).get("verifier_version"):
        return _release_sentences(doc)
    if not doc["measured"]:
        return [f"courant {ver}: " + doc.get("note", "no error rates are published for this version.")]
    m = doc["measured_on"]
    out = [f"courant {ver}, measured on {m['corpus']} ({m['date']}, policy {m['policy']}).",
           f"Wrong results accepted: false accepts {_ratio(doc['false_accepts'])}.",
           f"Good results rejected: false alarms {_ratio(doc['false_alarms'])}."]
    if doc.get("abstentions"):
        out.append(f"Abstentions, reported apart: insufficient on {_ratio(doc['abstentions'])}.")
    out.extend(f"{HEALTHY}: {line}." for line in _note_lines(doc))
    return out


def _release_sentences(doc: dict) -> list[str]:
    """A development version's lines (OPS-10): its note, then the last measured release's rates,
    each named as that release's, never as this version's."""
    m = doc["measured_on"]
    rel = f"courant {m['verifier_version']}"
    out = [doc.get("note", f"No error rates are measured for courant {doc['courant_version']}."),
           f"{rel}, measured on {m['corpus']} ({m['date']}, policy {m['policy']}).",
           f"Wrong results accepted by {rel}: false accepts {_ratio(doc['false_accepts'])}.",
           f"Good results rejected by {rel}: false alarms {_ratio(doc['false_alarms'])}."]
    if doc.get("abstentions"):
        out.append(f"Abstentions of {rel}, reported apart: insufficient on "
                   f"{_ratio(doc['abstentions'])}.")
    out.extend(f"{HEALTHY} of {rel}: {line}." for line in _note_lines(doc))
    return out


#: The heading every healthy-run item carries, one item per line of the note.
HEALTHY = "Non-accept rate on healthy runs"


def _note_lines(doc: dict) -> list[str]:
    """The lines of the document's healthy-run note, one item each; never one heading over two
    studies."""
    return [s for s in str(doc.get("non_accept_rate_note") or "").split("\n") if s]


def reach_sentences() -> list[str]:
    """How to reach Courant with no account (PUB-7), one route each, for every surface. Only
    published routes; one not given (`PAYMENT_LINK`, `NOTICE_LIST` is `None`) is left out. The
    pack's files are named by `pack.py`'s own names, the one implementation of what a pack holds
    (imported here, since `pack.py` imports this module)."""
    from courant.verify.pack import MANIFEST, REPORT, SPEC, VERDICT

    repo = ISSUES.removesuffix("/issues")
    out = ["Reaching Courant needs no account.",
           (f"A wrong verdict: open an issue at {ISSUES} or write to {CONTACT}, attaching the "
            "evidence pack (`courant verify <case> --pack DIR`) and the output of `courant "
            f"version`; the pack holds {VERDICT} (the verdict), {REPORT} (its report), "
            f"{MANIFEST} (each input's path, size and SHA-256) and, when the verdict was judged "
            f"against a task specification (`--spec`), {SPEC}, that specification byte for "
            "byte; no case file."),
           ("A security problem: report it privately, through GitHub's private vulnerability "
            f"reporting on {repo} (Security, then \"Report a vulnerability\") or to {CONTACT}, "
            "not in a public issue.")]
    if NOTICE_LIST:
        out.append(f"Notices of releases and security fixes, opt-in: {NOTICE_LIST}.")
    if PAYMENT_LINK:
        out.append(f"Paid help on your own cases (a Sprint): {PAYMENT_LINK}, or write to "
                   f"{CONTACT}.")
    else:
        out.append(f"Paid help on your own cases: write to {CONTACT}.")
    return out


def render_text(doc: dict | None = None) -> str:
    return "\n".join(sentences(doc)) + "\n\n" + "\n".join(reach_sentences()) + "\n"


def render_markdown(doc: dict | None = None) -> str:
    """For a CI job summary (GATE-7): a heading and one bullet per fact, then the reach."""
    doc = doc or error_rates()
    return ("### Error rate\n\n" + "\n".join(f"- {s}" for s in sentences(doc)) + "\n\n"
            "### Reach\n\n" + "\n".join(f"- {s}" for s in reach_sentences()) + "\n")


def footer(doc: dict | None = None) -> str:
    """The rates, then the reach, as plain text for the HTML report's footer."""
    return "Error rate. " + " ".join(sentences(doc)) + " " + " ".join(reach_sentences())
