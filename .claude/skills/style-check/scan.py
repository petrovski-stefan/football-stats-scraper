"""Scan the project for the breaches of `CODING_STYLE.md` that a script can decide.

The tool of the `/style-check` skill (`.claude/skills/style-check/SKILL.md`). It reads every
Python and Markdown file of the project, or only the paths it is given, and prints each breach,
each one-off exception and the share of items that pass: the 100 % gate of root `CLAUDE.md`
("Readability"). An item is a module, a class or a function; a Markdown file is one item. The
Musts that only a reader can decide are the skill's read pass, not this scan's.

Run: `uv run python .claude/skills/style-check/scan.py [path ...]`
"""

import ast
import io
import os
import re
import subprocess
import sys
import tokenize
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import pairwise

FUNCTION_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef)
SCOPE_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
COMPREHENSION_TYPES = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
EXIT_STATEMENTS = (ast.Return, ast.Raise, ast.Continue, ast.Break)
NESTING_STATEMENTS = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.With,
    ast.AsyncWith,
    ast.Try,
    ast.TryStar,
    ast.Match,
)

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef
DocumentedNode = ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
Comprehension = ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp

# This file. Its word list must hold the British spellings it looks for, so the spelling rule
# does not read it.
SCANNER_PATH = ".claude/skills/style-check/scan.py"
# The old pipeline, counted apart until plan steps P4-P5 replace it
# (`notes/WORKING/PLAN_2026-10-26_STYLE_FIXES.md`, "Scope").
OLD_PIPELINE = frozenset(
    {
        "features/engine.py",
        "features/enrich.py",
        "features/events.py",
        "features/goals.py",
        "features/history.py",
        "features/chain.py",
        "scrapers/detail.py",
        "scrapers/detail_parsers.py",
        "scrapers/goals.py",
        "scrapers/goal_parsers.py",
        "scrapers/event_parsers.py",
        "scrapers/live_rows.py",
        "scrapers/browser_pool.py",
        "domain/match_detail.py",
        "domain/goal.py",
        "domain/event.py",
        "qa/league.py",
        "qa/detail.py",
        "qa/goals.py",
        "qa/events.py",
    }
)
PARTS = ("new pipeline", "old pipeline", "tests", "tooling", "markdown")
# The parts of the code that the 100 % gate counts: the tooling is not the project's code.
GATE_CODE_PARTS = frozenset({"new pipeline", "old pipeline", "tests"})
PROJECT_PACKAGES = frozenset({"domain", "scrapers", "features", "analysis", "ml", "qa"})

# The numbers of the rules (`CODING_STYLE.md`; the user, 2026-10-27).
MAX_SHORT_FUNCTION_LINES = 5  # §3.1: a generic name only in a function of at most 5 lines
MAX_PARAMETERS = 5  # §4
MAX_NESTING = 3  # §4
MIN_CONDITION_TESTS = 3  # §6: a condition of 3 or more tests gets a name
MAX_LAMBDA_BODY = 60  # §6: the characters of a lambda's body
MAX_DOCSTRING_PROSE = 3  # §7: the lines of prose in a function or class docstring
MAX_UNBROKEN_TEST = 8  # §12: a longer test has blank lines between arrange, act and assert
MIN_TEST_NAME_WORDS = 4  # §12

# The plain arithmetic and structural numbers of §6 that need no named constant
# (`CODING_STYLE.md` §6: 0, 1, 2, 100, units, quartiles).
STRUCTURAL_NUMBERS = frozenset({0, 1, 2, 24, 60, 100, 1000, 3600, 86400, 0.25, 0.5, 0.75})
# The sources §6 accepts in the comment of a chosen number.
SOURCE_CUE = re.compile(
    r"\d{4}-\d{2}-\d{2}|the user|measured|notes/|§|convention|no measurement on record",
    re.IGNORECASE,
)

TYPE_WORDS = frozenset({"string", "number", "integer", "array", "series", "frame", "dictionary"})
GENERIC_NAMES = frozenset(
    {"data", "value", "values", "item", "items", "result", "results"}
    | {"out", "temp", "tmp", "info", "obj"}
)
BOOL_PREFIXES = ("is_", "has_", "was_", "can_", "should_", "needs_", "any_", "all_", "both_")
OPTION_FLAGS = frozenset({"force", "list_only"})
BANNED_FUNCTION_WORDS = frozenset({"process", "handle", "do", "manage", "perform", "helper"})
CHANGING_VERBS = ("add", "update", "drop", "fill", "set", "empty")
MUTATING_METHODS = frozenset(
    {"append", "extend", "update", "pop", "insert", "remove", "clear", "setdefault", "sort"}
    | {"add", "discard"}
)
ALLOWED_DECORATORS = frozenset(
    {"dataclass", "property", "classmethod", "staticmethod", "fixture", "given", "settings"}
    | {"field_validator", "model_validator", "computed_field", "example"}
)
DECORATOR_LIBRARIES = frozenset({"pytest", "st", "hypothesis"})
DYNAMIC_CALLS = frozenset(
    {"exec", "eval", "globals", "locals", "setattr", "__import__", "importlib.import_module"}
)
CLOCK_CALLS = frozenset(
    {"datetime.now", "datetime.utcnow", "datetime.today", "date.today"}
    | {"pd.Timestamp.now", "pd.Timestamp.today"}
)
ROW_CONTAINERS = frozenset({"Mapping", "dict", "Series", "DataFrame", "DataFrameGroupBy"})
DATAFRAME_TYPES = frozenset({"pd.DataFrame", "DataFrame"})
DATAFRAME_MAKERS = frozenset(
    {"pd.DataFrame", "pd.concat", "pd.read_csv", "pd.merge", "read_stage_csv", "read_staged"}
)
WHERE_CALLS = frozenset({"np.where", "numpy.where"})
DOCSTRING_SECTIONS = frozenset({"Args:", "Returns:", "Raises:", "Yields:", "Examples:"})

EXCEPTION_COMMENT = re.compile(r"exception\s+§\s*([\d.]+)\s*:\s*(\S.*?)\s*(?:-->)?\s*$")
IGNORE_COMMENT = re.compile(r"type:\s*ignore(\[[\w, -]+\])?")
CITATION = re.compile(
    r"(?<![\w./-])((?:domain|scrapers|features|analysis|ml|qa|tests|notes|config)/[\w./-]*[\w/])"
    r"(?::([A-Za-z_]\w*))?"
)
WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
ARGS_ENTRY = re.compile(r"^(\*{0,2}\w+)(?: \(.+?\))?: \S")

# A real past path keeps its spelling (`CODING_STYLE.md` §3.1): the deleted `modelling/`.
PAST_NAME_WORDS = frozenset({"modelling"})
# A Log entry keeps the names of its date (`notes/LOG/CLAUDE.md`): its code spans stay as written.
LOG_DIR = "notes/LOG/"
CODE_SPAN = re.compile(r"`[^`\n]*`")
# British spellings by family, each with its American form (`CODING_STYLE.md` §3.1).
IZE_STEMS = (
    "normal",
    "summar",
    "standard",
    "organ",
    "recogn",
    "real",
    "optim",
    "minim",
    "maxim",
    "initial",
    "categor",
    "priorit",
    "final",
    "util",
    "penal",
    "general",
    "serial",
    "random",
    "emphas",
    "character",
    "custom",
    "visual",
    "stabil",
    "parametr",
    "special",
    "author",
    "capital",
    "central",
    "synchron",
    "token",
    "vector",
    "memor",
    "local",
    "harmon",
    "rational",
    "modern",
    "neutral",
    "apolog",
    "equal",
    "symbol",
    "theor",
)
IZE_ENDINGS = {
    "ise": "ize",
    "ised": "ized",
    "ises": "izes",
    "ising": "izing",
    "isation": "ization",
    "isations": "izations",
    "iser": "izer",
    "isers": "izers",
}
OUR_ROOTS = (
    "favour",
    "colour",
    "behaviour",
    "honour",
    "neighbour",
    "labour",
    "harbour",
    "humour",
    "rumour",
    "flavour",
    "endeavour",
    "odour",
    "vapour",
    "armour",
    "savour",
)
BRITISH_WORDS = {
    "analyse": "analyze",
    "analysed": "analyzed",
    "analysing": "analyzing",
    "centre": "center",
    "centres": "centers",
    "centred": "centered",
    "metre": "meter",
    "metres": "meters",
    "litre": "liter",
    "fibre": "fiber",
    "theatre": "theater",
    "catalogue": "catalog",
    "catalogues": "catalogs",
    "analogue": "analog",
    "modelling": "modeling",
    "modelled": "modeled",
    "modeller": "modeler",
    "labelled": "labeled",
    "labelling": "labeling",
    "cancelled": "canceled",
    "cancelling": "canceling",
    "travelled": "traveled",
    "travelling": "traveling",
    "signalled": "signaled",
    "signalling": "signaling",
    "levelled": "leveled",
    "levelling": "leveling",
    "totalled": "totaled",
    "totalling": "totaling",
    "fuelled": "fueled",
    "channelled": "channeled",
    "tunnelled": "tunneled",
    "dialled": "dialed",
    "equalled": "equaled",
    "rivalled": "rivaled",
    "jewellery": "jewelry",
    "defence": "defense",
    "offence": "offense",
    "licence": "license",
    "pretence": "pretense",
    "grey": "gray",
    "programme": "program",
    "programmes": "programs",
    "artefact": "artifact",
    "artefacts": "artifacts",
    "judgement": "judgment",
    "judgements": "judgments",
    "ageing": "aging",
    "fulfil": "fulfill",
    "fulfilment": "fulfillment",
    "enrol": "enroll",
    "enrolment": "enrollment",
    "instalment": "installment",
    "skilful": "skillful",
    "wilful": "willful",
    "sceptic": "skeptic",
    "sceptical": "skeptical",
    "practised": "practiced",
    "practising": "practicing",
    "mould": "mold",
    "plough": "plow",
    "tyre": "tire",
    "cheque": "check",
    "aluminium": "aluminum",
    "manoeuvre": "maneuver",
}


