# PLAN — the style fixes from the strict check of 2026-10-26

**Group: Working.** Edit it in place, and keep it current. Move done items to `notes/LOG/MIGRATIONS.md`.

**Written in ASD-STE100 Simplified Technical English.** Short sentences, one idea each.

**Status: IN PROGRESS.** The user asked for this plan on 2026-10-26, and gives the groups to fix one by one.

**Why:** a strict, read-only check of all `.py` files against `CODING_STYLE.md` found 9 groups of breaches. A second strict check found groups 10–14. A third strict check, on 2026-10-27, found groups 15–21 and one more item of group 3. Groups 2, 3, 10, 15, 16 and 17 break a Must rule (`CODING_STYLE.md` §1). Groups 7, 8, 11, 13, 14 and 18–21 break a Default rule. Groups 1, 4, 5, 6, 7, 8, 9, 11, 12, 13 and 14, the §5 item, and parts of groups 2 and 3 are done (`notes/LOG/MIGRATIONS.md`, 2026-10-26). Group 20 and one item of group 18 are done (`notes/LOG/MIGRATIONS.md`, 2026-10-27).

**Scope:** about 80 % of the breaches are in the old pipeline. The old pipeline is `features/{engine,enrich,events,goals,history,chain}.py`, `scrapers/{detail,detail_parsers,goals,goal_parsers,event_parsers,live_rows,browser_pool}.py`, `domain/{match_detail,goal,event}.py` and `qa/{league,detail,goals,events}.py`. Root `CLAUDE.md` keeps it until the steps P4–P5 of `PLAN_2026-10-05_STAGED_PIPELINE.md`. `CODING_STYLE.md` §1 says: code that nobody changes stays as it is. Thus, fix an old-pipeline item when P4–P5 change its function, or in a clean-up pass of its own.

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

---

## Must rules

### 2. §10: errors

- `scrapers/detail.py:105` and `scrapers/goals.py:259` catch `Exception` around one job. The callers (`detail.py:142`, `goals.py:324`) log with `logger.warning`, so there is no traceback. The run does not exit non-zero at the end. §10 needs `logger.exception` and a non-zero exit (`scrapers/schedule.py:_run_job` is the model).
- `features/enrich.py:73` raises `RuntimeError`. Fix: a specific exception, for example `KeyError`.

### 3. §9: a rule outside its home

- **Clock:** `scrapers/goals.py:266` uses `datetime.now(UTC)`. The project clock is `domain/clock.py` (Berlin time with its offset).
- **Comeback:** `features/chain.py:177–181` (`trailing_states`) calculates "completed" by hand. Fix: use `domain/stats`.
- **File name:** `scrapers/detail.py:117` gets the league from the file name with `os.path.splitext(os.path.basename(...))`. Only `domain/paths.py` changes a file name into a league or a season (root `CLAUDE.md`). The third check found this item.
- The comeback item touches `features/`, so `/stats-review` is due after the fix.

### 10. §9 and §10: a value that does not parse is read as missing

- `scrapers/goals.py:_as_int` catches `TypeError` and `ValueError` and returns `None`. Thus a `league_id` in a CSV that is not a number counts as missing, and nothing fails. §9 says: a file that does not parse raises.
- Decision for the user: does a bad id stop the run, or is it logged and skipped as one failed job (§10)?
- Do a check of `scrapers/detail_parsers.py:82` and `:94`: `attr(...) or ""` changes a missing id or date into `""` (old pipeline).

### 15. §10: a scrape that fails gives an empty result (new pipeline)

The strict check of 2026-10-25 found the `_resolve_stages`, `parse_final_table` and `split_league_season` items (its tier 6). The two checks of 2026-10-26 did not list them.

