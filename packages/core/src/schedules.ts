import fs from 'fs';
import path from 'path';
import { Cron } from 'croner';
import { Schedule, MessageJobData } from './types';
import { TINYAGI_HOME } from './config';
import { log } from './logging';
import { enqueueMessage, insertAgentMessage } from './queues';
import { sidecarFetch, jsonBody, SidecarError } from './sidecar';

/**
 * Legacy upstream location. TinyOraClaw keeps schedules in Oracle (TINY_SCHEDULES);
 * an existing schedules.json is imported once and renamed to schedules.json.migrated.
 */
export const SCHEDULES_FILE = path.join(TINYAGI_HOME, 'schedules.json');

/** How often the in-process scheduler re-reads TINY_SCHEDULES to pick up CLI/API edits. */
const RESYNC_INTERVAL_MS = 30 * 1000;

// Live cron job instances keyed by schedule id, plus the config each was started with
const jobs = new Map<string, Cron>();
const jobSignatures = new Map<string, string>();
let schedulerRunning = false;
let resyncTimer: ReturnType<typeof setInterval> | null = null;
let legacyChecked = false;

// ── Persistence (Oracle via sidecar) ─────────────────────────────────────────

async function migrateLegacyFile(): Promise<void> {
    if (legacyChecked) return;
    legacyChecked = true;
    if (!fs.existsSync(SCHEDULES_FILE)) return;
    try {
        const existing = await sidecarFetch('/api/schedules');
        if ((existing.schedules || []).length > 0) return;
        const legacy = JSON.parse(fs.readFileSync(SCHEDULES_FILE, 'utf8')) as Schedule[];
        for (const s of legacy) await persistSchedule(s);
        fs.renameSync(SCHEDULES_FILE, SCHEDULES_FILE + '.migrated');
        log('INFO', `[Schedule] Imported ${legacy.length} schedule(s) from schedules.json into Oracle`);
    } catch (err) {
        legacyChecked = false; // retry on the next read
        log('ERROR', `[Schedule] Failed to import schedules.json: ${(err as Error).message}`);
    }
}

export async function getSchedules(): Promise<Schedule[]> {
    await migrateLegacyFile();
    const result = await sidecarFetch('/api/schedules');
    return result.schedules || [];
}

async function persistSchedule(schedule: Schedule): Promise<void> {
    try {
        await sidecarFetch(`/api/schedules/${encodeURIComponent(schedule.id)}`, jsonBody('PUT', schedule));
    } catch (err) {
        if (err instanceof SidecarError && err.status === 409) {
            throw new Error(`A schedule with label '${schedule.label}' already exists`);
        }
        throw err;
    }
}

// ── Cron job management ──────────────────────────────────────────────────────

async function fireSchedule(schedule: Schedule): Promise<void> {
    const ts = Date.now();
    const msgId = `${schedule.label}_${ts}_${Math.random().toString(36).slice(2, 6)}`;

    const data: MessageJobData = {
        channel: schedule.channel,
        sender: schedule.sender,
        senderId: `tinyagi-schedule:${schedule.label}`,
        message: `@${schedule.agentId} ${schedule.message}`,
        messageId: msgId,
        agent: schedule.agentId,
    };

    try {
        const rowId = await enqueueMessage(data);
        if (rowId) {
            // Persist user-side message so it appears in agent_messages (same as API route)
            await insertAgentMessage({
                agentId: schedule.agentId,
                role: 'user',
                channel: schedule.channel,
                sender: schedule.sender,
                messageId: msgId,
                content: data.message,
            });
            log('INFO', `[Schedule] Fired '${schedule.label}' → @${schedule.agentId} (msg ${rowId})`);
        } else {
            log('WARN', `[Schedule] Duplicate messageId for '${schedule.label}', skipped`);
        }
    } catch (err) {
        log('ERROR', `[Schedule] Failed to fire '${schedule.label}': ${(err as Error).message}`);
    }
}

function signature(s: Schedule): string {
    return JSON.stringify([s.cron, s.runAt ?? '', s.agentId, s.message, s.channel, s.sender, s.enabled, s.label]);
}

function startJob(schedule: Schedule): void {
    stopJob(schedule.id);
    jobSignatures.set(schedule.id, signature(schedule));
    if (!schedule.enabled) return;

    try {
        if (schedule.runAt) {
            // One-time schedule: fire at the specified date, then auto-disable
            const runDate = new Date(schedule.runAt);
            if (runDate.getTime() <= Date.now()) {
                log('WARN', `[Schedule] One-time '${schedule.label}' is in the past, skipping`);
                return;
            }
            const job = new Cron(runDate, async () => {
                await fireSchedule(schedule);
                jobs.delete(schedule.id);
                try {
                    const disabled = { ...schedule, enabled: false };
                    await persistSchedule(disabled);
                    jobSignatures.set(schedule.id, signature(disabled));
                } catch (err) {
                    log('ERROR', `[Schedule] Failed to disable one-time '${schedule.label}': ${(err as Error).message}`);
                }
                log('INFO', `[Schedule] One-time '${schedule.label}' completed, disabled`);
            });
            jobs.set(schedule.id, job);
            log('INFO', `[Schedule] Scheduled one-time '${schedule.label}' at ${schedule.runAt}`);
        } else {
            const job = new Cron(schedule.cron, () => { void fireSchedule(schedule); });
            jobs.set(schedule.id, job);
            log('INFO', `[Schedule] Started cron job '${schedule.label}' (${schedule.cron})`);
        }
    } catch (err) {
        log('ERROR', `[Schedule] Invalid schedule '${schedule.label}': ${(err as Error).message}`);
    }
}

