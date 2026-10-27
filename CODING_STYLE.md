# Coding style

This guide keeps the code easy to read, follow and change for a human developer who works without an AI coding agent. It covers what the eight quality gates do not check: names, the shape of a function, blank lines, comments, error handling and tests. The gates (root `CLAUDE.md`, "Quality gates") check formatting, lint, types, complexity, dead code, dependencies, security and the test run; this guide does not repeat them.

Adopted 2026-10-22.

## 1. Scope

- The guide applies to all new and changed Python code, `tests/` included. Its spelling rule (§3.1) applies to every text file of the project.
- **A function you change meets every Must, as a whole:** fix every breach inside it, and leave everything outside it. A half-renamed function reads worse than either version.
- **A mechanical pass is the one exception:** a change that only renames or respells words, everywhere at once, and whose proof shows that the old syntax tree with the same renaming equals the new one. It leaves the other breaches of the functions it touches to a change of their own.
- Code that nobody changes stays as it is. A clean-up pass over a whole package is a change of its own, never part of a feature.
- **Every rule is a Must, except the rules marked _Guidance_.** A Must holds in every case, unless an exception allows the break:
  - a **kind of exception** that the guide lists beside its rule, such as `df` in a helper that takes any table (§3.2);
  - a **one-off exception** at the site: a comment that names the rule and says why, in the form `# exception §6: <why>`.

  Nothing else allows a break. The style check prints every one-off exception, so the whole list can be read at any time.

- **A _Guidance_ rule needs judgment.** Follow it, and look at it in review. A check never counts it as a breach.
- **"N lines" counts lines of code:** docstring lines, comment lines and blank lines are not counted.
- Rules that are not about readability are written once, elsewhere:
  - layers, imports, data paths, dependencies, commits: root `CLAUDE.md`;
  - what a test may and may not do (mechanics only, no network, no real site domains, one test module per source module): root `CLAUDE.md`, "Quality gates";
  - the rules of one package: that package's `CLAUDE.md`;
  - text in `notes/`: `notes/CLAUDE.md`.

## 2. The principle: readability over cleverness

Write for the next person who has to understand, debug or change the code. That person may be you, months from now, without an AI agent.

- _Guidance:_ Prefer explicit, plain code to compact or clever code. If a slightly longer version is clearly easier to understand, use the longer version.
- _Guidance:_ Prefer a few named steps to one dense expression when the steps are distinct operations.
- _Guidance:_ Make important assumptions visible in the code, not hidden in its behavior.
- _Guidance:_ Keep complexity in proportion to the problem. No framework for one use case.
- **Inheritance one level deep only:** a class may inherit from a base class, but a class that inherits is never a base class itself. **No metaprogramming, custom decorators or dynamic dispatch.** Exceptions: the library decorators the project uses (pytest, Hypothesis, pydantic, `dataclass`, `property`, `classmethod`, `staticmethod`), and `getattr` with a field name from a fixed list.
- **Build for the callers that exist now:** no parameter, option, callback or extension point that no caller uses. Add it in the change that first needs it. A test counts as a caller.
- _Guidance:_ The goal is not the fewest lines, the most abstraction or zero repetition. It is the least effort to understand the code and to change it safely.

## 3. Names

### 3.1 What a name says

