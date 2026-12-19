"""READ_ONLY HTD Master Data Importer with Upsert, Deduplication, and SNAPSHOT_MODE."""
import csv
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import openpyxl
from sqlmodel import select

from backend.config import BASE_DIR, settings
from backend.database import async_session_factory
from backend.models import Keyword, Product, SocialPost, SyncLog

EXPECTED_FILES = [
    ("MASTER PRODUCT.xlsx", "Product Master"),
    ("HTD SEO AI Content Master V2 – 2026.xlsx", "Content Master"),
    ("HTD_SEO_AI_CONTENT_MASTER_2026.xlsx", "Content Master"),
    ("HTD_MASTER_DATA_20261219.zip", "Master Archive"),
    ("HTD_MASTER_DATA_20261219.md", "Master Markdown"),
    ("HTD_SEO_TEAM_RUNBOOK_V1.md", "SEO Team Runbook"),
    ("HTD_PRIVATE_PROJECTS_DATA_SYNC.md", "Private Projects Sync"),
    ("YOUTUBE_755_SNAPSHOT_20261217.csv", "YouTube SEO Snapshot"),
]

LOCAL_SNAPSHOT_DIR = BASE_DIR / "data" / "snapshots"
LOCAL_SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)


def _hash_id(prefix: str, key: str) -> str:
    return f"{prefix}_{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}"


def scan_htd_sources() -> List[Dict[str, Any]]:
    """Scans workspace snapshots and configured HTD data roots (READ_ONLY)."""
    manifest: List[Dict[str, Any]] = []
    search_dirs = [LOCAL_SNAPSHOT_DIR] + settings.data_roots_list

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
                title = norm.get("title") or norm.get("video_title") or norm.get("ten_video") or ""
                if not title:
                    continue
                pid = _hash_id("yt", norm.get("video_id") or title)
                existing = await session.get(SocialPost, pid)
                views_raw = norm.get("views") or norm.get("view_count")
                views = int(views_raw) if views_raw and str(views_raw).isdigit() else None
                if existing:
                    existing.title = title
                    existing.views = views
                    existing.source_updated_at = src_mtime
                    session.add(existing)
                else:
                    session.add(
                        SocialPost(
                            id=pid,
                            platform="YouTube",
                            title=title,
                            target_product_url=norm.get("url") or norm.get("link"),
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


async def import_xlsx_snapshot(xlsx_path: Path) -> Dict[str, Any]:
    """Reads an XLSX workbook (READ_ONLY) and logs snapshot sync."""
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
