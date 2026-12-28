"""V2.5.1 Acceptance & Regression Tests (Conflict Guard, Idempotency, Tamper Rejection, Atomic Scheduler)."""
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.engine.v25_automation import (
    claim_schedule_run,
    finish_schedule_run,
    load_automation_schedules,
    update_automation_schedule,
)
from backend.engine.v25_intelligence import (
    create_content_factory_item,
    detect_spec_conflicts_and_validate,
)
from backend.models import Agent, Approval, ApprovalStatus, Product, Project


def test_v251_generic_conflict_guard_tf512_vs_microsd128():
    # ROM 128GB is separate from expansion_card (TF 512GB vs MicroSD 128GB)
    sources = [
        {"source": "MASTER_PRODUCT.xlsx", "location": "specs", "text": "RAM 8GB | ROM 128GB | TF 512GB"},
        {"source": "WP_POST", "location": "table", "text": "Hỗ trợ thẻ nhớ MicroSD lên tới 128GB"},
    ]
    # Draft asserting disputed TF 512GB must be BLOCKED
    bad = detect_spec_conflicts_and_validate(sources, {"script": "Hỗ trợ thẻ TF 512GB cực lớn"})
    assert bad["has_conflicts"] is True
    assert bad["blocked"] is True
    assert bad["status"] == "BLOCKED_SPEC_CONFLICT"

    # Draft omitting disputed expansion card & only keeping ROM 128GB passes conflict check (flagged for review)
    safe = detect_spec_conflicts_and_validate(sources, {"script": "Cấu hình RAM 8GB, ROM 128GB mượt mà"})
    assert safe["has_conflicts"] is True
    assert safe["blocked"] is False
    assert safe["status"] == "NEEDS_CONFLICT_REVIEW"


@pytest.mark.asyncio
async def test_v251_idempotency_and_hash_tamper_rejection(tmp_path: Path):
    db_file = tmp_path / "test_v251_cf.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)

    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with SessionLocal() as session:
        session.add(Project(id="htd_vn", name="HTD"))
        session.add(Agent(id="agent_04_social_media", code="SOC", name="Social", title_vi="Social", department="Social", room_id="soc_room"))
        session.add(Product(id="p_d10", sku="HTD-D10 PRO", name="HTD-D10 PRO", category="Android Box ô tô", url="https://htd.net.vn/san-pham/htd-d10-pro/", specs={"highlights": ["RAM 8GB | ROM 128GB", "Apple CarPlay không dây cho BMW"]}, source_name="MASTER_PRODUCT.xlsx"))
        await session.commit()

        r1 = await create_content_factory_item(
            session, product_query="HTD-D10 PRO", format_type="TIKTOK_30_60S",
            topic="Lắp BMW X3 2026", idempotency_key="idem_bmw_x3_001", create_approval=True,
        )
        r2 = await create_content_factory_item(
            session, product_query="HTD-D10 PRO", format_type="TIKTOK_30_60S",
            topic="Lắp BMW X3 2026", idempotency_key="idem_bmw_x3_001", create_approval=True,
        )
        assert r1["duplicate"] is False
        assert r2["duplicate"] is True
        assert r1["task_id"] == r2["task_id"]
        assert r1["approval_id"] == r2["approval_id"]

        # Tamper draft after hash -> approval must be rejected
        apr = await session.get(Approval, r1["approval_id"])
        pdata = dict(apr.payload_data)
        pdata["draft"] = {"tampered": True}
        apr.payload_data = pdata
        session.add(apr)
        await session.commit()

        from backend.engine.workflow_engine import workflow_engine
        with patch("backend.engine.workflow_engine.async_session_factory", SessionLocal):
            dec = await workflow_engine.decide_approval(r1["approval_id"], approve=True)
        assert "CONTENT_HASH_MISMATCH" in dec.get("error", "")
    await engine.dispose()


def test_v251_atomic_scheduler_concurrency_retry_and_next_day(tmp_path: Path, monkeypatch):
    import backend.engine.v25_automation as auto_mod
    sched_file = tmp_path / "automation_schedules.json"
    claims_db = tmp_path / "claims.sqlite3"
    monkeypatch.setattr(auto_mod, "SCHEDULES_FILE", sched_file)
    monkeypatch.setattr(auto_mod, "CLAIMS_DB", claims_db)

    # All disabled by default -> 0 runs allowed
    items = load_automation_schedules()
    assert all(claim_schedule_run(x["id"], "2026-12-28", db_path=claims_db) is False for x in items)

    # Enable mgmt_report only
    update_automation_schedule("mgmt_report", enabled=True)
    # Worker 1 claims; Worker 2 concurrent claim in same minute MUST fail
    assert claim_schedule_run("mgmt_report", "2026-12-28", scope="daily_report", db_path=claims_db) is True
    assert claim_schedule_run("mgmt_report", "2026-12-28", scope="daily_report", db_path=claims_db) is False

    # Failure allows retry; success locks the day
    finish_schedule_run("mgmt_report", "2026-12-28", success=False, scope="daily_report", db_path=claims_db)
    assert claim_schedule_run("mgmt_report", "2026-12-28", scope="daily_report", db_path=claims_db) is True
    finish_schedule_run("mgmt_report", "2026-12-28", success=True, scope="daily_report", db_path=claims_db)
    assert claim_schedule_run("mgmt_report", "2026-12-28", scope="daily_report", db_path=claims_db) is False

    # Next day runs normally
    assert claim_schedule_run("mgmt_report", "2026-12-29", scope="daily_report", db_path=claims_db) is True
