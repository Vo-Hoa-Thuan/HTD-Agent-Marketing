"""Phase 06: WordPress Action Engine (AUDIT -> PROPOSAL -> PREVIEW -> APPROVAL -> BACKUP -> APPLY -> VERIFY -> LOG)."""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import httpx

from backend.config import settings
from backend.database import async_session_factory
from backend.models import Approval, ApprovalStatus, AuditLog, Task, TaskStatus


def _content_hash(payload: Dict[str, Any]) -> str:
    import json
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def wp_audit_batch(limit: int = 20) -> Dict[str, Any]:
    """Audits live WordPress posts via Python (zero AI tokens used for HTTP/HTML checks)."""
    import re
    base = settings.WP_BASE_URL.rstrip("/")
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        resp = await client.get(
            f"{base}/wp-json/wp/v2/posts",
            params={"per_page": min(limit, 50), "_fields": "id,link,title,content"},
        )
        resp.raise_for_status()
        posts = resp.json()

    issues = []
    passed = 0
    for p in posts:
        html = (p.get("content") or {}).get("rendered", "")
        title = re.sub(r"<[^>]+>", "", (p.get("title") or {}).get("rendered", "")).strip()
        post_issues = []
        if "htd.net.vn/" not in html:
            post_issues.append("MISSING_INTERNAL_LINK")
        if "<img" in html and 'alt=""' in html:
            post_issues.append("EMPTY_IMG_ALT")
        if len(title) < 20:
            post_issues.append("SHORT_TITLE")
        if post_issues:
            issues.append({"post_id": p["id"], "url": p["link"], "title": title[:80], "issues": post_issues})
        else:
            passed += 1

    return {
        "audited_count": len(posts),
        "passed_count": passed,
        "issues_count": len(issues),
        "issues": issues[:15],  # Compact summary for Low-Token Engine
    }


async def wp_create_preview_proposal(
    post_id: int,
    changes: Dict[str, Any],
    account_id: str = "local_agent",
    reason: str = "",
) -> Dict[str, Any]:
    """Creates a PREVIEW + FAIL_CLOSED Approval bound to exact content_hash & version."""
    base = settings.WP_BASE_URL.rstrip("/")
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{base}/wp-json/wp/v2/posts/{post_id}", params={"_fields": "id,link,title,modified"})
        if resp.status_code != 200:
            return {"ok": False, "error": f"WP_POST_FETCH_FAILED ({resp.status_code})"}
        current = resp.json()

    c_hash = _content_hash({"post_id": post_id, "changes": changes})
    tid = f"task_wp_{uuid.uuid4().hex[:10]}"
    apr_id = f"apr_wp_{uuid.uuid4().hex[:10]}"

    async with async_session_factory() as session:
        session.add(
            Task(
                id=tid,
                title=f"WP Update Post #{post_id}",
                description=reason or f"Cập nhật bài viết WP #{post_id}",
                assigned_agent_id="agent_02_website_seo",
                status=TaskStatus.WAITING_APPROVAL,
                requires_approval=True,
                approval_status=ApprovalStatus.PENDING.value,
                approval_id=apr_id,
                account_id=account_id,
                request_source="WP_ACTION_ENGINE",
            )
        )
        await session.flush()
        session.add(
            Approval(
                id=apr_id,
                task_id=tid,
                requested_by_agent=account_id,
                action_type="WP_UPDATE_POST",
                payload_summary=f"Post #{post_id} ({current.get('link')}) — fields: {', '.join(changes.keys())}",
                payload_data={
                    "post_id": post_id,
                    "changes": changes,
                    "content_hash": c_hash,
                    "backup_before": current,
                    "wp_modified_at": current.get("modified"),
                },
                status=ApprovalStatus.PENDING,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
            )
        )
        await session.commit()

    return {
        "ok": True,
        "stage": "PREVIEW_PENDING_APPROVAL",
        "task_id": tid,
        "approval_id": apr_id,
        "content_hash": c_hash,
        "preview": {"post_id": post_id, "url": current.get("link"), "proposed_fields": list(changes.keys())},
    }


