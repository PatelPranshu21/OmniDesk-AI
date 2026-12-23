import secrets
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.secrets import encrypt_secret
from app.models.audit import AuditLog
from app.models.channel_credential import ChannelCredential
from app.models.oauth_state import OAuthState
from app.models.organization import OrganizationMember
from app.services import inbox_service

# Instagram API with Unified Login (Facebook Login for Business)
FACEBOOK_DIALOG_OAUTH_URL = "https://www.facebook.com/dialog/oauth"
GRAPH_FACEBOOK_BASE = "https://graph.facebook.com/v27.0"
FACEBOOK_TOKEN_EXCHANGE_URL = f"{GRAPH_FACEBOOK_BASE}/oauth/access_token"
FACEBOOK_BUSINESSES_URL = f"{GRAPH_FACEBOOK_BASE}/me/businesses"
FACEBOOK_ACCOUNTS_URL = f"{GRAPH_FACEBOOK_BASE}/me/accounts"
FACEBOOK_DEBUG_TOKEN_URL = f"{GRAPH_FACEBOOK_BASE}/debug_token"

# Legacy / Direct Instagram API with Instagram Login (preserved for backwards compatibility)
INSTAGRAM_AUTHORIZE_URL = "https://www.instagram.com/oauth/authorize"
INSTAGRAM_SHORT_TOKEN_URL = "https://api.instagram.com/oauth/access_token"
INSTAGRAM_LONG_TOKEN_URL = "https://graph.instagram.com/access_token"
INSTAGRAM_ME_URL = "https://graph.instagram.com/v21.0/me"

OAUTH_STATE_TTL_MINUTES = 10


def _use_unified_login() -> bool:
    settings = get_settings()
    return bool(settings.meta_login_config_id and settings.meta_app_id and settings.meta_app_secret)


def create_instagram_oauth_url(
    db: Session,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
) -> dict[str, str]:
    settings = get_settings()
    use_unified = _use_unified_login()

    if use_unified:
        if not settings.instagram_oauth_redirect_uri:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Set INSTAGRAM_OAUTH_REDIRECT_URI to use Instagram Unified Login.",
            )
    else:
        if (
            not settings.instagram_app_id
            or not settings.instagram_app_secret
            or not settings.instagram_oauth_redirect_uri
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Instagram OAuth is not configured on the backend. "
                    "Set META_APP_ID, META_APP_SECRET, META_LOGIN_CONFIG_ID, and INSTAGRAM_OAUTH_REDIRECT_URI "
                    "(or INSTAGRAM_APP_ID, INSTAGRAM_APP_SECRET, and INSTAGRAM_OAUTH_REDIRECT_URI)."
                ),
            )

    now = datetime.now(timezone.utc)
    state_token = secrets.token_urlsafe(32)
    db.add(
        OAuthState(
            organization_id=org_id,
            user_id=user_id,
            platform="instagram",
            state_token=state_token,
            expires_at=now + timedelta(minutes=OAUTH_STATE_TTL_MINUTES),
            used_at=None,
        )
    )
    db.commit()

    if use_unified:
        params = urlencode(
            {
                "client_id": settings.meta_app_id,
                "config_id": settings.meta_login_config_id,
                "redirect_uri": settings.instagram_oauth_redirect_uri,
                "response_type": "code",
                "state": state_token,
            }
        )
        return {
            "authorization_url": f"{FACEBOOK_DIALOG_OAUTH_URL}?{params}",
            "state": state_token,
            "flow": "unified_login",
        }

    params = urlencode(
        {
            "enable_fb_login": "0",
            "force_authentication": "1",
            "client_id": settings.instagram_app_id,
            "redirect_uri": settings.instagram_oauth_redirect_uri,
            "response_type": "code",
            "scope": settings.instagram_oauth_scopes,
            "state": state_token,
        }
    )
    return {
        "authorization_url": f"{INSTAGRAM_AUTHORIZE_URL}?{params}",
        "state": state_token,
        "flow": "instagram_login",
    }