- `scrapers/schedule.py:166–176` (`_resolve_stages`): when the config and the page do not agree, it logs an error and returns `[]`. Then `_save` writes no file, and the `Outcome` has no error. Thus the run exits 0. §10 says: never return an empty result for an operation that failed.
- `scrapers/parsers.py:229–230` (`parse_final_table`): a changed header gives `[]`. `_read_final_table` (`scrapers/schedule.py:198–208`) gives no warning for this case. `qa/final_table.py` fails the missing table later, but the scrape counts as a success.
- `scrapers/driver.py:351`: `contextlib.suppress(TimeoutException)` has the comment "Wait for the row list to actually swap." The comment tells what the wait does. It does not tell why a timeout is safe. The sites at `:166`, `:182` and `:251` tell why (§7).
- Decision for the user: `domain/paths.py:99` (`split_league_season`) and `:209` (`split_schedule_name`) return `(stem, "")` for a name that does not fit. The docstring says that this is deliberate ("crashes nothing"). §10 has no exception for it. Keep it as a guide exception, or raise?

### 16. §9: a rule outside its home (new pipeline)

- **Quarter line:** the rule "a quarter line splits the stake" is calculated 3 times, each time as `round(line * 4) % 2 == 1`: `analysis/methods/yardstick.py:78`, `analysis/schedule/whole_corpus/all/prices.py:58` (`settle`) and `:241` (`quarter_share`). Fix: one helper, which the other two sites call.
- **Clock:** `analysis/corpus.py:46` (`corpus_line`) uses `date.today()`. That is the date of the local machine, not the Berlin date of `domain/clock.py`. Fix: take the date from `domain/clock.py`.
- Do a check: `scrapers/parsers.py:229` and `:235` give the tag name `"span"` to `find_all` as a literal. §9 puts the DOM selectors in `scrapers/constants.py`. Is a bare tag name a selector?

### 17. §3.2: one-letter names

- `analysis/stats.py:334` (`holm`): `lambda i: p_values[i]`. A lambda parameter is not one of the three permitted cases.
- `analysis/stats.py:337`: `for rank, i in enumerate(order)`. Here `rank` is the loop index, and `i` holds a position from `order`. Fix: a name such as `position`.
- Groups 16 and 17 touch `analysis/`, so `/stats-review` is due after the fix.

---

## Default rules

### 18. §3.1: empty or unclear names

- `analysis/schedule/whole_corpus/all/odds_groups.py:106`: `out` is a dict that 3 lines fill. §3.1 lists `out` as an empty name.
- `table` holds a list of row dicts at about 14 sites (a heuristic count), for example `analysis/schedule/whole_corpus/all/levels.py:85` and `prices.py:112`. It holds a `Standings` object at `qa/final_table.py:46`, `:94` and `features/schedule_multi.py:216`.
- Do a check: `result` at `analysis/methods/shin.py:44`, `analysis/units.py:198` and `ml/schedule/whole_corpus/all/beyond_odds.py:96`. The scopes are short, thus the name can be correct.

### 19. §6: dense expressions

- A walrus in a comprehension filter: `analysis/schedule/whole_corpus/all/score_effects.py:75` and `qa/detail.py:38`. Fix: a normal loop.
- `analysis/schedule/whole_corpus/all/odds_yardstick.py:275`: `EVENTS[:1] + EVENTS[5:6]` selects events by position, with no name.
- `scrapers/parsers.py:229`: `tuple(...) if title else ()` puts a guard and a parse in one line.
- `tests/features/test_schedule_multi.py:683`: a comprehension of 4 lines, with nested unpacking and a dict merge.
- Chosen numbers with no name: the cut-offs `[:5]` and `[:8]` in error messages, on 9 lines (for example `features/stage_io.py:33`, `qa/universal.py:36`, `:123`). Also `confidence_level=0.95` at `analysis/stats.py:57`, near the named `Z95`.

### 21. §4, §6 and §12: small items

- `tests/features/test_schedule_multi.py:380`: the boolean parameter `comeback` of `_with_events` is not keyword-only.
- `scrapers/driver.py:347` and `features/events.py:165` (old pipeline) have a long lambda. §6 permits a lambda only as a short argument.
- `tests/analysis/test_stats.py:80`: a test of 8 lines with no blank line between act and assert.

---

## Order

1. Group 10, after the user's decision.
2. Group 15. Its first three items do not wait for the decision on `split_league_season`.
3. Groups 16 and 17, then `/stats-review`.
4. Groups 18, 19 and 21 (Default rules).
5. The other open items are in the old pipeline: groups 2 and 3. Fix them with P4–P5, or in a clean-up pass of their own.