- _Guidance:_ Name a variable after the data it holds, not its position: `kickoff`, `home_goals`, `final_table`, not `value`, `row2`.
- **No type word as a name:** `string`, `number`, `integer`, `array`, `series`, `frame`, `dictionary`. Exceptions: `table` for a standings table or a final table, and the `_df` suffix (§3.2).
- **A generic name only in a function of at most 5 lines,** or as the variable of a one-line comprehension: `data`, `value`, `values`, `item`, `items`, `result`, `results`, `out`, `temp`, `tmp`, `info`, `obj`.
- _Guidance:_ Use the project's words, and the same word for the same thing everywhere: the field names of `notes/FIELDS/` and the terms of `notes/REFERENCE/GLOSSARY.md` (league-season, kickoff, opening odds, HT/FT, comeback, 7+). Don't rename an established concept without a reason.
- **A word with two meanings says which one.** `ht` and `ft` hold (home, away) goals; a half-time or full-time result is `ht_result` or `ft_result`. `stage` takes its meaning from its type: an `int` is a pipeline stage (`1_raw`, `2_row`, `3_multi`); any other `stage` is a tab on the league page (`League`, `Apertura`).
- **Short forms only from this list:** `ht`, `ft`, `ah`, `ou`, `h2h`, `id`, `min`, `max`, `avg`, and `one_x_two` for 1X2. Don't shorten other words to save typing. Exceptions: `rng`, `exc`, `df` (§3.2), the usual import aliases (`pd`, `np`, `st`), and a name that mirrors a stored column (`lam_home`).
- **A statistical quantity is named after what it is,** not its symbol: `degrees_of_freedom`, `p_value`, `cochran_q`, `tau_squared`. Exceptions: a printed column header, a library's own keyword (scipy's `df=`), and a name that mirrors a stored column.
- **A `bool` parameter or field reads as a yes/no question:** it starts with `is_`, `has_`, `was_`, `can_`, `should_`, `needs_`, `any_`, `all_` or `both_`. Exceptions: an option flag named after its action (`force`, `list_only`), a config field named after its JSON key (`enabled`), and `Report.check(passed)`. _Guidance:_ a boolean variable or mask reads as a question too: `both_known`.
- **No `process`, `handle`, `do`, `manage`, `perform`, `helper` or `util` in a function name.** _Guidance:_ a function that does something is named after the action: `scrape_league`, `build`, `write_stage_csv`. A pure function that returns a value may be named after the value: `season_start_year`, `round_positions`.
- _Guidance:_ A name never promises more than the code does. A flag `is_first_in_round` that is true for only one of several joint-first matches makes a false promise.
- **American spelling, everywhere:** code, docstrings, comments, printed text, notes and every `CLAUDE.md`: `favorite`, `summarize`, `normalize`, `behavior`, `modeling`. Exceptions: third-party names, data (league and team names, and the name of a column stored in a CSV file, §3.2), git history, and a real past path or name (the deleted `modelling/` package).

### 3.2 Short names

One-letter names are allowed only for:

- `i`, a plain numeric loop index;
- `_`, a value you don't use;
- the variable of a one-line comprehension: `[f"s1_odds_1x2_open_{s}" for s in ("home", "draw", "away")]`.

Everything else gets a descriptive name, parameters included: `report: Report`, not `r: Report`. The comprehension exception is narrow: it is never a reason to write a dense line.

**A DataFrame's name ends in `_df`:** `matches_df`, `goals_df`, `final_table_df`. The part before `_df` says what the table holds, so never `frame_df` or `table_df`. This covers variables, parameters and dataclass fields; a Series or an array keeps a plain name. `df` alone is allowed only for a parameter of a helper that takes any table, such as the checks in `qa/universal.py`. Column names never change in a rename: they are data.

```python
# Before
for n in range(1, MATCHES_PER_SECTION + 1):
    h = _block(df, "h2h", n, "ht_home_goals")
    a = _block(df, "h2h", n, "ht_away_goals")
    ok = h.notna() & a.notna()

# After
for slot in range(1, MATCHES_PER_SECTION + 1):
    home_goals = _block(matches_df, "h2h", slot, "ht_home_goals")
    away_goals = _block(matches_df, "h2h", slot, "ht_away_goals")
    both_known = home_goals.notna() & away_goals.notna()
```

## 4. Functions