async def _exchange_unified_login(
    client: httpx.AsyncClient,
    code: str,
    now: datetime,
) -> tuple[str, str, str | None, datetime | None, str]:
    settings = get_settings()

    # 1. Exchange authorization code at graph.facebook.com
    token_resp = await client.get(
        FACEBOOK_TOKEN_EXCHANGE_URL,
        params={
            "client_id": settings.meta_app_id,
            "client_secret": settings.meta_app_secret,
            "redirect_uri": settings.instagram_oauth_redirect_uri,
            "code": code,
        },
    )
    if token_resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to exchange Meta Unified Login authorization code.",
        )
    token_data = token_resp.json()
    access_token = token_data.get("access_token")
    if not access_token:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Meta token response did not include an access token.",
        )

    expires_in = int(token_data.get("expires_in") or 0)
    expires_at: datetime | None = (now + timedelta(seconds=expires_in)) if expires_in > 0 else None

    # 2. Verify actual token type via /debug_token (do not assume SUAT without checking)
    verified_token_type = "unknown"
    granular_ig_id = ""
    debug_resp = await client.get(
        FACEBOOK_DEBUG_TOKEN_URL,
        params={
            "input_token": access_token,
            "access_token": f"{settings.meta_app_id}|{settings.meta_app_secret}",
        },
    )
    if debug_resp.status_code == 200:
        debug_data = debug_resp.json().get("data")
        if isinstance(debug_data, dict):
            verified_token_type = str(debug_data.get("type") or "unknown")
            if debug_data.get("expires_at") and int(debug_data["expires_at"]) > 0 and expires_at is None:
                expires_at = datetime.fromtimestamp(int(debug_data["expires_at"]), tz=timezone.utc)
            for gs in debug_data.get("granular_scopes", []):
                if gs.get("scope") in ("instagram_business_basic", "instagram_business_manage_messages"):
                    target_ids = gs.get("target_ids") or []
                    if target_ids:
                        granular_ig_id = str(target_ids[0])
                        break

    # 3. Discover authorized Instagram Business Asset (Business Portfolio first, then Page fallback)
    ig_account_id = ""
    ig_username: str | None = None

    biz_resp = await client.get(
        FACEBOOK_BUSINESSES_URL,
        params={
            "fields": "id,name,owned_instagram_accounts{id,username},client_instagram_accounts{id,username}",
            "access_token": access_token,
        },
    )
    if biz_resp.status_code == 200:
        for biz in biz_resp.json().get("data", []):
            for key in ("owned_instagram_accounts", "client_instagram_accounts"):
                accounts = biz.get(key, {}).get("data", [])
                if accounts:
                    ig_account_id = str(accounts[0].get("id") or "")
                    ig_username = accounts[0].get("username")
                    break
            if ig_account_id:
                break

    if not ig_account_id:
        acc_resp = await client.get(
            FACEBOOK_ACCOUNTS_URL,
            params={
                "fields": "instagram_business_account{id,username}",
                "access_token": access_token,
            },
        )
        if acc_resp.status_code == 200:
            for page in acc_resp.json().get("data", []):
                ig_ba = page.get("instagram_business_account")
                if ig_ba and ig_ba.get("id"):
                    ig_account_id = str(ig_ba["id"])
                    ig_username = ig_ba.get("username")
                    break

    if not ig_account_id and granular_ig_id:
        ig_account_id = granular_ig_id

    return access_token, ig_account_id, ig_username, expires_at, verified_token_type


