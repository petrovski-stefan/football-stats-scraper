"""Scores, intervals, shrinkage, a heterogeneity test, and the Mantel-Haenszel odds ratio with
the Holm correction, shared by the runners."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import binomtest, chi2, norm

# The 95% interval, a convention: its level, its 2.5% and 97.5% quantiles, and the normal z
# of its upper end.
INTERVAL_LEVEL = 0.95
INTERVAL_LOW = 0.025
INTERVAL_HIGH = 0.975
NORMAL_QUANTILE_95 = float(norm.ppf(INTERVAL_HIGH))

# A log loss keeps each chance this far from 0 and 1, so that log(0) never occurs
# (no measurement on record).
LOG_LOSS_CLIP = 1e-12

# The resamples of a cluster bootstrap, chosen on 2026-10-18.
BOOTSTRAP_DRAWS = 2000

# The seed of every random draw, so that a rerun prints the same numbers (any fixed value works).
SEED = 0

# Two floats closer than this are equal: far below the step of any odds, line or goal count
# (no measurement on record).
FLOAT_TOLERANCE = 1e-9

# The power search of `detectable_tau`: the conventional 80% power at p < 0.05, on 2000
# simulated draws. The bisection starts at 10 times the largest unit's sd and halves the
# bracket 40 times, far finer than any printed digit.
DETECTION_POWER = 0.8
DETECTION_SIGNIFICANCE = 0.05
DETECTION_DRAWS = 2000
SEARCH_CEILING_SDS = 10
BISECTION_STEPS = 40


def log_loss_1x2(probabilities: np.ndarray, outcome: np.ndarray) -> np.ndarray:
    """Per-match log loss of a three-way forecast: minus the log of the result's probability."""

    return np.asarray(-np.log(probabilities[np.arange(len(outcome)), outcome]))


def brier_1x2(probabilities: np.ndarray, outcome: np.ndarray) -> np.ndarray:
    """Per-match Brier score of a three-way forecast: sum of (p - hit)^2, from 0 to 2."""

    hits = np.zeros_like(probabilities)
    hits[np.arange(len(outcome)), outcome] = 1.0

    return np.asarray(((probabilities - hits) ** 2).sum(axis=1))


def wilson_ci(successes: int, trials: int) -> tuple[float, float]:
    """95% Wilson score interval (scipy's), safe at small n and for rare events.

    NaN for no trials: the interval is not known."""

    if trials == 0:
        return (float("nan"), float("nan"))

    interval = binomtest(successes, trials).proportion_ci(
        confidence_level=INTERVAL_LEVEL, method="wilson"
    )

    return float(interval.low), float(interval.high)


def cluster_bootstrap_ci(
    values: "pd.Series[float]",
    clusters: "pd.Series[Any]",
) -> tuple[float, float]:
    """95% interval for the mean of `values`, resampling whole clusters.

    The matches of one league-season share teams and one pricing desk, so they are not
    independent. Resampling league-seasons, not matches, keeps the interval honest.
    """

    counted = values.notna().astype(float)

    return cluster_bootstrap_ratio_ci(values, counted, clusters)


def cluster_bootstrap_ratio_ci(
    numerator: "pd.Series[float]",
    denominator: "pd.Series[float]",
    clusters: "pd.Series[Any]",
) -> tuple[float, float]:
    """95% interval for sum(numerator) / sum(denominator), resampling whole clusters.

    The ratio of an observed count to the count that a model expects (O/E) is one such
    ratio; a mean is another, with a denominator of ones.
    """

    tops = numerator.groupby(clusters).sum().to_numpy()
    bottoms = denominator.groupby(clusters).sum().to_numpy()
    picks = np.random.default_rng(SEED).integers(0, len(tops), size=(BOOTSTRAP_DRAWS, len(tops)))
    ratios = tops[picks].sum(axis=1) / bottoms[picks].sum(axis=1)
    low, high = np.quantile(ratios, [INTERVAL_LOW, INTERVAL_HIGH])

    return float(low), float(high)


def observed_expected(df: pd.DataFrame, observed: str, expected: str) -> dict[str, float]:
    """Observed and expected sums, their ratio (O/E), and its interval over `df["cluster"]`."""

    observed_sum, expected_sum = float(df[observed].sum()), float(df[expected].sum())
    low, high = cluster_bootstrap_ratio_ci(df[observed], df[expected], df["cluster"])

    return {
        "n": float(len(df)),
        "observed": observed_sum,
        "expected": expected_sum,
        "oe": observed_sum / expected_sum,
        "low": low,
        "high": high,
    }


