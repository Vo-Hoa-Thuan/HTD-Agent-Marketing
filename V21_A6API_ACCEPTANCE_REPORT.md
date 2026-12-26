# V2.1 A6API INTEGRATION & DASHBOARD ACCEPTANCE REPORT

**Ngày nghiệm thu:** 2026-12-26 (Asia/Ho_Chi_Minh)  
**Chế độ:** `FREE_ONLY=true` · `LIVE_WRITE=NO_GO` · `A6API mặc định TẮT (Đang dùng Local)`

---

## 1. Đường dẫn màn hình & Cách sử dụng trên Dashboard
- **Đường dẫn:** Mở `http://127.0.0.1:5173/` → chọn tab **`11. Trung tâm kết nối`** → kéo xuống bảng **`A6API — Quản lý 10 khóa dùng chung (SHARED_SEQUENTIAL)`**.
- **Cách nhập 10 khóa:**
  - *Nhập từng khóa:* Nhập vào ô password tại dòng `A6-01`…`A6-10` → bấm **`Lưu`** (lưu thẳng vào Windows Credential Manager, không qua `.env` hay DB thuần).
  - *Nhập nhiều khóa:* Bấm **`Nhập nhiều khóa`** → dán tối đa 10 dòng (vùng dán tự che nội dung) → bấm **`Lưu hàng loạt`** để tự điền vào các vị trí trống.
- **Cách xem bộ đếm & nguồn dữ liệu:**
  - Mỗi dòng hiển thị **`X/100 lượt còn lại`**, `Giữ chỗ`, `Thử: X/300`, `Khả dụng`, trạng thái, `Gọi cuối` và `Lỗi` (kèm nhãn **`Ước tính theo lượt dùng trong HTD Office`**).
  - Sổ lượt dùng chung đặt tại `%LOCALAPPDATA%\HTDOffice\a6_usage.sqlite3` qua `A6Office` (`htd_a6`).

---

## 2. Kết quả kiểm thử thực tế (Phân biệt rõ trạng thái)
| Nhóm kiểm thử | Lệnh chạy | Kết quả | Phân loại |
|---|---|---|---|
| **Bộ 38 test `HTD-A6API`** | `Set-Location sources\HTD-A6API; ..\..\.venv\Scripts\python.exe -m pytest -v tests` | **38/38 PASS** (`41.08s`) | `MOCK_PASS` / `LOCAL_TEST_PASS` |
| **Bộ 12 test V1 + V2 + V2.1** (`test_acceptance.py`, `test_v2_acceptance.py`, `test_v21_a6api.py`) | `.\.venv\Scripts\python.exe -m pytest -v tests/test_acceptance.py tests/test_v2_acceptance.py tests/test_v21_a6api.py` | **12/12 PASS** (`5.32s`) | `LOCAL_TEST_PASS` / `MOCK_PASS` |
| **Frontend Production Build** | `Set-Location frontend; npm run build` | **PASS** (`5.03s`) | `LOCAL_TEST_PASS` |
| **Playwright Chrome UI (1440x900 & 768x900)** | `.\.venv\Scripts\python.exe -m scripts.playwright_a6_ui_qa` | **PASS** (`0 page_errors`, đủ `A6-01..A6-10`, không lộ `sk-` trong storage) | `LOCAL_TEST_PASS` |
| **Gọi thật tới `api-a6api.asia`** | Chưa kích hoạt | **NOT_RUN** | Giữ tắt mặc định theo yêu cầu, chờ quản trị viên nhập khóa Free và xác nhận bật |

---

## 3. Tệp đã tạo / chỉnh sửa trong V2.1
- Thêm package [htd_a6/](file:///D:/HTD%20AGENT%20MARKETING/htd_a6/__init__.py) (từ `HTD-A6API-Windows.zip`).
- Tạo [a6_service.py](file:///D:/HTD%20AGENT%20MARKETING/backend/router/a6_service.py) (bảo vệ `threading.Lock`, CSRF/Origin/Loopback, không trả `key_ref` hay bí mật).
- Cập nhật [model_router.py](file:///D:/HTD%20AGENT%20MARKETING/backend/router/model_router.py) (`draft_public_with_a6_or_local`) và [main.py](file:///D:/HTD%20AGENT%20MARKETING/backend/main.py) (8 endpoint `/api/a6api/*` + safe 422 handler).
- Tạo [A6ApiPanel.jsx](file:///D:/HTD%20AGENT%20MARKETING/frontend/src/components/A6ApiPanel.jsx) và nhúng vào [App.jsx](file:///D:/HTD%20AGENT%20MARKETING/frontend/src/App.jsx).
- Tạo [test_v21_a6api.py](file:///D:/HTD%20AGENT%20MARKETING/tests/test_v21_a6api.py) và [playwright_a6_ui_qa.py](file:///D:/HTD%20AGENT%20MARKETING/scripts/playwright_a6_ui_qa.py).
- Bằng chứng ảnh chụp: `logs/ui_a6api_10_slots.png`, `logs/ui_a6api_narrow.png`.

---

## 4. Cách tắt tính năng & Hoàn nguyên
- **Tắt gọi ngoài:** Bấm **`Tắt gửi ngoài (Về Local)`** ngay trên Dashboard A6API (hoặc giữ mặc định tắt).
- **Hoàn nguyên:** Xóa khóa qua nút **`Xóa`** trên từng dòng (xóa khỏi Windows Credential Manager, giữ lịch sử lượt dùng), hoặc khôi phục DB từ `backups/`.
