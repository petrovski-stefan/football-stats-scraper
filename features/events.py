"""Card and substitution features, derived from `data/archived/raw/events.csv`.

The companion to `features/goals.py`, built the same way: for each fixture, look up the
events of the matches in the home side's recent form, the away side's recent form and the
head-to-head, then aggregate them **from the subject team's point of view**. `features/
history.py` resolves which matches those are, so the two modules cannot disagree about it.

Two kinds of output, as for goals:

  - **Aggregates** (`*_reds_for_rate` and friends) are numeric model inputs. The windows
    they use — 70' for a "late" substitution — are hypotheses, not facts.
  - **Timelines** (`home_last1_sub_timeline` = "26F;53A;63F") are the record: one string
    per history match per kind, lossless down to stoppage time, so a window nobody has
    thought of yet is re-derivable without going back to the store.

**One timeline per kind, not one per match.** Measured 2026-09-23 over 5,993 populated
cells, a combined string averaged 12.1 entries and 62 characters, of which substitutions
were 68.1% and red cards 0.6% — the rare event was buried behind the common one. The kind
is implied by the column, so an entry carries only the minute and F/A. Nothing is
lost: merging the four strings back into one match view is a sort on minute, and the raw
stores keep `event_index` for the 1.19% of events that share a minute with a goal.

**Why the goal store is a parameter.** An event means almost nothing without the scoreline
it happened at. Measured over 6,840 history slots, the subject team's own events split
37.3% trailing / 26.0% level / 36.7% leading for substitutions and 30.8/35.7/33.4 for
yellows — near-perfect three-way mixtures. A sub at 60' while two up is a closing change;
at 60' while one down it is a reaction, and `first_sub_minute_avg` averages both.

**What that does and does not justify building**, measured by split-half reliability on
the 2025-2026 corpus (each team's 38 matches split odd/even, correlated across 20 teams,
then extrapolated to the six-match depth these features actually have):

  - `yellows_while_leading_avg` — split-half 0.564 against 0.570 for plain yellows, so
    conditioning on the scoreline costs essentially nothing here. Kept.
  - a trailing-conditioned first-substitution minute — split-half **-0.004**. Managers
    have no stable "how fast I react when behind"; the de-confounded feature is noise.
    Deliberately **not** built, and `first_sub_minute_avg` is kept only as the existing
    unconditioned column, not as a candidate (`features/CLAUDE.md` §5). Do not "fix" it by
    conditioning it — that was measured and it is dead.
  - per-minute exposure denominators — 0.345 against 0.564 per match. Also rejected.

**Honest prior, stated up front.** These are historical team-trait rates, which is the
exact shape of the six nowgoal families in `RESULTS.md` and the behavioral rule in
`BEHAVIORAL_RESULTS.md` — all of which measured ~1.0x lift. Nothing here has been tested.
They are **claim 15** of `notes/RECORD/RETRY_CANDIDATES_2026-09-23.md`, added by amendment
`PREREGISTRATION.md` A8 before the scrape, and they carry one condition the other claims
do not: claim 15 is evaluated with the `english_premier_league 2025-2026` stratum dropped,
because A8 §4 discloses that holdout-season comeback labels were looked at while this
family was being designed.

Reads the event and goal stores and writes nothing: `features/enrich.py` joins the columns
(`notes/FIELDS/LIVE_3_MULTI.md`).
"""

from dataclasses import dataclass
from functools import partial

import numpy as np
import pandas as pd

from domain.columns import MATCHES_PER_SECTION
from domain.event import RED_CARD, SUBSTITUTION, YELLOW_CARD
from features import history
from features.goals import Goals

# A substitution at or after this minute is "late" — a closing change rather than a
# reaction to how the match is going. Set on 2026-09-23, no measurement on record.
LATE_SUB_MINUTE = 70

# One column block per kind. The kind is implied by the column, so entries carry only the
# minute and whether the event was the subject's (F) or the opponent's (A).
YELLOW_TIMELINE = "yellow_timeline"
RED_TIMELINE = "red_timeline"
SUB_TIMELINE = "sub_timeline"
TIMELINE_FIELDS = (
    (YELLOW_TIMELINE, YELLOW_CARD),
    (RED_TIMELINE, RED_CARD),
    (SUB_TIMELINE, SUBSTITUTION),
)

# A match that was usable and genuinely had none of that kind. Needed because an empty cell
# already means "no usable events", and a clean match is a fact, not a gap.
UNEVENTFUL = "-"

FEATURE_SUFFIXES = (
    "yellows_for_avg",
    "yellows_against_avg",
    "yellows_while_leading_avg",
    "reds_for_rate",
    "reds_against_rate",
    "subs_for_avg",
    "first_sub_minute_avg",
    "late_sub_rate",
    "events_seen",
)


