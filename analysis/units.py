"""One quantity per unit (a league, later a team), and one test across the units.

A unit's value is sum(numerator) / sum(denominator) over its matches: a rate, a mean per
match, an O/E or a share. Its variance is the one it would have if every unit had the pooled
value (`match_variance`), times the dispersion of the matches (`dispersion`). Then one
heterogeneity test across the units, shrunk unit values, the luck line and the agreement of
the two season cohorts, as `notes/ANALYSIS/CLAUDE.md` §5, rule 1 asks. `level_row` gives the
test of the parts of a unit (its seasons, its teams or its rounds) as one row, with its p
from shuffles of the parts inside their units and its spread as a share of a match's
variance.
"""

from dataclasses import dataclass, replace
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import chi2, spearmanr

from analysis import stats

LUCK_DRAWS = 2000  # the draws of the luck line, chosen on 2026-10-19
NULL_Q_DRAWS = 100  # the draws of `null_q`, chosen on 2026-10-19
NULL_DRAWS = 200  # the shuffles of `level_row` (`permuted_qs`), chosen on 2026-10-19


@dataclass(frozen=True)
class Quantity:
    """A unit's value is sum(observed) / sum(expected) over its matches. The kind is the
    variance model of one match (`match_variance`): "event", "count" or "share"."""

    observed: str
    expected: str
    label: str
    kind: str


def match_variance(
    kind: str, value: "float | pd.Series[float]", expected: "pd.Series[float]"
) -> "pd.Series[float]":
    """One match's variance of its observed value if its unit has the given value: "count" is
    a Poisson count (goals), "event" a 0/1 with the chance value x expected, and "share" a
    binomial over the match's goals (in `expected`), each in the first half with chance `value`.
    """

    if kind == "count":
        return value * expected
    if kind == "event":
        return value * expected * (1 - value * expected)
    if kind == "share":
        return value * (1 - value) * expected
    raise ValueError(f"unknown kind {kind!r}")


def dispersion(df: pd.DataFrame, unit: str, quantity: Quantity) -> float:
    """How far the matches spread around their unit's value, against what the kind says.

    The squared residuals around each unit's own value, summed, over the summed variance
    that the kind gives at that value. 1 means that the kind's variance fits the matches.
    """

    observed, expected = quantity.observed, quantity.expected
    sums_df = df.groupby(unit)[[observed, expected]].transform("sum")
    own = sums_df[observed] / sums_df[expected]
    residual = df[observed] - own * df[expected]

    return float((residual**2).sum() / match_variance(quantity.kind, own, df[expected]).sum())


def unit_values(
    df: pd.DataFrame,
    unit: str,
    quantity: Quantity,
    dispersion_factor: float = 1.0,
    within: str | None = None,
) -> pd.DataFrame:
    """Per unit: the two sums, their ratio (`value`), and its variance if all were equal: the
    variance under one pooled value, sum(observed) / sum(expected) over all matches, times
    the `dispersion_factor`.

    Args:
        within: a group column (such as a team's league) whose pooled value each match takes.
    """

    observed, expected = quantity.observed, quantity.expected
    if within is None:
        null: float | pd.Series[float] = float(df[observed].sum() / df[expected].sum())
    else:
        sums_df = df.groupby(within)[[observed, expected]].transform("sum")
        null = sums_df[observed] / sums_df[expected]

    parts_df = pd.DataFrame(
        {
            "observed": df[observed],
            "expected": df[expected],
            "variance": dispersion_factor * match_variance(quantity.kind, null, df[expected]),
        }
    )

    unit_values_df = parts_df.groupby(df[unit]).sum()
    unit_values_df["value"] = unit_values_df["observed"] / unit_values_df["expected"]
    unit_values_df["variance"] = unit_values_df["variance"] / unit_values_df["expected"] ** 2

    return unit_values_df


@dataclass(frozen=True)
class Across:
    """One test across the units, with the unit values it read."""

    unit_values_df: pd.DataFrame  # per unit: the sums, value, variance and shrunk value
    heterogeneity: stats.Heterogeneity
    dispersion_factor: float


def tested(df: pd.DataFrame, unit: str, quantity: Quantity) -> Across:
    """The unit values with their shrunk values, the one test, and the dispersion used."""

    dispersion_factor = dispersion(df, unit, quantity)
    unit_values_df = unit_values(df, unit, quantity, dispersion_factor)
    heterogeneity = stats.heterogeneity(unit_values_df["value"], unit_values_df["variance"])
    unit_values_df["shrunk"] = stats.shrink(
        unit_values_df["value"], unit_values_df["variance"], heterogeneity
    )

    return Across(
        unit_values_df=unit_values_df,
        heterogeneity=heterogeneity,
        dispersion_factor=dispersion_factor,
    )


