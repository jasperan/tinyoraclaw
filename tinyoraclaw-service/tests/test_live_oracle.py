"""Live integration tests against a real Oracle AI Database.

Skipped unless TINYORACLAW_TEST_LIVE=1. Connection comes from the usual sidecar env vars
(ORACLE_USER, ORACLE_PASSWORD, ORACLE_HOST, ORACLE_PORT, ORACLE_SERVICE / ORACLE_DSN).
Every row is namespaced with a per-run id so the suite can share a schema with real data;
it never truncates tables.
"""

import os
import time
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

pytestmark = pytest.mark.skipif(
    os.getenv("TINYORACLAW_TEST_LIVE") != "1", reason="set TINYORACLAW_TEST_LIVE=1 to run live Oracle tests"
)

RUN = uuid.uuid4().hex[:8]


@pytest_asyncio.fixture
async def live_client():
    from tinyoraclaw_service.config import TinyoraclawSettings
    from tinyoraclaw_service.db.connection import OracleConnectionManager
    from tinyoraclaw_service.db.schema import init_schema
    from tinyoraclaw_service.main import app
    from tinyoraclaw_service.services.chat_service import ChatService
    from tinyoraclaw_service.services.queue_service import QueueService
    from tinyoraclaw_service.services.schedule_service import ScheduleService
    from tinyoraclaw_service.services.session_service import SessionService
    from tinyoraclaw_service.services.task_service import TaskService

    settings = TinyoraclawSettings(oracle_pool_min=1, oracle_pool_max=4)
    mgr = OracleConnectionManager(settings)
    pool = await mgr.create_pool()
    result = await init_schema(pool)
    assert result["errors"] == [] or all("vector" in str(e).lower() for e in result["errors"]), result

    app.state.settings = settings
    app.state.pool = pool
    app.state.queue_service = QueueService(pool)
    app.state.chat_service = ChatService(pool)
    app.state.task_service = TaskService(pool)
    app.state.schedule_service = ScheduleService(pool)
    app.state.session_service = SessionService(pool)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://live") as client:
        yield client
    for name in ("queue_service", "chat_service", "task_service", "schedule_service", "session_service"):
        setattr(app.state, name, None)
    app.state.pool = None
    await mgr.close_pool()


async def test_health_reports_new_tables(live_client):
    body = (await live_client.get("/api/health")).json()
    for table in ("TINY_CHAT_MESSAGES", "TINY_AGENT_MESSAGES", "TINY_PROJECTS", "TINY_TASKS",
                  "TINY_TASK_COMMENTS", "TINY_SCHEDULES"):
        assert body["tables"][table] is True, table
    assert body["schema_version"] == "0.2.0"


async def test_queue_batch_claim_lifecycle(live_client):
    agent = f"agent_{RUN}"
    ids = []
    for i in range(3):
        r = await live_client.post("/api/queue/enqueue", json={
            "messageId": f"m_{RUN}_{i}", "channel": "chatroom" if i < 2 else "api",
            "sender": "alice", "message": f"hello {i}", "agent": agent, "fromAgent": "lead",
        })
        assert r.status_code == 200
        ids.append(r.json()["id"])

    dup = await live_client.post("/api/queue/enqueue", json={
        "messageId": f"m_{RUN}_0", "channel": "api", "sender": "alice", "message": "again", "agent": agent,
    })
    assert dup.json() == {"id": None, "status": "duplicate"}

    assert agent in (await live_client.get("/api/queue/pending-agents")).json()["agents"]

    claimed = (await live_client.post(f"/api/queue/claim-all/{agent}")).json()["messages"]
    assert [m["id"] for m in claimed] == ids
    assert all(m["status"] == "queued" and m["from_agent"] == "lead" for m in claimed)
    # Second claim gets nothing: rows are no longer pending.
    assert (await live_client.post(f"/api/queue/claim-all/{agent}")).json()["messages"] == []

    per_agent = {a["agent"]: a for a in (await live_client.get("/api/queue/agents")).json()["agents"]}
    assert per_agent[agent]["queued"] == 3

    await live_client.patch(f"/api/queue/{ids[0]}/processing")
    processing = {m["id"]: m["status"] for m in (await live_client.get("/api/queue/processing")).json()["messages"]}
    assert processing[ids[0]] == "processing" and processing[ids[1]] == "queued"

    await live_client.patch(f"/api/queue/{ids[0]}/complete")
    for _ in range(5):  # MAX_RETRIES -> dead
        await live_client.patch(f"/api/queue/{ids[1]}/fail", json={"error": "boom"})
        await live_client.post(f"/api/queue/claim-all/{agent}")
    dead_ids = [m["id"] for m in (await live_client.get("/api/queue/dead")).json()["messages"]]
    assert ids[1] in dead_ids
    assert (await live_client.post(f"/api/queue/dead/{ids[1]}/retry")).status_code == 200

    # Startup recovery (thresholdMs=0) returns queued/processing rows to pending.
    recovered = (await live_client.post("/api/queue/recover-stale?thresholdMs=0")).json()["recovered"]
    assert recovered >= 1
    status = (await live_client.get("/api/queue/status")).json()
    assert {"pending", "queued", "processing", "completed", "dead", "responsesPending"} <= set(status)


