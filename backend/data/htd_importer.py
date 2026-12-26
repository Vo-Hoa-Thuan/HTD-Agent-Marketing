"""READ_ONLY HTD Master Data Importer with Upsert, Deduplication, and SNAPSHOT_MODE."""
import csv
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import openpyxl
from sqlmodel import select

from backend.config import BASE_DIR, settings
from backend.database import async_session_factory, sync_kb_fts
from backend.models import ContentItem, Keyword, KnowledgeBase, Product, SocialPost, SyncLog

EXPECTED_FILES = [
    ("MASTER_PRODUCT.xlsx", "Product Master"),
    ("HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx", "Content Master V2"),
    ("HTD_SEO_AI_CONTENT_MASTER_2026.xlsx", "Content Master"),
    ("sitemap_snapshot.md", "HTD Website Sitemap"),
    ("HTD_MASTER_DATA_20261219.zip", "Master Archive"),
    ("HTD_MASTER_DATA_20261219.md", "Master Markdown"),
    ("HTD_SEO_TEAM_RUNBOOK_V1.md", "SEO Team Runbook"),
    ("HTD_PRIVATE_PROJECTS_DATA_SYNC.md", "Private Projects Sync"),
    ("YOUTUBE_755_SNAPSHOT_20261217.csv", "YouTube SEO Snapshot"),
]

LOCAL_SNAPSHOT_DIR = BASE_DIR / "data" / "snapshots"
MASTER_DATA_DIR = BASE_DIR / "data" / "snapshots" / "HTD_MASTER_DATA_20261219"
LEGACY_MASTER_DIR = BASE_DIR / "HTD_MASTER_DATA_20261219"
LOCAL_SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)


def _hash_id(prefix: str, key: str) -> str:
    return f"{prefix}_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}"


def scan_htd_sources() -> List[Dict[str, Any]]:
    """Scans workspace snapshots and configured HTD data roots (READ_ONLY)."""
    manifest: List[Dict[str, Any]] = []
    search_dirs = [MASTER_DATA_DIR, LEGACY_MASTER_DIR, LOCAL_SNAPSHOT_DIR] + settings.data_roots_list

    for fname, owner in EXPECTED_FILES:
        found_path: Path | None = None
        access_status = "NOT_FOUND"
        updated_str = None

        for root in search_dirs:
            try:
                if not root.exists():
                    continue
                direct = root / fname
                if direct.exists() and direct.is_file():
                    found_path = direct
                    access_status = "READ_ONLY"
                    updated_str = datetime.fromtimestamp(
                        direct.stat().st_mtime, tz=timezone.utc
                    ).strftime("%Y-%m-%d %H:%M:%S UTC")
                    break
            except PermissionError:
                access_status = "ACCESS_DENIED"

        manifest.append(
            {
                "source_name": fname,
                "owner": owner,
                "path": str(found_path) if found_path else "Chưa tìm thấy trong workspace / quyền đọc hiện tại",
                "updated_at": updated_str or "N/A",
                "access_status": access_status,
                "sync_status": "READY_SNAPSHOT" if found_path else "MISSING",
                "missing_data": "" if found_path else f"Thiếu file {fname}",
                "user_action": "" if found_path else f"Copy (READ_ONLY) hoặc cấp quyền đọc file {fname} vào data/snapshots/",
            }
        )
    return manifest