@dataclass(frozen=True)
class TimedEvent:
    """One event, oriented to the subject team and placed in the match's scoreline."""

    minute: int
    stoppage: int
    kind: str
    # "F" when the event was the subject team's, "A" when it was the opponent's.
    tag: str
    # The **subject team's** goal difference immediately before this minute, whichever
    # side the event belongs to. None when that match's goals are missing or fail to
    # reconcile, which is why every state-conditioned aggregate has its own denominator.
    state: int | None


@dataclass(frozen=True)
class StoredEvent:
    """One event as the store holds it."""

    minute: int
    stoppage: int
    kind: str
    # "home" or "away".
    side: str


@dataclass(frozen=True)
class ScoreChange:
    """One goal in a match's score line, with the subject team's goal difference after it."""

    minute: int
    stoppage: int
    goal_difference: int


Events = list[TimedEvent]
EventStore = dict[str, list[StoredEvent]]
# What `features/goals.py:load_store` returns; the scoreline is read from it.
GoalStore = dict[str, Goals]


def feature_names() -> list[str]:
    """The numeric aggregate columns, in order."""

    return history.feature_names(FEATURE_SUFFIXES)


def timeline_names() -> list[str]:
    """The per-history-match timeline columns, in order — one block per event kind."""

    names: list[str] = []
    for field, _ in TIMELINE_FIELDS:
        names.extend(history.timeline_names(field, MATCHES_PER_SECTION))

    return names


def load_store(events_path: str) -> EventStore:
    """The event store: each match id with its events, as stored."""

    events_df = pd.read_csv(events_path, usecols=["match_id", "minute", "stoppage", "kind", "side"])
    store: EventStore = {}
    for match_id, minute, stoppage, kind, side in zip(
        events_df["match_id"].astype(str),
        events_df["minute"],
        events_df["stoppage"],
        events_df["kind"],
        events_df["side"],
        strict=True,
    ):
        event = StoredEvent(int(minute), int(stoppage), str(kind), str(side))
        store.setdefault(match_id, []).append(event)

    return store


def build(detail_df: pd.DataFrame, store: EventStore, goal_store: GoalStore) -> pd.DataFrame:
    """One row per fixture: the aggregates for all three sections, plus every timeline.

    `goal_store` may be empty — the state-conditioned columns then come back NaN and
    everything else is unaffected, so an events scrape without a goals scrape still builds.
    """

    return history.build_frame(
        detail_df,
        FEATURE_SUFFIXES,
        [(field, partial(_timeline, kind=kind)) for field, kind in TIMELINE_FIELDS],
        partial(_usable_events, detail_df, store, goal_store),
        _rates,
    )


def _usable_events(
    detail_df: pd.DataFrame,
    store: EventStore,
    goal_store: GoalStore,
    prefix: str,
    row: int,
) -> Events | None:
    """One history match's events, from the subject team's view; None when unusable.

    Unusable: not scraped, out of scope or venue unknown, as in `features/goals.py`. Goals that
    do not reconcile cost only the running score (`_score_line`): the cards stay trustworthy."""

    match_id = history.match_key(detail_df, prefix, row)
    if match_id is None or match_id not in store:
        return None

    is_home = history.subject_is_home(detail_df, prefix, row)
    if is_home is None:
        return None

    score_line = _score_line(detail_df, goal_store.get(match_id), prefix, row, is_home=is_home)

    return [_timed_event(event, score_line, is_home=is_home) for event in store[match_id]]


def _timed_event(
    event: StoredEvent, score_line: list[ScoreChange] | None, *, is_home: bool
) -> TimedEvent:
    """One stored event, from the subject team's view; its state is None without a `score_line`."""

    tag = "F" if history.is_subject(event.side, is_home=is_home) else "A"
    state = _state_at(score_line, event.minute, event.stoppage)

    return TimedEvent(event.minute, event.stoppage, event.kind, tag, state)


def _score_line(
    detail_df: pd.DataFrame,
    goals: Goals | None,
    prefix: str,
    row: int,
    *,
    is_home: bool,
) -> list[ScoreChange] | None:
    """The subject's running goal difference after each goal; None when unknown.

    Unknown: `goals` is None (never scraped), or they do not reproduce the history block's score.
    A state from half the goals is wrong, not missing, and could flip "leading" to "trailing"."""

    if goals is None:
        return None

    counted_home = sum(1 for goal in goals if goal.side == "home")
    if not history.score_matches(detail_df, prefix, row, counted_home, len(goals) - counted_home):
        return None

    score_line: list[ScoreChange] = []
    goal_difference = 0
    for goal in sorted(goals):
        goal_difference += 1 if history.is_subject(goal.side, is_home=is_home) else -1
        score_line.append(ScoreChange(goal.minute, goal.stoppage, goal_difference))

    return score_line


