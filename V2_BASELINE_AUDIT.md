# V2.0 BASELINE AUDIT — HTD AI MARKETING OFFICE

**Ngày kiểm toán:** 2026-12-23 (Asia/Ho_Chi_Minh)  
**SQLite Backup trước migration:** `backups/htd_office_20261223_162105.db`

## 1. Đối chiếu Baseline Dữ liệu Thực tế (`data/htd_office.db`)
| Bảng | Baseline kỳ vọng | Số lượng thực tế | Trạng thái |
|---|---:|---:|---|
| `products` | 31 | **31** | MATCH |
| `keywords` | 169 | **169** | MATCH |
| `content` | 474 (gồm 305 WP live) | **474** | MATCH |
| `social_posts` | 755 | **755** | MATCH |
| `knowledge_base` (`kb_fts`) | 44 | **44** | MATCH |
| `tasks` | 57 | **57** | MATCH |
| `approvals` | 44 | **44** | MATCH |
| `daily_reports` | 5 | **5** | MATCH |
| `connectors` | 18 | **18** | MATCH |

## 2. Phân loại Module từ V1.2 sang V2.0
| Module | Phân loại | Ghi chú nâng cấp |
|---|---|---|
| FastAPI Backend (`backend/main.py`) | **UPGRADE** | Gắn thêm Universal Shared Workspace API, MCP Endpoint (`/mcp`), WordPress Action Engine |
| SQLite + FTS5 (`backend/database.py`, `models.py`) | **UPGRADE** | Mở rộng `SharedMemory`, `TaskLock`, `IdempotencyKey`, `Optimistic Concurrency (version)`, `SyncCheckpoint`, `TokenMetrics` |
| Shared Agent Memory (`workflow_engine.py`) | **UPGRADE** | Nâng cấp thành **Universal Shared Workspace** dùng chung cho Local Agent + 5 tài khoản ChatGPT |
| Approval Engine (`FAIL_CLOSED`) | **REUSE + UPGRADE** | Giữ nguyên `FAIL_CLOSED`, bổ sung `content_hash` / `version` kiểm tra thay đổi sau duyệt |
| Model Router (`model_router.py`) | **REUSE** | Giữ nguyên Ollama `qwen3:4b`, `Semaphore(1)`, `FREE_ONLY=true` |
| Importer XLSX/CSV/TXT/MD (`htd_importer.py`) | **REUSE + UPGRADE** | Bổ sung `content_hash` & `Incremental Sync` cho Google Drive/Sheets |
| Google OAuth (`google_oauth.py`) | **UPGRADE** | Bổ sung Docs API, Refresh Token tự động, Sync 19 nguồn Drive + Sheet `1hpZYRV0DVa2WAvBgxosXVdsXKzOmgwK3HPhvfZOUxls` |
| WordPress Client (`wordpress_client.py`) | **UPGRADE** | Mở rộng sang **Phase 06 WordPress Action Engine** (`AUDIT -> PROPOSAL -> PREVIEW -> APPROVAL -> BACKUP -> APPLY -> VERIFY -> LOG`) |
| Frontend React + Agent Hive 3D (`frontend/`) | **UPGRADE** | Giữ nguyên 14 module + 3D/2D/Eco; bổ sung panel V2.0 (Shared Workspace, MCP, 5 Accounts, Token Optimization) |
| `.env.example` | **FIXED (Security)** | Đã loại bỏ secret values khỏi `.env.example` (chỉ giữ trong `.env` gitignored; kiểm tra Git log `c28b4de` sạch, không lộ key) |
