# V2.0 DEPLOYMENT & REMOTE ACCESS GUIDE (ZERO COST)

## 1. Đánh giá phương án truy cập từ xa (Phase 07)
| Phương án | Chi phí | 24/7 | HTTPS | Bảo mật & Ghi chú |
|---|---|---|---|---|
| **Local + Cloudflare Quick/Named Tunnel** (Khuyên dùng) | **0 VND** | Khi máy bật | Có | Chỉ public `/mcp` kèm `MCP_ACCESS_TOKEN`; SQLite, `.env`, `secrets/` giữ hoàn toàn trên máy local |
| Free Cloud Hosting (Render/Fly/Railway Free) | 0 VND (giới hạn) | Không đảm bảo (idle sleep) | Có | Không giữ SQLite persistent ổn định trên tier free, không chạy được Ollama RTX 3050 |
| Google Apps Script (hỗ trợ sync Sheets) | 0 VND | Theo trigger | Có | Phù hợp đồng bộ phụ trợ trên Google Workspace |

## 2. Quy tắc bảo mật khi mở Tunnel
- **KHÔNG** mở công khai toàn bộ Backend nếu chưa đặt `MCP_ACCESS_TOKEN`.
- **KHÔNG** public file `data/htd_office.db`, `.env`, `secrets/`.
- Chạy cục bộ hằng ngày bằng [START_HTD_OFFICE.bat](file:///D:/HTD%20AGENT%20MARKETING/START_HTD_OFFICE.bat).
