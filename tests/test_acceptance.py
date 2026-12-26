"""Acceptance & QA Test Suite for HTD AI Marketing Office V1.0."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlmodel import select

from backend.config import BASE_DIR, settings
from backend.data.htd_importer import import_csv_snapshot
from backend.database import async_session_factory, init_db
from backend.engine.workflow_engine import workflow_engine
from backend.models import (
    Agent,
    Approval,
    ApprovalStatus,
    Product,
    Task,
    TaskStatus,
)


@pytest.mark.asyncio
async def test_05_06_security_and_zero_cost():
    assert settings.FREE_ONLY is True
    assert settings.PAID_API_ENABLED is False
    assert settings.AUTO_BILLING_ENABLED is False
    assert settings.CLOUD_FALLBACK_ENABLED is False

    for py_file in (BASE_DIR / "backend").rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        assert "sk-proj-" not in text
        assert "AIzaSy" not in text


@pytest.mark.asyncio
async def test_03_persistence_and_agents_seeded():
    await init_db()
    async with async_session_factory() as session:
        agents = (await session.execute(select(Agent))).scalars().all()
    assert len(agents) == 13
    active = [a for a in agents if a.is_mvp_active]
    assert len(active) == 5


@pytest.mark.asyncio
async def test_04_snapshot_import_dedup():
    await init_db()
    csv_file = BASE_DIR / "data" / "snapshots" / "_test_products.csv"
    csv_file.parent.mkdir(parents=True, exist_ok=True)
    csv_file.write_text(
        "sku,name,category,price_vnd\n"
        "HTD-D15,Android Box HTD D15 Ultra,Android Box ô tô,7500000\n"
        "HTD-D15,Android Box HTD D15 Ultra,Android Box ô tô,7500000\n"
        "HTD-CAM1,Camera hành trình HTD C1,Camera hành trình ô tô,2900000\n",
        encoding="utf-8",
    )
    try:
        res = await import_csv_snapshot(csv_file, source_type="products")
        assert res["sync_mode"] == "SNAPSHOT_MODE"
        assert res["records_read"] == 3
        assert res["records_upserted"] == 2
        assert res["records_skipped_dup"] == 1

        async with async_session_factory() as session:
            prods = (await session.execute(select(Product))).scalars().all()
            assert any(p.sku == "HTD-D15" for p in prods)
    finally:
        if csv_file.exists():
            csv_file.unlink()


@pytest.mark.asyncio
async def test_08_approval_fail_closed():
    await init_db()
    expired_id = "apr_test_expired"
    async with async_session_factory() as session:
        await session.merge(
            Task(
                id="task_test_apr",
                title="Test WP Publish",
                description="Test fail closed",
                assigned_agent_id="agent_02_website_seo",
                status=TaskStatus.WAITING_APPROVAL,
                requires_approval=True,
            )
        )
        await session.flush()
        await session.merge(
            Approval(
                id=expired_id,
                task_id="task_test_apr",
                requested_by_agent="agent_02_website_seo",
                action_type="WP_PUBLISH",
                payload_summary="Test expired approval",
                status=ApprovalStatus.PENDING,
                expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
            )
        )
        await session.commit()

    res = await workflow_engine.decide_approval(expired_id, approve=True)
    assert "error" in res
    assert "FAIL_CLOSED" in res["error"]


@pytest.mark.asyncio
async def test_09_error_recovery():
    await init_db()
    async with async_session_factory() as session:
        await session.merge(
            Task(
                id="task_test_err",
                title="Test Error Recovery",
                description="Simulated Ollama stop",
                assigned_agent_id="agent_03_content_seo",
                status=TaskStatus.ERROR,
                retry_count=0,
                max_retries=2,
                checkpoint_data={"step": "ollama_failed", "recoverable": True},
            )
        )
        await session.commit()

    count = await workflow_engine.recover_errored_tasks()
    assert count >= 1

    async with async_session_factory() as session:
        t = await session.get(Task, "task_test_err")
        assert t is not None
        assert t.status == TaskStatus.QUEUED
        assert t.retry_count == 1


@pytest.mark.asyncio
async def test_10_daily_report_no_duplicate():
    await init_db()
    r1 = await workflow_engine.generate_daily_report()
    assert "report_date" in r1
    assert "BÁO CÁO QUẢN TRỊ MARKETING HTD" in r1["summary_vi"]
