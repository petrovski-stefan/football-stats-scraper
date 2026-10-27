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
- [x] `scrapers/` read on 2026-10-27, not fixed yet. The scan finds 44 breaches. The read pass finds these, by risk:
  - **No change to what the code does:**
    - `driver.py:350` (§7): the comment repeats the code, and does not say why a timeout is safe there.
    - `driver.py:67` (§6): `WINDOW_SIZE` has chosen numbers and no source.
    - `schedule.py:371` (§7): the comment repeats the next lines.
    - `csv_io.py:69` (§3.1): `old_len` is a short form. `detail.py:29` (§3.1): the import alias `dp` is a short form. `goals.py:146` (§3.1): `id_col` is a short form.
    - `parsers.py:243`, `schedule.py:388`, `detail_parsers.py:449` (§3.1): `numbers` is a type word. `detail_parsers.py:349`, `:391` (§3.1): `table` holds an HTML table, not a standings table.
    - `browser_pool.py:1` (§7): the module docstring tells the history of a change.
    - `detail.py:1`, `goals.py:1` (§7): the module docstring names no fields doc (`notes/FIELDS/DETAIL_1_RAW.md`, `notes/FIELDS/LIVE_1_RAW.md`).
    - `detail.py:61` (§7): the comment is a phase label.
    - `goals.py:216` (§7): the docstring of `_as_id` does not say what it returns.
    - `goal_parsers.py:6` (§7): "Chelsea 1-0 Fulham ... a penalty at 45+3'" disagrees with the measurement of 2026-09-28 in `scrapers/CLAUDE.md` §7. Do a check of which one is true.
  - **A rule moves to its home:**
    - `detail.py:117` (§9): it gets the league from the file name with `os.path`.
    - `goal_parsers.py:35–36` (§9): `MAX_MINUTE` and `MAX_STOPPAGE` repeat `domain/goal.py`.
    - `detail_parsers.py:246` (§9): `aggregate_h2h` derives W/D/L again, not with `stats.team_result`.
    - `detail_parsers.py:181`, `:262` (§6): `round(..., 3)` has a chosen precision and no named constant.
    - `detail_parsers.py:393`, `:409` and `event_parsers.py:30–31` (§9): page text markers ("1X2", "Company", "Live", "In-Play", "Sub in", "Sub out") are outside `scrapers/constants.py`.
  - **A change to values in memory (the CSV output stays the same):**
    - `detail_parsers.py:79` (§8): `parse_history_row` gives a dict with fixed keys that is not a CSV row.
    - `detail_parsers.py:82`, `:94`, `:95`, `goals.py:216` (§9): a missing match id, date or league becomes `""`.
    - `live_rows.py:142` and `event_parsers.py:100`, `:121` (§9): a missing icon label or player name becomes `""`. The models `domain/goal.py:Goal` and `domain/event.py:Event` take None for these now.
    - `goals.py:280` (§4): `_store_rows` changes the row dicts of its caller.
  - **Decision for the user:** are the names of the page's own attributes (`matchid`, `data-t`, `data-o`, `data-st-sub`, `stage`, `round`, `score`) selectors, so that they go to `scrapers/constants.py` (10 sites)? Are plain HTML names (`td`, `tr`, `a`, `span`, `class`, `alt`, `title`, `onclick`, `textContent`) an exception kind of §9 (18 sites)? This also answers the `"span"` item of group 16.
  - Group 22 is decided: the comprehension of `detail_parsers.py:76` is a breach (the scan finds it). The `i` of `detail.py:138` and `goals.py:321` is a plain loop index.
- [ ] `features/`
- [ ] `analysis/`
- [ ] `ml/`
- [ ] `qa/`
- [ ] `tests/`

---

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

### 3. §9: a rule outside its home

- **Clock:** `scrapers/goals.py:266` uses `datetime.now(UTC)`. The project clock is `domain/clock.py` (Berlin time with its offset).
- **Comeback:** `features/chain.py:177–181` (`trailing_states`) calculates "completed" by hand. Fix: use `domain/stats`.
- **File name:** `scrapers/detail.py:117` gets the league from the file name with `os.path.splitext(os.path.basename(...))`. Only `domain/paths.py` changes a file name into a league or a season (root `CLAUDE.md`). The third check found this item.
- **Goal limits:** `scrapers/goal_parsers.py:35–36` sets its own `MAX_MINUTE = 90` and `MAX_STOPPAGE = 20`. Their home is `domain/goal.py:20–21`, and `scrapers/event_parsers.py` imports them from there. The fifth check found this item.
- The comeback item touches `features/`, so `/stats-review` is due after the fix.

### 10. §9 and §10: a value that does not parse is read as missing

- `scrapers/goals.py:_as_int` catches `TypeError` and `ValueError` and returns `None`. Thus a `league_id` in a CSV that is not a number counts as missing, and nothing fails. §9 says: a file that does not parse raises.
- Decision for the user: does a bad id stop the run, or is it logged and skipped as one failed job (§10)?
- Do a check of `scrapers/detail_parsers.py:82` and `:94`: `attr(...) or ""` changes a missing id or date into `""` (old pipeline).

### 15. §10: a scrape that fails gives an empty result (new pipeline)

The strict check of 2026-10-25 found the `_resolve_stages`, `_save`, `parse_final_table` and `split_league_season` items (its tier 6). The two checks of 2026-10-26 did not list them. The fifth check found the `_save` item again, and also the `switch_odds_type` and `_validate` items.

