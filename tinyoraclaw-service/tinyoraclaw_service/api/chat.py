from fastapi import APIRouter, HTTPException, Query, Request

from ..models.chat import AgentMessageRequest, ChatMessageRequest

router = APIRouter()


def _get_chat_service(request: Request):
    svc = getattr(request.app.state, "chat_service", None)
    if not svc:
        raise HTTPException(status_code=503, detail="Chat service not available")
    return svc


@router.post("/api/chat-messages")
async def insert_chat_message(data: ChatMessageRequest, request: Request):
    svc = _get_chat_service(request)
    row_id = await svc.insert_chat_message(data.teamId, data.fromAgent, data.message)
    return {"id": row_id}


@router.get("/api/chat-messages/{team_id}")
async def get_chat_messages(team_id: str, request: Request, limit: int = Query(100, ge=1, le=1000)):
    svc = _get_chat_service(request)
    return {"messages": await svc.get_chat_messages(team_id, limit)}


@router.post("/api/agent-messages")
async def insert_agent_message(data: AgentMessageRequest, request: Request):
    svc = _get_chat_service(request)
    row_id = await svc.insert_agent_message(
        data.agentId, data.role, data.channel, data.sender, data.messageId, data.content,
    )
    return {"id": row_id}


@router.get("/api/agent-messages")
async def get_all_agent_messages(request: Request, limit: int = Query(100, ge=1, le=1000)):
    svc = _get_chat_service(request)
    return {"messages": await svc.get_agent_messages(None, limit)}


@router.get("/api/agent-messages/{agent_id}")
async def get_agent_messages(agent_id: str, request: Request, limit: int = Query(100, ge=1, le=1000)):
    svc = _get_chat_service(request)
    return {"messages": await svc.get_agent_messages(agent_id, limit)}
