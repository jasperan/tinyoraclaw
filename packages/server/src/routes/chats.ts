import { Hono } from 'hono';
import { sidecarFetch } from '@tinyagi/core';

// Shape returned by the sidecar's GET /api/sessions (session_service.list_sessions).
interface SidecarSession {
    team_id: string;
    session_key: string;
    session_id: string;
    agent_id: string;
    updated_at: number;
    channel: string | null;
    label: string | null;
}

const app = new Hono();

// GET /api/chats — saved team conversations from Oracle (TINY_SESSIONS) instead of
// scanning ~/.tinyagi/chats/*.md.
app.get('/api/chats', async (c) => {
    try {
        const data = await sidecarFetch('/api/sessions') as { sessions?: SidecarSession[] };
        const chats = (data.sessions || []).map((s) => ({
            teamId: s.team_id,
            file: s.session_key || s.label || 'session',
            time: s.updated_at,
            sessionKey: s.session_key,
            label: s.label,
            channel: s.channel,
        }));
        chats.sort((a, b) => b.time - a.time);
        return c.json(chats);
    } catch {
        return c.json([]);
    }
});

// GET /api/chats/:teamId — sessions (with history) for one team
app.get('/api/chats/:teamId', async (c) => {
    try {
        const teamId = c.req.param('teamId');
        const data = await sidecarFetch(`/api/sessions/${encodeURIComponent(teamId)}`) as { sessions?: SidecarSession[] };
        return c.json(data.sessions || []);
    } catch {
        return c.json([]);
    }
});

export default app;
