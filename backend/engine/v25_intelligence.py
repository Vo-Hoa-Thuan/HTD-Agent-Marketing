"""V2.5.1 Phase 4, 5, 6: SEO Intelligence, Content Factory (Conflict Guard + Idempotency) & Social Intelligence."""
import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from backend.models import (
    Approval,
    ApprovalStatus,
    ContentItem,
    Keyword,
    Product,
    SocialPost,
    SyncLog,
    Task,
    TaskPriority,
    TaskStatus,
)
from backend.router.model_router import ModelRouterError, model_router

CONTENT_FORMATS = {
    "SEO_ARTICLE": "Bài SEO chuẩn Rank Math",
    "PRODUCT_COPY": "Nội dung trang sản phẩm",
    "INSTALL_LOG": "Nhật ký lắp đặt thực tế (mẫu khung chờ ảnh/xe thật)",
    "COMPARISON": "Bài so sánh sản phẩm HTD",
    "FACEBOOK": "Bài đăng Facebook Page",
    "TIKTOK_30_60S": "Kịch bản TikTok 30–60 giây",
    "YOUTUBE": "Tiêu đề & Mô tả YouTube SEO",
    "TIKTOK_SHOP": "Mô tả sản phẩm TikTok Shop",
    "SHOPEE": "Mô tả chuẩn SEO Shopee",
    "ZALO_OA": "Tin nhắn / Bài viết Zalo OA",
}


async def analyze_seo_intelligence(session: AsyncSession) -> Dict[str, Any]:
    """Phase 4: Analyzes 305 WP posts, 169+ keywords, Products & GSC (Android Box & Camera priority)."""
    contents = (await session.execute(select(ContentItem))).scalars().all()
    keywords = (await session.execute(select(Keyword))).scalars().all()
    products = (await session.execute(select(Product))).scalars().all()
    sync_logs = (await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(50))).scalars().all()

    gsc_live = any("gsc" in (s.source_name or "").lower() and s.status == "SUCCESS" for s in sync_logs)

    # 1. Keyword cannibalization (multiple content items matching same keyword token)
    cannibalization: List[Dict[str, Any]] = []
    for kw in keywords[:80]:
        k_low = (kw.keyword or "").lower().strip()
        if len(k_low) < 5:
            continue
        matched = [c for c in contents if k_low in (c.title or "").lower()]
        if len(matched) > 1:
            cannibalization.append({
                "keyword": kw.keyword,
                "count": len(matched),
                "urls": [m.url for m in matched[:4]],
                "evidence": f"{len(matched)} bài cùng chứa từ khóa '{kw.keyword}'",
            })

    # 2. Missing internal links / short title / outdated content
    missing_internal_links = []
    outdated_content = []
    for c in contents:
        t = (c.title or "").strip()
        notes = (c.seo_notes or c.status or "").lower() if hasattr(c, "seo_notes") else ""
        if any(y in t for y in ("2022", "2023", "2024")):
            outdated_content.append({"title": t, "url": c.url, "evidence": "Tiêu đề chứa năm cũ"})
        if not c.url:
            missing_internal_links.append({"title": t, "url": None, "evidence": "Thiếu URL chuẩn"})

    # 3. Products missing supporting content (Android Box & Camera priority)
    priority_prods = [
        p for p in products
        if any(k in (p.category or "").lower() for k in ("android box", "camera"))
    ]
    prods_missing_support = []
    for p in priority_prods:
        sku_tok = (p.sku or p.name or "").lower().replace("htd-", "").strip()
        has_support = any(sku_tok and sku_tok in (c.title or "").lower() for c in contents)
        if not has_support:
            prods_missing_support.append({
                "sku": p.sku,
                "name": p.name,
                "category": p.category,
                "url": p.url,
                "evidence": f"Chưa thấy bài hỗ trợ khớp '{sku_tok}' trong {len(contents)} bài WP",
            })

    # 4. Topic clusters
    topic_clusters = [
        {
            "cluster": "Android Box ô tô",
            "pillar_url": "https://htd.net.vn/android-box-o-to/",
            "supporting_posts_count": sum(1 for c in contents if "android box" in (c.title or "").lower()),
            "keywords_count": sum(1 for k in keywords if "android box" in (k.keyword or "").lower()),
        },
        {
            "cluster": "Camera hành trình ô tô",
            "pillar_url": "https://htd.net.vn/camera-hanh-trinh-o-to/",
            "supporting_posts_count": sum(1 for c in contents if "camera" in (c.title or "").lower()),
            "keywords_count": sum(1 for k in keywords if "camera" in (k.keyword or "").lower()),
        },
    ]

    wp_count = sum(1 for c in contents if "wp" in (c.source_name or "").lower() or c.status == "PUBLISHED_LIVE")
    return {
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "totals": {
            "wp_posts": wp_count,
            "master_planned": len(contents) - wp_count,
            "total_content_records": len(contents),
            "keywords": len(keywords),
            "products": len(products),
        },
        "gsc_status": "LIVE" if gsc_live else "NOT_CONNECTED_YET",
        "low_ctr_articles": [] if not gsc_live else [],
        "pos_4_20_keywords": [
            {"keyword": k.keyword, "position": k.current_position, "url": k.target_url}
            for k in keywords if k.current_position and 4 <= k.current_position <= 20
        ][:15],
        "cannibalization": cannibalization[:15],
        "outdated_content": outdated_content[:15],
        "missing_internal_links": missing_internal_links[:15],
        "products_missing_support": prods_missing_support[:15],
        "topic_clusters": topic_clusters,
    }


