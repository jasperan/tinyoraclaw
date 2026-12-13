/**
 * API Server — HTTP endpoints for Mission Control and external integrations.
 *
 * Runs on a configurable port (env TINYAGI_API_PORT, default 3777) and
 * provides REST + SSE access to agents, teams, settings, queue status,
 * events, logs, and chat histories.
 */

import http from 'http';
import { timingSafeEqual } from 'crypto';
import { Hono } from 'hono';
import { cors } from 'hono/cors';
import { serve } from '@hono/node-server';
import { RESPONSE_ALREADY_SENT } from '@hono/node-server/utils/response';
import { log, SidecarError } from '@tinyagi/core';
import { addSSEClient, removeSSEClient } from './sse';

import messagesRoutes from './routes/messages';
import agentsRoutes from './routes/agents';
import teamsRoutes from './routes/teams';
import settingsRoutes from './routes/settings';
import { createQueueRoutes } from './routes/queue';
import tasksRoutes from './routes/tasks';
import projectsRoutes from './routes/projects';
import logsRoutes from './routes/logs';
import chatsRoutes from './routes/chats';
import chatroomRoutes from './routes/chatroom';
import agentMessagesRoutes from './routes/agent-messages';
import { createServicesRoutes, type ServiceHandlers } from './routes/services';
import pairingRoutes from './routes/pairing';
export type { ServiceHandlers } from './routes/services';
import schedulesRoutes from './routes/schedules';
import { initTasksDb } from './tasks-db';

const API_PORT = parseInt(process.env.TINYAGI_API_PORT || '3777', 10);
// TINYCLAW_* names are accepted for configs written before the upstream rename.
const API_TOKEN = process.env.TINYAGI_API_TOKEN || process.env.TINYCLAW_API_TOKEN || '';
const API_HOST = process.env.TINYAGI_API_HOST || process.env.TINYCLAW_API_HOST || '127.0.0.1';
const CORS_ORIGINS = (process.env.TINYAGI_CORS_ORIGINS || process.env.TINYCLAW_CORS_ORIGINS
    || 'http://localhost:3000,http://127.0.0.1:3000')
    .split(',')
    .map(origin => origin.trim())
    .filter(Boolean);

/** Constant-time string comparison (avoids leaking the token through response timing). */
function safeEqual(a: string, b: string): boolean {
    const ab = Buffer.from(a);
    const bb = Buffer.from(b);
    return ab.length === bb.length && timingSafeEqual(ab, bb);
}

const startedAt = Date.now();

/**
 * Create and start the API server.
 *
 * @param services - Optional service handler callbacks for channel/heartbeat management.
 * @returns The http.Server instance (for graceful shutdown).
 */
export function startApiServer(services?: ServiceHandlers): http.Server {
    // Tasks/projects/comments live in Oracle; import legacy JSON files once in the background.
    void initTasksDb();
    const app = new Hono();

    // CORS middleware — explicit localhost allowlist. The API is unauthenticated unless
    // TINYAGI_API_TOKEN is set, so a wildcard origin would let any website the user visits
    // read chat and log data.
    app.use('/*', cors({ origin: CORS_ORIGINS }));

    // CORS only gates response readability: a text/plain cross-origin POST is a CORS-simple
    // request that browsers send without preflight, and c.req.json() parses it regardless of
    // Content-Type. Browsers always attach Origin to cross-origin writes, so reject
    // state-changing requests from origins outside the allowlist. Non-browser clients send no
    // Origin and are unaffected.
    app.use('/*', async (c, next) => {
        const method = c.req.method;
        if (method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS') {
            const origin = c.req.header('Origin');
            if (origin && !CORS_ORIGINS.includes(origin)) {
                log('WARN', `[API] Blocked ${method} ${c.req.path} from origin ${origin}`);
                return c.json({ error: 'Forbidden origin' }, 403);
            }
        }
        return next();
    });

    // Optional bearer-token authentication (TINYAGI_API_TOKEN)
    if (API_TOKEN) {
        app.use('/api/*', async (c, next) => {
            if (c.req.path === '/api/status') return next(); // liveness probe for the CLI
            const authHeader = c.req.header('Authorization') || '';
            // Browsers' EventSource cannot set headers, so the SSE stream also accepts ?token=
            const queryToken = c.req.path === '/api/events/stream' ? c.req.query('token') || '' : '';
            if (!safeEqual(authHeader, `Bearer ${API_TOKEN}`) && !(queryToken && safeEqual(queryToken, API_TOKEN))) {
                return c.json({ error: 'Unauthorized' }, 401);
            }
            return next();
        });
        log('INFO', 'API authentication enabled (TINYAGI_API_TOKEN set)');
    } else {
        log('WARN', 'API authentication disabled; set TINYAGI_API_TOKEN to require a bearer token');
    }

    // Mount route modules
    app.route('/', messagesRoutes);
    app.route('/', agentsRoutes);
    app.route('/', teamsRoutes);
    app.route('/', settingsRoutes);
    app.route('/', createQueueRoutes());
    app.route('/', tasksRoutes);
    app.route('/', projectsRoutes);
    app.route('/', logsRoutes);
    app.route('/', chatsRoutes);
    app.route('/', chatroomRoutes);
    app.route('/', agentMessagesRoutes);
    app.route('/', createServicesRoutes(services));
    app.route('/', pairingRoutes);
    app.route('/', schedulesRoutes);

    // GET /api/status — overall system status
    app.get('/api/status', (c) => {
        const channelStatus = services?.getChannelStatus?.() ?? {};
        const heartbeatStatus = services?.getHeartbeatStatus?.() ?? { running: false, interval: 0, lastSent: {} };
        return c.json({
            ok: true,
            uptime: Math.floor((Date.now() - startedAt) / 1000),
            server: { running: true, port: API_PORT },
            channels: channelStatus,
            heartbeat: heartbeatStatus,
        });
    });

    // SSE endpoint — needs raw Node.js response for streaming
    app.get('/api/events/stream', (c) => {
        const nodeRes = (c.env as { outgoing: http.ServerResponse }).outgoing;
        nodeRes.writeHead(200, {
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'Access-Control-Allow-Origin': process.env.TINYAGI_SSE_ORIGIN || process.env.TINYCLAW_SSE_ORIGIN || CORS_ORIGINS[0] || 'http://localhost:3000',
        });
        nodeRes.write(`event: connected\ndata: ${JSON.stringify({ timestamp: Date.now() })}\n\n`);
        addSSEClient(nodeRes);
        nodeRes.on('close', () => removeSSEClient(nodeRes));
        return RESPONSE_ALREADY_SENT;
    });

    // 404 fallback
    app.notFound((c) => {
        return c.json({ error: 'Not found' }, 404);
    });

    // Error handler
    app.onError((err, c) => {
        log('ERROR', `[API] ${err.message}`);
        // Surface Oracle sidecar validation errors (bad status, unknown project, ...) as 4xx
        if (err instanceof SidecarError && err.status >= 400 && err.status < 500) {
            return c.json({ error: err.body || err.message }, err.status === 422 ? 400 : err.status as 400);
        }
        return c.json({ error: 'Internal server error' }, 500);
    });

    const server = serve({
        fetch: app.fetch,
        port: API_PORT,
        // Loopback by default: the API is only authenticated when TINYAGI_API_TOKEN is set.
        // Containers set TINYAGI_API_HOST=0.0.0.0 and publish the port on 127.0.0.1.
        hostname: API_HOST,
    }, () => {
        log('INFO', `API server listening on http://localhost:${API_PORT}`);
    });

    return server as unknown as http.Server;
}
