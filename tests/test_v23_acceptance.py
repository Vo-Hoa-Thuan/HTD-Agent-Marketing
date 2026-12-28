"""V2.3 Multi-Provider Pool, Workflow Routing, 429 Backoff, and LIVE_WRITE Guard Tests."""
import json
import uuid
from pathlib import Path

import pytest

from backend.engine.workflow_engine import workflow_engine
from backend.engine.wp_action_engine import wp_apply_approved, wp_rollback
from backend.mcp.htd_mcp_server import execute_mcp_tool
from backend.router.a6_service import A6Service
from backend.router.public_pool import PublicAIPool
from htd_a6 import A6Office


def _fake_a6(db_path: Path):
    fv = FakeExtraVault()
    svc = A6Service(db_path=db_path, office_factory=lambda: A6Office(db=db_path, _read=fv.read))
    svc._vault_read = fv.read
    svc._vault_save = fv.save
    svc._vault_forget = fv.forget
    return svc


class FakeExtraVault:
    def __init__(self) -> None:
        self.store = {}

    def read(self, slot):
        return self.store.get(slot)

    def save(self, slot, key):
        self.store[slot] = key

    def forget(self, slot):
        self.store.pop(slot, None)


@pytest.mark.asyncio
async def test_v23_01_unapproved_zero_calls_and_approved_single_mock_call():
    db = Path("data/pytest_v23_pool.db")
    if db.exists():
        db.unlink()
    fv = FakeExtraVault()
    calls = []

    def mock_http(slot, req):
        calls.append((slot, req))
        return 200, {"draft": f"Nháp {req['data']['product']}", "review": "OK"}, {}

    a6_db = Path("data/pytest_v23_a6_1.db")
    pool = PublicAIPool(
        db_path=db,
        read_extra_fn=fv.read,
        save_extra_fn=fv.save,
        forget_extra_fn=fv.forget,
        http_call_fn=mock_http,
        a6_svc=_fake_a6(a6_db),
    )
    pool.save_extra_slot("GQ-01", raw_key="gsk_fake_groq_key_1234567890")
    pool.set_slot_state("GQ-01", confirmed_free=True, enabled=True)

    item = {"product": "HTD-D15", "public_specs": "8GB RAM, 128GB ROM", "topic": "Review"}
    # 1. Unapproved -> 0 external calls
    res_unapproved = await pool.run_public_copy(
        job_id=uuid.uuid4().hex, task_type="seo", public_data=item, approved_public=False, routing_mode="AUTO"
    )
    assert res_unapproved["provider"] == "OLLAMA_LOCAL"
    assert len(calls) == 0

    # 2. Approved batch -> 1 external call
    batch = pool.create_public_batch([item], allowed_providers=["ALL"])
    jid = uuid.uuid4().hex
    res_ok = await pool.run_public_copy(
        job_id=jid,
        task_type="seo",
        public_data=item,
        approved_public=True,
        routing_mode="MANUAL",
        selected_provider="GROQ",
        batch_id=batch["batch_id"],
    )
    assert res_ok["provider"] == "GROQ" and len(calls) == 1

    # 3. Same job_id after restart -> 0 duplicate external calls
    res_dup = await pool.run_public_copy(
        job_id=jid,
        task_type="seo",
        public_data=item,
        approved_public=True,
        routing_mode="MANUAL",
        selected_provider="GROQ",
        batch_id=batch["batch_id"],
    )
    assert res_dup["provider"] == "GROQ" and len(calls) == 1

    # 4. Modified item -> batch hash mismatch -> HOLD, 0 calls
    item_changed = {"product": "HTD-D15", "public_specs": "Modified", "topic": "Review"}
    res_hash_fail = await pool.run_public_copy(
        job_id=uuid.uuid4().hex,
        task_type="seo",
        public_data=item_changed,
        approved_public=True,
        routing_mode="MANUAL",
        selected_provider="GROQ",
        batch_id=batch["batch_id"],
    )
    assert res_hash_fail["status"] == "HOLD" and len(calls) == 1

    if db.exists():
        db.unlink()


