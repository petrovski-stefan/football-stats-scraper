"""`domain/scope.py`: which referenced history matches are fetched and used.

The friendly marker and the year cutoff are read from `scope.FRIENDLY_MARKER` and
`scope.HISTORY_FROM_YEAR`, not restated here, so these tests check the mechanism and not
the chosen values.
"""

import pytest

from domain import scope

MARKER = scope.FRIENDLY_MARKER
CUTOFF = scope.HISTORY_FROM_YEAR


@pytest.mark.parametrize(
    ("league", "is_friendly_league"),
    [
        (f"Test {MARKER} Cup", True),
        (f"TEST {MARKER.upper()}", True),  # case-insensitive
        ("Test League", False),
        ("", False),
        (None, False),
    ],
)
def test_is_friendly_finds_the_marker_in_any_case(
    league: str | None, is_friendly_league: bool
) -> None:
    assert scope.is_friendly(league) is is_friendly_league


@pytest.mark.parametrize(
    ("date", "year"),
    [
        ("2025-08-09 10:30:00", 2025),
        (" 2025-08-09", 2025),
        ("09/08/2025", None),
        ("", None),
        (None, None),
    ],
)
def test_match_year_reads_a_leading_year_only(date: str | None, year: int | None) -> None:
    assert scope.match_year(date) == year


@pytest.mark.parametrize(
    ("league", "date", "is_usable"),
    [
        ("Test League", f"{CUTOFF}-01-01 15:00:00", True),
        ("Test League", f"{CUTOFF - 1}-12-31 15:00:00", False),
        (f"Test {MARKER}", f"{CUTOFF}-01-01 15:00:00", False),
        # An unreadable date is kept rather than dropped for a formatting reason.
        ("Test League", "not a date", True),
    ],
)
def test_in_scope_drops_friendlies_and_old_matches_but_keeps_unreadable_dates(
    league: str, date: str, is_usable: bool
) -> None:
    assert scope.in_scope(league, date) is is_usable
