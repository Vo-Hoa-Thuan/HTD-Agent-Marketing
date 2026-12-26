# V2.0 ARCHITECTURE — HTD AI MARKETING OFFICE

**Mục tiêu:** ONE SYSTEM – ONE DATA SOURCE – ONE SHARED MEMORY – ONE MCP – FIVE CHATGPT ACCOUNTS – ZERO ADDITIONAL COST – LOW TOKEN – SAFE PRODUCTION.

## 1. Kiến trúc tổng thể
- **Backend (`backend/main.py`, FastAPI `127.0.0.1:8000`)**:
  - `backend/workspace/shared_workspace.py`: Universal Shared Workspace (Task Lock, Idempotency Key, Optimistic Concurrency Control `version`, Auto Resume, `SharedMemory` + FTS5).
  - `backend/mcp/htd_mcp_server.py`: **HTD Master MCP Server** (`POST /mcp` JSON-RPC 2.0 Streamable HTTP, `GET /mcp/info`, 28 tools, Bearer auth, Low-Token TTL Cache & `TokenMetric`).
  - `backend/engine/wp_action_engine.py`: **WordPress Action Engine** (`AUDIT -> PROPOSAL -> PREVIEW -> APPROVAL FAIL_CLOSED -> BACKUP -> APPLY -> VERIFY -> LOG` + Rollback).
  - `backend/connectors/google_oauth.py`: Google OAuth 2.0 (`refresh_token`, Sheets `1hpZYRV0DVa2WAvBgxosXVdsXKzOmgwK3HPhvfZOUxls` `FORMATTED_VALUE`, Drive, GSC, GA4).
  - `backend/database.py` & `models.py`: 22 bảng SQLite WAL + `kb_fts` FTS5.
- **Frontend (`frontend/`, Vite React `127.0.0.1:5173`)**:
  - Giữ nguyên 14 module + Agent Hive 3D / 2D / Eco 15 FPS, bổ sung KPI **MCP V2.0 (28 tools, Accounts, Cache Hits)**, bộ lọc QA/Sản xuất và Trung tâm Kết nối.
