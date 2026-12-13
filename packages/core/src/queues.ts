/**
 * Oracle-backed queue — messages + responses + chat rooms + per-agent history.
 *
 * TinyOraClaw replaces upstream TinyAGI's SQLite `tinyagi.db` (better-sqlite3) with
 * async HTTP calls to the Python sidecar, which stores everything in Oracle AI Database
 * (TINY_MESSAGES, TINY_RESPONSES, TINY_CHAT_MESSAGES, TINY_AGENT_MESSAGES).
 *
 * Function names and row shapes match upstream so callers only need `await`.
 * Claims use SELECT ... FOR UPDATE SKIP LOCKED inside the sidecar, so several
 * processors can share one database safely.
 */

import { EventEmitter } from 'events';
import { MessageJobData, ResponseJobData } from './types';
import { SIDECAR_URL, sidecarFetch, jsonBody } from './sidecar';

export const queueEvents = new EventEmitter();

let initialized = false;

// ── Lifecycle ───────────────────────────────────────────────────────────────

/**
 * Wait until the sidecar answers its health check. Replaces upstream's SQLite
 * table creation; the sidecar owns the Oracle schema.
 */
export async function initQueueDb(opts: { retries?: number; delayMs?: number } = {}): Promise<void> {
    if (initialized) return;
    const retries = opts.retries ?? 30;
    const delayMs = opts.delayMs ?? 2000;

    for (let attempt = 1; ; attempt++) {
        try {
            const health = await sidecarFetch('/api/health');
            if (health.status !== 'ok' && health.status !== 'healthy') {
                console.warn(`[TinyOraClaw] Sidecar health check returned: ${JSON.stringify(health)}`);
            }
            initialized = true;
            console.log(`[TinyOraClaw] Oracle sidecar connected at ${SIDECAR_URL}`);
            return;
        } catch (e) {
            if (attempt >= retries) {
                console.error(`[TinyOraClaw] Sidecar not reachable at ${SIDECAR_URL}: ${(e as Error).message}`);
                console.error('[TinyOraClaw] Start it with: docker compose up -d oracle-db tinyoraclaw-service');
                throw e;
            }
            await new Promise(resolve => setTimeout(resolve, delayMs));
        }
    }
}

/** No-op: the sidecar owns the Oracle connection pool. Kept for upstream API parity. */
export function closeQueueDb(): void {
    initialized = false;
}

// ── Messages ────────────────────────────────────────────────────────────────

/** Returns the new row id, or null when the messageId was already enqueued. */
export async function enqueueMessage(data: MessageJobData): Promise<number | null> {
    const result = await sidecarFetch('/api/queue/enqueue', jsonBody('POST', {
        messageId: data.messageId,
        channel: data.channel,
        sender: data.sender,
        senderId: data.senderId ?? null,
        message: data.message,
        agent: data.agent ?? null,
        fromAgent: data.fromAgent ?? null,
    }));
    if (result.id === null || result.id === undefined) return null;
    const rowId = result.id as number;
    queueEvents.emit('message:enqueued', { id: rowId, agent: data.agent });
    return rowId;
}

export async function getPendingAgents(): Promise<string[]> {
    const result = await sidecarFetch('/api/queue/pending-agents');
    return result.agents || [];
}

export async function claimAllPendingMessages(agentId: string): Promise<any[]> {
    const result = await sidecarFetch(`/api/queue/claim-all/${encodeURIComponent(agentId)}`, { method: 'POST' });
    return result.messages || [];
}

export async function markProcessing(rowId: number): Promise<void> {
    await sidecarFetch(`/api/queue/${rowId}/processing`, { method: 'PATCH' });
}

export async function completeMessage(rowId: number): Promise<void> {
    await sidecarFetch(`/api/queue/${rowId}/complete`, { method: 'PATCH' });
}

export async function failMessage(rowId: number, error: string): Promise<void> {
    await sidecarFetch(`/api/queue/${rowId}/fail`, jsonBody('PATCH', { error }));
}

export async function getProcessingMessages(): Promise<any[]> {
    const result = await sidecarFetch('/api/queue/processing');
    return result.messages || [];
}

export async function recoverStaleMessages(thresholdMs = 10 * 60 * 1000): Promise<number> {
    const result = await sidecarFetch(`/api/queue/recover-stale?thresholdMs=${thresholdMs}`, { method: 'POST' });
    return result.recovered ?? 0;
}

// ── Responses ───────────────────────────────────────────────────────────────

