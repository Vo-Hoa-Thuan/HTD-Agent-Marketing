# V2.0 TOKEN OPTIMIZATION REPORT

- **Cơ chế Low-Token Intelligence Engine (`backend/mcp/htd_mcp_server.py`):**
  - **SQLite FTS5 Top-K (`top_k=5..10`)**: Chỉ truy xuất đoạn liên quan nhất thay vì nạp toàn bộ kho.
  - **TTL Response Cache (60s)**: Các tool đọc lặp lại (`htd_bootstrap`, `htd_search`, `htd_get_products`, ...) trả kết quả từ cache (`cache_hit = true` đã kiểm chứng trong `test_v2_02`).
  - **Batch Python Audit (`htd_wp_audit`)**: Python tự kiểm tra HTTP, Title, Internal Link, Alt ảnh, chỉ trả summary lỗi cho AI.
  - **Output Budget**: Giới hạn tối đa `12,000` ký tự (~`3,000–4,000` tokens) mỗi lần gọi MCP.
  - **Đo lường thực tế (`test_v2_02`):** `htd_bootstrap` tiêu tốn `< 2,000` estimated tokens ở lần đầu và `cache_hit = true` ở lần 2. *(Lưu ý: không tự bịa tỷ lệ % tiết kiệm ChatGPT khi chưa có API đo hạn mức chính thức từ OpenAI.)*
