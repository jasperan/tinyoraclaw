import path from 'path';
import { Hono } from 'hono';
import {
    log, emitEvent, genId,
    getQueueStatus, getAgentQueueStatus, getRecentResponses, getResponsesForChannel,
    ackResponse, enqueueResponse,
    getDeadMessages, retryDeadMessage, deleteDeadMessage,
    getProcessingMessages, failMessage, getActiveAgentIds, killAgentProcess, queueEvents,
    FILES_DIR,
} from '@tinyagi/core';

export function createQueueRoutes() {
    const app = new Hono();

    // GET /api/queue/status
    app.get('/api/queue/status', async (c) => {
        const status = await getQueueStatus();
        return c.json({
            incoming: status.pending,
            queued: status.queued,
            processing: status.processing,
            completed: status.completed,
            dead: status.dead,
            outgoing: status.responsesPending,
        });
    });

    // GET /api/responses
    app.get('/api/responses', async (c) => {
        const limit = Math.min(Math.max(parseInt(c.req.query('limit') || '20', 10) || 20, 1), 200);
        const rows = await getRecentResponses(limit);
        return c.json(rows.map((r: any) => ({
            id: r.id,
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

        const rows = await getResponsesForChannel(channel);
        return c.json(rows.map((r: any) => ({
            id: r.id,
            channel: r.channel,
            sender: r.sender,
            senderId: r.sender_id,
            message: r.message,
            originalMessage: r.original_message,
            messageId: r.message_id,
            agent: r.agent,
            files: r.files ? JSON.parse(r.files) : undefined,
            metadata: r.metadata ? JSON.parse(r.metadata) : undefined,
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

        const messageId = genId('proactive');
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
        emitEvent('message:done', { channel, sender, messageId });
        return c.json({ ok: true, messageId });
    });

    // POST /api/responses/:id/ack — acknowledge a response
    app.post('/api/responses/:id/ack', async (c) => {
        const id = parseInt(c.req.param('id'), 10);
        await ackResponse(id);
        return c.json({ ok: true });
    });

    // GET /api/queue/agents — per-agent queue depth
    app.get('/api/queue/agents', async (c) => {
        return c.json(await getAgentQueueStatus());
    });

    // GET /api/queue/dead
    app.get('/api/queue/dead', async (c) => {
        const dead = await getDeadMessages();
        return c.json(dead.map((m: any) => ({
            id: m.id,
            data: {
                channel: m.channel,
                sender: m.sender,
                senderId: m.sender_id,
                message: m.message,
                messageId: m.message_id,
                agent: m.agent,
            },
            failedReason: m.last_error,
            attemptsMade: m.retry_count,
            timestamp: m.created_at,
        })));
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

    // GET /api/queue/processing — list active processing messages + process status
    app.get('/api/queue/processing', async (c) => {
        const activeAgents = new Set(getActiveAgentIds());
        const messages = await getProcessingMessages();
        return c.json(messages.map((m: any) => {
            const agent = m.agent || 'default';
            return {
                id: m.id,
                messageId: m.message_id,
                channel: m.channel,
                sender: m.sender,
                message: m.message,
                agent,
                status: m.status as 'queued' | 'processing',
                processAlive: activeAgents.has(agent),
                startedAt: m.updated_at,
                duration: Date.now() - m.updated_at,
            };
        }));
    });

    // POST /api/queue/processing/:id/kill — kill agent process + fail the message
    app.post('/api/queue/processing/:id/kill', async (c) => {
        const id = parseInt(c.req.param('id'), 10);
        const messages = await getProcessingMessages();
        const msg = messages.find((m: any) => m.id === id);
        if (!msg) return c.json({ error: 'processing message not found' }, 404);

        const agent = msg.agent || 'default';
        const killed = killAgentProcess(agent);
        await failMessage(id, 'Manually terminated by user');

        // Signal main loop to clear the agent chain
        queueEvents.emit('agent:killed', { agentId: agent });

        log('INFO', `[API] Killed agent session for ${agent} (message ${id}), process killed: ${killed}`);
        return c.json({ ok: true, agent, processKilled: killed });
    });

    return app;
}
