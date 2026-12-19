# HTD AI MARKETING OFFICE V1.0

Hệ thống Phòng Marketing AI vận hành thực tế cho **HTD Việt Nam** (`https://htd.net.vn/`), tập trung vào 5 danh mục sản phẩm (ưu tiên cao nhất: **Android Box ô tô** và **Camera hành trình ô tô**), chạy hoàn toàn trên máy cục bộ với chi phí API **0 VND (`FREE_ONLY=true`)**.

## Tính năng chính
- **5 AI Agent hoạt động thật** (mở rộng 13 Agent trong `AGENT_REGISTRY.json`): Marketing Director, Website SEO Manager, Content SEO Manager, Social Media Manager, Growth Marketing Manager.
- **Văn phòng 3D Agent Hive**: Hiển thị trạng thái backend thực tế qua WebSocket (IDLE, QUEUED, RUNNING, WAITING_APPROVAL, COMPLETED, ERROR), hỗ trợ chế độ 2D tiết kiệm tài nguyên.
- **AI Model Router**: Mặc định Ollama `qwen3:4b` (hàng đợi tuần tự 1 worker, timeout, retry, checkpoint & error recovery).
- **19 bảng SQLite**: Lưu trữ toàn bộ Agent, Task, Approval (`FAIL_CLOSED`), Sản phẩm, Từ khóa, Content, Social, Backlink, Knowledge Base, Connector, Audit Log, Model Usage.
- **5 Workflow Marketing**: Daily SEO Audit, Content Opportunity, Social SEO, Competitor Gap, Daily Management Report (17:15).
