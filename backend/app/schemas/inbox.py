import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ConversationStatus = Literal["open", "pending", "resolved"]
ChannelPlatform = Literal["whatsapp", "instagram"]
DeliveryStatus = Literal["sent", "delivered", "read", "failed"]


class CustomerIdentityOut(BaseModel):
    id: uuid.UUID
    platform: str
    platform_user_id: str
    platform_username: str | None = None
    platform_display_name: str | None = None


class CustomerOut(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str | None = None
    phone: str | None = None
    avatar_url: str | None = None
    last_interaction_at: datetime | None = None
    created_at: datetime
    identities: list[CustomerIdentityOut] = []


class TagOut(BaseModel):
    id: uuid.UUID
    name: str
    color: str


class InternalNoteOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    author_user_id: uuid.UUID | None = None
    author_name: str | None = None
    content: str
    created_at: datetime


class AttachmentOut(BaseModel):
    id: uuid.UUID
    file_name: str
    mime_type: str
    file_size_bytes: int


class MessageReactionOut(BaseModel):
    id: uuid.UUID
    reactor_platform_id: str
    reaction: str
    emoji: str


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    channel_id: uuid.UUID
    sender_user_id: uuid.UUID | None = None
    sender_name: str | None = None
    platform_message_id: str | None = None
    direction: str
    message_type: str
    content: str
    status: str
    is_mock: bool
    is_edited: bool = False
    edited_at: datetime | None = None
    is_deleted: bool = False
    deleted_at: datetime | None = None
    story_mention_url: str | None = None
    sent_at: datetime
    created_at: datetime
    attachments: list[AttachmentOut] = []
    reactions: list[MessageReactionOut] = []


class ConversationSummaryOut(BaseModel):
    id: uuid.UUID
    channel_id: uuid.UUID
    platform: str
    channel_mode: str
    customer_id: uuid.UUID
    customer_name: str
    customer_handle: str | None = None
    customer_avatar_url: str | None = None
    assigned_user_id: uuid.UUID | None = None
    assigned_user_name: str | None = None
    status: str
    unread_count: int
    last_message_preview: str | None = None
    last_message_at: datetime | None = None
    tags: list[TagOut] = []
    created_at: datetime


class ConversationDetailOut(BaseModel):
    conversation: ConversationSummaryOut
    customer: CustomerOut
    messages: list[MessageOut]
    notes: list[InternalNoteOut]


class PaginatedConversationsOut(BaseModel):
    items: list[ConversationSummaryOut]
    total: int
    limit: int
    offset: int


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class SimulateInboundRequest(BaseModel):
    platform: ChannelPlatform
    customer_name: str = Field(..., min_length=1, max_length=255)
    platform_user_id: str = Field(..., min_length=1, max_length=255)
    platform_username: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=320)
    content: str = Field(..., min_length=1, max_length=4000)
    platform_message_id: str | None = Field(default=None, max_length=255)
    message_type: str = Field(default="text", max_length=32)
    story_mention_url: str | None = None


class UpdateConversationStatusRequest(BaseModel):
    status: ConversationStatus


class UpdateConversationReadRequest(BaseModel):
    unread: bool


class AssignConversationRequest(BaseModel):
    assigned_user_id: uuid.UUID | None = None


class CreateNoteRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class AddTagRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    color: str = Field(default="#6366f1", max_length=32)


class SeedDemoResponse(BaseModel):
    seeded: bool
    conversations_created: int
    messages_created: int


class UpdateMessageStatusRequest(BaseModel):
    status: DeliveryStatus


class ReactToMessageRequest(BaseModel):
    action: Literal["react", "unreact"]
    reaction: str | None = Field(default=None, max_length=64)
    emoji: str | None = Field(default=None, max_length=32)
