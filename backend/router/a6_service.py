"""HTD A6API Service Wrapper (Phase 2C, 2D, 2E) — Shared Sequential Pool A6-01..A6-10."""
import asyncio
import secrets
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from backend.config import settings
from htd_a6 import A6Office, vault
from htd_a6.bridge import draft_or_local

# Per-process CSRF token for local loopback admin actions (never hardcoded in React)
ADMIN_CSRF_TOKEN = secrets.token_urlsafe(24)
_WRITE_LOCK = threading.Lock()


class A6Service:
    """Thread-safe wrapper around A6Office + Windows Credential Manager vault."""

    def __init__(self, db_path: Optional[Path] = None, office_factory: Optional[Callable[[], A6Office]] = None) -> None:
        self._db_path = db_path
        self._office_factory = office_factory
        self._vault_save = vault.save
        self._vault_forget = vault.forget
        self._vault_read = vault.read

    def _office(self) -> A6Office:
        if self._office_factory is not None:
            return self._office_factory()
        return A6Office(db=self._db_path, _read=self._vault_read)

    def get_status(self) -> Dict[str, Any]:
        office = self._office()
        st = office.status()
        # Enrich with last_call_at and last_error per slot from calls table (never exposing key_ref!)
        last_meta: Dict[str, Dict[str, Any]] = {}
        try:
            cx = sqlite3.connect(office.db, timeout=3)
            rows = cx.execute(
                """SELECT slot, started, state FROM calls
                   WHERE bucket = ? ORDER BY rowid DESC""",
                (st["day_utc8"],),
            ).fetchall()
            cx.close()
            for slot, started, state in rows:
                if slot not in last_meta:
                    last_meta[slot] = {
                        "last_call_at": started,
                        "last_error": state if state not in ("DRAFT", "PROBE_OK", "PENDING") else None,
                    }
        except Exception:
            pass

        enriched_slots: Dict[str, Any] = {}
        for slot in vault.SLOTS:
            info = dict(st["by_slot"].get(slot, {}))
            meta = last_meta.get(slot, {})
            info["last_call_at"] = meta.get("last_call_at")
            info["last_error"] = meta.get("last_error")
            info["has_key"] = info.get("blocked") not in ("NO_KEY", "VAULT_ERROR")
            enriched_slots[slot] = info

        st["by_slot"] = enriched_slots
        st["free_only"] = settings.FREE_ONLY
        st["metering_note"] = "Ước tính theo lượt dùng trong HTD Office"
        st["reset_time_vn"] = "23:00 (Asia/Ho_Chi_Minh)"
        st["updated_at"] = datetime.now(timezone.utc).isoformat()
        return st

    def save_key(self, slot: str, raw_key: str) -> Dict[str, Any]:
        if slot not in vault.SLOTS:
            raise ValueError("INVALID_SLOT")
        cleaned = raw_key.strip()
        vault.check_key(cleaned)

        with _WRITE_LOCK:
            # Check duplicate against other slots before saving
            for s in vault.SLOTS:
                if s == slot:
                    continue
                try:
                    existing = self._vault_read(s)
                    if existing == cleaned:
                        raise ValueError(f"DUPLICATE_KEY:{s}")
                except ValueError:
                    raise
                except Exception:
                    pass
            self._vault_save(slot, cleaned)
        return {"ok": True, "slot": slot, "status": self.get_status()}

    def save_keys_batch(self, raw_keys: List[str]) -> Dict[str, Any]:
        cleaned = [k.strip() for k in raw_keys if isinstance(k, str) and k.strip()]
        if not cleaned:
            raise ValueError("EMPTY_BATCH")
        if len(cleaned) > 10:
            raise ValueError("BATCH_EXCEEDS_10")

        # Validate format & intra-batch duplicates first
        seen_batch = set()
        for idx, k in enumerate(cleaned, start=1):
            try:
                vault.check_key(k)
            except ValueError as exc:
                raise ValueError(f"LINE_{idx}:INVALID_KEY_FORMAT") from exc
            if k in seen_batch:
                raise ValueError(f"LINE_{idx}:DUPLICATE_IN_BATCH")
            seen_batch.add(k)

        with _WRITE_LOCK:
            # Find empty slots and existing keys
            empty_slots: List[str] = []
            existing_keys = set()
            for s in vault.SLOTS:
                try:
                    val = self._vault_read(s)
                except Exception:
                    val = None
                if val:
                    existing_keys.add(val)
                else:
                    empty_slots.append(s)

            for idx, k in enumerate(cleaned, start=1):
                if k in existing_keys:
                    raise ValueError(f"LINE_{idx}:DUPLICATE_WITH_EXISTING")

            if len(cleaned) > len(empty_slots):
                raise ValueError(f"NOT_ENOUGH_EMPTY_SLOTS:{len(empty_slots)}")

            saved_slots: List[str] = []
            try:
                for slot, k in zip(empty_slots, cleaned):
                    self._vault_save(slot, k)
                    saved_slots.append(slot)
            except Exception as exc:
                # Rollback newly created keys in this batch
                for s in saved_slots:
                    try:
                        self._vault_forget(s)
                    except Exception:
                        pass
                raise OSError(f"VAULT_BATCH_FAILED:{exc}") from exc

        return {"ok": True, "saved_slots": saved_slots, "status": self.get_status()}

    def delete_key(self, slot: str) -> Dict[str, Any]:
        if slot not in vault.SLOTS:
            raise ValueError("INVALID_SLOT")
        with _WRITE_LOCK:
            self._vault_forget(slot)
        return {"ok": True, "slot": slot, "status": self.get_status()}

    def set_paused(self, slot: str, paused: bool) -> Dict[str, Any]:
        with _WRITE_LOCK:
            self._office().set_paused(slot, paused)
        return {"ok": True, "slot": slot, "paused": paused, "status": self.get_status()}

    def set_enabled(self, enabled: bool, confirmed_free_shared: bool = False) -> Dict[str, Any]:
        if enabled:
            if not confirmed_free_shared:
                raise ValueError("CONFIRMATION_REQUIRED")
            st = self.get_status()
            if st["available"] <= 0:
                raise ValueError("NO_AVAILABLE_KEY")
        with _WRITE_LOCK:
            self._office().set_enabled(enabled)
        return {"ok": True, "enabled": enabled, "status": self.get_status()}

    def probe_slot(self, slot: str, confirmed: bool = False) -> Dict[str, Any]:
        if not confirmed:
            raise ValueError("CONFIRMATION_REQUIRED")
        res = self._office().probe_from_console(slot, confirmed=True)
        return {"probe_result": res, "status": self.get_status()}

    async def draft_public_copy(
        self,
        job_uuid_hex: Optional[str],
        task_type: str,
        product: str,
        public_specs: str,
        topic: str,
        approved_public: bool,
        local_fn: Callable[[], Any],
    ) -> Dict[str, Any]:
        """Runs htd_a6.bridge.draft_or_local in a worker thread so FastAPI event loop never blocks."""
        job_id = job_uuid_hex or uuid.uuid4().hex
        office = self._office()
        return await asyncio.to_thread(
            draft_or_local,
            job=job_id,
            task=task_type,
            public_data={"product": product, "public_specs": public_specs, "topic": topic},
            approved_public=approved_public,
            local=local_fn,
            office=office,
        )


a6_service = A6Service()
