# V2.0 IMPLEMENTATION REPORT — HTD AI MARKETING OFFICE

- **Phase 00 (Full Audit V1.2)**: Kiểm toán toàn bộ baseline SQLite, backup `backups/htd_office_20261223_162105.db`, loại bỏ secret khỏi `.env.example` (giữ an toàn trong `.env`).
- **Phase 01 (Universal Shared Workspace)**: Mở rộng bảng `tasks` (thêm `account_id`, `request_source`, `idempotency_key`, `locked_by`, `lock_expires_at`, `remaining_work`, `changes_made`, `rollback_ref`, `approval_id`) và thêm `shared_memory`, `workspace_accounts`, `token_metrics`.
- **Phase 02–03 (Central Data & Connectors)**: Hỗ trợ refresh Google OAuth token, đồng bộ `1hpZYRV0DVa2WAvBgxosXVdsXKzOmgwK3HPhvfZOUxls` (`FORMATTED_VALUE`), WordPress 305 bài & 29 URL sản phẩm sitemap.
- **Phase 04–05 (HTD Master MCP & Low-Token Engine)**: Triển khai **28 MCP tools** qua `POST /mcp` (JSON-RPC 2.0), TTL cache 60s, ngân sách output `12,000` chars (~3,000–4,000 tokens), batch Python audit `htd_wp_audit`.
- **Phase 06 (WordPress Action Engine)**: Triển khai quy trình `AUDIT -> PROPOSAL -> PREVIEW -> APPROVAL -> BACKUP -> APPLY -> VERIFY -> LOG` gắn `content_hash` chống sửa sau duyệt + `wp_rollback`.
- **Phase 07–10 (Remote Access, Dashboard V2, Master Instructions)**: Hoàn thiện `HTD_CHATGPT_MASTER_INSTRUCTIONS.txt` (dùng chung 5 tài khoản, không phân vai trò HTD01–HTD05) và cập nhật Dashboard V2.0.
