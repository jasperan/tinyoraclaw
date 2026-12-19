"""Repo-wide architecture checks. Stdlib only: no network, no database, no node_modules.

Run from the repository root: ``python3 -m unittest discover -s tests -v``

These pin the cross-layer rules of the fork: Oracle is reached only through the Python sidecar, and the
TypeScript layer talks to the sidecar through routes that exist.
"""

import ast
import json
import os
import re
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICE = ROOT / "tinyoraclaw-service"
TS_DIRS = (ROOT / "packages", ROOT / "tinyoffice" / "src")
PACKAGE_JSONS = (
    ROOT / "package.json",
    *sorted((ROOT / "packages").glob("*/package.json")),
    ROOT / "tinyoffice" / "package.json",
)
SKIP_PARTS = {"node_modules", ".venv", "dist", ".git", "__pycache__", ".next"}

ORACLE_DRIVER = re.compile(r"oracledb", re.I)
SQLITE_DRIVER = re.compile(r"sqlite|libsql|sql\.js", re.I)


def _files(base: Path, *suffixes: str):
    for directory, subdirs, names in os.walk(base):
        subdirs[:] = sorted(d for d in subdirs if d not in SKIP_PARTS)
        for name in sorted(names):
            if name.endswith(suffixes):
                yield Path(directory, name)


def ts_sources():
    for base in TS_DIRS:
        yield from _files(base, ".ts", ".tsx")


def ts_imports(text: str):
    """Module specifiers imported or required by a TypeScript source."""
    pattern = r"""(?:\bfrom\s+|\bimport\s+|\brequire\(\s*|\bimport\(\s*)['"]([^'"]+)['"]"""
    return re.findall(pattern, text)


def declared_packages(package_json: Path):
    data = json.loads(package_json.read_text())
    for field in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        yield from data.get(field, {})


def python_imports(path: Path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module


class OracleIsReachedOnlyThroughTheSidecar(unittest.TestCase):
    def test_typescript_has_no_oracle_driver(self):
        offenders = [
            f"{package_json.relative_to(ROOT)}: {name}"
            for package_json in PACKAGE_JSONS
            for name in declared_packages(package_json)
            if ORACLE_DRIVER.search(name)
        ]
        for source in ts_sources():
            offenders += [
                f"{source.relative_to(ROOT)}: import {spec}"
                for spec in ts_imports(source.read_text())
                if ORACLE_DRIVER.search(spec)
            ]
        self.assertEqual(offenders, [], "the TypeScript layer must use the sidecar HTTP API, never an Oracle driver")

    def test_only_the_sidecar_imports_the_python_oracle_driver(self):
        offenders = [
            str(path.relative_to(ROOT))
            for path in _files(ROOT, ".py")
            if SERVICE not in path.parents and any(m.split(".")[0] == "oracledb" for m in python_imports(path))
        ]
        self.assertEqual(offenders, [], "oracledb may only be imported inside tinyoraclaw-service/")
        self.assertTrue(any(m == "oracledb" for p in _files(SERVICE, ".py") for m in python_imports(p)))


class SqliteIsNotReintroduced(unittest.TestCase):
    def test_no_sqlite_dependency_or_import(self):
        offenders = [
            f"{package_json.relative_to(ROOT)}: {name}"
            for package_json in PACKAGE_JSONS
            for name in declared_packages(package_json)
            if SQLITE_DRIVER.search(name)
        ]
        for source in ts_sources():
            offenders += [
                f"{source.relative_to(ROOT)}: import {spec}"
                for spec in ts_imports(source.read_text())
                if SQLITE_DRIVER.search(spec)
            ]
        for path in _files(ROOT, ".py"):
            offenders += [
                f"{path.relative_to(ROOT)}: import {module}"
                for module in python_imports(path)
                if SQLITE_DRIVER.search(module)
            ]
        for pyproject in (ROOT / "pyproject.toml", SERVICE / "pyproject.toml"):
            project = tomllib.loads(pyproject.read_text()).get("project", {})
            requirements = list(project.get("dependencies", []))
            for extra in project.get("optional-dependencies", {}).values():
                requirements += extra
            offenders += [f"{pyproject.relative_to(ROOT)}: {req}" for req in requirements if SQLITE_DRIVER.search(req)]
        self.assertEqual(
            offenders, [], "Oracle replaced SQLite for the queue, sessions, transcripts and memories; do not bring it back"
        )


HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def _skip_quoted(text: str, i: int, quote: str) -> int:
    """Return the index just past a string or template literal starting at text[i]."""
    i += 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text[i] == quote:
            return i + 1
        elif quote == "`" and text.startswith("${", i):
            i = _skip_template_expr(text, i + 1)
        else:
            i += 1
    return i


def _skip_template_expr(text: str, brace_index: int) -> int:
    """Return the index just past the ``}`` matching the ``{`` at text[brace_index]."""
    depth, i = 0, brace_index
    while i < len(text):
        char = text[i]
        if char in "'\"`":
            i = _skip_quoted(text, i, char)
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return i


def _normalise_template(text: str) -> str:
    """Turn a TS template literal into a route path, dropping query-string parts."""
    out: list[str] = []
    i = 0
    while i < len(text):
        if text.startswith("${", i):
            i = _skip_template_expr(text, i + 1)
            if out and out[-1] == "/":
                out.append("{}")
            continue
        if text[i] == "?":
            break
        out.append(text[i])
        i += 1
    return "".join(out)


def _normalise(path: str) -> str:
    if "${" in path:
        path = _normalise_template(path)
    else:
        path = re.sub(r"\{[^}]*\}", "{}", path.split("?")[0])
    return path.rstrip("/") or "/"


def sidecar_routes():
    """(METHOD, path) pairs declared by the FastAPI routers of the sidecar."""
    routes = set()
    for module in sorted((SERVICE / "tinyoraclaw_service" / "api").glob("*.py")):
        tree = ast.parse(module.read_text())
        prefix = ""
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "APIRouter":
                for keyword in node.keywords:
                    if keyword.arg == "prefix":
                        prefix = ast.literal_eval(keyword.value)
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr in HTTP_METHODS
                    and decorator.args
                ):
                    routes.add((decorator.func.attr.upper(), _normalise(prefix + ast.literal_eval(decorator.args[0]))))
    return routes


