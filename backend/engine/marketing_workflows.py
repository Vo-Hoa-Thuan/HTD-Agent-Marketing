"""V2.4 Real-Data Marketing Workflows (Phase D & E)."""
import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.engine.approval_audit import audit_approvals
from backend.models import (
    Approval,
    ApprovalStatus,
    AuditLog,
    Backlink,
    ContentItem,
    DailyReport,
    Keyword,
    Product,
    SocialPost,
    SyncLog,
    Task,
    TaskStatus,
)


async def build_verified_fact_pack(session: AsyncSession, query_hint: str = "") -> Dict[str, Any]:
    """Builds a verified, public-safe fact pack from SQLite (prioritizing D10 Pro / Android Box / Camera)."""
    products = (await session.execute(select(Product))).scalars().all()
    keywords = (await session.execute(select(Keyword).limit(30))).scalars().all()
    contents = (await session.execute(select(ContentItem).limit(40))).scalars().all()
    socials = (await session.execute(select(SocialPost).limit(20))).scalars().all()
    backlinks = (await session.execute(select(Backlink).limit(20))).scalars().all()
    sync_logs = (await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(50))).scalars().all()

    # Prioritize D10 Pro if present, else Android Box / Camera hành trình
    chosen_prod: Optional[Product] = None
    q_low = (query_hint or "").lower()
    for p in products:
        text = f"{p.sku or ''} {p.name}".lower()
        if "d10" in q_low and "d10" in text:
            chosen_prod = p
            break
    if not chosen_prod:
        for p in products:
            text = f"{p.sku or ''} {p.name}".lower()
            if "d10 pro" in text or "d10" in text:
                chosen_prod = p
                break
    if not chosen_prod and products:
        chosen_prod = next(
            (p for p in products if "android box" in (p.category or "").lower() or "camera" in (p.category or "").lower()),
            products[0],
        )

    public_specs_str = "Thông số theo MASTER_PRODUCT (chưa có mô tả chi tiết)"
    if chosen_prod:
        hl = (chosen_prod.specs or {}).get("highlights") or []
        if isinstance(hl, list) and hl:
            public_specs_str = " | ".join(str(x).replace("\n", " ")[:120] for x in hl[:4])
        elif chosen_prod.price_vnd:
            public_specs_str = f"Danh mục: {chosen_prod.category}, Giá niêm yết: {chosen_prod.price_vnd:,} VND"

    gsc_live = any(
        "gsc" in (s.source_name or "").lower() and s.status == "SUCCESS" and "READ_ONLY" in (s.sync_mode or "")
        for s in sync_logs
    )

    return {
        "chosen_product": {
            "sku": chosen_prod.sku if chosen_prod else None,
            "name": chosen_prod.name if chosen_prod else "Android Box HTD",
            "category": chosen_prod.category if chosen_prod else "Android Box ô tô",
            "price_vnd": chosen_prod.price_vnd if chosen_prod else None,
            "url": chosen_prod.url if chosen_prod else "https://htd.net.vn/",
            "source_name": chosen_prod.source_name if chosen_prod else "NOT_FOUND",
        },
        "public_item": {
            "product": f"{chosen_prod.name} ({chosen_prod.sku or 'HTD'})" if chosen_prod else "Android Box HTD D10 Pro",
            "public_specs": public_specs_str[:300],
            "topic": (query_hint or "Tối ưu chuyển đổi & Social SEO phụ kiện ô tô HTD")[:160],
        },
        "counts": {
            "products": len(products),
            "keywords": len(keywords),
            "contents": len(contents),
            "socials": len(socials),
            "backlinks": len(backlinks),
        },
        "gsc_live_available": gsc_live,
        "contents_sample": contents[:20],
        "keywords_sample": keywords[:20],
        "backlinks_sample": backlinks[:10],
    }


async def run_deterministic_workflow_check(
    session: AsyncSession,
    workflow_code: str,
    fact_pack: Dict[str, Any],
    task_description: str,
) -> Dict[str, Any]:
    """Produces evidence-backed Python analysis for each of the 5 workflows (0 fabricated data)."""
    cp = fact_pack["chosen_product"]
    contents: List[ContentItem] = fact_pack["contents_sample"]
    keywords: List[Keyword] = fact_pack["keywords_sample"]
    backlinks: List[Backlink] = fact_pack["backlinks_sample"]

    if workflow_code == "DAILY_SEO_AUDIT":
        missing_url = [c.title[:60] for c in contents if not c.url]
        short_titles = [c.title[:60] for c in contents if c.title and len(c.title.strip()) < 25]
        return {
            "workflow": "DAILY_SEO_AUDIT",
            "gsc_28d_vs_prev_28d": "CHƯA_CÓ_DỮ_LIỆU_GSC_28_NGÀY" if not fact_pack["gsc_live_available"] else "GSC_READY",
            "technical_issues": {
                "missing_url_count": len(missing_url),
                "short_title_count": len(short_titles),
                "sample_short_titles": short_titles[:5],
            },
            "note": "Chưa có GSC 28 ngày nên chỉ báo lỗi kỹ thuật có bằng chứng từ kho Content/WP.",
        }

    if workflow_code == "CONTENT_OPPORTUNITY":
        existing_urls = {c.url: c.title for c in contents if c.url}
        proposals = []
        for kw in keywords[:5]:
            matched_url = next((u for u, t in existing_urls.items() if kw.keyword.lower().split()[0] in (t or "").lower()), None)
            action = "UPDATE" if matched_url else "NEW"
            proposals.append({
                "classification": action,
                "keyword": kw.keyword,
                "sku_or_url": matched_url or cp.get("url") or cp.get("sku"),
                "evidence": f"Nguồn keyword: {kw.source_name}; URL hiện có: {matched_url or 'Chưa khớp'}",
                "specific_change": "Cập nhật H1/Title/Internal Link theo intent" if action == "UPDATE" else "Tạo Content Brief mới không bịa giá/thông số",
                "owner": "agent_03_content_seo",
                "kpi_remeasure": "CTR & Vị trí sau 7/28 ngày kể từ ngày áp dụng",
            })
        return {"workflow": "CONTENT_OPPORTUNITY", "proposals": proposals}

    if workflow_code == "SOCIAL_SEO":
        sku = cp.get("sku")
        url = cp.get("url") or "https://htd.net.vn/"
        name = cp.get("name") or "Android Box HTD"
        return {
            "workflow": "SOCIAL_SEO",
            "fact_source": cp.get("source_name"),
            "sku": sku,
            "url": url,
            "status": "DRAFT_NOT_PUBLISHED",
            "facebook_draft": f"[NHÁP] {name} ({sku or 'HTD'}) — nâng cấp giải trí & dẫn đường cho xe. Xem chi tiết chính hãng tại: {url}",
            "youtube_draft": {"title": f"{name} ({sku or 'HTD'}) | Giải pháp nâng cấp màn hình ô tô HTD", "category_url": url},
            "tiktok_30s_script": {
                "hook_0_3s": f"Xe có CarPlay dây muốn lên Android mượt? Xem ngay {name}!",
                "scenes_3_20s": "Cảnh 1: Cắm USB Plug & Play | Cảnh 2: Mở bản đồ & giải trí chia đôi màn hình",
                "voiceover": f"Chỉ dùng thông số đã xác minh từ {cp.get('source_name')}, không tự bịa giá hay bảo hành.",
                "cta_20_30s": f"Bấm xem chi tiết {name} tại {url}",
                "cart_sku_suggestion": sku,
            },
        }

    if workflow_code == "COMPETITOR_GAP":
        verified_bl = [b for b in backlinks if getattr(b, "target_url", None) and getattr(b, "source_name", None)]
        if not verified_bl:
            # Check if there is already a pending approval/task for competitor collection to avoid duplicates
            existing_apr = (
                await session.execute(
                    select(Approval).where(
                        Approval.status == ApprovalStatus.PENDING,
                        Approval.is_qa_test == False,  # noqa: E712
                        Approval.action_type == "COMPETITOR_DATA_COLLECT",
                    )
                )
            ).scalars().first()
            return {
                "workflow": "COMPETITOR_GAP",
                "status": "INSUFFICIENT_VERIFIED_DATA",
                "existing_pending_approval_id": existing_apr.id if existing_apr else None,
                "reason": "Thiếu dữ liệu đối thủ có URL, ngày và phương pháp đo xác minh.",
                "dedup_hash": hashlib.sha256(b"COMPETITOR_GAP:MISSING_DATA").hexdigest()[:16],
            }
        return {"workflow": "COMPETITOR_GAP", "verified_records": len(verified_bl)}

    return {"workflow": workflow_code, "product": cp, "description_len": len(task_description or "")}


async def generate_v24_daily_report(session: AsyncSession) -> Dict[str, Any]:
    """V2.4 Daily Management Report (17:15 Asia/Ho_Chi_Minh, excludes QA, deduplicated per date)."""
    vn_tz = timezone(timedelta(hours=7))
    now_vn = datetime.now(vn_tz)
    today_str = now_vn.strftime("%Y-%m-%d")
    start_vn = now_vn.replace(hour=0, minute=0, second=0, microsecond=0)
    end_vn = start_vn + timedelta(days=1)

    apr_audit = await audit_approvals(session, include_qa=False)
    tasks = (
        await session.execute(select(Task).where(Task.is_qa_test == False))  # noqa: E712
    ).scalars().all()
    audits = (
        await session.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(100))
    ).scalars().all()
    sync_logs = (
        await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(20))
    ).scalars().all()

    def _to_vn(dt: Optional[datetime]) -> Optional[datetime]:
        if not dt:
            return None
        d = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        return d.astimezone(vn_tz)

    new_today = [t for t in tasks if (c := _to_vn(t.created_at)) and start_vn <= c < end_vn]
    completed_today = [
        t for t in tasks
        if t.status == TaskStatus.COMPLETED and (u := _to_vn(t.updated_at)) and start_vn <= u < end_vn
    ]
    errored_today = [
        t for t in tasks
        if t.status == TaskStatus.ERROR and (u := _to_vn(t.updated_at)) and start_vn <= u < end_vn
    ]
    applied_today = [
        a for a in audits
        if a.action == "WP_APPLY_EXECUTED" and (c := _to_vn(a.created_at)) and start_vn <= c < end_vn
    ]

    carry_over = apr_audit["review_candidates_count"]
    priorities = [
        {
            "title": p.get("task_title") or p.get("reason"),
            "owner": p.get("owner"),
            "scope": p.get("approval_scope"),
            "age_hours": p.get("age_hours"),
        }
        for p in (apr_audit.get("top5_priorities") or [])[:5]
    ]

    latest_sync = sync_logs[0] if sync_logs else None
    summary_lines = [
        f"BÁO CÁO QUẢN TRỊ MARKETING HTD NGÀY {today_str} (Asia/Ho_Chi_Minh · Loại QA)",
        f"- Việc mới phát sinh trong ngày: {len(new_today)} | Hoàn thành hôm nay: {len(completed_today)}",
        f"- Tồn chờ duyệt hợp lệ (REVIEW_CANDIDATE): {carry_over} (Loại trừ: {apr_audit['excluded_reasons']})",
        f"- Việc lỗi hôm nay: {len(errored_today)} | Đã áp dụng lên Web hôm nay: {len(applied_today)}",
        f"- Đo lường tăng trưởng 7/28 ngày: {'Chưa đo (chưa có lượt áp dụng thực tế)' if not applied_today else 'Đang theo dõi mốc 7/28 ngày'}",
        f"- Nguồn dữ liệu gần nhất: {latest_sync.source_name if latest_sync else 'Chưa có'} ({latest_sync.sync_mode if latest_sync else '-'})",
    ]

    rep_id = f"rep_{today_str}"
    existing = await session.get(DailyReport, rep_id)
    rep_data = {
        "timezone": "Asia/Ho_Chi_Minh",
        "window": [start_vn.isoformat(), end_vn.isoformat()],
        "new_today_count": len(new_today),
        "completed_today_count": len(completed_today),
        "carry_over_candidates": carry_over,
        "excluded_reasons": apr_audit["excluded_reasons"],
        "errored_today_count": len(errored_today),
        "applied_today_count": len(applied_today),
        "growth_measurement": "Chưa đo" if not applied_today else "Theo dõi 7/28 ngày từ lúc áp dụng",
        "priority_top5": priorities,
    }
    if existing:
        existing.summary_vi = "\n".join(summary_lines)
        existing.completed_tasks = len(completed_today)
        existing.pending_approvals = carry_over
        existing.failed_tasks = len(errored_today)
        existing.report_data = rep_data
        session.add(existing)
        await session.commit()
        return existing.model_dump()

    rep = DailyReport(
        id=rep_id,
        report_date=today_str,
        summary_vi="\n".join(summary_lines),
        completed_tasks=len(completed_today),
        pending_approvals=carry_over,
        failed_tasks=len(errored_today),
        report_data=rep_data,
    )
    session.add(rep)
    await session.commit()
    return rep.model_dump()