async def test_responses_carry_metadata(live_client):
    channel = f"ch_{RUN}"
    r = await live_client.post("/api/responses/enqueue", json={
        "messageId": f"r_{RUN}", "channel": channel, "sender": "bob", "message": "reply",
        "originalMessage": "q", "agent": "a", "files": ["/tmp/x"], "metadata": {"parseMode": "HTML"},
    })
    rid = r.json()["id"]
    pending = (await live_client.get(f"/api/responses/pending?channel={channel}")).json()["responses"]
    assert pending[0]["id"] == rid
    assert pending[0]["metadata"] == '{"parseMode": "HTML"}'
    await live_client.post(f"/api/responses/{rid}/ack")
    assert (await live_client.get(f"/api/responses/pending?channel={channel}")).json()["responses"] == []
    pruned = (await live_client.delete("/api/queue/prune/responses?olderThanMs=0")).json()["pruned"]
    assert pruned >= 1

    # Proactive messages have an empty original message ('' is NULL in Oracle).
    r = await live_client.post("/api/responses/enqueue", json={
        "messageId": f"p_{RUN}", "channel": channel, "sender": "bob", "message": "", "originalMessage": ""})
    assert r.status_code == 200
    proactive = (await live_client.get(f"/api/responses/pending?channel={channel}")).json()["responses"][0]
    assert proactive["message"] == "" and proactive["original_message"] == ""


async def test_chat_rooms_and_agent_history(live_client):
    team = f"team_{RUN}"
    for i in range(3):
        await live_client.post("/api/chat-messages", json={"teamId": team, "fromAgent": "coder", "message": f"m{i}"})
    msgs = (await live_client.get(f"/api/chat-messages/{team}?limit=2")).json()["messages"]
    assert [m["message"] for m in msgs] == ["m2", "m1"]

    agent = f"hist_{RUN}"
    await live_client.post("/api/agent-messages", json={
        "agentId": agent, "role": "user", "channel": "api", "sender": "u", "messageId": "x", "content": "hi"})
    await live_client.post("/api/agent-messages", json={
        "agentId": agent, "role": "assistant", "channel": "api", "sender": agent, "messageId": "x", "content": ""})
    hist = (await live_client.get(f"/api/agent-messages/{agent}")).json()["messages"]
    assert [m["role"] for m in hist] == ["assistant", "user"]
    assert hist[0]["content"] == ""
    assert len((await live_client.get("/api/agent-messages?limit=1")).json()["messages"]) == 1


