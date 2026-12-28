# HTD AI Marketing Office V2.5 — Acceptance Report

**Ngày nghiệm thu**: 2026-12-27 (Asia/Ho_Chi_Minh)  
**Phiên bản**: `2.5.0` (`APP_BUILD_TIME: 2026-12-27T20:50:00+07:00`)  
**Chế độ chi phí**: `FREE_ONLY=true`, `PAID_API_ENABLED=false`, `AUTO_BILLING_ENABLED=false`, `LIVE_WRITE=NO_GO`  
**Backup SQLite trước nâng cấp**: `backups/htd_office_v25_pre_20261227_204736.db` (`integrity: ok`)

---

## 1. Các Module V2.5 Đã Triển Khai

1. **Phase 1 — Live Connector Sync (`backend/connectors/live_sync.py`, Tab 11)**:
   - Bổ sung `POST /api/connectors/{connector_id}/sync` và nút **Đồng bộ** riêng cho từng connector.
   - Hiển thị đủ `auth_status`, `permission_mode`, `last_check_result`, `last_success_at`, `latest_data_date`, `records_count`, `fix_hint` — không báo `CONNECTED` khi mới chỉ có cấu hình.
2. **Phase 2 & 3 — AI Resource Center & Marketing Command Center (`backend/engine/v25_command_center.py`)**:
   - `GET /api/ai/resource-center`: thống kê tập trung 10 A6API, 5 Gemini, 5 ChatGPT Business, Groq, OpenRouter, OpenAI Grant (loại khỏi AUTO), Ollama Local và CPU/RAM — phân biệt `REAL`, `ESTIMATED`, `UNKNOWN`.
   - `GET /api/command-center`: tổng hợp Traffic/GSC/Social/Top sản phẩm (`Android Box`, `Camera`)/Ưu tiên hôm nay/Chờ duyệt, mọi chỉ số kèm nguồn & thời điểm, báo `"Chưa đo được"` khi chưa có dữ liệu sống.
3. **Phase 4, 5, 6 — SEO, Content Factory & Social Intelligence (`backend/engine/v25_intelligence.py`)**:
   - **SEO Intelligence (`GET /api/intelligence/seo`)**: phát hiện cannibalization, bài năm cũ, từ khóa vị trí 4–20, sản phẩm thiếu bài hỗ trợ, topic cluster (`Android Box ô tô`, `Camera hành trình ô tô`).
   - **Content Factory (`POST /api/content-factory/create`)**: quy trình 7 bước cho 10 định dạng (`SEO_ARTICLE`, `PRODUCT_COPY`, `INSTALL_LOG`, `COMPARISON`, `FACEBOOK`, `TIKTOK_30_60S`, `YOUTUBE`, `TIKTOK_SHOP`, `SHOPEE`, `ZALO_OA`), dùng Master Product, đưa vào Kanban chờ duyệt.
   - **Social Intelligence (`GET /api/intelligence/social`)**: phân tích 755 video YouTube (tách `SNAPSHOT_ONLY` vs `LIVE`), đề xuất tối ưu/tái sử dụng và lịch 7 ngày / 30 ngày.
4. **Phase 7 & 8 — Automation Center & Business Performance (`backend/engine/v25_automation.py`)**:
   - **Automation Center (`GET/POST /api/automation/schedules`)**: 8 khung giờ (`07:30`–`17:15`), **mặc định TẮT** đến khi quản trị viên bật, chống chạy trùng khi restart (`last_run_date`).
   - **Business Performance (`GET /api/performance/business`)**: theo dõi các mục đã áp dụng ở mốc 7, 14, 28 ngày (`"Chưa đo được"` nếu chưa áp dụng hoặc chưa nối GA4/GSC, không suy diễn doanh thu).

---

## 2. Phân Loại Trạng Thái Nghiệm Thu

- **LOCAL_PASS**:
  - Backend FastAPI `2.5.0` (`http://127.0.0.1:8000`) & Frontend Vite (`http://127.0.0.1:5173`).
  - `npm run build` (`vite v5.4.21`, `6.89s`).
  - `10/10` pytest (`tests/test_v25_operations.py`, `tests/test_v24_approval_audit.py`, `tests/test_v24_workflows_and_truth.py`, `tests/test_v23_acceptance.py`).
- **MOCK_PASS**:
  - Chiến dịch D10 Pro (SEO, Facebook, TikTok 30–60s, YouTube -> Kanban `WAITING_APPROVAL`), Automation Center mặc định tắt & chống chạy trùng, kiểm tra `approval_audit` trên DB cô lập `tmp_path`.
- **LIVE_READ_PASS**:
  - `ollama` (`qwen3:4b`), `wordpress` (`htd.net.vn`), `htd_master_data` (`SNAPSHOT_ONLY`).
- **BLOCKED / NOT_RUN (Chờ xác thực hoặc chạy đồng bộ sống)**:
  - `google_sheets`, `google_drive`, `gsc`, `ga4`, `youtube_data`, `youtube_analytics`, `facebook_graph`, `windsor`, `gemini`: cần bấm **Đồng bộ** ở Tab 11 (hoặc nhập GA4 Property ID) để xác nhận `LIVE_READ_PASS`.
  - `tiktok`, `shopee`, `openseo`: `NOT_CONNECTED`.
  - `woocommerce`: `DISABLED` (không sử dụng).
  - Orphan task V2.4 (`task_test_apr`, `is_qa_test=1`): giữ nguyên, không xóa hay sửa lịch sử.

