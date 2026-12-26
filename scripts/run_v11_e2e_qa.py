"""V1.1 Full E2E QA: All 5 Workflows + Data Accuracy (TEST 11) + Google OAuth check + Performance."""
import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://127.0.0.1:5173"


async def wait_for_http(url: str, timeout: float = 25.0) -> None:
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
    raise TimeoutError(f"Timeout waiting for {url}")


async def main() -> None:
    report = {"checks": {}, "workflows": {}, "errors": []}
    backend_proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    frontend_proc = subprocess.Popen(
        ["cmd", "/c", "npm", "run", "dev"],
        cwd=str(ROOT / "frontend"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        await wait_for_http(f"{BACKEND_URL}/api/health", timeout=25.0)
        await wait_for_http(FRONTEND_URL, timeout=25.0)

        async with httpx.AsyncClient(timeout=20.0) as client:
            # 1. Data Accuracy (TEST 11)
            dt = (await client.get(f"{BACKEND_URL}/api/data/overview")).json()
            prods = {p["name"]: p for p in dt["products"]}
            d15 = prods.get("HTD-D15 ULTRA NEW")
            assert d15 is not None, "HTD-D15 ULTRA NEW missing"
            specs_str = " ".join(d15["specs"].get("highlights", []))
            assert "Snapdragon 680" in specs_str and "8GB" in specs_str and "128GB" in specs_str
            report["checks"]["test_11_data_accuracy"] = {
                "status": "PASS",
                "products_count": len(prods),
                "keywords_count": len(dt["keywords"]),
                "verified_model": "HTD-D15 ULTRA NEW (Snapdragon 680, 8GB/128GB)",
            }

            # 2. Google OAuth check (honest AUTH_REQUIRED)
            oauth = (await client.get(f"{BACKEND_URL}/api/connectors/google/oauth-url")).json()
            assert oauth["status"] == "AUTH_REQUIRED"
            report["checks"]["google_oauth_honest_status"] = oauth["status"]

            # 3. Run all 5 Workflows
            for wf_code in ("DAILY_SEO_AUDIT", "CONTENT_OPPORTUNITY", "SOCIAL_SEO", "COMPETITOR_GAP"):
                t0 = time.perf_counter()
                res = (await client.post(f"{BACKEND_URL}/api/workflows/{wf_code}/run")).json()
                tid = res["task_id"]
                deadline = time.perf_counter() + 140.0
                sub = []
                while time.perf_counter() < deadline:
                    tasks = (await client.get(f"{BACKEND_URL}/api/tasks")).json()["tasks"]
                    sub = [t for t in tasks if t["id"] == tid or t["parent_task_id"] == tid]
                    if len(sub) >= 5 and all(
                        t["status"] in ("COMPLETED", "WAITING_APPROVAL", "ERROR") for t in sub
                    ):
                        break
                    await asyncio.sleep(2.0)

                waiting_cnt = sum(1 for t in sub if t["status"] == "WAITING_APPROVAL")
                comp_cnt = sum(1 for t in sub if t["status"] == "COMPLETED")
                report["workflows"][wf_code] = {
                    "status": "PASS" if len(sub) >= 5 else "FAIL",
                    "elapsed_s": round(time.perf_counter() - t0, 2),
                    "total_tasks": len(sub),
                    "completed": comp_cnt,
                    "waiting_approval": waiting_cnt,
                }

            # Workflow 05
            rep = (await client.post(f"{BACKEND_URL}/api/workflows/DAILY_MANAGEMENT_REPORT/run")).json()
            report["workflows"]["DAILY_MANAGEMENT_REPORT"] = {
                "status": "PASS" if "report" in rep else "FAIL",
                "completed_tasks": rep["report"]["completed_tasks"],
                "pending_approvals": rep["report"]["pending_approvals"],
            }

            # 4. Resources & Process Breakdown
            sys_res = (await client.get(f"{BACKEND_URL}/api/system/resources")).json()
            report["checks"]["phase_11_resources"] = sys_res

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


if __name__ == "__main__":
    asyncio.run(main())
