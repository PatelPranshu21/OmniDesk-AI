from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "OmniDesk"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = True
    log_level: str = "INFO"

    integration_mode: Literal["mock", "real"] = "mock"

    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5180,http://127.0.0.1:5180"

    database_url: str = Field(
        default="postgresql+psycopg://omnidesk:omnidesk_dev_password@localhost:5432/omnidesk"
    )

    jwt_secret_key: str = Field(default="dev_only_local_secret_change_me")
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # Security & Storage
    rate_limit_enabled: bool = True
    attachments_dir: str = "./storage/attachments"
    max_attachment_size_bytes: int = 5 * 1024 * 1024  # 5 MB

    # Mock Mode automatic delivery/read progression delays (seconds)
    mock_delivery_delay_seconds: float = 1.0
    mock_read_delay_seconds: float = 1.5

    # Optional SMTP for production password-reset emails
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""

    # Meta Integration (Real Mode only; never returned to frontend)
    meta_app_id: str = ""
    meta_app_secret: str = ""
    meta_login_config_id: str = ""
    meta_webhook_verify_token: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    # Instagram Messaging API & OAuth (Instagram Login)
    instagram_app_id: str = ""
    instagram_app_secret: str = ""
    instagram_oauth_redirect_uri: str = ""
    instagram_oauth_scopes: str = "instagram_business_basic,instagram_business_manage_messages"
    instagram_professional_account_id: str = ""
    instagram_access_token: str = ""
    frontend_app_url: str = "http://localhost:5180"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
