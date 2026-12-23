import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.channel import Channel
from app.models.conversation import Conversation
from app.models.customer import Customer, CustomerIdentity
from app.models.tag import ConversationTag, Tag
from app.schemas.crm import (
    CustomerConversationItemOut,
    CustomerDetailOut,
    CustomerListItemOut,
    CustomerUpdateRequest,
    PaginatedCustomersOut,
)
from app.schemas.inbox import CustomerIdentityOut, TagOut


def _load_customer_metadata(
    db: Session,
    org_id: uuid.UUID,
    customer_ids: list[uuid.UUID],
) -> tuple[
    dict[uuid.UUID, list[CustomerIdentityOut]],
    dict[uuid.UUID, int],
    dict[uuid.UUID, list[TagOut]],
]:
    if not customer_ids:
        return {}, {}, {}

    identities_map: dict[uuid.UUID, list[CustomerIdentityOut]] = {}
    for ident in db.scalars(
        select(CustomerIdentity).where(
            CustomerIdentity.organization_id == org_id,
            CustomerIdentity.customer_id.in_(customer_ids),
        )
    ).all():
        identities_map.setdefault(ident.customer_id, []).append(
            CustomerIdentityOut(
                id=ident.id,
                platform=ident.platform,
                platform_user_id=ident.platform_user_id,
                platform_username=ident.platform_username,
                platform_display_name=ident.platform_display_name,
            )
        )

    conv_counts: dict[uuid.UUID, int] = dict(
        db.execute(
            select(Conversation.customer_id, func.count(Conversation.id))
            .where(
                Conversation.organization_id == org_id,
                Conversation.customer_id.in_(customer_ids),
            )
            .group_by(Conversation.customer_id)
        ).all()
    )

    tags_map: dict[uuid.UUID, list[TagOut]] = {}
    seen_tags: set[tuple[uuid.UUID, uuid.UUID]] = set()
    tag_rows = db.execute(
        select(Conversation.customer_id, Tag)
        .join(ConversationTag, ConversationTag.conversation_id == Conversation.id)
        .join(Tag, Tag.id == ConversationTag.tag_id)
        .where(
            Conversation.organization_id == org_id,
            Conversation.customer_id.in_(customer_ids),
        )
    ).all()
    for cid, tag in tag_rows:
        if (cid, tag.id) not in seen_tags:
            seen_tags.add((cid, tag.id))
            tags_map.setdefault(cid, []).append(TagOut(id=tag.id, name=tag.name, color=tag.color))

    return identities_map, conv_counts, tags_map


def list_customers(
    db: Session,
    org_id: uuid.UUID,
    search: str | None = None,
    platform: str | None = None,
    tag_name: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> PaginatedCustomersOut:
    stmt = select(Customer).where(Customer.organization_id == org_id)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.display_name.ilike(pattern),
                Customer.email.ilike(pattern),
                Customer.phone.ilike(pattern),
            )
        )

    if platform in ("whatsapp", "instagram"):
        stmt = stmt.where(
            Customer.id.in_(
                select(CustomerIdentity.customer_id).where(
                    CustomerIdentity.organization_id == org_id,
                    CustomerIdentity.platform == platform,
                )
            )
        )

    if tag_name and tag_name.strip():
        stmt = stmt.where(
            Customer.id.in_(
                select(Conversation.customer_id)
                .join(ConversationTag, ConversationTag.conversation_id == Conversation.id)
                .join(Tag, Tag.id == ConversationTag.tag_id)
                .where(
                    Conversation.organization_id == org_id,
                    Tag.name.ilike(tag_name.strip()),
                )
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    customers = db.scalars(
        stmt.order_by(Customer.last_interaction_at.desc().nullslast(), Customer.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    cids = [c.id for c in customers]
    identities_map, conv_counts, tags_map = _load_customer_metadata(db, org_id, cids)

    items = [
        CustomerListItemOut(
            id=c.id,
            display_name=c.display_name,
            email=c.email,
            phone=c.phone,
            identities=identities_map.get(c.id, []),
            tags=tags_map.get(c.id, []),
            conversation_count=conv_counts.get(c.id, 0),
            last_interaction_at=c.last_interaction_at,
            created_at=c.created_at,
        )
        for c in customers
    ]
    return PaginatedCustomersOut(items=items, total=total, limit=limit, offset=offset)


def get_customer_detail(
    db: Session,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> CustomerDetailOut:
    customer = db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == org_id)
    )
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    identities_map, conv_counts, tags_map = _load_customer_metadata(db, org_id, [customer.id])

    conv_rows = db.execute(
        select(Conversation, Channel)
        .join(Channel, Channel.id == Conversation.channel_id)
        .where(
            Conversation.organization_id == org_id,
            Conversation.customer_id == customer.id,
        )
        .order_by(Conversation.last_message_at.desc().nullslast())
    ).all()

    conversations = [
        CustomerConversationItemOut(
            id=conv.id,
            platform=ch.platform,
            status=conv.status,
            unread_count=conv.unread_count,
            last_message_preview=conv.last_message_preview,
            last_message_at=conv.last_message_at,
            created_at=conv.created_at,
        )
        for conv, ch in conv_rows
    ]

    return CustomerDetailOut(
        customer=CustomerListItemOut(
            id=customer.id,
            display_name=customer.display_name,
            email=customer.email,
            phone=customer.phone,
            identities=identities_map.get(customer.id, []),
            tags=tags_map.get(customer.id, []),
            conversation_count=conv_counts.get(customer.id, 0),
            last_interaction_at=customer.last_interaction_at,
            created_at=customer.created_at,
        ),
        conversations=conversations,
    )


def update_customer(
    db: Session,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    payload: CustomerUpdateRequest,
) -> CustomerDetailOut:
    customer = db.scalar(
        select(Customer).where(Customer.id == customer_id, Customer.organization_id == org_id)
    )
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    if payload.display_name is not None:
        customer.display_name = payload.display_name.strip()
    if payload.email is not None:
        customer.email = payload.email.strip() or None
    if payload.phone is not None:
        customer.phone = payload.phone.strip() or None

    db.commit()
    return get_customer_detail(db, org_id, customer_id)
