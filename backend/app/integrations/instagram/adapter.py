import logging
import uuid

import httpx

from app.core.config import get_settings
from app.integrations.base import (
    MessagingProvider,
    NormalizedDeleteEvent,
    NormalizedEditEvent,
    NormalizedInboundEvent,
    NormalizedReactionEvent,
    NormalizedStatusEvent,
    OutboundSendResult,
    ParsedWebhookBatch,
    verify_meta_hmac_signature,
)

logger = logging.getLogger(__name__)

REACTION_EMOJI_MAP = {
    "love": "❤️",
    "heart": "❤️",
    "haha": "😂",
    "laugh": "😂",
    "like": "👍",
    "wow": "😮",
    "sad": "😢",
    "angry": "😡",
}

# Meta's official Instagram Send API (Graph API v27.0) only accepts "love" for outbound reactions.
META_OUTBOUND_REACTION_MAP: dict[str, tuple[str, str]] = {
    "love": ("love", "❤️"),
    "heart": ("love", "❤️"),
    "❤️": ("love", "❤️"),
    "❤": ("love", "❤️"),
}


def resolve_meta_outbound_reaction(
    reaction: str | None,
    emoji: str | None = None,
) -> tuple[str, str] | None:
    """Maps a UI reaction identifier or emoji to (meta_api_reaction, display_emoji).

    Returns None if the reaction is not supported by Meta's Instagram Send API.
    """
    for candidate in (reaction, emoji):
        if not candidate:
            continue
        key = candidate.strip().lower()
        if key in META_OUTBOUND_REACTION_MAP:
            return META_OUTBOUND_REACTION_MAP[key]
    return None


