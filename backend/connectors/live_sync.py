"""V2.5 Phase 1: Per-Connector Live Read-Only Sync & Diagnostics (Zero Secrets Exposed)."""
import ctypes as c
import os
from ctypes import wintypes as w
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx

from backend.config import settings
from backend.connectors.google_oauth import (
    _get_valid_access_token,
    get_auth_config_status,
    sync_central_sheet_all_tabs,
    sync_ga4_readonly,
    sync_gsc_readonly,
)
from backend.connectors.wordpress_client import sync_wordpress_public_readonly
from backend.data.htd_importer import scan_htd_sources
from backend.database import async_session_factory
from backend.models import AuditLog, Connector, ConnectorStatus, SyncLog
from backend.router.model_router import model_router


def _read_connector_vault_key(connector_id: str) -> Optional[str]:
    if os.name != "nt":
        return None
    try:
        lib = c.WinDLL("Advapi32", use_last_error=True)
        lib.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.POINTER(c.c_void_p)]
        lib.CredReadW.restype = w.BOOL
        lib.CredFree.argtypes = [c.c_void_p]

        class _Cred(c.Structure):
            _fields_ = [
                ("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR),
                ("Comment", w.LPWSTR), ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD),
                ("CredentialBlob", c.c_void_p), ("Persist", w.DWORD), ("AttributeCount", w.DWORD),
                ("Attributes", c.c_void_p), ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR),
            ]

        ptr = c.c_void_p()
        if lib.CredReadW(f"HTDOffice/Connectors/{connector_id}", 1, 0, c.byref(ptr)):
            try:
                info = c.cast(ptr, c.POINTER(_Cred)).contents
                if 0 < info.CredentialBlobSize <= 1024 and info.CredentialBlob:
                    return c.string_at(info.CredentialBlob, info.CredentialBlobSize).decode("utf-8", errors="ignore")
            finally:
                lib.CredFree(ptr)
    except Exception:
        pass
    return None


