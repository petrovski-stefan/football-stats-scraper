"""Parsers for the match detail page (`/match/h2h-<id>` on `constants.MATCH_HOST`).

Each parser takes a BeautifulSoup of the rendered page (or a section Tag) and
returns a flat dict of features. List sections (recent form, H2H) are reduced to
per-match mini-records and then aggregated into wide features. Everything is
best-effort and nullable — a section may be missing on a given page.
"""

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from bs4 import BeautifulSoup, Tag

from domain import stats
from domain.columns import MATCHES_PER_SECTION, PER_MATCH_FIELDS
from scrapers.constants import (
    DETAIL_FIXTURE_AWAY,
    DETAIL_FIXTURE_HOME,
    DETAIL_GUESS_BOX,
    DETAIL_H2H_COMPARE_BAR,
    DETAIL_ODDS_1X2_CELLS,
    DETAIL_ODDS_LATER_ROWS,
    DETAIL_ODDS_TABLE_CANDIDATES,
    DETAIL_ODDS_TABLE_MARKERS,
    DETAIL_STRENGTH_BLOCK,
    HIST_CORNER_TD,
    HIST_DATE,
    HIST_FT_SCORE,
    HIST_HT_SCORE,
    HIST_LEAGUE_ID_ATTR,
    HIST_LEAGUE_TD,
    HIST_MATCH_ID_ATTR,
    HIST_ODDS_TDS,
    HIST_TEAM_LINKS,
    PREFERRED_BOOKMAKER,
)
from scrapers.parsers import attr, parse_float, parse_score, tag_text

_TEAM_ID_RE = re.compile(r"soccerDbPage\.team\((\d+)\)")
_PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_DAYS_RE = re.compile(r"(\d+)\s*Day")

# The `form` string keeps this many results (W, D or L), the most recent first (set on
# 2026-07-26 with the detail scraper; no measurement on record).
FORM_LENGTH = 6

# The recent-form fields read a side's last 10 history matches (set with the detail scraper,
# 2026-07-26).
RECENT_WINDOW = 10

# The decimals kept in a stored rate or mean (set on 2026-07-26 with the detail scraper; no
# measurement on record).
STORED_DECIMALS = 3


@dataclass(frozen=True)
class HistoryRecord:
    """One played match of a v1/v2/v3 history table, as the page shows it.

    `match_id`, `league_id`, `date` and `league` are None when the row does not carry them; an
    odds price or a corner pair is None when its cell holds none.
    """

    match_id: str | None
    league_id: int | None
    home_id: int
    away_id: int
    home_name: str
    away_name: str
    ft_home: int
    ft_away: int
    ht_home: int
    ht_away: int
    ft_score: str
    ht_score: str
    date: str | None
    league: str | None
    odds_home: float | None
    odds_draw: float | None
    odds_away: float | None
    corner_ft: tuple[int, int] | None
    corner_ht: tuple[int, int] | None


# --- history rows (recent form / H2H) ----------------------------------------
def parse_history_row(row: Tag) -> HistoryRecord | None:
    """One v1/v2/v3 table row as a history record. None if it is not a played match."""

    ft_raw = tag_text(row.select_one(HIST_FT_SCORE))
    ht_raw = tag_text(row.select_one(HIST_HT_SCORE)).strip("()")
    ft = parse_score(ft_raw)
    ht = parse_score(ht_raw)
    if ft is None or ht is None:
        return None

    links = row.select(HIST_TEAM_LINKS)
    if len(links) < 2:
        return None

    home_id = _team_id(links[0])
    away_id = _team_id(links[1])
    if home_id is None or away_id is None:
        return None

    cells = row.find_all("td")
    league_cell = cells[HIST_LEAGUE_TD] if len(cells) > HIST_LEAGUE_TD else None
    corner_ft, corner_ht = _parse_pair_cell(
        tag_text(cells[HIST_CORNER_TD]) if len(cells) > HIST_CORNER_TD else ""
    )
    odds: list[float | None] = []
    for index in HIST_ODDS_TDS:
        odds.append(parse_float(tag_text(cells[index])) if len(cells) > index else None)

    return HistoryRecord(
        # The referenced match's own id, carried on the row. This is what lets a history
        # row be joined to anything else -- goal timings in particular.
        match_id=attr(row, HIST_MATCH_ID_ATTR),
        league_id=_row_league_id(row),
        home_id=home_id,
        away_id=away_id,
        home_name=tag_text(links[0]),
        away_name=tag_text(links[1]),
        ft_home=ft[0],
        ft_away=ft[1],
        ht_home=ht[0],
        ht_away=ht[1],
        ft_score=ft_raw,
        ht_score=ht_raw,
        date=attr(row.select_one(HIST_DATE), "data-t"),
        league=_league_name(league_cell),
        odds_home=odds[0],
        odds_draw=odds[1],
        odds_away=odds[2],
        corner_ft=corner_ft,
        corner_ht=corner_ht,
    )


