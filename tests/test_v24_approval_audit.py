"""V2.4 Unit Tests — Phase B: Approval Reconciliation & LIVE_WRITE/VERIFIED Guards."""
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.engine.approval_audit import audit_approvals
from backend.engine.wp_action_engine import wp_apply_approved, wp_rollback, wp_verify_post
from backend.models import Agent, Approval, ApprovalStatus, Project, Task, TaskStatus


@pytest.mark.asyncio
async def test_v24_approval_reconciliation_6_tickets_and_orphan(tmp_path: Path):
    db_file = tmp_path / "test_v24_apr.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    now = datetime(2026, 12, 27, 13, 0, 0, tzinfo=timezone.utc)

    async with SessionLocal() as session:
        session.add(Project(id="htd_vn", name="HTD"))
        session.add(Agent(id="agent_02_website_seo", code="SEO", name="Web SEO", title_vi="Website SEO", department="SEO", room_id="seo_room"))
        # Valid waiting task (shared by 2 valid candidate approvals)
        session.add(Task(id="t_valid", title="Update D10 Pro", description="d", assigned_agent_id="agent_02_website_seo", status=TaskStatus.WAITING_APPROVAL, is_qa_test=False))
        # QA task
        session.add(Task(id="t_qa", title="QA Task", description="d", assigned_agent_id="agent_02_website_seo", status=TaskStatus.WAITING_APPROVAL, is_qa_test=True))
        # Expired task
        session.add(Task(id="t_exp", title="Expired Task", description="d", assigned_agent_id="agent_02_website_seo", status=TaskStatus.WAITING_APPROVAL, is_qa_test=False))
        # Status mismatch task (COMPLETED instead of WAITING_APPROVAL)
        session.add(Task(id="t_done", title="Done Task", description="d", assigned_agent_id="agent_02_website_seo", status=TaskStatus.COMPLETED, is_qa_test=False))
        # Orphan WAITING_APPROVAL task with NO pending approval
        session.add(Task(id="t_orphan", title="Orphan Task", description="d", assigned_agent_id="agent_02_website_seo", status=TaskStatus.WAITING_APPROVAL, is_qa_test=False))

        # 6 PENDING approvals:
        session.add(Approval(id="a_qa", task_id="t_qa", requested_by_agent="a", action_type="WP_PUBLISH", payload_summary="qa", status=ApprovalStatus.PENDING, is_qa_test=True))
        session.add(Approval(id="a_exp", task_id="t_exp", requested_by_agent="a", action_type="WP_PUBLISH", payload_summary="exp", status=ApprovalStatus.PENDING, is_qa_test=False, expires_at=now - timedelta(hours=1)))
        session.add(Approval(id="a_missing", task_id="t_nonexistent", requested_by_agent="a", action_type="WP_PUBLISH", payload_summary="missing", status=ApprovalStatus.PENDING, is_qa_test=False, expires_at=now + timedelta(hours=5)))
        session.add(Approval(id="a_mismatch", task_id="t_done", requested_by_agent="a", action_type="WP_PUBLISH", payload_summary="mismatch", status=ApprovalStatus.PENDING, is_qa_test=False, expires_at=now + timedelta(hours=5)))
        session.add(Approval(id="a_cand1", task_id="t_valid", requested_by_agent="a", action_type="WP_UPDATE_POST", payload_summary="cand1", payload_data={"post_id": 10, "content_hash": "h1"}, status=ApprovalStatus.PENDING, is_qa_test=False, expires_at=now + timedelta(hours=5)))
        session.add(Approval(id="a_cand2", task_id="t_valid", requested_by_agent="a", action_type="SHEETS_WRITE", payload_summary="cand2", payload_data={"post_id": 11, "content_hash": "h2"}, status=ApprovalStatus.PENDING, is_qa_test=False, expires_at=now + timedelta(hours=5)))
        await session.commit()

        res = await audit_approvals(session, include_qa=False, now=now)
        assert res["raw_pending"] == 6
        assert res["review_candidates_count"] == 2
        assert res["unique_candidate_tasks"] == 1
        assert res["buckets"]["QA"]["tickets"] == 1
        assert res["buckets"]["EXPIRED"]["tickets"] == 1
        assert res["buckets"]["MISSING_TASK"]["tickets"] == 1
        assert res["buckets"]["STATUS_MISMATCH"]["tickets"] == 1
        assert res["orphan_waiting_tasks"]["real_count"] == 1
        assert res["orphan_waiting_tasks"]["real_items"][0]["task_id"] == "t_orphan"
    await engine.dispose()


@pytest.mark.asyncio
async def test_v24_live_write_nogo_and_verify():
    r_apply = await wp_apply_approved("apr_any")
    assert r_apply["ok"] is False and "LIVE_WRITE_DISABLED" in r_apply["error"]
    r_rb = await wp_rollback("apr_any")
    assert r_rb["ok"] is False and "LIVE_WRITE_DISABLED" in r_rb["error"]
    # Verify returns NOT_VERIFIED when approval does not exist
    r_ver = await wp_verify_post("apr_missing_xyz")
    assert r_ver["ok"] is False and r_ver["status"] == "NOT_VERIFIED"
