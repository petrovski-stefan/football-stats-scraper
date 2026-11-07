"""`analysis/methods/yardstick.py`: the fair O/U price, the rate fit and the model's chances."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats as scipy_stats

from analysis.methods import shin, yardstick
from domain.stats import SEVEN_PLUS_GOALS

COARSE = np.round(np.arange(0.1, 4.01, 0.1), 2)


def test_fair_over_at_a_half_line_is_the_poisson_tail() -> None:
    total = np.array([2.5, 3.1])
    assert yardstick.fair_over(total, 2.5) == pytest.approx(scipy_stats.poisson.sf(2, total))


def test_fair_over_at_an_integer_line_leaves_out_the_push() -> None:
    total = np.array([2.4])
    win, loss = scipy_stats.poisson.sf(2, total), scipy_stats.poisson.cdf(1, total)
    assert yardstick.fair_over(total, 2.0) == pytest.approx(win / (win + loss))


def test_fair_over_at_a_quarter_line_splits_the_stake() -> None:
    total = np.array([2.4])
    win = scipy_stats.poisson.sf(2, total) * 2  # over 2.0 and over 2.5 both need 3 goals or more
    loss = scipy_stats.poisson.cdf(1, total) + scipy_stats.poisson.cdf(2, total)
    assert yardstick.fair_over(total, 2.25) == pytest.approx(win / (win + loss))


def test_grid_win_chances_are_valid_and_symmetric() -> None:
    grid = yardstick.build_grid(np.array([0.5, 1.0, 1.5]))
    assert np.all(grid.p_home + grid.p_away < 1.0)
    equal = grid.home == grid.away
    assert grid.p_home[equal] == pytest.approx(grid.p_away[equal])
    away_one = grid.away == 1.0
    assert np.all(np.diff(grid.p_home[away_one]) > 0)


def test_fit_recovers_the_rates_that_made_the_market() -> None:
    grid = yardstick.build_grid(COARSE)
    point = np.flatnonzero((grid.home == 1.4) & (grid.away == 1.0))
    over = yardstick.fair_over(np.array([2.4]), 2.5)

    fit = yardstick.fit_rates(grid, grid.p_home[point], grid.p_away[point], over, np.array([2.5]))

    assert (fit.home[0], fit.away[0]) == pytest.approx((1.4, 1.0))
    assert fit.error[0] == pytest.approx(0.0, abs=1e-12)


def test_equal_rates_give_equal_comeback_chances() -> None:
    implied_df = yardstick.implied(np.array([1.2]), np.array([1.2]), 0.45)
    assert implied_df["m_cb_home"][0] == pytest.approx(implied_df["m_cb_away"][0])
    assert implied_df["m_cb"][0] == pytest.approx(implied_df["m_cb_home"][0] * 2)


def test_a_comeback_needs_a_decisive_half_time() -> None:
    implied_df = yardstick.implied(np.array([0.6, 1.4, 2.5]), np.array([1.8, 1.1, 0.4]), 0.45)
    assert np.all((implied_df["m_cb"] > 0) & (implied_df["m_cb"] < implied_df["m_ht_decisive"]))
    assert np.all(implied_df["m_ht_decisive"] < 1.0)


def test_each_side_behind_at_half_time_adds_up_to_link_one() -> None:
    implied_df = yardstick.implied(np.array([1.8, 0.7]), np.array([0.9, 1.6]), 0.45)
    both = implied_df["m_home_behind"] + implied_df["m_away_behind"]
    assert both.to_numpy() == pytest.approx(implied_df["m_ht_decisive"].to_numpy())

    # The stronger side is behind less often.
    assert implied_df["m_home_behind"][0] < implied_df["m_away_behind"][0]
    assert implied_df["m_home_behind"][1] > implied_df["m_away_behind"][1]


def test_almost_no_first_half_goals_leave_almost_no_comebacks() -> None:
    implied_df = yardstick.implied(np.array([1.5]), np.array([1.2]), 1e-6)
    assert implied_df["m_cb"][0] < 1e-5


def test_score_and_total_chances_follow_the_poisson_formulas() -> None:
    home, away = np.array([1.3]), np.array([0.9])
    implied_df = yardstick.implied(home, away, 0.45)
    assert implied_df["m_00"][0] == pytest.approx(np.exp(-2.2))
    assert implied_df["m_11"][0] == pytest.approx(1.3 * 0.9 * np.exp(-2.2))
    assert implied_df["m_seven"][0] == pytest.approx(
        scipy_stats.poisson.sf(SEVEN_PLUS_GOALS - 1, 2.2)
    )
    assert implied_df["m_goals_1h"][0] == pytest.approx(0.45 * 2.2)


def test_completion_depends_on_who_is_behind_at_half_time() -> None:
    home, away, share = np.full(3, 1.3), np.full(3, 1.1), 0.45
    home_rate_2h, away_rate_2h = 0.55 * 1.3, 0.55 * 1.1
    completion = yardstick.completion_given_ht(home, away, share, np.array([0, -1, 2]))
    assert completion[0] == 0.0
    assert completion[1] == pytest.approx(scipy_stats.skellam.sf(1, home_rate_2h, away_rate_2h))
    assert completion[2] == pytest.approx(scipy_stats.skellam.cdf(-3, home_rate_2h, away_rate_2h))


def test_completions_over_every_half_time_score_add_up_to_the_comeback_chance() -> None:
    home, away, share = 1.3, 1.1, 0.45
    margins = np.arange(-yardstick.MAX_DEFICIT, yardstick.MAX_DEFICIT + 1)
    weights = scipy_stats.skellam.pmf(margins, share * home, share * away)
    completion = yardstick.completion_given_ht(
        np.full(len(margins), home), np.full(len(margins), away), share, margins
    )
    implied_df = yardstick.implied(np.array([home]), np.array([away]), share)

    assert (weights * completion).sum() == pytest.approx(implied_df["m_cb"][0])


def test_a_share_per_match_gives_each_match_the_chances_of_its_own_share() -> None:
    home, away, shares = np.array([1.4, 1.4]), np.array([1.1, 1.1]), np.array([0.40, 0.50])
    implied_df = yardstick.implied(home, away, shares)
    completion = yardstick.completion_given_ht(home, away, shares, np.array([-1, -1]))

    for i, share in enumerate(shares):
        one_home, one_away = home[i : i + 1], away[i : i + 1]
        one_match_df = yardstick.implied(one_home, one_away, float(share))
        assert implied_df.iloc[i].to_numpy() == pytest.approx(one_match_df.iloc[0].to_numpy()), (
            i,
            share,
        )

        single = yardstick.completion_given_ht(one_home, one_away, float(share), np.array([-1]))
        assert completion[i] == pytest.approx(single[0]), (i, share)


def test_a_quarter_line_is_a_line_that_splits_the_stake() -> None:
    lines = np.array([2.25, 2.75, -0.25, 2.5, 2.0, 0.0])

    assert yardstick.is_quarter_line(lines).tolist() == [True, True, True, False, False, False]


def test_result_code_names_the_side_ahead_by_the_margin() -> None:
    assert yardstick.result_code(np.array([2, 0, -1])).tolist() == ["1", "X", "2"]


def test_the_nine_htft_chances_add_up_to_one() -> None:
    htft_cells_df = yardstick.htft_cells(np.array([1.6, 0.9]), np.array([1.0, 1.7]), 0.45)
    assert list(htft_cells_df.columns) == [f"m_{cell}" for cell in yardstick.HTFT]
    assert htft_cells_df.sum(axis=1).to_numpy() == pytest.approx([1.0, 1.0], abs=1e-6)


def test_the_comeback_cells_are_the_comeback_chances() -> None:
    home, away = np.array([1.6, 0.9]), np.array([1.0, 1.7])

    htft_cells_df = yardstick.htft_cells(home, away, 0.45)
    implied_df = yardstick.implied(home, away, 0.45)

    assert htft_cells_df["m_2/1"].to_numpy() == pytest.approx(
        implied_df["m_cb_home"].to_numpy(), abs=1e-7
    )
    assert htft_cells_df["m_1/2"].to_numpy() == pytest.approx(
        implied_df["m_cb_away"].to_numpy(), abs=1e-7
    )


def test_one_share_gives_both_leads_the_same_chance_to_end_level() -> None:
    htft_cells_df = yardstick.htft_cells(np.array([1.9]), np.array([0.8]), 0.45)
    assert htft_cells_df["m_1/X"][0] == pytest.approx(htft_cells_df["m_2/X"][0])


def test_priced_keeps_the_matches_with_both_markets(toy_priced_matches_df: pd.DataFrame) -> None:
    assert yardstick.priced(toy_priced_matches_df)["match_id"].tolist() == ["m1", "m2", "m3", "m4"]


def test_first_half_share_is_one_number(toy_priced_matches_df: pd.DataFrame) -> None:
    assert yardstick.first_half_share(toy_priced_matches_df) == pytest.approx(3 / 8)


def test_match_chances_scores_every_priced_match(toy_priced_matches_df: pd.DataFrame) -> None:
    yardstick_df = yardstick.match_chances(toy_priced_matches_df, yardstick.build_grid(COARSE))

    assert yardstick_df["match_id"].tolist() == ["m1", "m2", "m3", "m4"]
    assert yardstick_df["cluster"].tolist() == ["1 2024", "1 2025", "2 2024-2025", "2 2025-2026"]
    assert yardstick_df["m_goals_1h"].to_numpy() == pytest.approx(
        (2 / 6) * yardstick_df["m_goals"].to_numpy()
    )
    assert yardstick_df.loc[yardstick_df["ht_margin"] == 0, "m_completion"].tolist() == [0.0, 0.0]
    assert yardstick_df["is_comeback"].tolist() == [0.0, 0.0, 0.0, 1.0]

    # The shorter of the two win prices of each toy match marks its favorite.
    assert yardstick_df["favorite_p"].tolist() == pytest.approx(
        [
            shin.shin_row(1.5, 4.0, 6.0).p_home,
            shin.shin_row(2.7, 3.2, 2.6).p_away,
            shin.shin_row(1.25, 6.0, 11.0).p_home,
            shin.shin_row(3.0, 3.3, 2.4).p_away,
        ]
    )
    assert yardstick_df["favorite_is_home"].tolist() == [True, False, True, False]


def test_match_chances_can_remove_the_margin_proportionally(
    toy_priced_matches_df: pd.DataFrame,
) -> None:
    yardstick_df = yardstick.match_chances(
        toy_priced_matches_df, yardstick.build_grid(COARSE), is_proportional=True
    )
    priced_df = yardstick.priced(toy_priced_matches_df)
    assert yardstick_df["shin_p_home"].to_numpy() == pytest.approx(
        priced_df["s2_mkt_p_home"].to_numpy()
    )
