"""The odds yardstick: the goal rates that the opening prices imply, and what they expect.

For each match, the yardstick finds the home and away goal rates of the basic goal model
(independent Poisson counts, `notes/REFERENCE/MARKET_COMEBACKS.md` "The basic goal model")
that best reproduce the market: Shin's home and away probabilities from the opening 1X2
(`methods/shin.py`) and the fair over price at the opening Asian O/U line (stage 2's
`s2_implied_over`). One first-half share, taken from the data, splits each rate into
halves. The four rates then give the model's chances of a comeback, a decisive half-time,
7+ goals, 0-0 and 1-1, and of a completion from the half-time score that happened.

The fit is a nearest neighbor on a grid of rate pairs, one KD-tree per O/U line, in the
space of (home win, away win, fair over) probabilities. Three market numbers meet two
rates, so the fit is a least-squares compromise, and `fit_error` says how far it is.
"""

from dataclasses import dataclass
from itertools import product

import numpy as np
import pandas as pd
from scipy import stats as scipy_stats
from scipy.spatial import cKDTree

from analysis import corpus, stats
from analysis.methods import shin
from domain.stats import SEVEN_PLUS_GOALS, one_x_two

# The grid of goal rates for the fit, chosen on 2026-10-18. The fit error that it gives is in
# `notes/ANALYSIS/SCHEDULE/WHOLE_CORPUS/ALL/ODDS_YARDSTICK.md`.
RATE_STEP = 0.02
MAX_RATE = 6.0
RATES = np.arange(RATE_STEP, MAX_RATE + stats.FLOAT_TOLERANCE, RATE_STEP)
MAX_GOALS = 25  # per team, for the grid's win probabilities; the mass beyond is negligible
MAX_DEFICIT = 11  # half-time deficits summed over for a comeback, chosen on 2026-10-18
OU = ["s1_odds_ou_open_line", "s1_odds_ou_open_over", "s1_odds_ou_open_under"]
MAX_MARGIN = 12  # goal margins summed over in each half for the HT/FT cells, chosen on 2026-10-19
HTFT = tuple(f"{ht_result}/{ft_result}" for ht_result, ft_result in product("1X2", repeat=2))
# Bands of a match's expected goals (the sum of its two rates), for tables by goal level
# (chosen on 2026-10-18).
TOTAL_EDGES = (0.0, 2.2, 2.5, 2.8, 3.1, 3.4, 10.0)


@dataclass(frozen=True)
class Grid:
    """Every pair of rates on the grid, with the model's home and away win chances."""

    home: np.ndarray
    away: np.ndarray
    p_home: np.ndarray
    p_away: np.ndarray


def build_grid(rates: np.ndarray = RATES) -> Grid:
    """The rate pairs and their win chances under independent Poisson goals."""

    home, away = (axis.ravel() for axis in np.meshgrid(rates, rates, indexing="ij"))

    goals = np.arange(MAX_GOALS)
    home_goal_chances = scipy_stats.poisson.pmf(goals[None, :], home[:, None])
    away_goal_chances = scipy_stats.poisson.pmf(goals[None, :], away[:, None])

    # P(the other side scores fewer than k goals), for each k: the cdf one goal behind.
    fewer_away = np.cumsum(away_goal_chances, axis=1) - away_goal_chances
    fewer_home = np.cumsum(home_goal_chances, axis=1) - home_goal_chances

    p_home = (home_goal_chances * fewer_away).sum(axis=1)
    p_away = (away_goal_chances * fewer_home).sum(axis=1)

    return Grid(home, away, p_home, p_away)


def is_quarter_line(lines: np.ndarray) -> np.ndarray:
    """Whether each Asian line is a quarter line (a .25 or .75 line), which splits the stake."""

    return np.asarray(np.round(lines * 4) % 2 == 1)


def fair_over(total: np.ndarray, line: float) -> np.ndarray:
    """The fair over chance W / (W + L) at an Asian goal line, for Poisson goal totals.

    A quarter line (2.25) splits the stake between its two neighbors (2.0 and 2.5). An
    integer line returns the stake when the total equals it, so the push drops out.
    """

    parts = (line - 0.25, line + 0.25) if is_quarter_line(np.array(line)) else (line,)

    win = np.zeros(np.shape(total))
    loss = np.zeros(np.shape(total))
    for part in parts:
        floor = int(np.floor(part + stats.FLOAT_TOLERANCE))
        is_integer = abs(part - round(part)) < stats.FLOAT_TOLERANCE
        win += scipy_stats.poisson.sf(floor, total)
        loss += scipy_stats.poisson.cdf(floor - 1 if is_integer else floor, total)

    return np.asarray(win / (win + loss))


@dataclass(frozen=True)
class RateFit:
    """Per match: the fitted home and away goal rates, and the fit error of `fit_rates`."""

    home: np.ndarray
    away: np.ndarray
    error: np.ndarray


