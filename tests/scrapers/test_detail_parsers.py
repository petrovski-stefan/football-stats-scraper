"""`scrapers/detail_parsers.py`: the record-level helpers, and the 1X2 odds of a page fragment.

The helpers turn parsed history rows ("mini-records") into aggregates and per-match column
blocks. Team 1 is the subject team throughout; teams 2-4 are its opponents.
"""

from itertools import product

import pytest
from bs4 import BeautifulSoup

from domain.columns import MATCHES_PER_SECTION, PER_MATCH_FIELDS
from scrapers import detail_parsers
from scrapers.constants import PREFERRED_BOOKMAKER
from scrapers.detail_parsers import HistoryRecord

# A made-up odds table in the page's layout: a header, then each bookmaker's initial row with
# the live row after it. The preferred bookmaker is the second block.
_ODDS_TABLE = f"""
<table class="team-table-other">
  <tr><td>Company</td><td>1X2</td></tr>
  <tr><td>Other</td><td data-e="1">1.50</td><td data-e="1">4.00</td><td data-e="1">6.00</td></tr>
  <tr><td>Live</td><td data-e="1">1.55</td><td data-e="1">3.90</td><td data-e="1">5.80</td></tr>
  <tr><td>{PREFERRED_BOOKMAKER}</td>
    <td data-e="1" data-o="2.10">x</td><td data-e="1" data-o="3.40">x</td>
    <td data-e="1" data-o="3.25">x</td></tr>
  <tr><td>Live</td><td data-e="1">1.95</td><td data-e="1">3.60</td><td data-e="1">3.80</td></tr>
</table>
"""


def _record(
    home_id: int,
    away_id: int,
    ft: tuple[int, int],
    corner_ft: tuple[int, int] | None = None,
) -> HistoryRecord:
    """One parsed history row, 0-0 at half-time; `corner_ft` None means no corners shown."""

    return HistoryRecord(
        match_id=f"{home_id}-{away_id}",
        league_id=1,
        date="2026-01-03 15:00:00",
        league="Test League",
        home_id=home_id,
        away_id=away_id,
        home_name=f"Team {home_id}",
        away_name=f"Team {away_id}",
        ht_score="0-0",
        ft_score=f"{ft[0]}-{ft[1]}",
        ht_home=0,
        ht_away=0,
        ft_home=ft[0],
        ft_away=ft[1],
        odds_home=2.0,
        odds_draw=3.0,
        odds_away=4.0,
        corner_ft=corner_ft,
        corner_ht=None,
    )


# Most recent first: a home win 2-1, an away draw 1-1, a home loss 0-3.
RECORDS = [_record(1, 2, (2, 1)), _record(3, 1, (1, 1)), _record(1, 4, (0, 3))]

# A made-up played history row in the page's layout, without the match id, league id and
# date attributes and with an empty league cell.
_BARE_HISTORY_ROW = """
<table><tr>
  <td></td><td></td>
  <td><a onclick="soccerDbPage.team(7)">Seven</a></td>
  <td><span class="fscore_1">2-1</span><span class="hscore_1">(1-1)</span></td>
  <td><a onclick="soccerDbPage.team(8)">Eight</a></td>
  <td>5-2 (2-0)</td><td>1.90</td><td>3.50</td><td>4.20</td>
</tr></table>
"""


def test_a_history_row_without_its_attributes_keeps_them_missing() -> None:
    row = BeautifulSoup(_BARE_HISTORY_ROW, "html.parser").select_one("tr")
    assert row is not None

    record = detail_parsers.parse_history_row(row)

    assert record is not None
    assert (record.match_id, record.league_id, record.date, record.league) == (None,) * 4
    assert (record.home_id, record.away_id, record.ft_home, record.ht_away) == (7, 8, 2, 1)
    assert (record.corner_ft, record.odds_away) == ((5, 2), 4.20)


def test_subject_team_id_is_the_team_in_most_rows() -> None:
    assert detail_parsers.subject_team_id(RECORDS) == 1
    assert detail_parsers.subject_team_id([]) is None


def test_aggregate_form_sums_the_subject_teams_matches() -> None:
    form = detail_parsers.aggregate_form(RECORDS, subject_id=1)

    assert form == {
        "played": 3,
        "wins": 1,
        "draws": 1,
        "losses": 1,
        "ppg": round(4 / 3, detail_parsers.STORED_DECIMALS),
        "gf_avg": 1.0,
        "ga_avg": round(5 / 3, detail_parsers.STORED_DECIMALS),
        "over25_rate": round(2 / 3, detail_parsers.STORED_DECIMALS),
        "btts_rate": round(2 / 3, detail_parsers.STORED_DECIMALS),
        "form": "WDL",
    }


