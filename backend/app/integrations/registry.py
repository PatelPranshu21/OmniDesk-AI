from app.core.config import get_settings
from app.integrations.base import MessagingProvider
from app.integrations.instagram.adapter import InstagramMessagingAdapter, MockInstagramAdapter
from app.integrations.whatsapp.adapter import MockWhatsAppAdapter, WhatsAppCloudAdapter


def get_messaging_provider(platform: str, force_mock: bool = False) -> MessagingProvider:
    settings = get_settings()
    use_mock = force_mock or settings.integration_mode != "real"

    if platform == "whatsapp":
        return MockWhatsAppAdapter() if use_mock else WhatsAppCloudAdapter()
    if platform == "instagram":
        return MockInstagramAdapter() if use_mock else InstagramMessagingAdapter()

    raise ValueError(f"Unsupported messaging platform: {platform}")
