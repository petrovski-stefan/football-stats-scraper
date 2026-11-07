"""`analysis/methods/shin.py`: Shin's probabilities and z per match, and the scored frame."""

import math
from dataclasses import astuple

import numpy as np
import pandas as pd
import pytest

from analysis.methods import shin


def test_implied_sum_adds_the_inverse_prices_and_needs_them_all() -> None:
    prices_df = pd.DataFrame({"over": [2.0, 2.0], "under": [4.0, math.nan]})

    implied = shin.implied_sum(prices_df)

    assert implied.iloc[0] == pytest.approx(0.75)
    assert math.isnan(implied.iloc[1])


def test_margin_is_the_sum_of_the_inverse_prices_minus_one() -> None:
    prices_df = pd.DataFrame({"over": [2.0, 1.9, 2.0], "under": [2.0, 1.9, math.nan]})

    margins = shin.margin(prices_df)

    assert margins.tolist()[:2] == pytest.approx([0.0, 2 / 1.9 - 1])
    assert math.isnan(margins.iloc[2])


def test_probabilities_sum_to_one_and_the_insider_share_is_not_negative() -> None:
    result = shin.shin_row(1.5, 4.0, 6.0)
    assert result.p_home + result.p_draw + result.p_away == pytest.approx(1.0)
    assert result.insider_share >= 0


def test_equal_prices_give_equal_probabilities() -> None:
    result = shin.shin_row(2.7, 2.7, 2.7)
    assert [result.p_home, result.p_draw, result.p_away] == pytest.approx([1 / 3, 1 / 3, 1 / 3])


def test_a_missing_price_gives_nan() -> None:
    assert all(math.isnan(value) for value in astuple(shin.shin_row(1.5, math.nan, 6.0)))


def test_shin_frame_keeps_the_index(toy_matches_df: pd.DataFrame) -> None:
    reindexed_df = toy_matches_df.set_index(pd.Index([10, 20, 30, 40, 50]))
    shin_df = shin.shin_frame(reindexed_df)
    assert shin_df.index.tolist() == [10, 20, 30, 40, 50]
    assert shin_df.columns.tolist() == [*shin.PROBABILITIES, "shin_z"]


def test_scored_drops_unpriced_matches_and_defines_the_gain(toy_matches_df: pd.DataFrame) -> None:
    scored_df = shin.scored(toy_matches_df)
    assert scored_df["match_id"].tolist() == ["m1", "m2", "m3", "m4"]
    assert scored_df["cluster"].tolist() == ["1 2024", "1 2025", "2 2024-2025", "2 2025-2026"]
    assert shin.sum_error(scored_df) < 1e-9

    # A home win, a draw and two away wins: each score reads the chance of what happened. The
    # two away wins include a long shot, where Shin's gain is below 0.
    for position, outcome in enumerate((0, 1, 2, 2)):
        row = scored_df.iloc[position]
        proportional = row[shin.PROPORTIONAL].to_numpy(dtype=float)
        shin_chances = row[shin.PROBABILITIES].to_numpy(dtype=float)
        hit = np.eye(3)[outcome]

        assert row["ll_gain"] == pytest.approx(
            math.log(shin_chances[outcome]) - math.log(proportional[outcome])
        ), position
        assert row["brier_gain"] == pytest.approx(
            ((proportional - hit) ** 2).sum() - ((shin_chances - hit) ** 2).sum()
        ), position


def test_outcome_rows_give_each_match_three_sides_and_one_hit(toy_matches_df: pd.DataFrame) -> None:
    scored_df = shin.scored(toy_matches_df)
    outcome_rows_df = shin.outcome_rows(scored_df)

    assert len(outcome_rows_df) == 3 * len(scored_df)
    assert outcome_rows_df["side"].tolist() == ["home"] * 4 + ["draw"] * 4 + ["away"] * 4
    assert int(outcome_rows_df["hit"].sum()) == len(scored_df)
    assert outcome_rows_df["price"].tolist()[:4] == scored_df[shin.ODDS[0]].tolist()
    assert outcome_rows_df["cluster"].tolist()[:4] == scored_df["cluster"].tolist()
