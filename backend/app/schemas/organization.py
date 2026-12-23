import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

OrgRole = Literal["owner", "admin", "agent"]


class OrganizationCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=255)
    slug: str | None = Field(default=None, min_length=2, max_length=120)
    timezone: str = Field(default="UTC", max_length=64)


class OrganizationResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    is_active: bool
    role: str
    created_at: datetime


class MemberAddRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=320)
    role: OrgRole = "agent"


class MemberRoleUpdateRequest(BaseModel):
    role: OrgRole


class OrganizationMemberResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime
