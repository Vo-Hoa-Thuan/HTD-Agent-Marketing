"""V2.4 Acceptance Tests — Phase C, D, E (Connector Truth, 5 Workflows, Daily Report, PublicPool Guards)."""
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.connectors.registry import enrich_connectors_truth
from backend.engine.marketing_workflows import (
    build_verified_fact_pack,
    generate_v24_daily_report,
    run_deterministic_workflow_check,
)
from backend.models import (
    Agent,
    Approval,
    ApprovalStatus,
    Connector,
    ConnectorStatus,
    ContentItem,
    Keyword,
    Product,
    Project,
    SyncLog,
    Task,
    TaskStatus,
)
from backend.router.public_pool import PublicAIPool


def test_v24_connector_3_attribute_truth():
    rows = [
        Connector(id="woocommerce", name="Woo", category="Ecom", status=ConnectorStatus.NOT_CONNECTED, mode="DISABLED"),
        Connector(id="gemini", name="Gemini", category="AI", status=ConnectorStatus.READ_ONLY, mode="FREE_ONLY"),
        Connector(id="wordpress", name="WP", category="CMS", status=ConnectorStatus.READ_ONLY, mode="READ_ONLY"),
    ]
    logs = [
        SyncLog(id=1, source_name="htd.net.vn/wp-json", sync_mode="READ_ONLY", records_upserted=305, status="SUCCESS"),
    ]
    enriched = {c["id"]: c for c in enrich_connectors_truth(rows, logs, extra_gemini_active=0, extra_gemini_with_key=0)}
    assert enriched["woocommerce"]["permission_mode"] == "DISABLED"
    assert enriched["woocommerce"]["last_check_result"] == "DISABLED"
    assert enriched["woocommerce"]["is_warning"] is False
    assert enriched["gemini"]["last_check_result"] == "CONFIGURED"
    assert enriched["wordpress"]["last_check_result"] == "LIVE_READ_PASS"
    assert enriched["wordpress"]["freshness"]["records_count"] == 305


@pytest.mark.asyncio
async def test_v24_five_workflows_and_daily_report_dedup(tmp_path: Path):
    db_file = tmp_path / "test_v24_wf.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with SessionLocal() as session:
        session.add(Project(id="htd_vn", name="HTD"))
        session.add(Agent(id="agent_03_content_seo", code="CNT", name="Content", title_vi="Content SEO", department="SEO", room_id="cnt_room"))
        session.add(Product(id="p1", sku="HTD-D10 PRO", name="Android Box HTD D10 Pro", category="Android Box ô tô", url="https://htd.net.vn/d10-pro/", source_name="MASTER_PRODUCT.xlsx"))
        session.add(Keyword(id="k1", keyword="android box d10 pro", category="Android Box", source_name="MASTER"))
        session.add(ContentItem(id="c1", title="Đánh giá Android Box D10 Pro", url="https://htd.net.vn/d10-pro/", source_name="WP"))
        session.add(Task(id="t_real", title="Real Task", description="d", assigned_agent_id="agent_03_content_seo", status=TaskStatus.COMPLETED, is_qa_test=False))
        session.add(Task(id="t_qa", title="QA Task", description="d", assigned_agent_id="agent_03_content_seo", status=TaskStatus.COMPLETED, is_qa_test=True))
        session.add(Approval(id="apr_comp", task_id="t_real", requested_by_agent="a", action_type="COMPETITOR_DATA_COLLECT", payload_summary="s", status=ApprovalStatus.PENDING, is_qa_test=False))
        await session.commit()

        pack = await build_verified_fact_pack(session, "D10 Pro")
        assert pack["chosen_product"]["sku"] == "HTD-D10 PRO"

        w1 = await run_deterministic_workflow_check(session, "DAILY_SEO_AUDIT", pack, "")
        assert w1["gsc_28d_vs_prev_28d"] == "CHƯA_CÓ_DỮ_LIỆU_GSC_28_NGÀY"

        w2 = await run_deterministic_workflow_check(session, "CONTENT_OPPORTUNITY", pack, "")
        assert w2["proposals"][0]["classification"] in ("NEW", "UPDATE", "HOLD")

        w3 = await run_deterministic_workflow_check(session, "SOCIAL_SEO", pack, "")
        assert w3["status"] == "DRAFT_NOT_PUBLISHED"
        assert w3["tiktok_30s_script"]["cart_sku_suggestion"] == "HTD-D10 PRO"

        w4 = await run_deterministic_workflow_check(session, "COMPETITOR_GAP", pack, "")
        assert w4["existing_pending_approval_id"] == "apr_comp"

        r1 = await generate_v24_daily_report(session)
        r2 = await generate_v24_daily_report(session)
        assert r1["id"] == r2["id"]
        assert r1["completed_tasks"] == 1  # Excludes t_qa
    await engine.dispose()


@pytest.mark.asyncio
async def test_v24_public_pool_unapproved_zero_calls_and_quota_group(tmp_path: Path):
    from backend.router.a6_service import A6Service
    a6_svc = A6Service(db_path=tmp_path / "a6.sqlite3")
    pool = PublicAIPool(db_path=tmp_path / "pool.sqlite3", a6_svc=a6_svc, read_extra_fn=lambda s: "fake-key-123456" if s in ("GM-01", "GM-02") else None)
    calls = []
    with patch("http.client.HTTPSConnection", side_effect=lambda *a, **k: calls.append(a)):
        res = await pool.run_public_copy(
            job_id="job_unapproved",
            task_type="facebook",
            public_data={"product": "D10 Pro", "public_specs": "Android 13", "topic": "SEO"},
            approved_public=False,
            routing_mode="AUTO",
        )
    assert len(calls) == 0
    assert res["reason"] == "NOT_APPROVED_PUBLIC"
    assert res["provider"] == "OLLAMA_LOCAL"

    st = pool.get_status()
    assert st["extra_slots"]["OA-01"]["excluded_from_auto"] is True
    assert st["extra_slots"]["GM-01"]["quota_group"].startswith("GEMINI:")
