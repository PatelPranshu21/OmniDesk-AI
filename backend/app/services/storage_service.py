import os
import re
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.message import Attachment, Message

ALLOWED_MIME_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
    "text/plain": ".txt",
}


def _safe_filename(name: str) -> str:
    base = os.path.basename(name or "attachment")
    return re.sub(r"[^A-Za-z0-9._-]+", "_", base)[:200] or "attachment"


async def save_message_attachment(
    db: Session,
    org_id: uuid.UUID,
    message_id: uuid.UUID,
    file: UploadFile,
) -> Attachment:
    msg = db.scalar(
        select(Message).where(Message.id == message_id, Message.organization_id == org_id)
    )
    if not msg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found")

    mime = (file.content_type or "").lower()
    if mime not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type '{mime}'. Allowed: PNG, JPEG, WEBP, PDF, TXT.",
        )

    content = await file.read()
    settings = get_settings()
    if len(content) > settings.max_attachment_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Attachment exceeds maximum allowed size (5 MB).",
        )

    org_dir = Path(settings.attachments_dir) / str(org_id)
    org_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{ALLOWED_MIME_TYPES[mime]}"
    file_path = org_dir / stored_name
    file_path.write_bytes(content)

    attachment = Attachment(
        organization_id=org_id,
        message_id=msg.id,
        file_name=_safe_filename(file.filename or stored_name),
        mime_type=mime,
        file_size_bytes=len(content),
        storage_url=str(file_path),
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    return attachment


def get_attachment_for_org(
    db: Session,
    org_id: uuid.UUID,
    attachment_id: uuid.UUID,
) -> Attachment:
    att = db.scalar(
        select(Attachment).where(
            Attachment.id == attachment_id,
            Attachment.organization_id == org_id,
        )
    )
    if not att:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found")
    return att
