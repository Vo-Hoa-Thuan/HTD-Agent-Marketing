"""Universal Shared Workspace (Phase 01): Task Lock, Idempotency, OCC, Auto-Resume, and Shared Memory."""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import text
from sqlmodel import select

from backend.database import async_session_factory, search_kb_fts
from backend.models import (
    AuditLog,
    SharedMemory,
    Task,
    TaskPriority,
    TaskResult,
    TaskStatus,
    WorkspaceAccount,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def ensure_account(account_id: str, auth_method: str = "mcp_token") -> Dict[str, Any]:
    """Registers or updates an authenticated account (all accounts have identical full permissions)."""
    now = _utcnow()
    async with async_session_factory() as session:
        acc = await session.get(WorkspaceAccount, account_id)
        if not acc:
            acc = WorkspaceAccount(
                account_id=account_id,
                display_name=account_id,
                auth_method=auth_method,
                last_seen_at=now,
            )
        else:
            acc.last_seen_at = now
        session.add(acc)
        await session.commit()
        return acc.model_dump()


async def create_shared_task(
    title: str,
    description: str,
    account_id: str = "local_agent",
    priority: str = "P1",
    assigned_agent_id: str = "agent_01_director",
    idempotency_key: Optional[str] = None,
    request_source: str = "MCP",
    is_qa_test: bool = False,
) -> Dict[str, Any]:
    """Creates a task in Shared Workspace with idempotency & duplicate detection."""
    await ensure_account(account_id)
    dedup_hash = hashlib.sha256(f"{title.strip().lower()}:{description.strip().lower()[:120]}".encode("utf-8")).hexdigest()[:24]

    async with async_session_factory() as session:
        if idempotency_key:
            idem = (
                await session.execute(select(Task).where(Task.idempotency_key == idempotency_key))
            ).scalars().first()
            if idem:
                return {"duplicate": True, "reason": "idempotency_key", "task": idem.model_dump()}

        active_dup = (
            await session.execute(
                select(Task).where(
                    Task.dedup_hash == dedup_hash,
                    Task.status.in_([TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.REVIEWING]),
                )
            )
        ).scalars().first()
        if active_dup:
            return {"duplicate": True, "reason": "active_duplicate", "task": active_dup.model_dump()}

        tid = f"task_{uuid.uuid4().hex[:12]}"
        t = Task(
            id=tid,
            title=title[:140],
            description=description,
            assigned_agent_id=assigned_agent_id,
            priority=TaskPriority(priority) if priority in ("P0", "P1", "P2") else TaskPriority.P1,
            status=TaskStatus.QUEUED,
            account_id=account_id,
            request_source=request_source,
            idempotency_key=idempotency_key,
            dedup_hash=dedup_hash,
            is_qa_test=is_qa_test,
        )
        session.add(t)

        acc = await session.get(WorkspaceAccount, account_id)
        if acc:
            acc.tasks_created += 1
            session.add(acc)

        session.add(
            AuditLog(
                actor=account_id,
                action="SHARED_TASK_CREATED",
                entity_type="task",
                entity_id=tid,
                details={"source": request_source, "priority": priority},
            )
        )
        await session.commit()
        return {"duplicate": False, "task": t.model_dump()}


async def claim_task_lock(
    task_id: str,
    account_id: str,
    expected_version: Optional[int] = None,
    ttl_seconds: int = 300,
) -> Dict[str, Any]:
    """Acquires exclusive Task Lock with Optimistic Concurrency Control (version)."""
    await ensure_account(account_id)
    now = _utcnow()
    async with async_session_factory() as session:
        t = await session.get(Task, task_id)
        if not t:
            return {"ok": False, "error": "TASK_NOT_FOUND"}

        if expected_version is not None and t.version != expected_version:
            return {"ok": False, "error": "VERSION_CONFLICT", "current_version": t.version}

        if t.locked_by and t.locked_by != account_id and t.lock_expires_at:
            exp = t.lock_expires_at.replace(tzinfo=timezone.utc) if t.lock_expires_at.tzinfo is None else t.lock_expires_at
            if exp > now:
                return {"ok": False, "error": "TASK_LOCKED", "locked_by": t.locked_by, "expires_at": exp.isoformat()}

        t.locked_by = account_id
        t.lock_expires_at = now + timedelta(seconds=ttl_seconds)
        t.status = TaskStatus.RUNNING
        t.version += 1
        t.updated_at = now
        session.add(t)
        session.add(
            AuditLog(
                actor=account_id,
                action="TASK_LOCK_CLAIMED",
                entity_type="task",
                entity_id=task_id,
                details={"version": t.version},
            )
        )
        await session.commit()
        return {"ok": True, "task_id": task_id, "locked_by": account_id, "version": t.version}


async def checkpoint_shared_task(
    task_id: str,
    account_id: str,
    checkpoint_data: Dict[str, Any],
    remaining_work: str = "",
) -> Dict[str, Any]:
    """Saves checkpoint and remaining_work so any other account can resume seamlessly."""
    now = _utcnow()
    async with async_session_factory() as session:
        t = await session.get(Task, task_id)
        if not t:
            return {"ok": False, "error": "TASK_NOT_FOUND"}
        if t.locked_by and t.locked_by != account_id and t.lock_expires_at:
            exp = t.lock_expires_at.replace(tzinfo=timezone.utc) if t.lock_expires_at.tzinfo is None else t.lock_expires_at
            if exp > now:
                return {"ok": False, "error": "TASK_LOCKED_BY_OTHER", "locked_by": t.locked_by}

        t.checkpoint_data = {**checkpoint_data, "saved_by": account_id, "saved_at": now.isoformat()}
        t.remaining_work = remaining_work
        t.version += 1
        t.updated_at = now
        session.add(t)
        await session.commit()
        return {"ok": True, "task_id": task_id, "version": t.version, "remaining_work": remaining_work}


async def resume_shared_task(task_id: str, account_id: str) -> Dict[str, Any]:
    """Returns compact context + checkpoint + remaining_work for any account resuming a task."""
    lock_res = await claim_task_lock(task_id, account_id)
    if not lock_res["ok"]:
        return lock_res

    async with async_session_factory() as session:
        t = await session.get(Task, task_id)
        results = (
            await session.execute(select(TaskResult).where(TaskResult.task_id == task_id).order_by(TaskResult.created_at.desc()).limit(2))
        ).scalars().all()
    return {
        "ok": True,
        "task_id": t.id,
        "title": t.title,
        "status": t.status.value,
        "version": t.version,
        "previous_account": t.account_id,
        "resumed_by": account_id,
        "checkpoint_data": t.checkpoint_data,
        "remaining_work": t.remaining_work,
        "recent_results": [{"agent_id": r.agent_id, "summary_vi": r.summary_vi[:300]} for r in results],
    }


async def complete_shared_task(
    task_id: str,
    account_id: str,
    summary_vi: str,
    changes_made: Optional[Dict[str, Any]] = None,
    rollback_ref: Optional[str] = None,
) -> Dict[str, Any]:
    """Marks task completed, releases lock, records result & audit log."""
    now = _utcnow()
    async with async_session_factory() as session:
        t = await session.get(Task, task_id)
        if not t:
            return {"ok": False, "error": "TASK_NOT_FOUND"}
        t.status = TaskStatus.COMPLETED
        t.locked_by = None
        t.lock_expires_at = None
        t.remaining_work = ""
        t.changes_made = changes_made or {}
        t.rollback_ref = rollback_ref
        t.version += 1
        t.updated_at = now
        session.add(t)

        session.add(
            TaskResult(
                id=f"res_{uuid.uuid4().hex[:12]}",
                task_id=task_id,
                agent_id=t.assigned_agent_id,
                model_used=f"shared_account:{account_id}",
                summary_vi=summary_vi,
                structured_output=changes_made or {},
                data_sources_used={"account": account_id},
            )
        )
        acc = await session.get(WorkspaceAccount, account_id)
        if acc:
            acc.tasks_completed += 1
            session.add(acc)
        session.add(
            AuditLog(
                actor=account_id,
                action="SHARED_TASK_COMPLETED",
                entity_type="task",
                entity_id=task_id,
                details={"version": t.version, "rollback_ref": rollback_ref},
            )
        )
        await session.commit()
        return {"ok": True, "task_id": task_id, "status": "COMPLETED", "version": t.version}


async def save_shared_memory(
    topic: str,
    content: str,
    memory_type: str = "finding",
    account_id: str = "local_agent",
    task_id: Optional[str] = None,
    tags: Optional[str] = None,
) -> Dict[str, Any]:
    """Saves shared memory entry and indexes it into FTS5 kb_fts."""
    await ensure_account(account_id)
    mid = f"mem_{uuid.uuid4().hex[:12]}"
    async with async_session_factory() as session:
        mem = SharedMemory(
            id=mid,
            topic=topic[:140],
            memory_type=memory_type,
            content=content[:3000],
            account_id=account_id,
            task_id=task_id,
            tags=tags,
        )
        session.add(mem)
        await session.execute(
            text("INSERT INTO kb_fts (id, topic, category, content, source_name) VALUES (:id, :topic, :cat, :content, :src);"),
            {"id": mid, "topic": topic[:140], "cat": f"shared_memory:{memory_type}", "content": content[:3000], "src": account_id},
        )
        await session.commit()
        return mem.model_dump()


async def search_shared_memory(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """Low-token top-K search across FTS5 kb_fts (includes HTD Central Data + Shared Memory)."""
    hits = await search_kb_fts(query, limit=top_k)
    return [
        {
            "id": h["id"],
            "topic": h["topic"],
            "category": h["category"],
            "snippet": h["content"][:350],
            "source": h["source_name"],
        }
        for h in hits
    ]
