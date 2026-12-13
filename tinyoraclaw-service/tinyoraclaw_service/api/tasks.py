from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from ..models.tasks import (
    CreateCommentRequest,
    CreateProjectRequest,
    CreateTaskRequest,
    ImportRequest,
    ProjectStatus,
    ReorderTasksRequest,
    TaskStatus,
    UpdateProjectRequest,
    UpdateTaskRequest,
)

router = APIRouter()


def _svc(request: Request):
    svc = getattr(request.app.state, "task_service", None)
    if not svc:
        raise HTTPException(status_code=503, detail="Task service not available")
    return svc


# ── Projects ──────────────────────────────────────────────────────────────


@router.get("/api/projects")
async def list_projects(request: Request, status: Optional[ProjectStatus] = None):
    return {"projects": await _svc(request).get_projects(status)}


@router.post("/api/projects")
async def create_project(data: CreateProjectRequest, request: Request):
    return {"project": await _svc(request).create_project(data)}


@router.get("/api/projects/{project_id}")
async def get_project(project_id: str, request: Request):
    project = await _svc(request).get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="project not found")
    return {"project": project}


@router.put("/api/projects/{project_id}")
async def update_project(project_id: str, data: UpdateProjectRequest, request: Request):
    project = await _svc(request).update_project(project_id, data)
    if not project:
        raise HTTPException(status_code=404, detail="project not found")
    return {"project": project}


@router.delete("/api/projects/{project_id}")
async def delete_project(project_id: str, request: Request):
    if not await _svc(request).delete_project(project_id):
        raise HTTPException(status_code=404, detail="project not found")
    return {"ok": True}


# ── Tasks ─────────────────────────────────────────────────────────────────


@router.get("/api/tasks")
async def list_tasks(
    request: Request,
    project_id: Optional[str] = Query(None, alias="projectId"),
    status: Optional[TaskStatus] = None,
    assignee: Optional[str] = None,
):
    return {"tasks": await _svc(request).get_tasks(project_id, status, assignee)}


@router.post("/api/tasks")
async def create_task(data: CreateTaskRequest, request: Request):
    return {"task": await _svc(request).create_task(data)}


# Literal paths must be registered before /api/tasks/{task_id}.
@router.put("/api/tasks/reorder")
async def reorder_tasks(data: ReorderTasksRequest, request: Request):
    await _svc(request).reorder_tasks(data.columns)
    return {"ok": True}


@router.post("/api/tasks/import-legacy")
async def import_legacy(data: ImportRequest, request: Request):
    return await _svc(request).import_legacy(data.projects, data.tasks)


@router.get("/api/tasks/{task_id}")
async def get_task(task_id: str, request: Request):
    svc = _svc(request)
    task = await svc.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return {"task": task, "commentCount": await svc.get_comment_count(task_id)}


@router.put("/api/tasks/{task_id}")
async def update_task(task_id: str, data: UpdateTaskRequest, request: Request):
    task = await _svc(request).update_task(task_id, data)
    if not task:
        raise HTTPException(status_code=404, detail="task not found")
    return {"task": task}


@router.delete("/api/tasks/{task_id}")
async def delete_task(task_id: str, request: Request):
    if not await _svc(request).delete_task(task_id):
        raise HTTPException(status_code=404, detail="task not found")
    return {"ok": True}


# ── Comments ──────────────────────────────────────────────────────────────


@router.get("/api/tasks/{task_id}/comments")
async def list_comments(task_id: str, request: Request):
    return {"comments": await _svc(request).get_comments(task_id)}


@router.post("/api/tasks/{task_id}/comments")
async def create_comment(task_id: str, data: CreateCommentRequest, request: Request):
    svc = _svc(request)
    if not await svc.get_task(task_id):
        raise HTTPException(status_code=404, detail="task not found")
    return {"comment": await svc.create_comment(task_id, data)}


@router.delete("/api/comments/{comment_id}")
async def delete_comment(comment_id: str, request: Request):
    if not await _svc(request).delete_comment(comment_id):
        raise HTTPException(status_code=404, detail="comment not found")
    return {"ok": True}
