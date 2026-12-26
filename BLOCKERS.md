# V2.0 BLOCKERS & USER ACTIONS REQUIRED

1. **Google OAuth Login (`AUTH_REQUIRED`)**: Đã có `secrets/google_client_secret.json`, cần người dùng bấm `Xác thực Google OAuth` trong tab *11. Trung tâm kết nối* và đăng nhập Google trên trình duyệt để mở khóa Google Sheets (`1hpZYRV0DVa2WAvBgxosXVdsXKzOmgwK3HPhvfZOUxls`), Drive, GSC và GA4.
2. **Remote Access cho 5 tài khoản ChatGPT Business**: ChatGPT trên cloud không gọi trực tiếp được `127.0.0.1:8000`. Khi kết nối 5 tài khoản ChatGPT thật, cần đặt `MCP_ACCESS_TOKEN` trong `.env` và chạy Cloudflare Tunnel trỏ tới `http://127.0.0.1:8000`.
3. **WooCommerce / Social APIs (`AUTH_REQUIRED` / `NOT_CONNECTED`)**: Cần Consumer Key (Read) cho WooCommerce nếu muốn lấy giá bán lẻ tự động; Facebook/TikTok/Shopee giữ `SNAPSHOT_MODE` đến khi cấp token chính thức.
4. **Tài liệu chưa có trong thư mục (`MISSING`)**: `SOURCE_MANIFEST.json`, `SOURCE_INDEX.csv`, `SYNC_REGISTRY.json`, `PROMPT_IMPORT_ANTIGRAVITY.md`.