@dataclass(frozen=True)
class Breach:
    """One breach of one rule, at one line of one file."""

    path: str
    line: int
    section: str
    rule: str
    detail: str


@dataclass(frozen=True)
class Item:
    """A module, a class, a function or a Markdown file: it passes when it holds no breach."""

    path: str
    name: str
    first_line: int
    last_line: int


@dataclass(frozen=True)
class OneOffException:
    """A `# exception §N: <why>` comment: it allows a break of section §N on its own line or
    on the line below it."""

    path: str
    line: int
    section: str
    reason: str


@dataclass(frozen=True)
class SourceFile:
    """One parsed Python file of the project."""

    path: str
    lines: list[str]
    tree: ast.Module


@dataclass(frozen=True)
class RepoIndex:
    """What the rules that look across files need from every Python file of the project.

    Args:
        calls: every call in the project, by the name of the function it calls.
        referenced: the names used as a value somewhere, not only called.
        class_bases: the base classes of each class the project defines, by class name.
    """

    calls: dict[str, list[ast.Call]]
    referenced: frozenset[str]
    class_bases: dict[str, list[str]]


@dataclass(frozen=True)
class Binding:
    """A name that the code binds, its line, and how it binds it: "parameter", "assignment",
    "loop", "comprehension" (one line), "exception" or "import alias"."""

    name: str
    line: int
    kind: str


@dataclass(frozen=True)
class Scan:
    """What a scan of some files found: its breaches, the items it counted and the one-off
    exceptions."""

    breaches: list[Breach]
    counted_items: list[Item]
    exceptions: list[OneOffException]


# --- Files and trees -----------------------------------------------------------------------


def project_files(suffix: str) -> list[str]:
    """Every file of the project with this suffix that git tracks or would track, sorted."""

    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", f"*{suffix}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()

    return sorted(path for path in listed if os.path.exists(path))


def read_lines(path: str) -> list[str]:
    """The lines of a text file, without their line ends."""

    with open(path, encoding="utf-8") as text_file:
        return text_file.read().splitlines()


def read_source(path: str) -> SourceFile:
    """One Python file, parsed."""

    lines = read_lines(path)

    return SourceFile(path, lines, ast.parse("\n".join(lines), filename=path))


def part_of(path: str) -> str:
    """The part of the project a file counts in: one of `PARTS`."""

    if path.endswith(".md"):
        return "markdown"
    if path.startswith("tests/"):
        return "tests"
    if path.startswith(".claude/"):
        return "tooling"
    if path in OLD_PIPELINE:
        return "old pipeline"

    return "new pipeline"


def functions(tree: ast.AST) -> list[FunctionNode]:
    """Every function and method in the tree, nested ones included."""

    return [node for node in ast.walk(tree) if isinstance(node, FUNCTION_TYPES)]


def own_nodes(scope: ast.AST) -> Iterator[ast.AST]:
    """The nodes of a scope, without the insides of the functions and classes it defines."""

    for child in ast.iter_child_nodes(scope):
        yield child
        if not isinstance(child, SCOPE_TYPES):
            yield from own_nodes(child)


def scopes(tree: ast.Module) -> list[ast.AST]:
    """The module and each class and function in it."""

    found: list[ast.AST] = [tree]
    for node in ast.walk(tree):
        if isinstance(node, SCOPE_TYPES):
            found.append(node)

    return found


def is_statement_list(field_value: object) -> bool:
    """Whether an AST field holds a list of statements that is not empty."""

    if not isinstance(field_value, list) or not field_value:
        return False

    return isinstance(field_value[0], ast.stmt)


def statement_lists(tree: ast.AST) -> Iterator[list[ast.stmt]]:
    """Every list of statements in the tree: bodies, `else` parts, handlers' bodies."""

    for node in ast.walk(tree):
        for _, field_value in ast.iter_fields(node):
            if is_statement_list(field_value):
                yield field_value


def end_line(node: ast.AST) -> int:
    """The last line of a node."""

    last = getattr(node, "end_lineno", None) or getattr(node, "lineno", None)

    return last if isinstance(last, int) else 1


def all_arguments(function: FunctionNode | ast.Lambda) -> list[ast.arg]:
    """A function's parameters, positional and keyword-only, `self` and `cls` included."""

    arguments = function.args

    return [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]


def real_parameters(function: FunctionNode) -> list[ast.arg]:
    """A function's parameters without `self` and `cls`."""

    return [argument for argument in all_arguments(function) if argument.arg not in ("self", "cls")]


def docstring_end(node: DocumentedNode) -> int | None:
    """The last line of the docstring of a module, class or function; None when it has none."""

    if not node.body:
        return None

    first = node.body[0]
    if not isinstance(first, ast.Expr) or not isinstance(first.value, ast.Constant):
        return None
    if not isinstance(first.value.value, str):
        return None

    return end_line(first)


def code_statements(function: FunctionNode) -> list[ast.stmt]:
    """A function's top-level statements, without its docstring."""

    if docstring_end(function) is None:
        return list(function.body)

    return list(function.body[1:])


def is_code(line: str) -> bool:
    """Whether a line holds code: not blank, not only a comment."""

    text = line.strip()

    return bool(text) and not text.startswith("#")


def code_lines(source: SourceFile, function: FunctionNode) -> int:
    """How many lines of code a function has: no docstring, comment or blank line counted."""

    statements = code_statements(function)
    if not statements:
        return 0

    body_lines = source.lines[statements[0].lineno - 1 : end_line(function)]

    return sum(1 for line in body_lines if is_code(line))


def unparse_text(annotation: ast.expr | None) -> str:
    """An annotation as text without quotes; "" for None, no annotation."""

    if annotation is None:
        return ""

    return ast.unparse(annotation).strip("'\"")


def annotation_tree(annotation: ast.expr) -> ast.expr:
    """The annotation as a tree, a quoted one parsed."""

    is_quoted = isinstance(annotation, ast.Constant) and isinstance(annotation.value, str)
    if not is_quoted:
        return annotation

    return ast.parse(unparse_text(annotation), mode="eval").body


def contains(node: ast.AST, kind: type[ast.AST]) -> bool:
    """Whether the node, or anything inside it, is of this kind."""

    return any(isinstance(inner, kind) for inner in ast.walk(node))


def root_name(expression: ast.expr) -> str | None:
    """The name an attribute or subscript chain starts from (`row` in `row["x"].y`); None when
    it starts from something else."""

    while isinstance(expression, (ast.Attribute, ast.Subscript)):
        expression = expression.value

    if isinstance(expression, ast.Name):
        return expression.id

    return None


def is_private(name: str) -> bool:
    """Whether a name is `_private`: one leading underscore, not a dunder."""

    return name.startswith("_") and not name.startswith("__")


def comments(lines: list[str]) -> list[tuple[int, str]]:
    """Each `#` comment of a Python file, with its line."""

    readline = io.StringIO("\n".join(lines) + "\n").readline

    found: list[tuple[int, str]] = []
    for token in tokenize.generate_tokens(readline):
        if token.type == tokenize.COMMENT:
            found.append((token.start[0], token.string))

    return found


# --- Bindings ------------------------------------------------------------------------------


def _target_names(target: ast.AST) -> list[ast.Name]:
    """The names a `for` or comprehension target binds."""

    return [node for node in ast.walk(target) if isinstance(node, ast.Name)]


def _comprehension_kinds(node: Comprehension) -> dict[int, str]:
    """The kind of each variable of a comprehension, by node id: one-line or a loop."""

    kind = "comprehension" if node.lineno == end_line(node) else "loop"
    kinds: dict[int, str] = {}
    for generator in node.generators:
        for name in _target_names(generator.target):
            kinds[id(name)] = kind

    return kinds


def _loop_kinds(nodes: list[ast.AST]) -> dict[int, str]:
    """The kind of each loop and comprehension variable among the nodes, by node id."""

    kinds: dict[int, str] = {}
    for node in nodes:
        if isinstance(node, (ast.For, ast.AsyncFor)):
            loop_ids = [id(name) for name in _target_names(node.target)]
            kinds.update(dict.fromkeys(loop_ids, "loop"))
        if isinstance(node, COMPREHENSION_TYPES):
            kinds.update(_comprehension_kinds(node))

    return kinds


def _bindings_at(node: ast.AST, loop_kinds: dict[int, str]) -> list[Binding]:
    """The names one node binds; [] for a node that binds none."""

    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        return [Binding(node.id, node.lineno, loop_kinds.get(id(node), "assignment"))]
    if isinstance(node, ast.arg):
        return [Binding(node.arg, node.lineno, "parameter")]
    if isinstance(node, ast.ExceptHandler) and node.name:
        return [Binding(node.name, node.lineno, "exception")]
    if isinstance(node, ast.alias) and node.asname:
        return [Binding(node.asname, node.lineno, "import alias")]
    if isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name:
        return [Binding(node.name, node.lineno, "assignment")]

    return []


def bindings(scope: ast.AST) -> list[Binding]:
    """Every name a scope binds itself: parameters, assignments, loop and comprehension
    variables, `except` names and import aliases."""

    nodes = list(own_nodes(scope))
    loop_kinds = _loop_kinds(nodes)

    found: list[Binding] = []
    for node in nodes:
        found.extend(_bindings_at(node, loop_kinds))

    return found


# --- The index across files ----------------------------------------------------------------


def _called_name(call: ast.Call) -> str:
    """The name of the function a call calls (`build` in `paths.build(x)`); "" for others."""

    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr

    return ""


