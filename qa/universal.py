"""Dataset-agnostic checks: the ones that hold for any table this project writes, whatever
its columns mean.

Anything that needs to know what a column means belongs in the module of its file, such as
`qa/schedule.py`, `qa/stages.py` or `qa/league.py`.
"""

from collections.abc import Collection, Mapping, Sequence

import pandas as pd

from qa.report import Report

# The column that identifies a match in every file.
KEY = "match_id"

# A parser whose selector broke does not raise — the section is best-effort and nullable,
# so it silently yields a column of None. Any column this empty is treated as breakage.
# Legitimately sparse columns sit far below it (the deepest history blocks reach ~44%).
# The 95% itself: no measurement on record.
DEAD_COLUMN_THRESHOLD = 0.95
# A failure message names this many of the offending items, so that a long list does not
# bury the message (no measurement on record).
LISTED_IN_MESSAGE = 8


def check_not_empty(report: Report, df: pd.DataFrame) -> None:
    """The table holds rows: a file without any is a scrape that produced nothing."""

    report.check(not df.empty, "file has no rows")


def check_required_columns(report: Report, df: pd.DataFrame, expected: Sequence[str]) -> None:
    """Every column the schema declares is present.

    `scrapers/csv_io.py:write_ordered_csv` filters to the columns present in the frame,
    so a field that stops being produced disappears from the CSV without complaint.
    """

    missing = [c for c in expected if c not in df.columns]
    report.check(
        not missing,
        f"{len(missing)} declared column(s) missing: {missing[:LISTED_IN_MESSAGE]}"
        + (" ..." if len(missing) > LISTED_IN_MESSAGE else ""),
    )


def check_primary_key(report: Report, df: pd.DataFrame) -> None:
    """The `KEY` column exists, is fully populated, and identifies rows uniquely.

    Values are normalized to stripped strings first so the same id compares equal
    whatever dtype pandas inferred for a given file.
    """

    if KEY not in df.columns:
        report.fail(f"missing primary key column {KEY!r}")
        return

    column = df[KEY]
    null_count = int(column.isna().sum())
    report.check(null_count == 0, f"{null_count} rows with a null {KEY}")

    normalized = column.dropna().astype(str).str.strip()
    blank_count = int((normalized == "").sum())
    report.check(blank_count == 0, f"{blank_count} rows with a blank {KEY}")

    duplicate_count = int(normalized.duplicated().sum())
    report.check(duplicate_count == 0, f"{duplicate_count} duplicate {KEY}")


def check_unique_across(report: Report, ids: Mapping[str, Collection[str]]) -> None:
    """No id appears in more than one file. `ids` maps each file's name to its ids; a repeat
    inside one file is `check_primary_key`'s job.

    A match stored in two files is counted twice by anything that reads them together.
    """

    files: dict[str, list[str]] = {}
    for name, ids_in_file in ids.items():
        for key_value in set(ids_in_file):
            files.setdefault(key_value, []).append(name)

    shared = sorted((key_value, names) for key_value, names in files.items() if len(names) > 1)
    example = f", e.g. {shared[0][0]} in {shared[0][1]}" if shared else ""
    report.check(not shared, f"{len(shared)} {KEY} values in more than one file{example}")


def check_declared(
    report: Report, found: Mapping[str, Collection[str]], declared: Collection[str], what: str
) -> None:
    """Every file holds only declared values: a file left behind when its entry left the
    declaration (a league removed from the config) would still be read with the rest.

    Args:
        found: each file's name mapped to its values.
        what: names a stray value in the message.
    """

    allowed = set(declared)
    stray = sorted(name for name, values in found.items() if not set(values) <= allowed)
    report.check(not stray, f"{len(stray)} files with a {what} {stray[:LISTED_IN_MESSAGE]}")


def matches_with_fault(faults_by_match: Mapping[str, Collection[str]], fault: str) -> list[str]:
    """The matches whose faults include `fault`."""

    return [match_id for match_id, faults in faults_by_match.items() if fault in faults]


def check_no_dead_columns(
    report: Report,
    df: pd.DataFrame,
    *,
    optional: Collection[str] = (),
    threshold: float = DEAD_COLUMN_THRESHOLD,
) -> None:
    """No column is empty enough to indicate a broken parser selector.

    `optional` names columns the schema declares may legitimately be empty; it is a
    contract statement, not a place to park known-broken columns.
    """

    if df.empty:
        return

    empty_rate = df.isna().mean()
    too_empty = empty_rate[empty_rate >= threshold]
    dead = sorted(str(name) for name in too_empty.index if str(name) not in optional)
    report.check(
        not dead,
        f"{len(dead)} column(s) >= {threshold:.0%} empty (parser canary): "
        f"{dead[:LISTED_IN_MESSAGE]}" + (" ..." if len(dead) > LISTED_IN_MESSAGE else ""),
    )


def check_ids_covered(
    report: Report, expected: Collection[str], actual: Collection[str], subject: str
) -> None:
    """Every id in `expected` appears in `actual` — join/coverage completeness."""

    missing = set(expected) - set(actual)
    report.check(not missing, f"{len(missing)} ids missing from {subject}")


def check_attempt_log(
    report: Report, store_df: pd.DataFrame, attempt_log_df: pd.DataFrame, count_field: str
) -> None:
    """A global store and its attempt log agree: no id logged twice (re-scraped every run), no
    stored row without a log entry (a crash between the two appends), and each logged count
    equal to the rows stored (a partial write). The log is the resume key: a 0-0 stores no rows.

    Args:
        count_field: the log's column with each match's row count.
    """

    duplicate_count = int(attempt_log_df["match_id"].duplicated().sum())
    report.check(
        duplicate_count == 0,
        f"{duplicate_count} duplicate match_id in the attempt log (would re-scrape)",
    )

    logged = set(attempt_log_df["match_id"].astype(str))
    orphans = set(store_df["match_id"].astype(str)) - logged
    report.check(not orphans, f"{len(orphans)} matches have rows but no attempt-log entry")

    counted = store_df.groupby(store_df["match_id"].astype(str)).size().to_dict()
    claimed = dict(
        zip(
            attempt_log_df["match_id"].astype(str),
            [int(v) for v in attempt_log_df[count_field]],
            strict=True,
        )
    )
    mismatched = [m for m, n in claimed.items() if int(counted.get(m, 0)) != n]
    report.check(
        not mismatched,
        f"{len(mismatched)} matches where the attempt log's {count_field} disagrees with the rows",
    )
