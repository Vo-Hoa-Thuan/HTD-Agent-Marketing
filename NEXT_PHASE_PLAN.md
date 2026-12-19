# NEXT PHASE PLAN — HTD AI MARKETING OFFICE

1. **Nạp HTD Master Data đầy đủ**: Copy (READ_ONLY) `MASTER PRODUCT.xlsx`, `HTD SEO AI Content Master V2 – 2026.xlsx`, `YOUTUBE_755_SNAPSHOT_20261217.csv` vào `data/snapshots/` và import để Agent phân tích trên 100% dữ liệu thực.
2. **Kết nối Google Sheets & GSC/GA4**: Cấp quyền Service Account / OAuth (READ_ONLY trước, thử nghiệm ghi trên tab sandbox trước khi duyệt production).
3. **Mở rộng lên 13 Agent**: Sau khi đo tải RAM/VRAM thực tế ổn định, bật dần các chuyên viên từ `AGENT_06` đến `AGENT_13` trong tab Nhân viên AI.
4. **Lập lịch tự động 17:15**: Kích hoạt cron nội bộ cho Workflow 05 (`DAILY_MANAGEMENT_REPORT`).
