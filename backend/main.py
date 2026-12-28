"""HTD AI Marketing Office V1.0 — FastAPI Backend Entrypoint."""
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

import psutil
from fastapi import FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlmodel import select

from backend.config import BASE_DIR, settings
from backend.connectors.google_oauth import (
    exchange_oauth_code,
    get_auth_config_status,
    get_oauth_authorization_url,
    sync_central_sheet_all_tabs,
    sync_ga4_readonly,
    sync_google_sheet_readonly,
    sync_gsc_readonly,
)
from backend.connectors.live_sync import sync_single_connector
from backend.connectors.registry import enrich_connectors_truth, refresh_all_connectors
from backend.connectors.wordpress_client import (
    cross_check_products_vs_master,
    sync_wordpress_public_readonly,
)
from backend.data.htd_importer import (
    import_csv_snapshot,
    import_xlsx_snapshot,
    scan_htd_sources,
)
from backend.database import async_session_factory, init_db
from backend.engine.approval_audit import audit_approvals
from backend.engine.workflow_engine import (
    WORKFLOW_DEFINITIONS,
    workflow_engine,
    ws_manager,
)
from backend.engine.v25_automation import get_business_performance, load_automation_schedules, update_automation_schedule
from backend.engine.v25_command_center import get_ai_resource_center, get_marketing_command_center
from backend.engine.v25_intelligence import analyze_seo_intelligence, analyze_social_intelligence, create_content_factory_item
from backend.engine.wp_action_engine import wp_apply_approved, wp_audit_batch, wp_create_preview_proposal, wp_rollback
from backend.mcp.htd_mcp_server import MCP_TOOLS, execute_mcp_tool
from backend.router.a6_service import ADMIN_CSRF_TOKEN, a6_service
from backend.router.public_routes import router as public_ai_router
from backend.models import (
    Agent,
    AgentRuntimeStatus,
    AgentStatus,
    Approval,
    AuditLog,
    Connector,
    DailyReport,
    ErrorLog,
    Keyword,
    ModelUsage,
    Product,
    SharedMemory,
    SocialPost,
    SyncLog,
    Task,
    TaskResult,
    TaskStatus,
    TokenMetric,
    WorkspaceAccount,
)
from backend.router.model_router import model_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    workflow_engine.start()
    try:
        await refresh_all_connectors()
    except Exception:
        pass
    yield
    await workflow_engine.stop()


APP_VERSION = "2.5.0"
APP_BUILD_TIME = "2026-12-27T20:50:00+07:00"

app = FastAPI(
    title="HTD AI Marketing Office V2.5",
    version=APP_VERSION,
    lifespan=lifespan,
)


@app.exception_handler(RequestValidationError)
async def _safe_validation_handler(_request: Request, exc: RequestValidationError):
    """Never echo raw secret inputs in 422 validation errors."""
    safe_errors = [{"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": safe_errors})

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        f"http://localhost:{settings.FRONTEND_PORT}",
        f"http://127.0.0.1:{settings.FRONTEND_PORT}",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(public_ai_router)


# --- Request Schemas ---
class GoalRequest(BaseModel):
    goal: str
    priority: str = "P1"
    routing_mode: str = "LOCAL"
    selected_provider: Optional[str] = None
    public_batch_id: Optional[str] = None
    public_items: Optional[list[Dict[str, Any]]] = None


class ApprovalDecisionRequest(BaseModel):
    approve: bool
    note: str = ""
    reviewer: str = "admin"


class SnapshotImportRequest(BaseModel):
    file_path: str
    source_type: str = "auto"


class ChatGPTHandoffRequest(BaseModel):
    task_title: str
    prompt: str
    context_summary: str = ""


def _read_gpu_stats() -> Dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            timeout=3,
            text=True,
        ).strip()
        if out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            return {
                "gpu_name": parts[0],
                "gpu_util_pct": float(parts[1]),
                "vram_used_mb": float(parts[2]),
                "vram_total_mb": float(parts[3]),
            }
    except Exception:
        pass
    return {"gpu_name": "N/A", "gpu_util_pct": 0.0, "vram_used_mb": 0.0, "vram_total_mb": 0.0}