async def import_csv_snapshot(csv_path: Path, source_type: str = "auto") -> Dict[str, Any]:
    """Imports a CSV snapshot into SQLite using Upsert + Deduplication (READ_ONLY on source)."""
    records_read = 0
    upserted = 0
    skipped_dup = 0
    seen_hashes = set()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    records_read = len(rows)
    src_mtime = datetime.fromtimestamp(csv_path.stat().st_mtime, tz=timezone.utc).isoformat()

    async with async_session_factory() as session:
        for row in rows:
            norm = {k.strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}
            row_sig = hashlib.sha256(str(sorted(norm.items())).encode("utf-8")).hexdigest()
            if row_sig in seen_hashes:
                skipped_dup += 1
                continue
            seen_hashes.add(row_sig)

            # Detect type
            if source_type == "youtube" or "video" in norm or "video_id" in norm or "youtube" in csv_path.name.lower():
                title = (
                    norm.get("title")
                    or norm.get("video_title")
                    or norm.get("ten_video")
                    or norm.get("tiêu đề tại thời điểm quét")
                    or ""
                )
                if not title:
                    continue
                vid_url = norm.get("url") or norm.get("link") or ""
                pid = _hash_id("yt", norm.get("video_id") or vid_url or title)
                existing = await session.get(SocialPost, pid)
                views_raw = norm.get("views") or norm.get("view_count") or norm.get("search views (snapshot)")
                views = int(views_raw) if views_raw and str(views_raw).isdigit() else None
                caption_note = norm.get("top 20 - đề xuất") or norm.get("top 20 - định hướng") or None
                if existing:
                    existing.title = title
                    existing.views = views
                    existing.caption = caption_note or existing.caption
                    existing.source_updated_at = src_mtime
                    session.add(existing)
                else:
                    session.add(
                        SocialPost(
                            id=pid,
                            platform="YouTube",
                            title=title,
                            caption=caption_note,
                            target_product_url=vid_url or None,
                            views=views,
                            status="PUBLISHED",
                            source_name=csv_path.name,
                            source_updated_at=src_mtime,
                        )
                    )
                upserted += 1

            elif source_type == "keywords" or "keyword" in norm or "tu_khoa" in norm:
                kw = norm.get("keyword") or norm.get("tu_khoa") or ""
                if not kw:
                    continue
                kid = _hash_id("kw", kw.lower())
                existing = await session.get(Keyword, kid)
                vol_raw = norm.get("volume")
                vol = int(vol_raw) if vol_raw and str(vol_raw).isdigit() else None
                if existing:
                    existing.category = norm.get("category") or existing.category
                    existing.volume = vol if vol is not None else existing.volume
                    existing.source_updated_at = src_mtime
                    session.add(existing)
                else:
                    session.add(
                        Keyword(
                            id=kid,
                            keyword=kw,
                            category=norm.get("category") or norm.get("danh_muc"),
                            search_intent=norm.get("intent") or norm.get("search_intent"),
                            volume=vol,
                            target_url=norm.get("url") or norm.get("target_url"),
                            source_name=csv_path.name,
                            source_updated_at=src_mtime,
                        )
                    )
                upserted += 1

            elif source_type == "products" or "product" in norm or "ten_san_pham" in norm or "sku" in norm:
                name = norm.get("name") or norm.get("ten_san_pham") or norm.get("product_name") or ""
                if not name:
                    continue
                pid = _hash_id("prod", norm.get("sku") or name.lower())
                existing = await session.get(Product, pid)
                price_raw = norm.get("price_vnd") or norm.get("gia") or norm.get("price")
                price = int(float(str(price_raw).replace(",", "").replace(".", ""))) if price_raw and str(price_raw).replace(",", "").replace(".", "").isdigit() else None
                cat = norm.get("category") or norm.get("danh_muc") or "Khác"
                prio = 1 if any(k in cat.lower() for k in ("android box", "camera")) else 2
                if existing:
                    existing.name = name
                    existing.category = cat
                    existing.price_vnd = price if price is not None else existing.price_vnd
                    existing.source_updated_at = src_mtime
                    session.add(existing)
                else:
                    session.add(
                        Product(
                            id=pid,
                            sku=norm.get("sku"),
                            name=name,
                            category=cat,
                            price_vnd=price,
                            url=norm.get("url") or norm.get("link"),
                            priority_rank=prio,
                            source_name=csv_path.name,
                            source_updated_at=src_mtime,
                        )
                    )
                upserted += 1

        session.add(
            SyncLog(
                source_name=csv_path.name,
                sync_mode="SNAPSHOT_MODE",
                records_read=records_read,
                records_upserted=upserted,
                records_skipped_dup=skipped_dup,
                status="SUCCESS",
                details=f"Imported from {csv_path}",
            )
        )
        await session.commit()

    return {
        "source_name": csv_path.name,
        "sync_mode": "SNAPSHOT_MODE",
        "records_read": records_read,
        "records_upserted": upserted,
        "records_skipped_dup": skipped_dup,
    }