export async function enqueueResponse(data: ResponseJobData): Promise<number> {
    const result = await sidecarFetch('/api/responses/enqueue', jsonBody('POST', {
        messageId: data.messageId,
        channel: data.channel,
        sender: data.sender,
        senderId: data.senderId ?? null,
        message: data.message,
        originalMessage: data.originalMessage,
        agent: data.agent ?? null,
        files: data.files ?? null,
        metadata: data.metadata ?? null,
    }));
    return result.id as number;
}

export async function getResponsesForChannel(channel: string): Promise<any[]> {
    const result = await sidecarFetch(`/api/responses/pending?channel=${encodeURIComponent(channel)}`);
    return result.responses || [];
}

export async function ackResponse(responseId: number): Promise<void> {
    await sidecarFetch(`/api/responses/${responseId}/ack`, { method: 'POST' });
}

export async function getRecentResponses(limit: number): Promise<any[]> {
    const safeLimit = Math.min(Math.max(Number.isFinite(limit) ? limit : 20, 1), 500);
    const result = await sidecarFetch(`/api/responses/recent?limit=${safeLimit}`);
    return result.responses || [];
}

// ── Queue status ────────────────────────────────────────────────────────────

export async function getQueueStatus(): Promise<{
    pending: number; queued: number; processing: number; completed: number; dead: number; responsesPending: number;
}> {
    const r = await sidecarFetch('/api/queue/status');
    return {
        pending: r.pending ?? 0,
        queued: r.queued ?? 0,
        processing: r.processing ?? 0,
        completed: r.completed ?? 0,
        dead: r.dead ?? 0,
        responsesPending: r.responsesPending ?? 0,
    };
}

export async function getAgentQueueStatus(): Promise<{ agent: string; pending: number; queued: number; processing: number }[]> {
    const result = await sidecarFetch('/api/queue/agents');
    return result.agents || [];
}

export async function getDeadMessages(): Promise<any[]> {
    const result = await sidecarFetch('/api/queue/dead');
    return result.messages || [];
}

export async function retryDeadMessage(rowId: number): Promise<boolean> {
    try {
        await sidecarFetch(`/api/queue/dead/${rowId}/retry`, { method: 'POST' });
        return true;
    } catch {
        return false;
    }
}

export async function deleteDeadMessage(rowId: number): Promise<boolean> {
    try {
        await sidecarFetch(`/api/queue/dead/${rowId}`, { method: 'DELETE' });
        return true;
    } catch {
        return false;
    }
}

export async function pruneAckedResponses(olderThanMs = 86400000): Promise<number> {
    const result = await sidecarFetch(`/api/queue/prune/responses?olderThanMs=${olderThanMs}`, { method: 'DELETE' });
    return result.pruned ?? 0;
}

export async function pruneCompletedMessages(olderThanMs = 86400000): Promise<number> {
    const result = await sidecarFetch(`/api/queue/prune/messages?olderThanMs=${olderThanMs}`, { method: 'DELETE' });
    return result.pruned ?? 0;
}

// ── Agent messages (per-agent chat history) ─────────────────────────────────

export async function insertAgentMessage(data: {
    agentId: string; role: 'user' | 'assistant';
    channel: string; sender: string; messageId: string; content: string;
}): Promise<number> {
    const result = await sidecarFetch('/api/agent-messages', jsonBody('POST', data));
    return result.id as number;
}

export async function getAgentMessages(agentId: string, limit = 100): Promise<any[]> {
    const result = await sidecarFetch(`/api/agent-messages/${encodeURIComponent(agentId)}?limit=${clampLimit(limit)}`);
    return result.messages || [];
}

export async function getAllAgentMessages(limit = 100): Promise<any[]> {
    const result = await sidecarFetch(`/api/agent-messages?limit=${clampLimit(limit)}`);
    return result.messages || [];
}

// ── Chat messages (team chat rooms) ─────────────────────────────────────────

export async function insertChatMessage(teamId: string, fromAgent: string, message: string): Promise<number> {
    const result = await sidecarFetch('/api/chat-messages', jsonBody('POST', { teamId, fromAgent, message }));
    return result.id as number;
}

export async function getChatMessages(teamId: string, limit = 100): Promise<any[]> {
    const result = await sidecarFetch(`/api/chat-messages/${encodeURIComponent(teamId)}?limit=${clampLimit(limit)}`);
    return result.messages || [];
}

function clampLimit(limit: number): number {
    return Math.min(Math.max(Number.isFinite(limit) ? Math.floor(limit) : 100, 1), 1000);
}
