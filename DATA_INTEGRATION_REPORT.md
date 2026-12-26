# DATA INTEGRATION REPORT — HTD AI MARKETING OFFICE V1.1

Ngày thực hiện: 2026-12-19  
Chế độ tiếp nhận nguồn gốc: **READ_ONLY** (dữ liệu gốc tại `D:\htd-seo-ai-command-center\_reset_archive\20261123_fresh_start\sample_data\` không bị chỉnh sửa; bản sao lưu trữ trong `data/snapshots/`).

## 1. Nguồn dữ liệu thực tế đã tìm thấy & import
| Tên file | Nguồn | Trạng thái | Kết quả import vào SQLite |
|---|---|---|---|
| `MASTER_PRODUCT.xlsx` | `D:\htd-seo-ai-command-center\...` | `READ_ONLY` (`SNAPSHOT_MODE`) | **29 mẫu sản phẩm** HTD (Android Box, Camera hành trình, Phụ kiện VinFast, TPMS, Bơm lốp) vào bảng `products` + `knowledge_base` + `kb_fts`, `conflicts_detected: 0` |
| `HTD_SEO_AI_CONTENT_MASTER_2026.xlsx` | `D:\htd-seo-ai-command-center\...` | `READ_ONLY` (`SNAPSHOT_MODE`) | **590 dòng đọc**, **117** từ khóa & bài viết unique upsert vào `keywords` + `content`, **117** trùng lặp được bỏ qua |
| `HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx` | `D:\htd-seo-ai-command-center\...` | `READ_ONLY` (`SNAPSHOT_MODE`) | **590 dòng đọc**, **117** upsert, **117** trùng lặp bỏ qua |
| `sitemap_snapshot.md` | `D:\htd-seo-ai-command-center\...` | `READ_ONLY` (`SNAPSHOT_MODE`) | Đã lưu trong `data/snapshots/` |
| `YOUTUBE_755_SNAPSHOT_20261217.csv` | `HTD_MASTER_DATA_20261219\` | `READ_ONLY` (`SNAPSHOT_MODE`) | **755/755 video YouTube HTD** đã import vào `social_posts` |
| `HTD_MASTER_DATA_20261219.md` | `HTD_MASTER_DATA_20261219\` | `READ_ONLY` (`SNAPSHOT_MODE`) | **13 mục kiến thức HTD** đã index vào `knowledge_base` + `kb_fts` |

## 2. Nguồn dữ liệu còn thiếu / cần bổ sung (nếu có)
- `HTD_SEO_TEAM_RUNBOOK_V1.md`
- `HTD_PRIVATE_PROJECTS_DATA_SYNC.md`

## 3. SQLite FTS5 Knowledge Base
- Đã tạo bảng ảo `kb_fts` (`USING fts5`) đồng bộ từ `knowledge_base`.
- Khi Agent xử lý nhiệm vụ, `WorkflowEngine._build_htd_context()` chỉ truy xuất **top-5** bản ghi liên quan nhất qua `MATCH` thay vì nạp toàn bộ dữ liệu vào context 3072 tokens của `qwen3:4b`.
- Không tải thêm embedding model lớn; giữ nguyên chính sách `FREE_ONLY`.
