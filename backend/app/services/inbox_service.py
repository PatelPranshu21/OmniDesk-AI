import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.secrets import decrypt_secret
from app.integrations.registry import get_messaging_provider
from app.models.audit import AuditLog
from app.models.channel import Channel
from app.models.channel_credential import ChannelCredential
from app.models.conversation import Conversation, ConversationAssignment
from app.models.customer import Customer, CustomerIdentity
from app.models.message import Attachment, Message, MessageReaction, MessageStatus
from app.models.note import InternalNote
from app.models.organization import OrganizationMember
from app.models.tag import ConversationTag, Tag
from app.models.user import User
from app.schemas.inbox import (
    AttachmentOut,
    ConversationDetailOut,
    ConversationSummaryOut,
    CustomerIdentityOut,
    CustomerOut,
    InternalNoteOut,
    MessageOut,
    MessageReactionOut,
    PaginatedConversationsOut,
    SeedDemoResponse,
    SimulateInboundRequest,
    TagOut,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_mock_channels(db: Session, org_id: uuid.UUID) -> dict[str, Channel]:
    channels: dict[str, Channel] = {}
    defaults = [
        ("whatsapp", "WhatsApp Business (Mock)", f"mock_wa_{org_id.hex[:8]}"),
        ("instagram", "Instagram Direct (Mock)", f"mock_ig_{org_id.hex[:8]}"),
    ]
    for platform, display_name, ext_id in defaults:
        ch = db.scalar(
            select(Channel).where(
                Channel.organization_id == org_id,
                Channel.platform == platform,
                Channel.is_active.is_(True),
            )
        )
        if not ch:
            ch = Channel(
                organization_id=org_id,
                platform=platform,
                display_name=display_name,
                external_account_id=ext_id,
                mode="mock",
                status="mock_active",
                is_active=True,
            )
            db.add(ch)
            db.flush()
        channels[platform] = ch
    return channels


def _get_conversation_tags(db: Session, org_id: uuid.UUID, conv_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[TagOut]]:
    if not conv_ids:
        return {}
    rows = db.execute(
        select(ConversationTag.conversation_id, Tag)
        .join(Tag, Tag.id == ConversationTag.tag_id)
        .where(
            ConversationTag.organization_id == org_id,
            ConversationTag.conversation_id.in_(conv_ids),
        )
        .order_by(Tag.name.asc())
    ).all()
    result: dict[uuid.UUID, list[TagOut]] = {}
    for conv_id, tag in rows:
        result.setdefault(conv_id, []).append(TagOut(id=tag.id, name=tag.name, color=tag.color))
    return result


def _build_conversation_summary(
    conv: Conversation,
    channel: Channel,
    customer: Customer,
    identity: CustomerIdentity | None,
    assigned_user: User | None,
    tags: list[TagOut],
) -> ConversationSummaryOut:
    handle = None
    if identity:
        handle = identity.platform_username or identity.platform_user_id
    return ConversationSummaryOut(
        id=conv.id,
        channel_id=conv.channel_id,
        platform=channel.platform,
        channel_mode=channel.mode,
        customer_id=customer.id,
        customer_name=customer.display_name,
        customer_handle=handle,
        customer_avatar_url=customer.avatar_url,
        assigned_user_id=conv.assigned_user_id,
        assigned_user_name=assigned_user.full_name if assigned_user else None,
        status=conv.status,
        unread_count=conv.unread_count,
        last_message_preview=conv.last_message_preview,
        last_message_at=conv.last_message_at,
        tags=tags,
        created_at=conv.created_at,
    )


def list_conversations(
    db: Session,
    org_id: uuid.UUID,
    platform: str | None = None,
    conv_status: str | None = None,
    unread_only: bool = False,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> PaginatedConversationsOut:
    base_stmt = (
        select(Conversation, Channel, Customer, User)
        .join(Channel, Channel.id == Conversation.channel_id)
        .join(Customer, Customer.id == Conversation.customer_id)
        .outerjoin(User, User.id == Conversation.assigned_user_id)
        .where(Conversation.organization_id == org_id)
    )

    if platform in ("whatsapp", "instagram"):
        base_stmt = base_stmt.where(Channel.platform == platform)
    if conv_status in ("open", "pending", "resolved"):
        base_stmt = base_stmt.where(Conversation.status == conv_status)
    if unread_only:
        base_stmt = base_stmt.where(Conversation.unread_count > 0)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        base_stmt = base_stmt.where(
            or_(
                Customer.display_name.ilike(pattern),
                Customer.email.ilike(pattern),
                Customer.phone.ilike(pattern),
                Conversation.last_message_preview.ilike(pattern),
            )
        )

    total = db.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    rows = db.execute(
        base_stmt.order_by(
            Conversation.last_message_at.desc().nullslast(),
            Conversation.created_at.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()

    conv_ids = [conv.id for conv, _, _, _ in rows]
    customer_ids = list({cust.id for _, _, cust, _ in rows})

    tags_map = _get_conversation_tags(db, org_id, conv_ids)

    identities_map: dict[tuple[uuid.UUID, str], CustomerIdentity] = {}
    if customer_ids:
        ident_rows = db.scalars(
            select(CustomerIdentity).where(
                CustomerIdentity.organization_id == org_id,
                CustomerIdentity.customer_id.in_(customer_ids),
            )
        ).all()
        for ident in ident_rows:
            identities_map[(ident.customer_id, ident.platform)] = ident

    items = [
        _build_conversation_summary(
            conv=conv,
            channel=channel,
            customer=customer,
            identity=identities_map.get((customer.id, channel.platform)),
            assigned_user=assigned_user,
            tags=tags_map.get(conv.id, []),
        )
        for conv, channel, customer, assigned_user in rows
    ]

    return PaginatedConversationsOut(items=items, total=total, limit=limit, offset=offset)


def get_conversation_detail(
    db: Session,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
) -> ConversationDetailOut:
    row = db.execute(
        select(Conversation, Channel, Customer, User)
        .join(Channel, Channel.id == Conversation.channel_id)
        .join(Customer, Customer.id == Conversation.customer_id)
        .outerjoin(User, User.id == Conversation.assigned_user_id)
        .where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
        )
    ).first()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    conv, channel, customer, assigned_user = row
    tags = _get_conversation_tags(db, org_id, [conv.id]).get(conv.id, [])

    identities = db.scalars(
        select(CustomerIdentity)
        .where(
            CustomerIdentity.organization_id == org_id,
            CustomerIdentity.customer_id == customer.id,
        )
        .order_by(CustomerIdentity.created_at.asc())
    ).all()

    primary_identity = next((i for i in identities if i.platform == channel.platform), None)

    msg_rows = db.execute(
        select(Message, User)
        .outerjoin(User, User.id == Message.sender_user_id)
        .where(
            Message.organization_id == org_id,
            Message.conversation_id == conv.id,
        )
        .order_by(Message.sent_at.asc(), Message.created_at.asc())
    ).all()

    msg_ids = [msg.id for msg, _ in msg_rows]
    att_map: dict[uuid.UUID, list[AttachmentOut]] = {}
    react_map: dict[uuid.UUID, list[MessageReactionOut]] = {}
    if msg_ids:
        for att in db.scalars(
            select(Attachment).where(
                Attachment.organization_id == org_id,
                Attachment.message_id.in_(msg_ids),
            )
        ).all():
            att_map.setdefault(att.message_id, []).append(
                AttachmentOut(
                    id=att.id,
                    file_name=att.file_name,
                    mime_type=att.mime_type,
                    file_size_bytes=att.file_size_bytes,
                )
            )
        for rx in db.scalars(
            select(MessageReaction)
            .where(
                MessageReaction.organization_id == org_id,
                MessageReaction.message_id.in_(msg_ids),
            )
            .order_by(MessageReaction.created_at.asc())
        ).all():
            react_map.setdefault(rx.message_id, []).append(
                MessageReactionOut(
                    id=rx.id,
                    reactor_platform_id=rx.reactor_platform_id,
                    reaction=rx.reaction,
                    emoji=rx.emoji,
                )
            )

    messages = [
        MessageOut(
            id=msg.id,
            conversation_id=msg.conversation_id,
            channel_id=msg.channel_id,
            sender_user_id=msg.sender_user_id,
            sender_name=sender.full_name if sender else None,
            platform_message_id=msg.platform_message_id,
            direction=msg.direction,
            message_type=msg.message_type,
            content=msg.content,
            status=msg.status,
            is_mock=msg.is_mock,
            is_edited=msg.is_edited,
            edited_at=msg.edited_at,
            is_deleted=msg.is_deleted,
            deleted_at=msg.deleted_at,
            story_mention_url=msg.story_mention_url,
            sent_at=msg.sent_at,
            created_at=msg.created_at,
            attachments=att_map.get(msg.id, []),
            reactions=react_map.get(msg.id, []),
        )
        for msg, sender in msg_rows
    ]

    note_rows = db.execute(
        select(InternalNote, User)
        .outerjoin(User, User.id == InternalNote.author_user_id)
        .where(
            InternalNote.organization_id == org_id,
            InternalNote.conversation_id == conv.id,
        )
        .order_by(InternalNote.created_at.desc())
    ).all()

    notes = [
        InternalNoteOut(
            id=note.id,
            conversation_id=note.conversation_id,
            author_user_id=note.author_user_id,
            author_name=author.full_name if author else None,
            content=note.content,
            created_at=note.created_at,
        )
        for note, author in note_rows
    ]

    customer_out = CustomerOut(
        id=customer.id,
        display_name=customer.display_name,
        email=customer.email,
        phone=customer.phone,
        avatar_url=customer.avatar_url,
        last_interaction_at=customer.last_interaction_at,
        created_at=customer.created_at,
        identities=[
            CustomerIdentityOut(
                id=i.id,
                platform=i.platform,
                platform_user_id=i.platform_user_id,
                platform_username=i.platform_username,
                platform_display_name=i.platform_display_name,
            )
            for i in identities
        ],
    )

    return ConversationDetailOut(
        conversation=_build_conversation_summary(
            conv=conv,
            channel=channel,
            customer=customer,
            identity=primary_identity,
            assigned_user=assigned_user,
            tags=tags,
        ),
        customer=customer_out,
        messages=messages,
        notes=notes,
    )


async def send_outbound_message(
    db: Session,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    sender: User,
    content: str,
) -> MessageOut:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
        )
    )
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    channel = db.get(Channel, conv.channel_id)
    settings = get_settings()
    now = _utcnow()
    clean_content = content.strip()

    is_mock = True
    msg_status = "sent"
    platform_message_id: str | None = f"mock_out_{uuid.uuid4().hex[:16]}"
    error_message: str | None = None

    if settings.integration_mode == "real" and channel and channel.platform == "instagram":
        cred = db.scalar(
            select(ChannelCredential).where(
                ChannelCredential.organization_id == org_id,
                ChannelCredential.platform == "instagram",
            )
        )
        if not cred or not cred.encrypted_access_token or not cred.instagram_account_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Instagram credentials are not configured for this organization.",
            )

        identity = db.scalar(
            select(CustomerIdentity).where(
                CustomerIdentity.organization_id == org_id,
                CustomerIdentity.customer_id == conv.customer_id,
                CustomerIdentity.platform == "instagram",
            )
        )
        if not identity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Customer does not have an Instagram platform identity.",
            )

        access_token = decrypt_secret(cred.encrypted_access_token)
        provider = get_messaging_provider("instagram")
        send_res = await provider.send_text_message(
            recipient_platform_id=identity.platform_user_id,
            text=clean_content,
            access_token=access_token,
            account_id=cred.instagram_account_id,
        )
        is_mock = False
        if send_res.success:
            msg_status = "sent"
            platform_message_id = send_res.platform_message_id
        else:
            msg_status = "failed"
            platform_message_id = None
            error_message = send_res.error_message or "Instagram API delivery failed"

    msg = Message(
        organization_id=org_id,
        conversation_id=conv.id,
        channel_id=conv.channel_id,
        sender_user_id=sender.id,
        platform_message_id=platform_message_id,
        direction="outbound",
        message_type="text",
        content=clean_content,
        status=msg_status,
        is_mock=is_mock,
        sent_at=now,
    )
    db.add(msg)
    db.flush()

    db.add(
        MessageStatus(
            organization_id=org_id,
            message_id=msg.id,
            status=msg_status,
            error_message=error_message,
            recorded_at=now,
        )
    )

    conv.last_message_preview = msg.content[:500]
    conv.last_message_at = now
    conv.unread_count = 0
    if conv.first_response_at is None and msg_status == "sent":
        conv.first_response_at = now

    customer = db.get(Customer, conv.customer_id)
    if customer:
        customer.last_interaction_at = now

    db.commit()
    db.refresh(msg)

    return MessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        channel_id=msg.channel_id,
        sender_user_id=msg.sender_user_id,
        sender_name=sender.full_name,
        platform_message_id=msg.platform_message_id,
        direction=msg.direction,
        message_type=msg.message_type,
        content=msg.content,
        status=msg.status,
        is_mock=msg.is_mock,
        sent_at=msg.sent_at,
        created_at=msg.created_at,
    )


