"""`features/history.py`: reading one cell of a fixture's history blocks, and column names.

The friendly marker and year cutoff come from `domain.scope`, so these tests check the
mechanism and not the chosen values.
"""

import numpy as np
import pandas as pd
import pytest

from domain.scope import FRIENDLY_MARKER, HISTORY_FROM_YEAR
from features import history

PREFIX = "home_last1_"


def _block(**cells: object) -> pd.DataFrame:
    """A one-fixture frame holding a single history block's cells."""

    return pd.DataFrame({f"{PREFIX}{name}": [value] for name, value in cells.items()})


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (2789133.0, "2789133"),  # an id read as float because the column had gaps
        (" Test League ", "Test League"),
        ("  ", None),
        (np.nan, None),
        (None, None),
    ],
)
def test_cell_reads_a_value_as_text_and_a_missing_one_as_none(
    value: object, text: str | None
) -> None:
    assert history.cell(_block(match_id=value), f"{PREFIX}match_id", 0) == text


def test_cell_of_a_missing_column_is_none() -> None:
    assert history.cell(_block(match_id="1"), f"{PREFIX}league", 0) is None


@pytest.mark.parametrize(
    ("value", "home"),
    [(True, True), ("True", True), (1.0, True), (False, False), ("False", False), (np.nan, None)],
)
def test_subject_is_home_reads_any_true_form_and_none_when_missing(
    value: object, home: bool | None
) -> None:
    assert history.subject_is_home(_block(is_home=value), PREFIX, 0) is home


@pytest.mark.parametrize(
    ("side", "is_home", "is_subject"),
    [("home", True, True), ("away", True, False), ("home", False, False), ("away", False, True)],
)
def test_is_subject_follows_the_side_the_subject_played(
    side: str, is_home: bool, is_subject: bool
) -> None:
    assert history.is_subject(side, is_home=is_home) is is_subject


def test_timeline_entry_shows_stoppage_time_only_when_there_is_some() -> None:
    assert history.timeline_entry(18, 0, "GF") == "18GF"
    assert history.timeline_entry(45, 3, "GA") == "45+3GA"


@pytest.mark.parametrize(
    ("league", "date", "key"),
    [
        ("Test League", f"{HISTORY_FROM_YEAR}-03-01 15:00:00", "7"),
        (f"Test {FRIENDLY_MARKER}", f"{HISTORY_FROM_YEAR}-03-01 15:00:00", None),
        ("Test League", f"{HISTORY_FROM_YEAR - 1}-03-01 15:00:00", None),
    ],
)
def test_match_key_is_none_for_a_friendly_or_an_old_match(
    league: str, date: str, key: str | None
) -> None:
    detail_df = _block(match_id=7, league=league, date=date)
    assert history.match_key(detail_df, PREFIX, 0) == key


def test_match_key_without_an_id() -> None:
    assert history.match_key(_block(match_id=None), PREFIX, 0) is None


def test_score_matches_compares_with_the_stored_score_when_there_is_one() -> None:
    detail_df = _block(ft_home_goals=2, ft_away_goals=1)
    assert history.score_matches(detail_df, PREFIX, 0, 2, 1) is True
    assert history.score_matches(detail_df, PREFIX, 0, 1, 1) is False

    # No stored score to check against: treated as usable.
    assert history.score_matches(_block(match_id=7), PREFIX, 0, 0, 0) is True


def test_feature_names_go_section_by_section() -> None:
    assert history.feature_names(["a", "b"]) == [
        "home_a",
        "home_b",
        "away_a",
        "away_b",
        "h2h_a",
        "h2h_b",
    ]


def test_timeline_names_go_section_by_section_then_slot_by_slot() -> None:
    assert history.timeline_names("x", 2) == [
        "home_last1_x",
        "home_last2_x",
        "away_last1_x",
        "away_last2_x",
        "h2h_last1_x",
        "h2h_last2_x",
    ]
