"""Contract checks for the sidecar: schema, startup and configuration.

No database is involved: the schema is read from the module, startup runs against fakes, and the
guard in conftest.py turns any attempt to open an Oracle connection into a test failure.
"""

import ast
import re
from pathlib import Path

import oracledb
import pytest
from fastapi import FastAPI

from tinyoraclaw_service import main
from tinyoraclaw_service.api import init_routes
from tinyoraclaw_service.config import TinyoraclawSettings
from tinyoraclaw_service.db import schema

PACKAGE = Path(schema.__file__).resolve().parents[1]
ENV_EXAMPLE = PACKAGE.parents[1] / ".env.example"
TABLE_NAME = re.compile(r"(?<![A-Z_])TINY_[A-Z][A-Z_]*")
# TINY_META is schema versioning; TINY_PROJECTS is the workspace-level kanban project list.
UNSCOPED_TABLES = {"TINY_META", "TINY_PROJECTS"}
OWNER_COLUMNS = {"agent_id", "agent", "from_agent", "assignee", "author"}


def tables_used_in_sql() -> set[str]:
    """Table names appearing in string literals inside function bodies (docstrings excluded)."""
    used: set[str] = set()
    for module in PACKAGE.rglob("*.py"):
        for func in ast.walk(ast.parse(module.read_text())):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            docstring = func.body[0].value if isinstance(func.body[0], ast.Expr) else None
            for node in ast.walk(func):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and node is not docstring:
                    used.update(TABLE_NAME.findall(node.value))
    return used


def test_tables_queried_by_the_services_are_exactly_the_tables_init_creates():
    declared = set(schema.ALL_TABLES)
    used = tables_used_in_sql()
    assert used - declared == set(), "SQL touches a table that init_schema never creates"
    assert declared - used == set(), "init_schema creates a table that no SQL uses"


def test_every_data_table_is_scoped_by_agent():
    for name, ddl in schema.TABLE_DDL:
        if name in UNSCOPED_TABLES:
            continue
        columns = set(re.findall(r"^\s+(\w+)\s+[A-Z]", ddl, re.M))
        assert columns & OWNER_COLUMNS, f"{name} has no agent/owner column"


def test_env_example_documents_every_setting():
    documented = {m.upper() for m in re.findall(r"^#?\s*([A-Za-z]\w*)=", ENV_EXAMPLE.read_text(), re.M)}
    missing = [name.upper() for name in TinyoraclawSettings.model_fields if name.upper() not in documented]
    assert missing == [], f"settings missing from .env.example: {missing}"


class _FakeManager:
    def __init__(self, settings):
        self.settings = settings

    async def create_pool(self):
        return object()

    async def close_pool(self):
        pass


class _FakeService:
    def __init__(self, *args):
        pass

    async def initialize(self):
        pass

    async def close(self):
        pass


async def _run_startup(monkeypatch, auto_init: str | None) -> list:
    init_calls: list = []

    async def fake_init_schema(pool):
        init_calls.append(pool)
        return {"tables_created": [], "indexes_created": [], "errors": []}

    if auto_init is None:
        monkeypatch.delenv("AUTO_INIT", raising=False)
    else:
        monkeypatch.setenv("AUTO_INIT", auto_init)
    monkeypatch.setattr(main, "OracleConnectionManager", _FakeManager)
    monkeypatch.setattr(main, "init_schema", fake_init_schema)
    monkeypatch.setattr(main, "EmbeddingService", _FakeService)
    monkeypatch.setattr(main, "MemoryService", _FakeService)
    async with main.lifespan(FastAPI()):  # a throwaway app keeps app.state out of the other tests
        pass
    return init_calls


async def test_startup_creates_the_schema_only_when_auto_init_is_enabled(monkeypatch):
    assert len(await _run_startup(monkeypatch, "true")) == 1
    assert await _run_startup(monkeypatch, "false") == []
    assert await _run_startup(monkeypatch, None) == []


async def test_init_endpoint_creates_the_schema_on_demand(client, app_with_mocks, monkeypatch):
    calls = []

    async def fake_init_schema(pool):
        calls.append(pool)
        return {"tables_created": ["TINY_META"], "indexes_created": [], "errors": []}

    monkeypatch.setattr(init_routes, "init_schema", fake_init_schema)
    response = await client.post("/api/init")
    assert response.status_code == 200
    assert response.json()["tables_created"] == ["TINY_META"]
    assert calls == [app_with_mocks.state.pool]


async def test_init_endpoint_is_unavailable_without_a_pool(client_no_db):
    assert (await client_no_db.post("/api/init")).status_code == 503


@pytest.mark.parametrize("function", ["connect", "connect_async", "create_pool", "create_pool_async"])
def test_oracle_connections_are_blocked_while_testing(function):
    # Port 1 refuses connections, so this cannot reach a real database even if the guard is removed.
    with pytest.raises(RuntimeError, match="must not open Oracle connections"):
        getattr(oracledb, function)(user="u", password="p", dsn="127.0.0.1:1/blocked")
