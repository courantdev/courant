"""A lock on today's HTML report (T-VREPORT-1, §6): `html.render_html`'s bytes for three pages
stay as they were at 221b535 while the Verification Report reuses its sections. Kept out of
test_vreport.py, whose tests fail until `courant report` exists: this one passes before and must
pass after (S, 17 Nov 2026). Run with the node's gate G-UNIT-VREPORT. A version bump or a new
certification.json changes these hashes through `about.footer()`; then record them again."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "certification" / "corpus"

BLOWUP = CORPUS / "icoFoam_cavity__cfl_blowup"


#: `html.render_html`'s SHA-256 for three pages, first recorded at 221b535 (html.py last changed
#: at d217692), recorded again by T-DEV-VERSION on 47490cc with `__version__` 0.7.2.dev0 (the 0.7.1
#: hashes were 53d1be7b…, fcf4cd28… and 500c8013…), and again in 0.8.0's release preparation
#: (25 Nov 2026): the version moved the verdict's `tool.version` line and `about.footer()`. With
#: `decide.applicability` and `verdict.coverage` opt-in, the default page carries no coverage, so
#: the demo's page is what `checks_as_070` gives at 0.8.0; html.py did not change (with
#: `checks_as_070` and `__version__` 0.7.2.dev0 the first and third pages give 47490cc's hashes
#: again, 5c72a1c6… and ed104a4f…). The third page's draft holds `fingerprint` items
#: (`spec.fingerprint`, promoted) and no numerics items (`spec.baseline`, behind the flag).
#: Recorded again on 27 Nov 2026: RM-01 v12 (fcc18177) wrote 0.8.0's measured error rates into
#: `courant/data/certification.json`, so `about.footer()` states them where it said none were
#: measured for 0.8.0 (the hashes before were 0050ec40…, 18e12a08… and f19ea830…); html.py did
#: not change, and the one line that differs on each page is the footer's.
#: Recorded again on 28 Nov 2026 by T-BUMP-DEV-081, main 0.8.1.dev0 after 0.8.0 (0.8.0's hashes
#: were 43812971…, 5e1b8522… and 415da0a4…): on each page exactly two lines differ from 0.8.0's,
#: the verdict's `tool.version` line and `about.footer()`, which says no rates are measured for
#: the development version and names 0.8.0's as the last measured release's. html.py did not
#: change.
#: Recorded again on 28 Nov 2026 by T-ABOUT-REACH (PUB-7): `about.footer()` now ends with the
#: ways to reach Courant with no account (`about.reach_sentences()`); the hashes before were
#: 966ee4f8…, a0083856… and 3eedf7c9…. On each page exactly one line differs, the footer's;
#: html.py did not change.
#: Recorded again on 29 Nov 2026 by T-ABOUT-REACH's review fixes: the footer's wrong-verdict line
#: names each file a pack holds, spec.json included (the hashes before were 366a655a…, 377cdf72…
#: and 93c98cc4…). Only the footer's line differs; html.py did not change.
#: Recorded again on 4 Dec 2026 for 1.0.0 (f2de0ca0's bump; RM-01 v13 in certification.json,
#: 0e96ed80): the hashes before were f46da0af…, 4a893346… and 0966e955…. On each page exactly
#: two lines differ, the verdict's `tool.version` line and `about.footer()`, which now states
#: 1.0.0's measured error rates; html.py did not change.
#: Recorded again on 7 Dec 2026 by T-ABOUT-RM21 (C10), on 1.0.1 (RM-01 v14 in certification.json):
#: `about.footer()` now states the non-accept rate on healthy runs by study from the packaged
#: supported-versions table only when that table was written for the tree the error rates were
#: measured on, and otherwise says it is not stated (on this tree's packaged files, the latter).
#: The hashes before, b54795bd's, were 4cd64bc3…, 97e48543… and 6f34e551…, reproduced by
#: rendering the three pages with `checks_as_080` in a detached worktree at b54795bd. On each page
#: exactly two lines differ, the verdict's `tool.version` line (1.0.0 to 1.0.1) and
#: `about.footer()`; html.py did not change.
#: Recorded again on 7 Dec 2026 at RELEASE-1.0.1 step 16b, after S's relock and step 16's table
#: (a987925c), written for the re-freeze's tree 9ac6c5f2: the footer now states the healthy-run
#: rates by study (the hashes before were 11eee7e1…, 093c788b… and a949251f…). Against b54795bd's
#: render (4cd64bc3…, 97e48543…, 6f34e551…, reproduced in a detached worktree) exactly two lines
#: differ on each page, the verdict's `tool.version` line and `about.footer()`; html.py did not change.
#: Recorded again on 18 Dec 2026 (fix/suite2-verdict-path), for 1.0.2: b24f6bcc's bump to 1.0.2 and
#: RM-01 v15 in certification.json (2e888554) moved them; the release chain did not record them
#: again. The hashes before, afb9d8cb's, were 43ef0ce0…, 86532192… and 5db46907…, reproduced by
#: rendering the three pages with `checks_as_080` from afb9d8cb's tree; 2e888554's tree gives the
#: hashes below, as eea846bc's does, so T-CRED-REPORT's html.py change (behind next) moves none.
#: On each page exactly two lines differ, the verdict's `tool.version` line (1.0.1 to 1.0.2) and
#: `about.footer()`: 1.0.2's measured error rates (11 Dec 2026), and the healthy-run rates by study
#: "not stated for this build", since the packaged supported-versions table was written for
#: 1.0.1's tree 9ac6c5f2, not 1.0.2's 5cad29da (T-ABOUT-RM21's rule).
#: Recorded again on 20 Dec 2026 at RELEASE-1.1.0 step 15b, after S's relock and the table
#: written at 422fc9d1 for 1.1.0's frozen tree 37670857. The hashes before (2e888554's,
#: 8c744264…, 62c20209…, 3288f375…) are reproduced by rendering the three pages with
#: `checks_as_080` from a detached worktree at 2e888554. On each page exactly two lines differ, the
#: verdict's `tool.version` line (1.0.2 to 1.1.0) and `about.footer()`: 1.1.0's measured error
#: rates (RM-01 v16, 19 Dec 2026) and the healthy-run rates by study, now stated (RM-21 version 2
#: on ESI v2312, v2412, v2506, v2512 and v2606; RM-43 on v2406, measured at 1.0.0); html.py did
#: not change.
RENDER_HTML_AT_1_0_0 = {
    "demo case with its inputs":
        "36d5405aa2e73eea7b9ad1fef938a4392df873651fe7375745b8d9154843f640",
    "cfl_blowup corpus log with its inputs":
        "51fcb621d2f167a2a1da0f758c0547a03a783ea799a281f3964d6a0efa41d343",
    "demo case with a non-matching spec":
        "5958997c74d0143f9ad0f5bfed01b322b96802fdf80092ae9b7cf58d3be53b69",
}


@pytest.mark.usefixtures("checks_as_080")
def test_render_html_is_unchanged_by_the_refactor(tmp_path):
    from courant.data import extract_demo_case
    from courant.spec import draft_spec
    from courant.verify import from_path, verify_inputs, verify_path
    from courant.verify import html as report_html

    pages = {}
    (tmp_path / "a").mkdir()
    demo = extract_demo_case(tmp_path / "a")
    inputs = from_path(demo)
    pages["demo case with its inputs"] = report_html.render_html(verify_inputs(inputs), inputs)
    inputs = from_path(f"{BLOWUP}.log.gz")
    pages["cfl_blowup corpus log with its inputs"] = report_html.render_html(
        verify_inputs(inputs), inputs)
    (tmp_path / "b").mkdir()
    demo = extract_demo_case(tmp_path / "b")
    spec = tmp_path / "b" / "spec.json"
    spec.write_text(draft_spec(demo).to_json())
    tp = demo / "constant/transportProperties"
    tp.write_text(tp.read_text().replace("1e-05", "3e-05"))
    pages["demo case with a non-matching spec"] = report_html.render_html(
        verify_path(demo, spec=spec))
    got = {k: hashlib.sha256(p.encode()).hexdigest() for k, p in pages.items()}
    assert got == RENDER_HTML_AT_1_0_0
