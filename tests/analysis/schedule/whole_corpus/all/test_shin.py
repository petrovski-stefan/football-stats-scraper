"""`analysis/schedule/whole_corpus/all/shin.py`: the pooled summary and the price-band table."""

import pandas as pd
import pytest

from analysis.methods import shin
from analysis.schedule.whole_corpus.all import shin as runner


def test_summary_counts_matches_and_orders_z(toy_matches_df: pd.DataFrame) -> None:
    scored_df = shin.scored(toy_matches_df)
    summary = runner.summary(scored_df)
    assert summary.matches == len(scored_df) == 4
    assert summary.z_first_quartile <= summary.z_median <= summary.z_third_quartile
    assert summary.log_loss.gain == pytest.approx(scored_df["ll_gain"].mean())
    assert summary.log_loss.gain_low <= summary.log_loss.gain_high


def test_price_table_counts_every_outcome_once(toy_matches_df: pd.DataFrame) -> None:
    scored_df = shin.scored(toy_matches_df)
    price_table_df = runner.price_table(scored_df)
    assert price_table_df["outcomes"].sum() == 3 * len(scored_df)
    assert len(price_table_df) <= len(shin.PRICE_EDGES) - 1

    # Exactly one of the three outcomes of each match happens.
    assert round((price_table_df["observed"] * price_table_df["outcomes"]).sum()) == len(scored_df)
