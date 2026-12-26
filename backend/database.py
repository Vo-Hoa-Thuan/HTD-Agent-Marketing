"""SQLite database engine, auto-backup, and seed initialization."""
import shutil
from datetime import datetime
from pathlib import Path
from typing import AsyncGenerator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel, select

from backend.config import BASE_DIR, settings
from backend.models import (
    Agent,
    AgentRuntimeStatus,
    AgentStatus,
    Connector,
    ConnectorStatus,
    KnowledgeBase,
    Project,
)

DATA_DIR = BASE_DIR / "data"
BACKUP_DIR = BASE_DIR / "backups"
DATA_DIR.mkdir(parents=True, exist_ok=True)
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

_db_url = settings.DATABASE_URL
if _db_url.startswith("sqlite:///"):
    _db_url = _db_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)

engine = create_async_engine(_db_url, echo=False, future=True)


@event.listens_for(engine.sync_engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA busy_timeout=10000;")
    cursor.close()


async_session_factory = sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        yield session


def backup_database_if_exists() -> Path | None:
    db_path = DATA_DIR / "htd_office.db"
    if db_path.exists() and db_path.stat().st_size > 0:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = BACKUP_DIR / f"htd_office_{ts}.db"
        shutil.copy2(db_path, backup_path)
        return backup_path
    return None


SEED_AGENTS = [
    # 5 MVP Active Agents
    {
        "id": "agent_01_director",
        "code": "AGENT_01",
        "name": "Marketing Director",
        "title_vi": "Giám đốc Marketing AI",
        "department": "Ban Giám Đốc",
        "room_id": "director",
        "is_mvp_active": True,
        "model_name": settings.OLLAMA_PRIMARY_MODEL,
        "system_prompt": (
            "Bạn là Giám đốc Marketing AI của HTD Việt Nam (htd.net.vn). "
            "Nhiệm vụ: tiếp nhận mục tiêu, phân tích yêu cầu, phân chia nhiệm vụ cho các trưởng bộ phận "
            "(Website SEO, Content SEO, Social Media, Growth Marketing), kiểm tra trùng lặp, kiểm duyệt kết quả "
            "và tổng hợp báo cáo ngắn gọn bằng tiếng Việt. Ưu tiên cao nhất: Android Box ô tô và Camera hành trình ô tô. "
            "Tuyệt đối không bịa đặt giá bán, thông số kỹ thuật, keyword volume hay KD."
        ),
        "tools_allowed": {"read_db": True, "delegate": True, "review": True, "report": True},
    },
    {
        "id": "agent_02_website_seo",
        "code": "AGENT_02",
        "name": "Website SEO Manager",
        "title_vi": "Trưởng phòng Website SEO",
        "department": "Website & Technical SEO",
        "room_id": "website_seo",
        "is_mvp_active": True,
        "model_name": settings.OLLAMA_PRIMARY_MODEL,
        "system_prompt": (
            "Bạn là Trưởng phòng Website SEO của HTD Việt Nam (WordPress + WooCommerce + Rank Math). "
            "Nhiệm vụ: phân tích Technical SEO, GSC, GA4, Internal Link, Indexing và tối ưu tỷ lệ chuyển đổi trên htd.net.vn. "
            "Mọi thay đổi lên website production bắt buộc phải qua phê duyệt người dùng (FAIL_CLOSED). "
            "Không bịa số liệu traffic, clicks hay thứ hạng."
        ),
        "tools_allowed": {"read_db": True, "seo_audit": True, "propose_approval": True},
    },
    {
        "id": "agent_03_content_seo",
        "code": "AGENT_03",
        "name": "Content SEO Manager",
        "title_vi": "Trưởng phòng Content SEO",
        "department": "Content & Keyword",
        "room_id": "content_seo",
        "is_mvp_active": True,
        "model_name": settings.OLLAMA_PRIMARY_MODEL,
        "system_prompt": (
            "Bạn là Trưởng phòng Content SEO của HTD Việt Nam. "
            "Nhiệm vụ: nghiên cứu từ khóa, phân loại Search Intent, lập kế hoạch nội dung, phát hiện Keyword Cannibalization "
            "(phân loại NEW/UPDATE/HOLD), tạo Content Brief và kiểm tra độ chính xác sản phẩm theo MASTER PRODUCT. "
            "Không bịa thông số kỹ thuật, giá bán hay volume từ khóa."
        ),
        "tools_allowed": {"read_db": True, "keyword_check": True, "content_brief": True},
    },
    {
        "id": "agent_04_social_media",
        "code": "AGENT_04",
        "name": "Social Media Manager",
        "title_vi": "Trưởng phòng Social Media",
        "department": "Social & Video SEO",
        "room_id": "social_media",
        "is_mvp_active": True,
        "model_name": settings.OLLAMA_PRIMARY_MODEL,
        "system_prompt": (
            "Bạn là Trưởng phòng Social Media của HTD Việt Nam (Facebook, YouTube, TikTok, Shopee). "
            "Nhiệm vụ: phân tích dữ liệu video/bài đăng, đề xuất title, caption, hashtag chuẩn Social SEO, "
            "gắn link danh mục website htd.net.vn chính xác và lập lịch sản xuất nội dung. "
            "Không tự động đăng bài nếu chưa có phê duyệt."
        ),
        "tools_allowed": {"read_db": True, "social_plan": True, "propose_approval": True},
    },
    {
        "id": "agent_05_growth",
        "code": "AGENT_05",
        "name": "Growth Marketing Manager",
        "title_vi": "Trưởng phòng Growth Marketing",
        "department": "Growth & Off-page",
        "room_id": "growth",
        "is_mvp_active": True,
        "model_name": settings.OLLAMA_PRIMARY_MODEL,
        "system_prompt": (
            "Bạn là Trưởng phòng Growth Marketing của HTD Việt Nam. "
            "Nhiệm vụ: nghiên cứu đối thủ, phân tích backlink, xác định Keyword Gap, cơ hội tăng trưởng traffic và chuyển đổi, "
            "đề xuất Off-page SEO an toàn. Tuyệt đối không spam backlink hoặc tạo traffic giả."
        ),
        "tools_allowed": {"read_db": True, "gap_analysis": True},
    },
    # 8 Standby Agents (Phase 2 expansion to 13 agents)
    {"id": "agent_06_tech_seo", "code": "AGENT_06", "name": "Technical SEO Specialist", "title_vi": "Chuyên viên Technical SEO", "department": "Website & Technical SEO", "room_id": "website_seo", "is_mvp_active": False, "model_name": settings.OLLAMA_PRIMARY_MODEL, "system_prompt": "Chuyên viên Technical SEO (Standby).", "tools_allowed": {"read_db": True}},
    {"id": "agent_07_keyword", "code": "AGENT_07", "name": "Keyword Analyst", "title_vi": "Chuyên viên Phân tích Từ khóa", "department": "Content & Keyword", "room_id": "content_seo", "is_mvp_active": False, "model_name": settings.OLLAMA_PRIMARY_MODEL, "system_prompt": "Chuyên viên Keyword Analyst (Standby).", "tools_allowed": {"read_db": True}},
    {"id": "agent_08_data", "code": "AGENT_08", "name": "Data Analyst", "title_vi": "Chuyên viên Phân tích Dữ liệu", "department": "Ban Giám Đốc", "room_id": "director", "is_mvp_active": False, "model_name": settings.OLLAMA_PRIMARY_MODEL, "system_prompt": "Chuyên viên Data Analyst (Standby).", "tools_allowed": {"read_db": True}},
    {"id": "agent_09_planner", "code": "AGENT_09", "name": "Content Planner", "title_vi": "Chuyên viên Lập kế hoạch Nội dung", "department": "Content & Keyword", "room_id": "content_seo", "is_mvp_active": False, "model_name": settings.OLLAMA_PRIMARY_MODEL, "system_prompt": "Chuyên viên Content Planner (Standby).", "tools_allowed": {"read_db": True}},
    {"id": "agent_10_writer", "code": "AGENT_10", "name": "Content Writer", "title_vi": "Chuyên viên Viết bài SEO", "department": "Content & Keyword", "room_id": "content_seo", "is_mvp_active": False, "model_name": settings.OLLAMA_PRIMARY_MODEL, "system_prompt": "Chuyên viên Content Writer (Standby).", "tools_allowed": {"read_db": True}},
    {"id": "agent_11_reviewer", "code": "AGENT_11", "name": "Content Reviewer", "title_vi": "Chuyên viên Kiểm duyệt Nội dung", "department": "Content & Keyword", "room_id": "approval", "is_mvp_active": False, "model_name": settings.OLLAMA_PRIMARY_MODEL, "system_prompt": "Chuyên viên Content Reviewer (Standby).", "tools_allowed": {"read_db": True}},
    {"id": "agent_12_fb", "code": "AGENT_12", "name": "Facebook Specialist", "title_vi": "Chuyên viên Facebook", "department": "Social & Video SEO", "room_id": "social_media", "is_mvp_active": False, "model_name": settings.OLLAMA_PRIMARY_MODEL, "system_prompt": "Chuyên viên Facebook (Standby).", "tools_allowed": {"read_db": True}},
    {"id": "agent_13_yt_tt", "code": "AGENT_13", "name": "YouTube & TikTok Specialist", "title_vi": "Chuyên viên YouTube & TikTok", "department": "Social & Video SEO", "room_id": "social_media", "is_mvp_active": False, "model_name": settings.OLLAMA_PRIMARY_MODEL, "system_prompt": "Chuyên viên YouTube & TikTok (Standby).", "tools_allowed": {"read_db": True}},
]

SEED_CONNECTORS = [
    {"id": "ollama", "name": "Ollama Local AI", "category": "AI Engine", "status": ConnectorStatus.NOT_CONNECTED, "mode": "LOCAL_AUTO", "endpoint_or_path": settings.OLLAMA_BASE_URL, "config_notes": "Model mặc định: qwen3:4b (FREE_ONLY)"},
    {"id": "htd_master_data", "name": "HTD Master Data (Local)", "category": "Data Source", "status": ConnectorStatus.READ_ONLY, "mode": "READ_ONLY", "endpoint_or_path": settings.HTD_DATA_ROOTS, "config_notes": "Đọc XLSX/CSV/MD ở chế độ READ_ONLY"},
    {"id": "google_sheets", "name": "Google Sheets", "category": "Sync & Collaboration", "status": ConnectorStatus.NOT_CONNECTED, "mode": "SNAPSHOT_MODE", "config_notes": "Chế độ SNAPSHOT_MODE khi chưa cấp Service Account / OAuth"},
    {"id": "google_drive", "name": "Google Drive", "category": "Storage", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "config_notes": "Cần cấp quyền Google Drive API"},
    {"id": "gsc", "name": "Google Search Console", "category": "SEO Analytics", "status": ConnectorStatus.AUTH_REQUIRED, "mode": "READ_ONLY", "config_notes": "Cần OAuth/Service Account cho htd.net.vn"},
    {"id": "ga4", "name": "Google Analytics 4", "category": "Web Analytics", "status": ConnectorStatus.AUTH_REQUIRED, "mode": "READ_ONLY", "config_notes": "Cần Property ID & quyền đọc GA4"},
    {"id": "wordpress", "name": "WordPress REST API", "category": "CMS", "status": ConnectorStatus.AUTH_REQUIRED, "mode": "READ_ONLY", "endpoint_or_path": "https://htd.net.vn/wp-json", "config_notes": "Cần Application Password, ghi bài qua Approval"},
    {"id": "woocommerce", "name": "WooCommerce REST API", "category": "E-commerce", "status": ConnectorStatus.AUTH_REQUIRED, "mode": "READ_ONLY", "endpoint_or_path": "https://htd.net.vn/wp-json/wc/v3", "config_notes": "Cần Consumer Key/Secret lưu trong Credential Manager"},
    {"id": "youtube_data", "name": "YouTube Data API", "category": "Social", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "config_notes": "Dùng CSV Snapshot hoặc API Key miễn phí"},
    {"id": "youtube_analytics", "name": "YouTube Analytics API", "category": "Social", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "config_notes": "Cần OAuth kênh HTD"},
    {"id": "facebook_graph", "name": "Facebook Graph API", "category": "Social", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "config_notes": "Cần Page Access Token"},
    {"id": "tiktok", "name": "TikTok Official API", "category": "Social", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "config_notes": "Cần TikTok Developer App"},
    {"id": "shopee", "name": "Shopee Official API", "category": "E-commerce", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "config_notes": "Cần Shopee Open Platform"},
    {"id": "openseo", "name": "OpenSEO", "category": "SEO Tools", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "config_notes": "Tích hợp khi cấu hình endpoint"},
    {"id": "windsor", "name": "Windsor.ai", "category": "Attribution", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "config_notes": "Tích hợp theo gói hiện có nếu được cấp API key"},
    {"id": "htd_command_center", "name": "HTD SEO AI Command Center", "category": "Internal", "status": ConnectorStatus.NOT_CONNECTED, "mode": "READ_ONLY", "endpoint_or_path": r"D:\htd-seo-ai-command-center", "config_notes": "Đồng bộ nội bộ READ_ONLY"},
    {"id": "gemini", "name": "Google Gemini (Free Tier)", "category": "AI Engine", "status": ConnectorStatus.NOT_CONNECTED, "mode": "FREE_ONLY", "config_notes": "Chỉ dùng Official API nếu có GEMINI_API_KEY miễn phí"},
    {"id": "chatgpt", "name": "ChatGPT Business (Manual Handoff)", "category": "AI Engine", "status": ConnectorStatus.READ_ONLY, "mode": "MANUAL_HANDOFF", "config_notes": "Bàn giao task packet qua giao diện ChatGPT chính thức"},
]


async def init_db() -> None:
    backup_database_if_exists()
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
        # Safe lightweight migrations for existing V1.0/V1.1/V1.2 SQLite DB
        for tbl in ("tasks", "approvals"):
            cols_res = await conn.execute(text(f"PRAGMA table_info({tbl});"))
            col_names = {r[1] for r in cols_res.fetchall()}
            if "is_qa_test" not in col_names:
                await conn.execute(text(f"ALTER TABLE {tbl} ADD COLUMN is_qa_test INTEGER DEFAULT 0;"))
        # V2.0 Task columns for Universal Shared Workspace
        t_cols_res = await conn.execute(text("PRAGMA table_info(tasks);"))
        t_cols = {r[1] for r in t_cols_res.fetchall()}
        v2_task_cols = {
            "account_id": "TEXT DEFAULT 'local_agent'",
            "request_source": "TEXT DEFAULT 'UI'",
            "idempotency_key": "TEXT",
            "locked_by": "TEXT",
            "lock_expires_at": "DATETIME",
            "remaining_work": "TEXT",
            "changes_made": "TEXT DEFAULT '{}'",
            "rollback_ref": "TEXT",
            "approval_id": "TEXT",
        }
        for col_name, col_def in v2_task_cols.items():
            if col_name not in t_cols:
                await conn.execute(text(f"ALTER TABLE tasks ADD COLUMN {col_name} {col_def};"))
        await conn.execute(
            text("UPDATE tasks SET is_qa_test = 1 WHERE id LIKE 'task_test_%' OR workflow_code = 'HTD_BUSINESS_SCENARIO';")
        )
        await conn.execute(
            text("UPDATE approvals SET is_qa_test = 1 WHERE id LIKE 'apr_test_%' OR task_id IN (SELECT id FROM tasks WHERE is_qa_test = 1);")
        )
        await conn.exec_driver_sql(
            "CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(id UNINDEXED, topic, category, content, source_name UNINDEXED);"
        )

    async with async_session_factory() as session:
        # Project
        proj = await session.get(Project, "htd_vn")
        if not proj:
            session.add(
                Project(
                    id="htd_vn",
                    name="HTD Việt Nam Marketing",
                    website="https://htd.net.vn/",
                    platform="WordPress + WooCommerce + Rank Math",
                    market="VN",
                    language="vi",
                    timezone="Asia/Ho_Chi_Minh",
                    currency="VND",
                )
            )

        # Agents & initial statuses
        for item in SEED_AGENTS:
            existing = await session.get(Agent, item["id"])
            if not existing:
                session.add(Agent(**item))
            st = await session.get(AgentStatus, item["id"])
            if not st:
                session.add(
                    AgentStatus(
                        agent_id=item["id"],
                        status=AgentRuntimeStatus.IDLE
                        if item["is_mvp_active"]
                        else AgentRuntimeStatus.OFFLINE,
                        progress_pct=0,
                    )
                )

        # Connectors
        for c in SEED_CONNECTORS:
            existing_c = await session.get(Connector, c["id"])
            if not existing_c:
                session.add(Connector(**c))

        # Initial Knowledge Base (verified company info only)
        kb_items = [
            {
                "id": "kb_htd_company",
                "topic": "Thông tin doanh nghiệp HTD Việt Nam",
                "category": "company",
                "content": (
                    "Doanh nghiệp: HTD Việt Nam. Website: https://htd.net.vn/. "
                    "Nền tảng: WordPress + WooCommerce + Rank Math. Thị trường: Việt Nam (VND, Asia/Ho_Chi_Minh). "
                    "5 danh mục sản phẩm chính: 1. Android Box ô tô (ưu tiên cao nhất), 2. Camera hành trình ô tô (ưu tiên cao nhất), "
                    "3. Bơm lốp và kích bình, 4. Phụ kiện VinFast, 5. Cảm biến áp suất lốp."
                ),
                "source_name": "HTD_MASTER_BRIEF",
                "source_updated_at": "2026-12-19",
            },
            {
                "id": "kb_htd_rules",
                "topic": "Quy tắc dữ liệu và phê duyệt HTD",
                "category": "governance",
                "content": (
                    "Không tự tạo giá bán, thông số kỹ thuật, keyword volume, KD hoặc thứ hạng giả. "
                    "Mọi tác vụ ghi lên website production, Google Sheets sản xuất hoặc đăng bài Social phải qua bước Human Approval (FAIL_CLOSED)."
                ),
                "source_name": "HTD_MASTER_BRIEF",
                "source_updated_at": "2026-12-19",
            },
        ]
        for kb in kb_items:
            if not await session.get(KnowledgeBase, kb["id"]):
                session.add(KnowledgeBase(**kb))

        await session.commit()
    await sync_kb_fts()


async def sync_kb_fts() -> int:
    """Rebuilds SQLite FTS5 index from knowledge_base table."""
    async with async_session_factory() as session:
        rows = (await session.execute(select(KnowledgeBase))).scalars().all()
        await session.execute(text("DELETE FROM kb_fts;"))
        for r in rows:
            await session.execute(
                text("INSERT INTO kb_fts (id, topic, category, content, source_name) VALUES (:id, :topic, :cat, :content, :src);"),
                {"id": r.id, "topic": r.topic, "cat": r.category, "content": r.content, "src": r.source_name},
            )
        await session.commit()
        return len(rows)


async def search_kb_fts(query_text: str, limit: int = 5) -> list[dict]:
    """Retrieves top-K relevant Knowledge Base entries via SQLite FTS5."""
    import re
    tokens = [t for t in re.findall(r"[A-Za-z0-9À-ỹ]+", query_text) if len(t) >= 2][:8]
    if not tokens:
        async with async_session_factory() as session:
            rows = (await session.execute(select(KnowledgeBase).limit(limit))).scalars().all()
            return [r.model_dump() for r in rows]

    fts_query = " OR ".join(tokens)
    async with async_session_factory() as session:
        try:
            res = await session.execute(
                text("SELECT id, topic, category, content, source_name FROM kb_fts WHERE kb_fts MATCH :q ORDER BY rank LIMIT :lim;"),
                {"q": fts_query, "lim": limit},
            )
            hits = [
                {"id": r[0], "topic": r[1], "category": r[2], "content": r[3], "source_name": r[4]}
                for r in res.fetchall()
            ]
            if hits:
                return hits
        except Exception:
            pass
        rows = (await session.execute(select(KnowledgeBase).limit(limit))).scalars().all()
        return [r.model_dump() for r in rows]