def _infer_htd_category(model_name: str) -> tuple[str, int]:
    u = model_name.upper()
    if any(k in u for k in ("HTD-D", "D10", "D12", "D14", "D15", "AP 168")):
        return "Android Box ô tô", 1
    if any(k in u for k in ("HTD-C", "HTD C")):
        return "Camera hành trình ô tô", 1
    if any(k in u for k in ("MHU", "ODO", "VF3", "GƯƠNG")):
        return "Phụ kiện VinFast", 2
    if "TP " in u or "TP-" in u:
        return "Cảm biến áp suất lốp", 2
    if any(k in u for k in ("P25", "PK026")):
        return "Bơm lốp và kích bình", 2
    return "Phụ kiện ô tô HTD", 2


async def import_master_product_xlsx(xlsx_path: Path) -> Dict[str, Any]:
    """Imports HTD MASTER_PRODUCT.xlsx (READ_ONLY) into products + knowledge_base + FTS5."""
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    src_mtime = datetime.fromtimestamp(xlsx_path.stat().st_mtime, tz=timezone.utc).isoformat()
    skip_sheets = {"NOTE R&D", "DANH MỤC", "TÍNH NĂNG ĐẶC BIỆT HTD"}
    upserted = 0
    conflicts = 0

    async with async_session_factory() as session:
        for sname in wb.sheetnames:
            if sname.strip() in skip_sheets:
                continue
            model_name = sname.strip()
            cat, prio = _infer_htd_category(model_name)
            ws = wb[sname]
            specs_lines: List[str] = []
            for row in ws.iter_rows(values_only=True):
                vals = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if vals:
                    specs_lines.append(" — ".join(vals[:2]))
                if len(specs_lines) >= 12:
                    break

            pid = _hash_id("prod", model_name.lower())
            existing = await session.get(Product, pid)
            specs_dict = {"highlights": specs_lines[:10]}
            if existing:
                if existing.specs != specs_dict:
                    conflicts += 1
                existing.name = model_name
                existing.category = cat
                existing.priority_rank = prio
                existing.specs = specs_dict
                existing.source_name = xlsx_path.name
                existing.source_updated_at = src_mtime
                session.add(existing)
            else:
                session.add(
                    Product(
                        id=pid,
                        sku=model_name,
                        name=model_name,
                        category=cat,
                        price_vnd=None,
                        specs=specs_dict,
                        priority_rank=prio,
                        source_name=xlsx_path.name,
                        source_updated_at=src_mtime,
                    )
                )

            kb_id = _hash_id("kb_prod", model_name.lower())
            kb_content = f"Sản phẩm {model_name} (Danh mục: {cat}): " + " | ".join(specs_lines[:6])
            kb_existing = await session.get(KnowledgeBase, kb_id)
            if kb_existing:
                kb_existing.content = kb_content[:1500]
                kb_existing.source_updated_at = src_mtime
                session.add(kb_existing)
            else:
                session.add(
                    KnowledgeBase(
                        id=kb_id,
                        topic=f"Thông số {model_name}",
                        category=cat,
                        content=kb_content[:1500],
                        source_name=xlsx_path.name,
                        source_path=str(xlsx_path),
                        source_updated_at=src_mtime,
                    )
                )
            upserted += 1

        session.add(
            SyncLog(
                source_name=xlsx_path.name,
                sync_mode="SNAPSHOT_MODE",
                records_read=len(wb.sheetnames),
                records_upserted=upserted,
                conflicts_detected=conflicts,
                status="SUCCESS",
                details="Imported MASTER_PRODUCT product sheets into products + kb_fts",
            )
        )
        await session.commit()

    wb.close()
    await sync_kb_fts()
    return {
        "source_name": xlsx_path.name,
        "sync_mode": "SNAPSHOT_MODE",
        "records_upserted": upserted,
        "conflicts_detected": conflicts,
    }