def fit_rates(
    grid: Grid, p_home: np.ndarray, p_away: np.ndarray, over: np.ndarray, lines: np.ndarray
) -> RateFit:
    """Per match, the grid's home and away rates nearest to its three market numbers.

    The fit error is the Euclidean distance, in probability, from (P(home), P(away), fair
    over) of the market to the same three numbers of the model.
    """

    lam_home, lam_away, error = (np.full(len(lines), np.nan) for _ in range(3))
    total = grid.home + grid.away
    for line in np.unique(lines):
        rows = np.flatnonzero(lines == line)
        tree = cKDTree(np.column_stack([grid.p_home, grid.p_away, fair_over(total, float(line))]))
        distance, nearest = tree.query(np.column_stack([p_home[rows], p_away[rows], over[rows]]))

        lam_home[rows] = grid.home[nearest]
        lam_away[rows] = grid.away[nearest]
        error[rows] = distance

    return RateFit(home=lam_home, away=lam_away, error=error)


def implied(
    lam_home: np.ndarray, lam_away: np.ndarray, share: "float | np.ndarray"
) -> pd.DataFrame:
    """The model's chances per match, from the two rates and the first-half share.

    `m_cb_home` sums, over each half-time deficit d of the home team, P(behind by d at HT)
    times P(win the second half by more than d); `m_cb_away` mirrors it.

    Args:
        share: one number for every match, or one per match.
    """

    home_rate_1h, away_rate_1h = share * lam_home, share * lam_away
    home_rate_2h, away_rate_2h = (1 - share) * lam_home, (1 - share) * lam_away

    cb_home = np.zeros(len(lam_home))
    cb_away = np.zeros(len(lam_home))
    for deficit in range(1, MAX_DEFICIT + 1):
        cb_home += scipy_stats.skellam.pmf(
            -deficit, home_rate_1h, away_rate_1h
        ) * scipy_stats.skellam.sf(deficit, home_rate_2h, away_rate_2h)
        cb_away += scipy_stats.skellam.pmf(
            deficit, home_rate_1h, away_rate_1h
        ) * scipy_stats.skellam.cdf(-deficit - 1, home_rate_2h, away_rate_2h)

    total = lam_home + lam_away

    return pd.DataFrame(
        {
            "m_cb_home": cb_home,
            "m_cb_away": cb_away,
            "m_cb": cb_home + cb_away,
            "m_ht_decisive": 1.0 - scipy_stats.skellam.pmf(0, home_rate_1h, away_rate_1h),
            "m_home_behind": scipy_stats.skellam.cdf(-1, home_rate_1h, away_rate_1h),
            "m_away_behind": scipy_stats.skellam.sf(0, home_rate_1h, away_rate_1h),
            "m_seven": scipy_stats.poisson.sf(SEVEN_PLUS_GOALS - 1, total),
            "m_00": np.exp(-total),
            "m_11": lam_home * lam_away * np.exp(-total),
            "m_goals": total,
            "m_goals_1h": share * total,
            "m_goals_2h": (1 - share) * total,
        }
    )


def completion_given_ht(
    lam_home: np.ndarray,
    lam_away: np.ndarray,
    share: "float | np.ndarray",
    ht_margin: np.ndarray,
) -> np.ndarray:
    """The model's chance that the team behind at half-time wins, from that HT score.

    A level half-time gives 0: no team is behind, so no comeback can happen.

    Args:
        share: one number for every match, or one per match.
        ht_margin: home minus away goals at half-time.
    """

    home_rate_2h = (1 - share) * lam_home
    away_rate_2h = (1 - share) * lam_away

    deficit = np.abs(ht_margin)
    home_behind = scipy_stats.skellam.sf(deficit, home_rate_2h, away_rate_2h)
    away_behind = scipy_stats.skellam.cdf(-deficit - 1, home_rate_2h, away_rate_2h)

    return np.select([ht_margin < 0, ht_margin > 0], [home_behind, away_behind], 0.0)


def result_code(margins: np.ndarray) -> np.ndarray:
    """The 1X2 code of each goal margin (home minus away), by `domain/stats.py:one_x_two`."""

    return np.asarray([one_x_two(int(margin), 0) for margin in margins])