def _value_names(tree: ast.AST, called: set[int]) -> set[str]:
    """The names that the tree uses as a value, not as the function of a call."""

    names: set[str] = set()
    for node in ast.walk(tree):
        if id(node) in called:
            continue

        if isinstance(node, ast.Name):
            names.add(node.id)
        if isinstance(node, ast.Attribute):
            names.add(node.attr)

    return names


def build_index(sources: list[SourceFile]) -> RepoIndex:
    """The calls, the names used as values and the class bases of the whole project."""

    calls: dict[str, list[ast.Call]] = defaultdict(list)
    referenced: set[str] = set()
    class_bases: dict[str, list[str]] = {}
    for source in sources:
        called: set[int] = set()
        for node in ast.walk(source.tree):
            if isinstance(node, ast.Call):
                calls[_called_name(node)].append(node)
                called.add(id(node.func))
            if isinstance(node, ast.ClassDef):
                class_bases[node.name] = [ast.unparse(base) for base in node.bases]

        referenced |= _value_names(source.tree, called)

    return RepoIndex(dict(calls), frozenset(referenced), class_bases)


# --- §2 The principle ----------------------------------------------------------------------


def check_inheritance(source: SourceFile, index: RepoIndex) -> list[Breach]:
    """§2: a class whose base is a class of the project that has a base of its own."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.ClassDef):
            continue

        for base in node.bases:
            base_name = ast.unparse(base).split(".")[-1]
            if index.class_bases.get(base_name):
                detail = f"{node.name} inherits from {base_name}, which inherits too"
                found.append(Breach(source.path, node.lineno, "§2", "inheritance depth", detail))

    return found


def _is_library_decorator(decorator: ast.expr) -> bool:
    """Whether a decorator is pytest's, Hypothesis's, or one of `ALLOWED_DECORATORS`."""

    decorator_function = decorator.func if isinstance(decorator, ast.Call) else decorator
    parts = ast.unparse(decorator_function).split(".")

    return parts[0] in DECORATOR_LIBRARIES or parts[-1] in ALLOWED_DECORATORS


def check_decorators(source: SourceFile) -> list[Breach]:
    """§2: a decorator that is not one of the library decorators the project uses."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, SCOPE_TYPES):
            continue

        for decorator in node.decorator_list:
            if not _is_library_decorator(decorator):
                detail = f"@{ast.unparse(decorator)} on {node.name}"
                found.append(Breach(source.path, decorator.lineno, "§2", "decorator", detail))

    return found


def check_dynamic_dispatch(source: SourceFile) -> list[Breach]:
    """§2: metaprogramming or dynamic dispatch: `exec`, `eval`, `setattr` and the like."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if isinstance(node, ast.Call) and ast.unparse(node.func) in DYNAMIC_CALLS:
            detail = ast.unparse(node.func)
            found.append(Breach(source.path, node.lineno, "§2", "dynamic dispatch", detail))

    return found


def _is_stub(function: FunctionNode) -> bool:
    """Whether a function only stands in: its code is `pass`, `...` or a `raise`."""

    statements = code_statements(function)
    if len(statements) != 1:
        return False

    only = statements[0]
    is_ellipsis = isinstance(only, ast.Expr) and isinstance(only.value, ast.Constant)

    return isinstance(only, (ast.Pass, ast.Raise)) or is_ellipsis


def _is_pytest_entry(function: FunctionNode) -> bool:
    """Whether pytest calls the function itself: a `test_*` function or a fixture."""

    decorators = [ast.unparse(decorator) for decorator in function.decorator_list]
    is_fixture = any("fixture" in decorator for decorator in decorators)

    return function.name.startswith("test_") or is_fixture


def check_unused_parameters(source: SourceFile) -> list[Breach]:
    """§2: a parameter that its function never reads."""

    found: list[Breach] = []
    for function in functions(source.tree):
        if _is_pytest_entry(function) or _is_stub(function):
            continue

        read = {node.id for node in ast.walk(function) if isinstance(node, ast.Name)}
        for argument in real_parameters(function):
            if argument.arg not in read and not argument.arg.startswith("_"):
                detail = f"{function.name}({argument.arg})"
                found.append(Breach(source.path, argument.lineno, "§2", "unused parameter", detail))

    return found


def _defaulted_parameters(function: FunctionNode) -> list[tuple[str, int | None]]:
    """Each parameter with a default, with its position in a call (None: keyword-only)."""

    arguments = function.args
    positional = [*arguments.posonlyargs, *arguments.args]
    offset = 1 if positional and positional[0].arg in ("self", "cls") else 0
    first_defaulted = len(positional) - len(arguments.defaults)

    defaulted: list[tuple[str, int | None]] = []
    for position, argument in enumerate(positional):
        if position >= first_defaulted:
            defaulted.append((argument.arg, position - offset))
    for argument, default in zip(arguments.kwonlyargs, arguments.kw_defaults, strict=True):
        if default is not None:
            defaulted.append((argument.arg, None))

    return defaulted


def _passes(call: ast.Call, name: str, position: int | None) -> bool:
    """Whether a call passes a parameter, by name, by position (None: keyword-only) or by
    unpacking."""

    has_unpacking = any(isinstance(argument, ast.Starred) for argument in call.args)
    has_keywords_unpacked = any(keyword.arg is None for keyword in call.keywords)
    by_name = any(keyword.arg == name for keyword in call.keywords)
    by_position = position is not None and len(call.args) > position

    return has_unpacking or has_keywords_unpacked or by_name or by_position


def check_unpassed_parameters(source: SourceFile, index: RepoIndex) -> list[Breach]:
    """§2: a parameter with a default that no call in the project ever passes. A function that
    is also used as a value is left out: not all of its calls can be seen."""

    found: list[Breach] = []
    for function in functions(source.tree):
        if _is_pytest_entry(function) or function.name in index.referenced:
            continue

        calls = index.calls.get(function.name, [])
        for name, position in _defaulted_parameters(function):
            if not any(_passes(call, name, position) for call in calls):
                detail = f"{function.name}({name}): no caller passes it"
                found.append(Breach(source.path, function.lineno, "§2", "unused option", detail))

    return found


# --- §3 Names ------------------------------------------------------------------------------


def _is_allowed_one_letter(binding: Binding) -> bool:
    """§3.2: `_`, a loop index `i`, or the variable of a one-line comprehension."""

    is_loop_index = binding.name == "i" and binding.kind in ("loop", "comprehension")

    return binding.name == "_" or is_loop_index or binding.kind == "comprehension"


def _name_breaches(path: str, binding: Binding, *, is_short_function: bool) -> list[Breach]:
    """The name rules one binding breaks: one letter, a type word, a generic name."""

    found: list[Breach] = []
    if len(binding.name) == 1 and not _is_allowed_one_letter(binding):
        found.append(Breach(path, binding.line, "§3.2", "one-letter name", binding.name))
    if binding.name in TYPE_WORDS:
        found.append(Breach(path, binding.line, "§3.1", "type word as a name", binding.name))

    is_generic = binding.name in GENERIC_NAMES and binding.kind != "comprehension"
    if is_generic and not is_short_function:
        detail = f"{binding.name} in a function over {MAX_SHORT_FUNCTION_LINES} lines"
        found.append(Breach(path, binding.line, "§3.1", "generic name", detail))

    return found


def check_names(source: SourceFile) -> list[Breach]:
    """§3.1 and §3.2: one-letter names, type words and generic names, scope by scope."""

    found: list[Breach] = []
    for scope in scopes(source.tree):
        is_short_function = False
        if isinstance(scope, FUNCTION_TYPES):
            is_short_function = code_lines(source, scope) <= MAX_SHORT_FUNCTION_LINES

        for binding in bindings(scope):
            found.extend(_name_breaches(source.path, binding, is_short_function=is_short_function))

    return found


def _reads_as_question(path: str, function_name: str, parameter: str) -> bool:
    """§3.1: a `bool` parameter starts with a question prefix, or is a listed exception."""

    is_report_check = (path, function_name, parameter) == ("qa/report.py", "check", "passed")

    return parameter.startswith(BOOL_PREFIXES) or parameter in OPTION_FLAGS or is_report_check


def _is_pydantic_model(node: ast.ClassDef) -> bool:
    """Whether a class is a pydantic model, whose fields are named after the keys it reads."""

    return any(ast.unparse(base).endswith("BaseModel") for base in node.bases)


def _bool_field_names(node: ast.ClassDef) -> list[tuple[str, int]]:
    """The fields of a class typed `bool`, with their lines."""

    fields: list[tuple[str, int]] = []
    for statement in node.body:
        is_field = isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name)
        if is_field and unparse_text(getattr(statement, "annotation", None)) == "bool":
            fields.append((ast.unparse(getattr(statement, "target", statement)), statement.lineno))

    return fields


def _bool_parameter_breaches(source: SourceFile) -> list[Breach]:
    """§3.1: each `bool` parameter that does not read as a yes/no question."""

    found: list[Breach] = []
    for function in functions(source.tree):
        for argument in all_arguments(function):
            is_bool = unparse_text(argument.annotation) == "bool"
            if is_bool and not _reads_as_question(source.path, function.name, argument.arg):
                detail = f"{function.name}({argument.arg})"
                found.append(Breach(source.path, argument.lineno, "§3.1", "bool name", detail))

    return found


def _bool_field_breaches(source: SourceFile) -> list[Breach]:
    """§3.1: each `bool` field that does not read as a yes/no question. A pydantic model's
    fields are named after the keys it reads, so they are left out."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.ClassDef) or _is_pydantic_model(node):
            continue

        for field_name, line in _bool_field_names(node):
            if not field_name.startswith(BOOL_PREFIXES):
                detail = f"{node.name}.{field_name}"
                found.append(Breach(source.path, line, "§3.1", "bool name", detail))

    return found


