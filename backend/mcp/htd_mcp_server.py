"""Phase 04 & 05: HTD Master MCP Server (JSON-RPC 2.0 Streamable HTTP) + Low-Token Intelligence Engine."""
import json
import time
from typing import Any, Dict, List, Optional

from sqlmodel import select

from backend.config import settings
from backend.connectors.google_oauth import get_auth_config_status
from backend.connectors.wordpress_client import cross_check_products_vs_master, sync_wordpress_public_readonly
from backend.database import async_session_factory, search_kb_fts
from backend.engine.workflow_engine import workflow_engine
from backend.engine.wp_action_engine import wp_apply_approved, wp_audit_batch, wp_create_preview_proposal, wp_rollback, wp_verify_post
from backend.models import AuditLog, Connector, DailyReport, Keyword, Product, SocialPost, Task, TokenMetric
from backend.workspace.shared_workspace import (
    checkpoint_shared_task,
    complete_shared_task,
    create_shared_task,
    ensure_account,
    resume_shared_task,
    save_shared_memory,
    search_shared_memory,
)

# In-memory TTL cache for Low-Token Engine (60s default)
_CACHE: Dict[str, tuple[float, Any]] = {}
MAX_OUTPUT_CHARS = 12000  # ~3000-4000 tokens budget


def _cache_get(key: str) -> Optional[Any]:
    item = _CACHE.get(key)
    if item and time.time() < item[0]:
        return item[1]
    return None


def _cache_set(key: str, val: Any, ttl: float = 60.0) -> None:
    _CACHE[key] = (time.time() + ttl, val)