def simulate_inbound_message(
    db: Session,
    org_id: uuid.UUID,
    payload: SimulateInboundRequest,
) -> tuple[Conversation, MessageOut]:
    channels = ensure_mock_channels(db, org_id)
    channel = channels[payload.platform]

    # Duplicate platform message protection
    platform_msg_id = payload.platform_message_id or f"mock_in_{uuid.uuid4().hex[:16]}"
    existing_msg = db.scalar(
        select(Message).where(
            Message.organization_id == org_id,
            Message.channel_id == channel.id,
            Message.platform_message_id == platform_msg_id,
        )
    )
    if existing_msg:
        conv = db.get(Conversation, existing_msg.conversation_id)
        assert conv is not None
        return conv, MessageOut(
            id=existing_msg.id,
            conversation_id=existing_msg.conversation_id,
            channel_id=existing_msg.channel_id,
            sender_user_id=None,
            sender_name=None,
            platform_message_id=existing_msg.platform_message_id,
            direction=existing_msg.direction,
            message_type=existing_msg.message_type,
            content=existing_msg.content,
            status=existing_msg.status,
            is_mock=existing_msg.is_mock,
            sent_at=existing_msg.sent_at,
            created_at=existing_msg.created_at,
        )

    now = _utcnow()

    # Important identity rule: match strictly by (org, platform, platform_user_id) — NEVER auto-merge by display name
    identity = db.scalar(
        select(CustomerIdentity).where(
            CustomerIdentity.organization_id == org_id,
            CustomerIdentity.platform == payload.platform,
            CustomerIdentity.platform_user_id == payload.platform_user_id.strip(),
        )
    )

    if identity:
        customer = db.get(Customer, identity.customer_id)
        assert customer is not None
        customer.last_interaction_at = now
    else:
        customer = Customer(
            organization_id=org_id,
            display_name=payload.customer_name.strip(),
            phone=payload.phone,
            email=payload.email,
            last_interaction_at=now,
        )
        db.add(customer)
        db.flush()

        identity = CustomerIdentity(
            organization_id=org_id,
            customer_id=customer.id,
            platform=payload.platform,
            platform_user_id=payload.platform_user_id.strip(),
            platform_username=payload.platform_username,
            platform_display_name=payload.customer_name.strip(),
        )
        db.add(identity)
        db.flush()

    conv = db.scalar(
        select(Conversation)
        .where(
            Conversation.organization_id == org_id,
            Conversation.channel_id == channel.id,
            Conversation.customer_id == customer.id,
        )
        .order_by(Conversation.created_at.desc())
    )

    if not conv:
        conv = Conversation(
            organization_id=org_id,
            channel_id=channel.id,
            customer_id=customer.id,
            status="open",
            unread_count=1,
            last_message_preview=payload.content.strip()[:500],
            last_message_at=now,
        )
        db.add(conv)
        db.flush()
    else:
        if conv.status == "resolved":
            conv.status = "open"
            conv.resolved_at = None
        conv.unread_count += 1
        conv.last_message_preview = payload.content.strip()[:500]
        conv.last_message_at = now

    msg = Message(
        organization_id=org_id,
        conversation_id=conv.id,
        channel_id=channel.id,
        sender_user_id=None,
        platform_message_id=platform_msg_id,
        direction="inbound",
        message_type=payload.message_type or "text",
        content=payload.content.strip(),
        status="received",
        is_mock=True,
        story_mention_url=payload.story_mention_url,
        sent_at=now,
    )
    db.add(msg)
    channel.last_webhook_at = now
    db.commit()
    db.refresh(msg)

    return conv, MessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        channel_id=msg.channel_id,
        sender_user_id=None,
        sender_name=None,
        platform_message_id=msg.platform_message_id,
        direction=msg.direction,
        message_type=msg.message_type,
        content=msg.content,
        status=msg.status,
        is_mock=msg.is_mock,
        sent_at=msg.sent_at,
        created_at=msg.created_at,
    )


