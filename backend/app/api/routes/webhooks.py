import asyncio
import hmac
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.integrations.registry import get_messaging_provider
from app.services import integration_service
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.get("/meta", response_class=PlainTextResponse)
def verify_meta_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> PlainTextResponse:
    expected_token = get_settings().meta_webhook_verify_token
    if hub_mode == "subscribe" and expected_token and hub_verify_token == expected_token:
        return PlainTextResponse(content=hub_challenge, status_code=status.HTTP_200_OK)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Webhook verification failed",
    )


@router.get("/{platform}/{org_id}", response_class=PlainTextResponse)
def verify_org_platform_webhook(
    platform: str,
    org_id: uuid.UUID,
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    if platform not in ("whatsapp", "instagram"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported platform '{platform}'",
        )
    if hub_mode != "subscribe" or not hub_verify_token or not hub_challenge:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook verification mode or missing required parameters",
        )

    expected_token = integration_service.get_webhook_verify_token_for_org(db, org_id, platform)
    if not expected_token or not hmac.compare_digest(hub_verify_token, expected_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Webhook verification token mismatch",
        )
    return PlainTextResponse(content=hub_challenge, status_code=status.HTTP_200_OK)


@router.post("/{platform}/{org_id}")
async def receive_platform_webhook(
    platform: str,
    org_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    raw_body = await request.body()
    app_secret = integration_service.get_app_secret_for_org(db, org_id, platform)
    provider = get_messaging_provider(platform)

    signature = request.headers.get("X-Hub-Signature-256")
    if app_secret and not provider.verify_signature(raw_body, signature, app_secret):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid webhook signature",
        )

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON payload",
        )

    processed, ws_events = integration_service.process_webhook_event(
        db=db,
        platform=platform,
        org_id=org_id,
        payload=payload,
    )
    for event in ws_events:
        await ws_manager.broadcast_to_org(org_id, event)

    # Non-blocking Instagram customer profile enrichment in real mode
    if platform == "instagram" and get_settings().integration_mode == "real":
        batch = provider.parse_webhook(payload)
        seen_igsids = {ev.platform_user_id for ev in batch.inbound_messages if ev.platform_user_id}
        for igsid in seen_igsids:
            asyncio.create_task(integration_service.enrich_instagram_customer_profile(org_id, igsid))

    return {"status": "received", "processed": processed}
