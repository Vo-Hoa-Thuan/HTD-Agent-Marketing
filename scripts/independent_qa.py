"""Independent Full-Stack QA Runner for HTD AI Marketing Office V1.0.
Starts real Backend (uvicorn) + Frontend (vite), tests REST, WebSocket, Ollama, Workflows, Approvals, Persistence, and Resource Usage.
"""
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parent.parent
BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://127.0.0.1:5173"


async def wait_for_http(url: str, timeout: float = 20.0) -> None:
    deadline = time.perf_counter() + timeout
    async with httpx.AsyncClient(timeout=2.0) as client:
        while time.perf_counter() < deadline:
            try:
                r = await client.get(url)
                if r.status_code < 500:
                    return
            except Exception:
                pass
            await asyncio.sleep(0.5)
    raise TimeoutError(f"Server did not become ready: {url}")


async def run_qa() -> dict:
    report = {"checks": {}, "errors": []}

    # 1. Start Backend
    backend_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    # 2. Start Frontend
    frontend_proc = subprocess.Popen(
        ["cmd", "/c", "npm", "run", "dev"],
        cwd=str(ROOT / "frontend"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    ws_events = []

    try:
        await wait_for_http(f"{BACKEND_URL}/api/health", timeout=25.0)
        await wait_for_http(FRONTEND_URL, timeout=25.0)
        report["checks"]["backend_startup"] = "PASS"
        report["checks"]["frontend_startup"] = "PASS"

        async with httpx.AsyncClient(timeout=15.0) as client:
            # Frontend proxy check
            fe_root = await client.get(FRONTEND_URL)
            fe_proxy = await client.get(f"{FRONTEND_URL}/api/health")
            assert fe_root.status_code == 200
            assert fe_proxy.status_code == 200 and fe_proxy.json()["free_only"] is True
            report["checks"]["frontend_proxy_api"] = "PASS"

            # System resources & Ollama
            res = (await client.get(f"{BACKEND_URL}/api/system/resources")).json()
            assert res["free_only"] is True
            assert res["api_cost_vnd"] == 0.0
            assert res["ollama"]["status"] == "CONNECTED"
            report["checks"]["system_resources_and_ollama"] = {
                "status": "PASS",
                "cpu_percent": res["cpu_percent"],
                "ram_used_gb": res["ram_used_gb"],
                "vram_used_mb": res["vram_used_mb"],
                "ollama_models": res["ollama"]["models"],
                "api_cost_vnd": res["api_cost_vnd"],
            }

            # Connectors refresh
            conns = (await client.post(f"{BACKEND_URL}/api/connectors/refresh")).json()["connectors"]
            conn_map = {c["id"]: c for c in conns}
            assert conn_map["ollama"]["status"] == "CONNECTED"
            assert conn_map["google_sheets"]["mode"] == "SNAPSHOT_MODE"
            report["checks"]["connectors_honest_status"] = {
                "status": "PASS",
                "ollama": conn_map["ollama"]["status"],
                "htd_master_data": conn_map["htd_master_data"]["status"],
                "google_sheets": f"{conn_map['google_sheets']['status']} ({conn_map['google_sheets']['mode']})",
            }

            # WebSocket real-time listener + trigger Workflow 01 & Workflow 05
            async with websockets.connect("ws://127.0.0.1:8000/ws") as ws:
                wf1 = (await client.post(f"{BACKEND_URL}/api/workflows/DAILY_SEO_AUDIT/run")).json()
                assert "task_id" in wf1
                task_id = wf1["task_id"]

                # Wait for Director + subtasks to finish or wait approval (up to 150s)
                deadline = time.perf_counter() + 150.0
                while time.perf_counter() < deadline:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=2.0)
                        ws_events.append(json.loads(msg))
                    except asyncio.TimeoutError:
                        pass

                    tasks = (await client.get(f"{BACKEND_URL}/api/tasks")).json()["tasks"]
                    sub = [t for t in tasks if t["id"] == task_id or t["parent_task_id"] == task_id]
                    if len(sub) >= 5 and all(
                        t["status"] in ("COMPLETED", "WAITING_APPROVAL", "ERROR") for t in sub
                    ):
                        break

                report["checks"]["websocket_realtime_events"] = {
                    "status": "PASS" if len(ws_events) > 0 else "FAIL",
                    "events_received": len(ws_events),
                }
                report["checks"]["workflow_01_daily_seo_audit"] = {
                    "status": "PASS" if len(sub) >= 5 else "FAIL",
                    "tasks_count": len(sub),
                    "statuses": {t["assigned_agent_id"]: t["status"] for t in sub},
                }

            # Approval live test (approve one pending if any)
            aprs = (await client.get(f"{BACKEND_URL}/api/approvals")).json()["approvals"]
            pending = [a for a in aprs if a["status"] == "PENDING"]
            if pending:
                dec = (
                    await client.post(
                        f"{BACKEND_URL}/api/approvals/{pending[0]['id']}/decide",
                        json={"approve": True, "note": "QA verified"},
                    )
                ).json()
                assert dec["status"] == "APPROVED"
                report["checks"]["live_approval_gate"] = "PASS"
            else:
                report["checks"]["live_approval_gate"] = "NOT_TESTED (no pending approval)"

            # Workflow 05 Daily Report
            rep = (await client.post(f"{BACKEND_URL}/api/workflows/DAILY_MANAGEMENT_REPORT/run")).json()
            assert "report" in rep
            report["checks"]["workflow_05_daily_report"] = "PASS"

            # ChatGPT Manual Handoff
            cgpt = (
                await client.post(
                    f"{BACKEND_URL}/api/router/chatgpt-handoff",
                    json={"task_title": "QA Test", "prompt": "Test prompt"},
                )
            ).json()
            assert cgpt["status"] == "MANUAL_HANDOFF" and cgpt["cost_vnd"] == 0.0
            report["checks"]["chatgpt_manual_handoff"] = "PASS"

        # 3. Persistence across backend restart
        backend_proc.terminate()
        try:
            backend_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            backend_proc.kill()
            backend_proc.wait(timeout=5)
        await asyncio.sleep(1.0)
        backend_proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=str(ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        await wait_for_http(f"{BACKEND_URL}/api/health", timeout=25.0)
        async with httpx.AsyncClient(timeout=15.0) as client:
            tasks_after = (await client.get(f"{BACKEND_URL}/api/tasks")).json()["tasks"]
            assert len(tasks_after) >= 5
            report["checks"]["persistence_across_restart"] = {
                "status": "PASS",
                "persisted_tasks": len(tasks_after),
            }

    except Exception as exc:
        import traceback
        report["errors"].append(f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}")
    finally:
        for p in (backend_proc, frontend_proc):
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except Exception:
                    p.kill()

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    asyncio.run(run_qa())
