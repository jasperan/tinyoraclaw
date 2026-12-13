"""Team chat rooms and per-agent chat history.

Oracle-backed replacements for upstream TinyAGI's SQLite ``chat_messages`` and
``agent_messages`` tables. Row dicts keep upstream's snake_case column names so the
Node side can hand them straight to TinyOffice.
"""

import logging
import time

import oracledb

from ..db.lobs import read_lob

logger = logging.getLogger(__name__)


def _now_ms() -> int:
    return int(time.time() * 1000)


class ChatService:
    def __init__(self, pool):
        self.pool = pool

    # ── Team chat room ────────────────────────────────────────────────────

    async def insert_chat_message(self, team_id: str, from_agent: str, message: str) -> int:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            id_var = cursor.var(oracledb.NUMBER)
            await cursor.execute(
                """
                INSERT INTO TINY_CHAT_MESSAGES (team_id, from_agent, message, created_at)
                VALUES (:team_id, :from_agent, :message, :created_at)
                RETURNING id INTO :out_id
                """,
                {
                    "team_id": team_id,
                    "from_agent": from_agent,
                    "message": message,
                    "created_at": _now_ms(),
                    "out_id": id_var,
                },
            )
            await conn.commit()
            return int(id_var.getvalue()[0])

    async def get_chat_messages(self, team_id: str, limit: int = 100) -> list[dict]:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                """
                SELECT id, team_id, from_agent, message, created_at
                FROM TINY_CHAT_MESSAGES
                WHERE team_id = :team_id
                ORDER BY created_at DESC, id DESC
                FETCH FIRST :limit ROWS ONLY
                """,
                {"team_id": team_id, "limit": limit},
            )
            rows = await cursor.fetchall()
            return [
                {
                    "id": r[0],
                    "team_id": r[1],
                    "from_agent": r[2],
                    "message": await read_lob(r[3]),
                    "created_at": r[4],
                }
                for r in rows
            ]

    # ── Per-agent chat history ────────────────────────────────────────────

    async def insert_agent_message(
        self, agent_id: str, role: str, channel: str, sender: str, message_id: str, content: str,
    ) -> int:
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            id_var = cursor.var(oracledb.NUMBER)
            await cursor.execute(
                """
                INSERT INTO TINY_AGENT_MESSAGES
                    (agent_id, role, channel, sender, message_id, content, created_at)
                VALUES (:agent_id, :role, :channel, :sender, :message_id, :content, :created_at)
                RETURNING id INTO :out_id
                """,
                {
                    "agent_id": agent_id,
                    "role": role,
                    "channel": channel,
                    "sender": sender,
                    "message_id": message_id,
                    "content": content,
                    "created_at": _now_ms(),
                    "out_id": id_var,
                },
            )
            await conn.commit()
            return int(id_var.getvalue()[0])

    async def get_agent_messages(self, agent_id: str | None, limit: int = 100) -> list[dict]:
        where = "WHERE agent_id = :agent_id" if agent_id else ""
        params: dict = {"limit": limit}
        if agent_id:
            params["agent_id"] = agent_id
        async with self.pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                f"""
                SELECT id, agent_id, role, channel, sender, message_id, content, created_at
                FROM TINY_AGENT_MESSAGES
                {where}
                ORDER BY created_at DESC, id DESC
                FETCH FIRST :limit ROWS ONLY
                """,
                params,
            )
            rows = await cursor.fetchall()
            return [
                {
                    "id": r[0],
                    "agent_id": r[1],
                    "role": r[2],
                    "channel": r[3],
                    "sender": r[4],
                    "message_id": r[5],
                    "content": (await read_lob(r[6])) or "",
                    "created_at": r[7],
                }
                for r in rows
            ]
