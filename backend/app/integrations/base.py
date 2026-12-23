from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import hashlib
import hmac


@dataclass
class NormalizedInboundEvent:
    platform: str
    external_event_id: str
    platform_message_id: str
    platform_user_id: str
    customer_name: str
    content: str
    platform_username: str | None = None
    phone: str | None = None
    message_type: str = "text"
    story_mention_url: str | None = None


@dataclass
class NormalizedStatusEvent:
    platform: str
    platform_message_id: str | None
    status: str  # sent | delivered | read | failed
    error_message: str | None = None
    sender_platform_id: str | None = None
    watermark_ms: int | None = None


@dataclass
class NormalizedReactionEvent:
    platform: str
    external_event_id: str
    platform_message_id: str
    reactor_platform_id: str
    action: str  # react | unreact
    reaction: str
    emoji: str


@dataclass
class NormalizedEditEvent:
    platform: str
    external_event_id: str
    platform_message_id: str
    new_text: str
    num_edit: int = 1


@dataclass
class NormalizedDeleteEvent:
    platform: str
    external_event_id: str
    platform_message_id: str


@dataclass
class ParsedWebhookBatch:
    inbound_messages: list[NormalizedInboundEvent] = field(default_factory=list)
    status_updates: list[NormalizedStatusEvent] = field(default_factory=list)
    reactions: list[NormalizedReactionEvent] = field(default_factory=list)
    edits: list[NormalizedEditEvent] = field(default_factory=list)
    deletes: list[NormalizedDeleteEvent] = field(default_factory=list)


@dataclass
class OutboundSendResult:
    success: bool
    platform_message_id: str | None = None
    is_mock: bool = True
    error_message: str | None = None


def verify_meta_hmac_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Verifies Meta X-Hub-Signature-256 header using HMAC-SHA256."""
    if not app_secret:
        return True
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


class MessagingProvider(ABC):
    platform: str

    @abstractmethod
    def verify_signature(self, raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def parse_webhook(self, payload: dict) -> ParsedWebhookBatch:
        raise NotImplementedError

    @abstractmethod
    async def send_text_message(
        self,
        recipient_platform_id: str,
        text: str,
        access_token: str | None = None,
        account_id: str | None = None,
    ) -> OutboundSendResult:
        raise NotImplementedError
