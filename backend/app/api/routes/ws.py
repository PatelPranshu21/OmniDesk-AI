import json
import uuid

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import ACCESS_COOKIE_NAME, decode_access_token
from app.models.organization import OrganizationMember
from app.models.user import User
from app.websocket.manager import ws_manager

router = APIRouter(tags=["WebSocket"])


def _extract_ws_token(websocket: WebSocket) -> str | None:
    cookie_token = websocket.cookies.get(ACCESS_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    auth_header = websocket.headers.get("authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    return None


def _authenticate_ws_member(org_id: uuid.UUID, token: str | None) -> uuid.UUID | None:
    if not token:
        return None
    try:
        payload = decode_access_token(token)
        if payload.get("type") != "access":
            return None
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None

    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if not user or not user.is_active:
            return None
        membership = db.scalar(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.user_id == user.id,
                OrganizationMember.is_active.is_(True),
            )
        )
        if not membership:
            return None
        return user.id
    finally:
        db.close()


@router.websocket("/ws/organizations/{org_id}")
async def organization_inbox_ws(websocket: WebSocket, org_id: uuid.UUID) -> None:
    token = _extract_ws_token(websocket)
    user_id = _authenticate_ws_member(org_id, token)
    if user_id is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await ws_manager.connect(org_id, websocket)
    try:
        await websocket.send_json(
            {"type": "connection.established", "organization_id": str(org_id)}
        )
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            try:
                msg = json.loads(data)
                if isinstance(msg, dict) and msg.get("type") == "presence.active_conversation":
                    raw_cid = msg.get("conversation_id")
                    parsed_cid = uuid.UUID(raw_cid) if raw_cid else None
                    await ws_manager.set_active_conversation(websocket, parsed_cid)
            except (ValueError, TypeError):
                pass
    except WebSocketDisconnect:
        await ws_manager.disconnect(org_id, websocket)
    except Exception:
        await ws_manager.disconnect(org_id, websocket)