def update_conversation_status(
    db: Session,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    new_status: str,
    actor_user_id: uuid.UUID,
) -> Conversation:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
        )
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    old_status = conv.status
    conv.status = new_status
    conv.resolved_at = _utcnow() if new_status == "resolved" else None

    db.add(
        AuditLog(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="conversation.status_updated",
            entity_type="conversation",
            entity_id=str(conv.id),
            details={"old_status": old_status, "new_status": new_status},
        )
    )
    db.commit()
    db.refresh(conv)
    return conv


def update_conversation_read(
    db: Session,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    unread: bool,
) -> Conversation:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
        )
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    conv.unread_count = max(1, conv.unread_count) if unread else 0
    db.commit()
    db.refresh(conv)
    return conv


def assign_conversation(
    db: Session,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    assigned_user_id: uuid.UUID | None,
    actor_user_id: uuid.UUID,
) -> Conversation:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
        )
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    if assigned_user_id is not None:
        member = db.scalar(
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.user_id == assigned_user_id,
                OrganizationMember.is_active.is_(True),
            )
        )
        if not member:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Assigned user is not an active member of this organization",
            )

    conv.assigned_user_id = assigned_user_id
    db.add(
        ConversationAssignment(
            organization_id=org_id,
            conversation_id=conv.id,
            assigned_to_user_id=assigned_user_id,
            assigned_by_user_id=actor_user_id,
        )
    )
    db.commit()
    db.refresh(conv)
    return conv


