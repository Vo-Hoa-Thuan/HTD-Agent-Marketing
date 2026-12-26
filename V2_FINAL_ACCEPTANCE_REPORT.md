# V2.0 FINAL ACCEPTANCE REPORT — HTD AI MARKETING OFFICE

**Ngày nghiệm thu:** 2026-12-25 (Asia/Ho_Chi_Minh)

## 1. Phân loại kết quả kiểm thử (Không báo cáo PASS giả)
- **`LOCAL_TEST_PASS`**:
  - `pytest -v tests/test_acceptance.py tests/test_v2_acceptance.py`: **10/10 PASS** (gồm Shared Workspace 5-Account Interop, Task Lock, Idempotency, MCP JSON-RPC 2.0 `28 tools`, Low-Token TTL Cache, WP Action Engine `FAIL_CLOSED`, Daily Report No-Duplicate, Security & Zero Cost).
  - `vite build`: **PASS**.
- **`INTEGRATION_TEST_PASS`**:
  - `TestClient(app)` kiểm tra `/mcp/info`, `/mcp` (`initialize`, `tools/list`, `tools/call`), SQLite 22 bảng + FTS5.
- **`LIVE_READ_PASS`**:
  - `WordPress htd.net.vn`: Đọc thật **305 bài viết** & **29 URL sản phẩm** từ sitemap (`READ_ONLY`).
  - `Ollama qwen3:4b`: Kết nối thật, **0.0 VND**.
- **`LIVE_WRITE_PASS`**: **NOT_VERIFIED** (không tự ý ghi lên production trong quá trình nghiệm thu).
- **`ACCOUNT_VERIFIED` (5 tài khoản ChatGPT thật)**: **NOT_VERIFIED** (đã kiểm chứng logic liên tài khoản A→B→C→D→E cục bộ; việc nối 5 tài khoản ChatGPT Business thật cần mở HTTPS Tunnel + cấu hình MCP trong giao diện ChatGPT).
- **`BLOCKED`**: Google Sheets/Drive/GSC/GA4 (`AUTH_REQUIRED` — chờ user đăng nhập OAuth), WooCommerce (`AUTH_REQUIRED`), Social APIs (`NOT_CONNECTED` / `SNAPSHOT_MODE`).

## 2. FINAL GO / NO-GO
- **`GO_LOCAL`**: **GO**
- **`GO_HTD_DATA`**: **GO**
- **`GO_MCP_LOCAL`**: **GO** (28 tools sẵn sàng tại `/mcp`)
- **`GO_LIVE_READ_ONLY`**: **PARTIAL GO** (WordPress `htd.net.vn` **GO**; Google chờ OAuth)
- **`GO_LIVE_WRITE`**: **NO_GO** (giữ khóa an toàn, chỉ thực hiện qua `APPROVAL` `FAIL_CLOSED`)
