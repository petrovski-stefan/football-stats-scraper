"""Checks for the global goal-timing store.

Unlike the other validator modules this one has a *free oracle*. The corpus already holds
an independently scraped half-time and full-time score for every league match, so the goal
rows reconcile against them with no external source:

  - all goals must reproduce the full-time score, and
  - **goals with `minute <= 45` must reproduce the half-time score.**

The second is the one that tests the *minute* rather than the count. A goal at 45+3'
belongs to the first half and one at 46' does not; mishandle stoppage and the half-time
reconciliation fails loudly on every such match. Chelsea 1-0 Fulham, whose only goal is a
penalty at 45+3', is exactly that case.

Matches pulled in only because a fixture's history referenced them -- cup ties, European
games, other leagues -- have no stored score here, so only the internal checks apply to
them. That asymmetry is reported rather than hidden.
"""

from dataclasses import dataclass

import pandas as pd

from domain.goal import HALF_TIME, MAX_MINUTE, MAX_STOPPAGE
from qa import universal
from qa.report import Report

# Band for the second-half share of goals, set from an outside corpus that was dropped on
# 2026-10-13. Re-derive it from our own HT and FT scores at plan step P5.
SECOND_HALF_SHARE_MIN = 0.52
SECOND_HALF_SHARE_MAX = 0.59
# A failure message names this many of the offending items, so that a long list does not
# bury the message (no measurement on record).
LISTED_IN_MESSAGE = 5
# The fewest goals for which the share is checked, not only printed (set with the check,
# 2026-09-23).
MIN_GOALS_FOR_SHARE = 500
# Share of matches allowed to disagree on the half-time split alone (full time reconciles,
# the sequence is monotone, one goal sits on the wrong side of 45'). That is nowgoal
# contradicting its own half-time score, not a parse error, and it ran at 0.17% on
# 2026-09-22. The tolerance stays tight on purpose: a stoppage-parsing regression would
# push every `45+N` goal into the second half -- 2-3% of all goals -- and blow straight
# through it. The full-time check has no tolerance at all.
HT_ONLY_TOLERANCE = 0.005


@dataclass(frozen=True)
class _GoalCounts:
    """One match's goals per side and half, counted from its goal rows; a match without goal
    rows (a 0-0) counts 0 everywhere."""

    ft_home: int = 0
    ft_away: int = 0
    ht_home: int = 0
    ht_away: int = 0


def validate(
    report: Report, goals_df: pd.DataFrame, attempt_log_df: pd.DataFrame, truth_df: pd.DataFrame
) -> None:
    """Run every goal-store check. `truth_df` holds `match_id` and the HT/FT goals of every
    match whose score is known independently (`qa/validate.py:_goal_truth`).
    """

    universal.check_attempt_log(report, goals_df, attempt_log_df, "n_goals")
    _check_columns(report, goals_df)
    _check_sequences(report, goals_df)
    _check_against_truth(report, goals_df, attempt_log_df, truth_df)
    _check_half_split(report, goals_df)


def _check_columns(report: Report, goals_df: pd.DataFrame) -> None:
    """Per-row ranges, independent of any match context."""

    if goals_df.empty:
        return

    bad_minute_df = goals_df[(goals_df["minute"] < 1) | (goals_df["minute"] > MAX_MINUTE)]
    report.check(
        bad_minute_df.empty, f"{len(bad_minute_df)} goals with a minute outside 1..{MAX_MINUTE}"
    )

    bad_stoppage_df = goals_df[(goals_df["stoppage"] < 0) | (goals_df["stoppage"] > MAX_STOPPAGE)]
    report.check(
        bad_stoppage_df.empty,
        f"{len(bad_stoppage_df)} goals with stoppage outside 0..{MAX_STOPPAGE}",
    )

    bad_side_df = goals_df[~goals_df["side"].isin(["home", "away"])]
    report.check(
        bad_side_df.empty, f"{len(bad_side_df)} goals with a side that is neither home nor away"
    )


def _check_sequences(report: Report, goals_df: pd.DataFrame) -> None:
    """Per-match invariants that hold with or without a stored score."""

    if goals_df.empty:
        return

    faults_by_match: dict[str, list[str]] = {}
    for match_id, match_goals_df in goals_df.groupby(goals_df["match_id"].astype(str)):
        faults_by_match[str(match_id)] = _match_faults(match_goals_df)

    unordered = universal.matches_with_fault(faults_by_match, "order")
    broken_index = universal.matches_with_fault(faults_by_match, "index")
    wrong_side = universal.matches_with_fault(faults_by_match, "side")

    report.check(not unordered, f"{len(unordered)} matches not ordered by minute")
    report.check(not broken_index, f"{len(broken_index)} matches with a broken goal_index")
    report.check(
        not wrong_side,
        f"{len(wrong_side)} matches where `side` disagrees with which score advanced",
    )


def _match_faults(match_goals_df: pd.DataFrame) -> list[str]:
    """The checks one match's goals fail, of "order", "index" and "side"; empty when none."""

    ordered_df = match_goals_df.sort_values("goal_index")
    minutes = [int(v) for v in ordered_df["minute"]]
    stoppages = [int(v) for v in ordered_df["stoppage"]]
    indices = [int(v) for v in ordered_df["goal_index"]]
    sides = [str(v) for v in ordered_df["side"]]
    homes = [int(v) for v in ordered_df["home_score_after"]]
    aways = [int(v) for v in ordered_df["away_score_after"]]

    faults: list[str] = []
    keys = list(zip(minutes, stoppages, strict=True))
    if keys != sorted(keys):
        faults.append("order")

    if indices != list(range(1, len(indices) + 1)):
        faults.append("index")

    home = away = 0
    for side, new_home, new_away in zip(sides, homes, aways, strict=True):
        expected = "home" if new_home == home + 1 else "away"
        if side != expected or abs(new_home - home) + abs(new_away - away) != 1:
            faults.append("side")
            break

        home, away = new_home, new_away

    return faults


