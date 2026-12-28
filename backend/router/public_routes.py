"""V2.3 Public AI Pool Admin Routes (Loopback + Origin + CSRF Protected)."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel

from backend.config import settings
from backend.database import async_session_factory
from backend.models import AuditLog
from backend.router.a6_service import ADMIN_CSRF_TOKEN
from backend.router.public_pool import public_pool

router = APIRouter(prefix="/api/public-ai", tags=["public-ai"])


class ExtraSlotKeyInput(BaseModel):
    key: Optional[str] = None
    project_id: Optional[str] = None
    model: Optional[str] = None
    rpd_limit: Optional[int] = None


class ExtraSlotStateInput(BaseModel):
    enabled: Optional[bool] = None
    paused: Optional[bool] = None
    confirmed_free: Optional[bool] = None


class AutoOrderInput(BaseModel):
    order: List[str]


class PublicBatchInput(BaseModel):
    items: List[Dict[str, Any]]
    allowed_providers: List[str] = ["ALL"]
    max_drafts: int = 10


def _verify_admin(request: Request, csrf_header: Optional[str]) -> None:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="ADMIN_LOOPBACK_ONLY")
    origin = request.headers.get("origin")
    if origin and origin not in (
        f"http://127.0.0.1:{settings.FRONTEND_PORT}",
        f"http://localhost:{settings.FRONTEND_PORT}",
        f"http://127.0.0.1:{settings.APP_PORT}",
        f"http://localhost:{settings.APP_PORT}",
    ):
        raise HTTPException(status_code=403, detail="INVALID_ORIGIN")
    if csrf_header != ADMIN_CSRF_TOKEN:
        raise HTTPException(status_code=403, detail="INVALID_CSRF_TOKEN")


async def _audit(action: str, entity_id: str, details: Dict[str, Any]) -> None:
    async with async_session_factory() as session:
        session.add(AuditLog(actor="local_admin", action=action, entity_type="public_ai", entity_id=entity_id, details=details))
        await session.commit()


@router.get("/status")
async def get_public_ai_status(request: Request, response: Response) -> Dict[str, Any]:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="ADMIN_LOOPBACK_ONLY")
    response.headers["Cache-Control"] = "no-store"
    st = public_pool.get_status()
    st["csrf_token"] = ADMIN_CSRF_TOKEN
    return st


@router.put("/slots/{slot}")
async def update_extra_slot(
    slot: str,
    body: ExtraSlotKeyInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        st = public_pool.save_extra_slot(slot, raw_key=body.key, project_id=body.project_id, model=body.model, rpd_limit=body.rpd_limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _audit("PUBLIC_SLOT_SAVED", slot, {"project_id": body.project_id, "model": body.model})
    return {"ok": True, "status": st}


@router.post("/slots/{slot}/state")
async def toggle_extra_slot_state(
    slot: str,
    body: ExtraSlotStateInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        st = public_pool.set_slot_state(slot, enabled=body.enabled, paused=body.paused, confirmed_free=body.confirmed_free)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _audit("PUBLIC_SLOT_STATE", slot, body.model_dump())
    return {"ok": True, "status": st}


@router.delete("/slots/{slot}")
async def delete_extra_slot(
    slot: str,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        st = public_pool.delete_extra_slot(slot)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _audit("PUBLIC_SLOT_DELETED", slot, {"ok": True})
    return {"ok": True, "status": st}


@router.post("/order")
async def update_auto_order(
    body: AutoOrderInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        st = public_pool.set_auto_order(body.order)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "status": st}


@router.post("/batches")
async def create_public_batch_approval(
    body: PublicBatchInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        res = public_pool.create_public_batch(body.items, body.allowed_providers, max_drafts=body.max_drafts)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _audit("PUBLIC_BATCH_APPROVED", res["batch_id"], {"items_count": res["items_count"], "hash": res["content_hash"]})
    return res
