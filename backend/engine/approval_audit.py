"""V2.4 Approval Reconciliation & Audit Engine (Single Source of Truth for Tab 1, 5, 12, MCP)."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.models import Approval, ApprovalStatus, Task, TaskStatus

BUCKET_ORDER = (
    "QA",
    "MISSING_TASK",
    "UNKNOWN_QA",
    "BAD_DATE",
    "EXPIRED",
    "STATUS_MISMATCH",
    "REVIEW_CANDIDATE",
)


def _parse_dt(val: Any) -> Tuple[Optional[datetime], bool]:
    """Returns (aware_utc_dt_or_None, is_bad_date)."""
    if val is None or val == "":
        return None, False
    if isinstance(val, datetime):
        dt = val if val.tzinfo else val.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), False
    try:
        s = str(val).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), False
    except Exception:
        return None, True


def classify_pending_approval(
    apr: Approval,
    task: Optional[Task],
    now: Optional[datetime] = None,
) -> Tuple[str, Optional[datetime]]:
    """Classifies a PENDING approval into exactly one V2.4 bucket."""
    now_utc = now or datetime.now(timezone.utc)
    a_qa = getattr(apr, "is_qa_test", None)
    t_qa = getattr(task, "is_qa_test", None) if task is not None else None

    if a_qa is True or a_qa == 1 or t_qa is True or t_qa == 1:
        return "QA", None
    if task is None:
        return "MISSING_TASK", None
    if a_qa is None or t_qa is None:
        return "UNKNOWN_QA", None

    exp_dt, bad_date = _parse_dt(apr.expires_at)
    if bad_date:
        return "BAD_DATE", None
    if exp_dt is not None and exp_dt <= now_utc:
        return "EXPIRED", exp_dt

    t_status = task.status.value if hasattr(task.status, "value") else str(task.status)
    if t_status != TaskStatus.WAITING_APPROVAL.value:
        return "STATUS_MISMATCH", exp_dt

    return "REVIEW_CANDIDATE", exp_dt


def _approval_scope(action_type: str, payload_data: Dict[str, Any]) -> str:
    if payload_data.get("verified_at"):
        return "VERIFIED"
    if action_type in ("WP_PUBLISH", "WP_UPDATE_POST", "WP_ROLLBACK", "SHEETS_WRITE", "SOCIAL_POST"):
        return "PRODUCTION_APPLY"
    if action_type in ("PUBLIC_AI_SEND", "AI_EXTERNAL_SEND"):
        return "AI_SEND_ALLOWED"
    return "CONTENT_REVIEW"


def _risk_score(apr: Approval, task: Optional[Task], now_utc: datetime) -> Tuple[int, float]:
    scope = _approval_scope(apr.action_type, apr.payload_data or {})
    risk = {"PRODUCTION_APPLY": 4, "AI_SEND_ALLOWED": 3, "CONTENT_REVIEW": 2, "VERIFIED": 1}.get(scope, 2)
    prio = 2
    if task is not None:
        p = task.priority.value if hasattr(task.priority, "value") else str(task.priority)
        prio = {"P0": 3, "P1": 2, "P2": 1}.get(p, 2)
    created_dt, _ = _parse_dt(apr.created_at)
    age_h = max(0.0, (now_utc - created_dt).total_seconds() / 3600.0) if created_dt else 0.0
    return (risk * 10 + prio * 3), round(age_h, 1)


async def audit_approvals(
    session: AsyncSession,
    include_qa: bool = False,
    bucket_filter: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Computes full V2.4 approval reconciliation across Tab 1, Tab 5, Tab 12 & MCP."""
    now_utc = now or datetime.now(timezone.utc)
    approvals = (await session.execute(select(Approval).order_by(Approval.created_at.desc()))).scalars().all()
    tasks = (await session.execute(select(Task))).scalars().all()
    task_map = {t.id: t for t in tasks}

    buckets: Dict[str, Dict[str, Any]] = {
        b: {"tickets": 0, "task_ids": set()} for b in BUCKET_ORDER
    }
    pending_rows: List[Dict[str, Any]] = []
    dup_groups: Dict[Tuple[Any, ...], List[str]] = {}
    pending_valid_task_ids = set()

    for apr in approvals:
        st_val = apr.status.value if hasattr(apr.status, "value") else str(apr.status)
        if st_val != ApprovalStatus.PENDING.value:
            continue
        task = task_map.get(apr.task_id)
        bucket, exp_dt = classify_pending_approval(apr, task, now=now_utc)
        buckets[bucket]["tickets"] += 1
        if apr.task_id:
            buckets[bucket]["task_ids"].add(apr.task_id)
        if bucket == "REVIEW_CANDIDATE" and apr.task_id:
            pending_valid_task_ids.add(apr.task_id)

        pdata = apr.payload_data or {}
        target_obj = str(pdata.get("post_id") or pdata.get("url") or pdata.get("sku") or apr.task_id)
        c_hash = str(pdata.get("content_hash") or "")
        ver = str(pdata.get("version") or (task.version if task else 1))
        dup_key = (target_obj, apr.action_type, ver, c_hash)
        dup_groups.setdefault(dup_key, []).append(apr.id)

        score, age_h = _risk_score(apr, task, now_utc)
        created_dt, _ = _parse_dt(apr.created_at)
        has_expiry = apr.expires_at is not None
        row = {
            **apr.model_dump(),
            "bucket": bucket,
            "task_status": (task.status.value if hasattr(task.status, "value") else str(task.status)) if task else None,
            "task_title": task.title if task else None,
            "owner": (task.assigned_agent_id if task else apr.requested_by_agent),
            "source": (task.request_source if task else "APPROVAL_ENGINE"),
            "reason": apr.payload_summary,
            "before_after": {
                "before": pdata.get("backup_before") or pdata.get("before"),
                "after": pdata.get("changes") or pdata.get("after"),
            },
            "approval_scope": _approval_scope(apr.action_type, pdata),
            "version": ver,
            "content_hash": c_hash or None,
            "has_expiry": has_expiry,
            "age_hours": age_h,
            "priority_score": score,
            "created_at_iso": created_dt.isoformat() if created_dt else None,
            "expires_at_iso": exp_dt.isoformat() if exp_dt else None,
        }
        pending_rows.append(row)

    # Reverse check: WAITING_APPROVAL tasks lacking a PENDING approval
    orphan_waiting_real = []
    orphan_waiting_qa = []
    pending_task_ids_all = {r["task_id"] for r in pending_rows}
    for t in tasks:
        t_st = t.status.value if hasattr(t.status, "value") else str(t.status)
        if t_st == TaskStatus.WAITING_APPROVAL.value and t.id not in pending_task_ids_all:
            item = {"task_id": t.id, "title": t.title, "is_qa_test": bool(t.is_qa_test)}
            if t.is_qa_test:
                orphan_waiting_qa.append(item)
            else:
                orphan_waiting_real.append(item)

    suspected_duplicates = [
        {"key": list(k), "approval_ids": ids, "count": len(ids)}
        for k, ids in dup_groups.items()
        if len(ids) > 1
    ]

    candidates = [r for r in pending_rows if r["bucket"] == "REVIEW_CANDIDATE"]
    candidates_sorted = sorted(candidates, key=lambda x: (-x["priority_score"], -x["age_hours"]))

    filtered = pending_rows
    if bucket_filter and bucket_filter != "ALL":
        filtered = [r for r in filtered if r["bucket"] == bucket_filter]
    elif not include_qa:
        filtered = [r for r in filtered if r["bucket"] != "QA"]

    bucket_summary = {
        b: {"tickets": buckets[b]["tickets"], "unique_tasks": len(buckets[b]["task_ids"])}
        for b in BUCKET_ORDER
    }
    raw_pending = sum(buckets[b]["tickets"] for b in BUCKET_ORDER)
    oldest_candidate_age = max((r["age_hours"] for r in candidates), default=0.0)
    oldest_non_qa_age = max((r["age_hours"] for r in pending_rows if r["bucket"] != "QA"), default=0.0)

    return {
        "raw_pending": raw_pending,
        "review_candidates_count": len(candidates),
        "unique_candidate_tasks": len(pending_valid_task_ids),
        "no_expiry_candidates": sum(1 for r in candidates if not r["has_expiry"]),
        "buckets": bucket_summary,
        "excluded_reasons": {
            b: bucket_summary[b]["tickets"]
            for b in ("QA", "EXPIRED", "MISSING_TASK", "UNKNOWN_QA", "BAD_DATE", "STATUS_MISMATCH")
            if bucket_summary[b]["tickets"] > 0
        },
        "orphan_waiting_tasks": {
            "real_count": len(orphan_waiting_real),
            "qa_count": len(orphan_waiting_qa),
            "real_items": orphan_waiting_real[:10],
            "qa_items": orphan_waiting_qa[:10],
        },
        "suspected_duplicates": suspected_duplicates,
        "oldest_candidate_age_hours": oldest_candidate_age,
        "oldest_non_qa_age_hours": oldest_non_qa_age,
        "top5_priorities": candidates_sorted[:5],
        "approvals": filtered,
    }
