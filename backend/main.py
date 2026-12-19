"""HTD AI Marketing Office V1.0 — FastAPI Backend Entrypoint."""
import shutil
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

import psutil
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlmodel import select

from backend.config import BASE_DIR, settings
from backend.connectors.registry import refresh_all_connectors
from backend.data.htd_importer import (
    import_csv_snapshot,
    import_xlsx_snapshot,
    scan_htd_sources,
)
from backend.database import async_session_factory, init_db
from backend.engine.workflow_engine import (
    WORKFLOW_DEFINITIONS,
    workflow_engine,
    ws_manager,
)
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
    SocialPost,
    SyncLog,
    Task,
    TaskResult,
    TaskStatus,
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


app = FastAPI(
    title="HTD AI Marketing Office V1.0",
    version="1.0.0",
    lifespan=lifespan,
)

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


# --- Request Schemas ---
class GoalRequest(BaseModel):
    goal: str
    priority: str = "P1"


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


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "app": "HTD AI Marketing Office V1.0",
        "free_only": settings.FREE_ONLY,
        "paid_api_enabled": settings.PAID_API_ENABLED,
        "timezone": settings.TIMEZONE,
    }


@app.get("/api/system/resources")
async def system_resources() -> Dict[str, Any]:
    cpu_pct = psutil.cpu_percent(interval=0.1)
    vm = psutil.virtual_memory()
    disk_d = shutil.disk_usage("D:\\") if Path("D:\\").exists() else shutil.disk_usage(str(BASE_DIR))
    gpu = _read_gpu_stats()
    ollama = await model_router.check_ollama_health()

    async with async_session_factory() as session:
        usages = (await session.execute(select(ModelUsage))).scalars().all()
        total_cost_vnd = sum(u.cost_vnd for u in usages)
        total_tokens = sum(u.prompt_tokens + u.completion_tokens for u in usages)

    return {
        "cpu_percent": cpu_pct,
        "ram_used_gb": round(vm.used / (1024**3), 2),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_percent": vm.percent,
        "ssd_free_gb": round(disk_d.free / (1024**3), 2),
        "ssd_total_gb": round(disk_d.total / (1024**3), 2),
        **gpu,
        "ollama": ollama,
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
        approvals = (await session.execute(select(Approval))).scalars().all()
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

    return {
        "active_agents_count": active_agents,
        "total_agents_count": len(agents),
        "running_agents_count": running_agents,
        "tasks_running": sum(1 for t in tasks if t.status in (TaskStatus.RUNNING, TaskStatus.QUEUED)),
        "tasks_waiting_approval": sum(1 for a in approvals if a.status.value == "PENDING"),
        "tasks_completed": sum(1 for t in tasks if t.status == TaskStatus.COMPLETED),
        "tasks_error": sum(1 for t in tasks if t.status == TaskStatus.ERROR),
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
async def list_tasks() -> Dict[str, Any]:
    async with async_session_factory() as session:
        tasks = (await session.execute(select(Task).order_by(Task.created_at.desc()))).scalars().all()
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
async def submit_goal(req: GoalRequest) -> Dict[str, Any]:
    if not req.goal.strip():
        raise HTTPException(status_code=400, detail="Mục tiêu không được để trống")
    return await workflow_engine.submit_goal(req.goal, priority=req.priority)


@app.post("/api/workflows/{workflow_code}/run")
async def run_workflow(workflow_code: str) -> Dict[str, Any]:
    wf = WORKFLOW_DEFINITIONS.get(workflow_code)
    if not wf:
        raise HTTPException(status_code=404, detail="Không tìm thấy workflow")
    if workflow_code == "DAILY_MANAGEMENT_REPORT":
        rep = await workflow_engine.generate_daily_report()
        return {"workflow": workflow_code, "report": rep}
    return await workflow_engine.submit_goal(
        wf["goal"], priority=wf["priority"], workflow_code=workflow_code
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
async def list_approvals() -> Dict[str, Any]:
    async with async_session_factory() as session:
        rows = (await session.execute(select(Approval).order_by(Approval.created_at.desc()))).scalars().all()
    return {"approvals": [r.model_dump() for r in rows]}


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
    async with async_session_factory() as session:
        rows = (await session.execute(select(Connector))).scalars().all()
    return {"connectors": [r.model_dump() for r in rows]}


@app.post("/api/connectors/refresh")
async def refresh_connectors() -> Dict[str, Any]:
    items = await refresh_all_connectors()
    return {"connectors": items}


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


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await ws_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
