import logging
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.secrets import decrypt_secret, encrypt_secret
from app.integrations.instagram.adapter import InstagramMessagingAdapter
from app.integrations.instagram.message_id import resolve_instagram_message
from app.integrations.registry import get_messaging_provider
from app.models.audit import AuditLog
from app.models.channel_credential import ChannelCredential
from app.models.conversation import Conversation
from app.models.customer import Customer, CustomerIdentity
from app.models.message import Message, MessageReaction
from app.models.webhook import WebhookEvent
from app.schemas.inbox import SimulateInboundRequest
from app.schemas.integration import IntegrationConfigUpdateRequest, IntegrationStatusOut
from app.services import inbox_service
from app.websocket.manager import ws_manager

logger = logging.getLogger(__name__)
SUPPORTED_PLATFORMS = ("whatsapp", "instagram")


def _summarize_webhook_structure(payload: dict) -> dict:
    """Extracts sanitized top-level keys/fields only (no message text, PII, or secrets)."""
    if not isinstance(payload, dict):
        return {"object": None, "entry_count": 0}
    entries = payload.get("entry")
    if not isinstance(entries, list):
        return {"object": payload.get("object"), "entry_count": 0}
    messaging_keys: set[str] = set()
    change_fields: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for ev in entry.get("messaging") or []:
            if isinstance(ev, dict):
                messaging_keys.update(ev.keys())
        for ch in entry.get("changes") or []:
            if isinstance(ch, dict) and ch.get("field"):
                change_fields.add(str(ch.get("field")))
    return {
        "object": payload.get("object"),
        "entry_count": len(entries),
        "messaging_keys": sorted(messaging_keys),
        "change_fields": sorted(change_fields),
    }


def _validate_platform(platform: str) -> str:
    if platform not in SUPPORTED_PLATFORMS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported platform '{platform}'",
        )
    return platform


def list_integrations(db: Session, org_id: uuid.UUID) -> list[IntegrationStatusOut]:
    channels = inbox_service.ensure_mock_channels(db, org_id)
    settings = get_settings()
    creds = {
        c.platform: c
        for c in db.scalars(
            select(ChannelCredential).where(ChannelCredential.organization_id == org_id)
        ).all()
    }

    results: list[IntegrationStatusOut] = []
    for platform in SUPPORTED_PLATFORMS:
        ch = channels[platform]
        cred = creds.get(platform)
        results.append(
            IntegrationStatusOut(
                platform=platform,
                display_name=ch.display_name,
                mode=settings.integration_mode,
                status="mock_active" if settings.integration_mode != "real" else ch.status,
                meta_app_id=cred.meta_app_id if cred else None,
                business_account_id=cred.business_account_id if cred else None,
                phone_number_id=cred.phone_number_id if cred else None,
                instagram_account_id=cred.instagram_account_id if cred else None,
                instagram_username=cred.instagram_username if cred else None,
                token_expires_at=cred.token_expires_at if cred else None,
                oauth_configured=bool(
                    platform == "instagram"
                    and settings.instagram_oauth_redirect_uri
                    and (
                        (settings.meta_app_id and settings.meta_app_secret and settings.meta_login_config_id)
                        or (settings.instagram_app_id and settings.instagram_app_secret)
                    )
                ),
                has_access_token=bool(cred and cred.encrypted_access_token),
                has_app_secret=bool(cred and cred.encrypted_app_secret),
                has_webhook_verify_token=bool(cred and cred.encrypted_webhook_verify_token),
                last_webhook_at=ch.last_webhook_at,
                webhook_path=f"/api/v1/webhooks/{platform}/{org_id}",
            )
        )
    return results


