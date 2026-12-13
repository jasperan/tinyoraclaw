"""Kanban persistence (projects, tasks, comments) in Oracle AI Database.

Port of upstream TinyAGI's ``packages/server/src/tasks-db.ts`` (SQLite ``tasks.db``).
Returned dicts use the same camelCase shape as the upstream TypeScript ``Project``,
``Task`` and ``Comment`` interfaces, so the Node API server passes them through as-is.

Oracle treats '' as NULL, so optional text columns are nullable and mapped back to ''.
"""

import logging
import secrets
import string
import time

from ..db.lobs import read_lob

logger = logging.getLogger(__name__)

PROJECT_COLORS = [
    "#6366f1", "#8b5cf6", "#ec4899", "#f43f5e", "#ef4444",
    "#f97316", "#eab308", "#22c55e", "#14b8a6", "#06b6d4",
    "#3b82f6", "#a855f7",
]

_ID_ALPHABET = string.digits + string.ascii_lowercase

_TASK_SELECT = """
    SELECT t.id, t.task_number, t.title, t.description, t.status, t.assignee,
           t.assignee_type, t.project_id, t.sort_order, t.created_at, t.updated_at,
           p.prefix
    FROM TINY_TASKS t LEFT JOIN TINY_PROJECTS p ON t.project_id = p.id
"""

_PROJECT_SELECT = """
    SELECT id, name, description, prefix, color, status, created_at, updated_at
    FROM TINY_PROJECTS
"""


def _now_ms() -> int:
    return int(time.time() * 1000)


def gen_id(prefix: str) -> str:
    """Same format as upstream genId(): `<prefix>_<8 chars of [0-9a-z]>`."""
    return f"{prefix}_{''.join(secrets.choice(_ID_ALPHABET) for _ in range(8))}"


def generate_prefix(name: str) -> str:
    """Short prefix from a project name (e.g. "sys design" -> "SD", "system" -> "SYS")."""
    words = name.strip().split()
    if not words:
        return ""
    if len(words) == 1:
        return words[0][:3].upper()
    return "".join(w[0] for w in words[:3]).upper()


def pick_color(index: int) -> str:
    return PROJECT_COLORS[index % len(PROJECT_COLORS)]


