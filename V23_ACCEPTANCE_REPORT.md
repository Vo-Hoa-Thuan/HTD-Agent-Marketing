# V2.3 ACCEPTANCE REPORT — HTD AI MARKETING OFFICE

**Ngày nghiệm thu:** 2026-12-26 (Asia/Ho_Chi_Minh)  
**Chế độ:** `FREE_ONLY=true` · `PAID_API_ENABLED=false` · `AUTO_BILLING_ENABLED=false` · `LIVE_WRITE=NO_GO`

---

## 1. Lệnh kiểm thử & Kết quả thực tế
| Hạng mục | Lệnh chạy | Kết quả | Phân loại |
|---|---|---|---|
| **V2.3 Multi-Provider Pool, 429 Backoff, LIVE_WRITE Guard** | `.\.venv\Scripts\python.exe -m pytest -v tests/test_v23_acceptance.py` | **3/3 PASS** (`1.76s`) | `MOCK_PASS` / `LOCAL_PASS` |
| **V1 + V2 + V2.1 Regression** | `.\.venv\Scripts\python.exe -m pytest -v tests/test_acceptance.py tests/test_v2_acceptance.py tests/test_v21_a6api.py` | **12/12 PASS** | `LOCAL_PASS` / `MOCK_PASS` |
| **Frontend Build** | `Set-Location frontend; npm run build` | **PASS** (`4.39s`) | `LOCAL_PASS` |
| **Gọi thật tới A6API / Gemini / Groq / OpenRouter / OpenAI** | Chưa kích hoạt | **LIVE_NOT_RUN** | Giữ mặc định tắt (`FREE_ONLY=true`) |
| **Google Sheets / Drive / GSC / GA4 / WooCommerce** | — | **BLOCKED (`AUTH_REQUIRED`)** | Chờ user đăng nhập OAuth / cấp key |

---

## 2. File đã tạo / chỉnh sửa trong V2.3
- [vite.config.js](file:///D:/HTD%20AGENT%20MARKETING/frontend/vite.config.js): Proxy `/mcp/info` qua Vite để tránh trả HTML gây trắng trang.
- [model_router.py](file:///D:/HTD%20AGENT%20MARKETING/backend/router/model_router.py): Tách rõ trạng thái Ollama (`Sẵn sàng`, `Thiếu model`, `Mất kết nối Ollama`, `Chưa đo`).
- [public_pool.py](file:///D:/HTD%20AGENT%20MARKETING/backend/router/public_pool.py) & [public_routes.py](file:///D:/HTD%20AGENT%20MARKETING/backend/router/public_routes.py): Pool đa nguồn (`A6API`, `GM-01..05` gộp theo `project_id + model`, `GQ-01`, `OR-01` `openrouter/free`, `OA-01` loại khỏi `AUTO`), duyệt lô `public_batches` theo `content_hash`, xử lý `429` `Retry-After` backoff riêng với `401/403` và `HOLD` khi timeout.
- [workflow_engine.py](file:///D:/HTD%20AGENT%20MARKETING/backend/engine/workflow_engine.py) & [main.py](file:///D:/HTD%20AGENT%20MARKETING/backend/main.py): Nối `run_public_copy` vào `_run_specialist_task`, mẫu Python fallback khi Ollama lỗi, lọc QA & chống trùng báo cáo 17:15.
- [wp_action_engine.py](file:///D:/HTD%20AGENT%20MARKETING/backend/engine/wp_action_engine.py) & [htd_mcp_server.py](file:///D:/HTD%20AGENT%20MARKETING/backend/mcp/htd_mcp_server.py): Khóa `LIVE_WRITE=NO_GO` tại nơi thực thi `apply`/`rollback`, trả `NOT_VERIFIED` ở `htd_wp_verify`.
- [PublicAI.jsx](file:///D:/HTD%20AGENT%20MARKETING/frontend/src/components/PublicAI.jsx) & [App.jsx](file:///D:/HTD%20AGENT%20MARKETING/frontend/src/App.jsx): Tách lỗi từng API (có nút `Thử lại`), thêm chọn chế độ & duyệt lô ở Tab 4, quản lý nguồn mở rộng ở Tab 11.
- [test_v23_acceptance.py](file:///D:/HTD%20AGENT%20MARKETING/tests/test_v23_acceptance.py).

---

## 3. Cách bật / tắt & Hoàn nguyên
- **Mặc định an toàn:** Chế độ định tuyến mặc định là **`LOCAL`**, tất cả nguồn ngoài đều **TẮT**. Chỉ chạy ngoài khi bạn duyệt lô công khai ở Tab 4 và chủ động chọn **`Tự chọn nguồn đã bật`** hoặc **`Chọn nguồn riêng`**.
- **Hoàn nguyên:** Tắt từng nguồn tại Tab 11, hoặc khôi phục DB từ `backups/`.
