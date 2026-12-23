import asyncio
import logging
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_org_membership
from app.core.config import get_settings
from app.core.database import SessionLocal, get_db
from app.models.organization import OrganizationMember
from app.models.user import User
from app.schemas.inbox import (
    AddTagRequest,
    AssignConversationRequest,
    ConversationDetailOut,
    CreateNoteRequest,
    InternalNoteOut,
    MessageOut,
    MessageReactionOut,
    PaginatedConversationsOut,
    ReactToMessageRequest,
    SeedDemoResponse,
    SendMessageRequest,
    SimulateInboundRequest,
    TagOut,
    UpdateConversationReadRequest,
    UpdateConversationStatusRequest,
    UpdateMessageStatusRequest,
)
from app.services import inbox_service
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/organizations/{org_id}", tags=["Inbox"])
logger = logging.getLogger(__name__)


async def _auto_progress_mock_status(org_id: uuid.UUID, message_id: uuid.UUID) -> None:
    """Automatically progresses mock outbound messages: sent -> delivered -> read.

    Only invoked in Mock Mode; real Meta integrations rely strictly on platform webhooks.
    """
    settings = get_settings()
    if settings.integration_mode != "mock":
        return

    for next_status, delay in (
        ("delivered", settings.mock_delivery_delay_seconds),
        ("read", settings.mock_read_delay_seconds),
    ):
        await asyncio.sleep(delay)
        db = SessionLocal()
        try:
            updated = inbox_service.update_message_status(
                db=db,
                org_id=org_id,
                message_id=message_id,
                new_status=next_status,
            )
            await ws_manager.broadcast_to_org(
                org_id,
                {
                    "type": "message.status_updated",
                    "conversation_id": str(updated.conversation_id),
                    "message_id": str(updated.id),
                    "status": updated.status,
                },
            )
        except Exception:
            logger.exception("Failed to auto-progress mock status for message %s", message_id)
            break
        finally:
            db.close()


