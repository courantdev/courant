"""Synthetic OpenFOAM banners, shared by the tests that read a log's fork and version.

The ESI form is the one the committed v2406 runs print (`certification/corpus/`) with its numbers
changed, the Foundation form the one that fork prints. They lived in `tests/unit/test_forks.py`,
which judges against TST-15's tables and was kept out of the export until those tables were
pinned (T-PUBLIC-TABLE-FIXTURES, 9 Dec 2026); here they import nothing but the standard library,
so a test that only needs a banner is in the public repository (`devtools/public.py`
`classify_tests`).
"""

from __future__ import annotations


def esi(n: str, *, v_prefix: bool = False, build: str | None = None) -> str:
    """An ESI banner, as the committed v2406 runs print it, for release `n` (`2412`)."""
    shown = f"v{n}" if v_prefix else n
    build = build if build is not None else f"_be01ca78-20240625 OPENFOAM={n} version={n}"
    return ("/*---------------------------------------------------------------------------*\\\n"
            "| =========                 |                                                 |\n"
            "| \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox           |\n"
            f"|  \\\\    /   O peration     | Version:  {shown:<38s}|\n"
            "|   \\\\  /    A nd           | Website:  www.openfoam.com                      |\n"
            "|    \\\\/     M anipulation  |                                                 |\n"
            "\\*---------------------------------------------------------------------------*/\n"
            f"Build  : {build}\n"
            'Arch   : "LSB;label=32;scalar=64"\n')


def foundation(n: str, *, build: str | None = None) -> str:
    """A Foundation banner for release `n` (`12`)."""
    build = build if build is not None else f"{n}-0d1dab2ac6e8"
    return ("/*---------------------------------------------------------------------------*\\\n"
            "  =========                 |\n"
            "  \\\\      /  F ield         | OpenFOAM: The Open Source CFD Toolbox\n"
            "   \\\\    /   O peration     | Website:  https://openfoam.org\n"
            f"    \\\\  /    A nd           | Version:  {n}\n"
            "     \\\\/     M anipulation  |\n"
            "\\*---------------------------------------------------------------------------*/\n"
            f"Build  : {build}\n")