def add_internal_note(
    db: Session,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    author: User,
    content: str,
) -> InternalNoteOut:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
        )
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    note = InternalNote(
        organization_id=org_id,
        conversation_id=conv.id,
        author_user_id=author.id,
        content=content.strip(),
    )
    db.add(note)
    db.commit()
    db.refresh(note)

    return InternalNoteOut(
        id=note.id,
        conversation_id=note.conversation_id,
        author_user_id=note.author_user_id,
        author_name=author.full_name,
        content=note.content,
        created_at=note.created_at,
    )


def add_tag_to_conversation(
    db: Session,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    name: str,
    color: str,
) -> TagOut:
    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
        )
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    clean_name = name.strip()
    tag = db.scalar(
        select(Tag).where(Tag.organization_id == org_id, Tag.name == clean_name)
    )
    if not tag:
        tag = Tag(organization_id=org_id, name=clean_name, color=color)
        db.add(tag)
        db.flush()

    existing_link = db.scalar(
        select(ConversationTag).where(
            ConversationTag.conversation_id == conv.id,
            ConversationTag.tag_id == tag.id,
        )
    )
    if not existing_link:
        db.add(
            ConversationTag(
                organization_id=org_id,
                conversation_id=conv.id,
                tag_id=tag.id,
            )
        )
    db.commit()
    return TagOut(id=tag.id, name=tag.name, color=tag.color)