- _Guidance:_ One function, one job, and a name that says the job.
- _Guidance:_ Handle bad input and special cases first, with guard clauses and early returns, so the main work is not nested inside them.
- **No `else` or `elif` after a block that ends in `return`, `raise`, `continue` or `break`.**
- **Nesting at most 3 deep:** at most 3 `if`, `for`, `while`, `with` or `try` blocks inside one another. Flatten a condition or extract a step.
- _Guidance:_ Extract a helper when it gives a meaningful operation a name, removes real duplication, or lets the caller read as a list of steps. Don't extract only to shorten a function by a few lines, and don't split a simple operation into tiny helpers the reader has to jump between.
- _Guidance:_ Don't merge two functions only because they look alike. If their meanings differ, they will change apart later.
- _Guidance:_ Keep pure work apart from input and output. A pure function computes (`derive(row)`, a parser that returns primitives); a thin outer function reads files, drives the browser and writes (`build`, `main`). The pure part is then easy to read and to test.
- **Don't change an argument in place;** return a new value. That includes adding a column to a DataFrame the caller passed in. Exceptions: a method that changes its own object; a function whose name and docstring say it changes its argument (`add`, `update`, `drop`, `fill`, `set`, `empty`); a test that changes its own fake.
- **A boolean parameter is keyword-only** (`*, force: bool = False`), so the call reads `force=True`, not a bare `True`. Exceptions: the parameters of a test function, which pytest passes by name, and `Report.check(passed, …)`.
- **At most 5 parameters** (`self` and `cls` not counted). Several values that always travel together become one frozen dataclass.
- **The docstring says what `None` means** for each parameter and each return typed `X | None`. _Guidance:_ it also says what an empty result means.

### 4.1 Phases

_Guidance._ Order a function the way a reader expects, and use only the phases it needs:

1. check the inputs or preconditions;
2. load or obtain the data;
3. do the main work;
4. check or reconcile the result, when needed;
5. return or write the result.

The usual phases per package:

- scrapers: open → wait → parse → validate → write;
- stage builders in `features/`: load → derive → write;
- runners in `analysis/` and `ml/`: load → compute → print;
- tests: arrange → act → assert.

## 5. Blank lines

Blank lines show the structure of a function. They separate phases; they don't decorate.

- One blank line between two phases of a function.
- **One blank line after a function's docstring,** before its first line of code, in every function, short ones included. The formatter keeps this line but does not add it (for a class it does); never turn on Ruff's `D202`, which forbids it.
- **One blank line before a function's final `return`** when other statements come before it, short functions included. This is the `return` at the function's own level; one inside an `if`, a loop, a `with` or a `try` follows the other rules.
- Keep the lines of one phase together: several fields read from one row, counters set together.
- A blank line after a guard block (`if not ids: return`), before the work it guards.
- A blank line before and after a loop, `with` or `if` block that is a phase of its own.
- An accumulator stays attached to its loop: no blank line between `total = ...` and the `for` that fills it.
- A `#` comment above a block (§7) gets a blank line above it, and none below.
- One blank line, never two. None directly after a `def`, `if` or `for` line (the formatter removes it anyway).
- Not after every statement: a blank line marks the end of a phase.

Before you finish a function, look at it as a whole and add the missing breaks. A heuristic, not a rule: a function of about six lines or fewer rarely needs one, apart from the blank lines after its docstring and before its final `return`.

From `features/engine.py`, with descriptive names (docstring shortened):

```python
def _h2h_ht_goals_avg(matches_df: pd.DataFrame) -> "pd.Series[Any]":
    """Mean total half-time goals in past meetings of this fixture."""

    total = pd.Series(0.0, index=matches_df.index)
    seen = pd.Series(0.0, index=matches_df.index)
    for slot in range(1, MATCHES_PER_SECTION + 1):
        home_goals = _block(matches_df, "h2h", slot, "ht_home_goals")
        away_goals = _block(matches_df, "h2h", slot, "ht_away_goals")
        both_known = home_goals.notna() & away_goals.notna()

        total += (home_goals.fillna(0) + away_goals.fillna(0)).where(both_known, 0.0)
        seen += both_known.astype(float)

    avg: pd.Series[Any] = pd.Series(
        np.where(seen > 0, total / seen, np.nan), index=matches_df.index
    )

    return avg
```

## 6. Control flow and expressions

