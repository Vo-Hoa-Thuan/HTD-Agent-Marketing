# HTD AI Marketing Office · Nghiệm Thu V2.5 & Sửa Lỗi V2.5.1

**Ngày nghiệm thu**: 2026-12-28 (Asia/Ho_Chi_Minh)  
**Chế độ an toàn**: `FREE_ONLY=true`, `LIVE_WRITE=NO_GO`, `PAID_API_ENABLED=false`, `AUTO_BILLING_ENABLED=false`  
**DB thử nghiệm (WAL-safe backup)**: `backups/htd_office_v251_test_20261228_091127.db` (`PRAGMA integrity_check: ok`)

---

## 1. Chất lượng nội dung D10 Pro & Chống trùng / Chống sửa sau hash (`LOCAL_PASS` / `LIVE_READ_PASS`)

- **Đối chiếu thật**:
  - `MASTER_PRODUCT.xlsx` (`HTD-D10 PRO`): Snapdragon 665, RAM 8GB | ROM 128GB, TF 512Gb, Apple CarPlay không dây cho BMW/Mini Cooper/Rolls-Royce/Porsche. Lưu ý: `HTD-D10 PLUS` (RAM 4GB | ROM 64GB) dùng chung URL `https://htd.net.vn/san-pham/htd-d10-pro/` trong DB, đã sửa logic match ưu tiên **khớp chính xác SKU** trước để không lẫn thông số D10 Plus vào D10 Pro.
  - Trang live `https://htd.net.vn/san-pham/htd-d10-pro/` (`HTTP 200`): `10.500.000₫`, RAM 8GB | ROM 128GB, TF 512GB.
  - Trang live `https://htd.net.vn/lap-android-box-d10-pro-cho-bmw-x3-2026/` (`HTTP 200`): RAM 8GB, ROM 128GB, Snapdragon 665, lắp cho BMW X3 2026 qua Apple CarPlay không dây.
- **Bộ lọc xung đột thông số dùng chung (`detect_spec_conflicts_and_validate` trong `backend/engine/v25_intelligence.py`)**:
  - Tách riêng `ROM` (bộ nhớ trong) khỏi `expansion_card` (`TF` / `MicroSD`).
  - Ca thử cố định `TF 512GB` vs `MicroSD lên tới 128GB`: tự động gạt giá trị tranh chấp khỏi bản nháp, gắn `NEEDS_CONFLICT_REVIEW` và chặn (`BLOCKED_SPEC_CONFLICT`) nếu bản nháp vẫn khẳng định giá trị tranh chấp.
- **Idempotency & Content Hash (`decide_approval` trong `backend/engine/workflow_engine.py`)**:
  - Gửi lặp cùng `idempotency_key` chỉ tạo đúng **1 bản nháp + 1 phiếu `WAITING_APPROVAL`**.
  - Sửa nội dung `draft` sau khi băm (`content_hash`) bị từ chối với lỗi `CONTENT_HASH_MISMATCH`.
- **Kịch bản TikTok 30–60 giây sinh bởi Ollama thật (`qwen3:4b`) trên DB thử (`v251_real_bmw_x3`)**:
  - **Mở đầu (Hook 5s)**: BMW X3 2026 đang di chuyển trên đường phố, người dùng cầm điện thoại, nỗ lực kết nối nhưng không thành công.
  - **Lời thoại đọc (5s)**: *"Điều khiển BMW X3 2026 từ điện thoại? Không cần dây cáp!"*
  - **Gợi ý cảnh quay (20s)**: Cảnh 1 (5s) BMW X3 2026 + cầm điện thoại; Cảnh 2 (7s) lắp HTD-D10 PRO vào hệ thống xe; Cảnh 3 (8s) màn hình CarPlay hiển thị điều khiển nhạc và dẫn đường.
  - **Lời mời (5s)**: *"Để kiểm tra kết nối của bạn, truy cập: https://htd.net.vn/san-pham/htd-d10-pro/"*
  - **Cảnh báo kiểm chứng**: Bản nháp là kịch bản text (`DRAFT_SCRIPT_NOT_RENDERED`), không tính là video MP4 và không tự đăng.

---

## 2. Đối soát lại dữ liệu `content` trước khi đồng bộ (`LIVE_READ_PASS`)

