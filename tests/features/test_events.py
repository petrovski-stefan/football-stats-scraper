"""`features/events.py`: a history match's events from the subject team's view, in its score."""

import math
from pathlib import Path

import pandas as pd

from domain.event import RED_CARD, SUBSTITUTION, YELLOW_CARD
from features import events
from features.events import LATE_SUB_MINUTE, UNEVENTFUL, StoredEvent
from features.goals import StoredGoal

_MATCH_ID = "7"
_ONE_HOME_GOAL = {_MATCH_ID: [StoredGoal(30, 0, "home")]}


def _detail(*, is_home: bool | None = True, away_goals: int = 0) -> pd.DataFrame:
    """One fixture with one history match in the home section; the home team scored once.

    `is_home` None: the venue is unknown."""

    return pd.DataFrame(
        {
            "home_last1_match_id": [_MATCH_ID],
            "home_last1_is_home": [is_home],
            "home_last1_ft_home_goals": [1],
            "home_last1_ft_away_goals": [away_goals],
        }
    )


def test_a_yellow_in_the_minute_of_a_goal_counts_in_the_score_before_it() -> None:
    store = {
        _MATCH_ID: [
            StoredEvent(30, 0, YELLOW_CARD, "home"),
            StoredEvent(31, 0, YELLOW_CARD, "home"),
        ]
    }

    row = events.build(_detail(), store, _ONE_HOME_GOAL).iloc[0]

    assert row["home_yellows_for_avg"] == 2
    assert row["home_yellows_while_leading_avg"] == 1


def test_a_score_line_follows_the_minutes_and_not_the_order_of_the_store() -> None:
    store = {_MATCH_ID: [StoredEvent(35, 0, YELLOW_CARD, "home")]}
    out_of_order = {_MATCH_ID: [StoredGoal(40, 0, "away"), StoredGoal(30, 0, "home")]}

    row = events.build(_detail(away_goals=1), store, out_of_order).iloc[0]

    # At 35' the home goal of 30' counts and the away goal of 40' does not yet: the subject leads.
    assert row["home_yellows_while_leading_avg"] == 1


def test_a_subject_away_from_home_owns_the_away_events() -> None:
    store = {_MATCH_ID: [StoredEvent(45, 2, YELLOW_CARD, "home")]}

    row = events.build(_detail(is_home=False), store, _ONE_HOME_GOAL).iloc[0]

    assert row["home_last1_yellow_timeline"] == "45+2A"
    assert row["home_yellows_against_avg"] == 1


def test_a_score_that_is_unknown_leaves_only_the_leading_rate_blank() -> None:
    store = {_MATCH_ID: [StoredEvent(31, 0, YELLOW_CARD, "home")]}
    missing_a_goal = {_MATCH_ID: [StoredGoal(30, 0, "home"), StoredGoal(40, 0, "home")]}

    for goal_store in ({}, missing_a_goal):
        row = events.build(_detail(), store, goal_store).iloc[0]

        assert math.isnan(row["home_yellows_while_leading_avg"]), goal_store
        assert row["home_yellows_for_avg"] == 1, goal_store


def test_each_event_kind_has_its_own_timeline() -> None:
    store = {_MATCH_ID: [StoredEvent(60, 0, SUBSTITUTION, "home")]}

    row = events.build(_detail(), store, {}).iloc[0]

    assert row["home_last1_sub_timeline"] == "60F"
    assert row["home_last1_yellow_timeline"] == UNEVENTFUL
    assert row["home_reds_for_rate"] == 0


def test_a_match_without_usable_events_has_empty_timelines_and_blank_rates() -> None:
    row = events.build(_detail(), {}, {}).iloc[0]

    assert row["home_last1_sub_timeline"] == ""
    assert math.isnan(row["home_yellows_for_avg"])


def test_substitution_rates_read_the_cut_off_and_the_first_one_of_each_match() -> None:
    store = {
        _MATCH_ID: [
            StoredEvent(LATE_SUB_MINUTE - 1, 0, SUBSTITUTION, "home"),
            StoredEvent(LATE_SUB_MINUTE, 0, SUBSTITUTION, "home"),
            StoredEvent(1, 0, SUBSTITUTION, "away"),
        ]
    }

    row = events.build(_detail(), store, {}).iloc[0]

    assert row["home_subs_for_avg"] == 2
    assert row["home_first_sub_minute_avg"] == LATE_SUB_MINUTE - 1
    assert row["home_late_sub_rate"] == 0.5


def test_red_cards_are_the_share_of_matches_with_one() -> None:
    store = {
        _MATCH_ID: [StoredEvent(10, 0, RED_CARD, "home"), StoredEvent(20, 0, RED_CARD, "home")]
    }

    row = events.build(_detail(), store, {}).iloc[0]

    assert row["home_reds_for_rate"] == 1


def test_a_match_with_an_unknown_venue_is_unusable() -> None:
    store = {_MATCH_ID: [StoredEvent(60, 0, SUBSTITUTION, "home")]}

    row = events.build(_detail(is_home=None), store, {}).iloc[0]

    assert row["home_last1_sub_timeline"] == ""


def test_timeline_names_are_columns_that_build_gives() -> None:
    built_df = events.build(_detail(), {}, {})

    assert set(events.timeline_names()) <= set(built_df.columns)
    assert set(events.feature_names()) <= set(built_df.columns)


def test_load_store_keeps_each_event_under_its_match_as_text(tmp_path: Path) -> None:
    path = tmp_path / "events.csv"
    path.write_text(
        f"match_id,minute,stoppage,kind,side\n7,45,2,{RED_CARD},away\n", encoding="utf-8"
    )

    store = events.load_store(str(path))

    assert store == {"7": [StoredEvent(45, 2, RED_CARD, "away")]}
