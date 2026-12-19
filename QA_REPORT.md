# FINAL INDEPENDENT QA REPORT — HTD AI MARKETING OFFICE V1.0

Ngày kiểm thử độc lập: 2026-12-19  
Kết luận: **`GO_LOCAL`** (Không cấp `GO_LIVE_SYNC` và `GO_PRODUCTION_WRITE` do Google Sheets API / WordPress / HTD Master Data ngoài workspace chưa cấp quyền kết nối trực tiếp).

## 1. Phân loại trạng thái chức năng theo bằng chứng thực tế

### A. Chức năng hoạt động thật (PASS — có bằng chứng chạy trực tiếp)
- **Backend FastAPI (`127.0.0.1:8000`) & Frontend Vite (`127.0.0.1:5173`)**: Khởi chạy thật, proxy `/api/health` trả HTTP 200 với `free_only: true`.
- **Ollama Local AI (`qwen3:4b`)**: Kết nối thật tại `127.0.0.1:11434`, `api_cost_vnd = 0.0`, VRAM sử dụng 2367–3797 MB / 4096 MB.
- **WebSocket Real-time (`/ws`)**: Nhận thực tế 10 sự kiện `agent_status` đẩy từ backend khi 5 Agent chuyển trạng thái.
- **5 AI Agent & Workflow Engine**: `agent_01_director` phân rã mục tiêu `DAILY_SEO_AUDIT` cho 4 Trưởng bộ phận (`agent_02..05`), hoàn thành luồng và tạo bản ghi `WAITING_APPROVAL`.
- **Human Approval (`FAIL_CLOSED`)**: Kiểm chứng cả duyệt trực tiếp (`APPROVED`) và từ chối quá hạn (`FAIL_CLOSED` trong `pytest`).
- **SQLite Persistence (19 bảng WAL + `busy_timeout=10000`)**: Tắt hoàn toàn Backend và khởi động lại, xác nhận còn nguyên 22 tasks trong SQLite.
- **Workflow 05 (`DAILY_MANAGEMENT_REPORT`) & ChatGPT `MANUAL_HANDOFF`**: Trả về báo cáo tiếng Việt và gói prompt `MANUAL_HANDOFF` với `cost_vnd = 0.0`.
- **Error Recovery & Snapshot CSV Deduplication**: `pytest tests/test_acceptance.py` **5/5 PASS** sau lần sửa cuối.

### B. Chức năng mô phỏng / Chế độ dự phòng
- **Google Sheets Connector**: Đang ở chế độ `SNAPSHOT_MODE` (đọc/import file CSV/XLSX cục bộ, không ghi giả `LIVE_SYNC`).
- **ChatGPT Business**: Chế độ `MANUAL_HANDOFF` (xuất prompt thủ công, không dùng cookie/session).

### C. Chức năng chưa kết nối (`NOT_CONNECTED` / `AUTH_REQUIRED`)
- Google Sheets API (Live), Google Drive, Google Search Console, GA4, WordPress REST API, WooCommerce REST API, YouTube Data/Analytics, Facebook Graph, TikTok, Shopee, OpenSEO, Windsor.ai, Gemini Free Tier.

### D. Chức năng chưa kiểm tra trên dữ liệu sản xuất (`NOT_TESTED` / `BLOCKED`)
- **TEST 11 (Data Accuracy trên `MASTER PRODUCT.xlsx`)**: Chưa kiểm tra được do file `MASTER PRODUCT.xlsx` chưa được copy vào `data/snapshots/` và sandbox không có quyền đọc trực tiếp `D:\HTD*`.
- **Workflow 02, 03, 04**: Đã cài đặt đầy đủ định nghĩa và endpoint (`/api/workflows/{code}/run`) dùng chung `WorkflowEngine` đã kiểm chứng, nhưng chỉ chạy thực tế end-to-end Workflow 01 và Workflow 05 trong phiên QA này.

## 2. Sửa lỗi phát hiện trong quá trình Independent QA
- Phát hiện lỗi `httpx.ReadTimeout` khi truy vấn `/api/tasks` trong lúc `WorkflowEngine` đang chạy và pipe log của `uvicorn` bị đầy: Đã bổ sung `PRAGMA busy_timeout=10000;` trong `backend/database.py` và xử lý `DEVNULL` trong `scripts/independent_qa.py`, sau đó chạy lại toàn bộ đạt **0 errors**.