def test_aggregate_form_window_keeps_the_most_recent() -> None:
    form = detail_parsers.aggregate_form(RECORDS, subject_id=1, window=2)
    assert (form["played"], form["form"]) == (2, "WD")


@pytest.mark.parametrize(("records", "subject"), [([], 1), (RECORDS, None)])
def test_aggregate_form_without_data_is_all_none(
    records: list[HistoryRecord], subject: int | None
) -> None:
    form = detail_parsers.aggregate_form(records, subject)
    assert form["played"] == 0
    assert all(value is None for key, value in form.items() if key != "played")


def test_aggregate_recent_adds_the_venue_split() -> None:
    recent = detail_parsers.aggregate_recent(RECORDS, subject_id=1, side="home")
    assert all(key.startswith("home_recent_") for key in recent)
    assert recent["home_recent_played"] == 3

    # Only the two matches team 1 played at home: a win and a loss, both 3 goals.
    assert recent["home_recent_venue_ppg"] == 1.5
    assert recent["home_recent_venue_over25_rate"] == 1.0


def test_aggregate_h2h_counts_wins_from_the_home_teams_side() -> None:
    h2h = detail_parsers.aggregate_h2h(RECORDS, subject_id=1)

    assert h2h == {
        "h2h_played": 3,
        "h2h_home_team_wins": 1,
        "h2h_draws": 1,
        "h2h_away_team_wins": 1,
        "h2h_over25_rate": round(2 / 3, detail_parsers.STORED_DECIMALS),
        "h2h_btts_rate": round(2 / 3, detail_parsers.STORED_DECIMALS),
        "h2h_avg_total_goals": round(8 / 3, detail_parsers.STORED_DECIMALS),
    }


def test_aggregate_h2h_without_records_is_all_none() -> None:
    h2h = detail_parsers.aggregate_h2h([], subject_id=1)
    assert h2h["h2h_played"] == 0
    assert all(value is None for key, value in h2h.items() if key != "h2h_played")


def test_flatten_history_has_a_fixed_schema() -> None:
    flat = detail_parsers.flatten_history(RECORDS[:2], subject_id=1, section="home")

    assert set(flat) == {
        f"home_last{slot}_{field}"
        for slot, field in product(range(1, MATCHES_PER_SECTION + 1), PER_MATCH_FIELDS)
    }

    # Blocks past the available matches are present but empty.
    assert all(value is None for key, value in flat.items() if key.startswith("home_last3_"))


def test_flatten_history_orients_each_block_to_the_subject() -> None:
    records = [_record(1, 2, (2, 1), corner_ft=(5, 3)), _record(3, 1, (1, 1))]
    flat = detail_parsers.flatten_history(records, subject_id=1, section="away")

    assert flat["away_last1_is_home"] is True
    assert flat["away_last1_opponent"] == "Team 2"
    assert flat["away_last1_result"] == "W"
    assert flat["away_last1_corners_total"] == 8

    assert flat["away_last2_is_home"] is False
    assert flat["away_last2_opponent"] == "Team 3"
    assert flat["away_last2_result"] == "D"
    assert flat["away_last2_corners_total"] is None


def test_flatten_history_without_subject_is_empty() -> None:
    flat = detail_parsers.flatten_history(RECORDS, subject_id=None, section="h2h")
    assert all(value is None for value in flat.values())


def test_odds_1x2_reads_the_preferred_bookmaker_and_its_live_row() -> None:
    odds = detail_parsers.parse_odds_1x2(BeautifulSoup(_ODDS_TABLE, "html.parser"))

    assert odds == {
        "odds_bookmaker": PREFERRED_BOOKMAKER,
        "odds1x2_init_home": 2.10,
        "odds1x2_init_draw": 3.40,
        "odds1x2_init_away": 3.25,
        "odds1x2_live_home": 1.95,
        "odds1x2_live_draw": 3.60,
        "odds1x2_live_away": 3.80,
    }


def test_odds_1x2_of_a_row_with_too_few_cells_is_empty() -> None:
    table = """
    <table class="team-table-other">
      <tr><td>Company</td><td>1X2</td></tr>
      <tr><td>Other</td><td data-e="1">1.50</td><td data-e="1">4.00</td></tr>
    </table>
    """

    odds = detail_parsers.parse_odds_1x2(BeautifulSoup(table, "html.parser"))

    assert odds["odds_bookmaker"] == "Other"
    assert [odds["odds1x2_init_home"], odds["odds1x2_live_home"]] == [None, None]