- _Guidance:_ Give a hard condition a name (`both_known = home_goals.notna() & away_goals.notna()`), then test the name. **A condition that joins 3 or more tests always gets a name.**
- _Guidance:_ Add an intermediate variable when its name explains a step. Don't add one that only repeats an obvious expression.
- **No nested conditional expressions** (`a if x else b if y else c`), and no `np.where` inside `np.where`: write the branches out.
- _Guidance:_ When cases behave differently, give each its own explicit branch.
- _Guidance:_ Don't combine unrelated operations in one statement. Split a pandas chain where the table changes meaning (after a filter, a group-by or a join), and name the new table: `priced_df = matches_df[matches_df["s2_has_odds"]]`. A chain of simple steps on the same table can stay one statement.
- **A comprehension is a plain map or filter:** one `for`, at most one `if`, no side effects, and its expression on one line with no conditional expression. Anything more goes in a normal loop. Never use a comprehension only to fit several lines into one.
- **A `lambda` only as a short argument** (`key=lambda match: match.kickoff`): no `if`, `and` or `or`, and a body of at most 60 characters. A lambda with logic becomes a named function.
- **A chosen number gets a named constant** at the top of the module, with a comment that gives its source: a date, the user, a measurement, a note, a convention, or "no measurement on record". Tests read such numbers from the code, so they need a name. Exceptions: plain arithmetic and structural numbers: `0`, `1`, `2`, `-1`, `100` for a percentage, units (`60`, `24`, `1000`), quartiles, display precision.

```python
# The first page load of a league can be slow: one took more than the default 20 s on
# 2026-10-06 and loaded within 45 s on the retry. Later clicks keep the default.
FIRST_LOAD_TIMEOUT = 45
```

## 7. Docstrings and comments

The docstring carries the documentation; a `#` comment is the exception. Both say what the code alone cannot.

- **Every function and class has a docstring,** private and nested ones included. Exception: a `test_*` function, whose name is the sentence (§12). An entry point's `main` has one short sentence that starts with `Entry point:` (`"""Entry point: build every stage-2 schedule file."""`); the detail goes in the module docstring.
- **Every module opens with a docstring:** what it does and why it exists. A scraper or a stage builder also says what it reads, what it writes and which `notes/FIELDS/` doc defines its fields. An entry point ends with its command: `Run: uv run python -m features.schedule_row`. Exception: an empty `__init__.py`.
- **A function docstring opens with one sentence of plain prose:** what the function returns or does (`"""A price or line from the row, None when the page showed none."""`). In the rare case one sentence cannot say it, use up to 3. _Guidance:_ add prose only for a rule, a limit or a side effect the reader cannot see.
- **At most 3 lines of prose** in a function or class docstring, the opening sentences included; blank lines and `Args:` / `Returns:` entries do not count. A longer explanation goes to its field doc (`notes/FIELDS/`) or note, and the docstring cites it.
- **`Args:` and `Returns:` entries name real parameters, one line each, in Google style.** _Guidance:_ use them only for what the name and the type cannot say: a DataFrame's columns, a unit, the allowed values, what `None` means when the opening sentence has no room for it. List only those parameters.

`round_offsets` from `features/schedule_multi.py`, written to this rule:

```python
def round_offsets(schedule_df: pd.DataFrame) -> pd.DataFrame:
    """How far each match was played from its round, from kickoff times only.

    Args:
        schedule_df: reads `s1_date`, `s1_stage` and `s1_round`.

    Returns:
        `s3_days_off_round` (days after the round's median kickoff) and `s3_is_rescheduled`.
    """

    kickoff = pd.to_datetime(schedule_df["s1_date"].map(parse_instant), utc=True)
```

- **A `#` comment inside a function only for a why that belongs to one line or block:** a trap, a workaround, why the simpler version is wrong. Never a label for a phase (`# Load the files`): blank lines show the phases (§5). Anything about the whole function goes in its docstring. A comment that repeats the next line in English goes.
- Above a module-level constant, the comment that says where its value comes from stays (§6): a constant has no docstring.
- _Guidance:_ A decision a reader could take for a mistake says it is one, with its date, in the form the code already uses: `(the user, 2026-10-13)`. It also names the assumption that makes it right, so a reader can tell when it stops being right: "kicked off at least 2 h 30 min before this one, so it had surely finished". An ordinary choice needs no such mark.
- _Guidance:_ A rule taken from a note cites it, with the path and the section (`features/CLAUDE.md` §0, `notes/FIELDS/SCHEDULE_2_ROW.md`). **Every cited path and name exists.**
- **A docstring or comment describes the code as it is now.** The history of a change goes to `notes/LOG/MIGRATIONS.md`. Exception: a date that describes the data stays, because the reader needs it: "files scraped before 2026-09-22 have no such column".
- A banner comment (`# --- Market controls ---`) may group the functions of a long module.
- **No docstring or comment says what the code does not do.** Change it in the same change as its code: a wrong one is worse than none.

