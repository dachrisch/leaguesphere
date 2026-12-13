"""Approximate inventory of user-facing strings across LeagueSphere source files."""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import warnings
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

EXCLUDED_PARTS = {
    "node_modules",
    ".venv",
    ".install",
    "htmlcov",
    "coverage",
    "migrations",
    "__tests__",
    "dist",
    "venv",
}
FRONTEND_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
TEMPLATE_SUFFIXES = {".html", ".htm"}
PYTHON_CALL_NAMES = {
    "ValidationError",
    "add_error",
    "HttpResponse",
    "JsonResponse",
    "Response",
}
PYTHON_KEYWORDS = {
    "label",
    "help_text",
    "error_messages",
    "verbose_name",
    "verbose_name_plural",
    "choices",
}
TRANSLATABLE_ATTRIBUTES = {"title", "alt", "aria-label", "placeholder"}
BUNDLE_STATIC_DIRS = {
    "gameday_designer/static/gameday_designer/js",
    "journey/static/journey_dashboard",
    "journey_dashboard/static/journey_dashboard",
    "liveticker/static/liveticker/js",
    "liveticker/static/liveticker/v2/js",
    "passcheck/static/passcheck/js",
    "scorecard/static/scorecard/js",
    "scorecard_v2/static/scorecard_v2/js",
    "share/static/share",
}
BUNDLE_SUFFIXES = {".js", ".css", ".woff", ".woff2", ".html"}
HANDWRITTEN_STATIC = {
    "league_manager/static/league_manager/js/live_nav.js",
    "officials/static/officials/js/statistics_toggle.js",
    "officials/static/officials/js/all_teams_search.js",
    "scorecard_v2/static/scorecard_v2/sw.js",
    "scorecard_v2/static/scorecard_v2/offline.html",
    "scorecard_v2/static/scorecard_v2/app-shell.html",
}


def _string_values(node: ast.AST) -> list[str]:
    """Return literal string values, excluding dict keys and nested call args."""
    values: list[str] = []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if node.value.strip():
            values.append(node.value.strip())
    elif isinstance(node, ast.Dict):
        for value in node.values:
            values.extend(_string_values(value))
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for child in node.elts:
            values.extend(_string_values(child))
    return values


def _choice_values(node: ast.AST) -> list[str]:
    """Return labels (the second member) from Django choice pairs."""
    values: list[str] = []
    if isinstance(node, (ast.List, ast.Tuple)):
        for choice in node.elts:
            if isinstance(choice, (ast.List, ast.Tuple)) and len(choice.elts) > 1:
                values.extend(_string_values(choice.elts[1]))
    return values