MCP_TOOLS: List[Dict[str, Any]] = [
    {"name": "htd_bootstrap", "description": "Khởi tạo ngữ cảnh ngắn gọn cho tài khoản ChatGPT (không nạp toàn bộ DB).", "inputSchema": {"type": "object", "properties": {"account_id": {"type": "string"}}}},
    {"name": "htd_search", "description": "Tìm kiếm Top-K trong HTD Central Data (FTS5).", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "top_k": {"type": "integer", "default": 5}}, "required": ["query"]}},
    {"name": "htd_get_context", "description": "Lấy ngữ cảnh liên quan theo chủ đề/tác vụ (Low-Token).", "inputSchema": {"type": "object", "properties": {"topic": {"type": "string"}}, "required": ["topic"]}},
    {"name": "htd_get_products", "description": "Tra cứu sản phẩm HTD chuẩn MASTER PRODUCT.", "inputSchema": {"type": "object", "properties": {"category": {"type": "string"}, "limit": {"type": "integer", "default": 10}}}},
    {"name": "htd_get_instructions", "description": "Đọc quy tắc vận hành HTD chuẩn.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "htd_get_seo", "description": "Lấy danh sách từ khóa SEO (phân trang, không trả dư).", "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 15}}}},
    {"name": "htd_get_analytics", "description": "Kiểm tra trạng thái GSC/GA4.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "htd_get_social", "description": "Lấy dữ liệu YouTube/Social theo trang.", "inputSchema": {"type": "object", "properties": {"platform": {"type": "string", "default": "YouTube"}, "limit": {"type": "integer", "default": 10}}}},
    {"name": "htd_get_merchant", "description": "Trạng thái Merchant Center / WooCommerce.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "htd_get_ai_visibility", "description": "Trạng thái AI Search visibility.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "htd_get_daily_report", "description": "Lấy báo cáo quản lý ngày gần nhất.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "htd_wp_read", "description": "Đọc bài viết/sản phẩm từ htd.net.vn (READ_ONLY).", "inputSchema": {"type": "object", "properties": {"per_page": {"type": "integer", "default": 10}}}},
    {"name": "htd_wp_audit", "description": "Kiểm tra SEO/Internal Link/Alt ảnh hàng loạt bằng Python (Low-Token).", "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 20}}}},
    {"name": "htd_wp_preview", "description": "Tạo bản xem trước & yêu cầu phê duyệt FAIL_CLOSED cho bài viết WP.", "inputSchema": {"type": "object", "properties": {"post_id": {"type": "integer"}, "changes": {"type": "object"}, "account_id": {"type": "string"}}, "required": ["post_id", "changes"]}},
    {"name": "htd_wp_apply", "description": "Áp dụng thay đổi WP đã được duyệt APPROVED.", "inputSchema": {"type": "object", "properties": {"approval_id": {"type": "string"}, "account_id": {"type": "string"}}, "required": ["approval_id"]}},
    {"name": "htd_wp_verify", "description": "Xác minh trạng thái bài viết sau khi sửa.", "inputSchema": {"type": "object", "properties": {"approval_id": {"type": "string"}}, "required": ["approval_id"]}},
    {"name": "htd_wp_rollback", "description": "Hoàn tác bài viết WP về snapshot trước khi sửa.", "inputSchema": {"type": "object", "properties": {"approval_id": {"type": "string"}, "account_id": {"type": "string"}}, "required": ["approval_id"]}},
    {"name": "htd_task_create", "description": "Tạo nhiệm vụ mới trong Shared Workspace (có idempotency & chống trùng).", "inputSchema": {"type": "object", "properties": {"title": {"type": "string"}, "description": {"type": "string"}, "account_id": {"type": "string"}, "priority": {"type": "string", "default": "P1"}, "idempotency_key": {"type": "string"}}, "required": ["title", "description"]}},
    {"name": "htd_task_list", "description": "Liệt kê các nhiệm vụ đang mở/tồn đọng (compact).", "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 15}}}},
    {"name": "htd_task_resume", "description": "Khóa & tiếp tục nhiệm vụ từ checkpoint của tài khoản khác.", "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}, "account_id": {"type": "string"}}, "required": ["task_id", "account_id"]}},
    {"name": "htd_task_checkpoint", "description": "Lưu checkpoint và phần việc còn lại.", "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}, "account_id": {"type": "string"}, "checkpoint_data": {"type": "object"}, "remaining_work": {"type": "string"}}, "required": ["task_id", "account_id"]}},
    {"name": "htd_task_complete", "description": "Hoàn thành nhiệm vụ & giải phóng Task Lock.", "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}, "account_id": {"type": "string"}, "summary_vi": {"type": "string"}}, "required": ["task_id", "account_id", "summary_vi"]}},
    {"name": "htd_memory_search", "description": "Tìm trong Shared Memory (FTS5).", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "top_k": {"type": "integer", "default": 5}}, "required": ["query"]}},
    {"name": "htd_memory_save", "description": "Lưu phát hiện/quyết định vào Shared Memory.", "inputSchema": {"type": "object", "properties": {"topic": {"type": "string"}, "content": {"type": "string"}, "account_id": {"type": "string"}}, "required": ["topic", "content"]}},
    {"name": "htd_sync", "description": "Kiểm tra trạng thái đồng bộ dữ liệu.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "htd_health_check", "description": "Kiểm tra sức khỏe hệ thống HTD.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "htd_job_status", "description": "Xem trạng thái một Task/Job ID.", "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}},
    {"name": "htd_usage_summary", "description": "Thống kê Token Optimization & chi phí (0 VND).", "inputSchema": {"type": "object", "properties": {}}},
]


async def execute_mcp_tool(tool_name: str, args: Dict[str, Any], account_id: str = "chatgpt_shared") -> Dict[str, Any]:
    t0 = time.perf_counter()
    acc = args.get("account_id") or account_id
    await ensure_account(acc, auth_method="mcp")

    cache_key = f"{tool_name}:{json.dumps(args, sort_keys=True)}"
    read_only_tools = {"htd_bootstrap", "htd_search", "htd_get_context", "htd_get_products", "htd_get_instructions", "htd_get_seo", "htd_get_daily_report", "htd_memory_search", "htd_health_check"}
    cache_hit = False
    result: Any = None

    if tool_name in read_only_tools:
        cached = _cache_get(cache_key)
        if cached is not None:
            result = cached
            cache_hit = True

    if not cache_hit:
        if tool_name == "htd_bootstrap":
            async with async_session_factory() as session:
                open_tasks = (await session.execute(select(Task).where(Task.is_qa_test == False).order_by(Task.updated_at.desc()).limit(5))).scalars().all()  # noqa: E712
            result = {
                "workspace": "HTD Việt Nam (htd.net.vn)",
                "account_id": acc,
                "free_only": settings.FREE_ONLY,
                "open_tasks": [{"id": t.id, "title": t.title, "status": t.status.value, "account": t.account_id} for t in open_tasks],
                "priorities": ["Android Box ô tô", "Camera hành trình ô tô"],
            }
        elif tool_name in ("htd_search", "htd_memory_search"):
            result = {"hits": await search_shared_memory(args.get("query", ""), top_k=min(int(args.get("top_k", 5)), 10))}
        elif tool_name == "htd_get_context":
            result = {"context": await workflow_engine._build_htd_context(args.get("topic", ""))}
        elif tool_name == "htd_get_products":
            async with async_session_factory() as session:
                prods = (await session.execute(select(Product).order_by(Product.priority_rank).limit(min(int(args.get("limit", 10)), 25)))).scalars().all()
            result = {"products": [{"name": p.name, "category": p.category, "url": p.url, "price_vnd": p.price_vnd} for p in prods]}
        elif tool_name == "htd_get_instructions":
            result = {"rules": ["FREE_ONLY=true", "Không bịa giá/volume", "Mọi thay đổi production qua FAIL_CLOSED Approval", "Ưu tiên batch & low-token"]}
        elif tool_name == "htd_get_seo":
            async with async_session_factory() as session:
                kws = (await session.execute(select(Keyword).limit(min(int(args.get("limit", 15)), 30)))).scalars().all()
            result = {"keywords": [{"keyword": k.keyword, "category": k.category, "intent": k.search_intent, "url": k.target_url} for k in kws]}
        elif tool_name == "htd_get_analytics":
            result = {"google_auth": get_auth_config_status(), "note": "GSC/GA4 dùng chung Google OAuth READ_ONLY"}
        elif tool_name == "htd_get_social":
            async with async_session_factory() as session:
                posts = (await session.execute(select(SocialPost).limit(min(int(args.get("limit", 10)), 25)))).scalars().all()
            result = {"social_posts": [{"platform": s.platform, "title": s.title, "views": s.views, "url": s.target_product_url} for s in posts]}
        elif tool_name == "htd_get_merchant":
            result = await cross_check_products_vs_master()
        elif tool_name == "htd_get_ai_visibility":
            result = {"status": "SNAPSHOT_MODE", "note": "Theo dõi qua GSC & bài viết chuẩn AI Search trên htd.net.vn"}
        elif tool_name == "htd_get_daily_report":
            async with async_session_factory() as session:
                rep = (await session.execute(select(DailyReport).order_by(DailyReport.created_at.desc()).limit(1))).scalars().first()
            result = rep.model_dump() if rep else {"message": "Chưa có báo cáo"}
        elif tool_name == "htd_wp_read":
            result = await sync_wordpress_public_readonly(per_page=min(int(args.get("per_page", 10)), 20), max_pages=1)
        elif tool_name == "htd_wp_audit":
            result = await wp_audit_batch(limit=min(int(args.get("limit", 20)), 50))
        elif tool_name == "htd_wp_preview":
            result = await wp_create_preview_proposal(int(args["post_id"]), args["changes"], account_id=acc)
        elif tool_name == "htd_wp_apply":
            result = await wp_apply_approved(args["approval_id"], account_id=acc)
        elif tool_name == "htd_wp_verify":
            result = await wp_verify_post(args["approval_id"])
        elif tool_name == "htd_wp_rollback":
            result = await wp_rollback(args["approval_id"], account_id=acc)
        elif tool_name == "htd_task_create":
            result = await create_shared_task(
                title=args["title"],
                description=args["description"],
                account_id=acc,
                priority=args.get("priority", "P1"),
                idempotency_key=args.get("idempotency_key"),
                request_source="MCP",
            )
        elif tool_name == "htd_task_list":
            async with async_session_factory() as session:
                tasks = (await session.execute(select(Task).where(Task.is_qa_test == False).order_by(Task.updated_at.desc()).limit(min(int(args.get("limit", 15)), 30)))).scalars().all()  # noqa: E712
            result = {"tasks": [{"id": t.id, "title": t.title, "status": t.status.value, "version": t.version, "account": t.account_id, "locked_by": t.locked_by} for t in tasks]}
        elif tool_name == "htd_task_resume":
            result = await resume_shared_task(args["task_id"], acc)
        elif tool_name == "htd_task_checkpoint":
            result = await checkpoint_shared_task(args["task_id"], acc, args.get("checkpoint_data") or {}, args.get("remaining_work", ""))
        elif tool_name == "htd_task_complete":
            result = await complete_shared_task(args["task_id"], acc, args["summary_vi"])
        elif tool_name == "htd_memory_save":
            result = await save_shared_memory(args["topic"], args["content"], account_id=acc)
        elif tool_name == "htd_sync":
            result = {"google_auth": get_auth_config_status(), "note": "Central Data HTD sẵn sàng"}
        elif tool_name == "htd_health_check":
            async with async_session_factory() as session:
                conns = (await session.execute(select(Connector))).scalars().all()
            result = {"status": "ok", "free_only": settings.FREE_ONLY, "connectors": {c.id: c.status.value for c in conns}}
        elif tool_name == "htd_job_status":
            async with async_session_factory() as session:
                t = await session.get(Task, args["task_id"])
            result = t.model_dump() if t else {"error": "TASK_NOT_FOUND"}
        elif tool_name == "htd_usage_summary":
            async with async_session_factory() as session:
                metrics = (await session.execute(select(TokenMetric))).scalars().all()
            result = {
                "total_tool_calls": len(metrics),
                "total_response_bytes": sum(m.response_bytes for m in metrics),
                "total_estimated_tokens": sum(m.estimated_tokens for m in metrics),
                "cache_hits": sum(1 for m in metrics if m.cache_hit),
                "api_cost_vnd": 0.0,
            }
        else:
            result = {"error": f"UNKNOWN_TOOL: {tool_name}"}

        if tool_name in read_only_tools:
            _cache_set(cache_key, result)

    serialized = json.dumps(result, ensure_ascii=False, default=str)
    if len(serialized) > MAX_OUTPUT_CHARS:
        serialized = serialized[:MAX_OUTPUT_CHARS] + '... [TRUNCATED_BY_LOW_TOKEN_BUDGET]'
        result = {"truncated": True, "preview": serialized}

    duration_ms = int((time.perf_counter() - t0) * 1000)
    resp_bytes = len(serialized.encode("utf-8"))
    est_tokens = max(1, resp_bytes // 4)

    async with async_session_factory() as session:
        session.add(
            TokenMetric(
                tool_name=tool_name,
                account_id=acc,
                response_bytes=resp_bytes,
                estimated_tokens=est_tokens,
                cache_hit=cache_hit,
                duration_ms=duration_ms,
            )
        )
        session.add(
            AuditLog(
                actor=acc,
                action=f"MCP_{tool_name}",
                entity_type="mcp",
                entity_id=tool_name,
                details={"bytes": resp_bytes, "cache_hit": cache_hit},
            )
        )
        await session.commit()

    return {"result": result, "meta": {"bytes": resp_bytes, "estimated_tokens": est_tokens, "cache_hit": cache_hit}}
