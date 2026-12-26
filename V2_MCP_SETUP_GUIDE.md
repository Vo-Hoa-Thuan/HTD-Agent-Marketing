# V2.0 MCP SETUP GUIDE — KẾT NỐI 5 TÀI KHOẢN CHATGPT

## 1. Thông tin MCP Server
- **Endpoint MCP (JSON-RPC 2.0 Streamable HTTP):** `POST /mcp` (kiểm tra trạng thái tại `GET /mcp/info`)
- **Xác thực:** `Authorization: Bearer <MCP_ACCESS_TOKEN>` (thiết lập `MCP_ACCESS_TOKEN` trong `.env`)
- **Định danh tài khoản:** Header `X-HTD-Account` hoặc tham số `account_id` (dùng để ghi log và Task Lock; **cả 5 tài khoản đều có cùng 28 công cụ như nhau**).

## 2. Kết nối từ ChatGPT Business
1. Để ChatGPT (cloud) gọi được MCP trên máy local, cần public **DUY NHẤT** endpoint `/mcp` qua HTTPS Tunnel (ví dụ Cloudflare Tunnel `cloudflared tunnel --url http://127.0.0.1:8000` kèm `MCP_ACCESS_TOKEN` mạnh, không mở công khai SQLite hay `.env`).
2. Trong giao diện **ChatGPT → Settings / Custom Apps / MCP Connector**:
   - Nhập URL HTTPS của `/mcp` và Bearer Token (`MCP_ACCESS_TOKEN`).
   - Dán toàn bộ nội dung [HTD_CHATGPT_MASTER_INSTRUCTIONS.txt](file:///D:/HTD%20AGENT%20MARKETING/HTD_CHATGPT_MASTER_INSTRUCTIONS.txt) vào **Project Instructions** (áp dụng giống nhau cho cả 5 tài khoản).
3. Bắt đầu phiên làm việc bằng lệnh gọi `htd_bootstrap`.