async def import_content_master_xlsx(xlsx_path: Path) -> Dict[str, Any]:
    """Imports HTD_SEO_AI_CONTENT_MASTER*.xlsx (READ_ONLY) into keywords + content."""
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    src_mtime = datetime.fromtimestamp(xlsx_path.stat().st_mtime, tz=timezone.utc).isoformat()
    records_read = 0
    upserted = 0
    skipped_dup = 0
    seen_kw = set()

    async with async_session_factory() as session:
        for sname in wb.sheetnames:
            if sname.startswith("00") or sname.startswith("06"):
                continue
            ws = wb[sname]
            rows = list(ws.iter_rows(values_only=True))
            if not rows:
                continue
            headers = [str(h).strip().lower() if h is not None else "" for h in rows[0]]
            kw_idx = next((i for i, h in enumerate(headers) if "từ khóa" in h), None)
            cat_idx = next((i for i, h in enumerate(headers) if "danh mục" in h or "cluster" in h), None)
            intent_idx = next((i for i, h in enumerate(headers) if "intent" in h), None)
            url_idx = next((i for i, h in enumerate(headers) if "url" in h), None)
            status_idx = next((i for i, h in enumerate(headers) if "trạng thái" in h), None)
            if kw_idx is None:
                continue

            for r in rows[1:]:
                records_read += 1
                kw = str(r[kw_idx]).strip() if kw_idx < len(r) and r[kw_idx] is not None else ""
                if not kw:
                    continue
                k_low = kw.lower()
                if k_low in seen_kw:
                    skipped_dup += 1
                    continue
                seen_kw.add(k_low)

                cat = str(r[cat_idx]).strip() if cat_idx is not None and cat_idx < len(r) and r[cat_idx] else sname
                intent = str(r[intent_idx]).strip() if intent_idx is not None and intent_idx < len(r) and r[intent_idx] else None
                url = str(r[url_idx]).strip() if url_idx is not None and url_idx < len(r) and r[url_idx] else None
                st = str(r[status_idx]).strip() if status_idx is not None and status_idx < len(r) and r[status_idx] else "PLANNED"

                kid = _hash_id("kw", k_low)
                existing_kw = await session.get(Keyword, kid)
                if existing_kw:
                    existing_kw.category = cat
                    existing_kw.search_intent = intent or existing_kw.search_intent
                    existing_kw.target_url = url or existing_kw.target_url
                    existing_kw.source_updated_at = src_mtime
                    session.add(existing_kw)
                else:
                    session.add(
                        Keyword(
                            id=kid,
                            keyword=kw,
                            category=cat,
                            search_intent=intent,
                            target_url=url,
                            source_name=xlsx_path.name,
                            source_updated_at=src_mtime,
                        )
                    )

                cid = _hash_id("cnt", k_low)
                existing_c = await session.get(ContentItem, cid)
                if existing_c:
                    existing_c.status = st
                    existing_c.url = url or existing_c.url
                    existing_c.source_updated_at = src_mtime
                    session.add(existing_c)
                else:
                    session.add(
                        ContentItem(
                            id=cid,
                            title=kw,
                            category=cat,
                            primary_keyword=kw,
                            url=url,
                            status=st,
                            source_name=xlsx_path.name,
                            source_updated_at=src_mtime,
                        )
                    )
                upserted += 1

        session.add(
            SyncLog(
                source_name=xlsx_path.name,
                sync_mode="SNAPSHOT_MODE",
                records_read=records_read,
                records_upserted=upserted,
                records_skipped_dup=skipped_dup,
                status="SUCCESS",
                details="Imported Content & Keyword Master",
            )
        )
        await session.commit()

    wb.close()
    return {
        "source_name": xlsx_path.name,
        "sync_mode": "SNAPSHOT_MODE",
        "records_read": records_read,
        "records_upserted": upserted,
        "records_skipped_dup": skipped_dup,
    }


