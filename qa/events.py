"""Checks for the global card/substitution store.

Unlike `qa/goals.py` this module has **no free oracle**. A goal reconciles against the
half-time and full-time scores the corpus already holds; a yellow card reconciles against
nothing, because no independently scraped column counts cards. So the checks here are of
two weaker kinds, and that limit is stated rather than papered over:

  - **structural** — ranges, allowed kinds, a contiguous per-match index, ordering, and a
    substitution having both of its players. These are exact.
  - **rate bands** — cards and substitutions per match against generous football-wide
    ranges. These cannot prove the data right; they catch the failures that would matter,
    which are wholesale ones: a side-detection regression putting every event on one team,
    a dedupe regression doubling every row, or a parser change dropping a whole kind.

The substitution cap is the sharpest structural check available. Five substitutions per
team is the competition limit in every league in the corpus, and a concussion substitute
can add a sixth, so a side showing more than six means events are being attributed to the
wrong team or counted twice — exactly the two regressions most likely to be introduced here.
"""

import pandas as pd

from domain.event import EVENT_KINDS, RED_CARD, SUBSTITUTION, YELLOW_CARD
from domain.goal import MAX_MINUTE, MAX_STOPPAGE
from qa import universal
from qa.report import Report

# Five per team is the competition limit across the corpus; a concussion substitute can add
# a sixth (match 2789190, `qa/CLAUDE.md` §3). Seven is a regression, never a fixture.
MAX_SUBSTITUTIONS_PER_SIDE = 6
# A failure message names this many of the offending items, so that a long list does not
# bury the message (no measurement on record).
LISTED_IN_MESSAGE = 5

# Generous bands, per match, both teams combined. Deliberately wide: leagues differ a lot
# (northern European leagues book around 3 a match, southern ones closer to 5), so these
# are smoke tests for wholesale breakage, not claims about any particular league. Set on
# 2026-09-23, no measurement on record.
YELLOW_PER_MATCH = (2.0, 7.0)
RED_PER_MATCH = (0.0, 0.5)
SUBSTITUTIONS_PER_MATCH = (4.0, 11.0)
# The fewest matches for which the bands are checked, not only printed (set with the check,
# 2026-09-23).
MIN_MATCHES_FOR_RATES = 200

# Every league gives both teams the same substitution allowance, so the home/away split of
# substitutions is 50/50 by construction and does not vary by competition the way card
# rates do. That makes it the sharpest available test that side detection works: measured
# 49.95/50.05 on 8,052 substitutions, where the standard error is 0.56pp. The tolerance is
# ~9 SE — wide enough never to fire on noise, narrow enough that a wholesale side
# regression (which would push it toward 0 or 100) cannot pass.
#
# Cards deliberately get NO such check: away sides are genuinely cautioned more (measured
# +4.01pp on yellows here, a well-documented asymmetry) and the size of that varies by
# league, so a tolerance tight enough to be useful would fire on real football.
SUBSTITUTION_SIDE_TOLERANCE = 0.05
# The fewest substitutions for which the split is checked (set with the check, 2026-09-23).
MIN_SUBSTITUTIONS_FOR_SIDE_CHECK = 500


def validate(report: Report, events_df: pd.DataFrame, attempt_log_df: pd.DataFrame) -> None:
    """Run every event-store check."""

    universal.check_attempt_log(report, events_df, attempt_log_df, "n_events")
    _check_columns(report, events_df)
    _check_sequences(report, events_df)
    _check_rates(report, events_df, attempt_log_df)
    _check_substitution_side_balance(report, events_df)


def _check_columns(report: Report, events_df: pd.DataFrame) -> None:
    """Per-row ranges, independent of any match context."""

    if events_df.empty:
        return

    bad_minute_df = events_df[(events_df["minute"] < 1) | (events_df["minute"] > MAX_MINUTE)]
    report.check(
        bad_minute_df.empty, f"{len(bad_minute_df)} events with a minute outside 1..{MAX_MINUTE}"
    )

    bad_stoppage_df = events_df[
        (events_df["stoppage"] < 0) | (events_df["stoppage"] > MAX_STOPPAGE)
    ]
    report.check(
        bad_stoppage_df.empty,
        f"{len(bad_stoppage_df)} events with stoppage outside 0..{MAX_STOPPAGE}",
    )

    bad_side_df = events_df[~events_df["side"].isin(["home", "away"])]
    report.check(
        bad_side_df.empty, f"{len(bad_side_df)} events with a side that is neither home nor away"
    )

    bad_kind_df = events_df[~events_df["kind"].isin(list(EVENT_KINDS))]
    report.check(
        bad_kind_df.empty, f"{len(bad_kind_df)} events with a kind outside {list(EVENT_KINDS)}"
    )


