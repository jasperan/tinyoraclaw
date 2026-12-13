import { Hono } from 'hono';
import { getAgentMessages, getAllAgentMessages } from '@tinyagi/core';

const app = new Hono();

// GET /api/agent-messages — all agent messages (across all agents)
app.get('/api/agent-messages', async (c) => {
    const limit = parseInt(c.req.query('limit') || '100', 10);
    return c.json(await getAllAgentMessages(limit));
});

// GET /api/agents/:id/messages — messages for a specific agent
app.get('/api/agents/:id/messages', async (c) => {
    const agentId = c.req.param('id');
    const limit = parseInt(c.req.query('limit') || '100', 10);
    return c.json(await getAgentMessages(agentId, limit));
});

export default app;
