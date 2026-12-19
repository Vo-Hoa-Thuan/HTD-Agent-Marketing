# ZERO COST REPORT — HTD AI MARKETING OFFICE V1.0

- **FREE_ONLY**: `true` (được kiểm tra cứng khi khởi động trong `backend/config.py`)
- **PAID_API_ENABLED**: `false`
- **AUTO_BILLING_ENABLED**: `false`
- **CLOUD_FALLBACK_ENABLED**: `false`
- **AI Engine mặc định**: Ollama Local (`qwen3:4b`, dự phòng `qwen3:4b-instruct`), chạy hoàn toàn offline trên RTX 3050 Laptop GPU (4GB VRAM).
- **Tổng chi phí API ghi nhận**: `0.0 VND` (bảng `model_usage` luôn ghi `cost_vnd = 0.0`).
- **ChatGPT Business**: Chỉ hỗ trợ cơ chế `MANUAL_HANDOFF` (tạo gói prompt để người dùng tự dán vào giao diện chính thức), không dùng cookie hay session không chính thức.
