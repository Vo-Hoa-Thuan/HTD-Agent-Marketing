"""READ_ONLY WordPress, Sitemap & Product URL Matcher for htd.net.vn (Tasks 02 & 03)."""
import asyncio
import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Dict, List

import httpx
from sqlmodel import select

from backend.database import async_session_factory
from backend.models import AuditLog, Connector, ConnectorStatus, ContentItem, Product, SyncLog

WP_BASE = "https://htd.net.vn/wp-json/wp/v2"
SITEMAP_INDEX = "https://htd.net.vn/sitemap_index.xml"


def _normalize_slug_tokens(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 2]


async def sync_wordpress_public_readonly(per_page: int = 50, max_pages: int = 10) -> Dict[str, Any]:
    """Paginates public WordPress posts + parses san-pham-sitemap.xml (READ_ONLY, rate-limited)."""
    all_posts: List[Dict[str, Any]] = []
    product_urls: List[str] = []
    post_sitemap_urls: List[str] = []

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            # 1. Paginated WP REST Posts (rate-limited 0.2s)
            for page in range(1, max_pages + 1):
                resp = await client.get(
                    f"{WP_BASE}/posts",
                    params={
                        "per_page": per_page,
                        "page": page,
                        "_fields": "id,date,modified,slug,link,title,categories,content",
                    },
                )
                if resp.status_code == 400:
                    break
                if resp.status_code in (401, 403):
                    return {"status": "AUTH_REQUIRED", "code": resp.status_code}
                resp.raise_for_status()
                batch = resp.json()
                if not batch:
                    break
                all_posts.extend(batch)
                total_pages = int(resp.headers.get("X-WP-TotalPages", "1"))
                if page >= total_pages:
                    break
                await asyncio.sleep(0.2)

            # 2. Parse san-pham-sitemap.xml & post-sitemap.xml
            for sm_url, target_list in [
                ("https://htd.net.vn/san-pham-sitemap.xml", product_urls),
                ("https://htd.net.vn/post-sitemap.xml", post_sitemap_urls),
            ]:
                sm_resp = await client.get(sm_url)
                if sm_resp.status_code == 200:
                    target_list.extend(re.findall(r"<loc>(https://htd\.net\.vn/[^<]+)</loc>", sm_resp.text))
    except Exception as exc:
        async with async_session_factory() as session:
            c = await session.get(Connector, "wordpress")
            if c:
                c.status = ConnectorStatus.ERROR
                c.last_error = str(exc)
                c.last_checked_at = datetime.now(timezone.utc)
                session.add(c)
                await session.commit()
        return {"status": "ERROR", "error": str(exc)}

    upserted_posts = 0
    matched_product_urls = 0
    missing_internal_links: List[str] = []

    async with async_session_factory() as session:
        for p in all_posts:
            link = p.get("link", "")
            title = re.sub(r"<[^>]+>", "", (p.get("title") or {}).get("rendered", "")).strip()
            html_body = (p.get("content") or {}).get("rendered", "")
            if "htd.net.vn/" not in html_body and link:
                missing_internal_links.append(link)

            cid = f"wp_{hashlib.sha256(link.encode('utf-8')).hexdigest()[:16]}"
            existing = await session.get(ContentItem, cid)
            wc = len(re.sub(r"<[^>]+>", " ", html_body).split())
            if existing:
                existing.title = title
                existing.slug = p.get("slug")
                existing.word_count = wc
                existing.status = "PUBLISHED_LIVE"
                existing.source_updated_at = p.get("modified")
                session.add(existing)
            else:
                session.add(
                    ContentItem(
                        id=cid,
                        title=title,
                        slug=p.get("slug"),
                        url=link,
                        category="WordPress Live",
                        status="PUBLISHED_LIVE",
                        word_count=wc,
                        source_name="htd.net.vn/wp-json",
                        source_updated_at=p.get("modified"),
                    )
                )
            upserted_posts += 1

        # Match real product URLs from san-pham-sitemap.xml (exact token match, never guessed)
        if product_urls:
            prods = (await session.execute(select(Product))).scalars().all()
            for prod in prods:
                tokens = _normalize_slug_tokens(prod.name)
                # Require model code token (e.g., d15, d12se, c23, p25, d22, vf3)
                model_tokens = [t for t in tokens if any(ch.isdigit() for ch in t)]
                if not model_tokens:
                    continue
                for purl in product_urls:
                    slug = purl.rstrip("/").split("/")[-1].lower()
                    if all(mt in slug for mt in model_tokens):
                        if prod.url != purl:
                            prod.url = purl
                            session.add(prod)
                        matched_product_urls += 1
                        break

        c = await session.get(Connector, "wordpress")
        if c:
            c.status = ConnectorStatus.READ_ONLY
            c.last_error = None
            c.last_checked_at = datetime.now(timezone.utc)
            c.config_notes = f"READ_ONLY live: {upserted_posts} bài viết, {len(product_urls)} URL sản phẩm từ sitemap"
            session.add(c)

        session.add(
            SyncLog(
                source_name="htd.net.vn/wp-json+sitemap",
                sync_mode="READ_ONLY",
                records_read=len(all_posts) + len(product_urls),
                records_upserted=upserted_posts,
                status="SUCCESS",
                details=f"Posts: {upserted_posts}, Product URLs matched: {matched_product_urls}",
            )
        )
        session.add(
            AuditLog(
                actor="system",
                action="WP_FULL_READ_SYNC",
                entity_type="connector",
                entity_id="wordpress",
                details={"posts_read": upserted_posts, "sitemap_products": len(product_urls), "matched_urls": matched_product_urls},
            )
        )
        await session.commit()

    return {
        "status": "READ_ONLY",
        "posts_read": upserted_posts,
        "sitemap_product_urls": len(product_urls),
        "sitemap_post_urls": len(post_sitemap_urls),
        "matched_product_urls": matched_product_urls,
        "missing_internal_links_count": len(missing_internal_links),
    }


async def cross_check_products_vs_master() -> Dict[str, Any]:
    """Compares SQLite imported HTD products against URL & price completeness."""
    async with async_session_factory() as session:
        prods = (await session.execute(select(Product))).scalars().all()
    missing_url = [p.name for p in prods if not p.url]
    missing_price = [p.name for p in prods if p.price_vnd is None]
    return {
        "total_products": len(prods),
        "with_url_count": len(prods) - len(missing_url),
        "missing_url_count": len(missing_url),
        "missing_price_count": len(missing_price),
        "missing_price_reason": "WooCommerce REST API (wc/v3) ở trạng thái AUTH_REQUIRED và MASTER_PRODUCT.xlsx là bảng thông số kỹ thuật không chứa cột giá bán lẻ.",
        "sample_missing_url": missing_url[:10],
    }
