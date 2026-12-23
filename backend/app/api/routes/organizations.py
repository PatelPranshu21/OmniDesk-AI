import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_org_membership, require_org_roles
from app.core.database import get_db
from app.models.organization import OrganizationMember
from app.models.user import User
from app.schemas.organization import (
    MemberAddRequest,
    MemberRoleUpdateRequest,
    OrganizationCreateRequest,
    OrganizationMemberResponse,
    OrganizationResponse,
)
from app.services import organization_service

router = APIRouter(prefix="/organizations", tags=["Organizations"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    return organization_service.create_organization(
        db=db,
        user=current_user,
        name=payload.name,
        slug=payload.slug,
        timezone=payload.timezone,
        ip_address=_client_ip(request),
    )


@router.get("", response_model=list[OrganizationResponse])
def list_organizations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrganizationResponse]:
    return organization_service.list_organizations_for_user(db, current_user.id)


@router.get("/{org_id}", response_model=OrganizationResponse)
def get_organization(
    org_id: uuid.UUID,
    membership: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    return organization_service.get_organization_detail(db, org_id, membership)


@router.get("/{org_id}/members", response_model=list[OrganizationMemberResponse])
def list_organization_members(
    org_id: uuid.UUID,
    _: OrganizationMember = Depends(get_org_membership),
    db: Session = Depends(get_db),
) -> list[OrganizationMemberResponse]:
    return organization_service.list_members(db, org_id)


@router.post(
    "/{org_id}/members",
    response_model=OrganizationMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_organization_member(
    org_id: uuid.UUID,
    payload: MemberAddRequest,
    request: Request,
    membership: OrganizationMember = Depends(require_org_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> OrganizationMemberResponse:
    return organization_service.add_member(
        db=db,
        org_id=org_id,
        email=payload.email,
        role=payload.role,
        actor_user_id=membership.user_id,
        ip_address=_client_ip(request),
    )


@router.patch(
    "/{org_id}/members/{member_id}",
    response_model=OrganizationMemberResponse,
)
def update_organization_member_role(
    org_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: MemberRoleUpdateRequest,
    request: Request,
    membership: OrganizationMember = Depends(require_org_roles("owner")),
    db: Session = Depends(get_db),
) -> OrganizationMemberResponse:
    return organization_service.update_member_role(
        db=db,
        org_id=org_id,
        member_id=member_id,
        new_role=payload.role,
        actor_user_id=membership.user_id,
        ip_address=_client_ip(request),
    )


@router.delete(
    "/{org_id}/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_organization_member(
    org_id: uuid.UUID,
    member_id: uuid.UUID,
    request: Request,
    membership: OrganizationMember = Depends(require_org_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    organization_service.remove_member(
        db=db,
        org_id=org_id,
        member_id=member_id,
        actor_user_id=membership.user_id,
        ip_address=_client_ip(request),
    )