def update_integration_config(
    db: Session,
    org_id: uuid.UUID,
    platform: str,
    payload: IntegrationConfigUpdateRequest,
    actor_user_id: uuid.UUID,
) -> IntegrationStatusOut:
    _validate_platform(platform)
    inbox_service.ensure_mock_channels(db, org_id)

    cred = db.scalar(
        select(ChannelCredential).where(
            ChannelCredential.organization_id == org_id,
            ChannelCredential.platform == platform,
        )
    )
    if not cred:
        cred = ChannelCredential(organization_id=org_id, platform=platform)
        db.add(cred)

    if payload.meta_app_id is not None:
        cred.meta_app_id = payload.meta_app_id.strip() or None
    if payload.business_account_id is not None:
        cred.business_account_id = payload.business_account_id.strip() or None
    if payload.phone_number_id is not None:
        cred.phone_number_id = payload.phone_number_id.strip() or None
    if payload.instagram_account_id is not None:
        cred.instagram_account_id = payload.instagram_account_id.strip() or None
    if payload.access_token is not None and payload.access_token.strip():
        cred.encrypted_access_token = encrypt_secret(payload.access_token.strip())
    if payload.app_secret is not None and payload.app_secret.strip():
        cred.encrypted_app_secret = encrypt_secret(payload.app_secret.strip())
    if payload.webhook_verify_token is not None and payload.webhook_verify_token.strip():
        cred.encrypted_webhook_verify_token = encrypt_secret(payload.webhook_verify_token.strip())

    db.add(
        AuditLog(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="integration.config_updated",
            entity_type="channel_credential",
            entity_id=platform,
            details={"platform": platform},
        )
    )
    db.commit()

    return next(i for i in list_integrations(db, org_id) if i.platform == platform)


def disconnect_integration(
    db: Session,
    org_id: uuid.UUID,
    platform: str,
    actor_user_id: uuid.UUID,
) -> IntegrationStatusOut:
    _validate_platform(platform)
    cred = db.scalar(
        select(ChannelCredential).where(
            ChannelCredential.organization_id == org_id,
            ChannelCredential.platform == platform,
        )
    )
    if cred:
        db.delete(cred)

    db.add(
        AuditLog(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="integration.disconnected",
            entity_type="channel_credential",
            entity_id=platform,
            details={"platform": platform},
        )
    )
    db.commit()
    return next(i for i in list_integrations(db, org_id) if i.platform == platform)


def get_app_secret_for_org(db: Session, org_id: uuid.UUID, platform: str) -> str:
    cred = db.scalar(
        select(ChannelCredential).where(
            ChannelCredential.organization_id == org_id,
            ChannelCredential.platform == platform,
        )
    )
    if cred and cred.encrypted_app_secret:
        return decrypt_secret(cred.encrypted_app_secret)
    return get_settings().meta_app_secret


def get_webhook_verify_token_for_org(db: Session, org_id: uuid.UUID, platform: str) -> str:
    """Returns the organization's decrypted webhook verify token, falling back to global env var."""
    cred = db.scalar(
        select(ChannelCredential).where(
            ChannelCredential.organization_id == org_id,
            ChannelCredential.platform == platform,
        )
    )
    if cred and cred.encrypted_webhook_verify_token:
        return decrypt_secret(cred.encrypted_webhook_verify_token)
    return get_settings().meta_webhook_verify_token


