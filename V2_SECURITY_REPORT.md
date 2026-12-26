# V2.0 SECURITY & ZERO-COST REPORT

## 1. Bảo mật (`V2_SECURITY_REPORT.md`)
- `.env` và `secrets/` được chặn hoàn toàn trong `.gitignore`.
- Đã loại bỏ secret values khỏi `.env.example`; lịch sử Git (`c28b4de`) sạch, không chứa secret.
- Backend chỉ lắng nghe `127.0.0.1:8000`; endpoint `/mcp` hỗ trợ `Authorization: Bearer <MCP_ACCESS_TOKEN>` và không trả secret/token/password.
- Mọi thao tác ghi WordPress đi qua quy trình `AUDIT -> PROPOSAL -> PREVIEW -> APPROVAL (FAIL_CLOSED, content_hash) -> BACKUP -> APPLY -> VERIFY -> LOG`.

## 2. Chi phí (`V2_ZERO_COST_REPORT.md`)
- `FREE_ONLY = true`, `PAID_API_ENABLED = false`, `AUTO_BILLING_ENABLED = false`, `CLOUD_FALLBACK_ENABLED = false`.
- Tổng chi phí API ghi nhận trong `model_usage`: **`0.0 VND`**.
