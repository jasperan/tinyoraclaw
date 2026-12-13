/**
 * Shared HTTP client for the TinyOraClaw Python sidecar.
 *
 * Every piece of state upstream TinyAGI keeps in SQLite or JSON files (message queue,
 * responses, chat rooms, per-agent history, kanban tasks, schedules, team sessions)
 * lives in Oracle AI Database behind this sidecar. This module centralises the base
 * URL, auth header and error handling for all of those calls.
 */

export const SIDECAR_URL = (process.env.TINYORACLAW_SERVICE_URL || 'http://localhost:8100').replace(/\/$/, '');
export const SIDECAR_TOKEN = process.env.TINYORACLAW_SERVICE_TOKEN || '';

export class SidecarError extends Error {
    constructor(message: string, readonly status: number, readonly body: string) {
        super(message);
        this.name = 'SidecarError';
    }
}

export function sidecarHeaders(): Record<string, string> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (SIDECAR_TOKEN) {
        headers['Authorization'] = `Bearer ${SIDECAR_TOKEN}`;
    }
    return headers;
}

/**
 * Fetch a sidecar endpoint and return parsed JSON.
 * Throws SidecarError on non-2xx responses with the status and response body attached.
 */
export async function sidecarFetch(path: string, opts: RequestInit = {}): Promise<any> {
    const res = await fetch(`${SIDECAR_URL}${path}`, {
        ...opts,
        headers: { ...sidecarHeaders(), ...(opts.headers as Record<string, string> || {}) },
    });
    if (!res.ok) {
        const text = await res.text().catch(() => '');
        throw new SidecarError(`Sidecar ${opts.method || 'GET'} ${path} failed (${res.status}): ${text}`, res.status, text);
    }
    return res.json();
}

/** Like sidecarFetch, but resolves to null on 404 instead of throwing. */
export async function sidecarFetchOrNull(path: string, opts: RequestInit = {}): Promise<any | null> {
    try {
        return await sidecarFetch(path, opts);
    } catch (err) {
        if (err instanceof SidecarError && err.status === 404) return null;
        throw err;
    }
}

/** JSON body helper: `sidecarFetch(path, jsonBody('POST', {...}))`. */
export function jsonBody(method: string, body: unknown): RequestInit {
    return { method, body: JSON.stringify(body) };
}