def luck_line(
    expected: "pd.Series[float]",
    pooled: "float | np.ndarray",
    draws: int = LUCK_DRAWS,
    seed: int = 0,
) -> tuple[float, float]:
    """The lowest and highest unit value if every unit had `pooled` (one value, or one per
    unit, such as the value of its league): medians of Poisson draws."""

    means = pooled * expected.to_numpy(dtype=float)
    counts = np.random.default_rng(seed).poisson(means, size=(draws, len(means)))
    ratios = counts / expected.to_numpy(dtype=float)

    return float(np.median(ratios.min(axis=1))), float(np.median(ratios.max(axis=1)))


def cohort_values(
    df: pd.DataFrame, unit: str, observed: str, expected: str, against: str | None = None
) -> pd.DataFrame:
    """The unit values of each season cohort, one column per cohort, for the units in both.

    With `against` (such as the league of a team), each value is taken relative to the value
    of its `against` group in the same cohort.
    """

    sums_df = df.groupby([unit, "season_cohort"])[[observed, expected]].sum()
    ratios = sums_df[observed] / sums_df[expected]

    if against is not None:
        group_sums_df = df.groupby([against, "season_cohort"])[[observed, expected]].sum()
        group_values = group_sums_df[observed] / group_sums_df[expected]
        owner = df.groupby(unit)[against].first()
        units, cohorts = ratios.index.get_level_values(0), ratios.index.get_level_values(1)
        keys = list(zip(owner.loc[units], cohorts, strict=True))
        ratios = ratios - group_values.loc[keys].to_numpy()

    return ratios.unstack().dropna()


def cohort_agreement(
    df: pd.DataFrame, unit: str, observed: str, expected: str
) -> tuple[float, int]:
    """Spearman correlation of the unit values between the two season cohorts, and its n."""

    cohort_values_df = cohort_values(df, unit, observed, expected)

    return float(
        cohort_values_df.iloc[:, 0].corr(cohort_values_df.iloc[:, 1], method="spearman")
    ), len(cohort_values_df)


@dataclass(frozen=True)
class Repeat:
    """The repeat test: Spearman's r between the two season cohorts, its n, and the p of r = 0."""

    correlation: float
    count: int
    p_value: float


def repeat_test(df: pd.DataFrame, unit: str, observed: str, expected: str, against: str) -> Repeat:
    """The repeat test: does a unit's value in one season cohort predict its value in the
    other, both relative to its `against` group?"""

    cohort_values_df = cohort_values(df, unit, observed, expected, against)
    result = spearmanr(cohort_values_df.iloc[:, 0], cohort_values_df.iloc[:, 1])

    return Repeat(
        correlation=float(result.statistic),
        count=len(cohort_values_df),
        p_value=float(result.pvalue),
    )


def summary_row(
    df: pd.DataFrame, unit: str, quantity: Quantity, *, has_luck_line: bool = False
) -> tuple[dict[str, float | str], pd.DataFrame]:
    """One quantity's test as a row of the summary, and its unit values. The luck line uses
    Poisson draws, so ask for it only for counts and rare events."""

    across = tested(df, unit, quantity)
    unit_values_df = across.unit_values_df
    heterogeneity = across.heterogeneity

    pooled = float(unit_values_df["observed"].sum() / unit_values_df["expected"].sum())
    low, high = luck_line(unit_values_df["expected"], pooled) if has_luck_line else (np.nan, np.nan)
    cohort_correlation, cohort_count = cohort_agreement(
        df, unit, quantity.observed, quantity.expected
    )
    between_unit_sd = heterogeneity.tau_squared**0.5
    found = stats.detectable_tau(unit_values_df["variance"])

    row: dict[str, float | str] = {
        "quantity": quantity.label,
        "pooled": pooled,
        "dispersion": across.dispersion_factor,
        "Q": heterogeneity.cochran_q,
        "p": f"{heterogeneity.p_value:.3g}",
        "tau": between_unit_sd,
        "tau/pooled": between_unit_sd / pooled,
        "found 80%": found,
        "found/pooled": found / pooled,
        "raw min": float(unit_values_df["value"].min()),
        "raw max": float(unit_values_df["value"].max()),
        "luck min": low,
        "luck max": high,
        "shrunk min": float(unit_values_df["shrunk"].min()),
        "shrunk median": float(unit_values_df["shrunk"].median()),
        "shrunk max": float(unit_values_df["shrunk"].max()),
        "cohorts r": cohort_correlation,
        "cohorts n": float(cohort_count),
    }

    return row, unit_values_df


@dataclass(frozen=True)
class Within:
    """One test of the parts of each unit around the unit's own value, pooled over the units."""

    part_values_df: pd.DataFrame  # per part: the sums, value, variance, owner, owner_mean, shrunk
    cochran_q: float
    degrees_of_freedom: int
    p_value: float
    tau_squared: float  # the variance of the parts inside a unit, pooled over the units
    scale: float  # tau^2 = (Q - df) / scale, the method of moments (DerSimonian-Laird)


