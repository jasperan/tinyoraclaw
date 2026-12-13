import logging

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "0.2.0"

# Each entry is (object_name, ddl). Names are declared here rather than
# reverse-parsed out of the DDL text at runtime.
TABLE_DDL = [
    ("TINY_META", """
    CREATE TABLE TINY_META (
        meta_key   VARCHAR2(100)  PRIMARY KEY,
        meta_value VARCHAR2(4000) NOT NULL,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """),
    ("TINY_MESSAGES", """
    CREATE TABLE TINY_MESSAGES (
        id            NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        message_id    VARCHAR2(512)  NOT NULL UNIQUE,
        channel       VARCHAR2(128)  NOT NULL,
        sender        VARCHAR2(512)  NOT NULL,
        sender_id     VARCHAR2(512),
        message       CLOB           NOT NULL,
        agent         VARCHAR2(128),
        files         CLOB,
        conversation_id VARCHAR2(512),
        from_agent    VARCHAR2(128),
        status        VARCHAR2(20)   DEFAULT 'pending' NOT NULL,
        retry_count   NUMBER(5)      DEFAULT 0 NOT NULL,
        last_error    CLOB,
        created_at    NUMBER(20)     NOT NULL,
        updated_at    NUMBER(20)     NOT NULL,
        claimed_by    VARCHAR2(128)
    )
    """),
    ("TINY_RESPONSES", """
    CREATE TABLE TINY_RESPONSES (
        id              NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        message_id      VARCHAR2(512)  NOT NULL,
        channel         VARCHAR2(128)  NOT NULL,
        sender          VARCHAR2(512)  NOT NULL,
        sender_id       VARCHAR2(512),
        message         CLOB,
        original_message CLOB,
        agent           VARCHAR2(128),
        files           CLOB,
        metadata        CLOB,
        status          VARCHAR2(20)   DEFAULT 'pending' NOT NULL,
        created_at      NUMBER(20)     NOT NULL,
        acked_at        NUMBER(20)
    )
    """),
    ("TINY_MEMORIES", """
    CREATE TABLE TINY_MEMORIES (
        memory_id   VARCHAR2(200)  PRIMARY KEY,
        agent_id    VARCHAR2(128)  DEFAULT 'default',
        text        CLOB           NOT NULL,
        importance  NUMBER(3,2)    DEFAULT 0.7,
        category    VARCHAR2(100)  DEFAULT 'other',
        embedding   VECTOR,
        created_at  TIMESTAMP      DEFAULT CURRENT_TIMESTAMP,
        accessed_at TIMESTAMP      DEFAULT CURRENT_TIMESTAMP,
        access_count NUMBER(10)    DEFAULT 0
    )
    """),
    ("TINY_SESSIONS", """
    CREATE TABLE TINY_SESSIONS (
        session_key  VARCHAR2(200)  PRIMARY KEY,
        session_id   VARCHAR2(200)  NOT NULL,
        team_id      VARCHAR2(200)  NOT NULL,
        agent_id     VARCHAR2(128)  DEFAULT 'default',
        updated_at   NUMBER(20)     NOT NULL,
        session_data CLOB,
        channel      VARCHAR2(100),
        label        VARCHAR2(500)
    )
    """),
    ("TINY_TRANSCRIPTS", """
    CREATE TABLE TINY_TRANSCRIPTS (
        id           VARCHAR2(200)  PRIMARY KEY,
        session_id   VARCHAR2(200)  NOT NULL,
        agent_id     VARCHAR2(128)  DEFAULT 'default',
        team_id      VARCHAR2(200),
        channel      VARCHAR2(100),
        role         VARCHAR2(50),
        sequence_num NUMBER(10)     NOT NULL,
        event_type   VARCHAR2(100)  NOT NULL,
        event_data   CLOB,
        created_at   TIMESTAMP      DEFAULT CURRENT_TIMESTAMP
    )
    """),
    # ── Team chat rooms + per-agent chat history (upstream chat_messages / agent_messages) ──
    ("TINY_CHAT_MESSAGES", """
    CREATE TABLE TINY_CHAT_MESSAGES (
        id          NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        team_id     VARCHAR2(200)  NOT NULL,
        from_agent  VARCHAR2(128)  NOT NULL,
        message     CLOB           NOT NULL,
        created_at  NUMBER(20)     NOT NULL
    )
    """),
    ("TINY_AGENT_MESSAGES", """
    CREATE TABLE TINY_AGENT_MESSAGES (
        id          NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        agent_id    VARCHAR2(128)  NOT NULL,
        role        VARCHAR2(20)   NOT NULL,
        channel     VARCHAR2(128)  NOT NULL,
        sender      VARCHAR2(512)  NOT NULL,
        message_id  VARCHAR2(512)  NOT NULL,
        content     CLOB,
        created_at  NUMBER(20)     NOT NULL
    )
    """),
    # ── Kanban: projects, tasks, comments (upstream tasks.db) ──
    # Oracle stores '' as NULL, so free-text columns are nullable and the service maps NULL -> ''.
    ("TINY_PROJECTS", """
    CREATE TABLE TINY_PROJECTS (
        id          VARCHAR2(64)   PRIMARY KEY,
        name        VARCHAR2(500)  NOT NULL,
        description CLOB,
        prefix      VARCHAR2(32),
        color       VARCHAR2(16)   DEFAULT '#6366f1',
        status      VARCHAR2(20)   DEFAULT 'active' NOT NULL,
        created_at  NUMBER(20)     NOT NULL,
        updated_at  NUMBER(20)     NOT NULL
    )
    """),
    ("TINY_TASKS", """
    CREATE TABLE TINY_TASKS (
        id            VARCHAR2(64)   PRIMARY KEY,
        task_number   NUMBER(10)     DEFAULT 0 NOT NULL,
        title         VARCHAR2(1000) NOT NULL,
        description   CLOB,
        status        VARCHAR2(20)   DEFAULT 'backlog' NOT NULL,
        assignee      VARCHAR2(128),
        assignee_type VARCHAR2(16),
        project_id    VARCHAR2(64)   REFERENCES TINY_PROJECTS(id) ON DELETE SET NULL,
        sort_order    NUMBER(10)     DEFAULT 0 NOT NULL,
        created_at    NUMBER(20)     NOT NULL,
        updated_at    NUMBER(20)     NOT NULL
    )
    """),
    ("TINY_TASK_COMMENTS", """
    CREATE TABLE TINY_TASK_COMMENTS (
        id          VARCHAR2(64)   PRIMARY KEY,
        task_id     VARCHAR2(64)   NOT NULL REFERENCES TINY_TASKS(id) ON DELETE CASCADE,
        author      VARCHAR2(128)  NOT NULL,
        author_type VARCHAR2(16)   DEFAULT 'user' NOT NULL,
        content     CLOB           NOT NULL,
        created_at  NUMBER(20)     NOT NULL
    )
    """),
    # ── Cron / one-shot schedules (upstream schedules.json) ──
    ("TINY_SCHEDULES", """
    CREATE TABLE TINY_SCHEDULES (
        id          VARCHAR2(64)   PRIMARY KEY,
        label       VARCHAR2(200)  NOT NULL UNIQUE,
        cron        VARCHAR2(200),
        run_at      VARCHAR2(64),
        agent_id    VARCHAR2(128)  NOT NULL,
        message     CLOB           NOT NULL,
        channel     VARCHAR2(128)  DEFAULT 'schedule' NOT NULL,
        sender      VARCHAR2(512)  DEFAULT 'Scheduler' NOT NULL,
        enabled     NUMBER(1)      DEFAULT 1 NOT NULL,
        created_at  NUMBER(20)     NOT NULL
    )
    """),
]