class A6KeyInput(BaseModel):
    key: str


class A6BatchKeysInput(BaseModel):
    keys: list[str]


class A6EnabledInput(BaseModel):
    enabled: bool
    confirmed_free_shared: bool = False


class A6ProbeInput(BaseModel):
    confirmed: bool = False


def _verify_local_admin(request: Request, csrf_header: Optional[str]) -> None:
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


async def _audit_a6(action: str, slot: str, details: Dict[str, Any]) -> None:
    async with async_session_factory() as session:
        session.add(AuditLog(actor="local_admin", action=action, entity_type="a6api", entity_id=slot, details=details))
        await session.commit()
    await ws_manager.broadcast("a6api_status", {"action": action, "slot": slot})


@app.get("/api/a6api/status")
async def get_a6api_status(request: Request, response: Response) -> Dict[str, Any]:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=403, detail="ADMIN_LOOPBACK_ONLY")
    response.headers["Cache-Control"] = "no-store"
    st = a6_service.get_status()
    st["csrf_token"] = ADMIN_CSRF_TOKEN
    return st


@app.put("/api/a6api/keys/{slot}")
async def put_a6api_key(
    slot: str,
    body: A6KeyInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_local_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        res = a6_service.save_key(slot, body.key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    await _audit_a6("A6_KEY_SAVED", slot, {"ok": True})
    return res


@app.post("/api/a6api/keys/batch")
async def post_a6api_keys_batch(
    body: A6BatchKeysInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_local_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        res = a6_service.save_keys_batch(body.keys)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    await _audit_a6("A6_BATCH_SAVED", "batch", {"slots": res["saved_slots"]})
    return res


@app.delete("/api/a6api/keys/{slot}")
async def delete_a6api_key(
    slot: str,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_local_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        res = a6_service.delete_key(slot)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    await _audit_a6("A6_KEY_DELETED", slot, {"ok": True})
    return res


@app.post("/api/a6api/keys/{slot}/pause")
async def pause_a6api_key(
    slot: str,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_local_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        res = a6_service.set_paused(slot, True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _audit_a6("A6_KEY_PAUSED", slot, {"paused": True})
    return res


@app.post("/api/a6api/keys/{slot}/resume")
async def resume_a6api_key(
    slot: str,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_local_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        res = a6_service.set_paused(slot, False)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _audit_a6("A6_KEY_RESUMED", slot, {"paused": False})
    return res


@app.post("/api/a6api/keys/{slot}/probe")
async def probe_a6api_key(
    slot: str,
    body: A6ProbeInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_local_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        res = a6_service.probe_slot(slot, confirmed=body.confirmed)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _audit_a6("A6_KEY_PROBED", slot, {"result": res["probe_result"]})
    return res


@app.post("/api/a6api/enabled")
async def toggle_a6api_enabled(
    body: A6EnabledInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    _verify_local_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    try:
        res = a6_service.set_enabled(body.enabled, confirmed_free_shared=body.confirmed_free_shared)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _audit_a6("A6_ENABLED_CHANGED", "global", {"enabled": body.enabled})
    return res


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "app": "HTD AI Marketing Office V1.0",
        "free_only": settings.FREE_ONLY,
        "paid_api_enabled": settings.PAID_API_ENABLED,
        "timezone": settings.TIMEZONE,
    }


def _read_process_breakdown() -> Dict[str, float]:
    buckets = {"backend_python_mb": 0.0, "frontend_node_mb": 0.0, "ollama_mb": 0.0, "chrome_mb": 0.0}
    for proc in psutil.process_iter(["name", "memory_info"]):
        try:
            name = (proc.info["name"] or "").lower()
            rss_mb = (proc.info["memory_info"].rss if proc.info["memory_info"] else 0) / (1024 * 1024)
            if "ollama" in name:
                buckets["ollama_mb"] += rss_mb
            elif "chrome" in name:
                buckets["chrome_mb"] += rss_mb
            elif "node" in name:
                buckets["frontend_node_mb"] += rss_mb
            elif "python" in name:
                buckets["backend_python_mb"] += rss_mb
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return {k: round(v, 1) for k, v in buckets.items()}


@app.get("/api/system/resources")
async def system_resources() -> Dict[str, Any]:
    cpu_pct = psutil.cpu_percent(interval=0.1)
    vm = psutil.virtual_memory()
    disk_d = shutil.disk_usage("D:\\") if Path("D:\\").exists() else shutil.disk_usage(str(BASE_DIR))
    gpu = _read_gpu_stats()
    ollama = await model_router.check_ollama_health()
    proc_mem = _read_process_breakdown()

    async with async_session_factory() as session:
        usages = (await session.execute(select(ModelUsage))).scalars().all()
        total_cost_vnd = sum(u.cost_vnd for u in usages)
        total_tokens = sum(u.prompt_tokens + u.completion_tokens for u in usages)

    return {
        "cpu_percent": cpu_pct,
        "ram_used_gb": round(vm.used / (1024**3), 2),
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_percent": vm.percent,
        "ssd_free_gb": round(disk_d.free / (1024**3), 2),
        "ssd_total_gb": round(disk_d.total / (1024**3), 2),
        **gpu,
        "process_memory_mb": proc_mem,
        "ollama": ollama,
        "ollama_max_workers": settings.OLLAMA_MAX_WORKERS,
        "ollama_max_loaded_models": settings.OLLAMA_MAX_LOADED_MODELS,
        "ollama_num_ctx": settings.OLLAMA_NUM_CTX,
        "api_cost_vnd": total_cost_vnd,
        "total_tokens_local": total_tokens,
        "free_only": settings.FREE_ONLY,
    }


@app.get("/api/dashboard/overview")
async def dashboard_overview() -> Dict[str, Any]:
    async with async_session_factory() as session:
        agents = (await session.execute(select(Agent))).scalars().all()
        statuses = (await session.execute(select(AgentStatus))).scalars().all()
        tasks = (await session.execute(select(Task))).scalars().all()
        apr_audit = await audit_approvals(session, include_qa=False)
        last_sync = (
            await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(1))
        ).scalars().first()
        prods_count = len((await session.execute(select(Product))).scalars().all())
        kws_count = len((await session.execute(select(Keyword))).scalars().all())

    status_map = {s.agent_id: s for s in statuses}
    active_agents = sum(1 for a in agents if a.is_mvp_active)
    running_agents = sum(
        1 for s in statuses if s.status in (AgentRuntimeStatus.RUNNING, AgentRuntimeStatus.REVIEWING)
    )
    non_qa_tasks = [t for t in tasks if not t.is_qa_test]

    return {
        "app_version": APP_VERSION,
        "build_time": APP_BUILD_TIME,
        "active_agents_count": active_agents,
        "total_agents_count": len(agents),
        "running_agents_count": running_agents,
        "tasks_running": sum(1 for t in non_qa_tasks if t.status in (TaskStatus.RUNNING, TaskStatus.QUEUED)),
        "tasks_waiting_approval": apr_audit["review_candidates_count"],
        "tasks_completed": sum(1 for t in non_qa_tasks if t.status == TaskStatus.COMPLETED),
        "tasks_error": sum(1 for t in non_qa_tasks if t.status == TaskStatus.ERROR),
        "approval_audit": {
            "raw_pending": apr_audit["raw_pending"],
            "review_candidates_count": apr_audit["review_candidates_count"],
            "unique_candidate_tasks": apr_audit["unique_candidate_tasks"],
            "excluded_reasons": apr_audit["excluded_reasons"],
            "buckets": apr_audit["buckets"],
            "orphan_waiting_tasks": apr_audit["orphan_waiting_tasks"],
            "oldest_candidate_age_hours": apr_audit["oldest_candidate_age_hours"],
            "oldest_non_qa_age_hours": apr_audit["oldest_non_qa_age_hours"],
            "top5_priorities": apr_audit["top5_priorities"],
        },
        "products_count": prods_count,
        "keywords_count": kws_count,
        "last_sync_at": last_sync.created_at.isoformat() if last_sync else None,
        "last_sync_mode": last_sync.sync_mode if last_sync else "Chưa có dữ liệu",
        "agents": [
            {
                **a.model_dump(exclude={"system_prompt"}),
                "runtime": status_map[a.id].model_dump() if a.id in status_map else None,
            }
            for a in agents
        ],
    }


@app.get("/api/agents")
async def list_agents() -> Dict[str, Any]:
    async with async_session_factory() as session:
        agents = (await session.execute(select(Agent))).scalars().all()
        statuses = (await session.execute(select(AgentStatus))).scalars().all()
    st_map = {s.agent_id: s.model_dump() for s in statuses}
    return {
        "agents": [
            {**a.model_dump(exclude={"system_prompt"}), "runtime": st_map.get(a.id)}
            for a in agents
        ]
    }


@app.post("/api/agents/{agent_id}/toggle")
async def toggle_agent(agent_id: str) -> Dict[str, Any]:
    async with async_session_factory() as session:
        agent = await session.get(Agent, agent_id)
        if not agent:
            raise HTTPException(status_code=404, detail="Không tìm thấy Agent")
        agent.is_mvp_active = not agent.is_mvp_active
        st = await session.get(AgentStatus, agent_id)
        if st:
            st.status = AgentRuntimeStatus.IDLE if agent.is_mvp_active else AgentRuntimeStatus.OFFLINE
            session.add(st)
        session.add(agent)
        await session.commit()
        return {"agent_id": agent_id, "is_mvp_active": agent.is_mvp_active}


@app.get("/api/tasks")
async def list_tasks(include_qa: bool = True) -> Dict[str, Any]:
    async with async_session_factory() as session:
        stmt = select(Task).order_by(Task.created_at.desc())
        if not include_qa:
            stmt = stmt.where(Task.is_qa_test == False)  # noqa: E712
        tasks = (await session.execute(stmt)).scalars().all()
        results = (await session.execute(select(TaskResult))).scalars().all()
    res_by_task: Dict[str, list] = {}
    for r in results:
        res_by_task.setdefault(r.task_id, []).append(r.model_dump())
    return {
        "tasks": [
            {**t.model_dump(), "results": res_by_task.get(t.id, [])}
            for t in tasks
        ]
    }


@app.post("/api/tasks/goal")
async def submit_goal(req: GoalRequest, is_qa_test: bool = False) -> Dict[str, Any]:
    if not req.goal.strip():
        raise HTTPException(status_code=400, detail="Mục tiêu không được để trống")
    return await workflow_engine.submit_goal(
        req.goal,
        priority=req.priority,
        is_qa_test=is_qa_test,
        routing_mode=req.routing_mode,
        selected_provider=req.selected_provider,
        public_batch_id=req.public_batch_id,
        public_items=req.public_items,
    )


class WorkflowRunRequest(BaseModel):
    routing_mode: str = "LOCAL"
    selected_provider: Optional[str] = None
    public_batch_id: Optional[str] = None
    public_items: Optional[list[Dict[str, Any]]] = None


@app.post("/api/workflows/{workflow_code}/run")
async def run_workflow(
    workflow_code: str,
    is_qa_test: bool = False,
    body: Optional[WorkflowRunRequest] = None,
) -> Dict[str, Any]:
    wf = WORKFLOW_DEFINITIONS.get(workflow_code)
    if not wf:
        raise HTTPException(status_code=404, detail="Không tìm thấy workflow")
    if workflow_code == "DAILY_MANAGEMENT_REPORT":
        rep = await workflow_engine.generate_daily_report()
        return {"workflow": workflow_code, "report": rep}
    req_body = body or WorkflowRunRequest()
    return await workflow_engine.submit_goal(
        wf["goal"],
        priority=wf["priority"],
        workflow_code=workflow_code,
        is_qa_test=is_qa_test,
        routing_mode=req_body.routing_mode,
        selected_provider=req_body.selected_provider,
        public_batch_id=req_body.public_batch_id,
        public_items=req_body.public_items,
    )


@app.get("/api/workflows")
async def list_workflows() -> Dict[str, Any]:
    return {"workflows": WORKFLOW_DEFINITIONS}


@app.post("/api/tasks/{task_id}/cancel")
async def cancel_task(task_id: str) -> Dict[str, Any]:
    ok = await workflow_engine.cancel_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Không tìm thấy task")
    return {"task_id": task_id, "status": "CANCELLED"}


@app.post("/api/tasks/recover")
async def recover_tasks() -> Dict[str, Any]:
    count = await workflow_engine.recover_errored_tasks()
    return {"recovered_tasks": count}


@app.get("/api/approvals")
async def list_approvals(include_qa: bool = False, bucket: Optional[str] = None) -> Dict[str, Any]:
    async with async_session_factory() as session:
        return await audit_approvals(session, include_qa=include_qa, bucket_filter=bucket)


@app.post("/api/approvals/{approval_id}/decide")
async def decide_approval(approval_id: str, req: ApprovalDecisionRequest) -> Dict[str, Any]:
    res = await workflow_engine.decide_approval(
        approval_id, approve=req.approve, reviewer=req.reviewer, note=req.note
    )
    if "error" in res:
        raise HTTPException(status_code=400, detail=res["error"])
    return res


@app.get("/api/connectors")
async def get_connectors() -> Dict[str, Any]:
    extra_with_key = 0
    extra_active = 0
    try:
        from backend.router.public_pool import public_pool
        ps = public_pool.get_status()
        for k, v in (ps.get("extra_slots") or {}).items():
            if k.startswith("GM-"):
                if v.get("has_key"):
                    extra_with_key += 1
                if v.get("has_key") and v.get("enabled") and v.get("confirmed_free"):
                    extra_active += 1
    except Exception:
        pass
    async with async_session_factory() as session:
        rows = (await session.execute(select(Connector))).scalars().all()
        sync_logs = (await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(200))).scalars().all()
    return {"connectors": enrich_connectors_truth(rows, sync_logs, extra_gemini_active=extra_active, extra_gemini_with_key=extra_with_key)}


@app.post("/api/connectors/refresh")
async def refresh_connectors() -> Dict[str, Any]:
    items = await refresh_all_connectors()
    return {"connectors": items}


@app.post("/api/connectors/{connector_id}/save-key")
async def save_connector_key(
    connector_id: str,
    body: A6KeyInput,
    request: Request,
    response: Response,
    x_htd_csrf: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    """Saves a connector API key/token into Windows Credential Manager (never DB/.env/response)."""
    _verify_local_admin(request, x_htd_csrf)
    response.headers["Cache-Control"] = "no-store"
    allowed = {"youtube_data", "facebook_graph", "woocommerce", "openseo", "windsor", "tiktok", "shopee"}
    if connector_id not in allowed:
        raise HTTPException(status_code=400, detail="UNSUPPORTED_CONNECTOR_KEY")
    raw = body.key.strip()
    if len(raw) < 8 or len(raw) > 512:
        raise HTTPException(status_code=400, detail="INVALID_KEY_LENGTH")

    import ctypes as c
    from ctypes import wintypes as w

    class _Cred(c.Structure):
        _fields_ = [
            ("Flags", w.DWORD), ("Type", w.DWORD), ("TargetName", w.LPWSTR),
            ("Comment", w.LPWSTR), ("LastWritten", w.FILETIME), ("CredentialBlobSize", w.DWORD),
            ("CredentialBlob", c.c_void_p), ("Persist", w.DWORD), ("AttributeCount", w.DWORD),
            ("Attributes", c.c_void_p), ("TargetAlias", w.LPWSTR), ("UserName", w.LPWSTR),
        ]

    lib = c.WinDLL("Advapi32", use_last_error=True)
    lib.CredWriteW.argtypes = [c.POINTER(_Cred), w.DWORD]
    lib.CredWriteW.restype = w.BOOL
    blob = c.create_string_buffer(raw.encode("utf-8"))
    cred = _Cred(Type=1, Persist=2, TargetName=f"HTDOffice/Connectors/{connector_id}", UserName=connector_id, CredentialBlobSize=len(raw.encode("utf-8")), CredentialBlob=c.addressof(blob))
    try:
        if not lib.CredWriteW(c.byref(cred), 0):
            raise HTTPException(status_code=500, detail="VAULT_WRITE_FAILED")
    finally:
        c.memset(c.addressof(blob), 0, c.sizeof(blob))

    async with async_session_factory() as session:
        conn = await session.get(Connector, connector_id)
        if conn:
            conn.status = "READ_ONLY"
            conn.last_error = None
            conn.config_notes = "Đã lưu khóa an toàn trong Windows Credential Manager (READ_ONLY)"
            session.add(conn)
        session.add(AuditLog(actor="local_admin", action="CONNECTOR_KEY_SAVED", entity_type="connector", entity_id=connector_id, details={"ok": True}))
        await session.commit()
    return {"ok": True, "connector_id": connector_id, "status": "READ_ONLY"}


@app.get("/api/connectors/google/status")
async def google_auth_status() -> Dict[str, Any]:
    return get_auth_config_status()


@app.get("/api/connectors/google/oauth-url")
async def google_oauth_url() -> Dict[str, Any]:
    return get_oauth_authorization_url()


@app.get("/api/connectors/google/callback")
async def google_oauth_callback(code: str) -> Dict[str, Any]:
    return await exchange_oauth_code(code)


@app.post("/api/connectors/google/sync")
async def google_sheet_sync(spreadsheet_id: str, range_name: str = "A1:Z200") -> Dict[str, Any]:
    return await sync_google_sheet_readonly(spreadsheet_id, range_name)


@app.post("/api/connectors/gsc/sync")
async def gsc_sync(site_url: str = "https://htd.net.vn/", days: int = 28) -> Dict[str, Any]:
    return await sync_gsc_readonly(site_url=site_url, days=days)


@app.post("/api/connectors/ga4/sync")
async def ga4_sync(property_id: str) -> Dict[str, Any]:
    return await sync_ga4_readonly(property_id=property_id)


@app.post("/api/connectors/wordpress/sync")
async def wordpress_sync(per_page: int = 20) -> Dict[str, Any]:
    return await sync_wordpress_public_readonly(per_page=per_page)


@app.get("/api/connectors/wordpress/crosscheck")
async def wordpress_crosscheck() -> Dict[str, Any]:
    return await cross_check_products_vs_master()


@app.post("/api/connectors/google/central-sync")
async def google_central_sync() -> Dict[str, Any]:
    return await sync_central_sheet_all_tabs()


# --- Phase 06: WordPress Action Engine ---
@app.get("/api/wp/audit")
async def api_wp_audit(limit: int = 20) -> Dict[str, Any]:
    return await wp_audit_batch(limit=limit)


@app.post("/api/wp/preview")
async def api_wp_preview(post_id: int, changes: Dict[str, Any], account_id: str = "admin") -> Dict[str, Any]:
    return await wp_create_preview_proposal(post_id=post_id, changes=changes, account_id=account_id)


@app.post("/api/wp/apply/{approval_id}")
async def api_wp_apply(approval_id: str, account_id: str = "admin") -> Dict[str, Any]:
    return await wp_apply_approved(approval_id=approval_id, account_id=account_id)


@app.post("/api/wp/rollback/{approval_id}")
async def api_wp_rollback(approval_id: str, account_id: str = "admin") -> Dict[str, Any]:
    return await wp_rollback(approval_id=approval_id, account_id=account_id)


# --- Phase 01 & 05: Universal Shared Workspace & Token Metrics ---
@app.get("/api/workspace/overview")
async def workspace_overview() -> Dict[str, Any]:
    async with async_session_factory() as session:
        accounts = (await session.execute(select(WorkspaceAccount))).scalars().all()
        memories = (await session.execute(select(SharedMemory).order_by(SharedMemory.created_at.desc()).limit(20))).scalars().all()
        metrics = (await session.execute(select(TokenMetric).order_by(TokenMetric.created_at.desc()).limit(50))).scalars().all()
    return {
        "accounts": [a.model_dump() for a in accounts],
        "memories": [m.model_dump() for m in memories],
        "token_metrics_summary": {
            "total_calls": len(metrics),
            "total_bytes": sum(m.response_bytes for m in metrics),
            "total_estimated_tokens": sum(m.estimated_tokens for m in metrics),
            "cache_hits": sum(1 for m in metrics if m.cache_hit),
        },
    }


# --- Phase 04: HTD Master MCP Server (JSON-RPC 2.0 Streamable HTTP) ---
@app.get("/mcp/info")
async def mcp_info() -> Dict[str, Any]:
    return {
        "name": "htd-master-mcp",
        "version": "2.0.0",
        "protocol": "MCP JSON-RPC 2.0",
        "tools_count": len(MCP_TOOLS),
        "auth_configured": bool(settings.MCP_ACCESS_TOKEN),
        "tools": [t["name"] for t in MCP_TOOLS],
    }


@app.post("/mcp")
async def mcp_endpoint(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_htd_account: Optional[str] = Header(default="chatgpt_shared"),
) -> Dict[str, Any]:
    if settings.MCP_ACCESS_TOKEN:
        expected = f"Bearer {settings.MCP_ACCESS_TOKEN}"
        if authorization != expected:
            raise HTTPException(status_code=401, detail="Unauthorized MCP token")

    body = await request.json()
    rpc_id = body.get("id")
    method = body.get("method", "")
    params = body.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "htd-master-mcp", "version": "2.0.0"},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rpc_id, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        exec_res = await execute_mcp_tool(tool_name, tool_args, account_id=x_htd_account or "chatgpt_shared")
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "result": {
                "content": [{"type": "text", "text": __import__("json").dumps(exec_res["result"], ensure_ascii=False, default=str)}],
                "_meta": exec_res["meta"],
            },
        }

    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


@app.get("/api/data/manifest")
async def get_data_manifest() -> Dict[str, Any]:
    return {"manifest": scan_htd_sources()}


@app.get("/api/data/overview")
async def get_data_overview() -> Dict[str, Any]:
    async with async_session_factory() as session:
        products = (await session.execute(select(Product).limit(100))).scalars().all()
        keywords = (await session.execute(select(Keyword).limit(100))).scalars().all()
        socials = (await session.execute(select(SocialPost).limit(100))).scalars().all()
        sync_logs = (await session.execute(select(SyncLog).order_by(SyncLog.id.desc()).limit(20))).scalars().all()
    return {
        "products": [p.model_dump() for p in products],
        "keywords": [k.model_dump() for k in keywords],
        "social_posts": [s.model_dump() for s in socials],
        "sync_logs": [l.model_dump() for l in sync_logs],
    }


@app.post("/api/data/import-snapshot")
async def import_snapshot(req: SnapshotImportRequest) -> Dict[str, Any]:
    p = Path(req.file_path)
    if not p.exists() or not p.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy file snapshot")
    if p.suffix.lower() == ".csv":
        return await import_csv_snapshot(p, source_type=req.source_type)
    if p.suffix.lower() == ".xlsx":
        return await import_xlsx_snapshot(p)
    raise HTTPException(status_code=400, detail="Chỉ hỗ trợ .csv hoặc .xlsx")


@app.post("/api/router/chatgpt-handoff")
async def chatgpt_handoff(req: ChatGPTHandoffRequest) -> Dict[str, Any]:
    return model_router.build_chatgpt_manual_handoff(
        req.task_title, req.prompt, req.context_summary
    )


@app.get("/api/reports")
async def list_reports() -> Dict[str, Any]:
    async with async_session_factory() as session:
        reps = (await session.execute(select(DailyReport).order_by(DailyReport.created_at.desc()))).scalars().all()
        audits = (await session.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(50))).scalars().all()
        errors = (await session.execute(select(ErrorLog).order_by(ErrorLog.id.desc()).limit(50))).scalars().all()
    return {
        "daily_reports": [r.model_dump() for r in reps],
        "audit_logs": [a.model_dump() for a in audits],
        "error_logs": [e.model_dump() for e in errors],
    }


@app.post("/api/reports/daily")
async def create_daily_report() -> Dict[str, Any]:
    return await workflow_engine.generate_daily_report()


@app.get("/api/settings")
async def get_settings() -> Dict[str, Any]:
    return {
        "free_only": settings.FREE_ONLY,
        "paid_api_enabled": settings.PAID_API_ENABLED,
        "auto_billing_enabled": settings.AUTO_BILLING_ENABLED,
        "cloud_fallback_enabled": settings.CLOUD_FALLBACK_ENABLED,
        "ollama_base_url": settings.OLLAMA_BASE_URL,
        "ollama_primary_model": settings.OLLAMA_PRIMARY_MODEL,
        "ollama_num_ctx": settings.OLLAMA_NUM_CTX,
        "ollama_max_workers": settings.OLLAMA_MAX_WORKERS,
        "google_sheets_mode": settings.GOOGLE_SHEETS_MODE,
        "timezone": settings.TIMEZONE,
        "currency": settings.CURRENCY,
    }


class ContentFactoryRequest(BaseModel):
    product_query: str = "D10 Pro"
    format_type: str = "FACEBOOK"
    topic: str = ""
    create_approval: bool = True
    idempotency_key: Optional[str] = None
    use_ollama: bool = False


class AutomationUpdateRequest(BaseModel):
    enabled: Optional[bool] = None
    time: Optional[str] = None


@app.post("/api/connectors/{connector_id}/sync")
async def sync_connector_endpoint(connector_id: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return await sync_single_connector(connector_id, body or {})


@app.get("/api/ai/resource-center")
async def ai_resource_center_endpoint() -> Dict[str, Any]:
    async with async_session_factory() as session:
        return await get_ai_resource_center(session)


@app.get("/api/command-center")
async def command_center_endpoint() -> Dict[str, Any]:
    async with async_session_factory() as session:
        return await get_marketing_command_center(session)


@app.get("/api/intelligence/seo")
async def seo_intelligence_endpoint() -> Dict[str, Any]:
    async with async_session_factory() as session:
        return await analyze_seo_intelligence(session)


@app.post("/api/content-factory/create")
async def content_factory_create_endpoint(req: ContentFactoryRequest) -> Dict[str, Any]:
    async with async_session_factory() as session:
        return await create_content_factory_item(
            session,
            product_query=req.product_query,
            format_type=req.format_type,
            topic=req.topic,
            create_approval=req.create_approval,
            idempotency_key=req.idempotency_key,
            use_ollama=req.use_ollama,
        )


@app.get("/api/intelligence/social")
async def social_intelligence_endpoint() -> Dict[str, Any]:
    async with async_session_factory() as session:
        return await analyze_social_intelligence(session)


@app.get("/api/automation/schedules")
async def automation_schedules_endpoint() -> Dict[str, Any]:
    return {"schedules": load_automation_schedules()}


@app.post("/api/automation/schedules/{schedule_id}")
async def automation_schedule_update_endpoint(schedule_id: str, req: AutomationUpdateRequest) -> Dict[str, Any]:
    return {"schedules": update_automation_schedule(schedule_id, enabled=req.enabled, time_hhmm=req.time)}


@app.get("/api/performance/business")
async def business_performance_endpoint() -> Dict[str, Any]:
    async with async_session_factory() as session:
        return await get_business_performance(session)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
