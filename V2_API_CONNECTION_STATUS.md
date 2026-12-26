# V2.0 API CONNECTION STATUS

| Connector | Trạng thái thực tế | Chế độ | Ghi chú |
|---|---|---|---|
| Ollama Local AI (`qwen3:4b`) | **CONNECTED** | `LOCAL_AUTO` | `Semaphore(1)`, `0.0 VND` |
| WordPress REST API (`htd.net.vn`) | **READ_ONLY** | `READ_ONLY` | Đã đọc thật 305 bài & 29 URL sản phẩm; ghi qua `APPROVAL` |
| HTD Master Data & Command Center | **READ_ONLY** | `READ_ONLY` | Đã nhập đầy đủ dữ liệu HTD local |
| Google Gemini (Free Tier) | **READ_ONLY** | `FREE_ONLY` | Đã cấu hình `GEMINI_API_KEY` |
| ChatGPT Business | **READ_ONLY** | `MANUAL_HANDOFF` / `MCP` | Sẵn sàng nối HTD Master MCP (`/mcp`) |
| Google Sheets / Drive / GSC / GA4 | **AUTH_REQUIRED** | `SNAPSHOT_MODE` | Đã có `secrets/google_client_secret.json`, chờ user bấm đăng nhập OAuth |
| WooCommerce (`wc/v3`) | **AUTH_REQUIRED** | `READ_ONLY` | Chờ Consumer Key/Secret quyền Read |
| Facebook, YouTube API, TikTok, Shopee, OpenSEO, Windsor | **NOT_CONNECTED** | `SNAPSHOT_MODE` | YouTube đã có 755 video qua CSV Snapshot |
