import path from 'path';
import { Hono } from 'hono';
import { Conversation } from '../../lib/types';
import { log } from '../../lib/logging';
import { FILES_DIR } from '../../lib/config';
import {
    getQueueStatus, getRecentResponses, getResponsesForChannel, ackResponse,
    enqueueResponse, getDeadMessages, retryDeadMessage, deleteDeadMessage,
} from '../../lib/db';

export function createQueueRoutes(conversations: Map<string, Conversation>) {
    const app = new Hono();

    // GET /api/queue/status
    app.get('/api/queue/status', async (c) => {
        const status = await getQueueStatus();
        return c.json({
            incoming: status.pending,
            processing: status.processing,
            outgoing: status.responsesPending,
            dead: status.dead,
            activeConversations: conversations.size,
        });
    });

    // GET /api/responses
    app.get('/api/responses', async (c) => {
        const limit = Math.min(Math.max(parseInt(c.req.query('limit') || '20', 10), 1), 200);
        const responses = await getRecentResponses(limit);
        return c.json(responses.map(r => ({
            channel: r.channel,
            sender: r.sender,
            senderId: r.sender_id,
            message: r.message,
            originalMessage: r.original_message,
            timestamp: r.created_at,
            messageId: r.message_id,
            agent: r.agent,
            files: r.files ? JSON.parse(r.files) : undefined,
        })));
    });

    // GET /api/responses/pending?channel=whatsapp
    app.get('/api/responses/pending', async (c) => {
        const channel = c.req.query('channel');
        if (!channel) return c.json({ error: 'channel query param required' }, 400);
        const responses = await getResponsesForChannel(channel);
        return c.json(responses.map(r => ({
            id: r.id,
            channel: r.channel,
            sender: r.sender,
            senderId: r.sender_id,
            message: r.message,
            originalMessage: r.original_message,
            messageId: r.message_id,
            agent: r.agent,
            files: r.files ? JSON.parse(r.files) : undefined,
        })));
    });

    // POST /api/responses — enqueue a proactive outgoing message
    app.post('/api/responses', async (c) => {
        const body = await c.req.json();
        const { channel, sender, senderId, message, agent, files } = body as {
            channel?: string; sender?: string; senderId?: string;
            message?: string; agent?: string; files?: string[];
        };

        if (!channel || !sender || !message) {
            return c.json({ error: 'channel, sender, and message are required' }, 400);
        }

        // Same invariant as collectFiles(): only files inside FILES_DIR may be attached, otherwise a
        // caller could make a channel daemon upload any file the daemon user can read.
        const allowedDir = path.resolve(FILES_DIR);
        const safeFiles = (Array.isArray(files) ? files : []).filter((f) => {
            if (typeof f !== 'string') return false;
            const resolved = path.resolve(f);
            if (!resolved.startsWith(allowedDir + path.sep)) {
                log('WARN', `[API] Blocked attachment outside FILES_DIR: ${resolved}`);
                return false;
            }
            return true;
        });

        const messageId = `proactive_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
        await enqueueResponse({
            channel,
            sender,
            senderId,
            message,
            originalMessage: '',
            messageId,
            agent,
            files: safeFiles.length > 0 ? safeFiles : undefined,
        });

        log('INFO', `[API] Proactive response enqueued for ${channel}/${sender}`);
        return c.json({ ok: true, messageId });
    });

    // POST /api/responses/:id/ack
    app.post('/api/responses/:id/ack', async (c) => {
        const id = parseInt(c.req.param('id'), 10);
        await ackResponse(id);
        return c.json({ ok: true });
    });

    // GET /api/queue/dead
    app.get('/api/queue/dead', async (c) => {
        return c.json(await getDeadMessages());
    });

    // POST /api/queue/dead/:id/retry
    app.post('/api/queue/dead/:id/retry', async (c) => {
        const id = parseInt(c.req.param('id'), 10);
        const ok = await retryDeadMessage(id);
        if (!ok) return c.json({ error: 'dead message not found' }, 404);
        log('INFO', `[API] Dead message ${id} retried`);
        return c.json({ ok: true });
    });

    // DELETE /api/queue/dead/:id
    app.delete('/api/queue/dead/:id', async (c) => {
        const id = parseInt(c.req.param('id'), 10);
        const ok = await deleteDeadMessage(id);
        if (!ok) return c.json({ error: 'dead message not found' }, 404);
        log('INFO', `[API] Dead message ${id} deleted`);
        return c.json({ ok: true });
    });

    return app;
}