@dataclass(frozen=True)
class Ratio:
    """One row of an observed / expected table: sum(observed) / sum(expected), and its label."""

    observed: str
    expected: str
    label: str


def observed_expected_table(df: pd.DataFrame, rows: tuple[Ratio, ...]) -> pd.DataFrame:
    """One O/E row per `Ratio`."""

    ratio_rows = []
    for row in rows:
        ratio_rows.append(
            {"quantity": row.label, **observed_expected(df, row.observed, row.expected)}
        )

    return pd.DataFrame(ratio_rows)


@dataclass(frozen=True)
class Heterogeneity:
    """Cochran's Q across units, and the between-unit spread it implies."""

    cochran_q: float
    degrees_of_freedom: int
    p_value: float
    tau_squared: float  # between-unit variance, method of moments (DerSimonian-Laird)
    pooled: float  # precision-weighted mean of the units


def heterogeneity(means: "pd.Series[float]", variances: "pd.Series[float]") -> Heterogeneity:
    """One test of "do the units differ beyond noise?", in place of one test per unit."""

    weights = 1.0 / variances
    pooled = float((weights * means).sum() / weights.sum())
    cochran_q = float((weights * (means - pooled) ** 2).sum())

    degrees_of_freedom = len(means) - 1
    scale = float(weights.sum() - (weights**2).sum() / weights.sum())
    tau_squared = max(0.0, (cochran_q - degrees_of_freedom) / scale) if scale > 0 else 0.0

    return Heterogeneity(
        cochran_q=cochran_q,
        degrees_of_freedom=degrees_of_freedom,
        p_value=float(chi2.sf(cochran_q, degrees_of_freedom)),
        tau_squared=tau_squared,
        pooled=pooled,
    )


def detectable_tau(
    variances: "pd.Series[float]",
    draws: int = DETECTION_DRAWS,
    groups: "pd.Series[Any] | None" = None,
) -> float:
    """The between-unit sd that `heterogeneity` finds at p < 0.05 with the power
    `DETECTION_POWER`, by bisection over tau on draws from the normal random-effects model
    (each unit normal around one mean, with its own variance plus tau^2).

    Args:
        groups: a group per unit (such as its league), Q then within each group; None: one group.
    """

    unit_variances = variances.to_numpy(dtype=float)
    weights = 1.0 / unit_variances
    codes = np.zeros(len(unit_variances), dtype=int) if groups is None else pd.factorize(groups)[0]
    member = np.zeros((len(unit_variances), codes.max() + 1))
    member[np.arange(len(unit_variances)), codes] = 1.0

    normal_draws = np.random.default_rng(SEED).standard_normal((draws, len(unit_variances)))
    critical = chi2.isf(DETECTION_SIGNIFICANCE, len(unit_variances) - member.shape[1])

    def found(between_unit_sd: float) -> float:
        """The share of the simulated draws whose Cochran's Q is significant at this spread."""

        simulated = normal_draws * np.sqrt(unit_variances + between_unit_sd**2)
        means = ((simulated * weights) @ member) / (weights @ member)
        cochran_q = (weights * (simulated - means[:, codes]) ** 2).sum(axis=1)

        return float((cochran_q > critical).mean())

    low, high = 0.0, SEARCH_CEILING_SDS * float(np.sqrt(unit_variances.max()))
    for _ in range(BISECTION_STEPS):
        middle = (low + high) / 2
        low, high = (middle, high) if found(middle) < DETECTION_POWER else (low, middle)

    return high


def shrink(
    means: "pd.Series[float]", variances: "pd.Series[float]", heterogeneity: Heterogeneity
) -> "pd.Series[float]":
    """Empirical-Bayes normal shrinkage of each unit's mean toward the pooled mean, the
    continuous form of the Beta-Binomial rule (`notes/REFERENCE/STATS_PRIMER.md` §1): a unit
    keeps tau^2 / (tau^2 + its variance) of its deviation, so none at tau^2 = 0.
    """

    keep = heterogeneity.tau_squared / (heterogeneity.tau_squared + variances)

    return heterogeneity.pooled + keep * (means - heterogeneity.pooled)


@dataclass(frozen=True)
class MantelHaenszel:
    """The odds of an event with a flag against without it, pooled over strata."""

    flagged: int
    flagged_events: int
    rest: int
    rest_events: int
    odds_ratio: float
    low: float  # 95% interval, Robins-Breslow-Greenland
    high: float
    p_value: float  # Cochran-Mantel-Haenszel chi-square, 1 df, no continuity correction
    strata: int  # strata with both a flagged and an unflagged row and both outcomes