async def import_xlsx_snapshot(xlsx_path: Path) -> Dict[str, Any]:
    """Routes XLSX snapshot to specialized HTD Master importer or generic sheet counter."""
    name_u = xlsx_path.name.upper()
    if "MASTER_PRODUCT" in name_u or "MASTER PRODUCT" in name_u:
        return await import_master_product_xlsx(xlsx_path)
    if "CONTENT_MASTER" in name_u or "CONTENT MASTER" in name_u:
        return await import_content_master_xlsx(xlsx_path)

    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    sheet_names = wb.sheetnames
    total_rows = 0
    for sname in sheet_names:
        ws = wb[sname]
        for _ in ws.iter_rows(values_only=True):
            total_rows += 1
    wb.close()

    async with async_session_factory() as session:
        session.add(
            SyncLog(
                source_name=xlsx_path.name,
                sync_mode="SNAPSHOT_MODE",
                records_read=total_rows,
                records_upserted=0,
                records_skipped_dup=0,
                status="SUCCESS",
                details=f"Sheets: {', '.join(sheet_names)}",
            )
        )
        await session.commit()

    return {
        "source_name": xlsx_path.name,
        "sync_mode": "SNAPSHOT_MODE",
        "sheets": sheet_names,
        "records_read": total_rows,
    }


async def import_markdown_kb(md_path: Path) -> Dict[str, Any]:
    """Chunks a Markdown handoff/runbook by ## headings into knowledge_base + FTS5."""
    text = md_path.read_text(encoding="utf-8")
    src_mtime = datetime.fromtimestamp(md_path.stat().st_mtime, tz=timezone.utc).isoformat()
    sections = [s.strip() for s in text.split("\n## ") if s.strip()]
    upserted = 0

    async with async_session_factory() as session:
        for idx, sec in enumerate(sections):
            lines = sec.splitlines()
            heading = lines[0].lstrip("# ").strip()[:120]
            body = "\n".join(lines[1:]).strip()
            if not body:
                continue
            kb_id = _hash_id("kb_md", f"{md_path.name}:{idx}:{heading}")
            existing = await session.get(KnowledgeBase, kb_id)
            if existing:
                existing.topic = heading
                existing.content = body[:2500]
                existing.source_updated_at = src_mtime
                session.add(existing)
            else:
                session.add(
                    KnowledgeBase(
                        id=kb_id,
                        topic=heading,
                        category="htd_master_handoff",
                        content=body[:2500],
                        source_name=md_path.name,
                        source_path=str(md_path),
                        source_updated_at=src_mtime,
                    )
                )
            upserted += 1

        session.add(
            SyncLog(
                source_name=md_path.name,
                sync_mode="SNAPSHOT_MODE",
                records_read=len(sections),
                records_upserted=upserted,
                status="SUCCESS",
                details=f"Chunked into {upserted} FTS5 KnowledgeBase sections",
            )
        )
        await session.commit()

    await sync_kb_fts()
    return {"source_name": md_path.name, "sync_mode": "SNAPSHOT_MODE", "sections_upserted": upserted}


def _parse_txt_row(line: str) -> Dict[str, str]:
    """Parses 'R2 | A=1 | B=HƯỚNG DẪN | ...' into {'A': '1', 'B': 'HƯỚNG DẪN', ...}."""
    import re
    parts = re.split(r" \| (?=[A-Z]{1,2}=)", line)
    cells: Dict[str, str] = {}
    for p in parts[1:]:
        if "=" in p:
            col, val = p.split("=", 1)
            cells[col.strip()] = val.replace("\\n", "\n").strip()
    return cells


