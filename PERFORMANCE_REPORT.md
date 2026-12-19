# PERFORMANCE REPORT — HTD AI MARKETING OFFICE V1.0

## Thông số phần cứng đo được
- **CPU**: 16 logical processors (AMD Ryzen 7 6800H)
- **GPU**: NVIDIA GeForce RTX 3050 Laptop GPU (4096 MiB VRAM)
- **Ổ đĩa D:**: ~102.17 GB trống

## Kết quả Benchmark thực tế
1. **Ollama `qwen3:4b` (Single-worker queue, `num_ctx=3072`)**:
   - Tốc độ sinh token: **36.22 tokens/sec** (150 tokens / 4.14s eval; 14.22s gồm thời gian nạp model lần đầu).
   - VRAM sử dụng khi chạy model: **2333 MiB / 4096 MiB** (còn trống 1632 MiB).
2. **Kịch bản Multi-Agent tuần tự (5 nhiệm vụ: 1 Director + 4 Specialist)**:
   - Tổng thời gian hoàn thành cả 5 Agent: **100.64 giây**.
   - CPU tại thời điểm kết thúc: **71.3%**, RAM: **86.4%**.
3. **Frontend 3D (Agent Hive)**:
   - Giới hạn **30 FPS**, tự động dừng render khi ẩn tab, có nút chuyển sang **chế độ 2D** để tiết kiệm GPU/CPU.