def _check_against_truth(
    report: Report, goals_df: pd.DataFrame, attempt_log_df: pd.DataFrame, truth_df: pd.DataFrame
) -> None:
    """The oracle: reconcile the count and the half-time split against known scores."""

    if truth_df.empty:
        return

    scraped = set(attempt_log_df["match_id"].astype(str))
    truth_ids = truth_df["match_id"].astype(str)
    known_df = truth_df[truth_ids.isin(scraped)]
    unchecked = len(scraped) - len(known_df)
    report.check(
        unchecked == 0,
        f"{unchecked} scraped matches have no independently known score to check against",
    )

    if known_df.empty:
        return

    totals = _per_match_totals(goals_df)
    ids = [str(v) for v in known_df["match_id"]]
    ft_home = [int(v) for v in known_df["ft_home_goals"]]
    ft_away = [int(v) for v in known_df["ft_away_goals"]]
    ht_home = [int(v) for v in known_df["ht_home_goals"]]
    ht_away = [int(v) for v in known_df["ht_away_goals"]]

    ft_bad: list[str] = []
    ht_bad: list[str] = []
    stored_scores = zip(ids, ft_home, ft_away, ht_home, ht_away, strict=True)
    for match_id, stored_ft_home, stored_ft_away, stored_ht_home, stored_ht_away in stored_scores:
        counted = totals.get(match_id, _GoalCounts())
        if (counted.ft_home, counted.ft_away) != (stored_ft_home, stored_ft_away):
            ft_bad.append(match_id)
        if (counted.ht_home, counted.ht_away) != (stored_ht_home, stored_ht_away):
            ht_bad.append(match_id)

    match_count = len(ids)
    report.check(
        not ft_bad, f"{len(ft_bad)}/{match_count} matches where goals do not reproduce the FT score"
    )

    # Half-time disagreements where full time reconciles are the source contradicting
    # itself; the ones where full time ALSO fails are already reported above.
    ht_only = [m for m in ht_bad if m not in set(ft_bad)]
    share = len(ht_only) / match_count
    report.check(
        share <= HT_ONLY_TOLERANCE,
        f"{len(ht_only)}/{match_count} ({share:.2%}) matches where full time reconciles but the "
        f"half-time split does not — above the {HT_ONLY_TOLERANCE:.1%} tolerance, which "
        f"means a stoppage-parsing regression, not source noise: "
        f"{sorted(ht_only)[:LISTED_IN_MESSAGE]}",
    )
    print(
        f"    (info) reconciled {match_count - len(ft_bad)}/{match_count} FT, "
        f"{match_count - len(ht_bad)}/{match_count} HT"
    )
    if ht_only:
        print(
            f"    (info) {len(ht_only)} half-time-only disagreements ({share:.2%}, "
            f"tolerance {HT_ONLY_TOLERANCE:.1%}) — nowgoal disagreeing with its own HT score"
        )


def _per_match_totals(goals_df: pd.DataFrame) -> dict[str, _GoalCounts]:
    """Each match's goals counted from the goal rows, by match id."""

    if goals_df.empty:
        return {}

    is_home = goals_df["side"].eq("home")
    first_half = goals_df["minute"].le(HALF_TIME)
    goal_counts_df = pd.DataFrame(
        {
            "match_id": goals_df["match_id"].astype(str),
            "ft_home": is_home.astype(int),
            "ft_away": (~is_home).astype(int),
            "ht_home": (is_home & first_half).astype(int),
            "ht_away": (~is_home & first_half).astype(int),
        }
    )

    totals_df = goal_counts_df.groupby("match_id")[
        ["ft_home", "ft_away", "ht_home", "ht_away"]
    ].sum()

    totals: dict[str, _GoalCounts] = {}
    for match_id, (ft_home, ft_away, ht_home, ht_away) in zip(
        totals_df.index, totals_df.to_numpy(), strict=True
    ):
        totals[str(match_id)] = _GoalCounts(int(ft_home), int(ft_away), int(ht_home), int(ht_away))

    return totals


def second_half_share(goals_df: pd.DataFrame) -> float | None:
    """Share of goals scored after half-time; None when there are no goals.

    The same quantity is computable from the stored ht/ft columns with no
    minute data at all, so agreement between the two is a real check, not a tautology.
    """

    if goals_df.empty:
        return None

    return float((~goals_df["minute"].le(HALF_TIME)).mean())


def _check_half_split(report: Report, goals_df: pd.DataFrame) -> None:
    """The corpus-level share of goals after half-time lies between `SECOND_HALF_SHARE_MIN`
    and `SECOND_HALF_SHARE_MAX`. Below `MIN_GOALS_FOR_SHARE` goals it is only printed, since
    a few matches say nothing about a rate.
    """

    share = second_half_share(goals_df)
    if share is None:
        return

    if len(goals_df) < MIN_GOALS_FOR_SHARE:
        print(f"    (info) 2H goal share {share:.1%} on {len(goals_df)} goals (too few to judge)")
        return

    print(f"    (info) second-half goal share {share:.1%}")
    report.check(
        SECOND_HALF_SHARE_MIN <= share <= SECOND_HALF_SHARE_MAX,
        f"second-half goal share {share:.1%} outside the {SECOND_HALF_SHARE_MIN:.1%}-"
        f"{SECOND_HALF_SHARE_MAX:.1%} band — "
        f"minutes may be systematically mis-assigned to a half",
    )
