# GOOGLE SYNC REPORT — HTD AI MARKETING OFFICE V1.1

- **Chế độ hiện tại**: `SNAPSHOT_MODE` (đồng bộ từ file XLSX/CSV nội bộ trong `data/snapshots/`).
- **Live Google Sheets Sync**: `AUTH_REQUIRED` — sẵn sàng kích hoạt ngay khi người dùng cung cấp đường dẫn OAuth Client JSON vào `GOOGLE_SERVICE_ACCOUNT_PATH` trong `.env` và hoàn tất đăng nhập qua trình duyệt tại `GET /api/connectors/google/oauth-url`.
- **An toàn dữ liệu**: Mặc định `READ_ONLY`; tuyệt đối không ghi đè cột hay sửa sheet sản xuất.
