# PERFORMANCE V2 REPORT — HTD AI MARKETING OFFICE V1.1

## 1. So sánh trước và sau tối ưu (V1.0 vs V1.1)
| Hạng mục | V1.0 (Trước tối ưu) | V1.1 (Sau tối ưu) |
|---|---|---|
| Context Retrieval | Đọc toàn bộ `KnowledgeBase` vào prompt | Truy xuất top-5 qua **SQLite FTS5 (`kb_fts`)**, giữ `num_ctx=3072` |
| SQLite Concurrency | WAL + foreign_keys | WAL + `foreign_keys=ON` + **`PRAGMA busy_timeout=10000`** |
| Giao diện 3D | 30 FPS cố định / nút 2D | **30 FPS / Eco 15 FPS / Chế độ 2D**, tự dừng khi ẩn tab |
| Ollama Concurrency | `Semaphore(1)` trong app | `Semaphore(1)` + `OLLAMA_NUM_PARALLEL=1` + `OLLAMA_MAX_LOADED_MODELS=1` trong `START_HTD_OFFICE.bat` |
| Giám sát RAM/Process | Chỉ báo `ram_used_gb` / `ram_total_gb` | Phân tách **Total / Used / Available** + RSS từng tiến trình (`backend`, `frontend`, `ollama`, `chrome`) |

## 2. Số liệu đo thực tế sau tối ưu (trong `task-229`)
- **CPU**: `18.6%`
- **RAM**: Tổng `23.26 GB` | Đã dùng `20.34 GB` (`87.4%`) | Khả dụng `2.92 GB`
- **SSD D:**: Trống `94.96 GB / 136.89 GB`
- **GPU / VRAM**: `NVIDIA GeForce RTX 3050 Laptop GPU` — `2355.0 MB / 4096.0 MB`
- **Tài nguyên theo tiến trình**:
  - Backend (`python.exe`): `155.4 MB`
  - Frontend (`node.exe`): `141.8 MB`
  - Ollama (`ollama*` RSS): `66.5 MB` (model nằm trên VRAM)
  - Chrome: `8284.6 MB`
- **Tổng token local đã xử lý**: `68,531 tokens` — **Chi phí API: `0.0 VND`**