function stopJob(id: string): void {
    const job = jobs.get(id);
    if (job) {
        job.stop();
        jobs.delete(id);
    }
    jobSignatures.delete(id);
}

/**
 * Reconcile running cron jobs with TINY_SCHEDULES. Oracle is the single source of truth,
 * so schedules created from the CLI (a separate process) go live without a restart.
 */
async function resyncScheduler(): Promise<void> {
    const schedules = await getSchedules();
    const seen = new Set<string>();
    for (const s of schedules) {
        seen.add(s.id);
        if (jobSignatures.get(s.id) !== signature(s)) startJob(s);
    }
    for (const id of Array.from(jobSignatures.keys())) {
        if (!seen.has(id)) stopJob(id);
    }
}

// ── Lifecycle ────────────────────────────────────────────────────────────────

export async function startScheduler(): Promise<void> {
    schedulerRunning = true;
    try {
        const schedules = await getSchedules();
        log('INFO', `[Schedule] Starting scheduler with ${schedules.length} schedule(s) from Oracle`);
        for (const s of schedules) startJob(s);
    } catch (err) {
        log('ERROR', `[Schedule] Could not load schedules from Oracle: ${(err as Error).message}`);
    }
    resyncTimer = setInterval(() => {
        resyncScheduler().catch(err => log('WARN', `[Schedule] Resync failed: ${(err as Error).message}`));
    }, RESYNC_INTERVAL_MS);
}

export function stopScheduler(): void {
    schedulerRunning = false;
    if (resyncTimer) {
        clearInterval(resyncTimer);
        resyncTimer = null;
    }
    for (const [, job] of jobs) {
        job.stop();
    }
    jobs.clear();
    jobSignatures.clear();
    log('INFO', '[Schedule] Scheduler stopped');
}

// ── CRUD ─────────────────────────────────────────────────────────────────────
// Cron jobs only run inside the process that called startScheduler() (the daemon);
// CRUD from other processes (CLI) just writes to Oracle and the daemon resyncs.

export async function addSchedule(opts: {
    cron?: string;
    runAt?: string;
    agentId: string;
    message: string;
    label?: string;
    channel?: string;
    sender?: string;
    enabled?: boolean;
}): Promise<Schedule> {
    if (!opts.cron && !opts.runAt) {
        throw new Error('Either cron or runAt is required');
    }

    if (opts.runAt) {
        const d = new Date(opts.runAt);
        if (isNaN(d.getTime())) throw new Error('Invalid runAt date');
        if (d.getTime() <= Date.now()) throw new Error('runAt must be in the future');
    }

    if (opts.cron) {
        // Validate by attempting to construct a Cron (throws on invalid expression)
        try {
            const testJob = new Cron(opts.cron.trim());
            testJob.stop();
        } catch (err) {
            throw new Error(`Invalid cron expression: ${(err as Error).message}`);
        }
    }

    const schedules = await getSchedules();
    const label = opts.label || `sched-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;

    if (schedules.some(s => s.label === label)) {
        throw new Error(`A schedule with label '${label}' already exists`);
    }

    const schedule: Schedule = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        label,
        cron: opts.cron?.trim() || '',
        agentId: opts.agentId,
        message: opts.message,
        channel: opts.channel || 'schedule',
        sender: opts.sender || 'Scheduler',
        enabled: opts.enabled !== false,
        createdAt: Date.now(),
        ...(opts.runAt ? { runAt: opts.runAt } : {}),
    };

    await persistSchedule(schedule);
    if (schedulerRunning) startJob(schedule);
    log('INFO', `[Schedule] Created schedule '${label}' for @${opts.agentId}`);
    return schedule;
}

export async function removeSchedule(id: string): Promise<boolean> {
    let removed: Schedule;
    try {
        removed = (await sidecarFetch(`/api/schedules/${encodeURIComponent(id)}`, { method: 'DELETE' })).schedule;
    } catch (err) {
        if (err instanceof SidecarError && err.status === 404) return false;
        throw err;
    }
    stopJob(removed.id);
    log('INFO', `[Schedule] Deleted schedule '${removed.label}'`);
    return true;
}

export async function updateSchedule(id: string, updates: Partial<Omit<Schedule, 'id' | 'createdAt'>>): Promise<Schedule | null> {
    const schedules = await getSchedules();
    const current = schedules.find(s => s.id === id);
    if (!current) return null;

    if (updates.cron) {
        try {
            const testJob = new Cron(updates.cron.trim());
            testJob.stop();
        } catch (err) {
            throw new Error(`Invalid cron expression: ${(err as Error).message}`);
        }
    }

    if (updates.label && updates.label !== current.label) {
        if (schedules.some(s => s.label === updates.label && s.id !== id)) {
            throw new Error(`A schedule with label '${updates.label}' already exists`);
        }
    }

    const updated: Schedule = { ...current, ...updates };
    await persistSchedule(updated);
    if (schedulerRunning) startJob(updated); // restart with updated config
    log('INFO', `[Schedule] Updated schedule '${updated.label}'`);
    return updated;
}