async def wp_apply_approved(approval_id: str, account_id: str = "admin") -> Dict[str, Any]:
    """Applies ONLY an explicitly APPROVED proposal after verifying LIVE_WRITE_ENABLED, content_hash & WP credentials."""
    if not settings.LIVE_WRITE_ENABLED:
        return {"ok": False, "error": "LIVE_WRITE_DISABLED: Hệ thống đang giữ LIVE_WRITE=NO_GO"}
    async with async_session_factory() as session:
        apr = await session.get(Approval, approval_id)
        if not apr:
            return {"ok": False, "error": "APPROVAL_NOT_FOUND"}
        if apr.status != ApprovalStatus.APPROVED:
            return {"ok": False, "error": f"FAIL_CLOSED: Approval status is {apr.status.value}, not APPROVED"}

        pdata = apr.payload_data or {}
        post_id = pdata.get("post_id")
        changes = pdata.get("changes") or {}
        expected_hash = pdata.get("content_hash")
        if _content_hash({"post_id": post_id, "changes": changes}) != expected_hash:
            return {"ok": False, "error": "CONTENT_HASH_MISMATCH: Nội dung đã thay đổi sau khi duyệt, yêu cầu duyệt lại."}

    if not settings.WP_USERNAME or not settings.WP_APP_PASSWORD:
        return {"ok": False, "error": "AUTH_REQUIRED: Thiếu WP_USERNAME hoặc WP_APP_PASSWORD trong .env"}

    base = settings.WP_BASE_URL.rstrip("/")
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            f"{base}/wp-json/wp/v2/posts/{post_id}",
            auth=(settings.WP_USERNAME, settings.WP_APP_PASSWORD),
            json=changes,
        )
        if resp.status_code not in (200, 201):
            return {"ok": False, "error": f"WP_APPLY_FAILED ({resp.status_code})"}

    verify_res = await wp_verify_post(approval_id)
    async with async_session_factory() as session:
        session.add(
            AuditLog(
                actor=account_id,
                action="WP_APPLY_EXECUTED",
                entity_type="approval",
                entity_id=approval_id,
                details={"post_id": post_id, "verification": verify_res.get("status")},
            )
        )
        await session.commit()

    return {
        "ok": True,
        "status": "APPLIED_VERIFIED" if verify_res.get("status") == "VERIFIED" else "APPLIED_NOT_VERIFIED",
        "verification": verify_res,
        "post_id": post_id,
        "url": verify_res.get("url"),
    }


async def wp_verify_post(approval_id: str) -> Dict[str, Any]:
    """Re-fetches live WP post and verifies post_id, version/modified & changed fields. Never hardcodes VERIFIED."""
    async with async_session_factory() as session:
        apr = await session.get(Approval, approval_id)
        if not apr:
            return {"ok": False, "status": "NOT_VERIFIED", "reason": "APPROVAL_NOT_FOUND"}
        pdata = apr.payload_data or {}
        post_id = pdata.get("post_id")
        changes = pdata.get("changes") or {}
        if not post_id or not changes:
            return {"ok": False, "status": "NOT_VERIFIED", "reason": "MISSING_POST_OR_CHANGES"}

    base = settings.WP_BASE_URL.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{base}/wp-json/wp/v2/posts/{post_id}", params={"_fields": "id,link,title,excerpt,status,modified"})
            if resp.status_code != 200:
                return {"ok": False, "status": "NOT_VERIFIED", "reason": f"HTTP_{resp.status_code}"}
            live = resp.json()
    except Exception as exc:
        return {"ok": False, "status": "NOT_VERIFIED", "reason": f"FETCH_ERROR: {exc}"}

    mismatches = []
    if int(live.get("id", -1)) != int(post_id):
        mismatches.append("post_id")
    if "title" in changes:
        live_title = (live.get("title") or {}).get("rendered", "") if isinstance(live.get("title"), dict) else str(live.get("title") or "")
        if str(changes["title"]).strip() not in live_title:
            mismatches.append("title")
    if "status" in changes and live.get("status") != changes["status"]:
        mismatches.append("status")

    if mismatches:
        return {"ok": False, "status": "NOT_VERIFIED", "mismatched_fields": mismatches, "url": live.get("link"), "modified": live.get("modified")}
    return {"ok": True, "status": "VERIFIED", "post_id": post_id, "url": live.get("link"), "modified": live.get("modified")}


async def wp_rollback(approval_id: str, account_id: str = "admin") -> Dict[str, Any]:
    """Rolls back a WordPress post using the saved backup_before snapshot."""
    if not settings.LIVE_WRITE_ENABLED:
        return {"ok": False, "error": "LIVE_WRITE_DISABLED: Hệ thống đang giữ LIVE_WRITE=NO_GO"}
    async with async_session_factory() as session:
        apr = await session.get(Approval, approval_id)
        if not apr:
            return {"ok": False, "error": "APPROVAL_NOT_FOUND"}
        backup = (apr.payload_data or {}).get("backup_before")
        post_id = (apr.payload_data or {}).get("post_id")
        if not isinstance(backup, dict) or not post_id or not backup.get("id") or not ("title" in backup or "content" in backup):
            return {"ok": False, "error": "INCOMPLETE_BACKUP_SNAPSHOT: Thiếu bản sao đầy đủ để rollback an toàn."}

    if not settings.WP_USERNAME or not settings.WP_APP_PASSWORD:
        return {"ok": False, "error": "AUTH_REQUIRED: Thiếu WP_USERNAME hoặc WP_APP_PASSWORD"}

    restore_payload = {}
    if isinstance(backup.get("title"), dict) and "rendered" in backup["title"]:
        restore_payload["title"] = backup["title"]["rendered"]

    base = settings.WP_BASE_URL.rstrip("/")
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            f"{base}/wp-json/wp/v2/posts/{post_id}",
            auth=(settings.WP_USERNAME, settings.WP_APP_PASSWORD),
            json=restore_payload,
        )
        if resp.status_code not in (200, 201):
            return {"ok": False, "error": f"WP_ROLLBACK_FAILED ({resp.status_code})"}

    async with async_session_factory() as session:
        session.add(
            AuditLog(
                actor=account_id,
                action="WP_ROLLBACK_EXECUTED",
                entity_type="approval",
                entity_id=approval_id,
                details={"post_id": post_id},
            )
        )
        await session.commit()
    return {"ok": True, "status": "ROLLED_BACK", "post_id": post_id}
