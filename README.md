<div align="center">
  <img src="./docs/images/tinyoraclaw.png" alt="TinyOraClaw" width="600" />

  <h1>TinyOraClaw</h1>

  <h3>Multi-Agent AI Assistant + Oracle AI Database for Persistent Memory</h3>

  <p>
    <img src="https://img.shields.io/badge/TypeScript-5.9-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript">
    <img src="https://img.shields.io/badge/Node.js-22+-339933?style=for-the-badge&logo=nodedotjs&logoColor=white" alt="Node.js">
    <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
    <a href="https://www.oracle.com/database/free/">
      <img src="https://img.shields.io/badge/Oracle_Database-Free-F80000?style=for-the-badge&logo=oracle&logoColor=white" alt="Oracle Database Free">
    </a>
    <a href="https://docs.oracle.com/en-us/iaas/Content/generative-ai/home.htm">
      <img src="https://img.shields.io/badge/OCI-GenAI-F80000.svg?style=for-the-badge&logo=oracle&logoColor=white" alt="OCI GenAI">
    </a>
    <a href="https://opensource.org/licenses/MIT">
      <img src="https://img.shields.io/badge/License-MIT-green?style=for-the-badge" alt="MIT License">
    </a>
  </p>

  <p>
    <a href="https://cloud.oracle.com/resourcemanager/stacks/create?zipUrl=https://github.com/jasperan/tinyoraclaw/raw/main/deploy/oci/orm/tinyoraclaw-orm.zip">
      <img src="https://oci-resourcemanager-plugin.plugins.oci.oraclecloud.com/latest/deploy-to-oracle-cloud.svg" alt="Deploy to Oracle Cloud"/>
    </a>
  </p>
</div>

---

## What is TinyOraClaw?