def remove_tag_from_conversation(
    db: Session,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    tag_id: uuid.UUID,
) -> None:
    link = db.scalar(
        select(ConversationTag).where(
            ConversationTag.organization_id == org_id,
            ConversationTag.conversation_id == conversation_id,
            ConversationTag.tag_id == tag_id,
        )
    )
    if link:
        db.delete(link)
        db.commit()


def update_message_status(
    db: Session,
    org_id: uuid.UUID,
    message_id: uuid.UUID,
    new_status: str,
) -> Message:
    msg = db.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.organization_id == org_id,
        )
    )
    if not msg:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Message not found",
        )

    now = _utcnow()
    msg.status = new_status
    db.add(
        MessageStatus(
            organization_id=org_id,
            message_id=msg.id,
            status=new_status,
            recorded_at=now,
        )
    )
    db.commit()
    db.refresh(msg)
    return msg


def seed_demo_inbox(
    db: Session,
    org_id: uuid.UUID,
    actor: User,
) -> SeedDemoResponse:
    existing_count = db.scalar(
        select(func.count(Conversation.id)).where(Conversation.organization_id == org_id)
    ) or 0
    if existing_count > 0:
        return SeedDemoResponse(seeded=False, conversations_created=0, messages_created=0)

    channels = ensure_mock_channels(db, org_id)
    now = _utcnow()

    demo_threads = [
        (
            "whatsapp",
            "Priya Sharma",
            "wa_919876543210",
            "+91 98765 43210",
            "priya.sharma@example.com",
            "open",
            2,
            ["VIP", "Order Inquiry"],
            [
                ("inbound", "Hi! I placed order #OD-4821 yesterday. Can you confirm when it ships?", 45),
                ("outbound", "Hello Priya! Let me check your order status right away.", 40),
                ("inbound", "Thanks! Also, can I change the delivery address to my office?", 12),
            ],
            "Customer is a repeat buyer; prioritize address update before dispatch.",
        ),
        (
            "instagram",
            "Marcus Vance",
            "ig_user_88412",
            "@marcus.vance",
            None,
            "open",
            1,
            ["Pre-Sales"],
            [
                ("inbound", "Hey! Saw your story about the summer linen collection. Do you ship internationally?", 28),
            ],
            None,
        ),
        (
            "whatsapp",
            "Elena Rostova",
            "wa_447700900123",
            "+44 7700 900123",
            "elena.r@example.com",
            "pending",
            0,
            ["Billing"],
            [
                ("inbound", "Hi team, I need a VAT invoice for last month's subscription.", 180),
                ("outbound", "Hi Elena, I've requested the PDF invoice from accounting and will send it shortly.", 165),
            ],
            "Waiting on finance team to upload VAT PDF.",
        ),
        (
            "instagram",
            "Liam Chen",
            "ig_user_55109",
            "@liamchen.design",
            None,
            "resolved",
            0,
            ["Resolved"],
            [
                ("inbound", "Is the matte black desk lamp back in stock?", 600),
                ("outbound", "Yes Liam! It was restocked this morning. Here's our store link.", 585),
                ("inbound", "Awesome, just ordered one. Thank you!", 570),
            ],
            None,
        ),
        (
            "whatsapp",
            "Sofia Alvarez",
            "wa_14155550199",
            "+1 415 555 0199",
            "sofia.a@example.com",
            "open",
            1,
            ["Support"],
            [
                ("inbound", "My tracking link says 'Label Created' for 3 days. Is everything okay?", 5),
            ],
            None,
        ),
    ]

    convs_created = 0
    msgs_created = 0

    for platform, name, ext_uid, handle, email, conv_status, unread, tag_names, msgs, note_text in demo_threads:
        channel = channels[platform]
        last_ts = now - timedelta(minutes=msgs[-1][2])
        customer = Customer(
            organization_id=org_id,
            display_name=name,
            phone=handle if platform == "whatsapp" else None,
            email=email,
            last_interaction_at=last_ts,
        )
        db.add(customer)
        db.flush()

        db.add(
            CustomerIdentity(
                organization_id=org_id,
                customer_id=customer.id,
                platform=platform,
                platform_user_id=ext_uid,
                platform_username=handle,
                platform_display_name=name,
            )
        )

        conv = Conversation(
            organization_id=org_id,
            channel_id=channel.id,
            customer_id=customer.id,
            assigned_user_id=actor.id if conv_status != "open" else None,
            status=conv_status,
            unread_count=unread,
            last_message_preview=msgs[-1][1][:500],
            last_message_at=last_ts,
            resolved_at=last_ts if conv_status == "resolved" else None,
        )
        db.add(conv)
        db.flush()
        convs_created += 1

        for direction, text, mins_ago in msgs:
            sent_ts = now - timedelta(minutes=mins_ago)
            db.add(
                Message(
                    organization_id=org_id,
                    conversation_id=conv.id,
                    channel_id=channel.id,
                    sender_user_id=actor.id if direction == "outbound" else None,
                    platform_message_id=f"mock_seed_{uuid.uuid4().hex[:14]}",
                    direction=direction,
                    message_type="text",
                    content=text,
                    status="delivered" if direction == "outbound" else "received",
                    is_mock=True,
                    sent_at=sent_ts,
                )
            )
            msgs_created += 1

        for tname in tag_names:
            tag = db.scalar(select(Tag).where(Tag.organization_id == org_id, Tag.name == tname))
            if not tag:
                tag = Tag(organization_id=org_id, name=tname, color="#6366f1")
                db.add(tag)
                db.flush()
            db.add(ConversationTag(organization_id=org_id, conversation_id=conv.id, tag_id=tag.id))

        if note_text:
            db.add(
                InternalNote(
                    organization_id=org_id,
                    conversation_id=conv.id,
                    author_user_id=actor.id,
                    content=note_text,
                )
            )

    db.commit()
    return SeedDemoResponse(
        seeded=True,
        conversations_created=convs_created,
        messages_created=msgs_created,
    )


