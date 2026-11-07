"""`features/engine.py`: the position of a match within its round, and a team's congestion.

Both are pure bookkeeping on kickoff times; the rest of the module builds the study's features
and is covered by its own `--self-check`.
"""

import math
from datetime import timedelta

import pandas as pd

from domain.scope import FRIENDLY_MARKER
from features.engine import CONGESTION_DAYS, congestion, round_position


def test_congestion_counts_to_the_cut_off_and_leaves_an_unknown_history_blank() -> None:
    kickoff = pd.Timestamp("2026-01-31 15:00")
    at_cut_off = kickoff - timedelta(days=CONGESTION_DAYS)
    just_past = at_cut_off - timedelta(days=1)
    matches_df = pd.DataFrame(
        {
            "date": [kickoff] * 4,
            "home_last1_date": [at_cut_off, just_past, at_cut_off, None],
            "home_last1_league": ["Test", "Test", f"Test {FRIENDLY_MARKER}", None],
        }
    )

    played, days_since = congestion(matches_df, "home")

    assert played.tolist()[:3] == [1.0, 0.0, 0.0]
    assert days_since.tolist()[:3] == [CONGESTION_DAYS, CONGESTION_DAYS + 1, CONGESTION_DAYS]
    assert math.isnan(played.iloc[3])
    assert math.isnan(days_since.iloc[3])


def test_round_position_handles_shared_kickoffs_and_stages() -> None:
    matches_df = pd.DataFrame(
        {
            "league_name": ["test_league"] * 5,
            "season": ["2025-2026"] * 5,
            "stage": ["A", "A", "A", "A", "B"],
            "round": [1, 1, 1, 1, 1],
            "date": [
                "2026-01-03 15:00",
                "2026-01-03 15:00",
                "2026-01-03 17:30",
                "2026-01-03 20:00",
                "2026-01-03 15:00",  # stage B's round 1 is a different round
            ],
        }
    )

    position_df = round_position(matches_df)

    assert position_df["earlier"].tolist() == [0, 0, 2, 3, 0]
    assert position_df["later"].tolist() == [2, 2, 1, 0, 0]
    assert position_df["slot"].tolist() == [1, 1, 2, 3, 1]
    assert position_df["slots"].tolist() == [3, 3, 3, 3, 1]
