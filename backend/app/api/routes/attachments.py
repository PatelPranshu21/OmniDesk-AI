import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_org_membership
from app.core.database import get_db
from app.models.organization import OrganizationMember
from app.services import storage_service

router = APIRouter(prefix="/organizations/{org_id}", tags=["Attachments"])


@router.post(
    "/messages/{message_id}/attachments",
    status_code=status.HTTP_201_CREATED,
)
async def upload_attachment(
    org_id: uuid.UUID,
    message_id: uuid.UUID,
    file: UploadFile = File(...),
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> dict:
    att = await storage_service.save_message_attachment(
        db=db,
        org_id=org_id,
        message_id=message_id,
        file=file,
    )
    return {
        "id": str(att.id),
        "message_id": str(att.message_id),
        "file_name": att.file_name,
        "mime_type": att.mime_type,
        "file_size_bytes": att.file_size_bytes,
    }


@router.get("/attachments/{attachment_id}")
def download_attachment(
    org_id: uuid.UUID,
    attachment_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> FileResponse:
    att = storage_service.get_attachment_for_org(db=db, org_id=org_id, attachment_id=attachment_id)
    path = Path(att.storage_url)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment file missing")
    return FileResponse(path=path, media_type=att.mime_type, filename=att.file_name)