# Column migrations for databases created by an older schema version.
# Each entry is (table, column, ddl, ignorable ORA codes meaning "already applied").
COLUMN_MIGRATIONS = [
    ("TINY_RESPONSES", "metadata", "ALTER TABLE TINY_RESPONSES ADD (metadata CLOB)", ("ORA-01430",)),
    # Oracle stores '' as NULL: proactive responses have an empty original message and
    # an agent may legitimately reply with an empty string.
    ("TINY_RESPONSES", "message", "ALTER TABLE TINY_RESPONSES MODIFY (message NULL)", ("ORA-01451",)),
    ("TINY_RESPONSES", "original_message", "ALTER TABLE TINY_RESPONSES MODIFY (original_message NULL)", ("ORA-01451",)),
]

INDEX_DDL = [
    ("IDX_TINY_MSG_STATUS_AGENT", "CREATE INDEX IDX_TINY_MSG_STATUS_AGENT ON TINY_MESSAGES(status, agent, created_at)"),
    ("IDX_TINY_RESP_CHANNEL", "CREATE INDEX IDX_TINY_RESP_CHANNEL ON TINY_RESPONSES(channel, status)"),
    ("IDX_TINY_MEM_AGENT", "CREATE INDEX IDX_TINY_MEM_AGENT ON TINY_MEMORIES(agent_id)"),
    ("IDX_TINY_SESS_TEAM", "CREATE INDEX IDX_TINY_SESS_TEAM ON TINY_SESSIONS(team_id)"),
    ("IDX_TINY_TRANS_SESSION", "CREATE INDEX IDX_TINY_TRANS_SESSION ON TINY_TRANSCRIPTS(session_id, sequence_num)"),
    ("IDX_TINY_CHAT_TEAM", "CREATE INDEX IDX_TINY_CHAT_TEAM ON TINY_CHAT_MESSAGES(team_id, id)"),
    ("IDX_TINY_AGENT_MSG", "CREATE INDEX IDX_TINY_AGENT_MSG ON TINY_AGENT_MESSAGES(agent_id, created_at)"),
    ("IDX_TINY_TASKS_PROJECT", "CREATE INDEX IDX_TINY_TASKS_PROJECT ON TINY_TASKS(project_id, status)"),
    ("IDX_TINY_TASKS_STATUS", "CREATE INDEX IDX_TINY_TASKS_STATUS ON TINY_TASKS(status, sort_order)"),
    ("IDX_TINY_TASKS_ASSIGNEE", "CREATE INDEX IDX_TINY_TASKS_ASSIGNEE ON TINY_TASKS(assignee)"),
    ("IDX_TINY_COMMENTS_TASK", "CREATE INDEX IDX_TINY_COMMENTS_TASK ON TINY_TASK_COMMENTS(task_id, created_at)"),
]