def htft_cells(lam_home: np.ndarray, lam_away: np.ndarray, share: float) -> pd.DataFrame:
    """The model's chance of each of the nine HT/FT results per match, column `m_<ht>/<ft>`.

    The half-time margin and the second-half margin are independent Skellam counts; the
    full-time margin is their sum. `m_2/1` is the home comeback and `m_1/2` the away one.
    """

    home_rate_1h, away_rate_1h = share * lam_home, share * lam_away
    home_rate_2h, away_rate_2h = (1 - share) * lam_home, (1 - share) * lam_away

    margins = np.arange(-MAX_MARGIN, MAX_MARGIN + 1)
    second = [scipy_stats.skellam.pmf(k, home_rate_2h, away_rate_2h) for k in margins]

    cells = {name: np.zeros(len(lam_home)) for name in HTFT}
    for ht_margin in margins:
        first = scipy_stats.skellam.pmf(ht_margin, home_rate_1h, away_rate_1h)
        ht_result = one_x_two(int(ht_margin), 0)
        for second_half_margin, chance in zip(margins, second, strict=True):
            ft_result = one_x_two(int(ht_margin + second_half_margin), 0)
            cells[f"{ht_result}/{ft_result}"] += first * chance

    return pd.DataFrame({f"m_{name}": chance for name, chance in cells.items()})


def first_half_share(matches_df: pd.DataFrame) -> float:
    """The share of all goals that came in the first half: one number for every match."""

    return float(matches_df["s2_goals_1h"].sum() / matches_df["s2_total_goals"].sum())


def priced(matches_df: pd.DataFrame) -> pd.DataFrame:
    """The matches that have all three opening 1X2 prices and the opening O/U market."""

    return matches_df.dropna(subset=[*shin.ODDS, *OU])


def match_chances(
    matches_df: pd.DataFrame,
    grid: Grid,
    share: float | None = None,
    *,
    is_proportional: bool = False,
) -> pd.DataFrame:
    """Every match with both opening markets, with its fitted rates and the model's chances.

    Outcomes come along as floats, so an observed count and an expected count add up the
    same way. `cluster` is the league-season.

    Args:
        share: the first-half share; None takes that of the priced matches.
        is_proportional: remove the 1X2 margin proportionally, not by Shin's method.
    """

    priced_df = priced(matches_df)
    if is_proportional:
        probabilities_df = priced_df[shin.PROPORTIONAL].set_axis(shin.PROBABILITIES, axis=1)
    else:
        probabilities_df = shin.shin_frame(priced_df)[shin.PROBABILITIES]

    lines = priced_df["s1_odds_ou_open_line"].to_numpy(dtype=float)
    fit = fit_rates(
        grid,
        probabilities_df["shin_p_home"].to_numpy(dtype=float),
        probabilities_df["shin_p_away"].to_numpy(dtype=float),
        priced_df["s2_implied_over"].to_numpy(dtype=float),
        lines,
    )

    share = first_half_share(priced_df) if share is None else share

    yardstick_df = priced_df[shin.KEYS].copy()
    yardstick_df[shin.PROBABILITIES] = probabilities_df.to_numpy()
    yardstick_df["line"] = lines
    yardstick_df["lam_home"] = fit.home
    yardstick_df["lam_away"] = fit.away
    yardstick_df["fit_error"] = fit.error

    implied_df = implied(fit.home, fit.away, share)
    yardstick_df[implied_df.columns] = implied_df.to_numpy()

    ht_margin = (priced_df["s1_ht_home_goals"] - priced_df["s1_ht_away_goals"]).to_numpy()
    yardstick_df["m_completion"] = completion_given_ht(fit.home, fit.away, share, ht_margin)

    yardstick_df = yardstick_df.join(_outcomes(priced_df, ht_margin))
    yardstick_df["favorite_p"] = yardstick_df[["shin_p_home", "shin_p_away"]].max(axis=1)
    yardstick_df["favorite_is_home"] = yardstick_df["shin_p_home"] >= yardstick_df["shin_p_away"]
    yardstick_df["cluster"] = corpus.league_season_key(priced_df)

    return yardstick_df


def _outcomes(priced_df: pd.DataFrame, ht_margin: np.ndarray) -> pd.DataFrame:
    """The observed side of each comparison, as floats on the priced index."""

    home, away = priced_df["s1_ft_home_goals"], priced_df["s1_ft_away_goals"]
    outcomes_df = pd.DataFrame(
        {
            "is_comeback": priced_df["s2_is_comeback"],
            "is_comeback_home": priced_df["s2_is_comeback_home"],
            "is_comeback_away": priced_df["s2_is_comeback_away"],
            "ht_decisive": priced_df["s2_ht_decisive"],
            "seven": priced_df["s2_total_goals"] >= SEVEN_PLUS_GOALS,
            "is00": (home == 0) & (away == 0),
            "is11": (home == 1) & (away == 1),
            "goals": priced_df["s2_total_goals"],
            "goals_1h": priced_df["s2_goals_1h"],
            "goals_2h": priced_df["s2_goals_2h"],
            "goals_home": home,
            "goals_away": away,
            "goals_home_1h": priced_df["s1_ht_home_goals"],
            "goals_away_1h": priced_df["s1_ht_away_goals"],
        },
        index=priced_df.index,
    ).astype(float)

    outcomes_df["ht_margin"] = ht_margin

    return outcomes_df
