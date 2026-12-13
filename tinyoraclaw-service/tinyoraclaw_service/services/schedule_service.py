"""Cron / one-shot schedules in Oracle AI Database.

Replaces upstream TinyAGI's ``~/.tinyagi/schedules.json``. Because the CLI, the API
server and the scheduler all read the same TINY_SCHEDULES table, a schedule created
from any of them is visible to the running daemon without a restart.
"""

import logging

import oracledb

from ..db.lobs import read_lob

logger = logging.getLogger(__name__)


class DuplicateLabelError(Exception):
    pass


class ScheduleService:
    def __init__(self, pool):
        self.pool = pool

    @staticmethod
    async def _row_to_schedule(r) -> dict:
        schedule = {
            "id": r[0],
            "label": r[1],
            "cron": r[2] or "",
            "agentId": r[4],
            "message": await read_lob(r[5]),
            "channel": r[6],
            "sender": r[7],
            "enabled": bool(r[8]),
            "createdAt": int(r[9]),
        }
        if r[3]:
            schedule["runAt"] = r[3]
        return schedule

    async def list_schedules(self, agent_id: str | None = None) -> list[dict]:
        sql = """
            SELECT id, label, cron, run_at, agent_id, message, channel, sender, enabled, created_at
            FROM TINY_SCHEDULES
        """
        params: dict = {}
        if agent_id:
            sql += " WHERE agent_id = :agent_id"
            params["agent_id"] = agent_id
        sql += " ORDER BY created_at ASC"
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(sql, params)
            return [await self._row_to_schedule(r) for r in await cursor.fetchall()]

    async def upsert_schedule(self, s) -> dict:
        params = {
            "id": s.id, "label": s.label, "cron": s.cron or None, "run_at": s.runAt or None,
            "agent_id": s.agentId, "message": s.message, "channel": s.channel or "schedule",
            "sender": s.sender or "Scheduler", "enabled": 1 if s.enabled else 0,
            "created_at": s.createdAt,
        }
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            try:
                await cursor.execute(
                    """
                    MERGE INTO TINY_SCHEDULES t
                    USING (SELECT :id AS id FROM DUAL) src
                    ON (t.id = src.id)
                    WHEN MATCHED THEN UPDATE SET
                        label = :label, cron = :cron, run_at = :run_at, agent_id = :agent_id,
                        message = :message, channel = :channel, sender = :sender, enabled = :enabled
                    WHEN NOT MATCHED THEN INSERT
                        (id, label, cron, run_at, agent_id, message, channel, sender, enabled, created_at)
                    VALUES
                        (:id, :label, :cron, :run_at, :agent_id, :message, :channel, :sender, :enabled, :created_at)
                    """,
                    params,
                )
            except oracledb.IntegrityError as e:
                if "ORA-00001" in str(e):
                    raise DuplicateLabelError(f"A schedule with label '{s.label}' already exists") from e
                raise
            await conn.commit()
        return s.model_dump(exclude_none=True)

    async def delete_schedule(self, id_or_label: str) -> dict | None:
        """Delete by id or label; returns the deleted schedule (or None)."""
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                """
                SELECT id, label, cron, run_at, agent_id, message, channel, sender, enabled, created_at
                FROM TINY_SCHEDULES WHERE id = :v OR label = :v2
                FETCH FIRST 1 ROWS ONLY
                """,
                {"v": id_or_label, "v2": id_or_label},
            )
            row = await cursor.fetchone()
            if not row:
                return None
            schedule = await self._row_to_schedule(row)
            await cursor.execute("DELETE FROM TINY_SCHEDULES WHERE id = :id", {"id": schedule["id"]})
            await conn.commit()
            return schedule