def mantel_haenszel(
    flag: "pd.Series[bool]", event: "pd.Series[bool]", stratum: "pd.Series[Any]"
) -> MantelHaenszel:
    """The Mantel-Haenszel odds ratio of `event` for `flag` over the strata, its 95% interval
    and the CMH test, as `notes/ANALYSIS/CLAUDE.md` §6 asks (pool over league-season strata,
    never test per league). A stratum of one row tells nothing and is left out."""

    flagged, hit = flag.to_numpy(dtype=bool), event.to_numpy(dtype=bool)
    cells_df = (
        pd.DataFrame(
            {"a": flagged & hit, "b": flagged & ~hit, "c": ~flagged & hit, "d": ~flagged & ~hit}
        )
        .groupby(stratum.to_numpy())[["a", "b", "c", "d"]]
        .sum()
        .astype(float)
    )

    cells_df = cells_df[cells_df.sum(axis=1) >= 2]
    flagged_hits, flagged_misses, rest_hits, rest_misses = (
        cells_df[column].to_numpy() for column in ("a", "b", "c", "d")
    )

    stratum_size = flagged_hits + flagged_misses + rest_hits + rest_misses
    pooled = _pooled_odds_ratio(flagged_hits, flagged_misses, rest_hits, rest_misses, stratum_size)

    expected = (flagged_hits + flagged_misses) * (flagged_hits + rest_hits) / stratum_size
    variance = (
        (flagged_hits + flagged_misses)
        * (rest_hits + rest_misses)
        * (flagged_hits + rest_hits)
        * (flagged_misses + rest_misses)
        / (stratum_size**2 * (stratum_size - 1))
    )
    total = float(variance.sum())
    statistic = float((flagged_hits.sum() - expected.sum()) ** 2 / total) if total > 0 else 0.0

    return MantelHaenszel(
        flagged=int(flagged.sum()),
        flagged_events=int((flagged & hit).sum()),
        rest=int((~flagged).sum()),
        rest_events=int((~flagged & hit).sum()),
        odds_ratio=pooled.odds_ratio,
        low=pooled.low,
        high=pooled.high,
        p_value=float(chi2.sf(statistic, 1)),
        strata=int((variance > 0).sum()),
    )


@dataclass(frozen=True)
class _PooledOddsRatio:
    """The Mantel-Haenszel odds ratio and its Robins-Breslow-Greenland 95% interval."""

    odds_ratio: float
    low: float
    high: float


def _pooled_odds_ratio(
    flagged_hits: np.ndarray,
    flagged_misses: np.ndarray,
    rest_hits: np.ndarray,
    rest_misses: np.ndarray,
    stratum_size: np.ndarray,
) -> _PooledOddsRatio:
    """The Mantel-Haenszel odds ratio and its Robins-Breslow-Greenland 95% interval; not a
    number where a sum in it is 0."""

    numerator, denominator = (
        flagged_hits * rest_misses / stratum_size,
        flagged_misses * rest_hits / stratum_size,
    )
    together, apart = (
        (flagged_hits + rest_misses) / stratum_size,
        (flagged_misses + rest_hits) / stratum_size,
    )
    numerator_sum, denominator_sum = float(numerator.sum()), float(denominator.sum())

    if denominator_sum <= 0:
        return _PooledOddsRatio(odds_ratio=float("nan"), low=float("nan"), high=float("nan"))
    if numerator_sum <= 0:
        return _PooledOddsRatio(
            odds_ratio=numerator_sum / denominator_sum, low=float("nan"), high=float("nan")
        )

    odds_ratio = numerator_sum / denominator_sum
    variance = (
        float((together * numerator).sum()) / (2 * numerator_sum**2)
        + float((together * denominator + apart * numerator).sum())
        / (2 * numerator_sum * denominator_sum)
        + float((apart * denominator).sum()) / (2 * denominator_sum**2)
    )

    log_odds_ratio, half_width = (
        float(np.log(odds_ratio)),
        NORMAL_QUANTILE_95 * float(np.sqrt(variance)),
    )

    return _PooledOddsRatio(
        odds_ratio=odds_ratio,
        low=float(np.exp(log_odds_ratio - half_width)),
        high=float(np.exp(log_odds_ratio + half_width)),
    )


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm-adjusted p-values, in the order given."""

    order = sorted(range(len(p_values)), key=lambda position: p_values[position])
    adjusted = [0.0] * len(p_values)
    running = 0.0
    for rank, position in enumerate(order):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[position]))
        adjusted[position] = running

    return adjusted
