# V2.0 SHARED MEMORY REPORT

- **Module:** `backend/workspace/shared_workspace.py`
- **Các bảng SQLite:** `tasks` (mở rộng), `task_results`, `shared_memory`, `workspace_accounts`, `approvals`, `audit_logs`, `kb_fts` (FTS5).
- **Cơ chế bảo vệ đồng thời:**
  - `claim_task_lock`: Khóa tác vụ theo `account_id` + `lock_expires_at` + **Optimistic Concurrency Control (`version`)**.
  - `idempotency_key` & `dedup_hash`: Chống tạo trùng nhiệm vụ giữa các tài khoản.
  - `checkpoint_shared_task` & `resume_shared_task`: Lưu `checkpoint_data` và `remaining_work` để tài khoản B/C/D/E tiếp tục ngay không cần đọc lại toàn bộ kho.
- **Kiểm thử liên tài khoản (`test_v2_01_shared_workspace_5_accounts_interop`):** **PASS** (A tạo -> B idempotency chặn trùng & lock -> C bị chặn lock khi đang chạy -> B checkpoint & hoàn thành -> D lưu & tìm kiếm Shared Memory).