def process_webhook_event(
    db: Session,
    platform: str,
    org_id: uuid.UUID,
    payload: dict,
) -> tuple[int, list[dict]]:
    _validate_platform(platform)
    channels = inbox_service.ensure_mock_channels(db, org_id)
    channel = channels[platform]
    provider = get_messaging_provider(platform)
    batch = provider.parse_webhook(payload)
    ws_events: list[dict] = []
    processed_count = 0
    now = datetime.now(timezone.utc)

    # Always record last_webhook_at for any valid signed POST to this organization
    channel.last_webhook_at = now

    if (
        not batch.inbound_messages
        and not batch.status_updates
        and not batch.reactions
        and not batch.edits
        and not batch.deletes
    ):
        structure = _summarize_webhook_structure(payload)
        logger.info(
            "Ignored webhook with no actionable message/status: org=%s platform=%s structure=%s",
            org_id,
            platform,
            structure,
        )
        db.add(
            WebhookEvent(
                organization_id=org_id,
                platform=platform,
                external_event_id=None,
                event_type="webhook.received_no_message",
                payload=structure,
                status="ignored",
                processed_at=now,
            )
        )
        db.commit()
        return 0, []

    for inbound in batch.inbound_messages:
        # Deduplicate webhook event
        existing = db.scalar(
            select(WebhookEvent).where(
                WebhookEvent.platform == platform,
                WebhookEvent.external_event_id == inbound.external_event_id,
            )
        )
        if existing:
            continue

        wh = WebhookEvent(
            organization_id=org_id,
            platform=platform,
            external_event_id=inbound.external_event_id,
            event_type="message.inbound",
            payload={"platform_message_id": inbound.platform_message_id, "sender": inbound.platform_user_id},
            status="processing",
        )
        db.add(wh)
        db.flush()

        try:
            conv, msg = inbox_service.simulate_inbound_message(
                db=db,
                org_id=org_id,
                payload=SimulateInboundRequest(
                    platform=platform,  # type: ignore[arg-type]
                    customer_name=inbound.customer_name,
                    platform_user_id=inbound.platform_user_id,
                    platform_username=inbound.platform_username,
                    phone=inbound.phone,
                    content=inbound.content,
                    platform_message_id=inbound.platform_message_id,
                    message_type=inbound.message_type,
                    story_mention_url=inbound.story_mention_url,
                ),
            )
            wh.status = "processed"
            wh.processed_at = now
            db.commit()
            processed_count += 1
            ws_events.append(
                {
                    "type": "message.created",
                    "conversation_id": str(conv.id),
                    "message": msg.model_dump(mode="json"),
                }
            )
        except Exception as exc:
            wh.status = "failed"
            wh.error_message = str(exc)[:500]
            db.commit()

    for st in batch.status_updates:
        # Case A: Direct message ID match (read.mid or WhatsApp status id)
        if st.platform_message_id:
            status_ext_id = f"{platform}:status:{st.status}:{st.platform_message_id}"
            existing_st = db.scalar(
                select(WebhookEvent).where(
                    WebhookEvent.platform == platform,
                    WebhookEvent.external_event_id == status_ext_id,
                )
            )
            if existing_st:
                continue

            if platform == "instagram":
                msg, resolved_mode = resolve_instagram_message(
                    db=db,
                    org_id=org_id,
                    channel_id=channel.id,
                    platform_message_id=st.platform_message_id,
                    direction="outbound",
                )
            else:
                msg = db.scalar(
                    select(Message).where(
                        Message.organization_id == org_id,
                        Message.channel_id == channel.id,
                        Message.platform_message_id == st.platform_message_id,
                        Message.direction == "outbound",
                    )
                )
                resolved_mode = "exact" if msg else "none"

            matched_messages: list[Message] = []
            match_mode = "none"

            if msg:
                matched_messages = [msg]
                match_mode = resolved_mode
            elif platform == "instagram" and st.status == "read" and st.sender_platform_id:
                # Safe fallback for Meta Send API (new_ig_dm_item) vs webhook read.mid (ig_dm_item) mismatch
                identity = db.scalar(
                    select(CustomerIdentity).where(
                        CustomerIdentity.organization_id == org_id,
                        CustomerIdentity.platform == "instagram",
                        CustomerIdentity.platform_user_id == st.sender_platform_id,
                    )
                )
                if identity:
                    convs = db.scalars(
                        select(Conversation).where(
                            Conversation.organization_id == org_id,
                            Conversation.channel_id == channel.id,
                            Conversation.customer_id == identity.customer_id,
                        )
                    ).all()
                    conv_ids = [c.id for c in convs]
                    if conv_ids:
                        if st.watermark_ms:
                            ts_sec = (
                                st.watermark_ms / 1000.0
                                if st.watermark_ms > 10_000_000_000
                                else float(st.watermark_ms)
                            )
                            read_dt = datetime.fromtimestamp(ts_sec, tz=timezone.utc)
                            matched_messages = list(
                                db.scalars(
                                    select(Message).where(
                                        Message.organization_id == org_id,
                                        Message.conversation_id.in_(conv_ids),
                                        Message.direction == "outbound",
                                        Message.status != "read",
                                        Message.sent_at <= read_dt,
                                    )
                                ).all()
                            )
                            if matched_messages:
                                match_mode = "fallback_sender_timestamp"
                        else:
                            latest = db.scalar(
                                select(Message)
                                .where(
                                    Message.organization_id == org_id,
                                    Message.conversation_id.in_(conv_ids),
                                    Message.direction == "outbound",
                                    Message.status != "read",
                                )
                                .order_by(Message.sent_at.desc())
                            )
                            if latest:
                                matched_messages = [latest]
                                match_mode = "fallback_latest_outbound"

            updated_any = False
            for target_msg in matched_messages:
                if target_msg.status != st.status:
                    updated = inbox_service.update_message_status(
                        db=db,
                        org_id=org_id,
                        message_id=target_msg.id,
                        new_status=st.status,
                    )
                    updated_any = True
                    processed_count += 1
                    ws_events.append(
                        {
                            "type": "message.status_updated",
                            "conversation_id": str(updated.conversation_id),
                            "message_id": str(updated.id),
                            "status": updated.status,
                        }
                    )

            logger.info(
                "Processed %s status webhook: org=%s status=%s match_mode=%s updated_count=%s",
                platform,
                org_id,
                st.status,
                match_mode,
                len(matched_messages) if updated_any else 0,
            )
            db.add(
                WebhookEvent(
                    organization_id=org_id,
                    platform=platform,
                    external_event_id=status_ext_id,
                    event_type=f"message.{st.status}",
                    payload={"match_mode": match_mode, "status": st.status},
                    status="processed" if updated_any else "ignored",
                    processed_at=now,
                )
            )
            db.commit()
            continue

        # Case B: Watermark-based read receipt (read.watermark + sender.id)
        if st.watermark_ms and st.sender_platform_id:
            wm_ext_id = f"{platform}:watermark:{st.sender_platform_id}:{st.watermark_ms}"
            existing_wm = db.scalar(
                select(WebhookEvent).where(
                    WebhookEvent.platform == platform,
                    WebhookEvent.external_event_id == wm_ext_id,
                )
            )
            if existing_wm:
                continue

            wm_seconds = st.watermark_ms / 1000.0 if st.watermark_ms > 10_000_000_000 else float(st.watermark_ms)
            watermark_dt = datetime.fromtimestamp(wm_seconds, tz=timezone.utc)

            identity = db.scalar(
                select(CustomerIdentity).where(
                    CustomerIdentity.organization_id == org_id,
                    CustomerIdentity.platform == platform,
                    CustomerIdentity.platform_user_id == st.sender_platform_id,
                )
            )
            updated_any = False
            if identity:
                convs = db.scalars(
                    select(Conversation).where(
                        Conversation.organization_id == org_id,
                        Conversation.channel_id == channel.id,
                        Conversation.customer_id == identity.customer_id,
                    )
                ).all()
                conv_ids = [c.id for c in convs]
                if conv_ids:
                    eligible = db.scalars(
                        select(Message).where(
                            Message.organization_id == org_id,
                            Message.conversation_id.in_(conv_ids),
                            Message.direction == "outbound",
                            Message.status != "read",
                            Message.sent_at <= watermark_dt,
                        )
                    ).all()
                    for m in eligible:
                        updated = inbox_service.update_message_status(
                            db=db,
                            org_id=org_id,
                            message_id=m.id,
                            new_status="read",
                        )
                        updated_any = True
                        processed_count += 1
                        ws_events.append(
                            {
                                "type": "message.status_updated",
                                "conversation_id": str(updated.conversation_id),
                                "message_id": str(updated.id),
                                "status": updated.status,
                            }
                        )

            db.add(
                WebhookEvent(
                    organization_id=org_id,
                    platform=platform,
                    external_event_id=wm_ext_id,
                    event_type="message.read_watermark",
                    payload={"sender": st.sender_platform_id, "watermark": st.watermark_ms},
                    status="processed" if updated_any else "ignored",
                    processed_at=now,
                )
            )
            db.commit()

    # 3. Reactions (react / unreact)
    for rx in batch.reactions:
        existing_rx = db.scalar(
            select(WebhookEvent).where(
                WebhookEvent.platform == platform,
                WebhookEvent.external_event_id == rx.external_event_id,
            )
        )
        if existing_rx:
            continue

        if platform == "instagram":
            msg, rx_match_mode = resolve_instagram_message(
                db=db,
                org_id=org_id,
                channel_id=channel.id,
                platform_message_id=rx.platform_message_id,
            )
        else:
            msg = db.scalar(
                select(Message).where(
                    Message.organization_id == org_id,
                    Message.channel_id == channel.id,
                    Message.platform_message_id == rx.platform_message_id,
                )
            )
            rx_match_mode = "exact" if msg else "none"
        handled = False
        if msg:
            existing_row = db.scalar(
                select(MessageReaction).where(
                    MessageReaction.organization_id == org_id,
                    MessageReaction.message_id == msg.id,
                    MessageReaction.reactor_platform_id == rx.reactor_platform_id,
                )
            )
            if rx.action == "react":
                if existing_row:
                    existing_row.reaction = rx.reaction
                    existing_row.emoji = rx.emoji
                else:
                    db.add(
                        MessageReaction(
                            organization_id=org_id,
                            message_id=msg.id,
                            reactor_platform_id=rx.reactor_platform_id,
                            reaction=rx.reaction,
                            emoji=rx.emoji,
                        )
                    )
                handled = True
                # Only update conversation activity preview for customer reactions when owner is NOT viewing
                is_owner_reactor = bool(
                    channel.external_account_id
                    and rx.reactor_platform_id == channel.external_account_id
                )
                if not is_owner_reactor:
                    cred_row = db.scalar(
                        select(ChannelCredential).where(
                            ChannelCredential.organization_id == org_id,
                            ChannelCredential.platform == platform,
                        )
                    )
                    if (
                        cred_row
                        and cred_row.instagram_account_id
                        and rx.reactor_platform_id == cred_row.instagram_account_id
                    ):
                        is_owner_reactor = True
                if not is_owner_reactor and not ws_manager.is_conversation_actively_viewed(
                    org_id, msg.conversation_id
                ):
                    conv = db.get(Conversation, msg.conversation_id)
                    if conv:
                        target_label = "your message" if msg.direction == "outbound" else "a message"
                        conv.last_message_preview = f"Reacted {rx.emoji} to {target_label}"
                        conv.last_message_at = now
                        conv.unread_count += 1
            elif rx.action == "unreact" and existing_row:
                db.delete(existing_row)
                handled = True
                conv = db.get(Conversation, msg.conversation_id)
                if conv and (conv.last_message_preview or "").startswith("Reacted "):
                    latest_msg = db.scalar(
                        select(Message)
                        .where(
                            Message.organization_id == org_id,
                            Message.conversation_id == conv.id,
                        )
                        .order_by(Message.sent_at.desc())
                    )
                    if latest_msg:
                        conv.last_message_preview = latest_msg.content[:500]

        db.add(
            WebhookEvent(
                organization_id=org_id,
                platform=platform,
                external_event_id=rx.external_event_id,
                event_type=f"message.reaction_{rx.action}",
                payload={"action": rx.action, "reaction": rx.reaction, "match_mode": rx_match_mode},
                status="processed" if handled else "ignored",
                processed_at=now,
            )
        )
        db.commit()
        if handled and msg:
            processed_count += 1
            ws_events.append(
                {
                    "type": "message.reaction_updated",
                    "conversation_id": str(msg.conversation_id),
                    "message_id": str(msg.id),
                }
            )

    # 4. Edits (message_edit)
    for ed in batch.edits:
        existing_ed = db.scalar(
            select(WebhookEvent).where(
                WebhookEvent.platform == platform,
                WebhookEvent.external_event_id == ed.external_event_id,
            )
        )
        if existing_ed:
            continue

        if platform == "instagram":
            msg, edit_match_mode = resolve_instagram_message(
                db=db,
                org_id=org_id,
                channel_id=channel.id,
                platform_message_id=ed.platform_message_id,
            )
        else:
            msg = db.scalar(
                select(Message).where(
                    Message.organization_id == org_id,
                    Message.channel_id == channel.id,
                    Message.platform_message_id == ed.platform_message_id,
                )
            )
            edit_match_mode = "exact" if msg else "none"
        handled = False
        if msg and not msg.is_deleted:
            msg.content = ed.new_text
            msg.is_edited = True
            msg.edited_at = now
            conv = db.get(Conversation, msg.conversation_id)
            if conv:
                conv.last_message_preview = ed.new_text[:500]
            handled = True

        db.add(
            WebhookEvent(
                organization_id=org_id,
                platform=platform,
                external_event_id=ed.external_event_id,
                event_type="message.edited",
                payload={"num_edit": ed.num_edit, "match_mode": edit_match_mode},
                status="processed" if handled else "ignored",
                processed_at=now,
            )
        )
        db.commit()
        if handled and msg:
            processed_count += 1
            ws_events.append(
                {
                    "type": "message.edited",
                    "conversation_id": str(msg.conversation_id),
                    "message_id": str(msg.id),
                }
            )

    # 5. Deletes / Unsend (message.is_deleted == True)
    for dl in batch.deletes:
        existing_dl = db.scalar(
            select(WebhookEvent).where(
                WebhookEvent.platform == platform,
                WebhookEvent.external_event_id == dl.external_event_id,
            )
        )
        if existing_dl:
            continue

        if platform == "instagram":
            msg, del_match_mode = resolve_instagram_message(
                db=db,
                org_id=org_id,
                channel_id=channel.id,
                platform_message_id=dl.platform_message_id,
            )
        else:
            msg = db.scalar(
                select(Message).where(
                    Message.organization_id == org_id,
                    Message.channel_id == channel.id,
                    Message.platform_message_id == dl.platform_message_id,
                )
            )
            del_match_mode = "exact" if msg else "none"
        handled = False
        if msg and not msg.is_deleted:
            msg.is_deleted = True
            msg.deleted_at = now
            msg.content = "This message was unsent."
            conv = db.get(Conversation, msg.conversation_id)
            if conv:
                conv.last_message_preview = "This message was unsent."
            handled = True

        db.add(
            WebhookEvent(
                organization_id=org_id,
                platform=platform,
                external_event_id=dl.external_event_id,
                event_type="message.deleted",
                payload={"deleted": True, "match_mode": del_match_mode},
                status="processed" if handled else "ignored",
                processed_at=now,
            )
        )
        db.commit()
        if handled and msg:
            processed_count += 1
            ws_events.append(
                {
                    "type": "message.deleted",
                    "conversation_id": str(msg.conversation_id),
                    "message_id": str(msg.id),
                }
            )

    return processed_count, ws_events


