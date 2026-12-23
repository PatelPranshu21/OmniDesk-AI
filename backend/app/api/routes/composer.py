import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_org_membership
from app.core.database import get_db
from app.models.composer import MessageTemplate, QuickReply
from app.models.organization import OrganizationMember

router = APIRouter(prefix="/organizations/{org_id}", tags=["Composer"])


class QuickReplyCreate(BaseModel):
    shortcut: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=1, max_length=4000)


class QuickReplyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    shortcut: str
    title: str
    content: str
    created_at: datetime


class MessageTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="general", min_length=1, max_length=64)
    content: str = Field(..., min_length=1, max_length=4000)


class MessageTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    category: str
    content: str
    created_at: datetime


@router.get("/quick-replies", response_model=list[QuickReplyOut])
def list_quick_replies(
    org_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> list[QuickReplyOut]:
    rows = db.scalars(
        select(QuickReply)
        .where(QuickReply.organization_id == org_id)
        .order_by(QuickReply.created_at.asc())
    ).all()

    if not rows:
        defaults = [
            QuickReply(
                organization_id=org_id,
                shortcut="/hello",
                title="Warm Greeting",
                content="Hi! Thanks for reaching out. How can we help you today?",
            ),
            QuickReply(
                organization_id=org_id,
                shortcut="/checking",
                title="Checking Order",
                content="Let me check your order details right away and get back to you shortly.",
            ),
            QuickReply(
                organization_id=org_id,
                shortcut="/thanks",
                title="Thank You",
                content="Thank you for contacting us! Please let us know if you need anything else.",
            ),
        ]
        db.add_all(defaults)
        db.commit()
        rows = defaults

    return [QuickReplyOut.model_validate(r) for r in rows]


@router.post("/quick-replies", response_model=QuickReplyOut, status_code=status.HTTP_201_CREATED)
def create_quick_reply(
    org_id: uuid.UUID,
    payload: QuickReplyCreate,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> QuickReplyOut:
    item = QuickReply(
        organization_id=org_id,
        shortcut=payload.shortcut.strip(),
        title=payload.title.strip(),
        content=payload.content.strip(),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return QuickReplyOut.model_validate(item)


@router.patch("/quick-replies/{reply_id}", response_model=QuickReplyOut)
def update_quick_reply(
    org_id: uuid.UUID,
    reply_id: uuid.UUID,
    payload: QuickReplyCreate,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> QuickReplyOut:
    item = db.scalar(
        select(QuickReply).where(
            QuickReply.id == reply_id,
            QuickReply.organization_id == org_id,
        )
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quick reply not found")
    item.shortcut = payload.shortcut.strip()
    item.title = payload.title.strip()
    item.content = payload.content.strip()
    db.commit()
    db.refresh(item)
    return QuickReplyOut.model_validate(item)


@router.delete("/quick-replies/{reply_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quick_reply(
    org_id: uuid.UUID,
    reply_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> None:
    item = db.scalar(
        select(QuickReply).where(
            QuickReply.id == reply_id,
            QuickReply.organization_id == org_id,
        )
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quick reply not found")
    db.delete(item)
    db.commit()


@router.get("/templates", response_model=list[MessageTemplateOut])
def list_templates(
    org_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> list[MessageTemplateOut]:
    rows = db.scalars(
        select(MessageTemplate)
        .where(MessageTemplate.organization_id == org_id)
        .order_by(MessageTemplate.created_at.asc())
    ).all()

    if not rows:
        defaults = [
            MessageTemplate(
                organization_id=org_id,
                name="Order Shipped Update",
                category="shipping",
                content="Good news! Your order has been dispatched and is on its way. Reply here if you need your tracking link.",
            ),
            MessageTemplate(
                organization_id=org_id,
                name="Business Hours Notice",
                category="support",
                content="Thanks for your message! Our support hours are Mon–Fri, 9:00 AM – 6:00 PM. We will reply as soon as we are back.",
            ),
            MessageTemplate(
                organization_id=org_id,
                name="Invoice Confirmation",
                category="billing",
                content="Your payment has been received and your invoice is ready. Let us know if you need a PDF copy.",
            ),
        ]
        db.add_all(defaults)
        db.commit()
        rows = defaults

    return [MessageTemplateOut.model_validate(r) for r in rows]


@router.post("/templates", response_model=MessageTemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(
    org_id: uuid.UUID,
    payload: MessageTemplateCreate,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> MessageTemplateOut:
    item = MessageTemplate(
        organization_id=org_id,
        name=payload.name.strip(),
        category=payload.category.strip().lower(),
        content=payload.content.strip(),
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return MessageTemplateOut.model_validate(item)


@router.patch("/templates/{template_id}", response_model=MessageTemplateOut)
def update_template(
    org_id: uuid.UUID,
    template_id: uuid.UUID,
    payload: MessageTemplateCreate,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> MessageTemplateOut:
    item = db.scalar(
        select(MessageTemplate).where(
            MessageTemplate.id == template_id,
            MessageTemplate.organization_id == org_id,
        )
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    item.name = payload.name.strip()
    item.category = payload.category.strip().lower()
    item.content = payload.content.strip()
    db.commit()
    db.refresh(item)
    return MessageTemplateOut.model_validate(item)


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_template(
    org_id: uuid.UUID,
    template_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> None:
    item = db.scalar(
        select(MessageTemplate).where(
            MessageTemplate.id == template_id,
            MessageTemplate.organization_id == org_id,
        )
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    db.delete(item)
    db.commit()