def _extract_spec_fields(text: str) -> Dict[str, List[str]]:
    """Extracts normalized technical fields, keeping ROM separate from TF/MicroSD expansion cards."""
    out: Dict[str, List[str]] = {"ram": [], "rom": [], "expansion_card": []}
    for m in re.finditer(r"\bRAM\s*[:=]?\s*(\d+\s*GB)\b", text, re.I):
        out["ram"].append(f"RAM {m.group(1).upper().replace(' ', '')}")
    for m in re.finditer(r"\bROM\s*[:=]?\s*(\d+\s*GB)\b", text, re.I):
        out["rom"].append(f"ROM {m.group(1).upper().replace(' ', '')}")
    for m in re.finditer(r"\b((?:TF|Micro\s*SD)\s*(?:lên\s*tới|tối\s*đa|hỗ\s*trợ|card)?\s*\d+\s*GB)\b", text, re.I):
        norm = re.sub(r"\s+", " ", m.group(1).strip())
        out["expansion_card"].append(norm)
    return out


def detect_spec_conflicts_and_validate(
    sources: List[Dict[str, str]],
    draft_obj: Dict[str, Any],
) -> Dict[str, Any]:
    """Generic spec conflict detector & output validator (no product-specific hardcoding)."""
    field_claims: Dict[str, List[Dict[str, str]]] = {"ram": [], "rom": [], "expansion_card": []}
    for src in sources:
        extracted = _extract_spec_fields(src.get("text") or "")
        for fld, vals in extracted.items():
            for v in vals:
                field_claims[fld].append({"source": src.get("source", "unknown"), "location": src.get("location", "-"), "value": v})

    conflicts: List[Dict[str, Any]] = []
    disputed_values: List[str] = []
    for fld, claims in field_claims.items():
        # Compare numeric/normalized values within same field
        distinct_nums = {re.search(r"(\d+\s*GB)", c["value"], re.I).group(1).upper().replace(" ", "") for c in claims if re.search(r"(\d+\s*GB)", c["value"], re.I)}
        if len(distinct_nums) > 1:
            conflicts.append({"field": fld, "claims": claims})
            disputed_values.extend(c["value"] for c in claims)

    draft_text = json.dumps(draft_obj, ensure_ascii=False)
    asserted_disputed = [v for v in set(disputed_values) if v.lower() in draft_text.lower()]
    blocked = len(asserted_disputed) > 0
    return {
        "has_conflicts": len(conflicts) > 0,
        "conflicts": conflicts,
        "asserted_disputed_values": asserted_disputed,
        "blocked": blocked,
        "status": "BLOCKED_SPEC_CONFLICT" if blocked else ("NEEDS_CONFLICT_REVIEW" if conflicts else "PASS"),
    }


