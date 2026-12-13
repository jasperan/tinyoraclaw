from typing import Literal

from pydantic import BaseModel, Field


class ChatMessageRequest(BaseModel):
    teamId: str = Field(min_length=1)
    fromAgent: str = Field(min_length=1)
    message: str = Field(min_length=1)


class AgentMessageRequest(BaseModel):
    agentId: str = Field(min_length=1)
    role: Literal["user", "assistant"]
    channel: str = Field(min_length=1)
    sender: str = Field(min_length=1)
    messageId: str = Field(min_length=1)
    content: str = ""
