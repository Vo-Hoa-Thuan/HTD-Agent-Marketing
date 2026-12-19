# CONNECTION MATRIX — HTD AI MARKETING OFFICE V1.0

| Connector ID | Tên kết nối | Nhóm | Chế độ | Trạng thái thực tế | Ghi chú cấu hình |
|---|---|---|---|---|---|
| `ollama` | Ollama Local AI | AI Engine | `LOCAL_AUTO` | `CONNECTED` | `http://127.0.0.1:11434`, model `qwen3:4b` |
| `htd_master_data` | HTD Master Data (Local) | Data Source | `READ_ONLY` | `READ_ONLY` / `SNAPSHOT_MODE` | Đọc từ `data/snapshots/` hoặc `HTD_DATA_ROOTS` |
| `google_sheets` | Google Sheets | Sync & Collaboration | `SNAPSHOT_MODE` | `NOT_CONNECTED` | Cần Service Account / OAuth để bật `READ_ONLY` / `SANDBOX_WRITE` |
| `google_drive` | Google Drive | Storage | `READ_ONLY` | `NOT_CONNECTED` | Cần cấp quyền Google Drive API |
| `gsc` | Google Search Console | SEO Analytics | `READ_ONLY` | `AUTH_REQUIRED` | Cần OAuth cho `htd.net.vn` |
| `ga4` | Google Analytics 4 | Web Analytics | `READ_ONLY` | `AUTH_REQUIRED` | Cần Property ID & quyền đọc GA4 |
| `wordpress` | WordPress REST API | CMS | `READ_ONLY` | `AUTH_REQUIRED` | Ghi bài bắt buộc qua Approval (`FAIL_CLOSED`) |
| `woocommerce` | WooCommerce REST API | E-commerce | `READ_ONLY` | `AUTH_REQUIRED` | Lưu key trong Windows Credential Manager |
| `youtube_data` | YouTube Data API | Social | `READ_ONLY` | `NOT_CONNECTED` | Dùng CSV Snapshot hoặc API Key miễn phí |
| `youtube_analytics` | YouTube Analytics API | Social | `READ_ONLY` | `NOT_CONNECTED` | Cần OAuth kênh HTD |
| `facebook_graph` | Facebook Graph API | Social | `READ_ONLY` | `NOT_CONNECTED` | Cần Page Access Token |
| `tiktok` | TikTok Official API | Social | `READ_ONLY` | `NOT_CONNECTED` | Cần TikTok Developer App |
| `shopee` | Shopee Official API | E-commerce | `READ_ONLY` | `NOT_CONNECTED` | Cần Shopee Open Platform |
| `openseo` | OpenSEO | SEO Tools | `READ_ONLY` | `NOT_CONNECTED` | Chuẩn bị interface |
| `windsor` | Windsor.ai | Attribution | `READ_ONLY` | `NOT_CONNECTED` | Chỉ dùng gói đã có nếu cấp key |
| `htd_command_center` | HTD SEO AI Command Center | Internal | `READ_ONLY` | `NOT_CONNECTED` | `D:\htd-seo-ai-command-center` |
| `gemini` | Google Gemini (Free Tier) | AI Engine | `FREE_ONLY` | `NOT_CONNECTED` | Chỉ bật nếu có `GEMINI_API_KEY` miễn phí |
| `chatgpt` | ChatGPT Business | AI Engine | `MANUAL_HANDOFF` | `READ_ONLY` | Xuất gói prompt thủ công, không dùng cookie |
