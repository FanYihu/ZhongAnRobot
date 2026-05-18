from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.models.schemas import ChatMessageRequest
from app.services.chat_engine import ChatEngine


router = APIRouter(prefix="/api/chat", tags=["chat"])
chat_engine = ChatEngine()


@router.post("/message")
def send_message(payload: ChatMessageRequest):
    try:
        return chat_engine.handle_message(payload.message, payload.session_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/session")
def get_session(session_id: Optional[str] = Query(default=None)):
    return chat_engine.get_session(session_id)


@router.delete("/session")
def reset_session(session_id: Optional[str] = Query(default=None)):
    return chat_engine.reset_session(session_id)
