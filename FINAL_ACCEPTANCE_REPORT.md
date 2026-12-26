# FINAL ACCEPTANCE REPORT — HTD AI MARKETING OFFICE (V1.2 PRODUCTION READINESS)

**Ngày nghiệm thu:** 2026-12-20 (Asia/Ho_Chi_Minh)  
**Chế độ:** `FREE_ONLY=true` · `PAID_API_ENABLED=false` · `FEATURE_FREEZE=true`

---

## 1. Tổng số nguồn dữ liệu & bản ghi thực tế đã nhập (Trước vs Sau đồng bộ)
| Bảng / Nguồn dữ liệu | Trước đồng bộ | Sau đồng bộ | Chi tiết & Nguồn gốc |
|---|---|---|---|
| `products` (`MASTER_PRODUCT.xlsx`) | 31 | **31** | 29 sản phẩm HTD đã khớp **29 URL thật** từ `san-pham-sitemap.xml` |
| `keywords` (`02-V2.txt` + `03-Content-Master.txt`) | 117 | **169** (+52) | Đã nhập thêm **52 từ khóa V2** (`02-HTD-SEO-AI-Content-Master-V2-2026.txt`), chống trùng lặp |
| `content` (`Content Master` + `WordPress Live`) | 422 | **474** (+52) | **169** mục Content Master (`V1+V2`) + **305** bài viết WordPress live (`htd.net.vn`) |
| `social_posts` (`YOUTUBE_755_SNAPSHOT_20261217.csv`) | 755 | **755** | 755/755 video YouTube HTD |
| `knowledge_base` (`kb_fts` FTS5 — HTD Central Data) | 44 | **44** | Dùng chung cho cả 5 Agent (`Shared Agent Memory`) |
| `sync_logs` | 16 | **22** (+6) | Lưu lịch sử đồng bộ `SNAPSHOT_MODE` & `READ_ONLY` |
| `SOURCE_MANIFEST.json`, `SOURCE_INDEX.csv`, `SYNC_REGISTRY.json`, `PROMPT_IMPORT_ANTIGRAVITY.md` | `MISSING` | `MISSING` | Không có trong `D:\HTD AGENT MARKETING\data\snapshots\HTD_MASTER_DATA_20261219` (thư mục hiện có đúng 5 file) |

---

## 2. Chức năng hoạt động thật (có bằng chứng kiểm thử)
1. **Backend FastAPI (`127.0.0.1:8000`) & Frontend Vite (`127.0.0.1:5173`)**: Chạy ổn định, proxy `/api/*` & WebSocket `/ws`.
2. **Playwright Chrome UI Acceptance (`scripts/playwright_ui_qa.py`)**: **PASS** — kiểm tra cả **14/14 module**, Eco 15 FPS, chế độ 2D/3D, bộ lọc `Ẩn dữ liệu QA Test`, `0 page_errors`, chụp ảnh tại `logs/ui_overview_3d.png`, `logs/ui_kanban_qa.png`, `logs/ui_connectors.png`.
3. **5 AI Agent & Shared Agent Memory**: Hoạt động thật với Ollama `qwen3:4b` (`Semaphore(1)`), dùng chung `kb_fts` + lịch sử `TaskResult` + `Approval` + `dedup_hash`.
4. **WordPress Live `READ_ONLY` (`htd.net.vn`)**: Đọc thật 305 bài viết & đối chiếu 29 URL sản phẩm.
5. **Approval `FAIL_CLOSED`, Error Recovery & Daily 17:15 Report**: `pytest -v tests/test_acceptance.py` **6/6 PASS** (4.27s).
6. **QA/Production Isolation**: `47` task test lịch sử được gắn cờ `is_qa_test=1`, giữ nguyên dữ liệu, Dashboard sản xuất sạch (`0` task giả).

---

## 3. Chức năng chưa hoạt động / Cần người dùng xác thực
- **Google Sheets / Drive / GSC / GA4 (`AUTH_REQUIRED`)**: Đã tách riêng `GOOGLE_OAUTH_CLIENT_PATH` và `GOOGLE_SERVICE_ACCOUNT_PATH` trong `.env.example`; chờ người dùng cung cấp OAuth Client JSON và đăng nhập qua nút **Xác thực Google OAuth**.
- **WooCommerce (`wc/v3`), Facebook Graph, YouTube OAuth, TikTok, Shopee (`AUTH_REQUIRED` / `NOT_CONNECTED`)**: Giữ nguyên trạng thái trung thực, không báo cáo giả `CONNECTED`.
- **Lỗi nhỏ còn tồn tại**: 1 cảnh báo `404` trên console trình duyệt cho `favicon.ico` (không ảnh hưởng chức năng).

---

## 4. Chi phí thực tế & FINAL GO / NO-GO
- **Chi phí API thực tế:** **`0.0 VND`** (`FREE_ONLY=true`, `PAID_API_ENABLED=false`, `82,889+` tokens chạy 100% qua Ollama local).
- **`GO_LOCAL`**: **GO**
- **`GO_HTD_DATA`**: **GO**
- **`GO_LIVE_READ_ONLY`**: **PARTIAL GO** (WordPress `htd.net.vn` **GO**; Google Sheets/Drive/GSC/GA4 chờ OAuth)
- **`GO_LIVE_SYNC`**: **NO_GO**
- **`GO_PRODUCTION_WRITE`**: **NO_GO** (khóa an toàn, không tự ghi lên website production)
