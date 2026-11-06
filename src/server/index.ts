/**
 * API Server — HTTP endpoints for Mission Control and external integrations.
 *
 * Runs on a configurable port (env TINYCLAW_API_PORT, default 3777) and
 * provides REST + SSE access to agents, teams, settings, queue status,
 * events, logs, and chat histories.
 */

import http from 'http';
import { Hono } from 'hono';
import { cors } from 'hono/cors';
import { serve } from '@hono/node-server';
import { RESPONSE_ALREADY_SENT } from '@hono/node-server/utils/response';
import { Conversation } from '../lib/types';
import { log } from '../lib/logging';
import { addSSEClient, removeSSEClient } from './sse';

import messagesRoutes from './routes/messages';
import agentsRoutes from './routes/agents';
import teamsRoutes from './routes/teams';
import settingsRoutes from './routes/settings';
import { createQueueRoutes } from './routes/queue';
import tasksRoutes from './routes/tasks';
import logsRoutes from './routes/logs';
import chatsRoutes from './routes/chats';

const API_PORT = parseInt(process.env.TINYCLAW_API_PORT || '3777', 10);
const API_TOKEN = process.env.TINYCLAW_API_TOKEN || '';

/**
 * Create and start the API server.
 *
 * @param conversations  Live reference to the queue-processor conversation map
 *                       so the /api/queue/status endpoint can report active count.
 * @returns The http.Server instance (for graceful shutdown).
 */
export function startApiServer(
    conversations: Map<string, Conversation>
): http.Server {
    const app = new Hono();

    // CORS middleware — explicit localhost allowlist. The API is unauthenticated unless
    // TINYCLAW_API_TOKEN is set, so a wildcard origin would let any website the user visits read
    // chat and log data.
    const allowedOrigins = (process.env.TINYCLAW_CORS_ORIGINS || 'http://localhost:3000,http://127.0.0.1:3000')
        .split(',')
        .map((origin) => origin.trim())
        .filter(Boolean);
    app.use('/*', cors({ origin: allowedOrigins }));

    // CORS only gates response readability: a text/plain cross-origin POST is a CORS-simple request
    // that browsers send without preflight, and c.req.json() parses it regardless of Content-Type.
    // Browsers always attach Origin to cross-origin writes, so reject state-changing requests from
    // origins outside the allowlist. Non-browser clients send no Origin and are unaffected.
    app.use('/*', async (c, next) => {
        const method = c.req.method;
        if (method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS') {
            const origin = c.req.header('Origin');
            if (origin && !allowedOrigins.includes(origin)) {
                log('WARN', `[API] Blocked ${method} ${c.req.path} from origin ${origin}`);
                return c.json({ error: 'Forbidden origin' }, 403);
            }
        }
        return next();
    });

    // Bearer token authentication (when TINYCLAW_API_TOKEN is set)
    if (API_TOKEN) {
        app.use('/api/*', async (c, next) => {
            // Allow health check without auth
            if (c.req.path === '/api/health') {
                return next();
            }
            const authHeader = c.req.header('Authorization');
            if (!authHeader || authHeader !== `Bearer ${API_TOKEN}`) {
                return c.json({ error: 'Unauthorized' }, 401);
            }
            return next();
        });
        log('INFO', 'API authentication enabled (TINYCLAW_API_TOKEN set)');
    } else {
        log('WARN', 'API authentication disabled — set TINYCLAW_API_TOKEN to secure the API');
    }

    // Mount route modules
    app.route('/', messagesRoutes);
    app.route('/', agentsRoutes);
    app.route('/', teamsRoutes);
    app.route('/', settingsRoutes);
    app.route('/', createQueueRoutes(conversations));
    app.route('/', tasksRoutes);
    app.route('/', logsRoutes);
    app.route('/', chatsRoutes);

    // SSE endpoint — needs raw Node.js response for streaming
    app.get('/api/events/stream', (c) => {
        const nodeRes = (c.env as { outgoing: http.ServerResponse }).outgoing;
        nodeRes.writeHead(200, {
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'Access-Control-Allow-Origin': process.env.TINYCLAW_SSE_ORIGIN || 'http://localhost:3000',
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
        return c.json({ error: 'Internal server error' }, 500);
    });

    const server = serve({
        fetch: app.fetch,
        port: API_PORT,
        // Loopback by default: the API is only authenticated when TINYCLAW_API_TOKEN is set.
        hostname: process.env.TINYCLAW_API_HOST || '127.0.0.1',
    }, () => {
        log('INFO', `API server listening on http://localhost:${API_PORT}`);
    });

    return server as unknown as http.Server;
}
