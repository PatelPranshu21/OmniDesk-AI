from datetime import datetime

from pydantic import BaseModel, Field


class IntegrationStatusOut(BaseModel):
    platform: str
    display_name: str
    mode: str  # mock | real
    status: str  # mock_active | configured_not_verified | connected
    meta_app_id: str | None = None
    business_account_id: str | None = None
    phone_number_id: str | None = None
    instagram_account_id: str | None = None
    instagram_username: str | None = None
    token_expires_at: datetime | None = None
    oauth_configured: bool = False
    has_access_token: bool = False
    has_app_secret: bool = False
    has_webhook_verify_token: bool = False
    last_webhook_at: datetime | None = None
    webhook_path: str


class IntegrationConfigUpdateRequest(BaseModel):
    meta_app_id: str | None = Field(default=None, max_length=128)
    business_account_id: str | None = Field(default=None, max_length=128)
    phone_number_id: str | None = Field(default=None, max_length=128)
    instagram_account_id: str | None = Field(default=None, max_length=128)
    access_token: str | None = Field(default=None, max_length=2048)
    app_secret: str | None = Field(default=None, max_length=512)
    webhook_verify_token: str | None = Field(default=None, max_length=512)