async def _exchange_instagram_login(
    client: httpx.AsyncClient,
    code: str,
    now: datetime,
) -> tuple[str, str, str | None, datetime | None, str]:
    settings = get_settings()

    token_resp = await client.post(
        INSTAGRAM_SHORT_TOKEN_URL,
        data={
            "client_id": settings.instagram_app_id,
            "client_secret": settings.instagram_app_secret,
            "grant_type": "authorization_code",
            "redirect_uri": settings.instagram_oauth_redirect_uri,
            "code": code,
        },
    )
    if token_resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to exchange Instagram authorization code.",
        )
    token_data = token_resp.json()
    short_token = token_data.get("access_token")
    ig_user_id = str(token_data.get("user_id") or "")
    if not short_token:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Instagram token response did not include an access token.",
        )

    final_token = short_token
    expires_at: datetime | None = now + timedelta(hours=1)
    long_resp = await client.get(
        INSTAGRAM_LONG_TOKEN_URL,
        params={
            "grant_type": "ig_exchange_token",
            "client_secret": settings.instagram_app_secret,
            "access_token": short_token,
        },
    )
    if long_resp.status_code == 200:
        long_data = long_resp.json()
        if long_data.get("access_token"):
            final_token = long_data["access_token"]
            expires_in = int(long_data.get("expires_in") or 0)
            if expires_in > 0:
                expires_at = now + timedelta(seconds=expires_in)

    username: str | None = None
    me_resp = await client.get(
        INSTAGRAM_ME_URL,
        params={
            "fields": "user_id,username,account_type",
            "access_token": final_token,
        },
    )
    if me_resp.status_code == 200:
        me_data = me_resp.json()
        ig_user_id = str(me_data.get("user_id") or me_data.get("id") or ig_user_id)
        username = me_data.get("username")

    return final_token, ig_user_id, username, expires_at, "INSTAGRAM_USER"


async def complete_instagram_oauth_callback(
    db: Session,
    state_token: str,
    code: str,
) -> ChannelCredential:
    settings = get_settings()
    now = datetime.now(timezone.utc)

    state_record = db.scalar(
        select(OAuthState).where(
            OAuthState.state_token == state_token,
            OAuthState.platform == "instagram",
        )
    )
    if not state_record:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OAuth state parameter.",
        )
    if state_record.used_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAuth state has already been used.",
        )
    if state_record.expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OAuth state has expired. Please try connecting again.",
        )

    membership = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == state_record.organization_id,
            OrganizationMember.user_id == state_record.user_id,
            OrganizationMember.is_active.is_(True),
            OrganizationMember.role.in_(("owner", "admin")),
        )
    )
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Initiating user no longer has permission for this organization.",
        )

    state_record.used_at = now
    db.commit()

    use_unified = _use_unified_login()
    async with httpx.AsyncClient(timeout=15.0) as client:
        if use_unified:
            final_token, ig_account_id, username, expires_at, token_type = (
                await _exchange_unified_login(client, code, now)
            )
            app_id = settings.meta_app_id
            app_secret = settings.meta_app_secret
        else:
            final_token, ig_account_id, username, expires_at, token_type = (
                await _exchange_instagram_login(client, code, now)
            )
            app_id = settings.instagram_app_id
            app_secret = settings.instagram_app_secret

    if not ig_account_id or not ig_account_id.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Could not discover an authorized Instagram Professional Account ID. "
                "Ensure an Instagram Business/Creator account was selected during login."
            ),
        )

    inbox_service.ensure_mock_channels(db, state_record.organization_id)
    cred = db.scalar(
        select(ChannelCredential).where(
            ChannelCredential.organization_id == state_record.organization_id,
            ChannelCredential.platform == "instagram",
        )
    )
    if not cred:
        cred = ChannelCredential(
            organization_id=state_record.organization_id,
            platform="instagram",
        )
        db.add(cred)

    cred.meta_app_id = app_id
    cred.instagram_account_id = ig_account_id or cred.instagram_account_id
    cred.instagram_username = username
    cred.token_expires_at = expires_at
    cred.encrypted_access_token = encrypt_secret(final_token)
    cred.encrypted_app_secret = encrypt_secret(app_secret)

    db.add(
        AuditLog(
            organization_id=state_record.organization_id,
            actor_user_id=state_record.user_id,
            action="integration.instagram_oauth_connected",
            entity_type="channel_credential",
            entity_id="instagram",
            details={
                "flow": "unified_login" if use_unified else "instagram_login",
                "token_type": token_type,
                "instagram_account_id": cred.instagram_account_id,
                "instagram_username": username,
            },
        )
    )
    db.commit()
    db.refresh(cred)
    return cred
