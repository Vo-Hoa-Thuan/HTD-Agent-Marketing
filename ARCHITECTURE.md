# ARCHITECTURE — HTD AI MARKETING OFFICE V1.0

## 1. Thành phần mã nguồn mở sử dụng (MIT License)
- **AgentLoop** (`sources/agentloop`, commit `3628b58476d3594b47b39665c8014789eb806ed4`, MIT): Nền tảng tham chiếu điều phối Multi-Agent, FastAPI + SQLModel + aiosqlite + WebSocket + Worker Queue.
- **Agent Hive** (`sources/agent-hive`, v0.1.4, commit `7e397596d6a3658e6410f75cdd4e6d4230e7534c`, MIT): Giao diện văn phòng 3D Three.js tích hợp tại `frontend/src/vendor/agent-hive/` (giữ nguyên `LICENSE` MIT).

## 2. Kiến trúc hệ thống
- **Backend (`backend/`)**: FastAPI (`127.0.0.1:8000`) + SQLite WAL (`data/htd_office.db`, 19 bảng) + `WorkflowEngine` + `ModelRouter` (`OllamaLocal` với `Semaphore(1)`).
- **Frontend (`frontend/`)**: Vite + React (`127.0.0.1:5173`) + Three.js `AgentHive` (30 FPS cap, tự tạm dừng khi ẩn tab, có nút chuyển 2D).
- **Luồng xử lý**: `USER → DIRECTOR (agent_01) → TASK DECOMPOSITION → SPECIALIST AGENTS (02..05) → REVIEW → HUMAN APPROVAL (FAIL_CLOSED) → REPORT`.
