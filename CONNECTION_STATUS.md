# CONNECTION STATUS & GOOGLE SYNC REPORT — HTD AI MARKETING OFFICE V1.1

## 1. Google OAuth 2.0 & Sheets / Drive (`backend/connectors/google_oauth.py`)
- Đã triển khai luồng Google OAuth 2.0 chính thức (`/api/connectors/google/oauth-url`, `/api/connectors/google/callback`) và đồng bộ `READ_ONLY` (`/api/connectors/google/sync`) dùng `sheets.googleapis.com/v4` và `drive.readonly`.
- **Trạng thái thực tế hiện tại**: `AUTH_REQUIRED` / `SNAPSHOT_MODE` (chưa cấu hình file OAuth Client JSON `GOOGLE_SERVICE_ACCOUNT_PATH` trong `.env`).
- Không sử dụng cookie, session scraping hay phương thức không chính thức.

## 2. Trạng thái 12+ Marketing Connectors (Phase 14)
| Connector | Trạng thái thực tế | Ghi chú |
|---|---|---|
| Ollama Local AI (`qwen3:4b`) | `CONNECTED` | Đọc & sinh kết quả thật tại `127.0.0.1:11434` |
| HTD Master Data (`data/snapshots/`) | `READ_ONLY` | Đã import 29 sản phẩm & 117+ từ khóa/content |
| HTD SEO AI Command Center | `READ_ONLY` | Thư mục `D:\htd-seo-ai-command-center` tồn tại |
| ChatGPT Business | `READ_ONLY` (`MANUAL_HANDOFF`) | Xuất gói prompt thủ công |
| Google Sheets / Drive | `AUTH_REQUIRED` (`SNAPSHOT_MODE`) | Chờ cấp OAuth Client JSON |
| GSC, GA4, WordPress, WooCommerce | `AUTH_REQUIRED` | Chờ cấp thông tin xác thực chính thức |
| YouTube, Facebook, TikTok, Shopee, OpenSEO, Windsor.ai | `NOT_CONNECTED` | Chờ API/OAuth chính thức |