VECTOR_INDEX_DDL = [
    ("IDX_TINY_MEM_VEC", """
    CREATE VECTOR INDEX IDX_TINY_MEM_VEC ON TINY_MEMORIES(embedding)
    ORGANIZATION NEIGHBOR PARTITIONS
    DISTANCE COSINE
    WITH TARGET ACCURACY 95
    """),
]

ALL_TABLES = [name for name, _ in TABLE_DDL]


async def _create_idempotently(conn, name, ddl, kind, label, created, errors):
    """Execute a CREATE statement, ignoring "already exists" errors.

    ``kind`` is the error key ("table" or "index"); ``label`` is the human
    word used in log messages. For vector indexes the failure is logged at
    WARNING level (manual setup may be required) rather than ERROR.
    """
    already_exists = ("ORA-00955", "ORA-01408") if kind == "index" else ("ORA-00955",)
    try:
        cursor = conn.cursor()
        await cursor.execute(ddl)
        created.append(name)
        logger.info("Created %s %s", label, name)
    except Exception as e:
        if any(code in str(e) for code in already_exists):
            logger.debug("%s %s already exists", label.capitalize(), name)
        elif label == "vector index":
            logger.warning("Vector index %s error (may need manual setup): %s", name, e)
            errors.append({kind: name, "error": str(e)})
        else:
            logger.error("Error creating %s %s: %s", label, name, e)
            errors.append({kind: name, "error": str(e)})


async def init_schema(pool) -> dict:
    """Create all tables and indexes idempotently. Returns status dict."""
    tables_created = []
    indexes_created = []
    errors = []

    async with pool.acquire() as conn:
        for name, ddl in TABLE_DDL:
            await _create_idempotently(conn, name, ddl, "table", "table", tables_created, errors)
        for table, column, ddl, already_applied in COLUMN_MIGRATIONS:
            try:
                await conn.cursor().execute(ddl)
                logger.info("Migrated column %s.%s", table, column)
            except Exception as e:
                if not any(code in str(e) for code in already_applied):
                    logger.error("Error adding column %s.%s: %s", table, column, e)
                    errors.append({"column": f"{table}.{column}", "error": str(e)})
        for name, ddl in INDEX_DDL:
            await _create_idempotently(conn, name, ddl, "index", "index", indexes_created, errors)
        for name, ddl in VECTOR_INDEX_DDL:
            await _create_idempotently(conn, name, ddl, "index", "vector index", indexes_created, errors)

        # Set schema version
        await set_schema_version(pool, SCHEMA_VERSION)

        await conn.commit()

    return {
        "tables_created": tables_created,
        "indexes_created": indexes_created,
        "errors": errors,
    }


async def check_tables_exist(pool) -> dict[str, bool]:
    """Check which tables exist."""
    result = {}
    async with pool.acquire() as conn:
        cursor = conn.cursor()
        await cursor.execute(
            "SELECT table_name FROM user_tables WHERE table_name LIKE 'TINY_%'"
        )
        rows = await cursor.fetchall()
        existing = {row[0] for row in rows}
        for table in ALL_TABLES:
            result[table] = table in existing
    return result


async def get_schema_version(pool) -> str:
    """Get current schema version from TINY_META."""
    try:
        async with pool.acquire() as conn:
            cursor = conn.cursor()
            await cursor.execute(
                "SELECT meta_value FROM TINY_META WHERE meta_key = 'schema_version'"
            )
            row = await cursor.fetchone()
            return row[0] if row else "unknown"
    except Exception:
        return "unknown"


async def set_schema_version(pool, version: str):
    """Set schema version in TINY_META."""
    async with pool.acquire() as conn:
        cursor = conn.cursor()
        await cursor.execute(
            """
            MERGE INTO TINY_META m
            USING (SELECT 'schema_version' AS meta_key FROM DUAL) s
            ON (m.meta_key = s.meta_key)
            WHEN MATCHED THEN
                UPDATE SET meta_value = :val, updated_at = CURRENT_TIMESTAMP
            WHEN NOT MATCHED THEN
                INSERT (meta_key, meta_value) VALUES ('schema_version', :val)
            """,
            {"val": version},
        )
        await conn.commit()