## 8. Types and data contracts

- **`Any` only for a CSV row, a DataFrame, or a row or cell of one** (`Mapping[str, Any]`, `dict[str, Any]`), whose columns are defined in `notes/FIELDS/` and `domain/columns.py`. Exception: the result of an untyped third-party call. _Guidance:_ prefer a precise type.
- **`cast` and `# type: ignore[<code>]` only for three cases:** a gap in a third-party library, a fake object or a deliberately wrong input in a test, and a fact checked at runtime that the type checker cannot see. **Each one gives its error code and a comment.** Exception: `# type: ignore[no-untyped-call]` on a call into an untyped library needs no comment. Never use them to quiet an error in our own contracts: fix the contract.
- **`X | None` only when the value can really be absent** (what `None` means goes in the docstring, §4). Don't make a value optional to avoid deciding the contract.
- **A record with fixed fields is a frozen dataclass** (`@dataclass(frozen=True)`), not a dict with fixed keys, a `NamedTuple` or a tuple of 3 or more unnamed values. Exceptions: a dict that becomes a row of a DataFrame or a CSV, whose keys are column names; a class that accumulates counts (`standings.Line`); the rows of a test-case table.
- _Guidance:_ The pydantic models are the contract where page data enters (`domain/schedule.py`). Past them, trust the data until it crosses another boundary that can change it. A CSV write and read is one: it can turn `match_id` into a number, which is why stage files go through `features/stage_io.py`. Don't re-check what a contract already guarantees.
- _Guidance:_ Related functions return the same shapes.

## 9. Data, domain rules and missing values

- **Each rule has one home. Use it; never re-derive it.**
  - file paths: `domain/paths.py`;
  - times and their order: `domain/clock.py`;
  - per-match facts (comeback, 1X2 result, margin-free probabilities): `domain/stats.py`;
  - column order: `domain/columns.py`;
  - DOM selectors and site hosts: `scrapers/constants.py`.
- **Missing is not failed.** A value the page did not show, such as the odds of an unpriced match, is `None`, or NaN in a DataFrame. Convert between the two at one boundary, in one helper (`features/schedule_row.py:_number`). A failure, such as a page that did not render or a file that does not parse, raises.
- Never fill a missing value with a plausible default (0, `""`, a mean) unless its field doc says so.
- **A function that reads other rows states which rows:** its time window and the rule behind it. A wrong window leaks a result into a row, and that leak passes every gate (`features/CLAUDE.md` §0).
- Don't change the meaning of an existing field or flag. A new meaning is a new field (`notes/FIELDS/`).
- Keep parsing, validation, the domain rule and the writing in separate steps, not in one opaque block.
- No hidden dependence on the order of calls or on module-level mutable state. One exception: a resource that worker threads share, such as the browser pool `_POOL` in `scrapers/detail.py` and `scrapers/goals.py`. It is one module-level object, and the run's entry function opens and closes it with `with`.

## 10. Errors

- Raise a specific exception (`ValueError`, `FileNotFoundError`, `KeyError`) with a message that names the input: the file, the league-season, the match id, the column.
- Re-raise with `raise NewError(...) from exc`, so the cause stays visible.
- Validate where outside data enters (the page: the parsers and the stage-1 models; the config: `scrapers/links.py`; a stage file: `features/stage_io.py`), and trust it inside.
- `except Exception` is allowed in two cases. Around one job of a batch run (one league-season, one match): it logs the traceback (`logger.exception`), records the failure and lets the run go on, and the run exits non-zero at the end (`scrapers/schedule.py:_run_job`). Or to add context and re-raise at once. In both cases a comment says why. Cleanup needs no catch: use `finally` or `with`.
- Never catch an exception to hide it, and never return an empty or zero result for an operation that failed.
- A failing QA check is a finding about the data. Don't soften the check to make it pass (`qa/CLAUDE.md` §2).

## 11. Imports and module boundaries

