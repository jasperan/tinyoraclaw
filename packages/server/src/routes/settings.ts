import fs from 'fs';
import os from 'os';
import path from 'path';
import { Hono } from 'hono';
import { Settings } from '@tinyagi/core';
import { SETTINGS_FILE, TINYAGI_HOME, getSettings, ensureAgentDirectory, copyDirSync, SCRIPT_DIR } from '@tinyagi/core';
import { log } from '@tinyagi/core';

/** Read, mutate, and persist settings.json atomically. */
export function mutateSettings(fn: (settings: Settings) => void): Settings {
    const settings = getSettings();
    fn(settings);
    fs.writeFileSync(SETTINGS_FILE, JSON.stringify(settings, null, 2) + '\n');
    return settings;
}

const REDACTED = '***REDACTED***';
const SECRET_KEY = /token|key|secret|password/i;

/** Deep-copy settings with every secret-looking string value (bot tokens, API keys) masked. */
export function redactSecrets(value: unknown, keyName = ''): unknown {
    if (Array.isArray(value)) return value.map(v => redactSecrets(v));
    if (value && typeof value === 'object') {
        const out: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(value)) out[k] = redactSecrets(v, k);
        return out;
    }
    if (typeof value === 'string' && value && SECRET_KEY.test(keyName)) return REDACTED;
    return value;
}

/**
 * Replace REDACTED placeholders in an incoming update with the stored value at the same
 * path, so a client that round-trips GET -> PUT never overwrites real secrets with the mask.
 */
export function restoreRedacted(incoming: unknown, stored: unknown): unknown {
    if (incoming === REDACTED) return stored;
    if (Array.isArray(incoming)) return incoming.map((v, i) => restoreRedacted(v, Array.isArray(stored) ? stored[i] : undefined));
    if (incoming && typeof incoming === 'object') {
        const base = stored && typeof stored === 'object' ? stored as Record<string, unknown> : {};
        const out: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(incoming)) out[k] = restoreRedacted(v, base[k]);
        return out;
    }
    return incoming;
}

const app = new Hono();

function expandHomePath(input?: string): string | undefined {
    if (!input) return input;
    const home = process.env.HOME || os.homedir();
    if (!home) return input;
    if (input === '~') return home;
    if (input.startsWith('~/')) return path.join(home, input.slice(2));
    if (input === '$HOME') return home;
    if (input.startsWith('$HOME/')) return path.join(home, input.slice(6));
    return input;
}

// GET /api/settings — secrets (bot tokens, API keys) are masked
app.get('/api/settings', (c) => {
    return c.json(redactSecrets(getSettings()));
});

// PUT /api/settings — shallow merge; masked values keep the stored secret
app.put('/api/settings', async (c) => {
    const body = await c.req.json();
    if (typeof body !== 'object' || body === null || Array.isArray(body)) {
        return c.json({ error: 'Request body must be a JSON object' }, 400);
    }
    const current = getSettings();
    const merged = { ...current, ...(restoreRedacted(body, current) as Record<string, unknown>) } as Settings;
    fs.writeFileSync(SETTINGS_FILE, JSON.stringify(merged, null, 2) + '\n');
    log('INFO', '[API] Settings updated');
    return c.json({ ok: true, settings: redactSecrets(merged) });
});

// POST /api/setup — run initial setup (write settings + create directories)
app.post('/api/setup', async (c) => {
    const settings = (await c.req.json()) as Settings;

    if (settings.workspace?.path) {
        settings.workspace.path = expandHomePath(settings.workspace.path);
    }
    if (settings.agents) {
        for (const agent of Object.values(settings.agents)) {
            if (agent.working_directory) {
                agent.working_directory = expandHomePath(agent.working_directory) || agent.working_directory;
            }
        }
    }

    // Write settings.json
    fs.mkdirSync(path.dirname(SETTINGS_FILE), { recursive: true });
    fs.writeFileSync(SETTINGS_FILE, JSON.stringify(settings, null, 2) + '\n');
    log('INFO', '[API] Setup: settings.json written');

    // Create TINYAGI_HOME directories
    fs.mkdirSync(path.join(TINYAGI_HOME, 'logs'), { recursive: true });
    fs.mkdirSync(path.join(TINYAGI_HOME, 'files'), { recursive: true });

    // Copy template files into TINYAGI_HOME
    const templateItems = ['.claude', 'heartbeat.md', 'AGENTS.md'];
    for (const item of templateItems) {
        const srcPath = path.join(SCRIPT_DIR, item);
        const destPath = path.join(TINYAGI_HOME, item);
        if (fs.existsSync(srcPath)) {
            if (fs.statSync(srcPath).isDirectory()) {
                copyDirSync(srcPath, destPath);
            } else {
                fs.copyFileSync(srcPath, destPath);
            }
        }
    }

    // Create workspace directory
    const workspacePath = settings.workspace?.path;
    if (workspacePath) {
        fs.mkdirSync(workspacePath, { recursive: true });
    }

    // Create agent directories
    if (settings.agents) {
        for (const agent of Object.values(settings.agents)) {
            ensureAgentDirectory(agent.working_directory);
        }
    }

    log('INFO', '[API] Setup complete');
    return c.json({ ok: true, settings: redactSecrets(settings) });
});

export default app;
