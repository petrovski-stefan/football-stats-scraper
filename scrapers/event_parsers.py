"""Parse cards and substitutions from a match's live page.

The companion to `scrapers/goal_parsers.py`: same page, same rows, opposite selection.
That parser keeps the rows carrying a running score; this one keeps the rows that do not
and whose icon names a card or a substitution.

**Side comes from the row layout here, not from a score.** A card has no score to read,
so `scrapers/live_rows.py` resolves it from which half of the five-cell row is populated.
That is safe for cards and substitutions precisely because they are not goals: the own-goal
case, where the rendered side and the credited side disagree, cannot arise.

**A substitution is one row, not two.** The icon beside the minute is `11.png`
"Substitution"; the content cell holds `4.png` "Sub in" and `5.png` "Sub out" beside two
player links. Reading the first image in the row instead would name the same event
"Sub in" on one side and "Substitution" on the other — see `live_rows`.

Extra time is dropped, as it is for goals: every score and every state this project stores
is the 90-minute one, so a 105' booking would describe a period nothing else covers.
"""

from typing import Any

from bs4 import BeautifulSoup, Tag

from domain.event import EVENT_KINDS, SUBSTITUTION
from domain.goal import MAX_MINUTE, MAX_STOPPAGE
from scrapers import live_rows
from scrapers.constants import LIVE_EVENT_ICON, LIVE_SUB_IN_ALT, LIVE_SUB_OUT_ALT


def parse_match_events(soup: BeautifulSoup) -> list[dict[str, Any]]:
    """Every card and substitution on the page, ordered by when it happened.

    An empty list is a match without either or a page whose events never rendered; the caller
    tells them apart as the goal scrape does, by whether anything came back for the match.

    Returns:
        One dict per event, with the fields of `domain/event.py:Event` but the two ids.
    """

    found: list[dict[str, Any]] = []
    for row in live_rows.iter_rows(soup):
        if row.kind not in EVENT_KINDS or row.side is None:
            continue
        if row.minute > MAX_MINUTE or row.stoppage > MAX_STOPPAGE:
            continue

        player, player_off = _players(row)
        found.append(
            {
                "minute": row.minute,
                "stoppage": row.stoppage,
                "side": row.side,
                "kind": row.kind,
                "player": player,
                "player_off": player_off,
            }
        )

    ordered = _dedupe(found)
    for index, event in enumerate(ordered, 1):
        event["event_index"] = index

    return ordered


def _dedupe(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse the same event reported twice, then order by when it happened.

    Some pages render the event list twice (a summary and a commentary feed), so one booking
    arrives as two identical rows, which de-duplicating by node identity cannot catch."""

    unique: dict[tuple[Any, ...], dict[str, Any]] = {}
    for event in sorted(events, key=_when):
        # Two players of one side can be booked in the same minute, so the players are part of
        # the key: a real pair differs in a name, a double render does not.
        key = (
            event["minute"],
            event["stoppage"],
            event["side"],
            event["kind"],
            event["player"],
            event["player_off"],
        )
        unique.setdefault(key, event)

    return sorted(unique.values(), key=_when)


def _when(event: dict[str, Any]) -> tuple[int, int]:
    """An event's sort key: its minute, then its stoppage."""

    return (event["minute"], event["stoppage"])


def _players(row: live_rows.LiveRow) -> tuple[str | None, str | None]:
    """(subject, player_off); for a card the subject is the booked player. A name the page
    does not show is None. A substitution's links go to the marker ("Sub in", "Sub out") that
    last preceded them; a page without markers falls back to document order, in then out."""

    cell = row.content_cell()
    if cell is None:
        return None, None

    names = [a.get_text(strip=True) for a in cell.find_all("a") if a.get_text(strip=True)]
    first = names[0] if names else None
    if row.kind != SUBSTITUTION:
        return first, None

    on, off = _by_marker(cell)
    if on is not None or off is not None:
        return on, off

    return first, (names[1] if len(names) > 1 else None)


def _by_marker(cell: Tag) -> tuple[str | None, str | None]:
    """The players on and off, each link given to the last marker seen before it; None for a
    side that no marked link names."""

    on: str | None = None
    off: str | None = None
    marker: str | None = None
    for node in cell.find_all([LIVE_EVENT_ICON, "a"]):
        if node.name == LIVE_EVENT_ICON:
            alt = node.get("alt")
            if isinstance(alt, str) and alt.strip() in (LIVE_SUB_IN_ALT, LIVE_SUB_OUT_ALT):
                marker = alt.strip()
            continue

        name = node.get_text(strip=True)
        if not name:
            continue

        if marker == LIVE_SUB_IN_ALT and on is None:
            on = name
        elif marker == LIVE_SUB_OUT_ALT and off is None:
            off = name

    return on, off
