"""The recorder's launcher (T-USAGE-METRICS §4): the real `courant` on a scenario day.

It sets `courant.usage.record._today` to `COURANT_FIXTURE_DAY` (YYYY-MM-DD) and runs
`courant.cli.main.app()`, as `python -m courant.cli.main` does. That is the one seam: every event
is still built, validated, spooled and sent by the shipped code, and only its `day` (and the
`created` and `notice` days of `usage.json`) is the scenario's. The product has no clock variable;
this file is the only place the day is moved, and only `tests/unit/usage_export.py` runs it.
"""

from __future__ import annotations

import os
import sys
from datetime import date

#: The variable that names the scenario day.
DAY = "COURANT_FIXTURE_DAY"


def main() -> None:
    day = os.environ.get(DAY, "")
    try:
        whole = date.fromisoformat(day).isoformat() == day
    except ValueError:
        whole = False
    if not whole:
        raise SystemExit(f"usage_dayed: {DAY}={day!r} is not YYYY-MM-DD")
    from courant.usage import record

    record._today = lambda: day
    sys.argv[0] = "courant"
    from courant.cli.main import app

    app()


if __name__ == "__main__":
    main()