def _league_name(league_cell: Tag | None) -> str | None:
    """The competition's name in a history row's league cell, from its `title` or else its
    text; None without the cell or a name."""

    if league_cell is None:
        return None

    return attr(league_cell, "title") or tag_text(league_cell) or None


def _row_league_id(row: Tag) -> int | None:
    """The competition id carried on a history row (36 = EPL, 90 = FA Cup), None without one."""

    raw = attr(row, HIST_LEAGUE_ID_ATTR)

    return int(raw) if raw and raw.isdigit() else None


def _parse_pair_cell(
    text: str,
) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    """Parse a 'FT (HT)' cell like '5-2 (2-0)' into ((5,2),(2,0)); a part that does not parse
    is None."""

    ft_part = text.split("(")[0]
    ht_part = text[text.find("(") + 1 : text.find(")")] if "(" in text else ""

    return parse_score(ft_part), parse_score(ht_part)


def rows_to_records(rows: list[Tag]) -> list[HistoryRecord]:
    """The parsed history rows, without the rows that do not parse."""

    records = [parse_history_row(r) for r in rows]

    return [r for r in records if r is not None]


def subject_team_id(records: list[HistoryRecord]) -> int | None:
    """The team common to (most of) the rows, whose form the table shows; None without rows."""

    if not records:
        return None

    counter: Counter[int] = Counter()
    for record in records:
        counter[record.home_id] += 1
        counter[record.away_id] += 1

    return counter.most_common(1)[0][0]


def _subject_goals(record: HistoryRecord, subject_id: int) -> tuple[int, int]:
    """The subject team's goals for and against in one history match, at full time."""

    if record.home_id == subject_id:
        return record.ft_home, record.ft_away

    return record.ft_away, record.ft_home


def aggregate_form(
    records: list[HistoryRecord], subject_id: int | None, window: int | None = None
) -> dict[str, Any]:
    """The form fields of a subject team over its records (most recent first), or over the
    first `window` of them. `subject_id` None, or no record, gives the empty fields; `window`
    None reads every record."""

    window_records = records[:window] if window else records
    played = len(window_records)
    if played == 0 or subject_id is None:
        return _empty_form()

    tally: Counter[str] = Counter()
    form_letters: list[str] = []
    goals_for_total = goals_against_total = over25 = btts = points_total = 0
    for record in window_records:
        goals_for, goals_against = _subject_goals(record, subject_id)

        goals_for_total += goals_for
        goals_against_total += goals_against
        points_total += stats.points(goals_for, goals_against)
        outcome = stats.team_result(goals_for, goals_against)
        tally[outcome] += 1
        form_letters.append(outcome)

        if stats.is_over(record.ft_home + record.ft_away):
            over25 += 1
        if stats.is_btts(record.ft_home, record.ft_away):
            btts += 1

    return {
        "played": played,
        "wins": tally["W"],
        "draws": tally["D"],
        "losses": tally["L"],
        "ppg": round(points_total / played, STORED_DECIMALS),
        "gf_avg": round(goals_for_total / played, STORED_DECIMALS),
        "ga_avg": round(goals_against_total / played, STORED_DECIMALS),
        "over25_rate": round(over25 / played, STORED_DECIMALS),
        "btts_rate": round(btts / played, STORED_DECIMALS),
        "form": "".join(form_letters[:FORM_LENGTH]),
    }