def check_bool_names(source: SourceFile) -> list[Breach]:
    """§3.1: a `bool` parameter or field that does not read as a yes/no question."""

    return _bool_parameter_breaches(source) + _bool_field_breaches(source)


def check_function_words(source: SourceFile) -> list[Breach]:
    """§3.1: `process`, `handle`, `do` and the like in a function's name."""

    found: list[Breach] = []
    for function in functions(source.tree):
        banned = BANNED_FUNCTION_WORDS.intersection(function.name.lower().split("_"))
        if banned:
            detail = f"{function.name}: {', '.join(sorted(banned))}"
            found.append(Breach(source.path, function.lineno, "§3.1", "empty verb", detail))

    return found


def _is_dataframe_name(name: str, *, is_bare_df_allowed: bool) -> bool:
    """§3.2: a DataFrame's name ends in `_df` with a real base; `df` alone only where allowed."""

    if name == "df":
        return is_bare_df_allowed

    return name.endswith("_df") and name not in ("frame_df", "table_df")


def _dataframe_assignments(source: SourceFile) -> list[tuple[str, int]]:
    """Each name assigned a new DataFrame straight from a call that makes one, with its line."""

    assigned: list[tuple[str, int]] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
            continue

        if ast.unparse(node.value.func) in DATAFRAME_MAKERS:
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            assigned.extend((name, node.lineno) for name in names)

    return assigned


def _dataframe_parameter_breaches(source: SourceFile) -> list[Breach]:
    """§3.2: each parameter typed as a DataFrame without `_df` (or `df` alone)."""

    found: list[Breach] = []
    for function in functions(source.tree):
        for argument in all_arguments(function):
            is_dataframe = unparse_text(argument.annotation) in DATAFRAME_TYPES
            if is_dataframe and not _is_dataframe_name(argument.arg, is_bare_df_allowed=True):
                detail = f"{function.name}({argument.arg})"
                found.append(Breach(source.path, argument.lineno, "§3.2", "DataFrame name", detail))

    return found


def _dataframe_annotation_breaches(source: SourceFile) -> list[Breach]:
    """§3.2: each field or variable typed as a DataFrame without `_df`."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue

        is_dataframe = unparse_text(node.annotation) in DATAFRAME_TYPES
        if is_dataframe and not _is_dataframe_name(node.target.id, is_bare_df_allowed=False):
            found.append(Breach(source.path, node.lineno, "§3.2", "DataFrame name", node.target.id))

    return found


def check_dataframe_names(source: SourceFile) -> list[Breach]:
    """§3.2: a DataFrame without `_df`: a parameter or field typed as one, or a name assigned
    one straight from `pd.DataFrame`, `pd.concat` and the like."""

    found = _dataframe_parameter_breaches(source) + _dataframe_annotation_breaches(source)
    for name, line in _dataframe_assignments(source):
        if not _is_dataframe_name(name, is_bare_df_allowed=False):
            found.append(Breach(source.path, line, "§3.2", "DataFrame name", name))

    return found


def american_form(word: str) -> str | None:
    """The American spelling of a British word; None when the word is not British."""

    lowered = word.lower()
    if lowered in BRITISH_WORDS:
        return BRITISH_WORDS[lowered]

    for stem in IZE_STEMS:
        ending = lowered.removeprefix(stem)
        if ending != lowered and ending in IZE_ENDINGS:
            return stem + IZE_ENDINGS[ending]

    for root in OUR_ROOTS:
        if root in lowered:
            return lowered.replace(root, root.replace("our", "or"))

    return None


def keeps_spelling(path: str, text: str, word: re.Match[str], spans: list[tuple[int, int]]) -> bool:
    """Whether a British word keeps its spelling: a real past name (`modelling/`, or `modelling`
    in a code span), or any word in a code span of a Log note, which keeps the names of its date.

    Args:
        spans: where the code spans of `text` start and end.
    """

    is_in_code_span = any(start <= word.start() < end for start, end in spans)
    follows = text[word.end() : word.end() + 1]
    is_past_name = word.group().lower() in PAST_NAME_WORDS and (follows == "/" or is_in_code_span)
    is_log_name = path.startswith(LOG_DIR) and is_in_code_span

    return is_past_name or is_log_name


def spelling_breaches(path: str, first_line: int, text: str) -> list[Breach]:
    """§3.1: each British word in a text that starts at `first_line` of a file."""

    spans = [(span.start(), span.end()) for span in CODE_SPAN.finditer(text)]

    found: list[Breach] = []
    for word in WORD.finditer(text):
        if keeps_spelling(path, text, word, spans):
            continue

        american = american_form(word.group())
        if american is not None:
            line = first_line + text.count("\n", 0, word.start())
            detail = f"{word.group()} -> {american}"
            found.append(Breach(path, line, "§3.1", "British spelling", detail))

    return found


def check_spelling(source: SourceFile) -> list[Breach]:
    """§3.1: a British spelling in a name, a comment, a docstring or a text of a Python file.
    The scan's own word list (`SCANNER_PATH`) is not read."""

    if source.path == SCANNER_PATH:
        return []

    text_tokens = (tokenize.NAME, tokenize.COMMENT, tokenize.STRING, tokenize.FSTRING_MIDDLE)
    readline = io.StringIO("\n".join(source.lines) + "\n").readline

    found: list[Breach] = []
    for token in tokenize.generate_tokens(readline):
        if token.type in text_tokens:
            found.extend(spelling_breaches(source.path, token.start[0], token.string))

    return found


# --- §4 Functions --------------------------------------------------------------------------


def check_else_after_exit(source: SourceFile) -> list[Breach]:
    """§4: an `else` or `elif` after a block that ends in `return`, `raise`, `continue` or
    `break`."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.If) or not node.orelse:
            continue

        if isinstance(node.body[-1], EXIT_STATEMENTS):
            line = node.orelse[0].lineno
            found.append(Breach(source.path, line, "§4", "else after an exit", "write a guard"))

    return found


def _child_bodies(statement: ast.stmt) -> list[list[ast.stmt]]:
    """The statement lists right inside a block: its body, `else` and handlers."""

    bodies: list[list[ast.stmt]] = []
    for _, field_value in ast.iter_fields(statement):
        if is_statement_list(field_value):
            bodies.append(field_value)
        if isinstance(field_value, list):
            bodies.extend(_handler_bodies(field_value))

    return bodies


def _handler_bodies(parts: list[object]) -> list[list[ast.stmt]]:
    """The bodies of the `except` handlers or `case` parts in a list."""

    handlers = [part for part in parts if isinstance(part, (ast.ExceptHandler, ast.match_case))]

    return [handler.body for handler in handlers]


def _is_elif(orelse: list[ast.stmt]) -> bool:
    """Whether an `else` part is an `elif`: one `if` alone."""

    return len(orelse) == 1 and isinstance(orelse[0], ast.If)


def nesting_depth(statements: list[ast.stmt]) -> int:
    """How many blocks deep the deepest statement of a body sits; an `elif` adds no depth."""

    return max((_statement_depth(statement) for statement in statements), default=0)


def _statement_depth(statement: ast.stmt) -> int:
    """The nesting depth of one statement: 0 for a plain one, 1 + its body's for a block."""

    if isinstance(statement, ast.If) and _is_elif(statement.orelse):
        return max(1 + nesting_depth(statement.body), _statement_depth(statement.orelse[0]))
    if isinstance(statement, NESTING_STATEMENTS):
        return 1 + max(nesting_depth(body) for body in _child_bodies(statement))

    return 0


def check_nesting(source: SourceFile) -> list[Breach]:
    """§4: blocks nested more than `MAX_NESTING` deep in a function."""

    found: list[Breach] = []
    for function in functions(source.tree):
        depth = nesting_depth(function.body)
        if depth > MAX_NESTING:
            detail = f"{function.name}: {depth} deep"
            found.append(Breach(source.path, function.lineno, "§4", "nesting", detail))

    return found


def _assigned_parameter(
    node: ast.Assign | ast.AugAssign | ast.AnnAssign, parameters: set[str]
) -> str | None:
    """The parameter an assignment writes into (`row["x"] = 1`); None when it writes into none."""

    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        root = root_name(target) if isinstance(target, (ast.Subscript, ast.Attribute)) else None
        if root in parameters:
            return root

    return None


def _changed_parameter(node: ast.AST, parameters: set[str]) -> str | None:
    """The parameter a node changes in place; None when it changes none."""

    if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
        return _assigned_parameter(node, parameters)
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None

    is_in_place = any(keyword.arg == "inplace" for keyword in node.keywords)
    is_mutating = node.func.attr in MUTATING_METHODS or is_in_place
    root = root_name(node.func.value)
    if is_mutating and root in parameters:
        return root

    return None


def check_changed_arguments(source: SourceFile) -> list[Breach]:
    """§4: a function that changes an argument in place, unless its name says so (`add`,
    `update`, ...) or the argument is a test's own fake."""

    found: list[Breach] = []
    for function in functions(source.tree):
        if function.name.lstrip("_").startswith(CHANGING_VERBS):
            continue

        parameters = {argument.arg for argument in real_parameters(function)}
        for node in own_nodes(function):
            changed = _changed_parameter(node, parameters)
            if changed is not None and "fake" not in changed:
                line = getattr(node, "lineno", function.lineno)
                detail = f"{function.name} changes {changed}"
                found.append(Breach(source.path, line, "§4", "argument changed", detail))

    return found


def _is_bool_default(default: ast.expr | None) -> bool:
    """Whether a default value is `True` or `False`; False for None, no default."""

    return isinstance(default, ast.Constant) and isinstance(default.value, bool)


