"""Workflow Engine for HTD AI Marketing Office V1.0.
Flow: USER -> DIRECTOR -> TASK DECOMPOSITION -> SPECIALIST AGENTS -> REVIEW -> HUMAN APPROVAL (FAIL_CLOSED) -> REPORT.
"""
import asyncio
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from fastapi import WebSocket
from pydantic import BaseModel, Field
from sqlmodel import select

from backend.config import settings
from backend.database import async_session_factory, search_kb_fts
from backend.models import (
    Agent,
    AgentRuntimeStatus,
    AgentStatus,
    Approval,
    ApprovalStatus,
    AuditLog,
    DailyReport,
    ErrorLog,
    Keyword,
    KnowledgeBase,
    Product,
    SocialPost,
    Task,
    TaskDependency,
    TaskPriority,
    TaskResult,
    TaskStatus,
)
from backend.engine.marketing_workflows import (
    build_verified_fact_pack,
    generate_v24_daily_report,
    run_deterministic_workflow_check,
)
from backend.router.model_router import ModelRouterError, model_router


class WebSocketManager:
    """Broadcasts real-time agent & task state to connected 3D Agent Hive clients."""

    def __init__(self) -> None:
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)

    async def broadcast(self, event_type: str, payload: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        message = {"type": event_type, "payload": payload, "ts": datetime.now(timezone.utc).isoformat()}
        for ws in list(self.active_connections):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active_connections.discard(ws)


ws_manager = WebSocketManager()


class DecomposedSubtask(BaseModel):
    agent_id: str = Field(description="agent_02_website_seo | agent_03_content_seo | agent_04_social_media | agent_05_growth")
    title: str
    description: str
    priority: str = "P1"
    requires_approval: bool = False


class DirectorPlanSchema(BaseModel):
    analysis_vi: str
    subtasks: List[DecomposedSubtask]


class SpecialistOutputSchema(BaseModel):
    summary_vi: str
    action_items: List[str]
    needs_human_approval: bool = False
    approval_action_type: str = "NONE"


WORKFLOW_DEFINITIONS = {
    "DAILY_SEO_AUDIT": {
        "name": "Kiểm toán SEO hàng ngày",
        "goal": "Phân tích dữ liệu Website SEO hiện có (htd.net.vn), kiểm tra cơ hội tăng trưởng impressions, clicks, CTR, position cho Android Box ô tô và Camera hành trình ô tô, và đề xuất danh sách công việc ưu tiên.",
        "priority": "P0",
    },
    "CONTENT_OPPORTUNITY": {
        "name": "Cơ hội Content & Từ khóa",
        "goal": "Kiểm tra từ khóa và bài viết hiện có, phát hiện nguy cơ keyword cannibalization, phân loại NEW / UPDATE / HOLD và đề xuất Content Brief cho sản phẩm ưu tiên HTD.",
        "priority": "P1",
    },
    "SOCIAL_SEO": {
        "name": "Tối ưu Social SEO đa kênh",
        "goal": "Phân tích dữ liệu video YouTube và bài đăng hiện có, đề xuất title, caption, hashtag chuẩn Social SEO kèm link danh mục htd.net.vn và lịch sản xuất nội dung (chờ duyệt, không tự đăng).",
        "priority": "P1",
    },
    "COMPETITOR_GAP": {
        "name": "Phân tích khoảng cách đối thủ",
        "goal": "Phân tích khoảng cách SEO với đối thủ trong mảng Android Box ô tô và Camera hành trình ô tô, xác định từ khóa/nội dung còn thiếu và cơ hội backlink chất lượng (không bịa volume/KD).",
        "priority": "P1",
    },
    "DAILY_MANAGEMENT_REPORT": {
        "name": "Báo cáo điều hành cuối ngày (17:15)",
        "goal": "Tổng hợp kết quả công việc đã hoàn thành, đề xuất chờ duyệt và các hạng mục chưa thực hiện trong ngày bằng tiếng Việt ngắn gọn cho Ban Giám Đốc HTD.",
        "priority": "P0",
    },
}


class WorkflowEngine:
    """Manages task queue, agent execution, checkpoints, and FAIL_CLOSED approvals."""

    def __init__(self) -> None:
        self._cancel_flags: Dict[str, asyncio.Event] = {}
        self._pause_flags: Set[str] = set()
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._worker_task: Optional[asyncio.Task] = None

    def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._queue_loop())
        if not hasattr(self, "_daily_task") or self._daily_task is None or self._daily_task.done():
            self._daily_task = asyncio.create_task(self._daily_1715_loop())

    async def stop(self) -> None:
        for t in (self._worker_task, getattr(self, "_daily_task", None)):
            if t and not t.done():
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass

    async def _daily_1715_loop(self) -> None:
        """Automatic Daily Management Report scheduler at 17:15 Asia/Ho_Chi_Minh (atomic claim + enabled guard)."""
        from backend.engine.v25_automation import claim_schedule_run, finish_schedule_run
        vn_tz = timezone(timedelta(hours=7))
        while True:
            try:
                now_vn = datetime.now(vn_tz)
                if now_vn.hour == 17 and now_vn.minute == 15:
                    today_str = now_vn.strftime("%Y-%m-%d")
                    if claim_schedule_run("mgmt_report", today_str, scope="daily_report"):
                        try:
                            await self.generate_daily_report()
                            finish_schedule_run("mgmt_report", today_str, success=True, scope="daily_report")
                        except Exception:
                            finish_schedule_run("mgmt_report", today_str, success=False, scope="daily_report")
                            raise
                await asyncio.sleep(50.0)
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(60.0)

    async def _set_agent_status(
        self,
        agent_id: str,
        status: AgentRuntimeStatus,
        task_id: Optional[str] = None,
        task_title: Optional[str] = None,
        progress_pct: int = 0,
        data_source: Optional[str] = None,
        last_result_summary: Optional[str] = None,
    ) -> None:
        async with async_session_factory() as session:
            st = await session.get(AgentStatus, agent_id)
            if not st:
                st = AgentStatus(agent_id=agent_id)
            st.status = status
            st.current_task_id = task_id
            st.current_task_title = task_title
            st.progress_pct = progress_pct
            if data_source is not None:
                st.data_source = data_source
            if last_result_summary is not None:
                st.last_result_summary = last_result_summary
            st.updated_at = datetime.now(timezone.utc)
            session.add(st)
            await session.commit()

        await ws_manager.broadcast(
            "agent_status",
            {
                "agent_id": agent_id,
                "status": status.value,
                "task_id": task_id,
                "task_title": task_title,
                "progress_pct": progress_pct,
                "data_source": data_source,
            },
        )

    async def _build_htd_context(self, query_text: str = "") -> str:
        """Shared Agent Memory: retrieves top-K FTS5 HTD data + recent cross-agent results + pending approvals."""
        kb_hits = await search_kb_fts(query_text or "HTD Android Box Camera", limit=5)
        async with async_session_factory() as session:
            prods = (await session.execute(select(Product).order_by(Product.priority_rank).limit(8))).scalars().all()
            kws = (await session.execute(select(Keyword).limit(10))).scalars().all()
            socials = (await session.execute(select(SocialPost).limit(6))).scalars().all()
            recent_results = (
                await session.execute(select(TaskResult).order_by(TaskResult.created_at.desc()).limit(4))
            ).scalars().all()
            pending_aprs = (
                await session.execute(select(Approval).where(Approval.status == ApprovalStatus.PENDING).limit(5))
            ).scalars().all()

        lines = ["=== BỘ NHỚ CHUNG HTD VIỆT NAM (SHARED AGENT MEMORY · FTS5) ==="]
        for kb in kb_hits:
            lines.append(f"- [{kb['source_name']}] {kb['topic']}: {kb['content'][:320]}")
        if recent_results:
            lines.append("Kết quả gần đây của các Agent khác (tránh trùng lặp):")
            for r in recent_results:
                lines.append(f"  * [{r.agent_id}] {r.summary_vi[:140]}")
        if pending_aprs:
            lines.append(f"Đề xuất đang chờ duyệt ({len(pending_aprs)}):")
            for a in pending_aprs:
                lines.append(f"  * [{a.action_type}] {a.payload_summary[:100]}")

        if prods:
            lines.append(f"Sản phẩm đã import ({len(prods)} mẫu):")
            for p in prods:
                price_str = f"{p.price_vnd:,} VND" if p.price_vnd else "Chưa có dữ liệu giá"
                lines.append(f"  * {p.name} | Danh mục: {p.category} | Giá: {price_str} | Nguồn: {p.source_name}")
        else:
            lines.append("Sản phẩm MASTER PRODUCT: Chưa có dữ liệu import (chỉ có 5 danh mục gốc: Android Box ô tô, Camera hành trình ô tô, Bơm lốp và kích bình, Phụ kiện VinFast, Cảm biến áp suất lốp).")

        if kws:
            lines.append(f"Từ khóa đã import ({len(kws)} mẫu):")
            for k in kws:
                vol = str(k.volume) if k.volume is not None else "Chưa có dữ liệu"
                lines.append(f"  * {k.keyword} | Volume: {vol} | Nguồn: {k.source_name}")
        else:
            lines.append("Từ khóa SEO: Chưa có dữ liệu import.")

        if socials:
            lines.append(f"Social/YouTube đã import ({len(socials)} mẫu):")
            for s in socials:
                lines.append(f"  * [{s.platform}] {s.title} (Views: {s.views if s.views is not None else 'Chưa có'})")
        else:
            lines.append("Social/YouTube: Chưa có dữ liệu import.")

        lines.append("LƯU Ý BẮT BUỘC: Không bịa đặt giá bán, thông số kỹ thuật, volume từ khóa, KD hoặc thứ hạng nếu dữ liệu ghi 'Chưa có dữ liệu'.")
        return "\n".join(lines)

    async def submit_goal(
        self,
        goal_text: str,
        priority: str = "P1",
        workflow_code: Optional[str] = None,
        run_async: bool = True,
        is_qa_test: bool = False,
        routing_mode: str = "LOCAL",
        selected_provider: Optional[str] = None,
        public_batch_id: Optional[str] = None,
        public_items: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Director receives user goal, prevents duplicates, decomposes into specialist tasks."""
        dedup_hash = hashlib.sha256(f"{workflow_code or 'GOAL'}:{goal_text.strip()}".encode("utf-8")).hexdigest()[:24]
        parent_id = f"task_{uuid.uuid4().hex[:12]}"
        routing_meta = {
            "routing_mode": routing_mode,
            "selected_provider": selected_provider,
            "public_batch_id": public_batch_id,
            "public_items": public_items or [],
        }

        async with async_session_factory() as session:
            # Duplicate prevention for active tasks
            existing = (
                await session.execute(
                    select(Task).where(
                        Task.dedup_hash == dedup_hash,
                        Task.status.in_([TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.REVIEWING]),
                    )
                )
            ).scalars().first()
            if existing:
                return {"duplicate": True, "task_id": existing.id, "message": "Nhiệm vụ tương tự đang trong hàng đợi hoặc đang chạy."}

            parent_task = Task(
                id=parent_id,
                workflow_code=workflow_code,
                title=WORKFLOW_DEFINITIONS.get(workflow_code, {}).get("name", goal_text[:80]),
                description=goal_text,
                assigned_agent_id="agent_01_director",
                priority=TaskPriority(priority) if priority in ("P0", "P1", "P2") else TaskPriority.P1,
                status=TaskStatus.QUEUED,
                is_qa_test=is_qa_test,
                dedup_hash=dedup_hash,
                checkpoint_data=routing_meta,
            )
            session.add(parent_task)
            session.add(
                AuditLog(
                    actor="user",
                    action="SUBMIT_GOAL",
                    entity_type="task",
                    entity_id=parent_id,
                    details={"goal": goal_text, "workflow_code": workflow_code},
                )
            )
            await session.commit()

        await self._queue.put(parent_id)
        if not run_async:
            # Wait briefly or let caller poll
            pass
        return {"duplicate": False, "task_id": parent_id, "status": "QUEUED"}

    async def _queue_loop(self) -> None:
        while True:
            task_id = await self._queue.get()
            try:
                await self._execute_task(task_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                async with async_session_factory() as session:
                    session.add(ErrorLog(component="workflow_engine", message=str(exc), task_id=task_id))
                    await session.commit()
            finally:
                self._queue.task_done()

    async def _execute_task(self, task_id: str) -> None:
        if task_id in self._pause_flags:
            return

        async with async_session_factory() as session:
            task = await session.get(Task, task_id)
            if not task or task.status in (TaskStatus.CANCELLED, TaskStatus.COMPLETED):
                return
            agent = await session.get(Agent, task.assigned_agent_id)
            if not agent:
                return

            # Check dependencies
            deps = (
                await session.execute(
                    select(TaskDependency).where(TaskDependency.task_id == task_id)
                )
            ).scalars().all()
            for d in deps:
                dep_task = await session.get(Task, d.depends_on_task_id)
                if dep_task and dep_task.status != TaskStatus.COMPLETED:
                    # Re-queue slightly later
                    await asyncio.sleep(1.0)
                    await self._queue.put(task_id)
                    return

            # Save checkpoint before running (preserve routing metadata)
            task.status = TaskStatus.RUNNING
            task.checkpoint_data = {
                **(task.checkpoint_data or {}),
                "step": "before_llm",
                "saved_at": datetime.now(timezone.utc).isoformat(),
            }
            task.updated_at = datetime.now(timezone.utc)
            session.add(task)
            await session.commit()

        cancel_ev = asyncio.Event()
        self._cancel_flags[task_id] = cancel_ev

        await self._set_agent_status(
            agent.id,
            AgentRuntimeStatus.RUNNING,
            task_id=task.id,
            task_title=task.title,
            progress_pct=25,
            data_source="SQLite + HTD Knowledge Base",
        )

        context_text = await self._build_htd_context(f"{task.title} {task.description}")

        try:
            if agent.id == "agent_01_director":
                await self._run_director_task(task, agent, context_text, cancel_ev)
            else:
                await self._run_specialist_task(task, agent, context_text, cancel_ev)
        except ModelRouterError as exc:
            async with async_session_factory() as session:
                t = await session.get(Task, task_id)
                if t:
                    t.status = TaskStatus.ERROR
                    t.checkpoint_data = {"step": "ollama_failed", "error": str(exc), "recoverable": True}
                    t.updated_at = datetime.now(timezone.utc)
                    session.add(t)
                    await session.commit()
            await self._set_agent_status(
                agent.id,
                AgentRuntimeStatus.ERROR,
                task_id=task_id,
                task_title=task.title,
                progress_pct=0,
                last_result_summary=f"Lỗi AI Engine: {exc}",
            )
        except asyncio.CancelledError:
            async with async_session_factory() as session:
                t = await session.get(Task, task_id)
                if t:
                    t.status = TaskStatus.CANCELLED
                    t.updated_at = datetime.now(timezone.utc)
                    session.add(t)
                    await session.commit()
            await self._set_agent_status(agent.id, AgentRuntimeStatus.IDLE)
        finally:
            self._cancel_flags.pop(task_id, None)

    async def _run_director_task(
        self, task: Task, agent: Agent, context_text: str, cancel_ev: asyncio.Event
    ) -> None:
        prompt = (
            f"{context_text}\n\n"
            f"YÊU CẦU TỪ NGƯỜI DÙNG:\n{task.description}\n\n"
            "Hãy phân tích yêu cầu và chia thành 4 nhiệm vụ cụ thể cho 4 trưởng bộ phận:\n"
            "- agent_02_website_seo (Website SEO)\n"
            "- agent_03_content_seo (Content & Từ khóa)\n"
            "- agent_04_social_media (Social Media: Facebook, YouTube, TikTok)\n"
            "- agent_05_growth (Growth & Đối thủ)\n"
            "Trả về JSON đúng schema: "
            '{"analysis_vi": "...", "subtasks": [{"agent_id": "...", "title": "...", "description": "...", "priority": "P0|P1|P2", "requires_approval": true|false}]}'
        )
        try:
            res = await model_router.generate_ollama(
                prompt=prompt,
                system_prompt=agent.system_prompt,
                agent_id=agent.id,
                task_id=task.id,
                json_schema=DirectorPlanSchema,
                cancel_event=cancel_ev,
            )
            plan = res["structured"]
            model_used = res["model"]
        except ModelRouterError:
            # Structured Python fallback when Ollama is offline/unavailable
            model_used = "python_template_fallback"
            plan = {
                "analysis_vi": f"[Mẫu Python] Phân rã nhiệm vụ cho {task.workflow_code or 'GOAL'} (Ollama đang ngoại tuyến).",
                "subtasks": [
                    {"agent_id": "agent_02_website_seo", "title": "Rà soát Website SEO htd.net.vn", "description": task.description, "priority": "P0", "requires_approval": True},
                    {"agent_id": "agent_03_content_seo", "title": "Kiểm tra từ khóa & Content Master", "description": task.description, "priority": "P1", "requires_approval": True},
                    {"agent_id": "agent_04_social_media", "title": "Soạn nháp Social SEO đa kênh", "description": task.description, "priority": "P1", "requires_approval": True},
                    {"agent_id": "agent_05_growth", "title": "Đối chiếu khoảng cách đối thủ", "description": task.description, "priority": "P1", "requires_approval": True},
                ],
            }

        subtask_ids: List[str] = []
        parent_cp = task.checkpoint_data or {}

        async with async_session_factory() as session:
            session.add(
                TaskResult(
                    id=f"res_{uuid.uuid4().hex[:12]}",
                    task_id=task.id,
                    agent_id=agent.id,
                    model_used=model_used,
                    summary_vi=plan["analysis_vi"],
                    structured_output=plan,
                    data_sources_used={"sources": ["HTD Knowledge Base", "SQLite"]},
                )
            )
            valid_agents = {
                "agent_02_website_seo",
                "agent_03_content_seo",
                "agent_04_social_media",
                "agent_05_growth",
            }
            for sub in plan.get("subtasks", []):
                aid = sub["agent_id"] if sub["agent_id"] in valid_agents else "agent_03_content_seo"
                sid = f"task_{uuid.uuid4().hex[:12]}"
                subtask_ids.append(sid)
                session.add(
                    Task(
                        id=sid,
                        parent_task_id=task.id,
                        workflow_code=task.workflow_code,
                        title=sub["title"][:120],
                        description=sub["description"],
                        assigned_agent_id=aid,
                        priority=TaskPriority(sub["priority"]) if sub.get("priority") in ("P0", "P1", "P2") else TaskPriority.P1,
                        status=TaskStatus.QUEUED,
                        is_qa_test=task.is_qa_test,
                        requires_approval=bool(sub.get("requires_approval", False)),
                        checkpoint_data={
                            "routing_mode": parent_cp.get("routing_mode", "LOCAL"),
                            "selected_provider": parent_cp.get("selected_provider"),
                            "public_batch_id": parent_cp.get("public_batch_id"),
                            "public_items": parent_cp.get("public_items") or [],
                            "a6_job_uuid_hex": uuid.uuid4().hex,
                        },
                    )
                )

            t = await session.get(Task, task.id)
            if t:
                t.status = TaskStatus.COMPLETED
                t.checkpoint_data = {**parent_cp, "step": "decomposed", "subtasks": subtask_ids}
                t.updated_at = datetime.now(timezone.utc)
                session.add(t)
            await session.commit()

        await self._set_agent_status(
            agent.id,
            AgentRuntimeStatus.COMPLETED,
            task_id=task.id,
            task_title=task.title,
            progress_pct=100,
            last_result_summary=plan["analysis_vi"][:200],
        )
        for sid in subtask_ids:
            await self._queue.put(sid)

    async def _run_specialist_task(
        self, task: Task, agent: Agent, context_text: str, cancel_ev: asyncio.Event
    ) -> None:
        cp = task.checkpoint_data or {}
        routing_mode = cp.get("routing_mode", "LOCAL")
        selected_provider = cp.get("selected_provider")
        public_batch_id = cp.get("public_batch_id")
        public_items = cp.get("public_items") or []

        async with async_session_factory() as session:
            fact_pack = await build_verified_fact_pack(session, f"{task.title} {task.description}")
            wf_evidence = await run_deterministic_workflow_check(
                session, task.workflow_code or "GOAL", fact_pack, task.description
            )

        # Route approved public copy tasks through PublicAIPool when routing_mode != LOCAL
        if routing_mode != "LOCAL" and public_batch_id and public_items and agent.id in ("agent_03_content_seo", "agent_04_social_media"):
            from backend.router.public_pool import public_pool
            drafts_out = []
            providers_used = set()
            task_kind = "facebook" if agent.id == "agent_04_social_media" else "seo"
            for idx, item in enumerate(public_items):
                job_id = hashlib.md5(f"{task.id}:{idx}:{cp.get('a6_job_uuid_hex', '')}".encode("utf-8")).hexdigest()
                r = await public_pool.run_public_copy(
                    job_id=job_id,
                    task_type=task_kind,
                    public_data=item,
                    approved_public=True,
                    routing_mode=routing_mode,
                    selected_provider=selected_provider,
                    batch_id=public_batch_id,
                )
                providers_used.add(r.get("provider", "OLLAMA_LOCAL"))
                drafts_out.append({"item": item.get("product"), "result": r})

            model_used = ",".join(sorted(providers_used))
            out = {
                "summary_vi": f"Đã xử lý {len(drafts_out)} bản nháp công khai qua nguồn: {model_used}.",
                "action_items": [f"{d['item']}: {d['result'].get('status')} ({d['result'].get('provider')})" for d in drafts_out],
                "drafts": drafts_out,
                "needs_human_approval": True,
                "approval_action_type": "SOCIAL_POST" if agent.id == "agent_04_social_media" else "WP_PUBLISH",
            }
        else:
            prompt = (
                f"{context_text}\n\n"
                f"NHIỆM VỤ ĐƯỢC GIAO:\nTiêu đề: {task.title}\nChi tiết: {task.description}\n\n"
                "Hãy thực hiện phân tích và đề xuất hành động cụ thể bằng tiếng Việt. "
                "Nếu đề xuất có tác động đến website production, Google Sheets sản xuất hoặc đăng bài Social, "
                "đặt needs_human_approval = true và approval_action_type tương ứng (WP_PUBLISH / SHEETS_WRITE / SOCIAL_POST).\n"
                'Trả về JSON đúng schema: {"summary_vi": "...", "action_items": ["..."], "needs_human_approval": true|false, "approval_action_type": "..."}'
            )
            try:
                res = await model_router.generate_ollama(
                    prompt=prompt,
                    system_prompt=agent.system_prompt,
                    agent_id=agent.id,
                    task_id=task.id,
                    json_schema=SpecialistOutputSchema,
                    cancel_event=cancel_ev,
                )
                out = res["structured"]
                model_used = res["model"]
            except ModelRouterError as exc:
                model_used = "python_template_fallback"
                out = {
                    "summary_vi": f"[Mẫu Python] Chờ xử lý thủ công hoặc kiểm tra Ollama ({exc}). Nhiệm vụ: {task.title}.",
                    "action_items": ["Kiểm tra lại kết nối Ollama hoặc bàn giao ChatGPT."],
                    "needs_human_approval": True,
                    "approval_action_type": "REVIEW_REQUIRED",
                }

            out["workflow_evidence"] = wf_evidence

        needs_approval = bool(task.requires_approval or out.get("needs_human_approval"))

        async with async_session_factory() as session:
            session.add(
                TaskResult(
                    id=f"res_{uuid.uuid4().hex[:12]}",
                    task_id=task.id,
                    agent_id=agent.id,
                    model_used=model_used,
                    summary_vi=out["summary_vi"],
                    structured_output=out,
                    data_sources_used={"sources": ["HTD Knowledge Base", "SQLite"], "routing_mode": routing_mode},
                )
            )
            t = await session.get(Task, task.id)
            if t:
                if needs_approval:
                    t.status = TaskStatus.WAITING_APPROVAL
                    t.approval_status = ApprovalStatus.PENDING.value
                    session.add(
                        Approval(
                            id=f"apr_{uuid.uuid4().hex[:12]}",
                            task_id=t.id,
                            requested_by_agent=agent.id,
                            action_type=out.get("approval_action_type") or "REVIEW_REQUIRED",
                            payload_summary=out["summary_vi"][:300],
                            payload_data=out,
                            status=ApprovalStatus.PENDING,
                            is_qa_test=t.is_qa_test,
                            expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
                        )
                    )
                else:
                    t.status = TaskStatus.COMPLETED
                t.checkpoint_data = {"step": "finished"}
                t.updated_at = datetime.now(timezone.utc)
                session.add(t)
            await session.commit()

        await self._set_agent_status(
            agent.id,
            AgentRuntimeStatus.WAITING_APPROVAL if needs_approval else AgentRuntimeStatus.COMPLETED,
            task_id=task.id,
            task_title=task.title,
            progress_pct=100 if not needs_approval else 90,
            last_result_summary=out["summary_vi"][:200],
        )

    async def decide_approval(
        self,
        approval_id: str,
        approve: bool,
        reviewer: str = "admin",
        note: str = "",
        expected_hash: Optional[str] = None,
    ) -> Dict[str, Any]:
        """FAIL_CLOSED approval gate: checks expiry and content_hash integrity before approving."""
        import json as _json
        async with async_session_factory() as session:
            apr = await session.get(Approval, approval_id)
            if not apr:
                return {"error": "Không tìm thấy yêu cầu phê duyệt."}
            if apr.status != ApprovalStatus.PENDING:
                return {"error": f"Yêu cầu đã ở trạng thái {apr.status.value}."}
            if apr.expires_at and datetime.now(timezone.utc) > apr.expires_at.replace(tzinfo=timezone.utc):
                apr.status = ApprovalStatus.EXPIRED
                session.add(apr)
                await session.commit()
                return {"error": "FAIL_CLOSED: Yêu cầu phê duyệt đã hết hạn, không thực thi."}
            pdata = apr.payload_data or {}
            if approve and pdata.get("content_hash") and "draft" in pdata:
                cur_hash = hashlib.sha256(_json.dumps(pdata["draft"], sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
                if cur_hash != pdata.get("content_hash") or (expected_hash and expected_hash != cur_hash):
                    return {"error": "CONTENT_HASH_MISMATCH: Nội dung đã bị chỉnh sửa sau khi tạo hash, từ chối duyệt."}

            apr.status = ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED
            apr.reviewed_by = reviewer
            apr.review_note = note
            apr.reviewed_at = datetime.now(timezone.utc)
            session.add(apr)

            t = await session.get(Task, apr.task_id)
            if t:
                t.approval_status = apr.status.value
                t.status = TaskStatus.COMPLETED if approve else TaskStatus.REJECTED
                t.updated_at = datetime.now(timezone.utc)
                session.add(t)

            session.add(
                AuditLog(
                    actor=reviewer,
                    action="APPROVAL_APPROVED" if approve else "APPROVAL_REJECTED",
                    entity_type="approval",
                    entity_id=approval_id,
                    details={"task_id": apr.task_id, "note": note},
                )
            )
            await session.commit()

        await self._set_agent_status(
            apr.requested_by_agent,
            AgentRuntimeStatus.COMPLETED if approve else AgentRuntimeStatus.IDLE,
            task_id=apr.task_id,
            progress_pct=100 if approve else 0,
        )
        return {"id": approval_id, "status": apr.status.value, "task_id": apr.task_id}

    async def recover_errored_tasks(self) -> int:
        """Re-queues tasks that failed due to temporary AI engine outage."""
        requeued = 0
        async with async_session_factory() as session:
            tasks = (
                await session.execute(select(Task).where(Task.status == TaskStatus.ERROR))
            ).scalars().all()
            for t in tasks:
                if t.retry_count < t.max_retries:
                    t.retry_count += 1
                    t.status = TaskStatus.QUEUED
                    t.updated_at = datetime.now(timezone.utc)
                    session.add(t)
                    await self._queue.put(t.id)
                    requeued += 1
            await session.commit()
        return requeued

    async def cancel_task(self, task_id: str) -> bool:
        ev = self._cancel_flags.get(task_id)
        if ev:
            ev.set()
        async with async_session_factory() as session:
            t = await session.get(Task, task_id)
            if not t:
                return False
            t.status = TaskStatus.CANCELLED
            t.updated_at = datetime.now(timezone.utc)
            session.add(t)
            await session.commit()
        return True

    async def generate_daily_report(self) -> Dict[str, Any]:
        """Generates WORKFLOW 05 Daily Management Report (V2.4: Asia/Ho_Chi_Minh, excludes QA, deduplicated)."""
        async with async_session_factory() as session:
            return await generate_v24_daily_report(session)


workflow_engine = WorkflowEngine()