def _empty_form() -> dict[str, Any]:
    """The form fields of a section with no history rows: 0 played, every other field None."""

    return {
        "played": 0,
        "wins": None,
        "draws": None,
        "losses": None,
        "ppg": None,
        "gf_avg": None,
        "ga_avg": None,
        "over25_rate": None,
        "btts_rate": None,
        "form": None,
    }


def aggregate_recent(
    records: list[HistoryRecord], subject_id: int | None, side: str
) -> dict[str, Any]:
    """Recent-form aggregate features for one side ('home'/'away'); all empty when
    `subject_id` is None."""

    venue_is_home = side == "home"
    venue_records = [r for r in records if (r.home_id == subject_id) == venue_is_home]

    form = aggregate_form(records, subject_id, window=RECENT_WINDOW)
    venue_form = aggregate_form(venue_records, subject_id, window=RECENT_WINDOW)
    recent = {f"{side}_recent_{name}": value for name, value in form.items()}
    recent[f"{side}_recent_venue_ppg"] = venue_form["ppg"]
    recent[f"{side}_recent_venue_over25_rate"] = venue_form["over25_rate"]

    return recent


def aggregate_h2h(records: list[HistoryRecord], subject_id: int | None) -> dict[str, Any]:
    """Head-to-head aggregate features, oriented to the current home team. `subject_id` None
    takes the team common to the records."""

    subject = subject_id if subject_id is not None else subject_team_id(records)
    played = len(records)
    if played == 0 or subject is None:
        return {
            "h2h_played": 0,
            "h2h_home_team_wins": None,
            "h2h_draws": None,
            "h2h_away_team_wins": None,
            "h2h_over25_rate": None,
            "h2h_btts_rate": None,
            "h2h_avg_total_goals": None,
        }

    # The subject is the current home team, so its wins are the home team's wins.
    tally: Counter[str] = Counter()
    over25 = btts = total = 0
    for record in records:
        tally[stats.team_result(*_subject_goals(record, subject))] += 1
        total += record.ft_home + record.ft_away
        over25 += stats.is_over(record.ft_home + record.ft_away)
        btts += stats.is_btts(record.ft_home, record.ft_away)

    return {
        "h2h_played": played,
        "h2h_home_team_wins": tally["W"],
        "h2h_draws": tally["D"],
        "h2h_away_team_wins": tally["L"],
        "h2h_over25_rate": round(over25 / played, STORED_DECIMALS),
        "h2h_btts_rate": round(btts / played, STORED_DECIMALS),
        "h2h_avg_total_goals": round(total / played, STORED_DECIMALS),
    }


# --- per-match flattening (home_lastN_ / away_lastN_ / h2h_lastN_) ------------
def flatten_history(
    records: list[HistoryRecord], subject_id: int | None, section: str
) -> dict[str, Any]:
    """Flatten each of the first MATCHES_PER_SECTION records into its own column block.

    `section` is one of 'home'/'away'/'h2h'; index 1 = most recent. Missing matches (fewer
    than the fixed count), or `subject_id` None, give all-None blocks for a stable schema.
    """

    blocks: dict[str, Any] = {}
    for i in range(1, MATCHES_PER_SECTION + 1):
        record = records[i - 1] if i - 1 < len(records) else None
        blocks.update(_flatten_one(record, subject_id, f"{section}_last{i}_"))

    return blocks


def _side_of(pair: tuple[int, int] | None, index: int) -> int | None:
    """One side of a parsed `ft (ht)` corner cell, or None when the cell was absent."""

    return pair[index] if pair else None