- **Absolute imports, in the layer direction of root `CLAUDE.md`, "Architecture".** _Guidance:_ that a function can be imported does not mean the import belongs in this layer.
- **A `_private` name stays in its module.** If another module needs it, make it public in the module where it belongs, which may not be the module it is in now.
- **No wildcard imports.**
- _Guidance:_ Reuse an existing shared helper. Don't create a new shared module only to avoid a few repeated lines.

## 12. Tests

Tests follow every rule above. What a test may and may not do is in root `CLAUDE.md`, "Quality gates".

- **Name a test as a sentence about the behavior, of at least 4 words:** `test_comeback_fields_agree_with_the_kernel`. **A property test's name says that its rule holds for any input** (`any`, `every` or `generated`): `test_any_three_prices_give_three_chances_that_sum_to_one`.
- _Guidance:_ One behavior or invariant per test. Several asserts are fine when together they check that one behavior.
- **Arrange, act, assert:** a test of more than 8 lines has a blank line between them.
- _Guidance:_ Small, explicit test data: a builder with overrides (`_row(ht, ft, **overrides)`), not a chain of fixtures the reader has to trace.
- _Guidance:_ A value that matters says why: `"2026-01-31 18:30+01:00",  # a Saturday in Berlin`. **A constant the project chose is read from the code, not restated.**
- **Work the expected value out by hand or from an independent rule,** never by running the code under test again.
- **Test the edges no gate sees:** a time window at its exact cut-off and just past it (`tests/domain/test_scope.py`), and a value that can be missing, with it missing (`None`, or NaN in a DataFrame). A wrong edge leaks a result into a row; a wrong fill breaks §9. The window is read from the code, like any project constant.
- **In a loop over cases, the assert message names the case:** `assert ..., (ht, ft)`.
- **Hypothesis strategies are named at the top of the module** (`_PRICES`). _Guidance:_ keep them small, and never weaken a property to make it pass.

## 13. Changing existing code

_Guidance._ This section is a procedure, not a code rule.

Before:

- Read the function, its callers and its tests.
- Look for an existing helper or home for the rule (§9).

During:

- Change only what the task needs: no refactor, rename or reformat outside the functions you change (§1).
- Tests ship in the same change (root `CLAUDE.md`).
- Update the comments and docstrings the change makes wrong.

After:

- Read each changed file as a whole, not only the diff, for readability as well as correctness.
- Remove what the change left unused: dead branches, variables, debug prints, stale comments.

## 14. Checklist

- [ ] Every break of a Must is a listed kind of exception or a `# exception §N: <why>` comment.
- [ ] Names: one-letter names only `i`, `_` and a one-line comprehension; a DataFrame's name ends in `_df` (`df` alone only in an any-table helper); no type words; a generic name only in a function of at most 5 lines; short forms from the list; a word with two meanings says which; `bool` parameters and fields read as questions; American spelling.
- [ ] Functions: no `else` after a block that ends in `return`, `raise`, `continue` or `break`; nesting at most 3; at most 5 parameters; boolean parameters keyword-only; no argument changed in place; no parameter that no caller uses; what `None` means is in the docstring; phases separated by one blank line, and one before the final `return`.
- [ ] Expressions: a condition of 3 or more tests has a name; no nested conditional expression; plain one-line comprehensions; short lambdas; each chosen number is a named constant with its source.
- [ ] Docstrings and comments: every function, class and module has a docstring (not a `test_*` function; an entry point's `main` has one `Entry point:` sentence) with an opening sentence, at most 3 lines of prose, `Args:` / `Returns:` only on real parameters, and a blank line below it; `#` comments only for a why; nothing stale or false; every citation exists.
- [ ] Types: `Any` only for rows and tables; each `cast` and `type: ignore` has its code and a comment; a fixed record is a frozen dataclass.
- [ ] Each rule comes from its home (§9); missing values and failures are handled on purpose.
- [ ] Errors are specific and name the input; no broad `except` outside the two cases of §10.
- [ ] Tests read as sentences, follow arrange / act / assert, read project constants from the code, work out their expected values independently, and test their edges.
- [ ] No unrelated change rode along, and each changed file was read as a whole.
