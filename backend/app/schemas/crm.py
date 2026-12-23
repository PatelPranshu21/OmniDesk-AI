import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.inbox import CustomerIdentityOut, TagOut


class CustomerConversationItemOut(BaseModel):
    id: uuid.UUID
    platform: str
    status: str
    unread_count: int
    last_message_preview: str | None = None
    last_message_at: datetime | None = None
    created_at: datetime


class CustomerListItemOut(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str | None = None
    phone: str | None = None
    identities: list[CustomerIdentityOut] = []
    tags: list[TagOut] = []
    conversation_count: int = 0
    last_interaction_at: datetime | None = None
    created_at: datetime


class PaginatedCustomersOut(BaseModel):
    items: list[CustomerListItemOut]
    total: int
    limit: int
    offset: int


class CustomerDetailOut(BaseModel):
    customer: CustomerListItemOut
    conversations: list[CustomerConversationItemOut]


class CustomerUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=320)
    phone: str | None = Field(default=None, max_length=64)