async def react_to_message(
    db: Session,
    org_id: uuid.UUID,
    message_id: uuid.UUID,
    action: str,
    reaction: str | None = None,
    emoji: str | None = None,
) -> tuple[uuid.UUID, list[MessageReactionOut]]:
    """Sends an owner-side Instagram reaction (react/unreact) and persists it on success."""
    from app.integrations.instagram.adapter import (
        InstagramMessagingAdapter,
        MockInstagramAdapter,
        resolve_meta_outbound_reaction,
    )

    msg = db.scalar(
        select(Message).where(
            Message.id == message_id,
            Message.organization_id == org_id,
        )
    )
    if not msg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")
    if msg.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot react to a deleted message.",
        )

    channel = db.scalar(
        select(Channel).where(
            Channel.id == msg.channel_id,
            Channel.organization_id == org_id,
        )
    )
    if not channel or channel.platform != "instagram":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Owner reactions are currently supported for Instagram only.",
        )

    conv = db.scalar(
        select(Conversation).where(
            Conversation.id == msg.conversation_id,
            Conversation.organization_id == org_id,
        )
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    identity = db.scalar(
        select(CustomerIdentity).where(
            CustomerIdentity.organization_id == org_id,
            CustomerIdentity.customer_id == conv.customer_id,
            CustomerIdentity.platform == "instagram",
        )
    )

    cred = db.scalar(
        select(ChannelCredential).where(
            ChannelCredential.organization_id == org_id,
            ChannelCredential.platform == "instagram",
        )
    )

    settings = get_settings()
    if action == "react":
        resolved = resolve_meta_outbound_reaction(reaction, emoji)
        if not resolved:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported Instagram outbound reaction. Meta Send API currently supports 'love' (❤️) only.",
            )
        reaction_name, resolved_emoji = resolved
    else:
        reaction_name, resolved_emoji = "love", "❤️"

    if settings.integration_mode == "real":
        if not msg.platform_message_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Message does not have a valid Instagram platform message ID.",
            )
        if not identity or not identity.platform_user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Customer does not have an Instagram-scoped user ID.",
            )
        if not cred or not cred.encrypted_access_token:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Instagram access token is not configured for this organization.",
            )
        access_token = decrypt_secret(cred.encrypted_access_token)
        account_id = cred.instagram_account_id or channel.external_account_id
        adapter = InstagramMessagingAdapter()
        send_res = await adapter.send_reaction(
            recipient_platform_id=identity.platform_user_id,
            platform_message_id=msg.platform_message_id,
            action=action,
            reaction=reaction_name if action == "react" else None,
            access_token=access_token,
            account_id=account_id,
        )
        if not send_res.success:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=send_res.error_message or "Instagram rejected the reaction request.",
            )
        reactor_id = account_id or "owner"
    else:
        mock_adapter = MockInstagramAdapter()
        await mock_adapter.send_reaction(
            recipient_platform_id=identity.platform_user_id if identity else "mock_user",
            platform_message_id=msg.platform_message_id or str(msg.id),
            action=action,
            reaction=reaction_name if action == "react" else None,
        )
        reactor_id = (
            (cred.instagram_account_id if cred and cred.instagram_account_id else None)
            or channel.external_account_id
            or "owner"
        )

    existing_row = db.scalar(
        select(MessageReaction).where(
            MessageReaction.organization_id == org_id,
            MessageReaction.message_id == msg.id,
            MessageReaction.reactor_platform_id == reactor_id,
        )
    )
    if action == "react":
        if existing_row:
            existing_row.reaction = reaction_name
            existing_row.emoji = resolved_emoji
        else:
            db.add(
                MessageReaction(
                    organization_id=org_id,
                    message_id=msg.id,
                    reactor_platform_id=reactor_id,
                    reaction=reaction_name,
                    emoji=resolved_emoji,
                )
            )
    elif action == "unreact" and existing_row:
        db.delete(existing_row)

    db.commit()

    rows = db.scalars(
        select(MessageReaction)
        .where(
            MessageReaction.organization_id == org_id,
            MessageReaction.message_id == msg.id,
        )
        .order_by(MessageReaction.created_at.asc())
    ).all()

    return (
        msg.conversation_id,
        [
            MessageReactionOut(
                id=r.id,
                reactor_platform_id=r.reactor_platform_id,
                reaction=r.reaction,
                emoji=r.emoji,
            )
            for r in rows
        ],
    )