- `scrapers/schedule.py:166–176` (`_resolve_stages`): when the config and the page do not agree, it logs an error and returns `[]`. Then `_save` writes no file, and the `Outcome` has no error. Thus the run exits 0. §10 says: never return an empty result for an operation that failed.
- `scrapers/schedule.py:482–489` (`_save`): `save_unless_shrinking` returns `False` when it keeps the old, longer file. `_save` ignores this value. Thus the `Outcome` counts the matches as scraped, but no file was written.
- `scrapers/parsers.py:229–234` (`parse_final_table`): a missing title row or a changed header gives `[]`. `_read_final_table` (`scrapers/schedule.py:198–208`) gives no warning for this case. `qa/final_table.py` fails the missing table later, but the scrape counts as a success.
- `scrapers/schedule.py:136` (`scrape_league`) and `:359` (`_secondary_odds`) ignore the result of `switch_odds_type(driver, "1x2")`. The page opens on AH. If the switch fails, the parser reads the AH cells into the 1X2 columns. `drop_stale_odds` then empties these columns, and logs this only at INFO level. Thus a failure becomes a missing value (§9). `switch_odds_type` also gives `False` for an odds type that the page does not have.
- Decision for the user: does a failed switch to 1X2 stop its job, as one failed job (§10)?
- `scrapers/schedule.py:410–421` (`_validate`): a row that the stage-1 model refuses is dropped, with a warning. The summary gives the count, but the run exits 0. The league-season is then on disk, so a re-run does not try that row again. §9 says: a failure raises.
- Decision for the user: does a dropped row make its job fail, or is it logged and counted, as now?
- `scrapers/driver.py:351`: `contextlib.suppress(TimeoutException)` has the comment "Wait for the row list to actually swap." The comment tells what the wait does. It does not tell why a timeout is safe. The sites at `:166`, `:182` and `:251` tell why (§7).
- Decision for the user: `domain/paths.py:99` (`split_league_season`) and `:209` (`split_schedule_name`) return `(stem, "")` for a name that does not fit. The docstring says that this is deliberate ("crashes nothing"). §10 has no exception for it. Keep it as a guide exception, or raise?

### 16. §9: a rule outside its home (new pipeline)

The check of `analysis/` on 2026-10-25 found the items from **Comeback** to **League-season key**. The user parked them then ("later"). The fifth check found them again.

- **Quarter line:** the rule "a quarter line splits the stake" is calculated 3 times, each time as `round(line * 4) % 2 == 1`: `analysis/methods/yardstick.py:78`, `analysis/schedule/whole_corpus/all/prices.py:58` (`settle`) and `:241` (`quarter_share`). Fix: one helper, which the other two sites call.
- **Clock:** `analysis/corpus.py:46` (`corpus_line`) uses `date.today()`. That is the date of the local machine, not the Berlin date of `domain/clock.py`. Fix: take the date from `domain/clock.py`.
- **Comeback:** `analysis/card.py:120–127` (`team_rows`) calculates "behind", "comes back" and "loses the lead" from the goals. The comeback rule is in `domain/stats.py`. Stage 2 stores it as `s2_is_comeback_home` and `s2_is_comeback_away`.
- **1X2 result:** `analysis/corpus.py:65–70` (`outcome_1x2`) calculates the result from the goals, with a nested `np.where` (§6). The rule is `domain/stats.py:one_x_two`. Stage 2 stores it as `s2_ft_result`.
- **Decisive half-time:** `analysis/schedule/whole_corpus/all/stakes.py:188` counts the matches with a decisive half-time from the goals. Stage 2 stores this flag as `s2_ht_decisive`.
- **Round offset:** `analysis/schedule/whole_corpus/all/round_clusters.py:107` (`days_from_round`) calculates the days from the median kickoff of the round. Stage 3 stores this value as `s3_days_off_round` (S3.09).
- Decision for the user: `days_from_round` takes the median over the priced matches only. S3.09 takes it over all matches. Read the field, and the numbers of `notes/ANALYSIS/SCHEDULE/WHOLE_CORPUS/ALL/ROUND_CLUSTERS.md` change. Or keep the function, with a comment that tells why.
- **Interval:** `analysis/stats.py:52` (`wilson_ci`) gives `(0.0, 0.0)` for 0 trials. With no trials, the interval is not known. §9 says: never fill a missing value with a plausible default. Its one caller is `analysis/schedule/whole_corpus/all/shin.py:52`.
- **League-season key:** the key "league id, a space, season" is built in 6 places: `analysis/card.py:93` and `:139`, `analysis/methods/shin.py:84`, `analysis/methods/yardstick.py:292`, `analysis/schedule/whole_corpus/all/prices.py:150` and `stakes.py:56`. Fix: one helper in `analysis/corpus.py`, which all 6 sites call.
- Do a check: `scrapers/parsers.py:232` and `:238` give the tag name `"span"` to `find_all` as a literal. §9 puts the DOM selectors in `scrapers/constants.py`. Is a bare tag name a selector?
- Group 16 touches `analysis/`, so `/stats-review` is due after the fix.

---

## Order

1. Group 10, after the user's decision.
2. Group 15. An item without a decision does not wait for the decisions.
3. Group 16, then `/stats-review`. The **Round offset** item waits for the user's decision.
4. The other open items are in the old pipeline: groups 2 and 3. Fix them with P4–P5, or in a clean-up pass of their own.