class TaskService:
    def __init__(self, pool):
        self.pool = pool

    # ── Row mappers ───────────────────────────────────────────────────────

    @staticmethod
    async def _row_to_project(r) -> dict:
        return {
            "id": r[0],
            "name": r[1],
            "description": (await read_lob(r[2])) or "",
            "prefix": r[3] or "",
            "color": r[4] or PROJECT_COLORS[0],
            "status": r[5],
            "createdAt": int(r[6]),
            "updatedAt": int(r[7]),
        }

    @staticmethod
    async def _row_to_task(r) -> dict:
        num = int(r[1] or 0)
        prefix = r[11] or ""
        task = {
            "id": r[0],
            "number": num,
            "title": r[2],
            "description": (await read_lob(r[3])) or "",
            "status": r[4],
            "assignee": r[5] or "",
            "assigneeType": r[6] or "",
            "sortOrder": int(r[8] or 0),
            "createdAt": int(r[9]),
            "updatedAt": int(r[10]),
            "identifier": f"{prefix}-{num}" if prefix else f"T-{num}",
        }
        if r[7]:
            task["projectId"] = r[7]
        return task

    @staticmethod
    async def _row_to_comment(r) -> dict:
        return {
            "id": r[0],
            "taskId": r[1],
            "author": r[2],
            "authorType": r[3],
            "content": (await read_lob(r[4])) or "",
            "createdAt": int(r[5]),
        }

    # ── Projects ──────────────────────────────────────────────────────────

    async def get_projects(self, status: str | None = None) -> list[dict]:
        sql = _PROJECT_SELECT
        params: dict = {}
        if status:
            sql += " WHERE status = :status"
            params["status"] = status
        sql += " ORDER BY created_at DESC"
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(sql, params)
            return [await self._row_to_project(r) for r in await cursor.fetchall()]

    async def get_project(self, project_id: str) -> dict | None:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(_PROJECT_SELECT + " WHERE id = :id", {"id": project_id})
            row = await cursor.fetchone()
            return await self._row_to_project(row) if row else None

    async def create_project(self, data) -> dict:
        now = _now_ms()
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute("SELECT COUNT(*) FROM TINY_PROJECTS")
            (count,) = await cursor.fetchone()
            project = {
                "id": gen_id("proj"),
                "name": data.name,
                "description": data.description or "",
                "prefix": data.prefix or generate_prefix(data.name),
                "color": data.color or pick_color(int(count)),
                "status": data.status or "active",
                "createdAt": now,
                "updatedAt": now,
            }
            await cursor.execute(
                """
                INSERT INTO TINY_PROJECTS
                    (id, name, description, prefix, color, status, created_at, updated_at)
                VALUES (:id, :name, :description, :prefix, :color, :status, :created_at, :updated_at)
                """,
                {
                    "id": project["id"], "name": project["name"],
                    "description": project["description"], "prefix": project["prefix"],
                    "color": project["color"], "status": project["status"],
                    "created_at": now, "updated_at": now,
                },
            )
            await conn.commit()
            return project

    async def update_project(self, project_id: str, data) -> dict | None:
        existing = await self.get_project(project_id)
        if not existing:
            return None
        fields = data.model_dump(exclude_unset=True)
        updated = {**existing, **{k: v for k, v in fields.items() if v is not None}}
        updated["updatedAt"] = _now_ms()
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                """
                UPDATE TINY_PROJECTS
                SET name = :name, description = :description, prefix = :prefix,
                    color = :color, status = :status, updated_at = :updated_at
                WHERE id = :id
                """,
                {
                    "name": updated["name"], "description": updated["description"],
                    "prefix": updated["prefix"], "color": updated["color"],
                    "status": updated["status"], "updated_at": updated["updatedAt"],
                    "id": project_id,
                },
            )
            await conn.commit()
        return updated

    async def delete_project(self, project_id: str) -> bool:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute("DELETE FROM TINY_PROJECTS WHERE id = :id", {"id": project_id})
            changed = cursor.rowcount
            await conn.commit()
            return changed > 0

    # ── Tasks ─────────────────────────────────────────────────────────────

    async def get_tasks(
        self, project_id: str | None = None, status: str | None = None, assignee: str | None = None,
    ) -> list[dict]:
        conditions, params = [], {}
        if project_id:
            conditions.append("t.project_id = :project_id")
            params["project_id"] = project_id
        if status:
            conditions.append("t.status = :status")
            params["status"] = status
        if assignee:
            conditions.append("t.assignee = :assignee")
            params["assignee"] = assignee
        sql = _TASK_SELECT
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY t.sort_order ASC, t.created_at ASC"
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(sql, params)
            return [await self._row_to_task(r) for r in await cursor.fetchall()]

    async def get_task(self, task_id: str) -> dict | None:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(_TASK_SELECT + " WHERE t.id = :id", {"id": task_id})
            row = await cursor.fetchone()
            return await self._row_to_task(row) if row else None

    async def create_task(self, data) -> dict:
        now = _now_ms()
        status = data.status or "backlog"
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                "SELECT COALESCE(MAX(sort_order), -1) FROM TINY_TASKS WHERE status = :status",
                {"status": status},
            )
            (max_order,) = await cursor.fetchone()
            if data.projectId:
                await cursor.execute(
                    "SELECT COALESCE(MAX(task_number), 0) + 1 FROM TINY_TASKS WHERE project_id = :pid",
                    {"pid": data.projectId},
                )
            else:
                await cursor.execute(
                    "SELECT COALESCE(MAX(task_number), 0) + 1 FROM TINY_TASKS WHERE project_id IS NULL"
                )
            (next_num,) = await cursor.fetchone()
            task_id = gen_id("task")
            await cursor.execute(
                """
                INSERT INTO TINY_TASKS
                    (id, task_number, title, description, status, assignee, assignee_type,
                     project_id, sort_order, created_at, updated_at)
                VALUES (:id, :num, :title, :description, :status, :assignee, :assignee_type,
                        :project_id, :sort_order, :created_at, :updated_at)
                """,
                {
                    "id": task_id, "num": int(next_num), "title": data.title,
                    "description": data.description or "", "status": status,
                    "assignee": data.assignee or "", "assignee_type": data.assigneeType or "",
                    "project_id": data.projectId or None, "sort_order": int(max_order) + 1,
                    "created_at": now, "updated_at": now,
                },
            )
            await conn.commit()
        return await self.get_task(task_id)

    async def update_task(self, task_id: str, data) -> dict | None:
        fields = data.model_dump(exclude_unset=True)
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                """
                SELECT title, description, status, assignee, assignee_type, project_id, sort_order
                FROM TINY_TASKS WHERE id = :id
                """,
                {"id": task_id},
            )
            row = await cursor.fetchone()
            if not row:
                return None
            current = {
                "title": row[0], "description": await read_lob(row[1]), "status": row[2],
                "assignee": row[3], "assignee_type": row[4], "project_id": row[5], "sort_order": row[6],
            }

            def pick(key, column):
                value = fields.get(key)
                return current[column] if value is None else value

            project_id = (fields.get("projectId") or None) if "projectId" in fields else current["project_id"]
            await cursor.execute(
                """
                UPDATE TINY_TASKS
                SET title = :title, description = :description, status = :status,
                    assignee = :assignee, assignee_type = :assignee_type, project_id = :project_id,
                    sort_order = :sort_order, updated_at = :updated_at
                WHERE id = :id
                """,
                {
                    "title": pick("title", "title"),
                    "description": pick("description", "description"),
                    "status": pick("status", "status"),
                    "assignee": pick("assignee", "assignee"),
                    "assignee_type": pick("assigneeType", "assignee_type"),
                    "project_id": project_id,
                    "sort_order": pick("sortOrder", "sort_order"),
                    "updated_at": _now_ms(),
                    "id": task_id,
                },
            )
            await conn.commit()
        return await self.get_task(task_id)

    async def delete_task(self, task_id: str) -> bool:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute("DELETE FROM TINY_TASKS WHERE id = :id", {"id": task_id})
            changed = cursor.rowcount
            await conn.commit()
            return changed > 0

    async def reorder_tasks(self, columns: dict[str, list[str]]) -> None:
        """Move tasks between kanban columns and renumber sort_order, in one transaction."""
        now = _now_ms()
        rows = [
            {"status": status, "sort_order": i, "updated_at": now, "id": task_id}
            for status, task_ids in columns.items()
            for i, task_id in enumerate(task_ids)
        ]
        if not rows:
            return
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.executemany(
                """
                UPDATE TINY_TASKS SET status = :status, sort_order = :sort_order, updated_at = :updated_at
                WHERE id = :id
                """,
                rows,
            )
            await conn.commit()

    # ── Comments ──────────────────────────────────────────────────────────

    async def get_comments(self, task_id: str) -> list[dict]:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                """
                SELECT id, task_id, author, author_type, content, created_at
                FROM TINY_TASK_COMMENTS WHERE task_id = :task_id ORDER BY created_at ASC
                """,
                {"task_id": task_id},
            )
            return [await self._row_to_comment(r) for r in await cursor.fetchall()]

    async def create_comment(self, task_id: str, data) -> dict:
        comment = {
            "id": gen_id("cmt"),
            "taskId": task_id,
            "author": data.author,
            "authorType": data.authorType,
            "content": data.content,
            "createdAt": _now_ms(),
        }
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                """
                INSERT INTO TINY_TASK_COMMENTS (id, task_id, author, author_type, content, created_at)
                VALUES (:id, :task_id, :author, :author_type, :content, :created_at)
                """,
                {
                    "id": comment["id"], "task_id": task_id, "author": comment["author"],
                    "author_type": comment["authorType"], "content": comment["content"],
                    "created_at": comment["createdAt"],
                },
            )
            await conn.commit()
        return comment

    async def delete_comment(self, comment_id: str) -> bool:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute("DELETE FROM TINY_TASK_COMMENTS WHERE id = :id", {"id": comment_id})
            changed = cursor.rowcount
            await conn.commit()
            return changed > 0

    async def get_comment_count(self, task_id: str) -> int:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                "SELECT COUNT(*) FROM TINY_TASK_COMMENTS WHERE task_id = :task_id", {"task_id": task_id},
            )
            (count,) = await cursor.fetchone()
            return int(count)

    # ── Legacy JSON import (projects.json / tasks.json) ───────────────────

    async def import_legacy(self, projects: list, tasks: list) -> dict:
        """One-shot import of pre-Kanban JSON data, preserving ids.

        Each table is only filled when it is empty, so re-running is a no-op.
        Tasks are numbered per project in creation order, like upstream's backfill.
        """
        imported = {"projects": 0, "tasks": 0}
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute("SELECT COUNT(*) FROM TINY_PROJECTS")
            (project_count,) = await cursor.fetchone()
            if projects and int(project_count) == 0:
                await cursor.executemany(
                    """
                    INSERT INTO TINY_PROJECTS
                        (id, name, description, prefix, color, status, created_at, updated_at)
                    VALUES (:id, :name, :description, :prefix, :color, :status, :created_at, :updated_at)
                    """,
                    [
                        {
                            "id": p.id, "name": p.name, "description": p.description or "",
                            "prefix": generate_prefix(p.name), "color": pick_color(i),
                            "status": p.status or "active", "created_at": p.createdAt,
                            "updated_at": p.updatedAt,
                        }
                        for i, p in enumerate(projects)
                    ],
                )
                imported["projects"] = len(projects)

            await cursor.execute("SELECT COUNT(*) FROM TINY_TASKS")
            (task_count,) = await cursor.fetchone()
            if tasks and int(task_count) == 0:
                await cursor.execute("SELECT id FROM TINY_PROJECTS")
                known_projects = {r[0] for r in await cursor.fetchall()}
                counters: dict[str, int] = {}
                rows = []
                for i, t in enumerate(sorted(tasks, key=lambda t: t.createdAt)):
                    project_id = t.projectId if t.projectId in known_projects else None
                    key = project_id or "__global"
                    counters[key] = counters.get(key, 0) + 1
                    rows.append({
                        "id": t.id, "num": counters[key], "title": t.title,
                        "description": t.description or "", "status": t.status or "backlog",
                        "assignee": t.assignee or "", "assignee_type": t.assigneeType or "",
                        "project_id": project_id, "sort_order": i,
                        "created_at": t.createdAt, "updated_at": t.updatedAt,
                    })
                await cursor.executemany(
                    """
                    INSERT INTO TINY_TASKS
                        (id, task_number, title, description, status, assignee, assignee_type,
                         project_id, sort_order, created_at, updated_at)
                    VALUES (:id, :num, :title, :description, :status, :assignee, :assignee_type,
                            :project_id, :sort_order, :created_at, :updated_at)
                    """,
                    rows,
                )
                imported["tasks"] = len(rows)
            await conn.commit()
        if imported["projects"] or imported["tasks"]:
            logger.info("Imported legacy kanban data: %s", imported)
        return imported
