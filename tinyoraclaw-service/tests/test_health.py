"""Tests for the health endpoint's degraded path.

A probe that fails is reported as "no tables" / "unknown" in the response, which is the
endpoint's contract. These tests pin the part that used to be silent: the failure is logged.
"""

import asyncio
import logging
from types import SimpleNamespace

from tinyoraclaw_service.api import health as health_module
from tinyoraclaw_service.db.schema import ALL_TABLES


class _StubPool:
    min = 1
    max = 4
    busy = 0
    opened = 1


def _request():
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                pool=_StubPool(),
                settings=SimpleNamespace(oracle_onnx_model="demo-model"),
            )
        )
    )


class TestHealthDegradedPath:
    def test_probe_failures_are_logged(self, caplog, monkeypatch):
        async def boom(_pool):
            raise RuntimeError("oracle unreachable")

        # check_tables_exist / get_schema_version are module attributes of api.health.
        monkeypatch.setattr(health_module, "check_tables_exist", boom)
        monkeypatch.setattr(health_module, "get_schema_version", boom)

        with caplog.at_level(logging.WARNING, logger="tinyoraclaw_service.api.health"):
            body = asyncio.run(health_module.health(_request()))

        # The response contract is unchanged...
        assert body["tables"] == {t: False for t in ALL_TABLES}
        assert body["schema_version"] == "unknown"
        assert body["status"] == "ok"
        # ...and the failure is now visible in the log.
        assert "table probe failed" in caplog.text
        assert "schema version probe failed" in caplog.text

    def test_healthy_path_logs_nothing(self, caplog, monkeypatch):
        async def ok(_pool):
            return {t: True for t in ALL_TABLES}

        async def version(_pool):
            return "1.2.3"

        monkeypatch.setattr(health_module, "check_tables_exist", ok)
        monkeypatch.setattr(health_module, "get_schema_version", version)

        with caplog.at_level(logging.WARNING, logger="tinyoraclaw_service.api.health"):
            body = asyncio.run(health_module.health(_request()))

        assert body["schema_version"] == "1.2.3"
        assert caplog.text == ""
