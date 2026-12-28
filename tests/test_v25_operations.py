"""V2.5 Acceptance Tests — Phases 1..9 (Real Marketing Operations + D10 Pro Campaign)."""
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.engine.v25_automation import (
    DEFAULT_SCHEDULES,
    get_business_performance,
    mark_schedule_ran_today,
)
from backend.engine.v25_command_center import get_ai_resource_center, get_marketing_command_center
from backend.engine.v25_intelligence import (
    CONTENT_FORMATS,
    analyze_seo_intelligence,
    analyze_social_intelligence,
    create_content_factory_item,
)
from backend.models import Agent, Approval, ContentItem, Keyword, Product, Project, SocialPost


@pytest.mark.asyncio
async def test_v25_d10_pro_campaign_and_intelligence(tmp_path: Path):
    db_file = tmp_path / "test_v25.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with SessionLocal() as session:
        session.add(Project(id="htd_vn", name="HTD"))
        session.add(Agent(id="agent_03_content_seo", code="CNT", name="Content", title_vi="Content SEO", department="SEO", room_id="cnt_room"))
        session.add(Agent(id="agent_04_social_media", code="SOC", name="Social", title_vi="Social", department="Social", room_id="soc_room"))
        session.add(Product(id="p_d10", sku="HTD-D10 PRO", name="Android Box HTD D10 Pro", category="Android Box ô tô", price_vnd=5900000, url="https://htd.net.vn/d10-pro/", source_name="MASTER_PRODUCT.xlsx"))
        session.add(Keyword(id="k_d10", keyword="android box d10 pro", category="Android Box", current_position=8, source_name="MASTER"))
        session.add(ContentItem(id="c_d10_1", title="Đánh giá Android Box D10 Pro 2023", url="https://htd.net.vn/d10-pro-1/", source_name="WP"))
        session.add(ContentItem(id="c_d10_2", title="So sánh Android Box D10 Pro", url="https://htd.net.vn/d10-pro-2/", source_name="WP"))
        session.add(SocialPost(id="yt_1", platform="youtube", title="Android Box D10 Pro", description="", source_name="YOUTUBE_755_SNAPSHOT"))
        await session.commit()

        # Phase 4: SEO Intelligence
        seo = await analyze_seo_intelligence(session)
        assert seo["totals"]["wp_posts"] == 2
        assert len(seo["outdated_content"]) == 1
        assert len(seo["pos_4_20_keywords"]) == 1

        # Phase 5 & 9: D10 Pro Campaign (FB, TikTok, YouTube, SEO) -> Kanban WAITING_APPROVAL
        assert len(CONTENT_FORMATS) == 10
        for fmt in ("SEO_ARTICLE", "FACEBOOK", "TIKTOK_30_60S", "YOUTUBE"):
            res = await create_content_factory_item(session, product_query="D10 Pro", format_type=fmt, topic="Chiến dịch D10 Pro", create_approval=True)
            assert res["ok"] is True
            assert res["approval_id"] is not None
            assert res["stages"]["4_fact_check"]["passed"] is True

        # Phase 6: Social Intelligence
        soc = await analyze_social_intelligence(session)
        assert soc["youtube_snapshot_count"] == 1
        assert soc["data_mode"] == "SNAPSHOT_ONLY"
        assert len(soc["calendar_7d"]) == 7

        # Phase 3: Command Center
        with patch("backend.router.public_pool.public_pool.get_status", return_value={"a6": {"slots": {}}, "extra_slots": {}}):
            cmd = await get_marketing_command_center(session)
            ai_c = await get_ai_resource_center(session)
        assert cmd["pending_approvals"]["review_candidates"] == 4
        assert cmd["website_traffic"]["status"] == "NOT_MEASURED"
        assert ai_c["policy"]["free_only"] is True

        # Phase 8: Business Performance
        bp = await get_business_performance(session)
        assert bp["applied_count"] == 0
    await engine.dispose()


def test_v25_automation_default_disabled_and_dedup(tmp_path: Path, monkeypatch):
    import backend.engine.v25_automation as auto_mod
    sched_file = tmp_path / "automation_schedules.json"
    monkeypatch.setattr(auto_mod, "SCHEDULES_FILE", sched_file)
    monkeypatch.setattr(auto_mod, "CLAIMS_DB", tmp_path / "claims.sqlite3")

    items = auto_mod.load_automation_schedules()
    assert len(items) == 8
    assert all(x["enabled"] is False for x in items)

    # Disabled cannot run
    assert mark_schedule_ran_today("data_sync", "2026-12-27") is False
    # Enable then run once -> second run same day blocked (restart-safe)
    auto_mod.update_automation_schedule("data_sync", enabled=True, time_hhmm="07:45")
    assert mark_schedule_ran_today("data_sync", "2026-12-27") is True
    assert mark_schedule_ran_today("data_sync", "2026-12-27") is False

