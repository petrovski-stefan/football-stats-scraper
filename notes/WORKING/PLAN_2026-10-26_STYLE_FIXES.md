# PLAN — the style fixes from the strict check of 2026-10-26

**Group: Working.** Edit it in place, and keep it current. Move done items to `notes/LOG/MIGRATIONS.md`.

**Written in ASD-STE100 Simplified Technical English.** Short sentences, one idea each.

**Status: IN PROGRESS.** The user asked for this plan on 2026-10-26, and gives the groups to fix one by one.

**Why:** a strict, read-only check of all `.py` files against `CODING_STYLE.md` found 9 groups of breaches. A second strict check found groups 10–14. A third strict check, on 2026-10-27, found groups 15–21 and one more item of group 3. A fourth strict check, on 2026-10-27, found groups 22 and 23. A fifth strict check, on 2026-10-27, found more items of groups 3, 15 and 16. Groups 2, 3, 10, 15, 16, 17 and 22 break a Must rule (`CODING_STYLE.md` §1). Groups 7, 8, 11, 13, 14, 18–21 and 23 break a Default rule. Groups 1, 4, 5, 6, 7, 8, 9, 11, 12, 13 and 14, the §5 item, and parts of groups 2 and 3 are done (`notes/LOG/MIGRATIONS.md`, 2026-10-26). Groups 17–21 and 23, the new-pipeline items of group 22, and one item of group 2 are done (`notes/LOG/MIGRATIONS.md`, 2026-10-27).

**Scope:** about 80 % of the breaches are in the old pipeline. The old pipeline is `features/{engine,enrich,events,goals,history,chain}.py`, `scrapers/{detail,detail_parsers,goals,goal_parsers,event_parsers,live_rows,browser_pool}.py`, `domain/{match_detail,goal,event}.py` and `qa/{league,detail,goals,events}.py`. Root `CLAUDE.md` keeps it until the steps P4–P5 of `PLAN_2026-10-05_STAGED_PIPELINE.md`. `CODING_STYLE.md` §1 says: code that nobody changes stays as it is. Thus, fix an old-pipeline item when P4–P5 change its function, or in a clean-up pass of its own.

---

## The 100 % gate (the user, 2026-10-27)

- The user writes new code again only when the project follows `CODING_STYLE.md` 100 %. Root `CLAUDE.md` ("Readability") holds this rule.
- **The unit is an item:** a module, a class or a function, tests included. An item passes when it breaks no Must. A Markdown file passes when it follows the spelling rule (§3.1).
- §10 and the "a failure raises" part of §9 are not counted. Groups 2, 10 and 15 of this plan are such items.
- The clean-up is not new code: the style script, the fixes and the spelling migration.
- The old pipeline counts too. Thus the gate applies to it before P4–P5.
- `/style-check` measures the gate (`.claude/skills/style-check/`). Its scan on 2026-10-27, after the spelling migration: 1,425 code items, and 87.4 % of them pass. The new pipeline has 83.3 %, the old pipeline 76.1 % and the tests 94.2 %. All 79 Markdown files pass. These numbers are a ceiling: the rules that only a reader can decide are not in them.
- The largest rules in that scan: a chosen number without a source (74), `None` not explained (32), a generic name (26), an option that no caller uses (23) and a comprehension (20).

### Steps

1. Read every file for the Musts that only a reader can decide (`/style-check <package>`). Do one package in each session, and tick each file here.
2. Fix the items until all of them pass. Do the new pipeline and the tests first.

### Read pass

The scan finds its own breaches again on each run, so only the breaches of the read pass are listed here.

- [x] `domain/` (2026-10-27): read and fixed. All 81 items pass (`notes/LOG/MIGRATIONS.md`, 2026-10-27).
- [x] `scrapers/` (2026-10-28): read and fixed. The scan passes all 169 items (`notes/LOG/MIGRATIONS.md`, 2026-10-28). One item is open:
  - **Decision for the user:** are the names of the page's own attributes (`matchid`, `data-t`, `data-o`, `data-st-sub`, `stage`, `round`, `score`) selectors, so that they go to `scrapers/constants.py` (10 sites)? Are plain HTML names (`td`, `tr`, `a`, `span`, `class`, `alt`, `title`, `onclick`, `textContent`) an exception kind of §9 (18 sites)? This also answers the `"span"` item of group 16.
