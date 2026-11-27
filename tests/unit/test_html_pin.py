"""A lock on today's HTML report (T-VREPORT-1, §6): `html.render_html`'s bytes for three pages
stay as they were at 221b535 while the Validation Report reuses its sections. Kept out of
test_vreport.py, whose tests fail until `courant report` exists: this one passes before and must
pass after (S, 17 Nov 2026). Run with the node's gate G-UNIT-VREPORT. A version bump or a new
certification.json changes these hashes through `about.footer()`; then record them again."""

from __future__ import annotations

import hashlib
from pathlib import Path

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
RENDER_HTML_AT_0_8_0 = {
    "demo case with its inputs":
        "43812971db8e34dc215f911b92b683757ea59f9da328c54020b7ae2aed51b334",
    "cfl_blowup corpus log with its inputs":
        "5e1b85220a5b5df53884c8354b7b752253fd4ab63d9dcb56a96666c8242ad710",
    "demo case with a non-matching spec":
        "415da0a4f3a67bbb4fd883a113e191a4e04dab90701ed9b372de3ae3d6e9884c",
}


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
    assert got == RENDER_HTML_AT_0_8_0
