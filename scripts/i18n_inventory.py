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
    "static",
    "migrations",
    "__tests__",
}
FRONTEND_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts"}
TEMPLATE_SUFFIXES = {".html", ".htm"}
PYTHON_CALL_NAMES = {"ValidationError", "add_error", "HttpResponse"}
PYTHON_KEYWORDS = {"label", "help_text", "error_messages", "verbose_name", "choices"}
TRANSLATABLE_ATTRIBUTES = {"title", "alt", "aria-label", "placeholder"}


def _string_values(node: ast.AST) -> list[str]:
    """Return literal string values nested inside a call argument."""
    values: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if child.value.strip():
                values.append(child.value.strip())
    return values


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _call_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def _python_strings(source: str) -> list[tuple[str, str]]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source)
    except SyntaxError:
        return []

    found: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node.func)
        if name.startswith("messages.") or name.rsplit(".", 1)[-1] in PYTHON_CALL_NAMES:
            for argument in [*node.args, *(keyword.value for keyword in node.keywords)]:
                found.extend(("python", value) for value in _string_values(argument))
        for keyword in node.keywords:
            if keyword.arg in PYTHON_KEYWORDS:
                found.extend(
                    ("python", value) for value in _string_values(keyword.value)
                )
    return found


class _TemplateParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.strings: list[tuple[str, str]] = []
        self.script_depth = 0
        self.style_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self.script_depth += 1
        elif tag.lower() == "style":
            self.style_depth += 1
        if self.style_depth:
            return
        for name, value in attrs:
            if value and (
                name.lower() in TRANSLATABLE_ATTRIBUTES
                or (name.lower() == "value" and tag.lower() in {"button", "input"})
            ):
                self._add(value)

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
        data = re.sub(r"{%.*?%}|{{.*?}}", " ", data, flags=re.DOTALL)
        self._add(data)

    def _add(self, value: str) -> None:
        value = value.strip()
        if value and not value.startswith("{%") and not value.startswith("{{"):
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
    except (ValueError, AssertionError):
        pass
    return parser.strings


def _frontend_strings(source: str) -> list[tuple[str, str]]:
    # Drop comments before the intentionally broad literal/JSX candidate scans.
    source = re.sub(
        r"/\*.*?\*/|(^|\s)//[^\n]*", " ", source, flags=re.DOTALL | re.MULTILINE
    )
    found: list[tuple[str, str]] = []
    for match in re.finditer(r"(['\"])(?P<value>(?:\\.|(?!\1).)*)\1", source):
        value = match.group("value").strip()
        if value:
            found.append(("frontend", value))

    # Plain JSX text is not quoted, so collect text between JSX tags separately.
    for match in re.finditer(r">([^<>{}]+)<", source):
        value = match.group(1).strip()
        if value and not value.startswith("/"):
            found.append(("frontend", value))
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


def _excluded(relative: Path) -> bool:
    parts = relative.parts
    if any(part in EXCLUDED_PARTS for part in parts):
        return True
    if any(".test." in part for part in parts):
        return True
    for index in range(len(parts) - 2):
        if parts[index : index + 3] == ("src", "i18n", "locales"):
            return True
    return False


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
    for directory, subdirectories, filenames in os.walk(root):
        current = Path(directory)
        subdirectories[:] = [
            name for name in subdirectories if name not in EXCLUDED_PARTS
        ]
        for filename in sorted(filenames):
            path = current / filename
            if path.suffix.lower() not in suffixes:
                continue
            relative = path.relative_to(root)
            if _excluded(relative):
                continue
            app_name = relative.parts[0] if len(relative.parts) > 1 else "root"
            if app and app_name != app:
                continue
            try:
                source = path.read_text(encoding="utf-8")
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
        "Generated by `scripts/i18n_inventory.py`. Counts are heuristic candidate strings, not a reviewed translation catalog.",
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