class InstagramMessagingAdapter(MessagingProvider):
    """Official Meta Instagram Messaging API adapter for eligible Professional accounts."""

    platform = "instagram"
    GRAPH_BASE_URL = "https://graph.facebook.com/v27.0"

    def verify_signature(self, raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
        return verify_meta_hmac_signature(raw_body, signature_header, app_secret)

    def _append_normalized_event(
        self,
        batch: ParsedWebhookBatch,
        entry_id: str,
        event: dict,
    ) -> None:
        if not isinstance(event, dict):
            return

        # 1. Handle Instagram messaging_seen (read receipt: supports both read.mid and read.watermark)
        read_obj = event.get("read")
        if isinstance(read_obj, dict):
            mid = str(read_obj.get("mid") or "").strip() or None
            raw_watermark = read_obj.get("watermark")
            if raw_watermark is None:
                raw_watermark = event.get("timestamp")
            watermark_ms: int | None = None
            if raw_watermark is not None:
                try:
                    watermark_ms = int(raw_watermark)
                except (TypeError, ValueError):
                    watermark_ms = None
            sender_obj = event.get("sender")
            sender_id = (
                str(sender_obj.get("id") or "").strip() or None
                if isinstance(sender_obj, dict)
                else None
            )
            if mid or (watermark_ms and sender_id):
                batch.status_updates.append(
                    NormalizedStatusEvent(
                        platform=self.platform,
                        platform_message_id=mid,
                        status="read",
                        sender_platform_id=sender_id,
                        watermark_ms=watermark_ms,
                    )
                )
            return

        # 2. Handle Instagram message_reactions (react / unreact)
        reaction_obj = event.get("reaction")
        if isinstance(reaction_obj, dict):
            mid = str(reaction_obj.get("mid") or "").strip()
            action = str(reaction_obj.get("action") or "").strip().lower()
            sender_obj = event.get("sender")
            reactor_id = (
                str(sender_obj.get("id") or "").strip()
                if isinstance(sender_obj, dict)
                else ""
            )
            if mid and reactor_id and action in ("react", "unreact"):
                reaction_name = str(reaction_obj.get("reaction") or "other").strip().lower()
                emoji = str(reaction_obj.get("emoji") or "").strip() or REACTION_EMOJI_MAP.get(
                    reaction_name, "❤️"
                )
                ts_part = str(event.get("timestamp") or "0")
                batch.reactions.append(
                    NormalizedReactionEvent(
                        platform=self.platform,
                        external_event_id=f"ig:react:{entry_id}:{mid}:{reactor_id}:{action}:{ts_part}",
                        platform_message_id=mid,
                        reactor_platform_id=reactor_id,
                        action=action,
                        reaction=reaction_name,
                        emoji=emoji,
                    )
                )
            return

        # 3. Handle Instagram message_edit
        edit_obj = event.get("message_edit")
        if isinstance(edit_obj, dict):
            mid = str(edit_obj.get("mid") or "").strip()
            new_text = edit_obj.get("text")
            num_edit = int(edit_obj.get("num_edit") or 1)
            if mid and isinstance(new_text, str) and new_text.strip():
                batch.edits.append(
                    NormalizedEditEvent(
                        platform=self.platform,
                        external_event_id=f"ig:edit:{entry_id}:{mid}:{num_edit}",
                        platform_message_id=mid,
                        new_text=new_text.strip(),
                        num_edit=num_edit,
                    )
                )
            return

        sender = event.get("sender")
        message = event.get("message")
        if not isinstance(sender, dict) or not isinstance(message, dict):
            return

        # 4. Handle Instagram message unsend / delete (message.is_deleted == True)
        if message.get("is_deleted") is True:
            mid = str(message.get("mid") or "").strip()
            if mid:
                batch.deletes.append(
                    NormalizedDeleteEvent(
                        platform=self.platform,
                        external_event_id=f"ig:del:{entry_id}:{mid}",
                        platform_message_id=mid,
                    )
                )
            return

        if message.get("is_echo"):
            return

        sender_id = str(sender.get("id") or "").strip()
        msg_id = str(message.get("mid") or "").strip()
        if not msg_id or not sender_id:
            return

        text = message.get("text")
        attachments = message.get("attachments")
        story_mention_url: str | None = None

        if isinstance(attachments, list):
            for att in attachments:
                if isinstance(att, dict) and att.get("type") == "story_mention":
                    payload_obj = att.get("payload")
                    if isinstance(payload_obj, dict) and payload_obj.get("url"):
                        story_mention_url = str(payload_obj["url"])
                    break

        if story_mention_url is not None or (
            isinstance(attachments, list)
            and any(isinstance(a, dict) and a.get("type") == "story_mention" for a in attachments)
        ):
            content = (
                text.strip()
                if isinstance(text, str) and text.strip()
                else "Mentioned you in their story"
            )
            msg_type = "story_mention"
        elif isinstance(text, str) and text.strip():
            content = text.strip()
            msg_type = "text"
        elif attachments:
            content = "[attachment]"
            msg_type = "attachment"
        else:
            return

        batch.inbound_messages.append(
            NormalizedInboundEvent(
                platform=self.platform,
                external_event_id=f"ig:{entry_id}:{msg_id}",
                platform_message_id=msg_id,
                platform_user_id=sender_id,
                customer_name=f"Instagram User {sender_id[-4:]}",
                platform_username=f"ig_{sender_id}",
                content=content,
                message_type=msg_type,
                story_mention_url=story_mention_url,
            )
        )

    def parse_webhook(self, payload: dict) -> ParsedWebhookBatch:
        batch = ParsedWebhookBatch()
        if not isinstance(payload, dict):
            return batch

        entries = payload.get("entry")
        if not isinstance(entries, list):
            return batch

        for entry in entries:
            if not isinstance(entry, dict):
                continue
            entry_id = str(entry.get("id") or "0")

            # 1. Live Instagram DM format: entry[].messaging[]
            messaging_events = entry.get("messaging")
            if isinstance(messaging_events, list):
                for event in messaging_events:
                    self._append_normalized_event(batch, entry_id, event)

            # 2. Meta Developer Dashboard Test format: entry[].changes[] (field == "messages" or "messaging_seen")
            changes = entry.get("changes")
            if isinstance(changes, list):
                for change in changes:
                    if not isinstance(change, dict):
                        continue
                    if change.get("field") in ("messages", "messaging_seen", "message_reactions", "message_edit"):
                        value = change.get("value")
                        if isinstance(value, dict):
                            self._append_normalized_event(batch, entry_id, value)

        return batch

    async def send_text_message(
        self,
        recipient_platform_id: str,
        text: str,
        access_token: str | None = None,
        account_id: str | None = None,
    ) -> OutboundSendResult:
        settings = get_settings()
        if settings.integration_mode != "real":
            return OutboundSendResult(
                success=False,
                is_mock=True,
                error_message="Real Instagram sending is disabled in Mock Mode.",
            )
        if not access_token:
            return OutboundSendResult(
                success=False,
                is_mock=False,
                error_message="Missing Instagram access token.",
            )

        target_account = account_id or "me"
        url = f"{self.GRAPH_BASE_URL}/{target_account}/messages"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        body = {
            "recipient": {"id": recipient_platform_id},
            "message": {"text": text},
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                return OutboundSendResult(
                    success=False,
                    is_mock=False,
                    error_message=f"Instagram API error ({resp.status_code})",
                )
            data = resp.json()
            return OutboundSendResult(
                success=True,
                platform_message_id=data.get("message_id"),
                is_mock=False,
            )

    async def send_reaction(
        self,
        recipient_platform_id: str,
        platform_message_id: str,
        action: str,
        reaction: str | None = None,
        access_token: str | None = None,
        account_id: str | None = None,
    ) -> OutboundSendResult:
        """Sends an Instagram react or unreact action via Meta Graph API v27.0."""
        settings = get_settings()
        if settings.integration_mode != "real":
            return OutboundSendResult(
                success=False,
                is_mock=False,
                error_message="Real Instagram reactions require INTEGRATION_MODE=real.",
            )
        if not access_token:
            return OutboundSendResult(
                success=False,
                is_mock=False,
                error_message="Missing Instagram access token.",
            )
        if not platform_message_id or not recipient_platform_id:
            return OutboundSendResult(
                success=False,
                is_mock=False,
                error_message="Missing Instagram message ID or recipient ID.",
            )

        target_account = account_id or "me"
        url = f"{self.GRAPH_BASE_URL}/{target_account}/messages"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        payload_obj: dict[str, str] = {"message_id": platform_message_id}
        if action == "react":
            resolved = resolve_meta_outbound_reaction(reaction)
            if not resolved:
                return OutboundSendResult(
                    success=False,
                    is_mock=False,
                    error_message="Unsupported Instagram outbound reaction. Meta Send API supports 'love' (❤️) only.",
                )
            payload_obj["reaction"] = resolved[0]
        body = {
            "recipient": {"id": recipient_platform_id},
            "sender_action": "react" if action == "react" else "unreact",
            "payload": payload_obj,
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, headers=headers, json=body)
                if resp.status_code >= 400:
                    err_detail = f"Instagram reaction API error ({resp.status_code})"
                    meta_err: dict = {}
                    try:
                        raw_json = resp.json()
                        if isinstance(raw_json, dict) and isinstance(raw_json.get("error"), dict):
                            meta_err = raw_json["error"]
                    except Exception:
                        meta_err = {}

                    meta_msg = meta_err.get("message")
                    if meta_msg:
                        err_detail = f"{err_detail}: {meta_msg}"

                    logger.warning(
                        "Instagram reaction API error: status=%s action=%s reaction=%s "
                        "code=%s error_subcode=%s type=%s message=%s "
                        "error_user_title=%s error_user_msg=%s fbtrace_id=%s",
                        resp.status_code,
                        body.get("sender_action"),
                        payload_obj.get("reaction"),
                        meta_err.get("code"),
                        meta_err.get("error_subcode"),
                        meta_err.get("type"),
                        meta_msg,
                        meta_err.get("error_user_title"),
                        meta_err.get("error_user_msg"),
                        meta_err.get("fbtrace_id"),
                    )
                    return OutboundSendResult(
                        success=False,
                        is_mock=False,
                        error_message=err_detail,
                    )
                return OutboundSendResult(
                    success=True,
                    platform_message_id=platform_message_id,
                    is_mock=False,
                )
        except Exception as exc:
            return OutboundSendResult(
                success=False,
                is_mock=False,
                error_message=f"Instagram reaction request failed: {type(exc).__name__}",
            )

    async def fetch_user_profile(
        self,
        igsid: str,
        access_token: str,
    ) -> dict[str, str | None] | None:
        """Fetches Instagram customer profile (name, username, profile_pic) via Graph API v27.0."""
        if not igsid or not access_token:
            return None
        url = f"{self.GRAPH_BASE_URL}/{igsid}"
        headers = {"Authorization": f"Bearer {access_token}"}
        params = {"fields": "name,username,profile_pic"}
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url, headers=headers, params=params)
                if resp.status_code != 200:
                    err_code = None
                    try:
                        err_code = resp.json().get("error", {}).get("code")
                    except Exception:
                        pass
                    logger.warning(
                        "Instagram profile lookup failed: igsid=%s status=%s meta_error_code=%s",
                        igsid,
                        resp.status_code,
                        err_code,
                    )
                    return None
                data = resp.json()
                if not isinstance(data, dict):
                    logger.warning("Instagram profile lookup returned non-dict payload for igsid=%s", igsid)
                    return None
                name = (data.get("name") or "").strip() or None
                username = (data.get("username") or "").strip() or None
                profile_pic = (data.get("profile_pic") or "").strip() or None
                logger.info(
                    "Instagram profile lookup succeeded: igsid=%s status=200 keys=%s has_name=%s has_username=%s has_profile_pic=%s",
                    igsid,
                    sorted(data.keys()),
                    bool(name),
                    bool(username),
                    bool(profile_pic),
                )
                return {
                    "name": name,
                    "username": username,
                    "profile_pic": profile_pic,
                }
        except Exception as exc:
            logger.warning(
                "Instagram profile lookup exception: igsid=%s error_type=%s",
                igsid,
                type(exc).__name__,
            )
            return None


class MockInstagramAdapter(InstagramMessagingAdapter):
    """Mock adapter for local development and automated testing."""

    async def send_text_message(
        self,
        recipient_platform_id: str,
        text: str,
        access_token: str | None = None,
        account_id: str | None = None,
    ) -> OutboundSendResult:
        _ = (recipient_platform_id, text, access_token, account_id)
        return OutboundSendResult(
            success=True,
            platform_message_id=f"mock_ig_{uuid.uuid4().hex[:14]}",
            is_mock=True,
        )

    async def send_reaction(
        self,
        recipient_platform_id: str,
        platform_message_id: str,
        action: str,
        reaction: str | None = None,
        access_token: str | None = None,
        account_id: str | None = None,
    ) -> OutboundSendResult:
        _ = (recipient_platform_id, action, reaction, access_token, account_id)
        return OutboundSendResult(
            success=True,
            platform_message_id=platform_message_id,
            is_mock=True,
        )