@pytest.mark.asyncio
async def test_v23_02_gemini_project_pooling_and_openai_excluded_from_auto():
    db = Path("data/pytest_v23_gm.db")
    if db.exists():
        db.unlink()
    fv = FakeExtraVault()
    calls = []

    def mock_http(slot, req):
        calls.append(slot)
        return 200, {"draft": "OK", "review": "OK"}, {}

    a6_db = Path("data/pytest_v23_a6_1.db")
    pool = PublicAIPool(
        db_path=db,
        read_extra_fn=fv.read,
        save_extra_fn=fv.save,
        forget_extra_fn=fv.forget,
        http_call_fn=mock_http,
        a6_svc=_fake_a6(a6_db),
    )
    # 5 Gemini keys sharing SAME project_id -> pooled limit = 3
    for i in range(1, 6):
        s = f"GM-0{i}"
        pool.save_extra_slot(s, raw_key=f"AIzaFakeGeminiKey_{i}_123456", project_id="proj-shared-1", model="gemini-3.1-flash-lite", rpd_limit=3)
        pool.set_slot_state(s, confirmed_free=True, enabled=True)

    # Enable OpenAI OA-01 -> must NEVER be picked by AUTO
    pool.save_extra_slot("OA-01", raw_key="sk-fakeOpenAIGrant_1234567890")
    pool.set_slot_state("OA-01", confirmed_free=True, enabled=True)

    item = {"product": "HTD-C23", "public_specs": "4K ADAS", "topic": "Camera"}
    for _ in range(5):
        await pool.run_public_copy(
            job_id=uuid.uuid4().hex, task_type="seo", public_data=item, approved_public=True, routing_mode="AUTO"
        )
    # Only 3 calls allowed across the pooled project, and OA-01 never called
    assert len(calls) == 3
    assert "OA-01" not in calls

    if db.exists():
        db.unlink()


@pytest.mark.asyncio
async def test_v23_03_429_backoff_403_pause_and_live_write_blocked():
    db = Path("data/pytest_v23_err.db")
    if db.exists():
        db.unlink()
    fv = FakeExtraVault()

    def mock_err(slot, _req):
        if slot == "GQ-01":
            return 429, {}, {"retry-after": "30"}
        return 403, {}, {}

    a6_db = Path("data/pytest_v23_a6_3.db")
    pool = PublicAIPool(
        db_path=db,
        read_extra_fn=fv.read,
        save_extra_fn=fv.save,
        forget_extra_fn=fv.forget,
        http_call_fn=mock_err,
        a6_svc=_fake_a6(a6_db),
    )
    pool.save_extra_slot("GQ-01", raw_key="gsk_fake_429_1234567890")
    pool.set_slot_state("GQ-01", confirmed_free=True, enabled=True)
    pool.save_extra_slot("OR-01", raw_key="sk-or-fake_403_1234567890")
    pool.set_slot_state("OR-01", confirmed_free=True, enabled=True)

    item = {"product": "HTD-P25", "public_specs": "6000mAh", "topic": "Bơm lốp"}
    await pool.run_public_copy(
        job_id=uuid.uuid4().hex, task_type="seo", public_data=item, approved_public=True, routing_mode="MANUAL", selected_provider="GROQ"
    )
    await pool.run_public_copy(
        job_id=uuid.uuid4().hex, task_type="seo", public_data=item, approved_public=True, routing_mode="MANUAL", selected_provider="OPENROUTER"
    )
    st = pool.get_status()["extra_slots"]
    assert st["GQ-01"]["backoff_remaining_s"] > 0 and st["GQ-01"]["paused"] is False
    assert st["OR-01"]["paused"] is True

    # LIVE_WRITE=NO_GO enforced everywhere
    res_apply = await wp_apply_approved("any_id")
    res_rb = await wp_rollback("any_id")
    res_verify = await execute_mcp_tool("htd_wp_verify", {"approval_id": "any_id"})
    assert res_apply["ok"] is False and "LIVE_WRITE_DISABLED" in res_apply["error"]
    assert res_rb["ok"] is False and "LIVE_WRITE_DISABLED" in res_rb["error"]
    assert res_verify["result"]["status"] == "NOT_VERIFIED"

    if db.exists():
        db.unlink()
