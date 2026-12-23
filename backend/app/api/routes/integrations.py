import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from urllib.parse import urlencode

from app.api.deps import get_org_membership, require_org_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.models.organization import OrganizationMember
from app.schemas.integration import IntegrationConfigUpdateRequest, IntegrationStatusOut
from app.services import instagram_oauth_service, integration_service

router = APIRouter(prefix="/organizations/{org_id}/integrations", tags=["Integrations"])
oauth_callback_router = APIRouter(prefix="/integrations", tags=["Integrations OAuth"])


@router.get("", response_model=list[IntegrationStatusOut])
def list_integrations(
    org_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> list[IntegrationStatusOut]:
    return integration_service.list_integrations(db=db, org_id=org_id)


@router.get("/instagram/oauth/start")
def start_instagram_oauth(
    org_id: uuid.UUID,
    membership: OrganizationMember = Depends(require_org_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    result = instagram_oauth_service.create_instagram_oauth_url(
        db=db,
        org_id=org_id,
        user_id=membership.user_id,
    )
    return {"authorization_url": result["authorization_url"]}


@oauth_callback_router.get("/instagram/oauth/callback")
async def instagram_oauth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    error_description: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    frontend_base = get_settings().frontend_app_url.rstrip("/")

    if error:
        qs = urlencode({"instagram": "cancelled", "reason": error_description or error})
        return RedirectResponse(url=f"{frontend_base}/integrations?{qs}", status_code=302)

    if not state or not code:
        raise HTTPException(status_code=400, detail="Missing required OAuth state or code parameter.")

    cred = await instagram_oauth_service.complete_instagram_oauth_callback(
        db=db,
        state_token=state,
        code=code,
    )
    qs = urlencode(
        {
            "instagram": "connected",
            "username": cred.instagram_username or "",
        }
    )
    return RedirectResponse(url=f"{frontend_base}/integrations?{qs}", status_code=302)


@router.put("/{platform}", response_model=IntegrationStatusOut)
def update_integration_config(
    org_id: uuid.UUID,
    platform: str,
    payload: IntegrationConfigUpdateRequest,
    membership: OrganizationMember = Depends(require_org_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> IntegrationStatusOut:
    return integration_service.update_integration_config(
        db=db,
        org_id=org_id,
        platform=platform,
        payload=payload,
        actor_user_id=membership.user_id,
    )


@router.post("/{platform}/disconnect", response_model=IntegrationStatusOut)
def disconnect_integration(
    org_id: uuid.UUID,
    platform: str,
    membership: OrganizationMember = Depends(require_org_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> IntegrationStatusOut:
    return integration_service.disconnect_integration(
        db=db,
        org_id=org_id,
        platform=platform,
        actor_user_id=membership.user_id,
    )
