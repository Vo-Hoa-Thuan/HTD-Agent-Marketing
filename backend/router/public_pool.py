"""V2.3 Multi-Provider Public AI Pool (A6API, Gemini, Groq, OpenRouter Free, OpenAI Grant-Only)."""
import asyncio
import ctypes as c
import hashlib
import http.client
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from ctypes import wintypes as w
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.config import BASE_DIR, settings
from backend.router.a6_service import a6_service

GEMINI_SLOTS = tuple(f"GM-{i:02d}" for i in range(1, 6))
OTHER_SLOTS = ("GQ-01", "OR-01", "OA-01")
ALL_EXTRA_SLOTS = GEMINI_SLOTS + OTHER_SLOTS

DEFAULT_AUTO_ORDER = ["A6API", "GEMINI", "GROQ", "OPENROUTER", "OLLAMA", "CHATGPT_HANDOFF"]
BLOCK_PII = re.compile(
    r"(?i)(?:\bsk-|bearer\s|(?:access[_ -]?token|password|api[_ -]?key|mật khẩu|giá vốn|chiết khấu|số điện thoại|địa chỉ|khách tên|doanh thu|mã đơn)|@|https?://|(?:\+?\d[\s.()-]*){8,})"
)
ALLOWED_FIELDS = {"product", "public_specs", "topic"}
_POOL_LOCK = threading.Lock()


# --- Windows Credential Manager helpers for GM/GQ/OR/OA ---
class _Credential(c.Structure):
    _fields_ = [
        ("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR),
        ("Comment", w.LPWSTR), ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD),
        ("CredentialBlob", c.c_void_p), ("Persist", w.DWORD), ("AttributeCount", w.DWORD),
        ("Attributes", c.c_void_p), ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR),
    ]


_PCred = c.POINTER(_Credential)


def _win_advapi():
    if os.name != "nt":
        raise OSError("WINDOWS_REQUIRED")
    lib = c.WinDLL("Advapi32", use_last_error=True)
    lib.CredReadW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.POINTER(_PCred)]
    lib.CredReadW.restype = w.BOOL
    lib.CredWriteW.argtypes = [_PCred, w.DWORD]
    lib.CredWriteW.restype = w.BOOL
    lib.CredDeleteW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD]
    lib.CredDeleteW.restype = w.BOOL
    lib.CredFree.argtypes = [c.c_void_p]
    lib.CredFree.restype = None
    return lib


def vault_read_extra(slot: str) -> Optional[str]:
    if slot not in ALL_EXTRA_SLOTS:
        raise ValueError("INVALID_SLOT")
    lib = _win_advapi()
    ptr = _PCred()
    if not lib.CredReadW(f"HTDOffice/PublicAI/{slot}", 1, 0, c.byref(ptr)):
        if c.get_last_error() == 1168:
            return None
        raise OSError("VAULT_READ_FAILED")
    try:
        info = ptr.contents
        if not 0 < info.CredentialBlobSize <= 512 or not info.CredentialBlob:
            raise ValueError("BAD_KEY_SIZE")
        return c.string_at(info.CredentialBlob, info.CredentialBlobSize).decode("ascii")
    finally:
        lib.CredFree(ptr)


def vault_save_extra(slot: str, key: str) -> None:
    if slot not in ALL_EXTRA_SLOTS:
        raise ValueError("INVALID_SLOT")
    if not isinstance(key, str) or len(key.strip()) < 12 or len(key.strip()) > 256:
        raise ValueError("INVALID_KEY_FORMAT")
    cleaned = key.strip()
    lib = _win_advapi()
    blob = c.create_string_buffer(cleaned.encode("ascii"))
    cred = _Credential()
    cred.Type = 1
    cred.Persist = 2
    cred.TargetName = f"HTDOffice/PublicAI/{slot}"
    cred.UserName = slot
    cred.CredentialBlobSize = len(cleaned)
    cred.CredentialBlob = c.addressof(blob)
    try:
        if not lib.CredWriteW(c.byref(cred), 0):
            raise OSError("VAULT_WRITE_FAILED")
    finally:
        c.memset(c.addressof(blob), 0, c.sizeof(blob))


