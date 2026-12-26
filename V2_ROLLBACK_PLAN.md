# V2.0 ROLLBACK PLAN

1. **Dừng hệ thống**: Chạy `STOP_HTD_OFFICE.bat`.
2. **Rollback Database SQLite**: Bản sao lưu trước khi nâng cấp V2.0 nằm tại `backups/htd_office_20261223_162105.db`. Copy file này đè lên `data/htd_office.db` để về nguyên trạng V1.2.
3. **Rollback mã nguồn**: `git checkout c28b4de` (checkpoint V1.0) hoặc `git diff` để hoàn tác từng module.
4. **Rollback bài viết WordPress**: Dùng tool `htd_wp_rollback` hoặc `POST /api/wp/rollback/{approval_id}` để khôi phục từ `backup_before`.
