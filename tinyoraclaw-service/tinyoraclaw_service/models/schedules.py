from typing import Optional

from pydantic import BaseModel, Field


class ScheduleRecord(BaseModel):
    """Full schedule record, same shape as the upstream TypeScript ``Schedule`` interface.

    Cron/label validation happens on the Node side (croner); the sidecar persists.
    """

    id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    cron: str = ""
    agentId: str = Field(min_length=1)
    message: str = Field(min_length=1)
    channel: str = "schedule"
    sender: str = "Scheduler"
    enabled: bool = True
    createdAt: int
    runAt: Optional[str] = None
