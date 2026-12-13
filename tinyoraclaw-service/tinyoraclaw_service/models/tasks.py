from typing import Literal, Optional

from pydantic import BaseModel, Field

TaskStatus = Literal["backlog", "todo", "in_progress", "review", "done"]
ProjectStatus = Literal["active", "archived"]
AssigneeType = Literal["agent", "team", ""]

VALID_TASK_STATUSES: tuple[str, ...] = ("backlog", "todo", "in_progress", "review", "done")


class CreateProjectRequest(BaseModel):
    name: str = Field(min_length=1)
    description: Optional[str] = None
    prefix: Optional[str] = None
    color: Optional[str] = None
    status: Optional[ProjectStatus] = None


class UpdateProjectRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    prefix: Optional[str] = None
    color: Optional[str] = None
    status: Optional[ProjectStatus] = None


class CreateTaskRequest(BaseModel):
    title: str = Field(min_length=1)
    description: Optional[str] = None
    status: Optional[TaskStatus] = None
    assignee: Optional[str] = None
    assigneeType: Optional[AssigneeType] = None
    projectId: Optional[str] = None


class UpdateTaskRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[TaskStatus] = None
    assignee: Optional[str] = None
    assigneeType: Optional[AssigneeType] = None
    # Explicit null/"" clears the project; omitted leaves it unchanged.
    projectId: Optional[str] = None
    sortOrder: Optional[int] = None


class ReorderTasksRequest(BaseModel):
    columns: dict[TaskStatus, list[str]]


class CreateCommentRequest(BaseModel):
    author: str = Field(min_length=1)
    authorType: Literal["user", "agent"] = "user"
    content: str = Field(min_length=1)


class ImportProject(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    status: Optional[ProjectStatus] = None
    createdAt: int
    updatedAt: int


class ImportTask(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    status: Optional[TaskStatus] = None
    assignee: Optional[str] = None
    assigneeType: Optional[AssigneeType] = None
    projectId: Optional[str] = None
    createdAt: int
    updatedAt: int


class ImportRequest(BaseModel):
    projects: list[ImportProject] = []
    tasks: list[ImportTask] = []
