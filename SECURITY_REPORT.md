# SECURITY REPORT — HTD AI MARKETING OFFICE V1.0

1. **Bind Localhost Only**: Backend (`127.0.0.1:8000`) và Frontend (`127.0.0.1:5173`) chỉ lắng nghe trên loopback `127.0.0.1`, không mở port ra Internet.
2. **Không lộ Secret / API Key**:
   - Đã kiểm tra tự động trong `tests/test_acceptance.py::test_05_06_security_and_zero_cost`.
   - `.gitignore` chặn `.env`, `*.local.json`, `*credentials*.json`, `*secret*.json`, `*token*.json`, `*.db`.
3. **Human Approval FAIL_CLOSED**:
   - Mọi tác vụ tác động lên website production, Google Sheets sản xuất hoặc đăng bài Social đều tạo bản ghi `Approval` ở trạng thái `PENDING`.
   - Hết hạn (`expires_at`) hoặc không có phản hồi -> từ chối thực thi (`FAIL_CLOSED`).
4. **Giới hạn quyền Agent**:
   - Agent không có tool thực thi shell command tùy ý, không tự cài phần mềm, không tự sửa cấu hình hệ thống.
   - Dữ liệu gốc HTD được tiếp nhận ở chế độ `READ_ONLY`.
5. **Sao lưu & Audit Log**:
   - `init_db()` tự động sao lưu `data/htd_office.db` sang `backups/` trước khi khởi tạo/migration.
   - Mọi thao tác giao việc, phê duyệt, kiểm tra connector đều ghi vào bảng `audit_logs`.
