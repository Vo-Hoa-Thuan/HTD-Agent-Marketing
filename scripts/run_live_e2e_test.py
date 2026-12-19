"""Live End-to-End QA Test (TEST 01, TEST 02, TEST 07, TEST 10, TEST 12) using real Ollama qwen3:4b."""
import asyncio
import json
import time
import psutil
from sqlmodel import select

from backend.database import async_session_factory, init_db
from backend.engine.workflow_engine import workflow_engine
from backend.models import AgentStatus, ModelUsage, Task, TaskResult, TaskStatus
from backend.router.model_router import model_router


async def main():
    await init_db()
    health = await model_router.check_ollama_health()
    print("OLLAMA HEALTH:", json.dumps(health, ensure_ascii=False))
    if health["status"] != "CONNECTED":
        raise RuntimeError(f"Ollama not connected: {health}")

    workflow_engine.start()
    t0 = time.perf_counter()

    # TEST 10 HTD BUSINESS SCENARIO (also exercises TEST 01 & TEST 02 & TEST 07)
    goal = (
        "Phân tích dữ liệu HTD hiện có về Android Box ô tô và Camera hành trình. "
        "Đề xuất các công việc Website, Content, Facebook, YouTube, TikTok và Growth cần triển khai hôm nay. "
        "Phân loại theo mức độ ưu tiên và tổng hợp vào danh sách để tôi duyệt."
    )
    sub = await workflow_engine.submit_goal(goal, priority="P0", workflow_code="HTD_BUSINESS_SCENARIO")
    print("SUBMITTED:", sub)
    parent_id = sub["task_id"]

    # Wait for Director + 4 specialist subtasks to complete (up to 180s)
    deadline = time.perf_counter() + 180
    while time.perf_counter() < deadline:
        async with async_session_factory() as session:
            tasks = (
                await session.execute(
                    select(Task).where((Task.id == parent_id) | (Task.parent_task_id == parent_id))
                )
            ).scalars().all()
            statuses = [t.status for t in tasks]
            if len(tasks) >= 5 and all(
                s in (TaskStatus.COMPLETED, TaskStatus.WAITING_APPROVAL, TaskStatus.ERROR)
                for s in statuses
            ):
                break
        await asyncio.sleep(2.0)

    elapsed = round(time.perf_counter() - t0, 2)
    await workflow_engine.stop()

    async with async_session_factory() as session:
        tasks = (
            await session.execute(
                select(Task).where((Task.id == parent_id) | (Task.parent_task_id == parent_id))
            )
        ).scalars().all()
        results = (await session.execute(select(TaskResult))).scalars().all()
        usages = (await session.execute(select(ModelUsage))).scalars().all()
        agent_sts = (await session.execute(select(AgentStatus))).scalars().all()

    print(f"E2E ELAPSED: {elapsed}s | Tasks created: {len(tasks)}")
    for t in tasks:
        print(f"  - [{t.assigned_agent_id}] {t.title} => {t.status.value}")

    print(f"Total TaskResults: {len(results)} | Total ModelUsage rows: {len(usages)}")
    print(f"Total Cost VND: {sum(u.cost_vnd for u in usages)}")
    print(f"CPU%: {psutil.cpu_percent()} | RAM%: {psutil.virtual_memory().percent}")


if __name__ == "__main__":
    asyncio.run(main())
