"""Official Google OAuth 2.0 + Google Sheets & Drive READ_ONLY Sync (FREE_ONLY)."""
import json
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from backend.config import BASE_DIR, settings
from backend.database import async_session_factory
from backend.models import AuditLog, Connector, ConnectorStatus, SyncLog

TOKEN_PATH = BASE_DIR / "data" / ".google_oauth_token.json"
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def _resolve_oauth_client_path() -> Optional[Path]:
    for candidate in (
        settings.GOOGLE_OAUTH_CLIENT_PATH,
        settings.GOOGLE_OAUTH_CLIENT_SECRETS_FILE,
        str(BASE_DIR / "secrets" / "google_client_secret.json"),
    ):
        if candidate:
            p = Path(candidate)
            if not p.is_absolute():
                p = BASE_DIR / p
            if p.exists():
                return p
    return None


def _load_client_config() -> Optional[Dict[str, Any]]:
    p = _resolve_oauth_client_path()
    if not p:
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    return data.get("installed") or data.get("web")


def get_auth_config_status() -> Dict[str, Any]:
    oauth_ok = _resolve_oauth_client_path() is not None
    sa_ok = bool(settings.GOOGLE_SERVICE_ACCOUNT_PATH and Path(settings.GOOGLE_SERVICE_ACCOUNT_PATH).exists())
    token_ok = TOKEN_PATH.exists()
    return {
        "oauth_client_configured": oauth_ok,
        "service_account_configured": sa_ok,
        "oauth_token_present": token_ok,
        "status": "READ_ONLY" if token_ok else "AUTH_REQUIRED",
    }


def get_oauth_authorization_url(redirect_uri: str = "http://127.0.0.1:8000/api/connectors/google/callback") -> Dict[str, Any]:
    cfg = _load_client_config()
    if not cfg or "client_id" not in cfg:
        return {
            "status": "AUTH_REQUIRED",
            "message": "Chưa cấu hình file Google OAuth Client JSON (GOOGLE_SERVICE_ACCOUNT_PATH trong .env). Hệ thống đang dùng SNAPSHOT_MODE.",
        }
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
    }
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)
    return {"status": "READY", "auth_url": url}


async def exchange_oauth_code(code: str, redirect_uri: str = "http://127.0.0.1:8000/api/connectors/google/callback") -> Dict[str, Any]:
    cfg = _load_client_config()
    if not cfg:
        return {"status": "AUTH_REQUIRED", "error": "Missing OAuth client config."}
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        resp.raise_for_status()
        token_data = resp.json()
    TOKEN_PATH.write_text(json.dumps(token_data, indent=2), encoding="utf-8")
    return {"status": "CONNECTED", "mode": "READ_ONLY"}


async def _get_valid_access_token() -> Optional[str]:
    """Loads access token and refreshes via refresh_token if present."""
    if not TOKEN_PATH.exists():
        return None
    token_data = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    access_token = token_data.get("access_token")
    refresh_token = token_data.get("refresh_token")
    cfg = _load_client_config()
    if refresh_token and cfg and token_data.get("expires_at", 0) < datetime.now(timezone.utc).timestamp():
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                r = await client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "client_id": cfg["client_id"],
                        "client_secret": cfg["client_secret"],
                        "refresh_token": refresh_token,
                        "grant_type": "refresh_token",
                    },
                )
                if r.status_code == 200:
                    new_tok = r.json()
                    token_data["access_token"] = new_tok["access_token"]
                    token_data["expires_at"] = datetime.now(timezone.utc).timestamp() + int(new_tok.get("expires_in", 3600)) - 60
                    TOKEN_PATH.write_text(json.dumps(token_data, indent=2), encoding="utf-8")
                    access_token = token_data["access_token"]
        except Exception:
            pass
    return access_token


async def sync_central_sheet_all_tabs(spreadsheet_id: str = settings.HTD_CENTRAL_SHEET_ID) -> Dict[str, Any]:
    """Reads all tabs of HTD Central Control Sheet with FORMATTED_VALUE (READ_ONLY, incremental hash)."""
    import hashlib
    access_token = await _get_valid_access_token()
    if not access_token:
        return {"status": "AUTH_REQUIRED", "spreadsheet_id": spreadsheet_id, "mode": "SNAPSHOT_MODE"}

    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=25.0) as client:
        meta_resp = await client.get(f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}", headers=headers)
        if meta_resp.status_code in (401, 403):
            return {"status": "AUTH_REQUIRED", "code": meta_resp.status_code}
        meta_resp.raise_for_status()
        meta = meta_resp.json()
        tab_names = [s["properties"]["title"] for s in meta.get("sheets", [])]
        tabs_synced = []
        for tname in tab_names:
            val_resp = await client.get(
                f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{urllib.parse.quote(tname)}",
                params={"valueRenderOption": "FORMATTED_VALUE"},
                headers=headers,
            )
            if val_resp.status_code == 200:
                rows = val_resp.json().get("values", [])
                c_hash = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
                tabs_synced.append({"tab": tname, "rows": len(rows), "hash": c_hash})

    async with async_session_factory() as session:
        session.add(
            SyncLog(
                source_name=f"gsheet_central:{spreadsheet_id}",
                sync_mode="READ_ONLY",
                records_read=sum(t["rows"] for t in tabs_synced),
                status="SUCCESS",
                details=f"Tabs: {len(tabs_synced)}",
            )
        )
        await session.commit()
    return {"status": "LIVE", "spreadsheet_id": spreadsheet_id, "tabs": tabs_synced}
