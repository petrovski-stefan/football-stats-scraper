"""Shin's method on the whole corpus, all matches pooled.

Doc: `notes/ANALYSIS/SCHEDULE/WHOLE_CORPUS/ALL/SHIN.md`. Prints the corpus line; z and the margin;
Shin against proportional margin removal, scored on the full-time result, for all matches
and per season cohort; and observed against implied rates by price band.

Run: `uv run python -m analysis.schedule.whole_corpus.all.shin`
"""

from dataclasses import dataclass

import pandas as pd

from analysis import corpus, report, stats
from analysis.methods import shin


@dataclass(frozen=True)
class ScoreComparison:
    """Both methods' mean score, and Shin's mean gain with its interval over league-seasons."""

    proportional: float
    shin: float
    gain: float
    gain_low: float
    gain_high: float


@dataclass(frozen=True)
class Summary:
    """The insider share z and the margin of a set of scored matches, and both scores."""

    matches: int
    z_median: float
    z_first_quartile: float
    z_third_quartile: float
    z_mean: float
    margin_median: float
    z_margin_spearman: float
    log_loss: ScoreComparison
    brier: ScoreComparison


def score_comparison(scored_df: pd.DataFrame, score: str) -> ScoreComparison:
    """One score of `analysis/methods/shin.py:scored`, named by its column prefix."""

    low, high = stats.cluster_bootstrap_ci(scored_df[f"{score}_gain"], scored_df["cluster"])

    return ScoreComparison(
        proportional=float(scored_df[f"{score}_prop"].mean()),
        shin=float(scored_df[f"{score}_shin"].mean()),
        gain=float(scored_df[f"{score}_gain"].mean()),
        gain_low=low,
        gain_high=high,
    )


def summary(scored_df: pd.DataFrame) -> Summary:
    """z, the margin, and both methods' mean scores with Shin's gain and its cluster CI."""

    shin_z = scored_df["shin_z"]

    return Summary(
        matches=len(scored_df),
        z_median=float(shin_z.median()),
        z_first_quartile=float(shin_z.quantile(0.25)),
        z_third_quartile=float(shin_z.quantile(0.75)),
        z_mean=float(shin_z.mean()),
        margin_median=float(scored_df["margin"].median()),
        z_margin_spearman=float(shin_z.corr(scored_df["margin"], method="spearman")),
        log_loss=score_comparison(scored_df, "ll"),
        brier=score_comparison(scored_df, "brier"),
    )


def price_table(scored_df: pd.DataFrame) -> pd.DataFrame:
    """Per price band: outcomes, the observed rate with its Wilson CI, and each method's mean."""

    outcome_rows_df = shin.outcome_rows(scored_df)
    outcome_rows_df["band"] = pd.cut(outcome_rows_df["price"], shin.PRICE_EDGES)

    band_rows = []
    for band, band_df in outcome_rows_df.groupby("band", observed=True):
        hits, outcome_count = int(band_df["hit"].sum()), len(band_df)
        low, high = stats.wilson_ci(hits, outcome_count)

        band_rows.append(
            {
                "band": str(band),
                "outcomes": outcome_count,
                "observed": hits / outcome_count,
                "low": low,
                "high": high,
                "prop": float(band_df["prop"].mean()),
                "shin": float(band_df["shin"].mean()),
            }
        )

    return pd.DataFrame(band_rows)


def show(title: str, block: Summary) -> None:
    """Print one summary block."""

    print(f"\n== {title}: {block.matches:,} matches")
    print(
        f"z: median {block.z_median:.5f} (IQR {block.z_first_quartile:.5f} to "
        f"{block.z_third_quartile:.5f}), mean {block.z_mean:.5f}"
    )
    print(
        f"margin: median {block.margin_median:.5f}; "
        f"Spearman(z, margin) {block.z_margin_spearman:.3f}"
    )

    for label, comparison in (("log loss", block.log_loss), ("Brier", block.brier)):
        print(
            f"{label}: proportional {comparison.proportional:.6f}, "
            f"Shin {comparison.shin:.6f}, gain {comparison.gain:.6f} "
            f"[{comparison.gain_low:.6f}, {comparison.gain_high:.6f}]"
        )


def main() -> None:
    """Entry point: print Shin's method on the whole corpus."""

    matches_df = corpus.load()
    print(corpus.corpus_line(matches_df))

    scored_df = shin.scored(matches_df)
    print(
        f"Priced: {len(scored_df):,} of "
        f"{len(matches_df):,} matches have all three opening 1X2 prices"
    )
    print(f"Largest |sum of Shin probabilities - 1|: {shin.sum_error(scored_df):.1e}")

    show("All matches", summary(scored_df))
    for cohort, cohort_df in scored_df.groupby("season_cohort"):
        show(f"Season cohort {cohort}", summary(cohort_df))

    report.show(
        "Observed vs implied rate by price band (every outcome of every match)",
        price_table(scored_df),
    )


if __name__ == "__main__":
    main()