- [x] `features/` (2026-11-07): read and fixed. The scan passes all 120 items of `features/` (`notes/LOG/MIGRATIONS.md`, 2026-11-07).
- [x] `analysis/` (2026-11-07): read and fixed. The scan passes all items of `analysis/` (`notes/LOG/MIGRATIONS.md`, 2026-11-07).
- [x] `ml/` (2026-11-07): read and fixed. The scan passes all items of `ml/` (`notes/LOG/MIGRATIONS.md`, 2026-11-07). A second read on 2026-11-07 found one open item:
  - `ml/rows.py:table_fields` and `record_fields` (§3.1): `_pg` in the field names that they make is a short form that is not on the list. The fix is `_per_game`. It changes the names in the printed SHAP tables and in `notes/ML/SCHEDULE/WHOLE_CORPUS/ALL/BEYOND_ODDS.md`.
- [x] `qa/` (2026-11-07): read and fixed. The scan passes all items of `qa/` (`notes/LOG/MIGRATIONS.md`, 2026-11-07).
- [x] `tests/` (2026-11-07): read and fixed. The scan passes all 709 items of the tests (`notes/LOG/MIGRATIONS.md`, 2026-11-07).

---

**The state on 2026-11-07:** the scan gives 100.0 % of 1,498 code items and 79 Markdown files, and every package has had its read pass. One question can still add breaches: the decision on page attribute names under `scrapers/` above (28 sites). The `_pg` item under `ml/` above is a breach that the scan does not find. The items that the gate does not count (`§10` and "a failure raises") stay open below.

## Method and measurements

- The check read 165 files (22,604 lines) on 2026-10-26, at commit `3d8941e`.
- Three AST and token sweeps found the candidates. Claude read each flagged site by hand and removed the false positives.
- These rules had 0 breaches: a blank line after each docstring, a blank line before each final `return`, the `_df` suffix (the 16 flags were functions with the same name), `_private` names across modules, wildcard imports, `raise` without `from` in an `except`, bare `except`, `# type: ignore` without an error code, test names as sentences, named Hypothesis strategies, assert messages in loops.
- Some counts come from a heuristic. Each such count says so. Do a check of each site before you change it.
- The second check ran on 2026-10-26, at commit `7658109`. It did all the sweeps of the first check again, and these sweeps too: names of 2 or 3 letters and short forms, nested comprehensions, nesting depth, fills with a fixed value, `except` blocks that return an empty value, arguments that a function changes, dynamic dispatch, and project numbers written again in tests.
- In the second check, these rules had 0 breaches: every function has a docstring, no docstring has more than 3 lines of prose, every `main` docstring starts with `Entry point:`, the blank lines after a docstring and before a final `return`, and one-letter names.
- In the second check, these flags were correct code: a parser that gives `None` for a page cell without a number, `fillna(0)` inside a sum that a mask limits, `rng`, `report.check(passed)`, `getattr` with a fixed field name, and the numbers in test data.
- The third check ran on 2026-10-27, at commit `5f8c321`. It read 165 files (23,150 lines). It did the sweeps of the first two checks again. It also did these sweeps: one-letter lambda parameters, walrus expressions, a `return` of 3 or more values, `date.today` and `datetime.now` outside `domain/clock.py`, file-name operations outside `domain/paths.py`, and comments with code directly above them.
- In the third check, these rules had 0 breaches: every function, class and module has a docstring; no docstring has more than 3 lines of prose; every `main` docstring starts with `Entry point:`; the blank lines after a docstring and before a final `return`; no double blank lines; a blank line after each guard; the `_df` suffix; `_private` names across modules; nested comprehensions; nested conditional expressions; custom decorators and inheritance; module-level mutable state; `raise` without `from` in an `except`.
- In the third check, these flags were correct code: 91 comments with code directly above them (all above module-level constants, thus outside the function scope of §5), a bare `df` in helpers that take any table, a `# type: ignore[arg-type]` on a deliberately wrong test input, the quarter-goal numbers `0.25` and `4` in the Asian settlement, and host names in docstrings.
- The fourth check ran on 2026-10-27, at commit `bd153b3`. It read 165 files (23,226 lines). The user searched for `for <one letter> in` in the editor and found many hits. An AST sweep then found every one-letter name: loop and comprehension targets, parameters, lambda parameters, `except … as` names, import aliases, `match` names, assignments, class fields and keyword arguments.
- In the fourth check, these flags were correct code: the 108 text hits (8 `for` loops with `_` or `i`, and 107 comprehensions, each on one line with one `for`), 9 loop indexes `i`, and the column names `h`, `d`, `a` in `tests/qa/test_odds.py` and `p` in `features/chain.py:132`.
- The second and third checks found no one-letter names. Their sweeps did not look at the fields of a class.
- The fifth check ran on 2026-10-27, at commit `a890ddf`. It read 165 files (23,245 lines). It did the sweeps of the first four checks again. It also did these sweeps: defaulted parameters that no caller gives, numeric constants without a comment that gives their source, the paths and names that a comment or docstring cites, British spelling, and Boolean names. Claude also read the new-pipeline scrapers, the stage builders and `domain/` line by line.
- In the fifth check, these rules had 0 breaches: every function, class and module has a docstring; no docstring has more than 3 lines of prose; every `main` docstring starts with `Entry point:`; every entry module ends with `Run:`; the blank lines after a docstring and before a final `return`; no double blank lines; one-letter names; the `_df` suffix; `_private` names across modules; wildcard imports; nested conditional expressions; comprehensions with 2 `for` or 2 `if`; walrus expressions; `global`; bare `except`; `# type: ignore` without an error code; cited paths and names that do not exist; test names as sentences; named Hypothesis strategies; assert messages in loops.
- In the fifth check, these flags were correct code: `"html.parser"` as a string, the XPath function `normalize-space`, pytest's `parametrize`, and the old-pipeline column names `favorite` and `favorite_odds` in `domain/columns.py`.

