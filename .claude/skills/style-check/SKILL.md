---
name: style-check
description: Check code and notes against CODING_STYLE.md and measure the 100 % gate of root CLAUDE.md ("Readability"). A stored scan (scan.py, beside this file) decides every Must that a script can; then Claude reads the chosen files for the Musts that only a reader can decide. No argument scans the whole project; `diff` or paths scan those files and read them. Reports only; it never fixes.
allowed-tools: Bash(uv run python .claude/skills/style-check/scan.py*) Bash(git diff *) Bash(git ls-files *) Bash(git status *) Grep Read
---

# /style-check — CODING_STYLE.md, item by item

Root `CLAUDE.md` ("Readability") allows no new feature code until the project follows
`CODING_STYLE.md` 100 %. The unit is an **item**: a module, a class or a function, tests and
the old pipeline included. An item passes when it breaks no Must. A Markdown file is one item
and passes on the spelling rule (§3.1). §10 and the "a failure raises" part of §9 are not
counted. Steps and progress: `notes/WORKING/PLAN_2026-10-26_STYLE_FIXES.md`.

Five strict checks by hand each missed what the next one found. So every Must that a script can
decide is in one stored scan, which gives the same result for the same code. The read pass
covers the rest, with a yes/no test for each rule.

Run everything from the repo root. Report only: fix nothing unless the user asks. Never count
a _Guidance_ rule as a breach.

## 1. The scan

`uv run python .claude/skills/style-check/scan.py [path ...]`

- No path: every Python and Markdown file that git tracks or would track. A folder stands for
  every file in it. Rules that look across files (callers, class bases) always read the whole
  project.
- It prints each breach grouped by rule, every one-off exception
  (`# exception §N: <why>` in Python, `<!-- exception §N: <why> -->` in Markdown), the items of
  each part (new pipeline, old pipeline, tests, tooling, markdown), and the gate line. It exits
  1 when any breach is open.
- The tooling part (this skill) is shown, but the gate does not count it. The scan does not
  read its own word list for spelling: the list must hold the British forms it looks for.

## 2. Which files

- **No argument:** the whole project. Run the scan only, and report its counts by rule and
  the five files with the most failing items. The read pass of the whole project goes one
  package per session (plan step 3), never here.
- **`diff`:** the changed and new files:
  `git diff HEAD --name-only -- "*.py" "*.md"` and
  `git ls-files --others --exclude-standard -- "*.py" "*.md"`.
  Scan them, then read every function the diff touches, as a whole (`CODING_STYLE.md` §1).
- **Paths:** scan them, then read every function, class and module in them.

## 3. The read pass

For each item read, answer each test with yes or no. A "no" is a breach: give `file:line`, the
section, the rule and why.

- **§3.1** Each short form is on the list (`ht`, `ft`, `ah`, `ou`, `h2h`, `id`, `min`, `max`,
  `avg`, `one_x_two`; also `rng`, `exc`, `df`, `pd`, `np`, `st` and names that mirror a column).
  A statistical quantity has the name of what it is, not its symbol. `ht` and `ft` hold
  (home, away) goals, and a result is `ht_result` or `ft_result`. A `stage` that is an `int` is a
  pipeline stage; any other `stage` is a page tab.
- **§6** A comprehension has no side effects. A number that someone chose, inside a function, is
  a named constant (plain arithmetic and structural numbers are fine).
- **§7** A scraper's or a stage builder's module docstring names what it reads, what it writes
  and its fields doc. A function docstring opens with what the function returns or does. A `#`
  comment inside a function says why: no phase label, no English copy of the next line. No
  docstring or comment tells the history of a change (a date that describes the data stays).
  No docstring or comment says something the code does not do.
- **§8** A return typed `Any` is the result of an untyped third-party call. `X | None` is used
  only where the value can really be absent. A dict with fixed keys that is not a row of a
  table or a CSV is a frozen dataclass.
- **§9** (the counted parts) Each rule comes from its home: paths `domain/paths.py`, times
  `domain/clock.py`, per-match facts `domain/stats.py`, column order `domain/columns.py`,
  selectors and hosts `scrapers/constants.py`. No missing value is filled with a plausible
  default unless its field doc says so. A function that reads other rows states its window. No
  field changes its meaning. Parsing, validation, the rule and the writing are separate steps.
  No module-level mutable state, the browser pool `_POOL` aside.
- **§12** A project constant is read from the code. An expected value is worked out by hand or by
  an independent rule. Each time window is tested at its cut-off and just past it, and each value
  that can be missing is tested with it missing.
- **A listed kind of exception that the scan cannot see** (an `Any` that types a DataFrame row
  or cell, an accumulator class): say which kind. Its fix is a `# exception §N: <the kind>`
  comment, so that the scan counts it as allowed.

## 4. Output

First the scan's breaches (for the whole project: the count of each rule and the five files
with the most failing items; for a diff or paths: every site). Then the read-pass breaches.
Then exactly this block:

```
scan          PASS|FAIL  (<n> breaches in <r> rules)
read pass     PASS|FAIL|n/a  (<n> items read, <b> breaches)
exceptions    <n> one-off
style gate    code <x> %  markdown <y> %
```

The gate line is the scan's (the items it counted). The project reaches 100 % only when the scan
says 100 % and every file has had its read pass with no breach.