@router.get("/conversations", response_model=PaginatedConversationsOut)
def list_conversations(
    org_id: uuid.UUID,
    platform: str | None = Query(default=None),
    conv_status: str | None = Query(default=None, alias="status"),
    unread_only: bool = Query(default=False),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> PaginatedConversationsOut:
    return inbox_service.list_conversations(
        db=db,
        org_id=org_id,
        platform=platform,
        conv_status=conv_status,
        unread_only=unread_only,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation_detail(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> ConversationDetailOut:
    return inbox_service.get_conversation_detail(db=db, org_id=org_id, conversation_id=conversation_id)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: SendMessageRequest,
    _: OrganizationMember = Depends(get_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageOut:
    msg = await inbox_service.send_outbound_message(
        db=db,
        org_id=org_id,
        conversation_id=conversation_id,
        sender=current_user,
        content=payload.content,
    )
    await ws_manager.broadcast_to_org(
        org_id,
        {
            "type": "message.created",
            "conversation_id": str(conversation_id),
            "message": msg.model_dump(mode="json"),
        },
    )
    if get_settings().integration_mode == "mock" and msg.is_mock:
        asyncio.create_task(_auto_progress_mock_status(org_id, msg.id))
    return msg


@router.patch("/messages/{message_id}/status")
async def update_message_status(
    org_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: UpdateMessageStatusRequest,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    msg = inbox_service.update_message_status(
        db=db,
        org_id=org_id,
        message_id=message_id,
        new_status=payload.status,
    )
    await ws_manager.broadcast_to_org(
        org_id,
        {
            "type": "message.status_updated",
            "conversation_id": str(msg.conversation_id),
            "message_id": str(msg.id),
            "status": msg.status,
        },
    )
    return {"id": str(msg.id), "status": msg.status}


@router.patch("/conversations/{conversation_id}/status")
async def update_status(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: UpdateConversationStatusRequest,
    membership: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    conv = inbox_service.update_conversation_status(
        db=db,
        org_id=org_id,
        conversation_id=conversation_id,
        new_status=payload.status,
        actor_user_id=membership.user_id,
    )
    await ws_manager.broadcast_to_org(
        org_id,
        {
            "type": "conversation.updated",
            "conversation_id": str(conv.id),
            "status": conv.status,
        },
    )
    return {"id": str(conv.id), "status": conv.status}


@router.patch("/conversations/{conversation_id}/read")
async def update_read_state(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: UpdateConversationReadRequest,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    conv = inbox_service.update_conversation_read(
        db=db,
        org_id=org_id,
        conversation_id=conversation_id,
        unread=payload.unread,
    )
    await ws_manager.broadcast_to_org(
        org_id,
        {
            "type": "conversation.updated",
            "conversation_id": str(conv.id),
            "unread_count": conv.unread_count,
        },
    )
    return {"id": str(conv.id), "unread_count": conv.unread_count}


@router.patch("/conversations/{conversation_id}/assign")
async def assign_conversation(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: AssignConversationRequest,
    membership: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> dict[str, str | None]:
    conv = inbox_service.assign_conversation(
        db=db,
        org_id=org_id,
        conversation_id=conversation_id,
        assigned_user_id=payload.assigned_user_id,
        actor_user_id=membership.user_id,
    )
    await ws_manager.broadcast_to_org(
        org_id,
        {
            "type": "conversation.updated",
            "conversation_id": str(conv.id),
            "assigned_user_id": str(conv.assigned_user_id) if conv.assigned_user_id else None,
        },
    )
    return {
        "id": str(conv.id),
        "assigned_user_id": str(conv.assigned_user_id) if conv.assigned_user_id else None,
    }


@router.post(
    "/conversations/{conversation_id}/notes",
    response_model=InternalNoteOut,
    status_code=status.HTTP_201_CREATED,
)
def add_note(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: CreateNoteRequest,
    _: OrganizationMember = Depends(get_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InternalNoteOut:
    return inbox_service.add_internal_note(
        db=db,
        org_id=org_id,
        conversation_id=conversation_id,
        author=current_user,
        content=payload.content,
    )


@router.post(
    "/conversations/{conversation_id}/tags",
    response_model=TagOut,
    status_code=status.HTTP_201_CREATED,
)
def add_tag(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: AddTagRequest,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> TagOut:
    return inbox_service.add_tag_to_conversation(
        db=db,
        org_id=org_id,
        conversation_id=conversation_id,
        name=payload.name,
        color=payload.color,
    )


@router.delete(
    "/conversations/{conversation_id}/tags/{tag_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_tag(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    tag_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> None:
    inbox_service.remove_tag_from_conversation(
        db=db,
        org_id=org_id,
        conversation_id=conversation_id,
        tag_id=tag_id,
    )


@router.post("/mock/inbound", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def simulate_inbound(
    org_id: uuid.UUID,
    payload: SimulateInboundRequest,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> MessageOut:
    conv, msg = inbox_service.simulate_inbound_message(db=db, org_id=org_id, payload=payload)
    await ws_manager.broadcast_to_org(
        org_id,
        {
            "type": "message.created",
            "conversation_id": str(conv.id),
            "message": msg.model_dump(mode="json"),
        },
    )
    return msg


@router.post("/messages/{message_id}/reactions", response_model=list[MessageReactionOut])
async def react_to_message(
    org_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: ReactToMessageRequest,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> list[MessageReactionOut]:
    conv_id, reactions = await inbox_service.react_to_message(
        db=db,
        org_id=org_id,
        message_id=message_id,
        action=payload.action,
        reaction=payload.reaction,
        emoji=payload.emoji,
    )
    await ws_manager.broadcast_to_org(
        org_id,
        {
            "type": "message.reaction_updated",
            "conversation_id": str(conv_id),
            "message_id": str(message_id),
            "action": payload.action,
            "reaction": payload.reaction,
        },
    )
    return reactions


@router.post("/mock/seed", response_model=SeedDemoResponse)
def seed_demo_data(
    org_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SeedDemoResponse:
    return inbox_service.seed_demo_inbox(db=db, org_id=org_id, actor=current_user)
