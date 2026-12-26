# V2.0 DATA SYNC REPORT

- **HTD Central Data trong SQLite (`data/htd_office.db`):**
  - `products`: **31** (29 mẫu `MASTER_PRODUCT` khớp URL thật `htd.net.vn`)
  - `keywords`: **169** (`Content Master V1 + V2`)
  - `content`: **474** (`169` Content Master + **305** bài viết WordPress live)
  - `social_posts`: **755** video YouTube (`YOUTUBE_755_SNAPSHOT_20261217.csv`)
  - `knowledge_base` (`kb_fts`): **44** mục kiến thức chung
- **Google Central Control Sheet (`1hpZYRV0DVa2WAvBgxosXVdsXKzOmgwK3HPhvfZOUxls`):**
  - Đã lập trình `sync_central_sheet_all_tabs` đọc `FORMATTED_VALUE` + `content_hash` + `refresh_token`.
  - Trạng thái thực tế: `AUTH_REQUIRED` (chờ người dùng bấm `Xác thực Google OAuth` trên trình duyệt).
