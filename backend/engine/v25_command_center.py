"""V2.5 Phase 2 & 3: AI Resource Center & Marketing Command Center."""
from datetime import datetime, timezone
from typing import Any, Dict, List

import psutil
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.config import settings
from backend.engine.approval_audit import audit_approvals
from backend.models import (
    Agent,
    AgentStatus,
    ContentItem,
    Keyword,
    ModelUsage,
    Product,
    SocialPost,
    SyncLog,
    Task,
    TaskStatus,
)


async def get_ai_resource_center(session: AsyncSession) -> Dict[str, Any]:
    """Unified telemetry across 10 A6API, 5 Gemini, 5 ChatGPT Business, Groq, OpenRouter, OpenAI Grant, Ollama & HW."""
    from backend.router.public_pool import public_pool

    ps = public_pool.get_status()
    a6 = ps.get("a6") or {}
    extra = ps.get("extra_slots") or {}

    usages = (await session.execute(select(ModelUsage).order_by(ModelUsage.id.desc()).limit(200))).scalars().all()
    running_tasks = (
        await session.execute(select(Task).where(Task.status == TaskStatus.RUNNING, Task.is_qa_test == False))  # noqa: E712
    ).scalars().all()

    ollama_uses = [u for u in usages if "ollama" in (u.provider or "").lower()]
    ollama_ok = sum(1 for u in ollama_uses if u.status == "SUCCESS")
    ollama_lat = round(sum(u.latency_ms for u in ollama_uses) / len(ollama_uses), 1) if ollama_uses else None

    a6_slots = a6.get("slots") or {}
    a6_with_key = sum(1 for v in a6_slots.values() if v.get("has_key"))
    a6_avail = sum(int(v.get("available") or 0) for v in a6_slots.values() if v.get("has_key"))

    gm_slots = {k: v for k, v in extra.items() if k.startswith("GM-")}
    gm_with_key = sum(1 for v in gm_slots.values() if v.get("has_key"))
    gm_enabled = sum(1 for v in gm_slots.values() if v.get("has_key") and v.get("enabled") and v.get("confirmed_free"))

    vm = psutil.virtual_memory()
    sources: List[Dict[str, Any]] = [
        {
            "id": "ollama_local",
            "name": "Ollama Local (qwen3:4b)",
            "calls": len(ollama_uses),
            "remaining": "Không giới hạn (phụ thuộc phần cứng)",
            "tokens": sum((u.prompt_tokens or 0) + (u.completion_tokens or 0) for u in ollama_uses),
            "avg_latency_ms": ollama_lat,
            "success_rate": round(100.0 * ollama_ok / len(ollama_uses), 1) if ollama_uses else None,
            "cost_verified": "0 VND (REAL)",
            "data_type": "REAL",
            "active_tasks": len(running_tasks),
        },
        {
            "id": "a6api_pool",
            "name": "10 A6API (Tuần tự dùng chung)",
            "calls": sum(int(v.get("attempts") or 0) for v in a6_slots.values()),
            "remaining": f"{a6_avail} lượt (ước tính)" if a6_with_key else "0 khóa đã nạp",
            "tokens": None,
            "avg_latency_ms": None,
            "success_rate": None,
            "cost_verified": "Chưa xác minh chi phí" if a6_with_key else "0 VND (0 khóa)",
            "data_type": "ESTIMATED" if a6_with_key else "REAL",
            "active_tasks": 0,
        },
        {
            "id": "gemini_pool",
            "name": "5 Gemini API (Theo GCP Project + Model)",
            "calls": sum(int(v.get("sent_24h") or 0) for v in gm_slots.values()),
            "remaining": f"{sum(int(v.get('remaining_24h') or 0) for v in gm_slots.values() if v.get('has_key'))} (ước tính)" if gm_enabled else f"0/5 bật (.env key: {'Có' if settings.GEMINI_API_KEY else 'Không'})",
            "tokens": None,
            "avg_latency_ms": None,
            "success_rate": None,
            "cost_verified": "FREE_ONLY (Chưa kích hoạt paid)",
            "data_type": "ESTIMATED" if gm_enabled else "REAL",
            "active_tasks": 0,
        },
        {
            "id": "groq_free",
            "name": "Groq Free (GQ-01)",
            "calls": (extra.get("GQ-01") or {}).get("sent_24h", 0),
            "remaining": (extra.get("GQ-01") or {}).get("remaining_24h", 0) if (extra.get("GQ-01") or {}).get("has_key") else "Chưa nạp khóa",
            "tokens": None,
            "avg_latency_ms": None,
            "success_rate": None,
            "cost_verified": "FREE_ONLY",
            "data_type": "REAL" if not (extra.get("GQ-01") or {}).get("has_key") else "ESTIMATED",
            "active_tasks": 0,
        },
        {
            "id": "openrouter_free",
            "name": "OpenRouter Free (OR-01)",
            "calls": (extra.get("OR-01") or {}).get("sent_24h", 0),
            "remaining": (extra.get("OR-01") or {}).get("remaining_24h", 0) if (extra.get("OR-01") or {}).get("has_key") else "Chưa nạp khóa",
            "tokens": None,
            "avg_latency_ms": None,
            "success_rate": None,
            "cost_verified": "FREE_ONLY",
            "data_type": "REAL" if not (extra.get("OR-01") or {}).get("has_key") else "ESTIMATED",
            "active_tasks": 0,
        },
        {
            "id": "openai_grant",
            "name": "OpenAI API (OA-01 · Loại khỏi AUTO)",
            "calls": (extra.get("OA-01") or {}).get("sent_24h", 0),
            "remaining": "Loại khỏi AUTO (Chỉ bật khi có Grant)",
            "tokens": None,
            "avg_latency_ms": None,
            "success_rate": None,
            "cost_verified": "Chưa xác minh credit",
            "data_type": "UNKNOWN",
            "active_tasks": 0,
        },
        {
            "id": "chatgpt_business_5",
            "name": "5 ChatGPT Business (MCP / Bàn giao thủ công)",
            "calls": 0,
            "remaining": "Dùng chung qua MCP / Manual Handoff",
            "tokens": None,
            "avg_latency_ms": None,
            "success_rate": None,
            "cost_verified": "Gói thuê bao có sẵn (0đ phát sinh)",
            "data_type": "UNKNOWN",
            "active_tasks": 0,
        },
    ]

    return {
        "policy": {
            "free_only": settings.FREE_ONLY,
            "paid_api_enabled": settings.PAID_API_ENABLED,
            "auto_billing_enabled": settings.AUTO_BILLING_ENABLED,
            "fixed_agent_key_assignment": False,
        },
        "hardware": {
            "cpu_percent": psutil.cpu_percent(interval=None),
            "ram_used_gb": round(vm.used / (1024 ** 3), 2),
            "ram_total_gb": round(vm.total / (1024 ** 3), 2),
            "ram_available_gb": round(vm.available / (1024 ** 3), 2),
        },
        "sources": sources,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


async def get_marketing_command_center(session: AsyncSession) -> Dict[str, Any]:
    """V2.5 Phase 3: Real Marketing Command Center with explicit source & timestamp per metric."""
    now_iso = datetime.now(timezone.utc).isoformat()
    apr_audit = await audit_approvals(session, include_qa=False)
    products = (await session.execute(select(Product))).scalars().all()
    keywords = (await session.execute(select(Keyword))).scalars().all()
    socials = (await session.execute(select(SocialPost))).scalars().all()
    sync_logs = (await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(100))).scalars().all()
    ai_center = await get_ai_resource_center(session)

    gsc_sync = next((s for s in sync_logs if "gsc" in (s.source_name or "").lower() and s.status == "SUCCESS"), None)
    ga4_sync = next((s for s in sync_logs if "ga4" in (s.source_name or "").lower() and s.status == "SUCCESS"), None)
    fb_sync = next((s for s in sync_logs if "facebook" in (s.source_name or "").lower() and s.status == "SUCCESS"), None)
    yt_live = next((s for s in sync_logs if "youtube_data_api" in (s.source_name or "").lower() and s.status == "SUCCESS"), None)

    priority_products = [
        {"sku": p.sku, "name": p.name, "category": p.category, "price_vnd": p.price_vnd, "url": p.url, "source": p.source_name}
        for p in products
        if any(k in (p.category or "").lower() for k in ("android box", "camera"))
    ][:8]

    return {
        "generated_at": now_iso,
        "website_traffic": {
            "status": "LIVE" if ga4_sync else "NOT_MEASURED",
            "label": ga4_sync.details if ga4_sync else "Chưa đo được (chưa đồng bộ GA4 Property ID)",
            "source": ga4_sync.source_name if ga4_sync else "GA4",
            "updated_at": ga4_sync.created_at.isoformat() if ga4_sync else None,
        },
        "search_console": {
            "status": "LIVE" if gsc_sync else "NOT_MEASURED",
            "clicks": None,
            "impressions": None,
            "ctr": None,
            "position": None,
            "compare_7d": "Chưa đo được (chưa có GSC 7 ngày)",
            "compare_28d": "Chưa đo được (chưa có GSC 28 ngày)",
            "top_growing_keywords": [],
            "top_declining_keywords": [],
            "source": gsc_sync.source_name if gsc_sync else "Google Search Console",
            "updated_at": gsc_sync.created_at.isoformat() if gsc_sync else None,
        },
        "social_performance": {
            "facebook": {
                "status": "LIVE" if fb_sync else "NOT_MEASURED",
                "label": fb_sync.details if fb_sync else "Chưa đo được hiệu suất sống (chờ đọc Facebook Graph)",
                "updated_at": fb_sync.created_at.isoformat() if fb_sync else None,
            },
            "youtube": {
                "snapshot_videos": len(socials),
                "live_status": "LIVE" if yt_live else "SNAPSHOT_ONLY",
                "label": f"{len(socials)} video Snapshot" + (f" · Live: {yt_live.details}" if yt_live else " · Chưa đọc YouTube Analytics"),
                "updated_at": yt_live.created_at.isoformat() if yt_live else None,
            },
            "tiktok": {
                "status": "NOT_MEASURED",
                "label": "Chưa kết nối API (hỗ trợ nhập CSV xuất từ TikTok)",
                "updated_at": None,
            },
        },
        "top_products": priority_products,
        "keywords_total": len(keywords),
        "today_priorities": apr_audit.get("top5_priorities") or [],
        "pending_approvals": {
            "review_candidates": apr_audit["review_candidates_count"],
            "raw_pending": apr_audit["raw_pending"],
            "excluded_reasons": apr_audit["excluded_reasons"],
        },
        "ai_resources_summary": {
            "sources_count": len(ai_center["sources"]),
            "hardware": ai_center["hardware"],
        },
    }