async def sync_google_sheet_readonly(spreadsheet_id: str, range_name: str = "A1:Z200") -> Dict[str, Any]:
    """Reads spreadsheet metadata & tab rows in READ_ONLY mode using official Google Sheets API v4."""
    if not TOKEN_PATH.exists():
        return {
            "status": "AUTH_REQUIRED",
            "mode": "SNAPSHOT_MODE",
            "message": "Chưa đăng nhập Google OAuth. Dùng chế độ SNAPSHOT_MODE hoặc hoàn tất OAuth trước.",
        }
    token_data = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    access_token = token_data.get("access_token")
    if not access_token:
        return {"status": "AUTH_REQUIRED", "mode": "SNAPSHOT_MODE"}

    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=20.0) as client:
        meta_resp = await client.get(
            f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}",
            headers=headers,
        )
        meta_resp.raise_for_status()
        meta = meta_resp.json()

        val_resp = await client.get(
            f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{urllib.parse.quote(range_name)}",
            headers=headers,
        )
        val_resp.raise_for_status()
        values: List[List[Any]] = val_resp.json().get("values", [])

    async with async_session_factory() as session:
        c = await session.get(Connector, "google_sheets")
        if c:
            c.status = ConnectorStatus.READ_ONLY
            c.mode = "READ_ONLY"
            c.last_checked_at = datetime.now(timezone.utc)
            c.config_notes = f"Synced {meta.get('properties', {}).get('title', spreadsheet_id)}"
            session.add(c)
        session.add(
            SyncLog(
                source_name=f"gsheet:{spreadsheet_id}",
                sync_mode="READ_ONLY",
                records_read=len(values),
                records_upserted=0,
                status="SUCCESS",
                details=f"Title: {meta.get('properties', {}).get('title')}",
            )
        )
        session.add(
            AuditLog(
                actor="system",
                action="GOOGLE_SHEETS_READ_SYNC",
                entity_type="connector",
                entity_id=spreadsheet_id,
                details={"rows": len(values)},
            )
        )
        await session.commit()

    return {
        "status": "READ_ONLY",
        "title": meta.get("properties", {}).get("title"),
        "sheets": [s["properties"]["title"] for s in meta.get("sheets", [])],
        "rows_read": len(values),
    }


async def sync_gsc_readonly(site_url: str = "https://htd.net.vn/", days: int = 28) -> Dict[str, Any]:
    """Reads Google Search Console query performance in READ_ONLY mode."""
    if not TOKEN_PATH.exists():
        return {"status": "AUTH_REQUIRED", "site_url": site_url, "message": "Chưa đăng nhập Google OAuth."}
    token_data = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    access_token = token_data.get("access_token")
    if not access_token:
        return {"status": "AUTH_REQUIRED", "site_url": site_url}

    from datetime import timedelta
    end_d = datetime.now(timezone.utc).date()
    start_d = end_d - timedelta(days=days)
    headers = {"Authorization": f"Bearer {access_token}"}
    encoded_site = urllib.parse.quote(site_url, safe="")
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            f"https://www.googleapis.com/webmasters/v3/sites/{encoded_site}/searchAnalytics/query",
            headers=headers,
            json={"startDate": start_d.isoformat(), "endDate": end_d.isoformat(), "dimensions": ["query", "page"], "rowLimit": 100},
        )
        if resp.status_code in (401, 403):
            return {"status": "AUTH_REQUIRED", "code": resp.status_code, "site_url": site_url}
        resp.raise_for_status()
        rows = resp.json().get("rows", [])

    async with async_session_factory() as session:
        c = await session.get(Connector, "gsc")
        if c:
            c.status = ConnectorStatus.READ_ONLY
            c.last_checked_at = datetime.now(timezone.utc)
            c.config_notes = f"Synced {len(rows)} GSC rows ({site_url})"
            session.add(c)
        session.add(SyncLog(source_name=f"gsc:{site_url}", sync_mode="READ_ONLY", records_read=len(rows), status="SUCCESS"))
        await session.commit()
    return {"status": "READ_ONLY", "site_url": site_url, "rows_read": len(rows)}


async def sync_ga4_readonly(property_id: str) -> Dict[str, Any]:
    """Reads Google Analytics 4 traffic/conversions in READ_ONLY mode."""
    if not TOKEN_PATH.exists():
        return {"status": "AUTH_REQUIRED", "property_id": property_id, "message": "Chưa đăng nhập Google OAuth."}
    token_data = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    access_token = token_data.get("access_token")
    if not access_token:
        return {"status": "AUTH_REQUIRED", "property_id": property_id}

    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            f"https://analyticsdata.googleapis.com/v1beta/properties/{property_id}:runReport",
            headers=headers,
            json={
                "dateRanges": [{"startDate": "28daysAgo", "endDate": "today"}],
                "dimensions": [{"name": "landingPage"}],
                "metrics": [{"name": "sessions"}, {"name": "conversions"}],
                "limit": 100,
            },
        )
        if resp.status_code in (401, 403):
            return {"status": "AUTH_REQUIRED", "code": resp.status_code, "property_id": property_id}
        resp.raise_for_status()
        rows = resp.json().get("rows", [])

    async with async_session_factory() as session:
        c = await session.get(Connector, "ga4")
        if c:
            c.status = ConnectorStatus.READ_ONLY
            c.last_checked_at = datetime.now(timezone.utc)
            c.config_notes = f"Synced {len(rows)} GA4 rows (property {property_id})"
            session.add(c)
        session.add(SyncLog(source_name=f"ga4:{property_id}", sync_mode="READ_ONLY", records_read=len(rows), status="SUCCESS"))
        await session.commit()
    return {"status": "READ_ONLY", "property_id": property_id, "rows_read": len(rows)}
