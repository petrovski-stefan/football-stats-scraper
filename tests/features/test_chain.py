"""`features/chain.py`: the trailing states of half-time scores, and the floor of the F11 curve."""

import numpy as np
import pandas as pd

from features.chain import MIN_TRAILER_ODDS, f11_completion, trailing_states


def _matrix() -> pd.DataFrame:
    """Four matches: home comes back, away comes back from two, a lead holds, a 0-0 half-time."""

    return pd.DataFrame(
        {
            "match_id": ["home_back", "away_back", "no_comeback", "level"],
            "split": ["dev"] * 4,
            "ht_home_goals": [0, 2, 1, 0],
            "ht_away_goals": [1, 0, 0, 0],
            "ft_home_goals": [2, 2, 1, 1],
            "ft_away_goals": [1, 3, 1, 0],
            "close_odds_home": [2.0, 3.0, 4.0, 5.0],
            "close_odds_away": [6.0, 7.0, 8.0, 9.0],
        }
    )


def test_trailing_states_keep_a_decisive_half_time_from_the_trailers_side() -> None:
    trailing_df = trailing_states(_matrix())

    assert trailing_df["match_id"].tolist() == ["home_back", "away_back", "no_comeback"]
    assert trailing_df["deficit"].tolist() == [1.0, 2.0, 1.0]
    assert trailing_df["trailer_is_home"].tolist() == [1.0, 0.0, 0.0]
    assert trailing_df["trailer_odds"].tolist() == [2.0, 7.0, 8.0]
    assert trailing_df["completed"].tolist() == [1.0, 1.0, 0.0]


def test_f11_completion_treats_a_price_under_the_floor_as_the_floor() -> None:
    prices = np.array([MIN_TRAILER_ODDS, MIN_TRAILER_ODDS / 2])

    completion = f11_completion(prices, np.ones(2), np.zeros(2))

    assert completion[0] == completion[1]