async def _record_sync(
    connector_id: str,
    ok: bool,
    source_name: str,
    sync_mode: str,
    records_read: int = 0,
    details: str = "",
    error: Optional[str] = None,
    fix_hint: Optional[str] = None,
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    async with async_session_factory() as session:
        conn = await session.get(Connector, connector_id)
        if conn:
            conn.last_checked_at = now
            if ok:
                conn.last_error = None
                conn.status = ConnectorStatus.CONNECTED if connector_id == "ollama" else ConnectorStatus.READ_ONLY
                conn.config_notes = details[:240] or conn.config_notes
            else:
                conn.last_error = f"{error or 'Lỗi đồng bộ'}{f' — Gợi ý: {fix_hint}' if fix_hint else ''}"[:280]
            session.add(conn)
        if ok:
            session.add(
                SyncLog(
                    source_name=source_name,
                    sync_mode=sync_mode,
                    records_read=records_read,
                    records_upserted=records_read,
                    status="SUCCESS",
                    details=details[:240],
                )
            )
        session.add(
            AuditLog(
                actor="local_admin",
                action="CONNECTOR_SYNC",
                entity_type="connector",
                entity_id=connector_id,
                details={"ok": ok, "records_read": records_read, "sync_mode": sync_mode},
            )
        )
        await session.commit()
    return {
        "ok": ok,
        "connector_id": connector_id,
        "sync_mode": sync_mode,
        "records_count": records_read,
        "latest_data_date": now.strftime("%Y-%m-%d") if ok else None,
        "details": details,
        "error": error,
        "fix_hint": fix_hint,
    }


async def sync_single_connector(connector_id: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Runs a real read-only sync/probe for a single connector without touching secrets in logs."""
    p = params or {}
    try:
        if connector_id == "ollama":
            h = await model_router.check_ollama_health()
            ok = h.get("status") == "CONNECTED"
            return await _record_sync(
                "ollama", ok, "ollama_local", "LOCAL_AUTO", len(h.get("models") or []),
                f"Models: {', '.join(h.get('models') or [])}" if ok else "",
                None if ok else h.get("error", "Ollama không phản hồi"),
                None if ok else "Mở ứng dụng Ollama trên Windows hoặc chạy 'ollama serve'.",
            )

        if connector_id == "htd_master_data":
            res = scan_htd_sources()
            avail = sum(1 for r in res if r.get("access_status") == "READ_ONLY")
            return await _record_sync(
                "htd_master_data", avail > 0, "htd_master_data", "SNAPSHOT_MODE", avail,
                f"Quét thấy {avail} nguồn HTD cục bộ khả dụng.",
                None if avail > 0 else "Không tìm thấy thư mục HTD Master Data",
                None if avail > 0 else "Kiểm tra lại thư mục data/snapshots/HTD_MASTER_DATA_20261219.",
            )

        if connector_id == "wordpress":
            r = await sync_wordpress_public_readonly(max_posts=350)
            ok = r.get("status") in ("READ_ONLY", "SUCCESS", "OK")
            cnt = int(r.get("posts_read") or 0)
            return await _record_sync(
                "wordpress", ok, "htd.net.vn/wp-json", "READ_ONLY", cnt,
                f"Đã đọc {cnt} bài viết từ {settings.WP_BASE_URL}",
                None if ok else r.get("message", "Lỗi đọc WordPress REST API"),
                None if ok else "Kiểm tra kết nối mạng tới htd.net.vn hoặc WP Application Password.",
            )

        if connector_id == "google_sheets":
            sid = str(p.get("spreadsheet_id") or settings.HTD_CENTRAL_SHEET_ID or "").strip()
            r = await sync_central_sheet_all_tabs(sid)
            ok = r.get("status") in ("READ_ONLY", "LIVE_READ", "SUCCESS", "OK")
            cnt = int(r.get("rows_read") or r.get("tabs_synced") or 0)
            return await _record_sync(
                "google_sheets", ok, f"google_sheets:{sid[:12]}", "READ_ONLY", cnt,
                r.get("message") or f"Đồng bộ {cnt} dòng/tab Google Sheets",
                None if ok else r.get("message") or r.get("status"),
                None if ok else "Bấm 'Xác thực Google OAuth' và kiểm tra quyền đọc Spreadsheet ID.",
            )

        if connector_id == "google_drive":
            tok = await _get_valid_access_token()
            if not tok:
                return await _record_sync("google_drive", False, "google_drive", "READ_ONLY", 0, "", "AUTH_REQUIRED", "Bấm 'Xác thực Google OAuth' ở Tab 11.")
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    "https://www.googleapis.com/drive/v3/files",
                    headers={"Authorization": f"Bearer {tok}"},
                    params={"pageSize": 20, "fields": "files(id,name,modifiedTime)"},
                )
            if resp.status_code == 200:
                files = resp.json().get("files") or []
                return await _record_sync("google_drive", True, "google_drive", "READ_ONLY", len(files), f"Đọc thành công {len(files)} tệp Drive (READ_ONLY)")
            return await _record_sync("google_drive", False, "google_drive", "READ_ONLY", 0, "", f"HTTP_{resp.status_code}", "Kiểm tra scope drive.readonly trong Google Cloud OAuth.")

        if connector_id == "gsc":
            r = await sync_gsc_readonly(site_url=str(p.get("site_url") or "https://htd.net.vn/"), days=28)
            ok = r.get("status") in ("READ_ONLY", "LIVE_READ", "SUCCESS", "OK")
            cnt = int(r.get("rows_read") or 0)
            return await _record_sync(
                "gsc", ok, "gsc:htd.net.vn", "READ_ONLY", cnt,
                r.get("message") or f"Đọc {cnt} dòng dữ liệu GSC 28 ngày",
                None if ok else r.get("message") or r.get("status"),
                None if ok else "Đảm bảo tài khoản Google OAuth có quyền Search Console cho property htd.net.vn.",
            )

        if connector_id == "ga4":
            pid = str(p.get("property_id") or "").strip()
            if not pid:
                return await _record_sync("ga4", False, "ga4", "READ_ONLY", 0, "", "MISSING_PROPERTY_ID", "Nhập GA4 Property ID (chỉ số) trong mục Hướng dẫn của GA4 rồi bấm Test GA4 READ_ONLY.")
            r = await sync_ga4_readonly(pid)
            ok = r.get("status") in ("READ_ONLY", "LIVE_READ", "SUCCESS", "OK")
            cnt = int(r.get("rows_read") or 0)
            return await _record_sync(
                "ga4", ok, f"ga4:{pid}", "READ_ONLY", cnt,
                r.get("message") or f"Đọc {cnt} dòng GA4 Property {pid}",
                None if ok else r.get("message") or r.get("status"),
                None if ok else "Kiểm tra GA4 Property ID và quyền Google Analytics Data API.",
            )

        if connector_id == "youtube_data":
            key = _read_connector_vault_key("youtube_data")
            if not key:
                return await _record_sync("youtube_data", False, "youtube_data", "SNAPSHOT_MODE", 0, "", "NO_API_KEY", "Dán YouTube Data API v3 Key vào mục Hướng dẫn -> Lưu khóa.")
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={"part": "snippet", "q": "HTD Android Box", "type": "video", "maxResults": 5, "key": key},
                )
            if resp.status_code == 200:
                items = resp.json().get("items") or []
                return await _record_sync("youtube_data", True, "youtube_data_api_v3", "READ_ONLY", len(items), f"YouTube Data API v3 đọc sống thành công ({len(items)} video mẫu)")
            return await _record_sync("youtube_data", False, "youtube_data", "READ_ONLY", 0, "", f"HTTP_{resp.status_code}", "Kiểm tra YouTube Data API v3 đã bật trên Google Cloud chưa.")

        if connector_id == "youtube_analytics":
            tok = await _get_valid_access_token()
            if not tok:
                return await _record_sync("youtube_analytics", False, "youtube_analytics", "READ_ONLY", 0, "", "AUTH_REQUIRED", "Bấm 'Xác thực Google OAuth' với tài khoản quản lý kênh YouTube HTD.")
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    "https://youtubeanalytics.googleapis.com/v2/reports",
                    headers={"Authorization": f"Bearer {tok}"},
                    params={"ids": "channel==MINE", "startDate": "2026-11-01", "endDate": "2026-12-26", "metrics": "views"},
                )
            if resp.status_code == 200:
                rows = resp.json().get("rows") or []
                return await _record_sync("youtube_analytics", True, "youtube_analytics", "READ_ONLY", len(rows), f"Đọc sống YouTube Analytics thành công ({len(rows)} dòng)")
            return await _record_sync("youtube_analytics", False, "youtube_analytics", "READ_ONLY", 0, "", f"HTTP_{resp.status_code}", "Bật YouTube Analytics API trên Google Cloud & cấp quyền kênh HTD.")

        if connector_id == "facebook_graph":
            tok = _read_connector_vault_key("facebook_graph")
            if not tok:
                return await _record_sync("facebook_graph", False, "facebook_graph", "READ_ONLY", 0, "", "NO_TOKEN", "Dán Page Access Token vào mục Hướng dẫn -> Lưu khóa.")
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get("https://graph.facebook.com/v19.0/me", params={"fields": "id,name", "access_token": tok})
            if resp.status_code == 200:
                data = resp.json()
                return await _record_sync("facebook_graph", True, "facebook_graph", "READ_ONLY", 1, f"Kết nối sống Facebook Page: {data.get('name', 'OK')}")
            return await _record_sync("facebook_graph", False, "facebook_graph", "READ_ONLY", 0, "", f"HTTP_{resp.status_code}", "Token hết hạn hoặc thiếu quyền pages_read_engagement.")

        if connector_id == "windsor":
            key = _read_connector_vault_key("windsor")
            if not key:
                return await _record_sync("windsor", False, "windsor", "READ_ONLY", 0, "", "NO_API_KEY", "Dán Windsor.ai API key vào mục Hướng dẫn -> Lưu khóa.")
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get("https://connectors.windsor.ai/all", params={"api_key": key, "date_preset": "last_7d"})
            if resp.status_code == 200:
                data = resp.json()
                cnt = len(data.get("data", [])) if isinstance(data, dict) else (len(data) if isinstance(data, list) else 1)
                return await _record_sync("windsor", True, "windsor.ai", "READ_ONLY", cnt, f"Windsor.ai đọc sống thành công ({cnt} bản ghi 7 ngày)")
            return await _record_sync("windsor", False, "windsor", "READ_ONLY", 0, "", f"HTTP_{resp.status_code}", "Kiểm tra lại Windsor API key hoặc nguồn dữ liệu đã nối trên Windsor.")

        if connector_id == "gemini":
            key = settings.GEMINI_API_KEY
            if not key:
                return await _record_sync("gemini", False, "gemini", "FREE_ONLY", 0, "", "NO_API_KEY", "Nạp GEMINI_API_KEY vào .env hoặc GM-01..05 trong PublicAI.")
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": key})
            if resp.status_code == 200:
                models = resp.json().get("models") or []
                return await _record_sync("gemini", True, "gemini_api_free", "READ_ONLY", len(models), f"Gemini API hợp lệ ({len(models)} models khả dụng, chưa kích hoạt paid)")
            return await _record_sync("gemini", False, "gemini", "FREE_ONLY", 0, "", f"HTTP_{resp.status_code}", "Kiểm tra GEMINI_API_KEY hoặc hạn mức dự án.")

        if connector_id == "woocommerce":
            return {"ok": False, "connector_id": "woocommerce", "sync_mode": "DISABLED", "error": "DISABLED", "fix_hint": "Không sử dụng theo cấu hình HTD."}

        return await _record_sync(
            connector_id, False, connector_id, "NOT_CONNECTED", 0, "", "NOT_CONNECTED",
            "Nhập file CSV/XLSX xuất từ nền tảng qua Tab 6/9 hoặc bổ sung API key chính thức.",
        )
    except Exception as exc:
        return await _record_sync(connector_id, False, connector_id, "ERROR", 0, "", str(exc)[:180], "Kiểm tra mạng hoặc cấu hình xác thực của connector này.")

