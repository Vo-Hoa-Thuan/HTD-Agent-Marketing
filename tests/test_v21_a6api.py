"""V2.1 A6API & Dashboard Backend Acceptance Tests (UI-01..UI-09, V21-01..V21-14)."""
import concurrent.futures
import json
import uuid
from pathlib import Path

import httpx
import pytest

from backend.database import init_db
from backend.main import app
from backend.router import a6_service as a6_mod
from htd_a6 import A6Office, vault


class FakeVault:
    def __init__(self) -> None:
        self.store = {}

    def read(self, slot):
        return self.store.get(slot)

    def save(self, slot, key):
        vault.check_key(key)
        self.store[slot] = key

    def forget(self, slot):
        self.store.pop(slot, None)


def _make_test_service(tmp_db: Path, fake_vault: FakeVault, post_fn=None):
    def _factory():
        return A6Office(db=tmp_db, _read=fake_vault.read, _post_fn=post_fn)

    svc = a6_mod.A6Service(db_path=tmp_db, office_factory=_factory)
    svc._vault_read = fake_vault.read
    svc._vault_save = fake_vault.save
    svc._vault_forget = fake_vault.forget
    return svc


@pytest.mark.asyncio
async def test_v21_a6api_10_slots_csrf_batch_and_no_secret_leak():
    await init_db()
    db_path = Path("data/pytest_a6_v21.db")
    if db_path.exists():
        db_path.unlink()
    fv = FakeVault()
    orig_svc = a6_mod.a6_service
    a6_mod.a6_service = _make_test_service(db_path, fv)
    import backend.main as main_mod
    main_mod.a6_service = a6_mod.a6_service

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testclient") as client:
            # UI-01: Empty state (0 keys -> cap 0)
            st0 = (await client.get("/api/a6api/status")).json()
            assert st0["key_count"] == 0 and st0["cap"] == 0 and st0["enabled"] is False
            csrf = st0["csrf_token"]

            # UI-07: Missing CSRF blocked (403)
            bad_csrf = await client.put("/api/a6api/keys/A6-01", json={"key": "sk-fakekey1234567890"})
            assert bad_csrf.status_code == 403

            # UI-02: Bad key format + 422 does not echo secret
            bad_fmt = await client.put(
                "/api/a6api/keys/A6-01",
                headers={"X-HTD-CSRF": csrf},
                json={"key": "bad-secret-value-123"},
            )
            assert bad_fmt.status_code == 400
            assert "bad-secret-value-123" not in bad_fmt.text

            val_422 = await client.put(
                "/api/a6api/keys/A6-01",
                headers={"X-HTD-CSRF": csrf},
                json={"wrong_field": "sk-secretShouldNotEcho99999"},
            )
            assert val_422.status_code == 422
            assert "sk-secretShouldNotEcho99999" not in val_422.text

            # UI-01: Save 1 key -> cap 100
            k1 = "sk-fakekey01_abcdefghijklmnop"
            r1 = await client.put("/api/a6api/keys/A6-01", headers={"X-HTD-CSRF": csrf}, json={"key": k1})
            assert r1.status_code == 200
            assert r1.json()["status"]["cap"] == 100
            assert k1 not in r1.text and "key_ref" not in r1.text

            # UI-02: Duplicate key rejected
            dup = await client.put("/api/a6api/keys/A6-02", headers={"X-HTD-CSRF": csrf}, json={"key": k1})
            assert dup.status_code == 400 and "DUPLICATE_KEY" in dup.text

            # UI-01: Batch save 8 more keys -> total 9 keys -> cap 900
            batch_8 = [f"sk-fakekey0{i}_abcdefghijklmnop" for i in range(2, 10)]
            rb8 = await client.post("/api/a6api/keys/batch", headers={"X-HTD-CSRF": csrf}, json={"keys": batch_8})
            assert rb8.status_code == 200
            assert rb8.json()["status"]["key_count"] == 9 and rb8.json()["status"]["cap"] == 900

            # Save 10th key -> cap 1000
            k10 = "sk-fakekey10_abcdefghijklmnop"
            r10 = await client.put("/api/a6api/keys/A6-10", headers={"X-HTD-CSRF": csrf}, json={"key": k10})
            assert r10.status_code == 200
            assert r10.json()["status"]["key_count"] == 10 and r10.json()["status"]["cap"] == 1000

            # UI-03: Pause A6-01 -> next_slot becomes A6-02
            p1 = await client.post("/api/a6api/keys/A6-01/pause", headers={"X-HTD-CSRF": csrf}, json={})
            assert p1.status_code == 200
            assert p1.json()["status"]["next_slot"] == "A6-02"
            assert p1.json()["status"]["by_slot"]["A6-01"]["available"] == 0

            # Resume A6-01 -> next_slot returns to A6-01
            res1 = await client.post("/api/a6api/keys/A6-01/resume", headers={"X-HTD-CSRF": csrf}, json={})
            assert res1.status_code == 200
            assert res1.json()["status"]["next_slot"] == "A6-01"

            # Delete A6-10 -> key_count 9, cap 900
            d10 = await client.delete("/api/a6api/keys/A6-10", headers={"X-HTD-CSRF": csrf})
            assert d10.status_code == 200
            assert d10.json()["status"]["key_count"] == 9 and d10.json()["status"]["cap"] == 900
    finally:
        a6_mod.a6_service = orig_svc
        main_mod.a6_service = orig_svc
        if db_path.exists():
            db_path.unlink()


def test_v21_concurrent_switch_and_403_fallback():
    db_path = Path("data/pytest_a6_race.db")
    if db_path.exists():
        db_path.unlink()
    fv = FakeVault()
    fv.save("A6-01", "sk-race01_abcdefghijklmnop")
    fv.save("A6-02", "sk-race02_abcdefghijklmnop")

    def fake_ok_post(_key, _payload):
        return 200, {
            "model": "gpt-6.2-sol",
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"draft": "Nháp HTD", "review": "OK"})}}],
            "usage": {"total_tokens": 120},
        }

    office = A6Office(db=db_path, _read=fv.read, _post_fn=fake_ok_post)
    office.set_enabled(True)
    # Pre-fill 99 successes on A6-01 so only 1 slot remains
    for _ in range(99):
        r = office.draft(uuid.uuid4().hex, "seo", {"product": "D15", "public_specs": "8GB", "topic": "Test"}, approved_public=True)
        assert r["status"] == "REVIEW" and r["slot"] == "A6-01"

    assert office.status()["by_slot"]["A6-01"]["remaining"] == 1

    # UI-05 / V21-05: 5 concurrent requests -> 1 on A6-01, 4 on A6-02
    def _worker(_i):
        return office.draft(uuid.uuid4().hex, "seo", {"product": "D15", "public_specs": "8GB", "topic": "Race"}, approved_public=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        results = list(ex.map(_worker, range(5)))

    slots_used = [r["slot"] for r in results]
    assert slots_used.count("A6-01") == 1
    assert slots_used.count("A6-02") == 4
    assert office.status()["by_slot"]["A6-01"]["remaining"] == 0
    assert office.status()["by_slot"]["A6-02"]["remaining"] == 96

    if db_path.exists():
        db_path.unlink()