def check_positional_bools(source: SourceFile) -> list[Breach]:
    """§4: a boolean parameter that is not keyword-only. Test functions (pytest passes their
    parameters by name) and `Report.check` are the exceptions."""

    found: list[Breach] = []
    for function in functions(source.tree):
        is_report_check = (source.path, function.name) == ("qa/report.py", "check")
        if function.name.startswith("test_") or is_report_check:
            continue

        positional = [*function.args.posonlyargs, *function.args.args]
        defaults: list[ast.expr | None] = [None] * (len(positional) - len(function.args.defaults))
        defaults.extend(function.args.defaults)
        for argument, default in zip(positional, defaults, strict=True):
            if unparse_text(argument.annotation) == "bool" or _is_bool_default(default):
                detail = f"{function.name}({argument.arg})"
                found.append(Breach(source.path, argument.lineno, "§4", "positional bool", detail))

    return found


def check_parameter_count(source: SourceFile) -> list[Breach]:
    """§4: more than `MAX_PARAMETERS` parameters, `self` and `cls` not counted."""

    found: list[Breach] = []
    for function in functions(source.tree):
        count = len(real_parameters(function))
        if count > MAX_PARAMETERS:
            detail = f"{function.name}: {count} parameters"
            found.append(Breach(source.path, function.lineno, "§4", "too many parameters", detail))

    return found


def _is_none_union(node: ast.BinOp) -> bool:
    """Whether a `|` joins a type with None."""

    is_union = isinstance(node.op, ast.BitOr)

    return is_union and "None" in (ast.unparse(node.left), ast.unparse(node.right))


def _is_optional(annotation: ast.expr | None) -> bool:
    """Whether a type can be None (`X | None`, `Optional[X]`); False for None, no type."""

    if annotation is None:
        return False

    for node in ast.walk(annotation_tree(annotation)):
        if isinstance(node, ast.BinOp) and _is_none_union(node):
            return True
        if isinstance(node, ast.Subscript) and ast.unparse(node.value).endswith("Optional"):
            return True

    return False


def check_none_documented(source: SourceFile) -> list[Breach]:
    """§4: a parameter or a return typed `X | None` whose docstring never says what None means."""

    found: list[Breach] = []
    for function in functions(source.tree):
        docstring = ast.get_docstring(function) or ""
        if function.name.startswith("test_") or "None" in docstring:
            continue

        optional = [
            argument.arg
            for argument in all_arguments(function)
            if _is_optional(argument.annotation)
        ]
        if _is_optional(function.returns):
            optional.append("the return")
        if optional:
            detail = f"{function.name}: {', '.join(optional)}"
            found.append(Breach(source.path, function.lineno, "§4", "None not explained", detail))

    return found


# --- §5 Blank lines ------------------------------------------------------------------------


def check_docstring_blank(source: SourceFile) -> list[Breach]:
    """§5: no blank line between a function's docstring and its first line of code."""

    found: list[Breach] = []
    for function in functions(source.tree):
        end = docstring_end(function)
        if end is None or len(function.body) == 1:
            continue

        if source.lines[end].strip():
            found.append(
                Breach(source.path, end + 1, "§5", "no blank after docstring", function.name)
            )

    return found


def _has_blank_above(lines: list[str], line: int) -> bool:
    """Whether a blank line sits above a line, past the comment lines right above it."""

    above = line - 1
    while above >= 1 and lines[above - 1].strip().startswith("#"):
        above -= 1

    return above >= 1 and not lines[above - 1].strip()


def check_return_blank(source: SourceFile) -> list[Breach]:
    """§5: no blank line before a function's final `return` when other statements come first."""

    found: list[Breach] = []
    for function in functions(source.tree):
        statements = code_statements(function)
        if len(statements) < 2 or not isinstance(statements[-1], ast.Return):
            continue

        line = statements[-1].lineno
        if not _has_blank_above(source.lines, line):
            found.append(Breach(source.path, line, "§5", "no blank before return", function.name))

    return found


def is_guard(statement: ast.stmt) -> bool:
    """Whether a statement is a guard: an `if` without `else` that ends in an exit."""

    if not isinstance(statement, ast.If) or statement.orelse:
        return False

    return isinstance(statement.body[-1], EXIT_STATEMENTS)


def check_guard_blank(source: SourceFile) -> list[Breach]:
    """§5: no blank line after a guard and before the work it guards. A run of guards needs one
    at its end only."""

    found: list[Breach] = []
    for body in statement_lists(source.tree):
        for current, following in pairwise(body):
            ends_guard_run = is_guard(current) and not is_guard(following)
            if ends_guard_run and source.lines[end_line(current)].strip():
                line = end_line(current) + 1
                found.append(Breach(source.path, line, "§5", "no blank after guard", ""))

    return found


def _function_body_lines(tree: ast.Module) -> set[int]:
    """The line numbers inside the bodies of all functions."""

    inside: set[int] = set()
    for function in functions(tree):
        inside.update(range(function.body[0].lineno, end_line(function) + 1))

    return inside


def _comment_needs_blank_above(previous: str) -> bool:
    """Whether a comment line under `previous` needs a blank line between them: it does under
    code, but not under a block opener, a docstring end or a line that opens a bracket."""

    is_opener = previous.strip().endswith((":", "(", "[", "{", ",", '"""'))

    return is_code(previous) and not is_opener


def check_comment_blanks(source: SourceFile) -> list[Breach]:
    """§5: a `#` comment line inside a function with a blank line below it, or with code right
    above it."""

    found: list[Breach] = []
    for line in sorted(_function_body_lines(source.tree)):
        if not source.lines[line - 1].strip().startswith("#"):
            continue

        below = source.lines[line] if line < len(source.lines) else ""
        if not below.strip():
            found.append(Breach(source.path, line, "§5", "blank below a comment", ""))
        if line > 1 and _comment_needs_blank_above(source.lines[line - 2]):
            found.append(Breach(source.path, line, "§5", "no blank above a comment", ""))

    return found


# --- §6 Control flow and expressions -------------------------------------------------------


def count_tests(expression: ast.expr) -> int:
    """How many tests a condition joins with `and`, `or`, `&` or `|`."""

    if isinstance(expression, ast.BoolOp):
        return sum(count_tests(part) for part in expression.values)
    if isinstance(expression, ast.BinOp) and isinstance(expression.op, (ast.BitAnd, ast.BitOr)):
        return count_tests(expression.left) + count_tests(expression.right)
    if isinstance(expression, ast.UnaryOp) and isinstance(expression.op, (ast.Not, ast.Invert)):
        return count_tests(expression.operand)

    return 1


def _conditions(node: ast.AST) -> list[ast.expr]:
    """The conditions a node tests: of an `if`, a `while`, a conditional expression or the
    `if` parts of a comprehension."""

    if isinstance(node, (ast.If, ast.While, ast.IfExp)):
        return [node.test]
    if isinstance(node, ast.comprehension):
        return list(node.ifs)

    return []


def check_conditions(source: SourceFile) -> list[Breach]:
    """§6: a condition that joins `MIN_CONDITION_TESTS` or more tests without a name."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        for condition in _conditions(node):
            tests = count_tests(condition)
            if tests >= MIN_CONDITION_TESTS:
                detail = f"{tests} tests: {ast.unparse(condition)[:70]}"
                found.append(
                    Breach(source.path, condition.lineno, "§6", "unnamed condition", detail)
                )

    return found


def is_where(node: ast.AST) -> bool:
    """Whether a node calls `np.where`."""

    return isinstance(node, ast.Call) and ast.unparse(node.func) in WHERE_CALLS


def _is_nested_conditional(node: ast.AST) -> bool:
    """Whether a node is a conditional expression that holds another, or an `np.where` whose
    arguments hold another."""

    if isinstance(node, ast.IfExp):
        return contains(node.body, ast.IfExp) or contains(node.orelse, ast.IfExp)
    if not isinstance(node, ast.Call) or not is_where(node):
        return False

    return any(contains_where(argument) for argument in node.args)


def contains_where(node: ast.AST) -> bool:
    """Whether a node, or anything inside it, calls `np.where`."""

    return any(is_where(inner) for inner in ast.walk(node))


def check_nested_conditionals(source: SourceFile) -> list[Breach]:
    """§6: a conditional expression inside another, or `np.where` inside `np.where`."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if _is_nested_conditional(node):
            line = getattr(node, "lineno", 1)
            found.append(Breach(source.path, line, "§6", "nested conditional", ""))

    return found


def _comprehension_problem(node: Comprehension) -> str:
    """What makes a comprehension more than a plain one-line map or filter; "" for nothing."""

    elements = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
    first_line = min(element.lineno for element in elements)
    last_line = max(end_line(element) for element in elements)
    if len(node.generators) > 1:
        return "more than one `for`"
    if sum(len(generator.ifs) for generator in node.generators) > 1:
        return "more than one `if`"
    if first_line != last_line:
        return "its expression runs over lines"
    if any(contains(element, ast.IfExp) for element in elements):
        return "a conditional expression in it"

    return ""


