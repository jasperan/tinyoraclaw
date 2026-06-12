/**
 * Shared HTTP client for the TinyOraClaw Python sidecar.
 *
 * Centralises the sidecar base URL, auth headers, and the `res.ok` /
 * error-body handling that was previously copy-pasted across db.ts,
 * conversation.ts, the chats route, and the team visualizer.
 */

export const SIDECAR_URL = (process.env.TINYORACLAW_SERVICE_URL || 'http://localhost:8100').replace(/\/$/, '');
export const SIDECAR_TOKEN = process.env.TINYORACLAW_SERVICE_TOKEN || '';

export function sidecarHeaders(): Record<string, string> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (SIDECAR_TOKEN) {
        headers['Authorization'] = `Bearer ${SIDECAR_TOKEN}`;
    }
    return headers;
}

/**
 * Fetch a sidecar endpoint and return parsed JSON.
 * Throws on non-2xx responses with the status and response body attached.
 */
export async function sidecarFetch(path: string, opts: RequestInit = {}): Promise<any> {
    const url = `${SIDECAR_URL}${path}`;
    const res = await fetch(url, {
        ...opts,
        headers: { ...sidecarHeaders(), ...(opts.headers as Record<string, string> || {}) },
    });
    if (!res.ok) {
        const text = await res.text().catch(() => '');
        throw new Error(`Sidecar ${opts.method || 'GET'} ${path} failed (${res.status}): ${text}`);
    }
    return res.json();
}
