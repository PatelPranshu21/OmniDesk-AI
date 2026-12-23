from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import REFRESH_COOKIE_NAME, clear_auth_cookies, set_auth_cookies
from app.models.user import User
from app.schemas.auth import (
    AuthMeResponse,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    RegisterRequest,
    UserResponse,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post("/register", response_model=AuthMeResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    user = auth_service.register_user(
        db=db,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        organization_name=payload.organization_name,
        ip_address=_client_ip(request),
    )
    access_token, refresh_token = auth_service.issue_session_tokens(
        db=db,
        user=user,
        user_agent=request.headers.get("User-Agent"),
        ip_address=_client_ip(request),
    )
    set_auth_cookies(response, access_token, refresh_token)
    orgs = auth_service.get_user_organizations(db, user.id)
    return AuthMeResponse(user=UserResponse.model_validate(user), organizations=orgs)


@router.post("/login", response_model=AuthMeResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    user = auth_service.authenticate_user(
        db=db,
        email=payload.email,
        password=payload.password,
        ip_address=_client_ip(request),
    )
    access_token, refresh_token = auth_service.issue_session_tokens(
        db=db,
        user=user,
        user_agent=request.headers.get("User-Agent"),
        ip_address=_client_ip(request),
    )
    set_auth_cookies(response, access_token, refresh_token)
    orgs = auth_service.get_user_organizations(db, user.id)
    return AuthMeResponse(user=UserResponse.model_validate(user), organizations=orgs)


@router.post("/refresh", response_model=AuthMeResponse)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token missing",
        )
    user, access_token, new_refresh = auth_service.rotate_refresh_token(
        db=db,
        raw_refresh_token=raw_refresh,
        user_agent=request.headers.get("User-Agent"),
        ip_address=_client_ip(request),
    )
    set_auth_cookies(response, access_token, new_refresh)
    orgs = auth_service.get_user_organizations(db, user.id)
    return AuthMeResponse(user=UserResponse.model_validate(user), organizations=orgs)


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    auth_service.revoke_refresh_token(db, raw_refresh)
    clear_auth_cookies(response)
    return {"message": "Logged out successfully"}


@router.get("/me", response_model=AuthMeResponse)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    orgs = auth_service.get_user_organizations(db, current_user.id)
    return AuthMeResponse(user=UserResponse.model_validate(current_user), organizations=orgs)


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
def forgot_password(payload: ForgotPasswordRequest) -> ForgotPasswordResponse:
    _ = payload.email
    return ForgotPasswordResponse(
        message=(
            "Password reset email delivery is not configured in local development mode. "
            "In production, configure an SMTP provider to send time-limited reset links."
        ),
        email_delivery_configured=False,
    )
