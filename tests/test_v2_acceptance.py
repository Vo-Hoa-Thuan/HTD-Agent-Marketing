"""V2.0 Full Acceptance Test Suite (Phase 00 -> Phase 11)."""
import json
import pytest
from fastapi.testclient import TestClient

from backend.database import init_db
from backend.engine.wp_action_engine import wp_apply_approved
from backend.main import app
from backend.mcp.htd_mcp_server import execute_mcp_tool
from backend.workspace.shared_workspace import (
    checkpoint_shared_task,
    claim_task_lock,
    complete_shared_task,
    create_shared_task,
    resume_shared_task,
    save_shared_memory,
    search_shared_memory,
)


@pytest.mark.asyncio
async def test_v2_01_shared_workspace_5_accounts_interop():
    import uuid
    await init_db()
    uid = uuid.uuid4().hex[:8]
    idem_key = f"idem_v2_test_{uid}"
    # Account A creates task
    created = await create_shared_task(
        title=f"V2 Test {uid}: Kiểm tra SEO Android Box D15",
        description=f"Kiểm tra từ khóa và internal link cho D15 Ultra New ({uid})",
        account_id="chatgpt_acc_A",
        idempotency_key=idem_key,
        is_qa_test=True,
    )
    assert created["task"]["account_id"] == "chatgpt_acc_A"
    tid = created["task"]["id"]

    # Idempotency check (Account B sends same key -> prevented)
    dup = await create_shared_task(
        title=f"V2 Test {uid}: Kiểm tra SEO Android Box D15",
        description="Duplicate check",
        account_id="chatgpt_acc_B",
        idempotency_key=idem_key,
        is_qa_test=True,
    )
    assert dup["duplicate"] is True and dup["task"]["id"] == tid

    # Account B locks & checkpoints
    lock_b = await claim_task_lock(tid, "chatgpt_acc_B", expected_version=1)
    assert lock_b["ok"] is True and lock_b["version"] == 2

    # Account C tries to steal active lock -> blocked
    lock_c_fail = await claim_task_lock(tid, "chatgpt_acc_C")
    assert lock_c_fail["ok"] is False and lock_c_fail["error"] == "TASK_LOCKED"

    # Account B saves checkpoint & remaining work
    cp = await checkpoint_shared_task(
        tid, "chatgpt_acc_B", {"step": "audited_5_urls"}, remaining_work="Còn 2 internal link"
    )
    assert cp["ok"] is True

    # Account B completes & saves Shared Memory
    done = await complete_shared_task(tid, "chatgpt_acc_B", "Hoàn tất kiểm tra D15 Ultra New")
    assert done["ok"] is True

    # Account C resumes/reads after completion & Account D searches Shared Memory
    mem = await save_shared_memory(
        "Kết luận D15 Ultra New", "Đã xác minh Snapdragon 680, 8GB/128GB", account_id="chatgpt_acc_D", task_id=tid
    )
    assert mem["account_id"] == "chatgpt_acc_D"
    hits = await search_shared_memory("Snapdragon 680", top_k=5)
    assert len(hits) >= 1


@pytest.mark.asyncio
async def test_v2_02_mcp_tools_and_low_token_cache():
    await init_db()
    r1 = await execute_mcp_tool("htd_bootstrap", {}, account_id="chatgpt_acc_E")
    assert "open_tasks" in r1["result"]
    assert r1["meta"]["estimated_tokens"] < 2000

    # Second call hits TTL cache
    r2 = await execute_mcp_tool("htd_bootstrap", {}, account_id="chatgpt_acc_E")
    assert r2["meta"]["cache_hit"] is True


@pytest.mark.asyncio
async def test_v2_03_wp_action_engine_fail_closed():
    await init_db()
    res = await wp_apply_approved("non_existent_approval", account_id="chatgpt_acc_A")
    assert res["ok"] is False


@pytest.mark.asyncio
async def test_v2_04_mcp_http_jsonrpc_endpoints():
    import httpx
    await init_db()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testclient") as client:
        info = await client.get("/mcp/info")
        assert info.status_code == 200
        assert info.json()["tools_count"] == 28

        init_rpc = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert init_rpc.status_code == 200
        assert init_rpc.json()["result"]["serverInfo"]["name"] == "htd-master-mcp"

        tools_rpc = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert tools_rpc.status_code == 200
        assert len(tools_rpc.json()["result"]["tools"]) == 28
