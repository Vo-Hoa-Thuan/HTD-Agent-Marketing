# ROLLBACK PLAN — HTD AI MARKETING OFFICE V1.0

1. **Dừng ứng dụng**: Chạy `STOP_HTD_OFFICE.bat` để dừng sạch Backend (`HTD-Backend`) và Frontend (`HTD-Frontend`).
2. **Khôi phục Database SQLite**:
   - Hệ thống tự động tạo bản sao lưu tại `backups\htd_office_YYYYMMDD_HHMMSS.db` mỗi lần khởi động hoặc qua `BACKUP_HTD_OFFICE.bat`.
   - Để rollback: copy file backup cần khôi phục đè lên `data\htd_office.db`.
3. **An toàn dữ liệu gốc HTD**:
   - Toàn bộ dự án HTD SEO gốc (`D:\HTD`, `D:\HTD-AI-SEO`, `D:\htd-seo-ai-command-center`, `D:\HTD-WP`) chỉ đọc ở chế độ `READ_ONLY` và chưa từng bị chỉnh sửa.
