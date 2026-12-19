# HTD DATA MANIFEST (READ_ONLY)

Ngày kiểm tra: 2026-12-19 (Asia/Ho_Chi_Minh)  
Chế độ tiếp nhận nguồn gốc: **READ_ONLY** (Tuyệt đối không sửa, di chuyển hoặc ghi đè dự án HTD SEO gốc).

| Tên nguồn | Đường dẫn dự kiến / phát hiện | Ngày cập nhật | Nguồn sở hữu | Trạng thái truy cập | Trạng thái đồng bộ | Dữ liệu còn thiếu | Hành động người dùng cần thực hiện |
|---|---|---|---|---|---|---|---|
| `MASTER PRODUCT.xlsx` | `D:\HTD`, `D:\HTD-AI-SEO`, `D:\HTD_Workspace` | Chưa xác minh | Product Master | `ACCESS_DENIED` (trong sandbox) / Chưa copy vào `data/snapshots/` | `MISSING` | Danh sách SKU, giá bán VND, thông số chuẩn | Copy (bản sao READ_ONLY) vào `D:\HTD AGENT MARKETING\data\snapshots\` hoặc chạy `START_HTD_OFFICE.bat` ngoài sandbox |
| `HTD SEO AI Content Master V2 – 2026.xlsx` | `D:\HTD-AI-SEO` | Chưa xác minh | Content Master | `ACCESS_DENIED` (trong sandbox) | `MISSING` | Lịch bài viết & trạng thái xuất bản | Copy bản sao vào `data/snapshots/` |
| `HTD_SEO_AI_CONTENT_MASTER_2026.xlsx` | `D:\HTD-AI-SEO` | Chưa xác minh | Content Master | `ACCESS_DENIED` (trong sandbox) | `MISSING` | Danh sách bài SEO & từ khóa | Copy bản sao vào `data/snapshots/` |
| `HTD_MASTER_DATA_20261219.zip` | `D:\HTD_Workspace.zip` (phát hiện ở gốc D:\) | Chưa xác minh | Master Archive | `NOT_FOUND` (tên khác: `HTD_Workspace.zip`) | `MISSING` | Gói dữ liệu tổng hợp | Giải nén bản sao vào `data/snapshots/` nếu cần |
| `HTD_MASTER_DATA_20261219.md` | `D:\HTD*` | Chưa xác minh | Master Markdown | `NOT_FOUND` | `MISSING` | Tài liệu tổng hợp | Copy bản sao vào `data/snapshots/` |
| `HTD_SEO_TEAM_RUNBOOK_V1.md` | `D:\HTD-AI-SEO` | Chưa xác minh | SEO Team Runbook | `NOT_FOUND` | `MISSING` | Quy trình SEO nội bộ | Copy bản sao vào `data/snapshots/` |
| `HTD_PRIVATE_PROJECTS_DATA_SYNC.md` | `D:\htd-seo-ai-command-center` | Chưa xác minh | Private Projects Sync | `NOT_FOUND` | `MISSING` | Mapping dự án đồng bộ | Copy bản sao vào `data/snapshots/` |
| `YOUTUBE_755_SNAPSHOT_20261217.csv` | `D:\HTD*` | Chưa xác minh | YouTube SEO Snapshot | `NOT_FOUND` | `MISSING` | Dữ liệu 755 video YouTube HTD | Copy bản sao vào `data/snapshots/` và bấm Import Snapshot |

> **Lưu ý:** Không tạo giá bán, thông số kỹ thuật, keyword volume, KD hoặc thứ hạng giả khi dữ liệu chưa được import.