---

## Must rules

### 2. §10: errors

- `scrapers/detail.py:105` and `scrapers/goals.py:259` catch `Exception` around one job. The callers (`detail.py:142`, `goals.py:324`) log with `logger.warning`, so there is no traceback. The run does not exit non-zero at the end. §10 needs `logger.exception` and a non-zero exit (`scrapers/schedule.py:_run_job` is the model).

### 10. §9 and §10: a value that does not parse is read as missing

- `scrapers/goals.py:_as_int` catches `TypeError` and `ValueError` and returns `None`. Thus a `league_id` in a CSV that is not a number counts as missing, and nothing fails. §9 says: a file that does not parse raises.
- Decision for the user: does a bad id stop the run, or is it logged and skipped as one failed job (§10)?

### 15. §10: a scrape that fails gives an empty result (new pipeline)

The strict check of 2026-10-25 found the `_resolve_stages`, `_save`, `parse_final_table` and `split_league_season` items (its tier 6). The two checks of 2026-10-26 did not list them. The fifth check found the `_save` item again, and also the `switch_odds_type` and `_validate` items.

- `scrapers/schedule.py:166–176` (`_resolve_stages`): when the config and the page do not agree, it logs an error and returns `[]`. Then `_save` writes no file, and the `Outcome` has no error. Thus the run exits 0. §10 says: never return an empty result for an operation that failed.
- `scrapers/schedule.py:482–489` (`_save`): `save_unless_shrinking` returns `False` when it keeps the old, longer file. `_save` ignores this value. Thus the `Outcome` counts the matches as scraped, but no file was written.
- `scrapers/parsers.py:229–234` (`parse_final_table`): a missing title row or a changed header gives `[]`. `_read_final_table` (`scrapers/schedule.py:198–208`) gives no warning for this case. `qa/final_table.py` fails the missing table later, but the scrape counts as a success.
- `scrapers/schedule.py:136` (`scrape_league`) and `:359` (`_secondary_odds`) ignore the result of `switch_odds_type(driver, "1x2")`. The page opens on AH. If the switch fails, the parser reads the AH cells into the 1X2 columns. `drop_stale_odds` then empties these columns, and logs this only at INFO level. Thus a failure becomes a missing value (§9). `switch_odds_type` also gives `False` for an odds type that the page does not have.
- Decision for the user: does a failed switch to 1X2 stop its job, as one failed job (§10)?
- `scrapers/schedule.py:410–421` (`_validate`): a row that the stage-1 model refuses is dropped, with a warning. The summary gives the count, but the run exits 0. The league-season is then on disk, so a re-run does not try that row again. §9 says: a failure raises.
- Decision for the user: does a dropped row make its job fail, or is it logged and counted, as now?
- Decision for the user: `domain/paths.py:99` (`split_league_season`) and `:209` (`split_schedule_name`) return `(stem, "")` for a name that does not fit. The docstring says that this is deliberate ("crashes nothing"). §10 has no exception for it. Keep it as a guide exception, or raise?

### 16. §9: a rule outside its home (new pipeline)

- Do a check: `scrapers/parsers.py:232` and `:238` give the tag name `"span"` to `find_all` as a literal. §9 puts the DOM selectors in `scrapers/constants.py`. Is a bare tag name a selector? The decision on page attribute names in the read pass above also answers this item.

---

## Order

1. Group 10, after the user's decision.
2. Group 15. An item without a decision does not wait for the decisions.
3. The `"span"` item of group 16, with the decision on page attribute names.
4. The `_pg` item under `ml/`, when the user gives the go.
5. The other open item is in the old pipeline: group 2. Fix it with P4–P5, or in a clean-up pass of its own.
