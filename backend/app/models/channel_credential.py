import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ChannelCredential(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "channel_credentials"
    __table_args__ = (
        UniqueConstraint("organization_id", "platform", name="uq_channel_cred_org_platform"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    platform: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    meta_app_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    business_account_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    phone_number_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    instagram_account_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    instagram_username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Encrypted at rest; NEVER returned to the frontend
    encrypted_access_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    encrypted_app_secret: Mapped[str | None] = mapped_column(Text, nullable=True)
    encrypted_webhook_verify_token: Mapped[str | None] = mapped_column(Text, nullable=True)
