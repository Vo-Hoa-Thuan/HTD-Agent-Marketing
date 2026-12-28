"""Configuration for HTD AI Marketing Office V1.0.
Enforces ZERO ADDITIONAL COST (FREE_ONLY=True, PAID_API_ENABLED=False).
"""
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Zero Additional Cost Guards (Mandatory)
    FREE_ONLY: bool = True
    PAID_API_ENABLED: bool = False
    AUTO_BILLING_ENABLED: bool = False
    CLOUD_FALLBACK_ENABLED: bool = False
    LIVE_WRITE_ENABLED: bool = False

    # Server
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8000
    FRONTEND_PORT: int = 5173
    TIMEZONE: str = "Asia/Ho_Chi_Minh"
    CURRENCY: str = "VND"
    LANGUAGE: str = "vi"

    # Database
    DATABASE_URL: str = f"sqlite+aiosqlite:///{(BASE_DIR / 'data' / 'htd_office.db').as_posix()}"

    # Ollama Local AI Engine
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_PRIMARY_MODEL: str = "qwen3:4b"
    OLLAMA_FALLBACK_MODEL: str = "qwen3:4b-instruct"
    OLLAMA_NUM_CTX: int = 3072
    OLLAMA_MAX_WORKERS: int = 1
    OLLAMA_MAX_LOADED_MODELS: int = 1
    OLLAMA_TIMEOUT_SECONDS: int = 120
    OLLAMA_MAX_RETRIES: int = 2

    # External Cloud AI (Official Free Tier / Manual Handoff Only)
    GEMINI_API_KEY: str = ""
    CHATGPT_MODE: str = "MANUAL_HANDOFF"

    # HTD Data Roots (READ_ONLY)
    HTD_DATA_ROOTS: str = r"D:\HTD,D:\HTD-AI-SEO,D:\htd-seo-ai-command-center,D:\HTD_Workspace"
    GOOGLE_SHEETS_MODE: str = "SNAPSHOT_MODE"
    GOOGLE_OAUTH_CLIENT_PATH: str = ""
    GOOGLE_OAUTH_CLIENT_SECRETS_FILE: str = ""
    GOOGLE_OAUTH_TOKEN_FILE: str = ""
    GOOGLE_SERVICE_ACCOUNT_PATH: str = ""
    GSC_SITE_URL: str = "https://htd.net.vn/"
    GA4_PROPERTY_ID: str = ""
    WP_BASE_URL: str = "https://htd.net.vn"
    WP_USERNAME: str = ""
    WP_APP_PASSWORD: str = ""
    PAGESPEED_API_KEY: str = ""
    APP_SECRET_KEY: str = ""
    MCP_ACCESS_TOKEN: str = ""
    HTD_CENTRAL_SHEET_ID: str = "1hpZYRV0DVa2WAvBgxosXVdsXKzOmgwK3HPhvfZOUxls"

    @property
    def data_roots_list(self) -> List[Path]:
        return [Path(p.strip()) for p in self.HTD_DATA_ROOTS.split(",") if p.strip()]


settings = Settings()

# Hard safety assertions — never allow paid API or auto-billing
if settings.PAID_API_ENABLED or settings.AUTO_BILLING_ENABLED or not settings.FREE_ONLY:
    raise RuntimeError(
        "SECURITY/COST VIOLATION: FREE_ONLY must be True, PAID_API_ENABLED and AUTO_BILLING_ENABLED must be False."
    )