def within_tested(df: pd.DataFrame, unit: str, part: str, quantity: Quantity) -> Within:
    """Do the parts of a unit (its seasons, or its teams) differ by more than noise?

    Each unit's Cochran's Q of its parts around their precision-weighted mean, summed over
    the units, on the summed degrees of freedom; a part's variance uses its unit's value.

    Returns:
        The test, tau^2 from the summed Q (DerSimonian-Laird), and each part shrunk toward
        the mean of its unit.
    """

    dispersion_factor = dispersion(df, part, quantity)
    part_values_df = unit_values(df, part, quantity, dispersion_factor, within=unit)
    part_values_df["owner"] = df.groupby(part)[unit].first()

    # A part that expects nothing, or of a unit with no events, tells nothing: it leaves the
    # test, with its degree of freedom.
    part_values_df = part_values_df[
        (part_values_df["expected"] > 0) & (part_values_df["variance"] > 0)
    ].copy()

    weights = 1.0 / part_values_df["variance"]
    by_owner = part_values_df["owner"]
    weight_sums = weights.groupby(by_owner).transform("sum")
    part_values_df["owner_mean"] = (weights * part_values_df["value"]).groupby(by_owner).transform(
        "sum"
    ) / (weight_sums)

    cochran_q = float(
        (weights * (part_values_df["value"] - part_values_df["owner_mean"]) ** 2).sum()
    )
    degrees_of_freedom = len(part_values_df) - by_owner.nunique()
    scale = float(weights.sum() - (weights**2 / weight_sums).sum())
    tau_squared = max(0.0, (cochran_q - degrees_of_freedom) / scale) if scale > 0 else 0.0

    keep = tau_squared / (tau_squared + part_values_df["variance"])
    part_values_df["shrunk"] = part_values_df["owner_mean"] + keep * (
        part_values_df["value"] - part_values_df["owner_mean"]
    )

    return Within(
        part_values_df=part_values_df,
        cochran_q=cochran_q,
        degrees_of_freedom=degrees_of_freedom,
        p_value=float(chi2.sf(cochran_q, degrees_of_freedom)),
        tau_squared=tau_squared,
        scale=scale,
    )


def within_row(
    df: pd.DataFrame, unit: str, part: str, quantity: Quantity
) -> tuple[dict[str, float | str], Within]:
    """One quantity's test of the parts around their unit (`within_tested`) as a row of a
    summary, and its result: the spread that the test finds at 80%, the median share that a
    part keeps after shrinkage, and the repeat test of the parts against their unit."""

    tested = within_tested(df, unit, part, quantity)
    repeat = repeat_test(df, part, quantity.observed, quantity.expected, unit)

    part_values_df = tested.part_values_df
    pooled = float(part_values_df["observed"].sum() / part_values_df["expected"].sum())
    against = part_values_df["shrunk"] - part_values_df["owner_mean"]
    keep = tested.tau_squared / (tested.tau_squared + part_values_df["variance"])
    found = stats.detectable_tau(part_values_df["variance"], groups=part_values_df["owner"])

    row: dict[str, float | str] = {
        "quantity": quantity.label,
        "pooled": pooled,
        "Q": tested.cochran_q,
        "df": float(tested.degrees_of_freedom),
        "p": f"{tested.p_value:.3g}",
        "tau": tested.tau_squared**0.5,
        "tau/pooled": tested.tau_squared**0.5 / pooled,
        "found 80%": found,
        "found/pooled": found / pooled,
        "keep median": float(keep.median()),
        "shrunk - league min": float(against.min()),
        "shrunk - league max": float(against.max()),
        "repeat r": repeat.correlation,
        "repeat n": float(repeat.count),
        "repeat p": f"{repeat.p_value:.3g}",
    }

    return row, tested


def within_luck_row(label: str, result: Within) -> dict[str, float | str]:
    """How far the raw part values reach, and how far they would reach by luck alone if every
    part had the value of its unit."""

    part_values_df = result.part_values_df
    low, high = luck_line(part_values_df["expected"], part_values_df["owner_mean"].to_numpy())

    return {
        "quantity": label,
        "events, median": float(part_values_df["observed"].median()),
        "raw min": float(part_values_df["value"].min()),
        "raw max": float(part_values_df["value"].max()),
        "luck min": low,
        "luck max": high,
    }