| Nguồn (`source_name`) | Trạng thái (`status`) | Số bản ghi | URL duy nhất |
|---|---|---:|---:|
| `htd.net.vn/wp-json` | `PUBLISHED_LIVE` | 308 | 308 |
| `03-HTD_SEO_AI_CONTENT_MASTER_2026.txt` | `Chưa viết` | 117 | 0 |
| `02-HTD-SEO-AI-Content-Master-V2-2026.txt` | `Chưa viết` | 50 | 0 |
| `02-HTD-SEO-AI-Content-Master-V2-2026.txt` | `HOLD - Cần ảnh/video thật` | 2 | 0 |
| **Tổng cộng** | | **477** | **308** |

- Đối chiếu WP REST API đủ 4 trang (`X-WP-Total: 308`, `unique_ids: 308`) khớp **308** bài WP đã lưu.
- So với backup trước V2.5 (`backups/htd_office_v25_pre_20261227_204736.db`): `total_pre=477`, `added=0`, `removed=0`.
- Đã sửa nhãn Tab 7 trong `frontend/src/App.jsx` tách rõ `308 bài WP · 169 kế hoạch` thay vì gộp `477 bài`.

---

## 3. Lịch tự động & Kiểm kê nguồn AI (`LOCAL_PASS` / `MOCK_PASS`)

- **Lịch tự động (`v25_automation.py` & `_daily_1715_loop` trong `workflow_engine.py`)**:
  - Dùng khóa nguyên tử SQLite (`BEGIN IMMEDIATE` trên bảng `scheduler_claims(schedule_id, scope, run_date)`).
  - Tất cả lịch mặc định TẮT (`0` tác vụ khi tắt); bật `mgmt_report` chỉ cho phép 1 worker nhận việc/ngày, chặn chạy trùng khi 2 worker chạy đồng thời hoặc restart cùng phút, cho phép chạy lại khi lỗi (`FAILED`) và chạy bình thường vào ngày hôm sau.
- **Kiểm kê AI**:
  - `Ollama Local` (`qwen3:4b`): `CONNECTED` (`LIVE_READ_PASS`).
  - `10 A6API`: `0` khóa đã nạp.
  - `5 Gemini (GM-01..05)`: `0/5` nạp trong `PublicPool` (`.env GEMINI_API_KEY` tách riêng).
  - `5 ChatGPT Business`: dùng chung qua MCP / `MANUAL_HANDOFF` (tách khỏi API tự động).
  - `OA-01`: giữ ngoài `AUTO`.

---

## 4. Kiểm tra số liệu kinh doanh (`BLOCKED` — Thiếu xác thực/ID)

| Kênh | Trạng thái | Kết quả đo 28 ngày | Nguyên nhân & Thao tác cần làm ở Tab 11 |
|---|---|---|---|
| **Google Search Console** | `BLOCKED` (`AUTH_REQUIRED`) | Chưa có dòng | Token OAuth hiện tại trả **`HTTP 401`** — bấm **Xác thực Google OAuth** lại ở Tab 11 |
| **Google Analytics 4** | `BLOCKED` (`MISSING_PROPERTY_ID`) | Chưa có dòng | Thiếu **GA4 Property ID** — nhập vào mục Hướng dẫn của GA4 rồi bấm Test GA4 |
| **YouTube Analytics** | `BLOCKED` (`HTTP_403`) | Chưa có dòng | Chưa bật **YouTube Analytics API** trên Google Cloud hoặc thiếu quyền kênh HTD (`755` video chỉ là `SNAPSHOT_ONLY`) |

---

## 5. Bằng chứng kiểm thử & Tệp thay đổi

- **Pytest V2.3–V2.5.1**: `13/13` pass (`tests/test_v251_fixes.py`, `tests/test_v25_operations.py`, `tests/test_v24_approval_audit.py`, `tests/test_v24_workflows_and_truth.py`, `tests/test_v23_acceptance.py`).
- **Frontend build**: `vite build` pass (`4.93s`).
- **Playwright UI**: Tabs `1, 4, 5, 7, 8, 11, 12, 13` đạt `0` lỗi JS (`UI_PAGE_ERRORS: 0 []`).
- **Tệp thay đổi V2.5.1**: `backend/engine/v25_intelligence.py`, `backend/engine/v25_automation.py`, `backend/engine/workflow_engine.py`, `backend/main.py`, `frontend/src/App.jsx`, `.gitignore`, `tests/test_v251_fixes.py`, `tests/test_v25_operations.py`, `V251_ACCEPTANCE_REPORT.md`.
- **Hoàn tác**: `git checkout -- <file>` và khôi phục DB từ `backups/htd_office_v251_test_20261228_091127.db` nếu cần.