def _flatten_one(
    record: HistoryRecord | None, subject_id: int | None, prefix: str
) -> dict[str, Any]:
    """One history match as its `<prefix><field>` columns, seen from the subject team.

    Every field is None when the match (`record`) or the subject team (`subject_id`) is None.
    """

    if record is None or subject_id is None:
        return {f"{prefix}{field}": None for field in PER_MATCH_FIELDS}

    subject_home = record.home_id == subject_id
    goals_for, goals_against = _subject_goals(record, subject_id)
    total = record.ft_home + record.ft_away
    corner_ft = record.corner_ft
    team_result = stats.team_result(goals_for, goals_against)

    fields = {
        "match_id": record.match_id,
        "league_id": record.league_id,
        "date": record.date,
        "league": record.league,
        "is_home": subject_home,
        "opponent": record.away_name if subject_home else record.home_name,
        "result": team_result,
        "ht_score": record.ht_score,
        "ft_score": record.ft_score,
        "ht_home_goals": record.ht_home,
        "ht_away_goals": record.ht_away,
        "ft_home_goals": record.ft_home,
        "ft_away_goals": record.ft_away,
        "total_goals": total,
        "ht_result": stats.one_x_two(record.ht_home, record.ht_away),
        "ft_result": stats.one_x_two(record.ft_home, record.ft_away),
        "over_25": stats.is_over(total),
        "btts": stats.is_btts(record.ft_home, record.ft_away),
        "is_comeback": stats.is_comeback(
            record.ht_home, record.ht_away, record.ft_home, record.ft_away
        ),
        "odds_home": record.odds_home,
        "odds_draw": record.odds_draw,
        "odds_away": record.odds_away,
        "corners_ft_home": _side_of(corner_ft, 0),
        "corners_ft_away": _side_of(corner_ft, 1),
        "corners_ht_home": _side_of(record.corner_ht, 0),
        "corners_ht_away": _side_of(record.corner_ht, 1),
        "corners_total": (corner_ft[0] + corner_ft[1]) if corner_ft else None,
    }

    return {f"{prefix}{field}": fields[field] for field in PER_MATCH_FIELDS}


# --- odds comparison ----------------------------------------------------------
def parse_odds_1x2(soup: BeautifulSoup) -> dict[str, Any]:
    """1X2 initial + live odds from the preferred bookmaker (else first listed)."""

    odds_table = _find_odds_table(soup)
    empty = {
        "odds_bookmaker": None,
        "odds1x2_init_home": None,
        "odds1x2_init_draw": None,
        "odds1x2_init_away": None,
        "odds1x2_live_home": None,
        "odds1x2_live_draw": None,
        "odds1x2_live_away": None,
    }

    if odds_table is None:
        return empty

    initial_rows = _bookmaker_initial_rows(odds_table)
    if not initial_rows:
        return empty

    initial_row = next(
        (r for name, r in initial_rows if name.lower() == PREFERRED_BOOKMAKER.lower()),
        initial_rows[0][1],
    )
    bookmaker = next((name for name, r in initial_rows if r is initial_row), None)

    initial = _row_1x2(initial_row)
    live_row = initial_row.find_next_sibling("tr")
    live = _row_1x2(live_row) if isinstance(live_row, Tag) else _Prices1x2(None, None, None)

    return {
        "odds_bookmaker": bookmaker,
        "odds1x2_init_home": initial.home,
        "odds1x2_init_draw": initial.draw,
        "odds1x2_init_away": initial.away,
        "odds1x2_live_home": live.home,
        "odds1x2_live_draw": live.draw,
        "odds1x2_live_away": live.away,
    }


def _find_odds_table(soup: BeautifulSoup) -> Tag | None:
    """The page's 1X2 odds table, None when the page has none."""

    for candidate_table in soup.select(DETAIL_ODDS_TABLE_CANDIDATES):
        text = candidate_table.get_text()
        if all(marker in text for marker in DETAIL_ODDS_TABLE_MARKERS):
            return candidate_table

    return None


