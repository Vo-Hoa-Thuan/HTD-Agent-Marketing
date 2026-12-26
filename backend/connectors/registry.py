"""Connector Center: real health checks and strict status reporting."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from sqlmodel import select

from backend.config import BASE_DIR, settings
from backend.connectors.google_oauth import get_auth_config_status
from backend.database import async_session_factory
from backend.models import AuditLog, Connector, ConnectorStatus
from backend.router.model_router import model_router


async def refresh_all_connectors() -> List[Dict[str, Any]]:
    """Runs real health checks on priority connectors and updates SQLite."""
    now = datetime.now(timezone.utc)
    ollama_health = await model_router.check_ollama_health()

    async with async_session_factory() as session:
        rows = (await session.execute(select(Connector))).scalars().all()
        for c in rows:
            c.last_checked_at = now
            if c.id == "ollama":
                if ollama_health["status"] == "CONNECTED":
                    c.status = ConnectorStatus.CONNECTED
                    c.last_error = None
                    c.config_notes = f"Models: {', '.join(ollama_health['models'])}"
                else:
                    c.status = ConnectorStatus.ERROR
                    c.last_error = ollama_health.get("error", "Không thể kết nối Ollama")
            elif c.id == "htd_master_data":
                accessible = [str(p) for p in settings.data_roots_list if p.exists()]
                if accessible:
                    c.status = ConnectorStatus.READ_ONLY
                    c.last_error = None
                    c.config_notes = f"READ_ONLY: {len(accessible)} thư mục HTD khả dụng"
                else:
                    c.status = ConnectorStatus.NOT_CONNECTED
                    c.last_error = "Chưa cấp quyền đọc thư mục HTD ngoài workspace hoặc chưa import snapshot"
            elif c.id == "htd_command_center":
                p = Path(c.endpoint_or_path or "")
                if p.exists():
                    c.status = ConnectorStatus.READ_ONLY
                    c.last_error = None
                else:
                    c.status = ConnectorStatus.NOT_CONNECTED
            elif c.id in ("google_sheets", "google_drive", "gsc", "ga4"):
                g_status = get_auth_config_status()
                if g_status["oauth_token_present"]:
                    c.status = ConnectorStatus.READ_ONLY
                    c.mode = "READ_ONLY"
                    c.last_error = None
                    c.config_notes = "Đã xác thực Google OAuth (READ_ONLY)"
                elif g_status["oauth_client_configured"]:
                    c.status = ConnectorStatus.AUTH_REQUIRED
                    c.mode = "SNAPSHOT_MODE" if c.id == "google_sheets" else "READ_ONLY"
                    c.config_notes = "Đã có google_client_secret.json — bấm 'Xác thực Google OAuth' để đăng nhập"
                else:
                    c.status = ConnectorStatus.NOT_CONNECTED
                    c.mode = "SNAPSHOT_MODE" if c.id == "google_sheets" else "READ_ONLY"
            elif c.id == "gemini":
                if settings.GEMINI_API_KEY:
                    c.status = ConnectorStatus.READ_ONLY
                    c.last_error = None
                    c.config_notes = "Đã cấu hình GEMINI_API_KEY (Free Tier, không tự động chuyển paid)"
                else:
                    c.status = ConnectorStatus.NOT_CONNECTED
            elif c.id == "wordpress":
                if settings.WP_USERNAME and settings.WP_APP_PASSWORD:
                    c.status = ConnectorStatus.READ_ONLY
                    c.config_notes = f"READ_ONLY + WP Application Password ({settings.WP_BASE_URL})"
            elif c.id == "chatgpt":
                c.status = ConnectorStatus.READ_ONLY
                c.mode = "MANUAL_HANDOFF"
            session.add(c)

        session.add(
            AuditLog(
                actor="system",
                action="CONNECTOR_HEALTH_CHECK",
                entity_type="connector",
                entity_id="all",
                details={"ollama": ollama_health["status"]},
            )
        )
        await session.commit()

        updated = (await session.execute(select(Connector))).scalars().all()
        return [c.model_dump() for c in updated]
