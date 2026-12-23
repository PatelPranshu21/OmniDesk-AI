import re
import secrets
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.organization import Organization, OrganizationMember
from app.models.user import User
from app.schemas.organization import OrganizationMemberResponse, OrganizationResponse


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:100] or "workspace"


def create_organization(
    db: Session,
    user: User,
    name: str,
    slug: str | None = None,
    timezone: str = "UTC",
    ip_address: str | None = None,
) -> OrganizationResponse:
    desired_slug = _slugify(slug or name)
    if slug:
        if db.scalar(select(Organization).where(Organization.slug == desired_slug)):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Workspace slug is already taken",
            )
    else:
        if db.scalar(select(Organization).where(Organization.slug == desired_slug)):
            desired_slug = f"{desired_slug[:90]}-{secrets.token_hex(3)}"

    org = Organization(
        name=name.strip(),
        slug=desired_slug,
        timezone=timezone.strip() or "UTC",
        is_active=True,
    )
    db.add(org)
    db.flush()

    membership = OrganizationMember(
        organization_id=org.id,
        user_id=user.id,
        role="owner",
        is_active=True,
    )
    db.add(membership)
    db.add(
        AuditLog(
            organization_id=org.id,
            actor_user_id=user.id,
            action="organization.created",
            entity_type="organization",
            entity_id=str(org.id),
            details={"name": org.name, "slug": org.slug},
            ip_address=ip_address,
        )
    )
    db.commit()
    db.refresh(org)

    return OrganizationResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        timezone=org.timezone,
        is_active=org.is_active,
        role="owner",
        created_at=org.created_at,
    )


def list_organizations_for_user(db: Session, user_id: uuid.UUID) -> list[OrganizationResponse]:
    rows = db.execute(
        select(Organization, OrganizationMember.role)
        .join(OrganizationMember, OrganizationMember.organization_id == Organization.id)
        .where(
            OrganizationMember.user_id == user_id,
            OrganizationMember.is_active.is_(True),
            Organization.is_active.is_(True),
        )
        .order_by(Organization.created_at.asc())
    ).all()

    return [
        OrganizationResponse(
            id=org.id,
            name=org.name,
            slug=org.slug,
            timezone=org.timezone,
            is_active=org.is_active,
            role=role,
            created_at=org.created_at,
        )
        for org, role in rows
    ]


def get_organization_detail(
    db: Session,
    org_id: uuid.UUID,
    membership: OrganizationMember,
) -> OrganizationResponse:
    org = db.get(Organization, org_id)
    if not org or not org.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found",
        )
    return OrganizationResponse(
        id=org.id,
        name=org.name,
        slug=org.slug,
        timezone=org.timezone,
        is_active=org.is_active,
        role=membership.role,
        created_at=org.created_at,
    )


def list_members(db: Session, org_id: uuid.UUID) -> list[OrganizationMemberResponse]:
    rows = db.execute(
        select(OrganizationMember, User)
        .join(User, User.id == OrganizationMember.user_id)
        .where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.is_active.is_(True),
        )
        .order_by(OrganizationMember.created_at.asc())
    ).all()

    return [
        OrganizationMemberResponse(
            id=member.id,
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=member.role,
            is_active=member.is_active,
            created_at=member.created_at,
        )
        for member, user in rows
    ]


def add_member(
    db: Session,
    org_id: uuid.UUID,
    email: str,
    role: str,
    actor_user_id: uuid.UUID,
    ip_address: str | None = None,
) -> OrganizationMemberResponse:
    normalized_email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized_email, User.is_active.is_(True)))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active user found with that email address",
        )

    existing = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user.id,
        )
    )
    if existing and existing.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User is already a member of this organization",
        )

    if existing:
        existing.is_active = True
        existing.role = role
        member = existing
    else:
        member = OrganizationMember(
            organization_id=org_id,
            user_id=user.id,
            role=role,
            is_active=True,
        )
        db.add(member)

    db.flush()
    db.add(
        AuditLog(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="organization.member_added",
            entity_type="organization_member",
            entity_id=str(member.id),
            details={"user_id": str(user.id), "role": role},
            ip_address=ip_address,
        )
    )
    db.commit()
    db.refresh(member)

    return OrganizationMemberResponse(
        id=member.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=member.role,
        is_active=member.is_active,
        created_at=member.created_at,
    )


def update_member_role(
    db: Session,
    org_id: uuid.UUID,
    member_id: uuid.UUID,
    new_role: str,
    actor_user_id: uuid.UUID,
    ip_address: str | None = None,
) -> OrganizationMemberResponse:
    member = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.id == member_id,
            OrganizationMember.organization_id == org_id,
            OrganizationMember.is_active.is_(True),
        )
    )
    if not member:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization member not found",
        )

    if member.role == "owner" and new_role != "owner":
        owner_count = db.scalar(
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.role == "owner",
                OrganizationMember.is_active.is_(True),
            )
        )
        if (owner_count or 0) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot demote the last owner of an organization",
            )

    old_role = member.role
    member.role = new_role
    db.add(
        AuditLog(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="organization.member_role_updated",
            entity_type="organization_member",
            entity_id=str(member.id),
            details={"old_role": old_role, "new_role": new_role},
            ip_address=ip_address,
        )
    )
    db.commit()
    db.refresh(member)

    user = db.get(User, member.user_id)
    assert user is not None
    return OrganizationMemberResponse(
        id=member.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=member.role,
        is_active=member.is_active,
        created_at=member.created_at,
    )


def remove_member(
    db: Session,
    org_id: uuid.UUID,
    member_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    ip_address: str | None = None,
) -> None:
    member = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.id == member_id,
            OrganizationMember.organization_id == org_id,
            OrganizationMember.is_active.is_(True),
        )
    )
    if not member:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization member not found",
        )

    if member.role == "owner":
        owner_count = db.scalar(
            select(func.count(OrganizationMember.id)).where(
                OrganizationMember.organization_id == org_id,
                OrganizationMember.role == "owner",
                OrganizationMember.is_active.is_(True),
            )
        )
        if (owner_count or 0) <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove the last owner of an organization",
            )

    member.is_active = False
    db.add(
        AuditLog(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="organization.member_removed",
            entity_type="organization_member",
            entity_id=str(member.id),
            details={"user_id": str(member.user_id)},
            ip_address=ip_address,
        )
    )
    db.commit()