def _call_arguments(text: str, name: str):
    """Raw argument text of each ``name(...)`` call (parentheses balanced, string literals skipped)."""
    for match in re.finditer(rf"\b{name}\(", text):
        depth, i = 1, match.end()
        while i < len(text) and depth:
            char = text[i]
            if char in "`'\"":
                quote, i = char, i + 1
                while i < len(text) and text[i] != quote:
                    i += 2 if text[i] == "\\" else 1
            elif char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            i += 1
        yield text[match.end() : i - 1]


def _first_literal(args: str) -> str | None:
    """Return the leading string/template literal of an argument list, if any."""
    start = len(args) - len(args.lstrip())
    if start >= len(args) or args[start] not in "'\"`":
        return None
    quote = args[start]
    end = _skip_quoted(args, start, quote)
    if end <= start + 1 or end > len(args) or args[end - 1] != quote:
        return None
    return args[start + 1 : end - 1]


def sidecar_client_calls():
    """(METHOD, path, file) for every literal sidecar call made by the TypeScript layer."""
    calls = []
    for source in ts_sources():
        text = source.read_text()
        for args in _call_arguments(text, "sidecarFetch"):
            path_literal = _first_literal(args)
            if path_literal is not None:  # the helper's own declaration passes a variable
                path = _normalise(path_literal)
                if path.startswith("/"):
                    calls.append((_method(args), path, source))
        for args in _call_arguments(text, "fetch"):
            url = _first_literal(args)
            if url is not None and url.startswith("${SIDECAR_URL}"):
                path_literal = url[len("${SIDECAR_URL}") :]
                if path_literal.startswith("/"):
                    calls.append((_method(args), _normalise(path_literal), source))
    return calls


def _method(args: str) -> str:
    match = re.search(r"""(?:method:\s*|jsonBody\(\s*)['"](\w+)['"]""", args)
    return match.group(1).upper() if match else "GET"


def _matches(client: str, server: str) -> bool:
    client_parts, server_parts = client.split("/"), server.split("/")
    return len(client_parts) == len(server_parts) and all(
        s == "{}" or c == s for c, s in zip(client_parts, server_parts)
    )


class TypeScriptCallsRoutesTheSidecarServes(unittest.TestCase):
    def test_every_sidecar_call_has_a_route(self):
        routes = sidecar_routes()
        calls = sidecar_client_calls()
        self.assertGreaterEqual(len(routes), 20, "route extraction found too few FastAPI routes")
        self.assertGreaterEqual(len(calls), 10, "call extraction found too few TypeScript sidecar calls")
        missing = [
            f"{method} {path} ({source.relative_to(ROOT)})"
            for method, path, source in calls
            if not any(m == method and _matches(path, p) for m, p in routes)
        ]
        self.assertEqual(missing, [], "TypeScript calls a sidecar route that no FastAPI router declares")


if __name__ == "__main__":
    unittest.main()