def _call_name(node: ast.AST) -> str:
    """Build a dotted call name iteratively to tolerate deeply nested attributes."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _python_strings(source: str) -> list[tuple[str, str]]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source)
    except (SyntaxError, RecursionError, ValueError):
        return []

    found: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _call_name(node.func)
            short_name = name.rsplit(".", 1)[-1]
            targeted_call = (
                name.startswith("messages.") or short_name in PYTHON_CALL_NAMES
            )
            if targeted_call:
                # messages.*: only the message; add_error: only the message argument.
                if name.startswith("messages."):
                    arguments, keywords = node.args, []
                elif short_name == "add_error":
                    arguments = node.args[-1:]
                    keywords = [k for k in node.keywords if k.arg == "error"]
                else:
                    arguments, keywords = node.args, node.keywords
                for argument in arguments:
                    found.extend(
                        ("python", value) for value in _string_values(argument)
                    )
                for keyword in keywords:
                    values = (
                        _choice_values(keyword.value)
                        if keyword.arg == "choices"
                        else _string_values(keyword.value)
                    )
                    found.extend(("python", value) for value in values)
            for keyword in node.keywords:
                if keyword.arg in PYTHON_KEYWORDS and not targeted_call:
                    values = (
                        _choice_values(keyword.value)
                        if keyword.arg == "choices"
                        else _string_values(keyword.value)
                    )
                    found.extend(("python", value) for value in values)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {target.id for target in targets if isinstance(target, ast.Name)}
            value = node.value
            for name in names & PYTHON_KEYWORDS:
                values = (
                    _choice_values(value)
                    if name == "choices"
                    else _string_values(value)
                )
                found.extend(("python", item) for item in values)
    return found


def _looks_like_ui_text(value: str, *, allow_lowercase_word: bool = False) -> bool:
    """Reject empty, punctuation-only, URL, path, and code-shaped frontend text."""
    value = value.strip()
    if not value:
        return False
    if not any(char.isalpha() for char in value):
        return False
    if not re.search(r"\s", value):
        if re.search(r"https?://", value, flags=re.IGNORECASE):
            return False
        if "/" in value or "\\" in value:
            return False
    if re.search(r"\.(?:ts|js|json|css|html)$", value, flags=re.IGNORECASE):
        return False
    if re.fullmatch(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+", value):
        return False
    if len(value) == 1:
        return False
    if re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", value):
        return False
    if re.fullmatch(r"[A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*", value):
        return False
    if re.fullmatch(r"[a-z]+", value):
        if not allow_lowercase_word:
            return False
    elif re.fullmatch(r"[a-z][A-Za-z0-9]*", value):
        # camelCase identifiers are not prose, even in text-node contexts.
        return False
    if re.fullmatch(r"[a-z]+(?:-[a-z0-9]+)+", value):
        return False
    if re.fullmatch(r"\d+-[A-Z][A-Za-z0-9]*(?:-[A-Z][A-Za-z0-9]*)*", value):
        return True
    words = re.findall(r"[A-Za-z0-9_-]+", value)
    if (
        len(words) > 1
        and any("-" in word for word in words)
        and all(word == word.lower() for word in words)
    ):
        # A class attribute made up of CSS utility/class names.
        return False
    return True


def _strip_template_tokens(value: str) -> str:
    return re.sub(r"{%.*?%}|{{.*?}}|{#.*?#}", " ", value, flags=re.DOTALL).strip()


class _TemplateParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.strings: list[tuple[str, str]] = []
        self.script_depth = 0
        self.style_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lowered = tag.lower()
        if lowered == "script":
            self.script_depth += 1
        elif lowered == "style":
            self.style_depth += 1
        if self.style_depth:
            return
        attr_map = {name.lower(): value for name, value in attrs}
        for name, value in attrs:
            lowered_name = name.lower()
            if lowered_name == "value" and lowered == "input":
                if (attr_map.get("type") or "").lower() == "hidden":
                    continue
            if value and (
                lowered_name in TRANSLATABLE_ATTRIBUTES
                or (lowered_name == "value" and lowered in {"button", "input"})
            ):
                self._add(_strip_template_tokens(value))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        script_depth, style_depth = self.script_depth, self.style_depth
        self.handle_starttag(tag, attrs)
        self.script_depth, self.style_depth = script_depth, style_depth

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self.script_depth:
            self.script_depth -= 1
        elif tag.lower() == "style" and self.style_depth:
            self.style_depth -= 1

    def handle_data(self, data: str) -> None:
        if self.style_depth:
            return
        if self.script_depth:
            self.strings.extend(_frontend_strings(data))
            return
        self._add(
            _strip_template_tokens(data),
            allow_lowercase_word=True,
        )

    def _add(self, value: str, *, allow_lowercase_word: bool = False) -> None:
        value = value.strip()
        if _looks_like_ui_text(value, allow_lowercase_word=allow_lowercase_word):
            self.strings.append(("template", value))


def _template_strings(source: str) -> list[tuple[str, str]]:
    # Django translation blocks already wrap their contents and are not candidates.
    source = re.sub(
        r"{%\s*(?:blocktranslate|blocktrans)\b.*?%}.*?{%\s*end(?:blocktranslate|blocktrans)\s*%}",
        " ",
        source,
        flags=re.DOTALL,
    )
    source = re.sub(
        r"{%\s*(?:translate|trans)\s*%}.*?{%\s*end(?:translate|trans)\s*%}",
        " ",
        source,
        flags=re.DOTALL,
    )
    source = re.sub(r"{%\s*(?:translate|trans)\b.*?%}", " ", source)
    parser = _TemplateParser()
    try:
        parser.feed(source)
        parser.close()
    except (ValueError, AssertionError):
        return []
    return parser.strings


def _is_apostrophe(source: str, index: int) -> bool:
    """A single quote between word characters is prose, not a string delimiter."""
    return (
        source[index] == "'"
        and 0 < index < len(source) - 1
        and source[index - 1].isalnum()
        and source[index + 1].isalnum()
    )


def _strip_js_comments(source: str) -> str:
    """Remove JS comments while preserving quoted strings and line positions."""
    output: list[str] = []
    index = 0
    quote: str | None = None
    escaped = False
    while index < len(source):
        char = source[index]
        if quote:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            index += 1
            continue
        if char in {"'", '"', "`"} and not _is_apostrophe(source, index):
            quote = char
            output.append(char)
            index += 1
            continue
        if source.startswith("//", index):
            end = source.find("\n", index)
            if end == -1:
                break
            output.append("\n")
            index = end + 1
            continue
        if source.startswith("/*", index):
            end = source.find("*/", index + 2)
            if end == -1:
                break
            output.extend("\n" for char in source[index : end + 2] if char == "\n")
            index = end + 2
            continue
        output.append(char)
        index += 1
    return "".join(output)


def _template_literal_parts(value: str) -> list[str]:
    """Return static template literal portions, omitting balanced ${...} spans."""
    parts: list[str] = []
    start = 0
    index = 0
    while index < len(value):
        if value.startswith("${", index):
            part = value[start:index].strip()
            if part:
                parts.append(part)
            index += 2
            depth = 1
            quote: str | None = None
            escaped = False
            while index < len(value) and depth:
                char = value[index]
                if quote:
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == quote:
                        quote = None
                elif char in {"'", '"', "`"}:
                    quote = char
                elif char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                index += 1
            start = index
        else:
            index += 1
    part = value[start:].strip()
    if part:
        parts.append(part)
    return parts


def _frontend_strings(source: str) -> list[tuple[str, str]]:
    source = _strip_js_comments(source)
    found: list[tuple[str, str]] = []
    index = 0
    while index < len(source):
        quote = source[index]
        if quote not in {"'", '"', "`"} or _is_apostrophe(source, index):
            index += 1
            continue
        start = index + 1
        index += 1
        escaped = False
        while index < len(source):
            char = source[index]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                value = source[start:index]
                values = (
                    _template_literal_parts(value) if quote == "`" else [value.strip()]
                )
                found.extend(
                    ("frontend", item) for item in values if _looks_like_ui_text(item)
                )
                index += 1
                break
            index += 1
        else:
            continue

    # JSX text may contain expressions between user-visible fragments.
    for match in re.finditer(r">([^<>]+)<", source):
        text = re.sub(r"{[^{}]*}", " ", match.group(1))
        text = re.sub(r"\s+", " ", text).strip()
        text = re.sub(r"\s+([,.;:!?])", r"\1", text)
        if _looks_like_ui_text(text, allow_lowercase_word=True):
            found.append(("frontend", text))
    return found


def scan_file(path: Path, source: str) -> list[tuple[str, str]]:
    """Scan one source file and return (area, candidate string) pairs."""
    suffix = path.suffix.lower()
    if suffix == ".py":
        return _python_strings(source)
    if suffix in TEMPLATE_SUFFIXES:
        return _template_strings(source)
    if suffix in FRONTEND_SUFFIXES:
        return _frontend_strings(source)
    return []


def _is_generated_bundle(relative: Path) -> bool:
    path = relative.as_posix()
    if path in HANDWRITTEN_STATIC:
        return False
    parts = relative.parts
    if "static" in parts:
        index = parts.index("static")
        if len(parts) > index + 2 and parts[index + 2] == "js":
            return True
    for directory in BUNDLE_STATIC_DIRS:
        prefix = directory + "/"
        if path.startswith(prefix):
            remainder = path[len(prefix) :]
            if Path(remainder).suffix.lower() in BUNDLE_SUFFIXES:
                return True
    return False


def _excluded(relative: Path) -> bool:
    parts = relative.parts
    if parts and parts[0] in {"tests", "hardening"}:
        return True
    if any(part in EXCLUDED_PARTS or part.startswith(".") for part in parts):
        return True
    if any(".test." in part for part in parts):
        return True
    if "public_golden" in parts and parts[:2] == ("scripts", "equivalence"):
        return True
    if any(
        part == "generated"
        and index + 1 < len(parts)
        and parts[index + 1].endswith(".d.ts")
        for index, part in enumerate(parts)
    ):
        return True
    if relative.suffix == ".py" and (
        "tests" in parts
        or relative.name.startswith("test_")
        or relative.name.endswith("_test.py")
    ):
        return True
    if _is_generated_bundle(relative):
        return True
    for index in range(len(parts) - 2):
        if parts[index : index + 3] == ("src", "i18n", "locales"):
            return True
    return False


def _read_source(path: Path) -> str:
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        if path.suffix.lower() == ".py":
            return data.decode("latin-1")
        raise


def scan_repository(
    root: Path, app: str | None = None
) -> dict[str, dict[str, dict[str, Any]]]:
    """Scan supported files, grouping counts and top files by app and area."""
    root = Path(root).resolve()
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    files: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(int))
    )
    suffixes = {".py", *TEMPLATE_SUFFIXES, *FRONTEND_SUFFIXES}
    for directory, subdirectories, filenames in os.walk(root, followlinks=False):
        current = Path(directory)
        subdirectories[:] = [
            name
            for name in subdirectories
            if name not in EXCLUDED_PARTS
            and not name.startswith(".")
            and not (current / name).is_symlink()
        ]
        for filename in sorted(filenames):
            path = current / filename
            if path.is_symlink() or path.suffix.lower() not in suffixes:
                continue
            relative = path.relative_to(root)
            if _excluded(relative):
                continue
            app_name = relative.parts[0] if len(relative.parts) > 1 else "root"
            if app and app_name != app:
                continue
            try:
                source = _read_source(path)
            except (OSError, UnicodeError):
                continue
            candidates = scan_file(relative, source)
            for area, _value in candidates:
                counts[app_name][area] += 1
                files[app_name][area][relative.as_posix()] += 1

    result: dict[str, dict[str, dict[str, Any]]] = {}
    for app_name in sorted(counts):
        result[app_name] = {}
        for area in sorted(counts[app_name]):
            area_files = files[app_name][area]
            result[app_name][area] = {
                "count": counts[app_name][area],
                "files": [
                    {"path": name, "count": count}
                    for name, count in sorted(
                        area_files.items(), key=lambda item: (-item[1], item[0])
                    )
                ],
            }
    return result


def _markdown(inventory: dict[str, dict[str, dict[str, Any]]]) -> str:
    total = sum(
        area_data["count"]
        for app_areas in inventory.values()
        for area_data in app_areas.values()
    )
    lines = [
        "# i18n String Inventory",
        "",
        "Regenerate with: `python3 scripts/i18n_inventory.py --root . --format markdown --output docs/topics/guides/i18n-inventory.md`.",
        "",
        "Counts are heuristic candidate strings, not a reviewed translation catalog. Frontend and template candidates are filtered to drop code-like literals; Python candidates remain unfiltered because backend error messages can be lowercase English. The scanner skips dot-directories, generated bundles, Python tests, __tests__ and *.test.* files, the top-level tests/ and hardening/ trees, migrations, and generated API declarations; handcrafted assets under `static/` are included. It does not parse JavaScript/TypeScript fully, so nested template literals, expressions and generated-code boundaries may still produce false positives or misses.",
        "",
        "## Summary",
        "",
        "| App | Area | Strings | Top files |",
        "| --- | --- | ---: | --- |",
    ]
    for app_name, areas in inventory.items():
        for area, data in areas.items():
            top = ", ".join(
                f"`{item['path']}` ({item['count']})" for item in data["files"][:5]
            )
            lines.append(f"| `{app_name}` | {area} | {data['count']} | {top} |")
    lines.extend(["", f"**Total candidate strings: {total}**", ""])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--app")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if not args.root.is_dir():
        parser.error(f"root is not a directory: {args.root}")

    inventory = scan_repository(args.root, args.app)
    if args.format == "json":
        rendered = json.dumps(inventory, ensure_ascii=False, indent=2) + "\n"
    else:
        rendered = _markdown(inventory)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
