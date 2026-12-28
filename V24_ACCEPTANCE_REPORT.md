# HTD AI Marketing Office V2.4 — Acceptance Report

**Ngày nghiệm thu**: 2026-12-27 (Asia/Ho_Chi_Minh)  
**Phiên bản**: `2.4.0` (`APP_BUILD_TIME: 2026-12-27T20:35:00+07:00`)  
**Chế độ chi phí**: `FREE_ONLY=true`, `PAID_API_ENABLED=false`, `AUTO_BILLING_ENABLED=false`, `LIVE_WRITE=NO_GO`  
**Backup SQLite trước nâng cấp**: `backups/htd_office_v24_pre_20261227_203535.db` (`PRAGMA integrity_check: ok`)

---

## 1. Bảng Đối Soát Số Liệu (Trước / Sau V2.4)

| Chỉ số | Trước (V2.3 thô) | Sau V2.4 (Đã đối soát) | Giải thích |
|---|---:|---:|---|
| Nhân sự AI bật | 5 / 13 | 5 / 13 | Giữ 5 Agent MVP, 8 Agent còn lại Standby |
| Phiếu chờ duyệt (Pending thô) | 41 | 41 | Không xóa/sửa phiếu thật trong DB |
| Phiếu cần duyệt hợp lệ (`REVIEW_CANDIDATE`) | Không tách | **0** (0 việc) | Loại trừ **33 QA** + **8 EXPIRED** (`149.7h`) |
| Task `WAITING_APPROVAL` thiếu phiếu | Không kiểm tra | 0 thật (1 QA) | `task_test_apr` (`is_qa_test=1`) |
| Task hoàn thành (loại QA) | 20 (gồm QA) | **2** | Chỉ đếm việc thật (`is_qa_test=0`) |
| Task lỗi | 0 | **0** | Không phát sinh lỗi mới |
| Connector | 18 | 18 | Tách 3 thuộc tính (`permission_mode`, `last_check_result`, `freshness`); `woocommerce` = `DISABLED` |
| Công cụ MCP | 28 | 28 | `htd_wp_verify` kiểm chứng live thay vì `VERIFIED` cứng |
| A6API / Extra AI Keys | 0 / 0 | 0 / 0 | `.env GEMINI_API_KEY` tách riêng với `PublicPool` (`GM-01..05`: `0/5`) |

---

## 2. Phân Loại Trạng Thái Nghiệm Thu

- **LOCAL_PASS**:
  - `approval_audit.py`: Đối soát 41 phiếu chờ duyệt, tách QA/EXPIRED/MISSING_TASK/STATUS_MISMATCH/REVIEW_CANDIDATE + đối soát ngược `orphan_waiting_tasks`.
  - `wp_action_engine.py` & `htd_mcp_server.py`: Giữ `LIVE_WRITE=NO_GO` tại apply & rollback; `wp_verify_post` trả `NOT_VERIFIED` nếu chưa đọc lại & khớp trường thay đổi; rollback chặn nếu thiếu snapshot đầy đủ.
  - `registry.py` & Tab 11: Tách `permission_mode`, `last_check_result`, `freshness`; `woocommerce` là `DISABLED`; lỗi 1 connector không làm hỏng Tab 13.
  - `marketing_workflows.py`: 5 Workflow nối dữ liệu thật (`D10 Pro` / Android Box / Camera hành trình), không bịa giá/thông số; Báo cáo ngày `Asia/Ho_Chi_Minh` loại QA và chống trùng theo ngày.
  - Frontend `npm run build` (`vite v5.4.21`, `3.69s`) & Playwright UI (Tabs `1, 4, 5, 11, 12, 13`: `0` page errors).
- **MOCK_PASS**:
  - Bộ test `tests/test_v24_approval_audit.py`, `tests/test_v24_workflows_and_truth.py`, `tests/test_v23_acceptance.py` (DB cô lập `tmp_path`, HTTP mock, 0 cuộc gọi ngoài khi chưa duyệt public).
- **LIVE_READ_PASS**:
  - `ollama` (`qwen3:4b-instruct`, `qwen3:4b`), `wordpress` (`305` bài viết, `29` URL từ sitemap), `htd_master_data` (`SNAPSHOT_ONLY` — 755 video YouTube, sản phẩm/từ khóa).
- **CONFIGURED / Chờ xác thực hoặc đọc thử (`AUTH_REQUIRED` / `NOT_TESTED`)**:
  - `google_sheets`, `google_drive`, `gsc`, `ga4`, `youtube_data`, `youtube_analytics`, `facebook_graph`, `windsor`, `gemini` (đã có OAuth/khóa nhưng cần bấm Test Sync / đọc sống để lên `LIVE_READ_PASS`).
  - `tiktok`, `shopee`, `openseo`: `NOT_CONNECTED`.

---

## 3. Danh Sách Tệp Sửa / Tạo Mới

- Tạo mới: `backend/engine/approval_audit.py`, `backend/engine/marketing_workflows.py`, `tests/test_v24_approval_audit.py`, `tests/test_v24_workflows_and_truth.py`, `V24_ACCEPTANCE_REPORT.md`
- Cập nhật: `backend/main.py`, `backend/engine/wp_action_engine.py`, `backend/mcp/htd_mcp_server.py`, `backend/connectors/registry.py`, `backend/engine/workflow_engine.py`, `frontend/src/App.jsx`

## 4. Cách Hoàn Tác (Rollback)

1. Dừng Backend/Frontend (`STOP_HTD_OFFICE.bat`).
2. Khôi phục DB từ `backups/htd_office_v24_pre_20261227_203535.db` về `data/htd_office.db`.
3. Khôi phục mã nguồn các tệp đã sửa bằng `git checkout -- <file>` nếu cần quay về trạng thái trước V2.4.