def _state_at(score_line: list[ScoreChange] | None, minute: int, stoppage: int) -> int | None:
    """The subject's goal difference just before (minute, stoppage); None without a score line.

    Strictly before, so a card shown in the same minute as the goal that changed the score
    is attributed to the state that provoked it rather than to the one it produced.
    """

    if score_line is None:
        return None

    goal_difference = 0
    for change in score_line:
        if (change.minute, change.stoppage) >= (minute, stoppage):
            break

        goal_difference = change.goal_difference

    return goal_difference


def _timeline(events: Events | None, kind: str) -> str:
    """One history match's events of one kind as text such as `23F;45+2A;67F`, in order.

    Empty when `events` is None (no usable events); `UNEVENTFUL` when the match was usable and
    simply had none of this kind. Those are different facts and an empty cell cannot carry both.
    """

    if events is None:
        return ""

    of_kind = [event for event in events if event.kind == kind]
    parts = [history.timeline_entry(event.minute, event.stoppage, event.tag) for event in of_kind]

    return ";".join(parts) if parts else UNEVENTFUL


def _rates(blocks: list[Events | None]) -> dict[str, float]:
    """Fold one fixture's usable history matches into event rates; None marks an unusable one.

    Card averages are per usable match, NaN when none is usable; red cards are the share of matches
    with one; the first substitution minute skips a match without one, not reading it as 90."""

    usable = [b for b in blocks if b is not None]
    if not usable:
        return dict.fromkeys(FEATURE_SUFFIXES, float("nan"))

    match_count = len(usable)
    flat: Events = []
    for block in usable:
        flat.extend(block)

    first_subs = _first_sub_minutes(usable)
    sub_minutes = [e.minute for e in flat if _has_kind_and_tag(e, SUBSTITUTION, "F")]

    return {
        "yellows_for_avg": _count(flat, YELLOW_CARD, "F") / match_count,
        "yellows_against_avg": _count(flat, YELLOW_CARD, "A") / match_count,
        "yellows_while_leading_avg": _while_leading(usable),
        "reds_for_rate": _match_share(usable, RED_CARD, "F"),
        "reds_against_rate": _match_share(usable, RED_CARD, "A"),
        "subs_for_avg": len(sub_minutes) / match_count,
        "first_sub_minute_avg": float(np.mean(first_subs)) if first_subs else float("nan"),
        "late_sub_rate": _share(sub_minutes, LATE_SUB_MINUTE),
        "events_seen": float(len(flat)),
    }


def _while_leading(usable: list[Events]) -> float:
    """Subject yellows collected while ahead, per match whose scoreline is known; NaN when none.

    Only matches whose events all have a known score state count, not unknown goals as 0. Per
    match, not per minute ahead: split-half 0.564 against 0.345 (`features/CLAUDE.md` §5)."""

    known = [block for block in usable if all(event.state is not None for event in block)]
    if not known:
        return float("nan")

    hits = 0
    for block in known:
        for event in block:
            is_own_yellow = event.kind == YELLOW_CARD and event.tag == "F"
            is_ahead = event.state is not None and event.state > 0
            if is_own_yellow and is_ahead:
                hits += 1

    return float(hits / len(known))


def _first_sub_minutes(usable: list[Events]) -> list[int]:
    """Each match's earliest substitution by the subject team, where it made one."""

    found = []
    for block in usable:
        minutes = [e.minute for e in block if _has_kind_and_tag(e, SUBSTITUTION, "F")]
        if minutes:
            found.append(min(minutes))

    return found


def _share(minutes: list[int], cutoff: int) -> float:
    """Share of `minutes` at or after `cutoff`; NaN when there is nothing to divide by."""

    if not minutes:
        return float("nan")

    return float(sum(1 for m in minutes if m >= cutoff) / len(minutes))


def _count(flat: Events, kind: str, tag: str) -> float:
    """How many of the events have this kind and this tag."""

    return float(sum(1 for e in flat if _has_kind_and_tag(e, kind, tag)))


def _has_kind_and_tag(event: TimedEvent, kind: str, tag: str) -> bool:
    """Whether the event has this kind and this tag."""

    return event.kind == kind and event.tag == tag


def _match_share(usable: list[Events], kind: str, tag: str) -> float:
    """Share of usable matches containing at least one such event."""

    hits = 0
    for block in usable:
        if any(_has_kind_and_tag(event, kind, tag) for event in block):
            hits += 1

    return float(hits / len(usable))
