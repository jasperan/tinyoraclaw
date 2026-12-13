"""Unit tests for the routes that back upstream TinyAGI's SQLite/JSON stores
(chat rooms, agent history, kanban, schedules) — no database required."""

import pytest
from pydantic import ValidationError

from tinyoraclaw_service.models.schedules import ScheduleRecord
from tinyoraclaw_service.models.tasks import ReorderTasksRequest, UpdateTaskRequest
from tinyoraclaw_service.services.task_service import gen_id, generate_prefix, pick_color, PROJECT_COLORS


@pytest.fixture
def no_services(app_no_db):
    for name in ("queue_service", "chat_service", "task_service", "schedule_service"):
        setattr(app_no_db.state, name, None)
    return app_no_db


@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/chat-messages", {"teamId": "t", "fromAgent": "a", "message": "m"}),
    ("get", "/api/chat-messages/t", None),
    ("get", "/api/agent-messages", None),
    ("get", "/api/agent-messages/a", None),
    ("get", "/api/projects", None),
    ("get", "/api/tasks", None),
    ("post", "/api/tasks", {"title": "x"}),
    ("get", "/api/schedules", None),
    ("post", "/api/queue/claim-all/a", None),
    ("get", "/api/queue/processing", None),
    ("get", "/api/queue/agents", None),
])
async def test_routes_503_without_database(no_services, client_no_db, method, path, body):
    kwargs = {"json": body} if body is not None else {}
    resp = await getattr(client_no_db, method)(path, **kwargs)
    assert resp.status_code == 503


async def test_agent_message_rejects_unknown_role(no_services, client_no_db):
    resp = await client_no_db.post("/api/agent-messages", json={
        "agentId": "a", "role": "system", "channel": "c", "sender": "s", "messageId": "m", "content": "x"})
    assert resp.status_code == 422


async def test_reorder_rejects_unknown_status(no_services, client_no_db):
    resp = await client_no_db.put("/api/tasks/reorder", json={"columns": {"bogus": ["t1"]}})
    assert resp.status_code == 422


async def test_schedule_path_and_body_id_must_match(app_no_db, client_no_db):
    app_no_db.state.schedule_service = object()  # truthy; request fails before use
    resp = await client_no_db.put("/api/schedules/a", json={
        "id": "b", "label": "l", "agentId": "x", "message": "m", "createdAt": 1})
    assert resp.status_code == 400
    app_no_db.state.schedule_service = None


def test_schedule_record_defaults():
    rec = ScheduleRecord(id="1", label="l", agentId="a", message="m", createdAt=1)
    assert (rec.cron, rec.channel, rec.sender, rec.enabled, rec.runAt) == ("", "schedule", "Scheduler", True, None)
    with pytest.raises(ValidationError):
        ScheduleRecord(id="1", label="", agentId="a", message="m", createdAt=1)


def test_reorder_and_update_models():
    assert ReorderTasksRequest(columns={"todo": ["a"]}).columns == {"todo": ["a"]}
    upd = UpdateTaskRequest(projectId=None)
    assert "projectId" in upd.model_dump(exclude_unset=True)
    assert "projectId" not in UpdateTaskRequest(title="t").model_dump(exclude_unset=True)


def test_prefix_color_and_id_helpers():
    assert generate_prefix("system") == "SYS"
    assert generate_prefix("sys design doc extra") == "SDD"
    assert generate_prefix("  ") == ""
    assert pick_color(len(PROJECT_COLORS)) == PROJECT_COLORS[0]
    ident = gen_id("task")
    assert ident.startswith("task_") and len(ident) == 13 and ident[5:].isalnum()
