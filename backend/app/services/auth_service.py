import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.audit import AuditLog
from app.models.organization import Organization, OrganizationMember
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import OrganizationSummary


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _validate_email_format(email: str) -> None:
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid email address format",
        )


def _generate_unique_slug(db: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    slug = base[:100]
    if not db.scalar(select(Organization).where(Organization.slug == slug)):
        return slug
    return f"{slug[:90]}-{secrets.token_hex(3)}"


def register_user(
    db: Session,
    email: str,
    full_name: str,
    password: str,
    organization_name: str | None = None,
    ip_address: str | None = None,
) -> User:
    normalized_email = _normalize_email(email)
    _validate_email_format(normalized_email)

    existing = db.scalar(select(User).where(User.email == normalized_email))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    user = User(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        is_active=True,
    )
    db.add(user)
    db.flush()

    created_org_id: uuid.UUID | None = None
    if organization_name and organization_name.strip():
        org = Organization(
            name=organization_name.strip(),
            slug=_generate_unique_slug(db, organization_name.strip()),
            timezone="UTC",
            is_active=True,
        )
        db.add(org)
        db.flush()
        created_org_id = org.id

        membership = OrganizationMember(
            organization_id=org.id,
            user_id=user.id,
            role="owner",
            is_active=True,
        )
        db.add(membership)

    db.add(
        AuditLog(
            organization_id=created_org_id,
            actor_user_id=user.id,
            action="user.registered",
            entity_type="user",
            entity_id=str(user.id),
            details={"email": user.email},
            ip_address=ip_address,
        )
    )
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(
    db: Session,
    email: str,
    password: str,
    ip_address: str | None = None,
) -> User:
    normalized_email = _normalize_email(email)
    user = db.scalar(select(User).where(User.email == normalized_email))
    if not user or not verify_password(password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    user.last_login_at = datetime.now(timezone.utc)
    db.add(
        AuditLog(
            actor_user_id=user.id,
            action="user.logged_in",
            entity_type="user",
            entity_id=str(user.id),
            details={},
            ip_address=ip_address,
        )
    )
    db.commit()
    db.refresh(user)
    return user


def issue_session_tokens(
    db: Session,
    user: User,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[str, str]:
    settings = get_settings()
    access_token = create_access_token(user.id)
    raw_refresh = generate_refresh_token()
    expires_at = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)

    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            expires_at=expires_at,
            is_revoked=False,
            user_agent=(user_agent or "")[:255] or None,
            ip_address=ip_address,
        )
    )
    db.commit()
    return access_token, raw_refresh


def rotate_refresh_token(
    db: Session,
    raw_refresh_token: str,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, str]:
    token_record = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_refresh_token))
    )
    now = datetime.now(timezone.utc)
    if not token_record or token_record.is_revoked or token_record.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    user = db.get(User, token_record.user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or inactive",
        )

    token_record.is_revoked = True
    token_record.revoked_at = now
    db.flush()

    access_token, new_refresh = issue_session_tokens(
        db=db,
        user=user,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    return user, access_token, new_refresh


def revoke_refresh_token(db: Session, raw_refresh_token: str | None) -> None:
    if not raw_refresh_token:
        return
    token_record = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_refresh_token))
    )
    if token_record and not token_record.is_revoked:
        token_record.is_revoked = True
        token_record.revoked_at = datetime.now(timezone.utc)
        db.commit()


def get_user_organizations(db: Session, user_id: uuid.UUID) -> list[OrganizationSummary]:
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
        OrganizationSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            timezone=org.timezone,
            role=role,
        )
        for org, role in rows
    ]
