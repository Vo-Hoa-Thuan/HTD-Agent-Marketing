"""Connector Center V2.4: real health checks & 3-attribute truth (permission, check_result, freshness)."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from sqlmodel import select

from backend.config import settings
from backend.connectors.google_oauth import get_auth_config_status
from backend.database import async_session_factory
from backend.models import AuditLog, Connector, ConnectorStatus, SyncLog
from backend.router.model_router import model_router


def _has_connector_vault_key(connector_id: str) -> bool:
    import ctypes as c
    import os
    from ctypes import wintypes as w
    if os.name != "nt":
        return False
    try:
        lib = c.WinDLL("Advapi32", use_last_error=True)
        lib.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.POINTER(c.c_void_p)]
        lib.CredReadW.restype = w.BOOL
        lib.CredFree.argtypes = [c.c_void_p]
        ptr = c.c_void_p()
        if lib.CredReadW(f"HTDOffice/Connectors/{connector_id}", 1, 0, c.byref(ptr)):
            lib.CredFree(ptr)
            return True
    except Exception:
        pass
    return False


def _latest_sync_map(sync_logs: List[SyncLog]) -> Dict[str, SyncLog]:
    """Maps connector_id -> latest successful SyncLog (preserving last good sync on later errors)."""
    out: Dict[str, SyncLog] = {}
    for log in sorted(sync_logs, key=lambda x: x.id or 0, reverse=True):
        if log.status != "SUCCESS":
            continue
        sn = (log.source_name or "").lower()
        key = None
        if "wp-json" in sn or "htd.net.vn" in sn:
            key = "wordpress"
        elif "youtube" in sn:
            key = "youtube_data"
        elif "ga4" in sn:
            key = "ga4"
        elif "gsc" in sn or "search console" in sn:
            key = "gsc"
        elif "sheets" in sn or "1hpzyrv" in sn:
            key = "google_sheets"
        elif "drive" in sn:
            key = "google_drive"
        elif "master" in sn or ".xlsx" in sn or ".txt" in sn or ".md" in sn:
            key = "htd_master_data"
        if key and key not in out:
            out[key] = log
    return out


def enrich_connectors_truth(
    rows: List[Connector],
    sync_logs: List[SyncLog],
    extra_gemini_active: int = 0,
    extra_gemini_with_key: int = 0,
) -> List[Dict[str, Any]]:
    """Separates permission_mode, last_check_result, and data_freshness cleanly."""
    sync_map = _latest_sync_map(sync_logs)
    now = datetime.now(timezone.utc)
    result: List[Dict[str, Any]] = []

    for c in rows:
        d = c.model_dump()
        st = c.status.value if hasattr(c.status, "value") else str(c.status)
        slog = sync_map.get(c.id)

        if c.id == "woocommerce" or c.mode == "DISABLED":
            d["permission_mode"] = "DISABLED"
            d["last_check_result"] = "DISABLED"
            d["freshness"] = {"status": "DISABLED", "label": "Không sử dụng", "records_count": 0}
            d["is_warning"] = False
            result.append(d)
            continue

        # Permission / Configuration mode
        if c.id == "chatgpt":
            perm = "MANUAL_HANDOFF"
        elif st in ("CONNECTED", "READ_ONLY"):
            perm = "READ_ONLY" if c.mode != "LOCAL_AUTO" else "LOCAL_AUTO"
        elif st == "AUTH_REQUIRED":
            perm = "AUTH_REQUIRED"
        else:
            perm = "NOT_CONNECTED"

        # Last check result (never claim LIVE_READ_PASS without real SyncLog evidence)
        if c.id == "ollama":
            chk = "LIVE_READ_PASS" if st == "CONNECTED" else ("ERROR" if st == "ERROR" else "NOT_TESTED")
        elif c.id == "gemini":
            if extra_gemini_active > 0:
                chk = "CONFIGURED"
            elif settings.GEMINI_API_KEY or extra_gemini_with_key > 0:
                chk = "CONFIGURED"
            else:
                chk = "NOT_TESTED"
        elif c.id == "htd_master_data":
            chk = "SNAPSHOT_ONLY" if slog else ("CONFIGURED" if st == "READ_ONLY" else "NOT_TESTED")
        elif c.id == "youtube_data":
            if slog and "snapshot" in (slog.sync_mode or "").lower():
                chk = "SNAPSHOT_ONLY" if not _has_connector_vault_key("youtube_data") else "CONFIGURED"
            else:
                chk = "LIVE_READ_PASS" if slog else ("CONFIGURED" if _has_connector_vault_key("youtube_data") else "NOT_TESTED")
        elif slog and slog.sync_mode in ("READ_ONLY", "LIVE_READ"):
            chk = "LIVE_READ_PASS"
        elif st == "ERROR" or c.last_error:
            chk = "ERROR"
        elif st in ("READ_ONLY", "CONNECTED"):
            chk = "CONFIGURED"
        elif st == "AUTH_REQUIRED":
            chk = "AUTH_REQUIRED"
        else:
            chk = "NOT_TESTED"

        # Freshness (preserve last good sync on errors)
        if slog:
            s_dt = slog.created_at if slog.created_at.tzinfo else slog.created_at.replace(tzinfo=timezone.utc)
            age_h = round(max(0.0, (now - s_dt).total_seconds() / 3600.0), 1)
            f_status = "SNAPSHOT" if "SNAPSHOT" in (slog.sync_mode or "") else ("STALE" if age_h > 24 else "LIVE")
            freshness = {
                "status": f_status,
                "label": f"{f_status} ({age_h}h trước · {slog.records_upserted} bản ghi)",
                "last_good_sync_at": s_dt.isoformat(),
                "records_count": slog.records_upserted,
                "completeness": slog.details or slog.source_name,
                "period": s_dt.strftime("%Y-%m-%d"),
            }
        elif c.id == "ollama" and st == "CONNECTED":
            freshness = {"status": "LIVE", "label": "Sẵn sàng Local", "records_count": 0}
        else:
            freshness = {"status": "NONE", "label": "Chưa đồng bộ dữ liệu sống", "records_count": 0}

        d["permission_mode"] = perm
        d["last_check_result"] = chk
        d["freshness"] = freshness
        d["auth_status"] = "AUTHENTICATED" if st in ("CONNECTED", "READ_ONLY") else ("DISABLED" if c.mode == "DISABLED" else st)
        d["last_success_at"] = freshness.get("last_good_sync_at")
        d["latest_data_date"] = freshness.get("period")
        d["records_count"] = freshness.get("records_count", 0)
        d["fix_hint"] = (
            "Bấm 'Xác thực Google OAuth' để cấp quyền." if st == "AUTH_REQUIRED"
            else "Kiểm tra mạng hoặc cấu hình khóa trong 'Hướng dẫn'." if (st == "ERROR" or c.last_error)
            else "Nhập file CSV/XLSX xuất từ nền tảng nếu chưa có API." if st == "NOT_CONNECTED"
            else None
        )
        d["is_warning"] = st in ("ERROR", "AUTH_REQUIRED")
        result.append(d)

    return result


async def refresh_all_connectors() -> List[Dict[str, Any]]:
    """Runs independent health checks per connector without letting one failure break others."""
    now = datetime.now(timezone.utc)
    try:
        ollama_health = await model_router.check_ollama_health()
    except Exception as exc:
        ollama_health = {"status": "ERROR", "error": str(exc), "models": []}

    extra_with_key = 0
    extra_active = 0
    try:
        from backend.router.public_pool import public_pool
        ps = public_pool.get_status()
        for k, v in (ps.get("extra_slots") or {}).items():
            if k.startswith("GM-"):
                if v.get("has_key"):
                    extra_with_key += 1
                if v.get("has_key") and v.get("enabled") and v.get("confirmed_free"):
                    extra_active += 1
    except Exception:
        pass

    async with async_session_factory() as session:
        rows = (await session.execute(select(Connector))).scalars().all()
        sync_logs = (await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(200))).scalars().all()
        g_status = get_auth_config_status()

        for c in rows:
            try:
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
                        c.config_notes = f"READ_ONLY: {len(accessible)} thư mục HTD khả dụng (Snapshot cục bộ)"
                    else:
                        c.status = ConnectorStatus.NOT_CONNECTED
                        c.last_error = "Chưa cấp quyền đọc thư mục HTD ngoài workspace"
                elif c.id == "htd_command_center":
                    p = Path(c.endpoint_or_path or "")
                    if p.exists():
                        c.status = ConnectorStatus.READ_ONLY
                        c.last_error = None
                    else:
                        c.status = ConnectorStatus.NOT_CONNECTED
                elif c.id in ("google_sheets", "google_drive", "gsc", "ga4"):
                    if g_status["oauth_token_present"]:
                        c.status = ConnectorStatus.READ_ONLY
                        c.mode = "READ_ONLY"
                        c.last_error = None
                        c.config_notes = "Đã xác thực Google OAuth (READ_ONLY) — cần Test Sync để kiểm chứng đọc sống"
                    elif g_status["oauth_client_configured"]:
                        c.status = ConnectorStatus.AUTH_REQUIRED
                        c.mode = "SNAPSHOT_MODE" if c.id == "google_sheets" else "READ_ONLY"
                        c.config_notes = "Đã có google_client_secret.json — bấm 'Xác thực Google OAuth'"
                    else:
                        c.status = ConnectorStatus.NOT_CONNECTED
                        c.mode = "SNAPSHOT_MODE" if c.id == "google_sheets" else "READ_ONLY"
                elif c.id == "gemini":
                    if extra_active > 0:
                        c.status = ConnectorStatus.READ_ONLY
                        c.last_error = None
                        c.config_notes = f"PublicPool: {extra_active}/5 slot GM-01..05 đang bật (Free Tier)"
                    elif settings.GEMINI_API_KEY:
                        c.status = ConnectorStatus.READ_ONLY
                        c.last_error = None
                        c.config_notes = f"CONFIGURED (.env GEMINI_API_KEY); PublicPool GM-01..05: {extra_with_key}/5 có khóa, {extra_active}/5 bật"
                    else:
                        c.status = ConnectorStatus.NOT_CONNECTED
                        c.config_notes = "Chưa cấu hình GEMINI_API_KEY hoặc GM-01..05"
                elif c.id == "wordpress":
                    if settings.WP_USERNAME and settings.WP_APP_PASSWORD:
                        c.status = ConnectorStatus.READ_ONLY
                        c.last_error = None
                        c.config_notes = f"READ_ONLY + WP Application Password ({settings.WP_BASE_URL})"
                elif c.id == "woocommerce":
                    c.status = ConnectorStatus.NOT_CONNECTED
                    c.mode = "DISABLED"
                    c.last_error = None
                    c.config_notes = "Không sử dụng (theo cấu hình HTD)"
                elif c.id == "youtube_analytics":
                    if g_status["oauth_token_present"] and _has_connector_vault_key("youtube_data"):
                        c.status = ConnectorStatus.READ_ONLY
                        c.last_error = None
                        c.config_notes = "Dùng chung Google OAuth & khóa YouTube Data (cần đọc thử để xác nhận LIVE_READ_PASS)"
                    else:
                        c.status = ConnectorStatus.AUTH_REQUIRED
                elif c.id in ("youtube_data", "facebook_graph", "openseo", "windsor", "tiktok", "shopee"):
                    if _has_connector_vault_key(c.id):
                        c.status = ConnectorStatus.READ_ONLY
                        c.last_error = None
                        c.config_notes = "Đã lưu khóa an toàn trong Windows Credential Manager (chờ đọc thử dữ liệu sống)"
                elif c.id == "chatgpt":
                    c.status = ConnectorStatus.READ_ONLY
                    c.mode = "MANUAL_HANDOFF"
            except Exception as exc:
                c.status = ConnectorStatus.ERROR
                c.last_error = str(exc)[:200]
            session.add(c)

        session.add(
            AuditLog(
                actor="system",
                action="CONNECTOR_HEALTH_CHECK",
                entity_type="connector",
                entity_id="all",
                details={"ollama": ollama_health.get("status"), "extra_gemini_active": extra_active},
            )
        )
        await session.commit()
        updated = (await session.execute(select(Connector))).scalars().all()
        return enrich_connectors_truth(updated, sync_logs, extra_gemini_active=extra_active, extra_gemini_with_key=extra_with_key)