def _check_sequences(report: Report, events_df: pd.DataFrame) -> None:
    """Per-match invariants."""

    if events_df.empty:
        return

    faults_by_match: dict[str, list[str]] = {}
    for match_id, match_events_df in events_df.groupby(events_df["match_id"].astype(str)):
        faults_by_match[str(match_id)] = _match_faults(match_events_df)

    unordered = universal.matches_with_fault(faults_by_match, "order")
    broken_index = universal.matches_with_fault(faults_by_match, "index")
    too_many = universal.matches_with_fault(faults_by_match, "substitutions")

    report.check(not unordered, f"{len(unordered)} matches not ordered by minute")
    report.check(not broken_index, f"{len(broken_index)} matches with a broken event_index")
    report.check(
        not too_many,
        f"{len(too_many)} matches where one side made more than "
        f"{MAX_SUBSTITUTIONS_PER_SIDE} substitutions — side detection or dedupe has regressed: "
        f"{sorted(too_many)[:LISTED_IN_MESSAGE]}",
    )

    substitutions_df = events_df[events_df["kind"] == SUBSTITUTION]
    incomplete_df = substitutions_df[
        substitutions_df["player"].isna() | substitutions_df["player_off"].isna()
    ]
    report.check(
        incomplete_df.empty,
        f"{len(incomplete_df)} substitutions missing the player coming on or off",
    )


def _match_faults(match_events_df: pd.DataFrame) -> list[str]:
    """The checks one match's events fail: "order", "index", "substitutions"; empty when none."""

    ordered_df = match_events_df.sort_values("event_index")
    keys = list(
        zip(
            [int(v) for v in ordered_df["minute"]],
            [int(v) for v in ordered_df["stoppage"]],
            strict=True,
        )
    )

    faults: list[str] = []
    if keys != sorted(keys):
        faults.append("order")

    indices = [int(v) for v in ordered_df["event_index"]]
    if indices != list(range(1, len(indices) + 1)):
        faults.append("index")

    substitutions_df = ordered_df[ordered_df["kind"] == SUBSTITUTION]
    if (
        not substitutions_df.empty
        and int(substitutions_df.groupby("side").size().max()) > MAX_SUBSTITUTIONS_PER_SIDE
    ):
        faults.append("substitutions")

    return faults


def _check_rates(report: Report, events_df: pd.DataFrame, attempt_log_df: pd.DataFrame) -> None:
    """Corpus-level plausibility. Reports below the threshold rather than judging."""

    matches = len(attempt_log_df)
    if matches == 0:
        return

    rates = {
        YELLOW_CARD: (float((events_df["kind"] == YELLOW_CARD).sum()) / matches, YELLOW_PER_MATCH),
        RED_CARD: (float((events_df["kind"] == RED_CARD).sum()) / matches, RED_PER_MATCH),
        SUBSTITUTION: (
            float((events_df["kind"] == SUBSTITUTION).sum()) / matches,
            SUBSTITUTIONS_PER_MATCH,
        ),
    }

    for kind, (rate, _) in rates.items():
        print(f"    (info) {kind:<14} {rate:.2f} per match")

    if matches < MIN_MATCHES_FOR_RATES:
        print(f"    (info) {matches} matches — too few to judge the rate bands")
        return

    for kind, (rate, (low, high)) in rates.items():
        report.check(
            low <= rate <= high,
            f"{kind} runs {rate:.2f} per match, outside the plausible {low:.2f}-{high:.2f} "
            f"band — a whole kind may be mis-parsed or duplicated",
        )


def _check_substitution_side_balance(report: Report, events_df: pd.DataFrame) -> None:
    """Substitutions must split ~50/50 between home and away — see SUBSTITUTION_SIDE_TOLERANCE."""

    substitutions_df = events_df[events_df["kind"] == SUBSTITUTION]
    if len(substitutions_df) < MIN_SUBSTITUTIONS_FOR_SIDE_CHECK:
        return

    away = float(substitutions_df["side"].eq("away").mean())
    print(f"    (info) substitution side split {1 - away:.2%} home / {away:.2%} away")
    report.check(
        abs(away - 0.5) <= SUBSTITUTION_SIDE_TOLERANCE,
        f"substitutions split {away:.1%} away, more than {SUBSTITUTION_SIDE_TOLERANCE:.0%} from "
        f"the 50/50 every competition's equal allowance guarantees — side detection has broken",
    )