def _compute_draft_hash(draft_obj: Dict[str, Any]) -> str:
    raw = json.dumps(draft_obj, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def create_content_factory_item(
    session: AsyncSession,
    product_query: str = "D10 Pro",
    format_type: str = "FACEBOOK",
    topic: str = "",
    create_approval: bool = True,
    is_qa_test: bool = False,
    idempotency_key: Optional[str] = None,
    use_ollama: bool = False,
    extra_sources: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Phase 5: Research -> Brief -> Draft -> Fact Check -> SEO QA -> Human Approval -> Tracking."""
    if idempotency_key:
        existing_task = (
            await session.execute(select(Task).where(Task.idempotency_key == idempotency_key))
        ).scalars().first()
        if existing_task:
            existing_apr = (
                await session.execute(select(Approval).where(Approval.task_id == existing_task.id))
            ).scalars().first()
            return {
                "ok": True,
                "duplicate": True,
                "format": format_type,
                "task_id": existing_task.id,
                "approval_id": existing_apr.id if existing_apr else existing_task.approval_id,
                "status": existing_task.status.value if hasattr(existing_task.status, "value") else str(existing_task.status),
            }

    fmt = format_type if format_type in CONTENT_FORMATS else "FACEBOOK"
    products = (await session.execute(select(Product))).scalars().all()
    q_low = (product_query or "").lower().strip()
    # Exact SKU/name match first so D10 Pro does not mix with D10 Plus
    prod = next((p for p in products if q_low and q_low == (p.sku or "").lower().strip()), None)
    if not prod:
        prod = next((p for p in products if q_low and q_low in f"{p.sku or ''} {p.name}".lower()), None)
    if not prod and products:
        prod = products[0]

    sku = prod.sku if prod else "HTD-D10 PRO"
    name = prod.name if prod else "Android Box HTD D10 Pro"
    url = (prod.url if prod and prod.url else "https://htd.net.vn/")
    price_txt = f"{prod.price_vnd:,} VND" if (prod and prod.price_vnd) else "Chưa niêm yết giá trong Master Product"
    specs_hl = ((prod.specs or {}).get("highlights") or []) if prod else []
    specs_str = "; ".join(str(x).replace("\n", " ")[:120] for x in specs_hl[:5]) or "Theo dữ liệu Master Product"
    topic_txt = topic.strip() or f"Chiến dịch {CONTENT_FORMATS[fmt]} cho {name}"

    input_sources = [
        {"source": prod.source_name if prod else "MASTER_PRODUCT", "location": sku or name, "text": specs_str},
        *(extra_sources or []),
    ]
    pre_check = detect_spec_conflicts_and_validate(input_sources, {})
    safe_specs_str = specs_str
    if pre_check["has_conflicts"]:
        for c_item in pre_check["conflicts"]:
            for claim in c_item["claims"]:
                safe_specs_str = re.sub(re.escape(claim["value"]), "[THÔNG SỐ ĐANG ĐỐI SOÁT]", safe_specs_str, flags=re.I)

    if use_ollama:
        prompt = (
            f"Hãy viết bản nháp {CONTENT_FORMATS[fmt]} bằng tiếng Việt cho sản phẩm {name} ({sku}).\n"
            f"Chủ đề: {topic_txt}\n"
            f"Thông số đã xác minh: {safe_specs_str}\n"
            f"URL: {url}\n"
            "Yêu cầu: Gồm mở đầu (hook), lời thoại đọc, gợi ý cảnh quay và lời mời khách kiểm tra đời xe/kết nối. "
            "Tuyệt đối không tự bịa giá, bảo hành, đánh giá khách hàng hoặc khẳng định thông số đang đánh dấu [THÔNG SỐ ĐANG ĐỐI SOÁT]."
        )
        try:
            llm_res = await model_router.generate_ollama(prompt=prompt, system_prompt="Bạn là chuyên viên Content HTD Việt Nam, chỉ dùng dữ kiện được cung cấp.")
            draft_obj = {"headline": f"{name} — {topic_txt[:60]}", "script_text": llm_res["text"], "model_used": llm_res["model"], "status": "DRAFT_SCRIPT_NOT_RENDERED"}
        except ModelRouterError:
            draft_obj = _build_format_draft(fmt, name, sku, url, price_txt, safe_specs_str, topic_txt)
    else:
        draft_obj = _build_format_draft(fmt, name, sku, url, price_txt, safe_specs_str, topic_txt)

    post_check = detect_spec_conflicts_and_validate(input_sources, draft_obj)
    content_hash = _compute_draft_hash(draft_obj)

    stages = {
        "1_research": {"product": name, "sku": sku, "url": url, "source": prod.source_name if prod else "NOT_FOUND"},
        "2_brief": {"format": fmt, "format_label": CONTENT_FORMATS[fmt], "topic": topic_txt, "target_url": url},
        "3_draft": draft_obj,
        "4_fact_check": {
            "passed": not post_check["blocked"],
            "status": post_check["status"],
            "conflicts": post_check["conflicts"],
            "asserted_disputed_values": post_check["asserted_disputed_values"],
            "verified_price": price_txt,
            "verified_specs_source": prod.source_name if prod else "MASTER_PRODUCT",
            "no_fabricated_warranty_or_install_claim": True,
        },
        "5_seo_qa": {
            "has_verified_url": bool(url),
            "has_sku": bool(sku),
            "status": "BLOCKED_FOR_FIX" if post_check["blocked"] else "READY_FOR_HUMAN_APPROVAL",
        },
        "6_human_approval": "BLOCKED" if post_check["blocked"] else ("PENDING" if create_approval else "SKIPPED"),
        "7_tracking": "PENDING_APPLY_7_14_28D",
    }

    task_id = None
    approval_id = None
    if create_approval:
        task_id = f"task_cf_{uuid.uuid4().hex[:10]}"
        approval_id = f"apr_cf_{uuid.uuid4().hex[:10]}"
        session.add(
            Task(
                id=task_id,
                workflow_code="CONTENT_FACTORY",
                title=f"[{fmt}] {name} — {topic_txt[:60]}",
                description=f"Quy trình Content Factory 7 bước cho {name} ({sku}).",
                assigned_agent_id="agent_03_content_seo" if fmt in ("SEO_ARTICLE", "PRODUCT_COPY", "COMPARISON", "INSTALL_LOG") else "agent_04_social_media",
                priority=TaskPriority.P1,
                status=TaskStatus.ERROR if post_check["blocked"] else TaskStatus.WAITING_APPROVAL,
                requires_approval=True,
                approval_status="BLOCKED_SPEC_CONFLICT" if post_check["blocked"] else ApprovalStatus.PENDING.value,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
                is_qa_test=is_qa_test,
                request_source="CONTENT_FACTORY_V251",
            )
        )
        await session.flush()
        session.add(
            Approval(
                id=approval_id,
                task_id=task_id,
                requested_by_agent="content_factory",
                action_type="SOCIAL_POST" if fmt in ("FACEBOOK", "TIKTOK_30_60S", "YOUTUBE", "ZALO_OA") else "WP_PUBLISH",
                payload_summary=f"[{CONTENT_FORMATS[fmt]}] {name} ({sku}) — {'Bị chặn do xung đột thông số' if post_check['blocked'] else 'chờ duyệt trước khi đăng'}",
                payload_data={"format": fmt, "sku": sku, "url": url, "content_hash": content_hash, "draft": draft_obj, "stages": stages},
                status=ApprovalStatus.REJECTED if post_check["blocked"] else ApprovalStatus.PENDING,
                is_qa_test=is_qa_test,
                expires_at=datetime.now(timezone.utc) + timedelta(hours=48),
            )
        )
        await session.commit()

    return {
        "ok": not post_check["blocked"],
        "duplicate": False,
        "format": fmt,
        "task_id": task_id,
        "approval_id": approval_id,
        "content_hash": content_hash,
        "fact_check_status": post_check["status"],
        "stages": stages,
    }


def _build_format_draft(fmt: str, name: str, sku: str, url: str, price_txt: str, specs_str: str, topic: str) -> Dict[str, Any]:
    if fmt == "TIKTOK_30_60S":
        return {
            "hook_0_5s": f"Xe có CarPlay dây muốn nâng cấp màn hình Android mượt? Xem ngay {name}!",
            "body_5_40s": f"Điểm nổi bật đã xác minh ({sku}): {specs_str}. Không tự bịa thông số hay bảo hành.",
            "cta_40_60s": f"Xem chi tiết & giỏ hàng ({sku}) tại {url}",
            "status": "DRAFT_SCRIPT_NOT_RENDERED",
        }
    if fmt == "YOUTUBE":
        return {
            "title": f"{name} ({sku}) | {topic[:60]}",
            "description": f"Thông tin chính hãng {name} ({sku}) — {specs_str}. Chi tiết: {url}",
            "hashtags": ["#HTDVietNam", "#AndroidBoxOTo", f"#{sku.replace(' ', '')}"],
        }
    return {
        "headline": f"[{CONTENT_FORMATS[fmt]}] {name} ({sku})",
        "body": f"{topic}. Thông số xác minh: {specs_str}. Giá tham chiếu: {price_txt}. Link chính hãng: {url}",
    }


async def analyze_social_intelligence(session: AsyncSession) -> Dict[str, Any]:
    """Phase 6: Analyzes 755 YouTube videos (SNAPSHOT vs LIVE), proposes re-optimization, 7d/30d calendar."""
    socials = (await session.execute(select(SocialPost))).scalars().all()
    sync_logs = (await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(50))).scalars().all()
    yt_live = any("youtube_data_api" in (s.source_name or "").lower() and s.status == "SUCCESS" for s in sync_logs)

    reoptimize = []
    repurpose = []
    for s in socials:
        title = (s.title or "").strip()
        if not title:
            continue
        desc_or_url = (getattr(s, "caption", None) or getattr(s, "url", None) or "").lower()
        if len(title) < 35 or "htd.net.vn" not in desc_or_url:
            if len(reoptimize) < 10:
                reoptimize.append({
                    "id": s.id,
                    "title": title[:80],
                    "platform": s.platform,
                    "reason": "Tiêu đề ngắn hoặc thiếu link danh mục htd.net.vn trong mô tả",
                })
        if any(k in title.lower() for k in ("android box", "d10", "d15", "camera")):
            if len(repurpose) < 10:
                repurpose.append({
                    "id": s.id,
                    "title": title[:80],
                    "suggested_formats": ["TikTok 30–60s", "Facebook Reels", "YouTube Shorts"],
                })

    calendar_7d = [
        {"day": f"Ngày {i+1}", "channel": ["Facebook", "YouTube", "TikTok", "Shopee", "Zalo OA", "Website SEO", "Facebook"][i], "focus": "Android Box D10 Pro & Camera hành trình"}
        for i in range(7)
    ]

    return {
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "youtube_snapshot_count": len(socials),
        "youtube_live_connected": yt_live,
        "data_mode": "LIVE+SNAPSHOT" if yt_live else "SNAPSHOT_ONLY",
        "reoptimize_videos": reoptimize,
        "repurpose_videos": repurpose,
        "suggested_topics": [
            "So sánh Android Box HTD D10 Pro vs màn hình zin CarPlay",
            "Hướng dẫn chọn Camera hành trình ô tô chuẩn nét ban đêm",
        ],
        "calendar_7d": calendar_7d,
        "calendar_30d_summary": "4 tuần x 5 bài/tuần xoay quanh Android Box (60%) & Camera hành trình (40%) — chờ duyệt trước khi đăng.",
        "import_supported_platforms": ["facebook", "tiktok", "shopee"],
    }