def _bookmaker_initial_rows(odds_table: Tag) -> list[tuple[str, Tag]]:
    """(company_name, initial_row) for each bookmaker block in the odds table."""

    initial_rows: list[tuple[str, Tag]] = []
    for table_row in odds_table.select("tr"):
        if not table_row.select(DETAIL_ODDS_1X2_CELLS):
            continue

        first = table_row.find("td")
        name = tag_text(first if isinstance(first, Tag) else None)
        if name and name not in DETAIL_ODDS_LATER_ROWS:
            initial_rows.append((name, table_row))

    return initial_rows


@dataclass(frozen=True)
class _Prices1x2:
    """One bookmaker row's home, draw and away prices; None where a cell holds no number."""

    home: float | None
    draw: float | None
    away: float | None


def _row_1x2(row: Tag) -> _Prices1x2:
    """A bookmaker row's home, draw and away prices; all None when it has fewer than three."""

    cells = row.select(DETAIL_ODDS_1X2_CELLS)
    if len(cells) < 3:
        return _Prices1x2(None, None, None)

    home, draw, away = (parse_float(attr(cell, "data-o") or tag_text(cell)) for cell in cells[:3])

    return _Prices1x2(home=home, draw=draw, away=away)


# --- analysis blocks (best-effort) -------------------------------------------
def parse_strength(soup: BeautifulSoup) -> dict[str, Any]:
    """Strength split (home vs away) and H2H-comparison percentages."""

    strength: dict[str, Any] = {
        "strength_home": None,
        "strength_away": None,
        "h2h_compare_home_pct": None,
        "h2h_compare_away_pct": None,
    }

    block = soup.select_one(DETAIL_STRENGTH_BLOCK)
    if block is not None:
        strength_values = re.findall(r"\b(\d{1,3})\b", block.get_text())

        # The headline split is the first "NN NN" pair after the team names.
        if len(strength_values) >= 2:
            strength["strength_home"] = int(strength_values[0])
            strength["strength_away"] = int(strength_values[1])

    compare_bar = soup.select_one(DETAIL_H2H_COMPARE_BAR)
    if compare_bar is not None:
        percentages = _PERCENT_RE.findall(compare_bar.get_text())
        if len(percentages) >= 2:
            strength["h2h_compare_home_pct"] = float(percentages[0])
            strength["h2h_compare_away_pct"] = float(percentages[1])

    return strength


def parse_guess(soup: BeautifulSoup) -> dict[str, Any]:
    """Crowd 'Who will win?' percentages (home / away)."""

    guess: dict[str, Any] = {"guess_home_pct": None, "guess_away_pct": None}

    box = soup.select_one(DETAIL_GUESS_BOX)
    if box is not None:
        percentages = _PERCENT_RE.findall(box.get_text())
        if len(percentages) >= 2:
            guess["guess_home_pct"] = float(percentages[0])
            guess["guess_away_pct"] = float(percentages[-1])

    return guess


def parse_fixtures(soup: BeautifulSoup) -> dict[str, Any]:
    """Days until each team's next fixture (congestion and rest), best effort.

    In the "Fixture" widget: the first table of each class (`team-table-home`, `-guest`) with an
    "N Days" countdown, because other widgets reuse the classes; rows run soonest first."""

    fixture_days: dict[str, Any] = {"home_next_fixture_days": None, "away_next_fixture_days": None}

    for key, selector in (
        ("home_next_fixture_days", DETAIL_FIXTURE_HOME),
        ("away_next_fixture_days", DETAIL_FIXTURE_AWAY),
    ):
        for fixture_table in soup.select(selector):
            found = _DAYS_RE.search(fixture_table.get_text())
            if found:
                fixture_days[key] = int(found.group(1))
                break

    return fixture_days


def _team_id(tag: Tag) -> int | None:
    """The team id in the tag's `onclick`, None when it has none."""

    found = _TEAM_ID_RE.search(attr(tag, "onclick") or "")

    return int(found.group(1)) if found else None
