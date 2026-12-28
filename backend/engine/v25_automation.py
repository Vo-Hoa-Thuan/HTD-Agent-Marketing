"""V2.5 Phase 7 & 8: Automation Center & 7/14/28-Day Business Performance Tracking."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.config import BASE_DIR
from backend.models import AuditLog

SCHEDULES_FILE = BASE_DIR / "data" / "automation_schedules.json"
CLAIMS_DB = BASE_DIR / "data" / "htd_office.db"

DEFAULT_SCHEDULES = [
    {"id": "data_sync", "time": "07:30", "name": "Đồng bộ dữ liệu (Changed-only)", "workflow": "DATA_SYNC", "enabled": False, "last_run_date": None},
    {"id": "morning_report", "time": "08:00", "name": "Báo cáo đầu ngày", "workflow": "MORNING_REPORT", "enabled": False, "last_run_date": None},
    {"id": "seo_audit", "time": "08:30", "name": "SEO Audit", "workflow": "DAILY_SEO_AUDIT", "enabled": False, "last_run_date": None},
    {"id": "content_opp", "time": "09:00", "name": "Content Opportunity", "workflow": "CONTENT_OPPORTUNITY", "enabled": False, "last_run_date": None},
    {"id": "social_intel", "time": "10:00", "name": "Social Intelligence", "workflow": "SOCIAL_SEO", "enabled": False, "last_run_date": None},
    {"id": "competitor_gap", "time": "13:30", "name": "Competitor Gap", "workflow": "COMPETITOR_GAP", "enabled": False, "last_run_date": None},
    {"id": "content_qa", "time": "15:00", "name": "Content QA", "workflow": "CONTENT_QA", "enabled": False, "last_run_date": None},
    {"id": "mgmt_report", "time": "17:15", "name": "Management Report", "workflow": "DAILY_MANAGEMENT_REPORT", "enabled": False, "last_run_date": None},
]


def load_automation_schedules() -> List[Dict[str, Any]]:
    if not SCHEDULES_FILE.exists():
        SCHEDULES_FILE.parent.mkdir(parents=True, exist_ok=True)
        SCHEDULES_FILE.write_text(json.dumps(DEFAULT_SCHEDULES, ensure_ascii=False, indent=2), encoding="utf-8")
        return [dict(x) for x in DEFAULT_SCHEDULES]
    try:
        return json.loads(SCHEDULES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return [dict(x) for x in DEFAULT_SCHEDULES]


def update_automation_schedule(schedule_id: str, enabled: bool = None, time_hhmm: str = None) -> List[Dict[str, Any]]:
    items = load_automation_schedules()
    for item in items:
        if item["id"] == schedule_id:
            if enabled is not None:
                item["enabled"] = bool(enabled)
            if time_hhmm and len(time_hhmm) == 5 and ":" in time_hhmm:
                item["time"] = time_hhmm
    SCHEDULES_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    return items


def _ensure_claims_table(cx: sqlite3.Connection) -> None:
    cx.execute(
        """CREATE TABLE IF NOT EXISTS scheduler_claims (
            schedule_id TEXT NOT NULL,
            scope TEXT NOT NULL,
            run_date TEXT NOT NULL,
            status TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (schedule_id, scope, run_date)
        )"""
    )


def claim_schedule_run(
    schedule_id: str,
    run_date: str,
    scope: str = "default",
    db_path: Optional[Path] = None,
) -> bool:
    """Atomic SQLite claim (BEGIN IMMEDIATE) preventing duplicate concurrent/restart runs."""
    items = load_automation_schedules()
    sched = next((x for x in items if x["id"] == schedule_id), None)
    if not sched or not sched.get("enabled"):
        return False

    target_db = Path(db_path) if db_path else CLAIMS_DB
    target_db.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(target_db, timeout=5, isolation_level=None)
    try:
        cx.execute("BEGIN IMMEDIATE")
        _ensure_claims_table(cx)
        row = cx.execute(
            "SELECT status FROM scheduler_claims WHERE schedule_id=? AND scope=? AND run_date=?",
            (schedule_id, scope, run_date),
        ).fetchone()
        if row and row[0] in ("RUNNING", "DONE"):
            cx.rollback()
            return False
        now_iso = datetime.now(timezone.utc).isoformat()
        cx.execute(
            "INSERT INTO scheduler_claims(schedule_id, scope, run_date, status, updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(schedule_id, scope, run_date) DO UPDATE SET status='RUNNING', updated_at=excluded.updated_at",
            (schedule_id, scope, run_date, "RUNNING", now_iso),
        )
        cx.commit()
        return True
    finally:
        cx.close()


def finish_schedule_run(
    schedule_id: str,
    run_date: str,
    success: bool,
    scope: str = "default",
    db_path: Optional[Path] = None,
) -> None:
    """Marks a claimed schedule run DONE (only on actual success) or FAILED (allowing retry)."""
    target_db = Path(db_path) if db_path else CLAIMS_DB
    cx = sqlite3.connect(target_db, timeout=5, isolation_level=None)
    try:
        cx.execute("BEGIN IMMEDIATE")
        _ensure_claims_table(cx)
        status = "DONE" if success else "FAILED"
        cx.execute(
            "UPDATE scheduler_claims SET status=?, updated_at=? WHERE schedule_id=? AND scope=? AND run_date=?",
            (status, datetime.now(timezone.utc).isoformat(), schedule_id, scope, run_date),
        )
        cx.commit()
    finally:
        cx.close()
    if success:
        items = load_automation_schedules()
        for item in items:
            if item["id"] == schedule_id:
                item["last_run_date"] = run_date
        SCHEDULES_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def mark_schedule_ran_today(schedule_id: str, today_vn: str) -> bool:
    """Legacy-compatible wrapper using atomic claim + immediate completion."""
    if not claim_schedule_run(schedule_id, today_vn):
        return False
    finish_schedule_run(schedule_id, today_vn, success=True)
    return True


async def get_business_performance(session: AsyncSession) -> Dict[str, Any]:
    """Phase 8: Tracks applied proposals at 7, 14, 28 days (never fabricates revenue/conversions)."""
    now = datetime.now(timezone.utc)
    audits = (
        await session.execute(select(AuditLog).where(AuditLog.action == "WP_APPLY_EXECUTED").order_by(AuditLog.id.desc()).limit(50))
    ).scalars().all()

    tracked = []
    for a in audits:
        dt = a.created_at if a.created_at.tzinfo else a.created_at.replace(tzinfo=timezone.utc)
        days_elapsed = max(0, (now - dt).days)
        tracked.append({
            "approval_id": a.entity_id,
            "applied_at": dt.isoformat(),
            "days_elapsed": days_elapsed,
            "milestones": {
                "d7": "READY" if days_elapsed >= 7 else f"Còn {7 - days_elapsed} ngày",
                "d14": "READY" if days_elapsed >= 14 else f"Còn {14 - days_elapsed} ngày",
                "d28": "READY" if days_elapsed >= 28 else f"Còn {28 - days_elapsed} ngày",
            },
            "metrics": {
                "traffic": "Chưa đo được (chờ GSC/GA4)",
                "lead": "Chưa đo được",
                "conversion": "Chưa đo được",
                "revenue": "Chưa đo được (không suy diễn)",
            },
        })

    return {
        "applied_count": len(tracked),
        "items": tracked,
        "note": "Chỉ đo hiệu suất 7/14/28 ngày sau khi đề xuất được áp dụng thực tế; không suy diễn doanh thu khi thiếu dữ liệu.",
    }

