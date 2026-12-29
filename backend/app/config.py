from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "ITMS / E&M Portal - Vehicle Statutory Compliance API"
    app_version: str = "1.0.0"
    api_prefix: str = "/api/v1"
    debug: bool = False

    database_url: str = (
        "postgresql+psycopg2://compliance_user:compliance_pass@db:5432/compliance_db"
    )

    upload_dir: str = "./uploads"
    max_upload_size_mb: int = 10
    allowed_extensions: List[str] = [".pdf", ".jpg", ".jpeg", ".png", ".webp"]

    # SMTP / Notification Settings
    smtp_host: str = "mailhog"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False
    smtp_from_email: str = "noreply@itms-portal.local"
    default_notification_recipients: str = (
        "depot.manager@itms-portal.local,project.manager@itms-portal.local"
    )

    # Scheduler Settings
    scheduler_enabled: bool = True
    scheduler_interval_minutes: int = 60

    # Direct SiteOps Platform Integration Settings (TMBPL Base)
    siteops_base_url: str = "https://dev-siteops-platform.transvolt.org/api/v1"
    siteops_service_key: str = ""
    siteops_jwt_secret: str = ""
    siteops_site_filter: str = "TMBPL"
    siteops_auto_sync_on_startup: bool = True
    siteops_auto_sync_interval_minutes: int = 30

    # Microsoft Entra ID SSO
    ms_tenant_id: str = ""
    ms_client_id: str = ""
    ms_client_secret: str = ""

    # Optional enm_pro fallback settings
    enm_pro_api_url: str = "http://localhost:8123/api/v1"
    enm_pro_user_id: str = ""
    enm_pro_password: str = ""
    enm_pro_token: str = ""
    enm_pro_site_filter: str = "TMBPL"
    enm_pro_auto_sync_on_startup: bool = True
    enm_pro_auto_sync_interval_minutes: int = 30

    cors_origins: List[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://localhost:8080",
        "http://localhost",
    ]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
