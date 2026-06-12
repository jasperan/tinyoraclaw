import { Hono } from 'hono';
import { SIDECAR_URL, sidecarHeaders } from '../../lib/sidecar';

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

// GET /api/chats — list all sessions from Oracle (replaces filesystem scan)
app.get('/api/chats', async (c) => {
    try {
        const res = await fetch(`${SIDECAR_URL}/api/sessions`, {
            headers: sidecarHeaders(),
        });

        if (!res.ok) {
            return c.json([]);
        }

        const data = await res.json() as { sessions?: SidecarSession[] };
        const sessions = data.sessions || [];

        // Map to the format TinyOffice expects
        return c.json(sessions.map((s) => ({
            teamId: s.team_id,
            file: s.session_key || s.label || 'session',
            time: s.updated_at,
            sessionKey: s.session_key,
            label: s.label,
            channel: s.channel,
        })));
    } catch {
        return c.json([]);
    }
});

// GET /api/chats/:teamId — get sessions for a specific team
app.get('/api/chats/:teamId', async (c) => {
    try {
        const teamId = c.req.param('teamId');
        const res = await fetch(`${SIDECAR_URL}/api/sessions/${encodeURIComponent(teamId)}`, {
            headers: sidecarHeaders(),
        });

        if (!res.ok) {
            return c.json([]);
        }

        const data = await res.json() as { sessions?: SidecarSession[] };
        return c.json(data.sessions || []);
    } catch {
        return c.json([]);
    }
});

export default app;