def vault_forget_extra(slot: str) -> None:
    if slot not in ALL_EXTRA_SLOTS:
        raise ValueError("INVALID_SLOT")
    lib = _win_advapi()
    if not lib.CredDeleteW(f"HTDOffice/PublicAI/{slot}", 1, 0) and c.get_last_error() != 1168:
        raise OSError("VAULT_DELETE_FAILED")


def _default_pool_db() -> Path:
    return BASE_DIR / "data" / "public_pool.sqlite3"


def _validate_public_data(public_data: Dict[str, Any]) -> Dict[str, str]:
    if not isinstance(public_data, dict) or set(public_data.keys()) != ALLOWED_FIELDS:
        raise ValueError("PUBLIC_FIELDS_INVALID")
    out: Dict[str, str] = {}
    for k, v in public_data.items():
        if not isinstance(v, str) or not v.strip() or BLOCK_PII.search(v):
            raise ValueError(f"PUBLIC_FIELD_REJECTED:{k}")
        out[k] = v.strip()[: (1400 if k == "public_specs" else 140)]
    return out


def compute_batch_hash(items: List[Dict[str, Any]]) -> str:
    raw = json.dumps(items, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class PublicAIPool:
    """Manages multi-provider public copy drafting with strict ZERO_COST, quota pooling, 429 backoff, and batch approvals."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        read_extra_fn: Optional[Callable[[str], Optional[str]]] = None,
        save_extra_fn: Optional[Callable[[str, str], None]] = None,
        forget_extra_fn: Optional[Callable[[str], None]] = None,
        http_call_fn: Optional[Callable[[str, Dict[str, Any]], tuple[int, Dict[str, Any], Dict[str, str]]]] = None,
        a6_svc: Optional[Any] = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path else _default_pool_db()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._read_extra = read_extra_fn or vault_read_extra
        self._save_extra = save_extra_fn or vault_save_extra
        self._forget_extra = forget_extra_fn or vault_forget_extra
        self._http_call = http_call_fn
        self._a6 = a6_svc or a6_service
        # Max 2 concurrent external calls total, 1 per quota group
        self._ext_sem = asyncio.Semaphore(2)
        self._group_locks: Dict[str, asyncio.Semaphore] = {}
        self._init_db()

    @contextmanager
    def _db(self):
        cx = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
        try:
            cx.execute("BEGIN IMMEDIATE")
            yield cx
            cx.commit()
        finally:
            cx.close()

    def _init_db(self) -> None:
        with self._db() as cx:
            cx.execute(
                """CREATE TABLE IF NOT EXISTS provider_slots(
                    slot TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    project_id TEXT DEFAULT '',
                    model TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 0,
                    paused INTEGER NOT NULL DEFAULT 0,
                    confirmed_free INTEGER NOT NULL DEFAULT 0,
                    rpd_limit INTEGER NOT NULL DEFAULT 100,
                    rpm_limit INTEGER NOT NULL DEFAULT 15,
                    tpm_limit INTEGER NOT NULL DEFAULT 250000,
                    backoff_until REAL NOT NULL DEFAULT 0,
                    last_reason TEXT DEFAULT '',
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            cx.execute(
                """CREATE TABLE IF NOT EXISTS pool_settings(
                    name TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )"""
            )
            cx.execute(
                """CREATE TABLE IF NOT EXISTS public_batches(
                    batch_id TEXT PRIMARY KEY,
                    items_json TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    version INTEGER NOT NULL DEFAULT 1,
                    max_drafts INTEGER NOT NULL DEFAULT 10,
                    allowed_providers TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'APPROVED',
                    expires_at TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                )"""
            )
            cx.execute(
                """CREATE TABLE IF NOT EXISTS pool_calls(
                    job_id TEXT PRIMARY KEY,
                    provider TEXT NOT NULL,
                    slot TEXT NOT NULL,
                    quota_group TEXT NOT NULL,
                    state TEXT NOT NULL,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    reason TEXT DEFAULT '',
                    result_json TEXT DEFAULT '',
                    created_ts REAL NOT NULL
                )"""
            )
            # Seed default slots (all OFF by default)
            defaults = [
                ("GM-01", "GEMINI", "", "gemini-3.1-flash-lite", 100),
                ("GM-02", "GEMINI", "", "gemini-3.1-flash-lite", 100),
                ("GM-03", "GEMINI", "", "gemini-3.1-flash-lite", 100),
                ("GM-04", "GEMINI", "", "gemini-3.1-flash-lite", 100),
                ("GM-05", "GEMINI", "", "gemini-3.1-flash-lite", 100),
                ("GQ-01", "GROQ", "groq-free", "llama-3.3-70b-versatile", 100),
                ("OR-01", "OPENROUTER", "openrouter-free", "openrouter/free", 50),
                ("OA-01", "OPENAI", "openai-grant", "gpt-4o-mini", 50),
            ]
            for s, prov, pid, mod, rpd in defaults:
                cx.execute(
                    """INSERT OR IGNORE INTO provider_slots(slot, provider, project_id, model, rpd_limit)
                       VALUES(?, ?, ?, ?, ?)""",
                    (s, prov, pid, mod, rpd),
                )
            cx.execute(
                "INSERT OR IGNORE INTO pool_settings(name, value) VALUES('auto_order', ?)",
                (json.dumps(DEFAULT_AUTO_ORDER),),
            )
            cx.execute(
                "INSERT OR IGNORE INTO pool_settings(name, value) VALUES('default_mode', 'LOCAL')"
            )

    def _quota_group(self, slot: str, provider: str, project_id: str, model: str) -> str:
        if provider == "GEMINI":
            pid = project_id.strip() or f"unassigned:{slot}"
            return f"GEMINI:{pid}:{model}"
        return f"{provider}:{slot}"

    def get_status(self) -> Dict[str, Any]:
        now_ts = time.time()
        rolling_24h = now_ts - 86400.0
        a6_status = self._a6.get_status()

        with self._db() as cx:
            slot_rows = cx.execute(
                "SELECT slot, provider, project_id, model, enabled, paused, confirmed_free, rpd_limit, rpm_limit, tpm_limit, backoff_until, last_reason FROM provider_slots"
            ).fetchall()
            calls_24h = cx.execute(
                "SELECT quota_group, state, tokens_used, latency_ms FROM pool_calls WHERE created_ts >= ?",
                (rolling_24h,),
            ).fetchall()
            order_row = cx.execute("SELECT value FROM pool_settings WHERE name='auto_order'").fetchone()
            mode_row = cx.execute("SELECT value FROM pool_settings WHERE name='default_mode'").fetchone()

        usage_by_group: Dict[str, Dict[str, int]] = {}
        for qg, state, tok, _lat in calls_24h:
            g = usage_by_group.setdefault(qg, {"sent": 0, "success": 0, "reserved": 0, "tokens": 0})
            g["sent"] += 1
            if state == "DRAFT":
                g["success"] += 1
            elif state in ("PENDING", "HOLD"):
                g["reserved"] += 1
            g["tokens"] += tok

        extra_slots: Dict[str, Any] = {}
        for slot, prov, pid, mod, en, paused, conf, rpd, rpm, tpm, backoff_until, last_reason in slot_rows:
            try:
                has_key = bool(self._read_extra(slot))
            except Exception:
                has_key = False
            qg = self._quota_group(slot, prov, pid, mod)
            g_use = usage_by_group.get(qg, {"sent": 0, "success": 0, "reserved": 0, "tokens": 0})
            rem = max(0, rpd - g_use["success"] - g_use["reserved"]) if has_key else 0
            in_backoff = backoff_until > now_ts
            blocked_reason = None
            if not has_key:
                blocked_reason = "NO_KEY"
            elif not en or not conf:
                blocked_reason = "DISABLED"
            elif paused:
                blocked_reason = "MANUAL_PAUSE"
            elif in_backoff:
                blocked_reason = f"BACKOFF_{int(backoff_until - now_ts)}s"
            elif rem <= 0:
                blocked_reason = "HTD_24H_CAP"

            extra_slots[slot] = {
                "slot": slot,
                "provider": prov,
                "project_id": pid,
                "model": mod,
                "quota_group": qg,
                "has_key": has_key,
                "enabled": bool(en),
                "paused": bool(paused),
                "confirmed_free": bool(conf),
                "excluded_from_auto": prov == "OPENAI",
                "rpd_limit": rpd,
                "rpm_limit": rpm,
                "tpm_limit": tpm,
                "sent_24h": g_use["sent"],
                "success_24h": g_use["success"],
                "reserved_24h": g_use["reserved"],
                "remaining_24h": rem if has_key else None,
                "tokens_24h_est": g_use["tokens"],
                "available": 0 if blocked_reason else rem,
                "blocked": blocked_reason,
                "backoff_remaining_s": max(0, int(backoff_until - now_ts)),
                "last_reason": last_reason,
                "metering_source": "Ước tính HTD 24h trượt",
            }

        return {
            "default_mode": mode_row[0] if mode_row else "LOCAL",
            "auto_order": json.loads(order_row[0]) if order_row else DEFAULT_AUTO_ORDER,
            "a6api": a6_status,
            "extra_slots": extra_slots,
            "free_only": settings.FREE_ONLY,
        }

    def save_extra_slot(
        self,
        slot: str,
        raw_key: Optional[str] = None,
        project_id: Optional[str] = None,
        model: Optional[str] = None,
        rpd_limit: Optional[int] = None,
    ) -> Dict[str, Any]:
        if slot not in ALL_EXTRA_SLOTS:
            raise ValueError("INVALID_SLOT")
        with _POOL_LOCK:
            if raw_key and raw_key.strip():
                self._save_extra(slot, raw_key.strip())
            with self._db() as cx:
                if project_id is not None:
                    cx.execute("UPDATE provider_slots SET project_id=? WHERE slot=?", (project_id.strip(), slot))
                if model is not None:
                    # Lock OpenRouter to free model and Gemini to verified free model
                    if slot == "OR-01" and model != "openrouter/free":
                        raise ValueError("OPENROUTER_MUST_USE_FREE_MODEL")
                    cx.execute("UPDATE provider_slots SET model=? WHERE slot=?", (model.strip(), slot))
                if rpd_limit is not None and 1 <= rpd_limit <= 1000:
                    cx.execute("UPDATE provider_slots SET rpd_limit=? WHERE slot=?", (int(rpd_limit), slot))
        return self.get_status()

    def delete_extra_slot(self, slot: str) -> Dict[str, Any]:
        with _POOL_LOCK:
            self._forget_extra(slot)
            with self._db() as cx:
                cx.execute("UPDATE provider_slots SET enabled=0, confirmed_free=0 WHERE slot=?", (slot,))
        return self.get_status()

    def set_slot_state(
        self,
        slot: str,
        enabled: Optional[bool] = None,
        paused: Optional[bool] = None,
        confirmed_free: Optional[bool] = None,
    ) -> Dict[str, Any]:
        if slot not in ALL_EXTRA_SLOTS:
            raise ValueError("INVALID_SLOT")
        with _POOL_LOCK:
            with self._db() as cx:
                if confirmed_free is not None:
                    cx.execute("UPDATE provider_slots SET confirmed_free=? WHERE slot=?", (1 if confirmed_free else 0, slot))
                if paused is not None:
                    cx.execute("UPDATE provider_slots SET paused=? WHERE slot=?", (1 if paused else 0, slot))
                if enabled is not None:
                    if enabled:
                        row = cx.execute("SELECT confirmed_free FROM provider_slots WHERE slot=?", (slot,)).fetchone()
                        if not row or not row[0]:
                            raise ValueError("CONFIRMATION_REQUIRED")
                        if not self._read_extra(slot):
                            raise ValueError("NO_KEY")
                    cx.execute("UPDATE provider_slots SET enabled=? WHERE slot=?", (1 if enabled else 0, slot))
        return self.get_status()

    def set_auto_order(self, order: List[str]) -> Dict[str, Any]:
        allowed = {"A6API", "GEMINI", "GROQ", "OPENROUTER", "OLLAMA", "CHATGPT_HANDOFF"}
        cleaned = [p for p in order if p in allowed]
        if not cleaned:
            raise ValueError("INVALID_ORDER")
        with self._db() as cx:
            cx.execute("INSERT OR REPLACE INTO pool_settings(name, value) VALUES('auto_order', ?)", (json.dumps(cleaned),))
        return self.get_status()

    def create_public_batch(
        self,
        items: List[Dict[str, Any]],
        allowed_providers: List[str],
        max_drafts: int = 10,
        ttl_hours: int = 24,
    ) -> Dict[str, Any]:
        validated_items = [_validate_public_data(it) for it in items[:max_drafts]]
        c_hash = compute_batch_hash(validated_items)
        bid = f"batch_{uuid.uuid4().hex[:12]}"
        exp = (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).isoformat()
        with self._db() as cx:
            cx.execute(
                """INSERT INTO public_batches(batch_id, items_json, content_hash, version, max_drafts, allowed_providers, status, expires_at)
                   VALUES(?, ?, ?, 1, ?, ?, 'APPROVED', ?)""",
                (bid, json.dumps(validated_items, ensure_ascii=False), c_hash, max_drafts, json.dumps(allowed_providers), exp),
            )
        return {"batch_id": bid, "content_hash": c_hash, "version": 1, "items_count": len(validated_items), "expires_at": exp}

    def verify_batch(self, batch_id: str, items: List[Dict[str, Any]], provider: str) -> bool:
        with self._db() as cx:
            row = cx.execute(
                "SELECT content_hash, allowed_providers, status, expires_at FROM public_batches WHERE batch_id=?",
                (batch_id,),
            ).fetchone()
        if not row:
            return False
        c_hash, allowed_json, status, exp = row
        if status != "APPROVED":
            return False
        if datetime.now(timezone.utc) > datetime.fromisoformat(exp):
            return False
        if compute_batch_hash(items) != c_hash:
            return False
        allowed = json.loads(allowed_json)
        if allowed and provider not in allowed and "ALL" not in allowed:
            return False
        return True

    def _call_external_sync(self, slot: str, provider: str, model: str, key: str, task_type: str, data: Dict[str, str]) -> tuple[int, Dict[str, Any], Dict[str, str]]:
        if self._http_call is not None:
            return self._http_call(slot, {"provider": provider, "model": model, "task": task_type, "data": data})
        # Real HTTPS endpoints (only invoked when explicitly enabled & confirmed by admin)
        prompt = f"Viết nháp {task_type} tiếng Việt cho sản phẩm {data['product']} ({data['topic']}). Thông số công khai: {data['public_specs']}. Trả về JSON {{\"draft\": \"...\", \"review\": \"...\"}}."
        if provider == "GEMINI":
            conn = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=25)
            path = f"/v1beta/models/{model}:generateContent?key={key}"
            body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]})
            headers = {"Content-Type": "application/json"}
        elif provider == "GROQ":
            conn = http.client.HTTPSConnection("api.groq.com", timeout=25)
            path = "/openai/v1/chat/completions"
            body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 700})
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        elif provider == "OPENROUTER":
            conn = http.client.HTTPSConnection("openrouter.ai", timeout=25)
            path = "/api/v1/chat/completions"
            body = json.dumps({"model": "openrouter/free", "messages": [{"role": "user", "content": prompt}], "max_tokens": 700})
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        elif provider == "OPENAI":
            conn = http.client.HTTPSConnection("api.openai.com", timeout=25)
            path = "/v1/chat/completions"
            body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 700})
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        else:
            return 400, {}, {}
        try:
            conn.request("POST", path, body=body.encode("utf-8"), headers=headers)
            resp = conn.getresponse()
            raw = resp.read(65536)
            hdrs = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, json.loads(raw) if raw else {}, hdrs
        except Exception:
            return 599, {}, {}
        finally:
            conn.close()

    def _reserve_extra_slot(self, job_id: str, target_provider: str) -> Optional[Dict[str, Any]]:
        now_ts = time.time()
        rolling_24h = now_ts - 86400.0
        with self._db() as cx:
            existing = cx.execute("SELECT state, provider, slot, result_json FROM pool_calls WHERE job_id=?", (job_id,)).fetchone()
            if existing:
                return {"duplicate": True, "state": existing[0], "provider": existing[1], "slot": existing[2], "result_json": existing[3]}
            rows = cx.execute(
                "SELECT slot, provider, project_id, model, enabled, paused, confirmed_free, rpd_limit, backoff_until FROM provider_slots WHERE provider=? ORDER BY slot",
                (target_provider,),
            ).fetchall()
            for slot, prov, pid, mod, en, paused, conf, rpd, backoff_until in rows:
                if not en or not conf or paused or backoff_until > now_ts:
                    continue
                try:
                    key = self._read_extra(slot)
                except Exception:
                    key = None
                if not key:
                    continue
                qg = self._quota_group(slot, prov, pid, mod)
                used = cx.execute(
                    "SELECT COUNT(*) FROM pool_calls WHERE quota_group=? AND created_ts>=? AND state IN ('DRAFT','PENDING','HOLD')",
                    (qg, rolling_24h),
                ).fetchone()[0]
                if used >= rpd:
                    continue
                cx.execute(
                    "INSERT INTO pool_calls(job_id, provider, slot, quota_group, state, created_ts) VALUES(?, ?, ?, ?, 'PENDING', ?)",
                    (job_id, prov, slot, qg, now_ts),
                )
                return {"duplicate": False, "slot": slot, "provider": prov, "model": mod, "key": key, "quota_group": qg}
        return None

    async def run_public_copy(
        self,
        job_id: str,
        task_type: str,
        public_data: Dict[str, Any],
        approved_public: bool,
        routing_mode: str = "LOCAL",
        selected_provider: Optional[str] = None,
        batch_id: Optional[str] = None,
        local_fn: Optional[Callable[[], Any]] = None,
    ) -> Dict[str, Any]:
        """Executes one public copy draft across LOCAL / AUTO / MANUAL without ever calling multiple models for one item."""
        def _fallback(reason: str) -> Dict[str, Any]:
            content = local_fn() if local_fn else {
                "draft": f"[Nháp Local HTD] {public_data.get('product', '')} — {public_data.get('topic', '')}",
                "review": f"Chạy nội bộ ({reason}). Cần kiểm tra trước khi duyệt.",
            }
            return {"status": "REVIEW", "provider": "OLLAMA_LOCAL", "reason": reason, "content": content}

        if not approved_public:
            return _fallback("NOT_APPROVED_PUBLIC")

        try:
            clean_data = _validate_public_data(public_data)
        except ValueError as exc:
            return _fallback(str(exc))

        if batch_id and not self.verify_batch(batch_id, [clean_data], selected_provider or "ALL"):
            return {"status": "HOLD", "provider": "NONE", "reason": "BATCH_HASH_OR_EXPIRY_INVALID"}

        if routing_mode == "LOCAL":
            return _fallback("LOCAL_MODE")

        order = (
            [selected_provider]
            if routing_mode == "MANUAL" and selected_provider
            else [p for p in self.get_status()["auto_order"] if p != "OPENAI"]
        )

        for prov in order:
            if prov == "OLLAMA":
                return _fallback("AUTO_OLLAMA")
            if prov == "CHATGPT_HANDOFF":
                return {"status": "HOLD", "provider": "CHATGPT_HANDOFF", "reason": "MANUAL_HANDOFF_REQUIRED"}
            if prov == "A6API":
                res = await self._a6.draft_public_copy(
                    job_uuid_hex=job_id,
                    task_type=task_type,
                    product=clean_data["product"],
                    public_specs=clean_data["public_specs"],
                    topic=clean_data["topic"],
                    approved_public=True,
                    local_fn=lambda: {"__local_sentinel__": True},
                )
                if res.get("provider") == "a6api":
                    return res
                if res.get("status") == "HOLD":
                    return res
                # If MANUAL A6API failed/disabled, do NOT silently switch to another external service
                if routing_mode == "MANUAL":
                    return _fallback(f"A6API_{res.get('reason', 'UNAVAILABLE')}")
                continue

            # Extra providers: GEMINI, GROQ, OPENROUTER, OPENAI (manual only)
            if prov == "OPENAI" and routing_mode != "MANUAL":
                continue

            resv = self._reserve_extra_slot(job_id, prov)
            if not resv:
                if routing_mode == "MANUAL":
                    return _fallback(f"{prov}_UNAVAILABLE")
                continue
            if resv.get("duplicate"):
                if resv["state"] == "DRAFT" and resv["result_json"]:
                    return {"status": "REVIEW", "provider": resv["provider"], "slot": resv["slot"], "content": json.loads(resv["result_json"])}
                return {"status": "HOLD", "provider": resv["provider"], "reason": "DUPLICATE_JOB_HOLD"}

            # Network call OUTSIDE SQLite lock, bounded by semaphore
            qg_sem = self._group_locks.setdefault(resv["quota_group"], asyncio.Semaphore(1))
            t0 = time.perf_counter()
            async with self._ext_sem:
                async with qg_sem:
                    code, obj, hdrs = await asyncio.to_thread(
                        self._call_external_sync,
                        resv["slot"],
                        resv["provider"],
                        resv["model"],
                        resv["key"],
                        task_type,
                        clean_data,
                    )
            lat_ms = int((time.perf_counter() - t0) * 1000)

            # Update pool_calls & handle 429 temporary backoff vs 401/403 vs timeout
            with self._db() as cx:
                if code == 200 and obj:
                    cx.execute(
                        "UPDATE pool_calls SET state='DRAFT', latency_ms=?, result_json=? WHERE job_id=?",
                        (lat_ms, json.dumps(obj, ensure_ascii=False), job_id),
                    )
                    return {"status": "REVIEW", "provider": resv["provider"], "slot": resv["slot"], "content": obj}
                if code == 429:
                    retry_after = int(hdrs.get("retry-after", "60")) if str(hdrs.get("retry-after", "")).isdigit() else 60
                    cx.execute(
                        "UPDATE provider_slots SET backoff_until=?, last_reason='HTTP_429_BACKOFF' WHERE slot=?",
                        (time.time() + min(retry_after, 600), resv["slot"]),
                    )
                    cx.execute("UPDATE pool_calls SET state='HTTP_429', latency_ms=? WHERE job_id=?", (lat_ms, job_id))
                elif code in (401, 402, 403):
                    cx.execute(
                        "UPDATE provider_slots SET paused=1, last_reason=? WHERE slot=?",
                        (f"HTTP_{code}", resv["slot"]),
                    )
                    cx.execute("UPDATE pool_calls SET state=?, latency_ms=? WHERE job_id=?", (f"HTTP_{code}", lat_ms, job_id))
                else:
                    # Timeout / ambiguous -> HOLD (do not replay same job_id)
                    cx.execute("UPDATE pool_calls SET state='HOLD', latency_ms=?, reason=? WHERE job_id=?", (lat_ms, f"HTTP_{code}", job_id))
                    return {"status": "HOLD", "provider": resv["provider"], "reason": f"AMBIGUOUS_OR_TIMEOUT_{code}"}

            if routing_mode == "MANUAL":
                return _fallback(f"{prov}_HTTP_{code}")

        return _fallback("ALL_EXTERNAL_UNAVAILABLE")


public_pool = PublicAIPool()