def check_comprehensions(source: SourceFile) -> list[Breach]:
    """§6: a comprehension that is not a plain one-line map or filter."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, COMPREHENSION_TYPES):
            continue

        problem = _comprehension_problem(node)
        if problem:
            found.append(Breach(source.path, node.lineno, "§6", "comprehension", problem))

    return found


def check_lambdas(source: SourceFile) -> list[Breach]:
    """§6: a lambda with logic, with a body over `MAX_LAMBDA_BODY` characters, or assigned to a
    name instead of passed as an argument."""

    assigned = {id(node.value) for node in ast.walk(source.tree) if isinstance(node, ast.Assign)}

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Lambda):
            continue

        has_logic = contains(node.body, ast.IfExp) or contains(node.body, ast.BoolOp)
        is_long = len(ast.unparse(node.body)) > MAX_LAMBDA_BODY
        breaks_rule = has_logic or is_long or id(node) in assigned
        if breaks_rule:
            found.append(Breach(source.path, node.lineno, "§6", "lambda", ast.unparse(node)[:70]))

    return found


def _constant_name(statement: ast.stmt) -> str | None:
    """The name of a module-level constant (`UPPER_CASE = ...`); None for another statement."""

    target: ast.expr | None = None
    if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
        target = statement.targets[0]
    if isinstance(statement, ast.AnnAssign):
        target = statement.target
    if not isinstance(target, ast.Name) or not target.id.lstrip("_").isupper():
        return None

    return target.id


def _is_chosen_number(constant: object) -> bool:
    """Whether a constant's value is a number that is not plain arithmetic or structural."""

    if isinstance(constant, bool) or not isinstance(constant, (int, float)):
        return False

    return abs(constant) not in STRUCTURAL_NUMBERS


def _has_chosen_number(statement: ast.stmt) -> bool:
    """Whether a constant holds a chosen number. A dict key labels its value (`{3: "3_multi"}`),
    so it is not one."""

    keys: set[int] = set()
    for node in ast.walk(statement):
        if isinstance(node, ast.Dict):
            keys.update(id(key) for key in node.keys if key is not None)

    numbers = [node for node in ast.walk(statement) if isinstance(node, ast.Constant)]

    return any(_is_chosen_number(node.value) for node in numbers if id(node) not in keys)


def _comment_block(lines: list[str], statement: ast.stmt) -> str:
    """The comments that belong to a constant: on its own lines, and above it up to the
    nearest blank line (a comment above a run of constants covers the run)."""

    own_lines = lines[statement.lineno - 1 : end_line(statement)]
    block = [line.split("#", 1)[1] for line in own_lines if "#" in line]
    above = statement.lineno - 1
    while above >= 1 and lines[above - 1].strip():
        if lines[above - 1].strip().startswith("#"):
            block.append(lines[above - 1])
        above -= 1

    return " ".join(block)


def check_chosen_numbers(source: SourceFile) -> list[Breach]:
    """§6: a module-level constant with a chosen number whose comment gives no source (a date,
    the user, a measurement, a note, a convention, or "no measurement on record")."""

    if source.path.startswith("tests/"):
        return []

    found: list[Breach] = []
    for statement in source.tree.body:
        name = _constant_name(statement)
        if name is None or not _has_chosen_number(statement):
            continue

        if not SOURCE_CUE.search(_comment_block(source.lines, statement)):
            found.append(
                Breach(source.path, statement.lineno, "§6", "number without a source", name)
            )

    return found


# --- §7 Docstrings and comments ------------------------------------------------------------


def _is_entry_module(tree: ast.Module) -> bool:
    """Whether a module runs as an entry point: it has `if __name__ == "__main__":`."""

    return any(
        isinstance(node, ast.If) and "__main__" in ast.unparse(node.test) for node in tree.body
    )


def check_module_docstring(source: SourceFile) -> list[Breach]:
    """§7: a module without a docstring, and an entry module whose docstring does not end with
    its `Run:` command. An empty `__init__.py` needs none."""

    if not any(line.strip() for line in source.lines):
        return []

    docstring = ast.get_docstring(source.tree)
    if docstring is None:
        return [Breach(source.path, 1, "§7", "no module docstring", "")]

    last_paragraph = docstring.strip().split("\n\n")[-1]
    if _is_entry_module(source.tree) and "Run:" not in last_paragraph:
        return [Breach(source.path, 1, "§7", "no Run: line", "")]

    return []


