/**
 * Oracle-backed persistence for tasks, projects, and comments.
 *
 * Upstream TinyAGI keeps these in a separate SQLite file (tasks.db). TinyOraClaw stores
 * them in Oracle AI Database (TINY_PROJECTS, TINY_TASKS, TINY_TASK_COMMENTS) through the
 * sidecar; numbering, prefixes and identifiers are computed there with the same rules.
 * Exported names and shapes match upstream, but every function is async.
 */

import fs from 'fs';
import path from 'path';
import { TINYAGI_HOME, log, sidecarFetch, sidecarFetchOrNull, jsonBody } from '@tinyagi/core';

// ── Types ────────────────────────────────────────────────────────────────────

export type TaskStatus = 'backlog' | 'todo' | 'in_progress' | 'review' | 'done';
export type ProjectStatus = 'active' | 'archived';

export const TASK_STATUSES: readonly TaskStatus[] = ['backlog', 'todo', 'in_progress', 'review', 'done'];

export const PROJECT_COLORS = [
    '#6366f1', '#8b5cf6', '#ec4899', '#f43f5e', '#ef4444',
    '#f97316', '#eab308', '#22c55e', '#14b8a6', '#06b6d4',
    '#3b82f6', '#a855f7',
] as const;

export interface Project {
    id: string;
    name: string;
    description: string;
    prefix: string;
    color: string;
    status: ProjectStatus;
    createdAt: number;
    updatedAt: number;
}

export interface Task {
    id: string;
    number: number;
    title: string;
    description: string;
    status: TaskStatus;
    assignee: string;
    assigneeType: 'agent' | 'team' | '';
    projectId?: string;
    sortOrder: number;
    createdAt: number;
    updatedAt: number;
    identifier?: string; // computed: e.g. "SYS-1" or "T-5"
}

export interface Comment {
    id: string;
    taskId: string;
    author: string;
    authorType: 'user' | 'agent';
    content: string;
    createdAt: number;
}

const enc = encodeURIComponent;

// ── Init & legacy migration ──────────────────────────────────────────────────

/**
 * Import pre-Kanban projects.json / tasks.json once (the sidecar only fills empty tables),
 * then rename them to *.migrated like upstream did.
 */
export async function initTasksDb(): Promise<void> {
    const projectsFile = path.join(TINYAGI_HOME, 'projects.json');
    const tasksFile = path.join(TINYAGI_HOME, 'tasks.json');
    const readJson = (file: string): any[] => {
        if (!fs.existsSync(file)) return [];
        try {
            const data = JSON.parse(fs.readFileSync(file, 'utf8'));
            return Array.isArray(data) ? data : [];
        } catch (err) {
            log('ERROR', `[TasksDB] Could not parse ${path.basename(file)}: ${(err as Error).message}`);
            return [];
        }
    };
    const projects = readJson(projectsFile);
    const tasks = readJson(tasksFile);
    if (projects.length > 0 || tasks.length > 0) {
        try {
            const result = await sidecarFetch('/api/tasks/import-legacy', jsonBody('POST', { projects, tasks }));
            for (const file of [projectsFile, tasksFile]) {
                if (fs.existsSync(file)) fs.renameSync(file, file + '.migrated');
            }
            log('INFO', `[TasksDB] Migrated ${result.projects} project(s) and ${result.tasks} task(s) from JSON into Oracle`);
        } catch (err) {
            log('ERROR', `[TasksDB] Failed to migrate JSON tasks into Oracle: ${(err as Error).message}`);
        }
    }
    log('INFO', '[TasksDB] Using Oracle AI Database (TINY_PROJECTS / TINY_TASKS / TINY_TASK_COMMENTS)');
}

// ── Projects ─────────────────────────────────────────────────────────────────

export async function getProjects(status?: string): Promise<Project[]> {
    const qs = status ? `?status=${enc(status)}` : '';
    return (await sidecarFetch(`/api/projects${qs}`)).projects;
}