async def enrich_instagram_customer_profile(org_id: uuid.UUID, igsid: str) -> None:
    """Non-blocking background lookup of Instagram customer name, username, and avatar."""
    if get_settings().integration_mode != "real":
        return

    db = SessionLocal()
    try:
        identity = db.scalar(
            select(CustomerIdentity).where(
                CustomerIdentity.organization_id == org_id,
                CustomerIdentity.platform == "instagram",
                CustomerIdentity.platform_user_id == igsid,
            )
        )
        if not identity:
            return
        customer = db.get(Customer, identity.customer_id)
        if not customer:
            return

        # Cache guard: skip lookup if we already have a real display name and avatar
        has_real_name = not customer.display_name.startswith("Instagram User ")
        if has_real_name and customer.avatar_url:
            return

        cred = db.scalar(
            select(ChannelCredential).where(
                ChannelCredential.organization_id == org_id,
                ChannelCredential.platform == "instagram",
            )
        )
        if not cred or not cred.encrypted_access_token:
            return

        access_token = decrypt_secret(cred.encrypted_access_token)
        profile = await InstagramMessagingAdapter().fetch_user_profile(igsid, access_token)
        if not profile:
            return

        username = profile.get("username")
        name = profile.get("name")
        profile_pic = profile.get("profile_pic")

        changed = False
        if username:
            handle = username if username.startswith("@") else f"@{username}"
            if identity.platform_username != handle:
                identity.platform_username = handle
                changed = True
        if name:
            if identity.platform_display_name != name:
                identity.platform_display_name = name
                changed = True
            if customer.display_name != name:
                customer.display_name = name
                changed = True
        elif username and customer.display_name.startswith("Instagram User "):
            handle = username if username.startswith("@") else f"@{username}"
            customer.display_name = handle
            changed = True
        if profile_pic and customer.avatar_url != profile_pic:
            customer.avatar_url = profile_pic
            changed = True

        if changed:
            db.commit()
            await ws_manager.broadcast_to_org(
                org_id,
                {"type": "conversation.updated", "organization_id": str(org_id)},
            )
    except Exception:
        logger.exception(
            "Instagram profile enrichment failed for org=%s igsid=%s",
            org_id,
            igsid,
        )
    finally:
        db.close()
