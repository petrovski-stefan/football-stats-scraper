"""`features/goals.py`: a history match's goals from the subject team's view."""

import math
from pathlib import Path

import pandas as pd

from features import goals
from features.goals import GOALLESS, LATE_MINUTE, StoredGoal

_MATCH_ID = "7"
_LATE = StoredGoal(LATE_MINUTE, 0, "away")
_JUST_BEFORE_LATE = StoredGoal(LATE_MINUTE - 1, 0, "away")
_STOPPAGE = StoredGoal(45, 3, "home")


def _detail(*, is_home: bool | None, score: tuple[int, int]) -> pd.DataFrame:
    """One fixture with one history match in the home section; `is_home` None: venue unknown."""

    return pd.DataFrame(
        {
            "home_last1_match_id": [_MATCH_ID],
            "home_last1_is_home": [is_home],
            "home_last1_ft_home_goals": [score[0]],
            "home_last1_ft_away_goals": [score[1]],
        }
    )


def test_a_subject_at_home_scores_the_home_goals() -> None:
    store = {_MATCH_ID: [_JUST_BEFORE_LATE, _STOPPAGE, _LATE]}

    row = goals.build(_detail(is_home=True, score=(1, 2)), store).iloc[0]

    expected = f"{LATE_MINUTE - 1}GA;45+3GF;{LATE_MINUTE}GA"
    assert row["home_last1_goal_timeline"] == expected
    assert row["home_goals_seen"] == 3
    assert row["home_goal_minute_avg"] == 45
    assert row["home_late_goal_rate"] == 0
    assert row["home_late_conceded_rate"] == 0.5  # at the cut-off, not one minute before it


def test_a_subject_away_from_home_scores_the_away_goals() -> None:
    store = {_MATCH_ID: [_STOPPAGE, _LATE]}

    row = goals.build(_detail(is_home=False, score=(1, 1)), store).iloc[0]

    assert row["home_last1_goal_timeline"] == f"45+3GA;{LATE_MINUTE}GF"
    assert row["home_late_goal_rate"] == 1


def test_goals_that_miss_the_stored_score_are_unusable() -> None:
    store = {_MATCH_ID: [_STOPPAGE]}

    row = goals.build(_detail(is_home=True, score=(4, 0)), store).iloc[0]

    assert row["home_last1_goal_timeline"] == ""
    assert row["home_goals_seen"] == 0
    assert math.isnan(row["home_late_goal_rate"])


def test_a_usable_match_without_goals_differs_from_an_unusable_one() -> None:
    detail_df = _detail(is_home=True, score=(0, 0))

    goalless = goals.build(detail_df, {_MATCH_ID: []}).iloc[0]
    not_scraped = goals.build(detail_df, {}).iloc[0]

    assert goalless["home_last1_goal_timeline"] == GOALLESS
    assert not_scraped["home_last1_goal_timeline"] == ""


def test_a_match_with_an_unknown_venue_is_unusable() -> None:
    store = {_MATCH_ID: [_STOPPAGE]}

    row = goals.build(_detail(is_home=None, score=(1, 0)), store).iloc[0]

    assert row["home_last1_goal_timeline"] == ""


def test_timeline_names_are_columns_that_build_gives() -> None:
    built_df = goals.build(_detail(is_home=True, score=(0, 0)), {})

    assert set(goals.timeline_names()) <= set(built_df.columns)
    assert set(goals.feature_names()) <= set(built_df.columns)


def test_load_store_keeps_each_goal_under_its_match_as_text(tmp_path: Path) -> None:
    path = tmp_path / "goals.csv"
    path.write_text("match_id,minute,stoppage,side\n7,45,3,home\n7,80,0,away\n", encoding="utf-8")

    store = goals.load_store(str(path))

    assert store == {"7": [StoredGoal(45, 3, "home"), StoredGoal(80, 0, "away")]}