export async function getProject(id: string): Promise<Project | undefined> {
    return (await sidecarFetchOrNull(`/api/projects/${enc(id)}`))?.project ?? undefined;
}

export async function createProject(data: {
    name: string; description?: string; prefix?: string; color?: string; status?: ProjectStatus;
}): Promise<Project> {
    return (await sidecarFetch('/api/projects', jsonBody('POST', data))).project;
}

export async function updateProject(id: string, data: Partial<Omit<Project, 'id' | 'createdAt'>>): Promise<Project | undefined> {
    const { name, description, prefix, color, status } = data;
    const result = await sidecarFetchOrNull(`/api/projects/${enc(id)}`, jsonBody('PUT', { name, description, prefix, color, status }));
    return result?.project ?? undefined;
}

export async function deleteProject(id: string): Promise<boolean> {
    return (await sidecarFetchOrNull(`/api/projects/${enc(id)}`, { method: 'DELETE' })) !== null;
}

// ── Tasks ────────────────────────────────────────────────────────────────────

export async function getTasks(filters?: { projectId?: string; status?: TaskStatus; assignee?: string }): Promise<Task[]> {
    const params = new URLSearchParams();
    if (filters?.projectId) params.set('projectId', filters.projectId);
    if (filters?.status) params.set('status', filters.status);
    if (filters?.assignee) params.set('assignee', filters.assignee);
    const qs = params.toString();
    return (await sidecarFetch(`/api/tasks${qs ? `?${qs}` : ''}`)).tasks;
}

export async function getTask(id: string): Promise<Task | undefined> {
    return (await sidecarFetchOrNull(`/api/tasks/${enc(id)}`))?.task ?? undefined;
}

export async function createTask(data: {
    title: string;
    description?: string;
    status?: TaskStatus;
    assignee?: string;
    assigneeType?: 'agent' | 'team' | '';
    projectId?: string;
}): Promise<Task> {
    return (await sidecarFetch('/api/tasks', jsonBody('POST', data))).task;
}

export async function updateTask(id: string, data: Partial<Omit<Task, 'id' | 'createdAt'>>): Promise<Task | undefined> {
    const { title, description, status, assignee, assigneeType, projectId, sortOrder } = data;
    const body: Record<string, unknown> = { title, description, status, assignee, assigneeType, sortOrder };
    // Upstream semantics: an explicit projectId (even '' / null) moves or clears; omitted keeps it.
    if ('projectId' in data) body.projectId = projectId || null;
    const result = await sidecarFetchOrNull(`/api/tasks/${enc(id)}`, jsonBody('PUT', body));
    return result?.task ?? undefined;
}

export async function deleteTask(id: string): Promise<boolean> {
    return (await sidecarFetchOrNull(`/api/tasks/${enc(id)}`, { method: 'DELETE' })) !== null;
}

export async function reorderTasks(columns: Record<string, string[]>): Promise<void> {
    await sidecarFetch('/api/tasks/reorder', jsonBody('PUT', { columns }));
}

// ── Comments ─────────────────────────────────────────────────────────────────

export async function getComments(taskId: string): Promise<Comment[]> {
    return (await sidecarFetch(`/api/tasks/${enc(taskId)}/comments`)).comments;
}

export async function createComment(data: {
    taskId: string;
    author: string;
    authorType: 'user' | 'agent';
    content: string;
}): Promise<Comment> {
    const { taskId, ...body } = data;
    return (await sidecarFetch(`/api/tasks/${enc(taskId)}/comments`, jsonBody('POST', body))).comment;
}

export async function deleteComment(id: string): Promise<boolean> {
    return (await sidecarFetchOrNull(`/api/comments/${enc(id)}`, { method: 'DELETE' })) !== null;
}

export async function getCommentCount(taskId: string): Promise<number> {
    return (await sidecarFetchOrNull(`/api/tasks/${enc(taskId)}`))?.commentCount ?? 0;
}

// ── Lifecycle ────────────────────────────────────────────────────────────────

/** No-op: the sidecar owns the Oracle connection pool. Kept for upstream API parity. */
export function closeTasksDb(): void {}