async def test_kanban_projects_tasks_comments(live_client):
    project = (await live_client.post("/api/projects", json={"name": f"sys design {RUN}"})).json()["project"]
    assert project["prefix"] == "SD" + RUN[0].upper() and project["description"] == ""

    t1 = (await live_client.post("/api/tasks", json={"title": "first", "projectId": project["id"]})).json()["task"]
    t2 = (await live_client.post("/api/tasks", json={"title": "second", "projectId": project["id"],
                                                      "status": "todo", "assignee": "coder",
                                                      "assigneeType": "agent"})).json()["task"]
    assert (t1["number"], t2["number"]) == (1, 2)
    assert t1["identifier"] == f"{project['prefix']}-1"
    assert t1["assignee"] == "" and t1["projectId"] == project["id"]

    tasks = (await live_client.get(f"/api/tasks?projectId={project['id']}")).json()["tasks"]
    assert {t["id"] for t in tasks} == {t1["id"], t2["id"]}

    upd = (await live_client.put(f"/api/tasks/{t1['id']}", json={"status": "review", "description": "d"})).json()["task"]
    assert upd["status"] == "review" and upd["description"] == "d" and upd["title"] == "first"
    cleared = (await live_client.put(f"/api/tasks/{t1['id']}", json={"projectId": None})).json()["task"]
    assert "projectId" not in cleared and cleared["identifier"] == f"T-{cleared['number']}"

    await live_client.put("/api/tasks/reorder", json={"columns": {"done": [t2["id"], t1["id"]]}})
    got = (await live_client.get(f"/api/tasks/{t2['id']}")).json()
    assert got["task"]["status"] == "done" and got["task"]["sortOrder"] == 0 and got["commentCount"] == 0
    assert (await live_client.put("/api/tasks/reorder", json={"columns": {"bogus": []}})).status_code == 422

    c = (await live_client.post(f"/api/tasks/{t2['id']}/comments",
                                json={"author": "coder", "authorType": "agent", "content": "done!"})).json()["comment"]
    assert (await live_client.get(f"/api/tasks/{t2['id']}")).json()["commentCount"] == 1
    assert (await live_client.get(f"/api/tasks/{t2['id']}/comments")).json()["comments"][0]["content"] == "done!"

    # Deleting the project detaches its tasks (ON DELETE SET NULL); deleting a task cascades comments.
    assert (await live_client.delete(f"/api/projects/{project['id']}")).status_code == 200
    assert "projectId" not in (await live_client.get(f"/api/tasks/{t2['id']}")).json()["task"]
    assert (await live_client.delete(f"/api/tasks/{t2['id']}")).status_code == 200
    assert (await live_client.delete(f"/api/comments/{c['id']}")).status_code == 404
    assert (await live_client.delete(f"/api/tasks/{t1['id']}")).status_code == 200
    assert (await live_client.get(f"/api/tasks/{t1['id']}")).status_code == 404

    # Legacy import is a no-op once tables have data
    again = (await live_client.post("/api/tasks/import-legacy", json={"projects": [], "tasks": []})).json()
    assert again == {"projects": 0, "tasks": 0}


async def test_schedules_crud(live_client):
    sid = f"sched_{RUN}"
    rec = {"id": sid, "label": f"daily-{RUN}", "cron": "0 9 * * *", "agentId": "coder",
           "message": "standup", "channel": "schedule", "sender": "Scheduler", "enabled": True,
           "createdAt": int(time.time() * 1000)}
    assert (await live_client.put(f"/api/schedules/{sid}", json=rec)).status_code == 200
    rec2 = {**rec, "enabled": False, "message": "standup v2"}
    assert (await live_client.put(f"/api/schedules/{sid}", json=rec2)).status_code == 200

    listed = [s for s in (await live_client.get("/api/schedules?agentId=coder")).json()["schedules"] if s["id"] == sid]
    assert listed == [{**rec2}]

    clash = {**rec, "id": f"other_{RUN}"}
    assert (await live_client.put(f"/api/schedules/other_{RUN}", json=clash)).status_code == 409

    once = {**rec, "id": f"once_{RUN}", "label": f"once-{RUN}", "cron": "", "runAt": "2099-01-01T00:00:00Z"}
    await live_client.put(f"/api/schedules/once_{RUN}", json=once)
    got = [s for s in (await live_client.get("/api/schedules")).json()["schedules"] if s["id"] == f"once_{RUN}"][0]
    assert got["runAt"] == "2099-01-01T00:00:00Z" and got["cron"] == ""

    assert (await live_client.delete(f"/api/schedules/daily-{RUN}")).json()["schedule"]["id"] == sid
    assert (await live_client.delete(f"/api/schedules/once_{RUN}")).status_code == 200
    assert (await live_client.delete(f"/api/schedules/{sid}")).status_code == 404


async def test_sessions_still_work(live_client):
    team = f"sess_{RUN}"
    r = await live_client.post("/api/sessions/save", json={"teamId": team, "history": "# chat", "label": "x"})
    assert r.status_code == 200
    sessions = (await live_client.get(f"/api/sessions/{team}")).json()["sessions"]
    assert sessions and sessions[0]["team_id"] == team