**TinyOraClaw** is a fork of [TinyAGI](https://github.com/TinyAGI/tinyagi) (formerly TinyClaw) that replaces all SQLite and JSON-file storage with **Oracle AI Database** as the exclusive persistence layer. Every queued message, response, team chat room post, agent DM, kanban task, schedule, and memory is stored in Oracle, with in-database ONNX vector embeddings for semantic recall.

TinyAGI is a multi-agent, multi-team, multi-channel 24/7 AI assistant framework. TinyOraClaw preserves all of its capabilities while adding enterprise-grade persistence and vector search.

## Architecture at a Glance

> **Full interactive presentation**: Open [`tinyoraclaw-presentation.html`](tinyoraclaw-presentation.html) in your browser for all 24 slides with animations and keyboard navigation.

<table>
<tr>
<td align="center"><strong>Title</strong><br><img src="docs/slides/01-title.jpg" alt="TinyOraClaw Title" width="400"/></td>
<td align="center"><strong>Architecture</strong><br><img src="docs/slides/04-architecture.jpg" alt="Architecture" width="400"/></td>
</tr>
<tr>
<td align="center"><strong>Team Orchestration</strong><br><img src="docs/slides/11-teams.jpg" alt="Teams" width="400"/></td>
<td align="center"><strong>Oracle Tables</strong><br><img src="docs/slides/15-tables.jpg" alt="Oracle Tables" width="400"/></td>
</tr>
<tr>
<td align="center"><strong>Web Dashboard</strong><br><img src="docs/slides/18-dashboard.jpg" alt="Dashboard" width="400"/></td>
<td align="center"><strong>Tech Stack</strong><br><img src="docs/slides/23-stack.jpg" alt="Tech Stack" width="400"/></td>
</tr>
</table>

### Why Oracle AI Database?

| Feature | SQLite (upstream) | Oracle AI Database (TinyOraClaw) |
|---------|-------------------|----------------------------------|
| **Embeddings** | None | In-database ONNX (`VECTOR_EMBEDDING()`) |
| **Semantic Search** | None | `VECTOR_DISTANCE()` with COSINE similarity |
| **Crash Recovery** | WAL journal | Full ACID transactions |
| **Concurrent Access** | File-level locking | Connection pooling + row-level locking |
| **Scalability** | Single-file | Enterprise (FreePDB local or ADB cloud) |
| **Audit Trail** | None | Full transcript logging |

### Key Features

Everything from TinyAGI:
- **Multi-agent**: Run multiple isolated AI agents with specialized roles
- **Multi-team collaboration**: Agents hand off work via chain execution and fan-out
- **Multi-channel**: Discord, WhatsApp, and Telegram
- **Web portal (TinyOffice)**: Browser-based dashboard for chat, agents, teams, tasks, logs
- **Team chat rooms + agent DMs**: Persistent `#team` rooms and per-agent message history
- **Kanban tasks + schedules**: Projects, tasks, comments, and cron schedules from the CLI or TinyOffice

Plus Oracle AI Database:
- **Oracle AI Database** as exclusive storage backend (not SQLite, not files)
- **In-database ONNX embeddings** (ALL_MINILM_L12_V2): zero external API calls
- **Semantic memory recall**: agents remember by meaning, not just keywords
- **Python FastAPI sidecar** for all Oracle operations
- **Docker Compose** with FreePDB (local) + ADB (cloud) modes
- **Full audit transcripts** with agent attribution

## Architecture

```
┌─────────────────────────────────────────────────┐
│  TinyAGI monorepo (TypeScript/Node.js)          │
│  ├── Channels: Discord, Telegram, WhatsApp      │
│  ├── Hono API Server (:3777) ◄──────────┐      │
│  ├── Queue Processor                     │      │
│  └── Agent Coordination                  │ SSE  │
│           │ HTTP/REST                    │      │
│           ▼                              │      │
│  TinyOraClaw Service (Python FastAPI :8100)      │
│  ├── Message Queue + Response API               │
│  ├── Chat Rooms / Agent Messages API            │
│  ├── Kanban (Projects/Tasks) + Schedules API    │
│  ├── Memory Service (VECTOR_EMBEDDING)          │
│  ├── Session Service                            │
│  ├── Transcript Service                         │
│  └── Connection Pool Manager                    │
│           │ oracledb (async)                     │
│           ▼                                      │
│  Oracle AI Database 26ai Free (:1521)           │
│  ├── TINY_MESSAGES   (queue lifecycle)           │
│  ├── TINY_RESPONSES  (delivery tracking)         │
│  ├── TINY_MEMORIES   (VECTOR(384) + COSINE)     │
│  ├── TINY_SESSIONS   (JSON CLOB history)         │
│  ├── TINY_TRANSCRIPTS (audit log)                │
│  ├── TINY_CHAT_MESSAGES / TINY_AGENT_MESSAGES    │
│  ├── TINY_PROJECTS / TINY_TASKS / *_COMMENTS     │
│  ├── TINY_SCHEDULES  (cron jobs)                 │
│  └── TINY_META       (schema versioning)         │
├─────────────────────────────────────────────────┤
│  TinyOffice (Next.js :3000) ─────────────┘      │
│  ├── Real-time agent/team dashboard             │
│  ├── Web chat console                           │
│  ├── Kanban task board                          │
│  └── Logs & settings viewer                     │
└─────────────────────────────────────────────────┘
```

The **tinyoraclaw-service** sidecar handles all Oracle operations:
- Connection pooling and lifecycle management
- Schema initialization (auto-init on startup)
- Embedding generation via `VECTOR_EMBEDDING()`
- Memory store with vector similarity search
- Session persistence (JSON CLOB)
- Full audit transcripts

The TypeScript packages (`packages/core`, `packages/server`, `packages/main`, ...) talk to the sidecar via HTTP/REST (`packages/core/src/sidecar.ts`), replacing upstream's `better-sqlite3` queue, `tasks.db`, and `schedules.json`. Legacy `projects.json`, `tasks.json`, and `schedules.json` files are imported into Oracle on first start and renamed `*.migrated`.

## Quick Start

<!-- one-command-install -->
> **One-command install**: clone, configure, and run in a single step.
>
> ```bash
> curl -fsSL https://raw.githubusercontent.com/jasperan/tinyoraclaw/main/install.sh | bash
> ```
>
> <details><summary>Advanced options</summary>
>
> Override install location:
> ```bash
> PROJECT_DIR=/opt/myapp curl -fsSL https://raw.githubusercontent.com/jasperan/tinyoraclaw/main/install.sh | bash
> ```
>
> Or install manually:
> ```bash
> git clone https://github.com/jasperan/tinyoraclaw.git
> cd tinyoraclaw
> # See below for setup instructions
> ```
> </details>


### 1. Clone

```bash
git clone https://github.com/jasperan/tinyoraclaw.git
cd tinyoraclaw
```

### 2. Start Oracle + Sidecar

```bash
cp .env.example .env
docker compose up oracle-db tinyoraclaw-service -d

# Wait for Oracle to become healthy (~2 minutes on first run)
docker compose logs -f oracle-db
```

### 3. Install & Build

```bash
npm install
npm run build
```

### 4. Configure & Run

```bash
# Configure defaults and start the daemon (queue, API, channels, heartbeat, TinyOffice)
node packages/cli/bin/tinyagi.mjs run

# Day-to-day (after `npm link` or a global install, `tinyagi` is on your PATH)
tinyagi status
tinyagi agent list
tinyagi schedule list
tinyagi stop
```

**TinyOffice** launches automatically at [http://localhost:3000](http://localhost:3000). Open it in your browser to watch agents communicate in real time, manage teams, chat via the web console, and monitor the message queue.

To run just the queue processor + API server in the foreground:
```bash
npm start
```

Set `TINYORACLAW_NO_OFFICE=1` to skip the local TinyOffice auto-launch.

## Docker Compose

```bash
# Oracle + Sidecar (default)
docker compose up -d

# Oracle + Sidecar + the TinyAGI daemon/API in a container (API on 127.0.0.1:3777)
docker compose --profile app up -d oracle-db tinyoraclaw-service tinyagi

# Oracle only (for local dev against sidecar)
docker compose up oracle-db -d

# ADB cloud mode (no local Oracle needed)
docker compose --profile adb up tinyoraclaw-service-adb -d
```

## Oracle Schema

| Table | Purpose | Key Feature |
|-------|---------|-------------|
| `TINY_META` | Schema versioning | Single row per key |
| `TINY_MESSAGES` | Message queue | Full lifecycle: pending → processing → completed/dead |
| `TINY_RESPONSES` | Response tracking | Delivery status with ack timestamps |
| `TINY_MEMORIES` | Long-term memory | `VECTOR(384)` + COSINE index for semantic recall |
| `TINY_SESSIONS` | Chat history | JSON CLOB per team (replaces filesystem .md) |
| `TINY_TRANSCRIPTS` | Audit log | Full conversation record with agent attribution |
| `TINY_CHAT_MESSAGES` | Team chat rooms | Persistent `[#team: ...]` history |
| `TINY_AGENT_MESSAGES` | Agent DM history | Per-agent user/agent/teammate messages |
| `TINY_PROJECTS` / `TINY_TASKS` / `TINY_TASK_COMMENTS` | Kanban board | Per-project task numbering, cascading comments |
| `TINY_SCHEDULES` | Cron schedules | Unique labels; the daemon re-syncs every 30s |

Queue, memory, session, and message tables support **multi-agent isolation** via an `agent_id` column. On the `latest-lite` Free image (no `USERS` tablespace), `scripts/oracle-init/01-create-app-user.sh` creates the app user with an ASSM tablespace so `VECTOR` columns work.

## Configuration

### FreePDB (Local Docker)

```bash
ORACLE_MODE=freepdb
ORACLE_HOST=localhost
ORACLE_PORT=1521
ORACLE_SERVICE=FREEPDB1
ORACLE_USER=tinyoraclaw
ORACLE_PASSWORD=TinyOraClaw2026  # pragma: allowlist secret
```

### ADB (Oracle Cloud)

```bash
ORACLE_MODE=adb
ORACLE_USER=ADMIN
ORACLE_PASSWORD=Welcome12345*  # pragma: allowlist secret
ORACLE_DSN=(description= (retry_count=20)(retry_delay=3)...)
```

### API Security

The Hono API binds to `127.0.0.1` by default (`TINYAGI_API_HOST`), only accepts browser requests from `TINYAGI_CORS_ORIGINS` (default `http://localhost:3000`), and rejects cross-origin writes. Set `TINYAGI_API_TOKEN` to require a bearer token on every route except `/api/status`; channels, heartbeat, the CLI, and agent skills read it from the environment, and TinyOffice reads `NEXT_PUBLIC_API_TOKEN` at build time. `GET /api/settings` redacts secrets. The sidecar has its own token, `TINYORACLAW_SERVICE_TOKEN`.

See [.env.example](.env.example) for full configuration reference.

## Sidecar API

The Python FastAPI sidecar exposes these endpoints on port 8100:

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/health` | GET | Readiness + DB connectivity |
| `/api/init` | POST | Manual schema initialization |
| `/api/queue/enqueue` | POST | Add message to queue |
| `/api/queue/claim-all/{agent_id}` | POST | Claim all pending messages for an agent |
| `/api/queue/status` | GET | Queue counts by status |
| `/api/chat-messages/{team_id}` | GET/POST | Team chat room history |
| `/api/agent-messages/{agent_id}` | GET | Agent DM history |
| `/api/projects`, `/api/tasks` | CRUD | Kanban projects, tasks, comments |
| `/api/schedules` | CRUD | Cron schedules |
| `/api/memory/remember` | POST | Store memory with auto-embedding |
| `/api/memory/recall` | POST | Semantic vector search |
| `/api/sessions/save` | POST | Persist chat session |
| `/api/sessions/{team_id}` | GET | Load session history |
| `/api/transcripts/log` | POST | Write audit entry |

## Deploy to Oracle Cloud (One-Click)

Deploy a fully configured TinyOraClaw instance on OCI with Oracle AI Database, all automated.

[![Deploy to Oracle Cloud](https://oci-resourcemanager-plugin.plugins.oci.oraclecloud.com/latest/deploy-to-oracle-cloud.svg)](https://cloud.oracle.com/resourcemanager/stacks/create?zipUrl=https://github.com/jasperan/tinyoraclaw/raw/main/deploy/oci/orm/tinyoraclaw-orm.zip)

**What gets deployed:**
- OCI Compute instance (shape of your choice, ARM A1.Flex is Always Free)
- Oracle AI Database 26ai Free container (or managed Autonomous DB)
- TinyOraClaw Python sidecar (auto-init schema)
- Node.js 22 with TinyOraClaw built and ready
- Systemd service for the queue processor

**After deployment:**
```bash
ssh opc@<public-ip>
cd /opt/tinyoraclaw
node packages/cli/bin/tinyagi.mjs install   # configure agents
systemctl start tinyoraclaw-queue  # start processing
```

## TinyOffice Dashboard

TinyOffice is a Next.js web dashboard that launches automatically with `tinyagi start`. It connects to the Hono API server via SSE for real-time updates.

**URL:** [http://localhost:3000](http://localhost:3000) (starts automatically)

| Feature | Description |
|---------|-------------|
| **Live Dashboard** | Real-time agent activity via Server-Sent Events |
| **Web Chat Console** | Send messages to `@agent` or `@team` from the browser |
| **Agent & Team Management** | Create, edit, and delete agents and teams |
| **Kanban Task Board** | Drag-and-drop task management with agent assignment |
| **Logs Viewer** | Live event stream and historical log browsing |
| **Settings Editor** | Edit `settings.json` directly from the UI |
| **Office View** | Visual simulation of agent workspace |

To run TinyOffice standalone (without the full daemon):
```bash
npm run tinyoffice
# or
cd tinyoffice && npm run dev
```

## OCI Generative AI (Optional)

TinyOraClaw can optionally use **OCI Generative AI** as an LLM backend via the `oci-openai` Python library. This is **not required** (the default LLM provider via Anthropic/OpenAI API keys works out of the box).

### Why OCI GenAI?

- **Enterprise models**: Access xAI Grok, Meta Llama, Cohere, and other models through OCI
- **OCI-native auth**: Uses your existing `~/.oci/config` profile (no separate API keys)
- **Same region as your database**: Run inference and storage in the same OCI region

### Setup

1. **Install the OCI GenAI client:**
   ```bash
   cd oci-genai
   pip install -r requirements.txt
   ```

2. **Configure OCI credentials** (`~/.oci/config`):
   ```ini
   [DEFAULT]
   user=ocid1.user.oc1..aaaaaaaaexample
   fingerprint=aa:bb:cc:dd:ee:ff:00:11:22:33:44:55:66:77:88:99
   tenancy=ocid1.tenancy.oc1..aaaaaaaaexample
   region=us-chicago-1
   key_file=~/.oci/oci_api_key.pem
   ```

3. **Set environment variables** in your `.env`:
   ```bash
   OCI_PROFILE=DEFAULT
   OCI_REGION=us-chicago-1
   OCI_COMPARTMENT_ID=ocid1.compartment.oc1..your-compartment-ocid
   ```

4. **Start the OCI GenAI proxy:**
   ```bash
   cd oci-genai
   python proxy.py
   # Proxy runs at http://localhost:9999/v1
   ```

5. **Point TinyOraClaw at the proxy** by configuring the LLM provider to use `http://localhost:9999/v1` as the base URL with any API key value.

See [`oci-genai/README.md`](oci-genai/README.md) for full documentation.

## Sister Projects

| Project | Upstream | Language | Description |
|---------|----------|----------|-------------|
| [OracLaw](https://github.com/jasperan/oraclaw) | OpenClaw | TypeScript + Python | Code-aware AI with Oracle memory |
| [PicoOraClaw](https://github.com/jasperan/picooraclaw) | PicoClaw | Go | Lightweight agent with Oracle storage |
| [ZeroOraClaw](https://github.com/jasperan/zerooraclaw) | ZeroClaw | Rust | High-performance agent with Oracle backend |
| [**TinyOraClaw**](https://github.com/jasperan/tinyoraclaw) | TinyAGI (TinyClaw) | TypeScript + Python | Multi-agent teams with Oracle persistence |
| [IronOraClaw](https://github.com/jasperan/ironoraclaw) | IronClaw | Rust | Secure AI assistant with Oracle backend |

## License

MIT License, see [LICENSE](LICENSE) for details.

Based on [TinyAGI](https://github.com/TinyAGI/tinyagi) (formerly TinyClaw) by Jian Liao.

---

<div align="center">

[![GitHub](https://img.shields.io/badge/GitHub-jasperan-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/jasperan)&nbsp;
[![LinkedIn](https://img.shields.io/badge/LinkedIn-jasperan-0077B5?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/jasperan/)&nbsp;
[![Oracle](https://img.shields.io/badge/Oracle_Database-Free-F80000?style=for-the-badge&logo=oracle&logoColor=white)](https://www.oracle.com/database/free/)

</div>
