from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from ..models.schedules import ScheduleRecord
from ..services.schedule_service import DuplicateLabelError

router = APIRouter()


def _svc(request: Request):
    svc = getattr(request.app.state, "schedule_service", None)
    if not svc:
        raise HTTPException(status_code=503, detail="Schedule service not available")
    return svc


@router.get("/api/schedules")
async def list_schedules(request: Request, agent_id: Optional[str] = Query(None, alias="agentId")):
    return {"schedules": await _svc(request).list_schedules(agent_id)}


@router.put("/api/schedules/{schedule_id}")
async def upsert_schedule(schedule_id: str, data: ScheduleRecord, request: Request):
    if data.id != schedule_id:
        raise HTTPException(status_code=400, detail="schedule id in path and body must match")
    try:
        return {"schedule": await _svc(request).upsert_schedule(data)}
    except DuplicateLabelError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e


@router.delete("/api/schedules/{id_or_label}")
async def delete_schedule(id_or_label: str, request: Request):
    removed = await _svc(request).delete_schedule(id_or_label)
    if not removed:
        raise HTTPException(status_code=404, detail="schedule not found")
    return {"schedule": removed}
