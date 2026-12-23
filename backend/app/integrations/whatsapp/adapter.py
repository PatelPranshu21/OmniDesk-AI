import uuid

import httpx

from app.core.config import get_settings
from app.integrations.base import (
    MessagingProvider,
    NormalizedInboundEvent,
    NormalizedStatusEvent,
    OutboundSendResult,
    ParsedWebhookBatch,
    verify_meta_hmac_signature,
)


class WhatsAppCloudAdapter(MessagingProvider):
    """Official Meta WhatsApp Business Platform Cloud API adapter."""

    platform = "whatsapp"
    GRAPH_BASE_URL = "https://graph.facebook.com/v21.0"

    def verify_signature(self, raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
        return verify_meta_hmac_signature(raw_body, signature_header, app_secret)

    def parse_webhook(self, payload: dict) -> ParsedWebhookBatch:
        batch = ParsedWebhookBatch()
        for entry in payload.get("entry", []):
            entry_id = str(entry.get("id", ""))
            for change in entry.get("changes", []):
                value = change.get("value", {})
                contacts = {
                    c.get("wa_id"): c.get("profile", {}).get("name")
                    for c in value.get("contacts", [])
                    if c.get("wa_id")
                }

                for msg in value.get("messages", []):
                    msg_id = str(msg.get("id", ""))
                    sender_id = str(msg.get("from", ""))
                    msg_type = msg.get("type", "text")
                    text_body = msg.get("text", {}).get("body", "") if msg_type == "text" else f"[{msg_type}]"
                    if not msg_id or not sender_id:
                        continue
                    batch.inbound_messages.append(
                        NormalizedInboundEvent(
                            platform=self.platform,
                            external_event_id=f"wa:{entry_id}:{msg_id}",
                            platform_message_id=msg_id,
                            platform_user_id=sender_id,
                            customer_name=contacts.get(sender_id) or f"WhatsApp {sender_id}",
                            platform_username=f"+{sender_id}" if not sender_id.startswith("+") else sender_id,
                            phone=f"+{sender_id}" if not sender_id.startswith("+") else sender_id,
                            content=text_body,
                            message_type=msg_type,
                        )
                    )

                for st in value.get("statuses", []):
                    msg_id = str(st.get("id", ""))
                    st_val = str(st.get("status", ""))
                    if msg_id and st_val in ("sent", "delivered", "read", "failed"):
                        errors = st.get("errors") or []
                        err_msg = errors[0].get("title") if errors else None
                        batch.status_updates.append(
                            NormalizedStatusEvent(
                                platform=self.platform,
                                platform_message_id=msg_id,
                                status=st_val,
                                error_message=err_msg,
                            )
                        )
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
                error_message="Real WhatsApp sending is disabled in Mock Mode.",
            )
        if not access_token or not account_id:
            return OutboundSendResult(
                success=False,
                is_mock=False,
                error_message="Missing WhatsApp Phone Number ID or access token.",
            )

        url = f"{self.GRAPH_BASE_URL}/{account_id}/messages"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        body = {
            "messaging_product": "whatsapp",
            "to": recipient_platform_id,
            "type": "text",
            "text": {"body": text},
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                return OutboundSendResult(
                    success=False,
                    is_mock=False,
                    error_message=f"WhatsApp API error ({resp.status_code})",
                )
            data = resp.json()
            messages = data.get("messages") or []
            msg_id = messages[0].get("id") if messages else None
            return OutboundSendResult(success=True, platform_message_id=msg_id, is_mock=False)


class MockWhatsAppAdapter(WhatsAppCloudAdapter):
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
            platform_message_id=f"mock_wa_{uuid.uuid4().hex[:14]}",
            is_mock=True,
        )