async def import_htd_txt_master(txt_path: Path) -> Dict[str, Any]:
    """Imports HTD cell-preserved TXT exports (01-MASTER-PRODUCT, 02-V2, 03-Content-Master) into SQLite + FTS5."""
    text = txt_path.read_text(encoding="utf-8")
    src_mtime = datetime.fromtimestamp(txt_path.stat().st_mtime, tz=timezone.utc).isoformat()
    lines = text.splitlines()

    current_section = ""
    headers: Dict[str, str] = {}
    records_read = 0
    upserted = 0
    skipped_dup = 0
    seen_kw = set()

    async with async_session_factory() as session:
        for line in lines:
            if line.startswith("## "):
                current_section = line[3:].strip()
                headers = {}
                continue
            if not line.startswith("R"):
                continue
            if current_section in ("00 - CÁCH DÙNG", "06 - PROMPT MASTER", "NOTE R&D"):
                continue

            cells = _parse_txt_row(line)
            if not cells:
                continue

            # Detect header row (exact cell value 'từ khóa chính')
            if any(v.strip().lower() == "từ khóa chính" for v in cells.values()):
                headers = {k: v.strip().lower() for k, v in cells.items()}
                continue

            # Content Master TXT rows
            if headers:
                records_read += 1
                col_by_name = {headers[k]: cells.get(k, "") for k in headers if k in cells}
                kw = col_by_name.get("từ khóa chính", "").strip()
                if not kw:
                    continue
                k_low = kw.lower()
                if k_low in seen_kw:
                    skipped_dup += 1
                    continue
                seen_kw.add(k_low)

                cat = col_by_name.get("danh mục wp") or col_by_name.get("seo cluster") or current_section
                intent = col_by_name.get("search intent") or None
                status = col_by_name.get("trạng thái") or "Chưa viết"
                url = col_by_name.get("url sau đăng") or None

                kid = _hash_id("kw", k_low)
                existing_kw = await session.get(Keyword, kid)
                if existing_kw:
                    existing_kw.category = cat
                    existing_kw.search_intent = intent or existing_kw.search_intent
                    existing_kw.target_url = url or existing_kw.target_url
                    existing_kw.source_name = txt_path.name
                    existing_kw.source_updated_at = src_mtime
                    session.add(existing_kw)
                else:
                    session.add(
                        Keyword(
                            id=kid,
                            keyword=kw,
                            category=cat,
                            search_intent=intent,
                            target_url=url,
                            source_name=txt_path.name,
                            source_updated_at=src_mtime,
                        )
                    )

                cid = _hash_id("cnt", k_low)
                existing_c = await session.get(ContentItem, cid)
                if existing_c:
                    existing_c.status = status
                    existing_c.url = url or existing_c.url
                    existing_c.source_name = txt_path.name
                    existing_c.source_updated_at = src_mtime
                    session.add(existing_c)
                else:
                    session.add(
                        ContentItem(
                            id=cid,
                            title=kw,
                            category=cat,
                            primary_keyword=kw,
                            url=url,
                            status=status,
                            source_name=txt_path.name,
                            source_updated_at=src_mtime,
                        )
                    )
                upserted += 1

        session.add(
            SyncLog(
                source_name=txt_path.name,
                sync_mode="SNAPSHOT_MODE",
                records_read=records_read,
                records_upserted=upserted,
                records_skipped_dup=skipped_dup,
                status="SUCCESS",
                details=f"Imported HTD TXT Master ({txt_path.name})",
            )
        )
        await session.commit()

    await sync_kb_fts()
    return {
        "source_name": txt_path.name,
        "sync_mode": "SNAPSHOT_MODE",
        "records_read": records_read,
        "records_upserted": upserted,
        "records_skipped_dup": skipped_dup,
    }