def check_docstrings(source: SourceFile) -> list[Breach]:
    """§7: a class or function without a docstring (not a `test_*` function), and a `main`
    whose docstring does not open with `Entry point:`."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, SCOPE_TYPES) or node.name.startswith("test_"):
            continue

        docstring = ast.get_docstring(node)
        if docstring is None:
            found.append(Breach(source.path, node.lineno, "§7", "no docstring", node.name))
        if node.name == "main" and not (docstring or "").startswith("Entry point:"):
            found.append(Breach(source.path, node.lineno, "§7", "no Entry point: sentence", ""))

    return found


def prose_lines(docstring: str) -> int:
    """How many lines of prose a docstring has: blank lines and its sections not counted."""

    count = 0
    for line in docstring.strip().splitlines():
        if line.strip() in DOCSTRING_SECTIONS:
            return count

        if line.strip():
            count += 1

    return count


def check_docstring_prose(source: SourceFile) -> list[Breach]:
    """§7: a class or function docstring with more than `MAX_DOCSTRING_PROSE` lines of prose."""

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if not isinstance(node, SCOPE_TYPES):
            continue

        count = prose_lines(ast.get_docstring(node) or "")
        if count > MAX_DOCSTRING_PROSE:
            detail = f"{node.name}: {count} lines"
            found.append(Breach(source.path, node.lineno, "§7", "long docstring", detail))

    return found


def _section_lines(docstring: str, header: str) -> list[str]:
    """The lines of one section of a docstring (`Args:`), up to a blank line or the next one."""

    lines = docstring.splitlines()
    stripped = [line.strip() for line in lines]
    if header not in stripped:
        return []

    section: list[str] = []
    for line in lines[stripped.index(header) + 1 :]:
        if not line.strip() or line.strip() in DOCSTRING_SECTIONS:
            break

        section.append(line)

    return section


def _args_problems(function: FunctionNode, docstring: str) -> list[str]:
    """What is wrong in a function's `Args:` and `Returns:`: an entry that names no parameter,
    or an entry over more than one line."""

    names = {argument.arg for argument in all_arguments(function)}
    entries = _section_lines(docstring, "Args:")
    entry_indent = min((len(line) - len(line.lstrip()) for line in entries), default=0)

    problems: list[str] = []
    for line in entries:
        entry = ARGS_ENTRY.match(line.strip())
        if len(line) - len(line.lstrip()) > entry_indent:
            problems.append("an Args entry over two lines")
        if entry is not None and entry.group(1).lstrip("*") not in names:
            problems.append(f"Args names {entry.group(1)}, no parameter")

    if len(_section_lines(docstring, "Returns:")) > 1:
        problems.append("Returns over more than one line")

    return problems


def check_args_sections(source: SourceFile) -> list[Breach]:
    """§7: `Args:` and `Returns:` entries that name no real parameter or run over one line."""

    found: list[Breach] = []
    for function in functions(source.tree):
        docstring = ast.get_docstring(function) or ""
        for problem in _args_problems(function, docstring):
            detail = f"{function.name}: {problem}"
            found.append(Breach(source.path, function.lineno, "§7", "Args or Returns", detail))

    return found


def _defines(path: str, name: str) -> bool:
    """Whether a Python file defines a name: a function, a class or an assignment."""

    definition = re.compile(rf"^\s*(?:async def|def|class)\s+{name}\b|^\s*{name}\s*[:=]")

    return any(definition.match(line) for line in read_lines(path))


def _citation_problem(path: str, name: str | None) -> str:
    """What is wrong with one cited path and name (None: the path alone); "" when they exist.
    Paths with a pattern (`*`, `{`, `<`) and data paths are not checked."""

    if any(mark in path for mark in "*{<") or path.startswith("data/"):
        return ""
    if not os.path.exists(path):
        return f"{path} does not exist"
    if name is None or not path.endswith(".py"):
        return ""
    if not _defines(path, name):
        return f"{path} has no {name}"

    return ""


def check_citations(source: SourceFile) -> list[Breach]:
    """§7: a comment or a docstring that cites a path, or a `path.py:name`, that does not exist."""

    text_tokens = (tokenize.COMMENT, tokenize.STRING, tokenize.FSTRING_MIDDLE)
    readline = io.StringIO("\n".join(source.lines) + "\n").readline

    found: list[Breach] = []
    for token in tokenize.generate_tokens(readline):
        if token.type not in text_tokens:
            continue

        for citation in CITATION.finditer(token.string):
            follows = token.string[citation.end() : citation.end() + 1]
            is_pattern = bool(follows) and follows in "*{<"
            cited = citation.group(1) + follows if is_pattern else citation.group(1)
            problem = _citation_problem(cited, citation.group(2))
            if problem:
                line = token.start[0] + token.string.count("\n", 0, citation.start())
                found.append(Breach(source.path, line, "§7", "dead citation", problem))

    return found


# --- §8 Types and data contracts -----------------------------------------------------------


def _parents(tree: ast.AST) -> dict[int, ast.AST]:
    """Each node's parent in a tree, by the child's node id."""

    parents: dict[int, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent

    return parents


def _is_row_container(node: ast.AST) -> bool:
    """Whether a node is the subscript of a row or table type (`dict[...]`, `pd.Series[...]`)."""

    if not isinstance(node, ast.Subscript):
        return False

    return ast.unparse(node.value).split(".")[-1] in ROW_CONTAINERS


def _is_inside_row(node: ast.AST, parents: dict[int, ast.AST]) -> bool:
    """Whether a node sits inside the subscript of a row or table type."""

    current = parents.get(id(node))
    while current is not None:
        if _is_row_container(current):
            return True

        current = parents.get(id(current))

    return False


def has_loose_any(annotation: ast.expr | None) -> bool:
    """Whether a type uses `Any` outside a row or a table (`Mapping[str, Any]` is fine); False
    for None, no type."""

    if annotation is None:
        return False

    tree = annotation_tree(annotation)
    parents = _parents(tree)
    for node in ast.walk(tree):
        is_any = isinstance(node, (ast.Name, ast.Attribute)) and ast.unparse(node).endswith("Any")
        if is_any and not _is_inside_row(node, parents):
            return True

    return False


def check_any(source: SourceFile) -> list[Breach]:
    """§8: `Any` in the type of a parameter, a field or a variable, outside a row or a table.
    A return typed `Any` is for the read pass: only an untyped third-party result may be."""

    found: list[Breach] = []
    for function in functions(source.tree):
        for argument in all_arguments(function):
            if has_loose_any(argument.annotation):
                detail = f"{function.name}({argument.arg})"
                found.append(Breach(source.path, argument.lineno, "§8", "loose Any", detail))

    for node in ast.walk(source.tree):
        if isinstance(node, ast.AnnAssign) and has_loose_any(node.annotation):
            detail = ast.unparse(node.target)
            found.append(Breach(source.path, node.lineno, "§8", "loose Any", detail))

    return found


def _has_reason(lines: list[str], line: int, rest_of_line: str) -> bool:
    """Whether a `type: ignore` or a `cast` has its reason: a comment after it on its line, or
    a comment line right above."""

    is_comment_above = line > 1 and lines[line - 2].strip().startswith("#")

    return "#" in rest_of_line or is_comment_above


def check_type_escapes(source: SourceFile) -> list[Breach]:
    """§8: a `# type: ignore` without its error code or a reason, and a `cast` without a
    reason. `[no-untyped-call]` on a call into an untyped library needs no reason."""

    found: list[Breach] = []
    for line, comment in comments(source.lines):
        escape = IGNORE_COMMENT.search(comment)
        if escape is None:
            continue

        if escape.group(1) is None:
            found.append(Breach(source.path, line, "§8", "type: ignore", "no error code"))

        is_untyped_library = escape.group(1) == "[no-untyped-call]"
        rest_of_comment = comment[escape.end() :]
        if not is_untyped_library and not _has_reason(source.lines, line, rest_of_comment):
            found.append(Breach(source.path, line, "§8", "type: ignore", "no reason"))

    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call) or ast.unparse(node.func) not in ("cast", "typing.cast"):
            continue

        rest_of_line = source.lines[node.lineno - 1].split("cast(", 1)[-1]
        if not _has_reason(source.lines, node.lineno, rest_of_line):
            found.append(Breach(source.path, node.lineno, "§8", "cast", "no reason"))

    return found


def _changes_itself(node: ast.ClassDef) -> bool:
    """Whether a class has a method that changes its own fields: an accumulator."""

    for method in functions(node):
        changes = [
            inner for inner in ast.walk(method) if isinstance(inner, (ast.Assign, ast.AugAssign))
        ]
        if any("self." in ast.unparse(change) for change in changes):
            return True

    return False


def _record_problem(node: ast.ClassDef) -> str:
    """What makes a class a loose record: a `NamedTuple`, or a dataclass that is not frozen and
    does not accumulate; "" for neither."""

    if any(ast.unparse(base).endswith("NamedTuple") for base in node.bases):
        return f"{node.name} is a NamedTuple"

    decorators = [ast.unparse(decorator) for decorator in node.decorator_list]
    is_dataclass = any(decorator.startswith("dataclass") for decorator in decorators)
    is_loose_dataclass = is_dataclass and not any(
        "frozen=True" in decorator for decorator in decorators
    )
    if is_loose_dataclass and not _changes_itself(node):
        return f"{node.name} is a dataclass that is not frozen"

    return ""


def _is_collection(values: ast.Tuple) -> bool:
    """Whether a tuple is a collection of like things (records or rows), not a record itself."""

    is_records = all(isinstance(value, ast.Call) for value in values.elts)
    is_rows = all(isinstance(value, ast.Tuple) for value in values.elts)

    return is_records or is_rows


def _is_tuple_record(node: ast.AST) -> bool:
    """Whether a node returns a tuple of 3 or more values, or unpacks 3 or more from a call."""

    if isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple):
        return len(node.value.elts) >= 3 and not _is_collection(node.value)
    if not isinstance(node, ast.Assign) or not isinstance(node.targets[0], ast.Tuple):
        return False

    return len(node.targets[0].elts) >= 3 and isinstance(node.value, ast.Call)


def check_records(source: SourceFile) -> list[Breach]:
    """§8: a record that is not a frozen dataclass, and outside tests a tuple of 3 or more
    values returned or unpacked from a call (a test's case table may use them)."""

    is_test = source.path.startswith("tests/")

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if isinstance(node, ast.ClassDef) and _record_problem(node):
            detail = _record_problem(node)
            found.append(Breach(source.path, node.lineno, "§8", "loose record", detail))
        if not is_test and _is_tuple_record(node):
            line = getattr(node, "lineno", 1)
            found.append(Breach(source.path, line, "§8", "loose record", "a tuple of 3 or more"))

    return found


# --- §9 Data and domain rules --------------------------------------------------------------


def check_clock(source: SourceFile) -> list[Breach]:
    """§9: today's date or time read outside `domain/clock.py`, the project's one clock."""

    if source.path == "domain/clock.py":
        return []

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if isinstance(node, ast.Call) and ast.unparse(node.func) in CLOCK_CALLS:
            detail = ast.unparse(node.func)
            found.append(Breach(source.path, node.lineno, "§9", "clock outside its home", detail))

    return found


# --- §11 Imports ---------------------------------------------------------------------------


def _is_project_module(module: str | None) -> bool:
    """Whether a module (None: a relative import's own package) is one of the project's."""

    return (module or "").split(".")[0] in PROJECT_PACKAGES


def _import_breaches(path: str, node: ast.ImportFrom) -> list[Breach]:
    """A wildcard import, or a `_private` name imported from a project module."""

    found: list[Breach] = []
    for alias in node.names:
        if alias.name == "*":
            found.append(Breach(path, node.lineno, "§11", "wildcard import", node.module or ""))
        if _is_project_module(node.module) and is_private(alias.name):
            found.append(Breach(path, node.lineno, "§11", "private name imported", alias.name))

    return found


def _aliases_of(node: ast.Import | ast.ImportFrom) -> list[str]:
    """The names one import binds to project modules or to names taken from them."""

    if isinstance(node, ast.ImportFrom):
        if not _is_project_module(node.module):
            return []

        return [alias.asname or alias.name for alias in node.names]

    imported = [alias for alias in node.names if _is_project_module(alias.name)]

    return [alias.asname or alias.name.split(".")[0] for alias in imported]


def _project_module_aliases(tree: ast.Module) -> set[str]:
    """The names a file binds to project modules and the names it imports from them."""

    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            aliases.update(_aliases_of(node))

    return aliases


def _is_private_module_name(node: ast.Attribute, aliases: set[str]) -> bool:
    """Whether an attribute reads a `_private` name of another project module."""

    is_module = isinstance(node.value, ast.Name) and node.value.id in aliases

    return is_module and is_private(node.attr)


def check_imports(source: SourceFile) -> list[Breach]:
    """§11: a wildcard import, and a `_private` name used from another project module."""

    aliases = _project_module_aliases(source.tree)

    found: list[Breach] = []
    for node in ast.walk(source.tree):
        if isinstance(node, ast.ImportFrom):
            found.extend(_import_breaches(source.path, node))
        if isinstance(node, ast.Attribute) and _is_private_module_name(node, aliases):
            detail = ast.unparse(node)
            found.append(Breach(source.path, node.lineno, "§11", "private name used", detail))

    return found


# --- §12 Tests -----------------------------------------------------------------------------


def _test_functions(source: SourceFile) -> list[FunctionNode]:
    """The `test_*` functions of a test module; [] outside `tests/`."""

    if not source.path.startswith("tests/"):
        return []

    return [function for function in functions(source.tree) if function.name.startswith("test_")]


def _is_property_test(function: FunctionNode) -> bool:
    """Whether a test is a Hypothesis property test: it carries `@given`."""

    return any("given" in ast.unparse(decorator) for decorator in function.decorator_list)


def check_test_names(source: SourceFile) -> list[Breach]:
    """§12: a test name of fewer than `MIN_TEST_NAME_WORDS` words, and a property test whose
    name does not say its rule holds for any input (`any`, `every`, `generated`)."""

    found: list[Breach] = []
    for function in _test_functions(source):
        words = [word for word in function.name.removeprefix("test_").split("_") if word]
        if len(words) < MIN_TEST_NAME_WORDS:
            found.append(
                Breach(source.path, function.lineno, "§12", "short test name", function.name)
            )

        says_any_input = bool({"any", "every", "generated"}.intersection(words))
        if _is_property_test(function) and not says_any_input:
            found.append(
                Breach(source.path, function.lineno, "§12", "property test name", function.name)
            )

    return found


def check_test_layout(source: SourceFile) -> list[Breach]:
    """§12: a test of more than `MAX_UNBROKEN_TEST` lines with no blank line between arrange,
    act and assert."""

    found: list[Breach] = []
    for function in _test_functions(source):
        body = source.lines[function.body[0].lineno - 1 : end_line(function)]
        has_blank = any(not line.strip() for line in body)
        if code_lines(source, function) > MAX_UNBROKEN_TEST and not has_blank:
            found.append(
                Breach(source.path, function.lineno, "§12", "no blank lines", function.name)
            )

    return found


def check_test_asserts(source: SourceFile) -> list[Breach]:
    """§12: an assert in a loop over cases that does not name its case."""

    if not source.path.startswith("tests/"):
        return []

    asserts: set[ast.Assert] = set()
    for loop in ast.walk(source.tree):
        if isinstance(loop, (ast.For, ast.While)):
            asserts.update(node for node in ast.walk(loop) if isinstance(node, ast.Assert))

    found: list[Breach] = []
    for node in asserts:
        if node.msg is None:
            found.append(
                Breach(source.path, node.lineno, "§12", "loop assert without its case", "")
            )

    return found


def _inline_strategies(decorator: ast.expr) -> list[ast.Call]:
    """The Hypothesis strategies a decorator builds in place (`st.integers(...)`)."""

    calls = [node for node in ast.walk(decorator) if isinstance(node, ast.Call)]

    return [call for call in calls if ast.unparse(call.func).startswith("st.")]


def check_strategies(source: SourceFile) -> list[Breach]:
    """§12: a Hypothesis strategy written in `@given` instead of named at the top."""

    found: list[Breach] = []
    for function in _test_functions(source):
        if not _is_property_test(function):
            continue

        for decorator in function.decorator_list:
            if _inline_strategies(decorator):
                found.append(
                    Breach(source.path, decorator.lineno, "§12", "inline strategy", function.name)
                )

    return found


# --- Markdown and file names ---------------------------------------------------------------


def check_markdown(path: str, lines: list[str]) -> list[Breach]:
    """§3.1: each British word of a Markdown file."""

    found: list[Breach] = []
    for line_number, line in enumerate(lines, 1):
        found.extend(spelling_breaches(path, line_number, line))

    return found


def check_file_name(path: str) -> list[Breach]:
    """§3.1: a British word in a file's path."""

    found: list[Breach] = []
    for word in WORD.finditer(path):
        american = american_form(word.group())
        if american is not None:
            detail = f"{word.group()} -> {american}"
            found.append(Breach(path, 1, "§3.1", "British spelling in the path", detail))

    return found


# --- The scan ------------------------------------------------------------------------------

SOURCE_RULES: tuple[Callable[[SourceFile], list[Breach]], ...] = (
    check_decorators,
    check_dynamic_dispatch,
    check_unused_parameters,
    check_names,
    check_bool_names,
    check_function_words,
    check_dataframe_names,
    check_spelling,
    check_else_after_exit,
    check_nesting,
    check_changed_arguments,
    check_positional_bools,
    check_parameter_count,
    check_none_documented,
    check_docstring_blank,
    check_return_blank,
    check_guard_blank,
    check_comment_blanks,
    check_conditions,
    check_nested_conditionals,
    check_comprehensions,
    check_lambdas,
    check_chosen_numbers,
    check_module_docstring,
    check_docstrings,
    check_docstring_prose,
    check_args_sections,
    check_citations,
    check_any,
    check_type_escapes,
    check_records,
    check_clock,
    check_imports,
    check_test_names,
    check_test_layout,
    check_test_asserts,
    check_strategies,
)
INDEX_RULES: tuple[Callable[[SourceFile, RepoIndex], list[Breach]], ...] = (
    check_inheritance,
    check_unpassed_parameters,
)


def scan_python(sources: list[SourceFile], index: RepoIndex) -> list[Breach]:
    """Every breach the scan finds in the Python files."""

    found: list[Breach] = []
    for source in sources:
        for rule in SOURCE_RULES:
            found.extend(rule(source))
        for index_rule in INDEX_RULES:
            found.extend(index_rule(source, index))

        found.extend(check_file_name(source.path))

    return found


def items_of(source: SourceFile) -> list[Item]:
    """The module and each class and function of one Python file, as items."""

    found = [Item(source.path, "<module>", 1, max(len(source.lines), 1))]
    for node in ast.walk(source.tree):
        if isinstance(node, SCOPE_TYPES):
            first = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
            found.append(Item(source.path, node.name, first, end_line(node)))

    return found


def one_off_exceptions(path: str, lines: list[str]) -> list[OneOffException]:
    """Every `exception §N: <why>` comment of one file."""

    found: list[OneOffException] = []
    for line_number, line in enumerate(lines, 1):
        comment_mark = "<!--" if path.endswith(".md") else "#"
        marker = EXCEPTION_COMMENT.search(line) if comment_mark in line else None
        if marker is not None:
            found.append(OneOffException(path, line_number, marker.group(1), marker.group(2)))

    return found


def is_excused(breach: Breach, exceptions: list[OneOffException]) -> bool:
    """Whether a one-off exception of the breach's section sits on its line or right above."""

    for exception in exceptions:
        is_same_place = exception.path == breach.path and breach.line - exception.line in (0, 1)
        if is_same_place and exception.section == breach.section.lstrip("§"):
            return True

    return False


def owner(file_items: list[Item], line: int) -> Item:
    """The innermost item of a file that holds a line."""

    holding = [item for item in file_items if item.first_line <= line <= item.last_line]

    return max(holding, key=lambda item: item.first_line)


def section_order(section: str) -> tuple[int, ...]:
    """A section's place in the guide: `§3.1` sorts before `§4`."""

    return tuple(int(part) for part in section.lstrip("§").split("."))


def print_breaches(breaches: list[Breach]) -> None:
    """Print the breaches grouped by rule, in the order of the guide."""

    by_rule: dict[tuple[str, str], list[Breach]] = defaultdict(list)
    for breach in breaches:
        by_rule[(breach.section, breach.rule)].append(breach)

    for section, rule in sorted(by_rule, key=lambda key: (section_order(key[0]), key[1])):
        rule_breaches = sorted(
            by_rule[(section, rule)], key=lambda breach: (breach.path, breach.line)
        )
        print(f"== {section} {rule} ({len(rule_breaches)})")
        for breach in rule_breaches:
            print(f"   {breach.path}:{breach.line}  {breach.detail}".rstrip())


def gate_share(counted_items: list[Item], failing: set[Item]) -> str:
    """The share of items that pass, as printed: "87.2 % (1394 items, 178 failing)"."""

    if not counted_items:
        return "n/a"

    failing_count = len([item for item in counted_items if item in failing])
    share = 100 * (len(counted_items) - failing_count) / len(counted_items)

    return f"{share:.1f} % ({len(counted_items)} items, {failing_count} failing)"


def print_parts(checked_items: list[Item], failing: set[Item]) -> None:
    """Print the items of each part, how many fail and the share that passes, then the gate."""

    print("== items")
    print(f"   {'part':<14}{'items':>7}{'failing':>9}   passing")
    for part in PARTS:
        part_items = [item for item in checked_items if part_of(item.path) == part]
        if part_items:
            part_failing = [item for item in part_items if item in failing]
            share = 100 * (len(part_items) - len(part_failing)) / len(part_items)
            print(f"   {part:<14}{len(part_items):>7}{len(part_failing):>9}{share:>9.1f} %")

    code_items = [item for item in checked_items if part_of(item.path) in GATE_CODE_PARTS]
    markdown_items = [item for item in checked_items if part_of(item.path) == "markdown"]
    code_share = gate_share(code_items, failing)
    markdown_share = gate_share(markdown_items, failing)
    print(f"style gate  code {code_share}  markdown {markdown_share}")


def chosen_paths(arguments: list[str], project_paths: list[str]) -> list[str]:
    """The project files the arguments name, a folder standing for every file inside it;
    every project file when there is no argument."""

    if not arguments:
        return project_paths

    chosen: list[str] = []
    for argument in arguments:
        prefix = argument.replace("\\", "/").rstrip("/")
        chosen.extend(
            path for path in project_paths if path == prefix or path.startswith(prefix + "/")
        )

    return sorted(set(chosen))


def scan_sources(sources: list[SourceFile], index: RepoIndex) -> Scan:
    """Scan Python files: their breaches, their modules, classes and functions, and their
    one-off exceptions."""

    counted_items: list[Item] = []
    exceptions: list[OneOffException] = []
    for source in sources:
        counted_items.extend(items_of(source))
        exceptions.extend(one_off_exceptions(source.path, source.lines))

    return Scan(scan_python(sources, index), counted_items, exceptions)


def scan_markdown(paths: list[str]) -> Scan:
    """Scan Markdown files: their spelling, each file one item, and their one-off exceptions."""

    breaches: list[Breach] = []
    counted_items: list[Item] = []
    exceptions: list[OneOffException] = []
    for path in paths:
        lines = read_lines(path)
        breaches.extend(check_markdown(path, lines) + check_file_name(path))
        counted_items.append(Item(path, "<file>", 1, max(len(lines), 1)))
        exceptions.extend(one_off_exceptions(path, lines))

    return Scan(breaches, counted_items, exceptions)


def failing_items(counted_items: list[Item], breaches: list[Breach]) -> set[Item]:
    """The items that hold at least one of the breaches."""

    items_by_path: dict[str, list[Item]] = defaultdict(list)
    for counted_item in counted_items:
        items_by_path[counted_item.path].append(counted_item)

    return {owner(items_by_path[breach.path], breach.line) for breach in breaches}


def print_exceptions(exceptions: list[OneOffException]) -> None:
    """Print every one-off exception, so the whole list can be read at any time."""

    print(f"== one-off exceptions ({len(exceptions)})")
    for exception in exceptions:
        print(f"   {exception.path}:{exception.line}  §{exception.section}  {exception.reason}")


def main() -> None:
    """Entry point: scan the given paths, or the whole project, and print the report."""

    # The console's code page cannot print "§"; UTF-8 can.
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")

    python_paths = project_files(".py")
    markdown_paths = project_files(".md")
    chosen = set(chosen_paths(sys.argv[1:], python_paths + markdown_paths))
    all_sources = [read_source(path) for path in python_paths]
    sources = [source for source in all_sources if source.path in chosen]

    python_scan = scan_sources(sources, build_index(all_sources))
    markdown_scan = scan_markdown([path for path in markdown_paths if path in chosen])
    exceptions = python_scan.exceptions + markdown_scan.exceptions
    breaches = python_scan.breaches + markdown_scan.breaches
    open_breaches = [breach for breach in breaches if not is_excused(breach, exceptions)]
    counted_items = python_scan.counted_items + markdown_scan.counted_items

    print_breaches(open_breaches)
    print_exceptions(exceptions)
    print_parts(counted_items, failing_items(counted_items, open_breaches))

    raise SystemExit(1 if open_breaches else 0)


if __name__ == "__main__":
    main()