def null_q(
    df: pd.DataFrame,
    unit: str,
    part: str,
    quantity: Quantity,
    draws: int = NULL_Q_DRAWS,
    seed: int = 0,
) -> tuple[float, float]:
    """The mean and sd of Q of `within_tested` when the outcomes come from the test's own null.

    Each match is drawn at its unit's value (0/1 with the chance value x expected, or Poisson).
    If the method is right, the mean is near the df, so a real Q far from it comes from the data.
    """

    observed, expected = quantity.observed, quantity.expected
    if quantity.kind not in ("event", "count"):
        raise ValueError(f"no null draws for kind {quantity.kind!r}")

    sums_df = df.groupby(unit)[[observed, expected]].transform("sum")
    means = (sums_df[observed] / sums_df[expected] * df[expected]).to_numpy(dtype=float)
    drawn_quantity = replace(quantity, observed="drawn")

    rng = np.random.default_rng(seed)
    cochran_qs = []
    for _ in range(draws):
        if quantity.kind == "event":
            drawn = (rng.random(len(means)) < np.clip(means, 0.0, 1.0)).astype(float)
        else:
            drawn = rng.poisson(means).astype(float)

        drawn_df = df.assign(drawn=drawn)
        cochran_qs.append(within_tested(drawn_df, unit, part, drawn_quantity).cochran_q)

    return float(np.mean(cochran_qs)), float(np.std(cochran_qs))


def permuted_qs(
    df: pd.DataFrame,
    unit: str,
    part: str,
    quantity: Quantity,
    draws: int = NULL_DRAWS,
    seed: int = 0,
) -> np.ndarray:
    """Q of `within_tested` in each draw with the parts shuffled inside their units.

    The null "the part tells nothing beyond the unit" (`shuffled_parts`), with no model of
    the outcomes; a bias of the method is in the real Q and in the shuffled ones alike.
    """

    rng = np.random.default_rng(seed)
    cochran_qs = []
    for _ in range(draws):
        shuffled_df = df.assign(**{part: shuffled_parts(df[unit], df[part], rng)})
        cochran_qs.append(within_tested(shuffled_df, unit, part, quantity).cochran_q)

    return np.asarray(cochran_qs)


def shuffled_parts(
    unit: "pd.Series[Any]", part: "pd.Series[Any]", rng: np.random.Generator
) -> np.ndarray:
    """The parts of the matches in a random order inside each unit: each match takes the
    part of a random match of its unit, and each part keeps its count of matches."""

    codes = pd.factorize(unit)[0]
    labels = part.to_numpy()

    by_unit = np.argsort(codes, kind="stable")
    shuffled = np.lexsort((rng.random(len(codes)), codes))

    moved = np.empty_like(labels)
    moved[by_unit] = labels[shuffled]

    return moved


def variance_share(df: pd.DataFrame, observed: str, expected: str, tau_squared: float) -> float:
    """The share of a match's variance that a spread tau^2 of the unit values makes: the mean
    of tau^2 x expected^2 (a unit's value scales its matches' expected values) over the
    matches with expected above 0, against the variance of their observed values.
    """

    counted_df = df[df[expected] > 0]
    spread = float(np.var(counted_df[observed].to_numpy(dtype=float), ddof=1))

    return float(tau_squared * (counted_df[expected] ** 2).mean() / spread)


def level_row(
    df: pd.DataFrame,
    unit: str,
    part: str,
    quantity: Quantity,
    draws: int = NULL_DRAWS,
) -> dict[str, float | str]:
    """One test of the parts around their unit (`within_tested`) as a row of a summary.

    tau comes from the excess of Q over the mean of the `draws` shuffles (`permuted_qs`), not
    over the df, so a bias of Q is out of it.

    Returns:
        Q with its chi-square p; the shuffles' mean, sd and p (the share with a Q at least the
        real one); tau and the spread found at 80%, against the pooled value and as a share of
        a match's variance (`variance_share`).
    """

    observed, expected = quantity.observed, quantity.expected
    tested = within_tested(df, unit, part, quantity)
    part_values_df = tested.part_values_df
    pooled = float(part_values_df["observed"].sum() / part_values_df["expected"].sum())

    cochran_qs = permuted_qs(df, unit, part, quantity, draws)
    null_mean = float(cochran_qs.mean())
    tau_squared = (
        max(0.0, (tested.cochran_q - null_mean) / tested.scale) if tested.scale > 0 else 0.0
    )
    found = stats.detectable_tau(part_values_df["variance"], groups=part_values_df["owner"])

    return {
        "quantity": quantity.label,
        "parts": float(len(part_values_df)),
        "pooled": pooled,
        "Q": tested.cochran_q,
        "df": float(tested.degrees_of_freedom),
        "p chi2": f"{tested.p_value:.3g}",
        "shuffled mean": null_mean,
        "shuffled sd": float(cochran_qs.std()),
        "p": f"{(1 + (cochran_qs >= tested.cochran_q).sum()) / (1 + draws):.3g}",
        "tau/pooled": tau_squared**0.5 / pooled,
        "found/pooled": found / pooled,
        "share": variance_share(df, observed, expected, tau_squared),
        "found share": variance_share(df, observed, expected, found**2),
    }
