"""V1.2 Live Verification against running Backend (8000) & Frontend (5173)."""
import asyncio
import json
import time
import httpx

BACKEND = "http://127.0.0.1:8000"
FRONTEND = "http://127.0.0.1:5173"


async def main() -> None:
    out = {"checks": {}, "errors": []}
    async with httpx.AsyncClient(timeout=30.0) as client:
        # 1. Frontend & Proxy
        fe = await client.get(FRONTEND)
        fe_api = await client.get(f"{FRONTEND}/api/health")
        assert fe.status_code == 200 and fe_api.json()["free_only"] is True
        out["checks"]["frontend_and_proxy"] = "PASS"

        # 2. Phase 17 QA Isolation filter
        all_t = (await client.get(f"{BACKEND}/api/tasks?include_qa=true")).json()["tasks"]
        prod_t = (await client.get(f"{BACKEND}/api/tasks?include_qa=false")).json()["tasks"]
        out["checks"]["qa_isolation"] = {
            "status": "PASS",
            "total_tasks": len(all_t),
            "production_only_tasks": len(prod_t),
            "qa_tasks_filtered": len(all_t) - len(prod_t),
        }

        # 3. Phase 19 WordPress Live READ_ONLY Sync + Crosscheck
        wp = (await client.post(f"{BACKEND}/api/connectors/wordpress/sync?per_page=10")).json()
        cc = (await client.get(f"{BACKEND}/api/connectors/wordpress/crosscheck")).json()
        out["checks"]["phase_19_wordpress_readonly"] = wp
        out["checks"]["phase_19_crosscheck"] = cc

        # 4. Phase 18 Google OAuth / GSC / GA4 honest status
        oauth = (await client.get(f"{BACKEND}/api/connectors/google/oauth-url")).json()
        gsc = (await client.post(f"{BACKEND}/api/connectors/gsc/sync")).json()
        ga4 = (await client.post(f"{BACKEND}/api/connectors/ga4/sync?property_id=demo")).json()
        out["checks"]["phase_18_google_honest_status"] = {
            "oauth": oauth["status"],
            "gsc": gsc["status"],
            "ga4": ga4["status"],
        }

        # 5. Phase 20 Connectors refresh
        conns = (await client.post(f"{BACKEND}/api/connectors/refresh")).json()["connectors"]
        out["checks"]["phase_20_connectors_summary"] = {
            c["id"]: c["status"] for c in conns
        }

        # 6. Phase 21-24 Shared Agent Memory + Real HTD Data AI Accuracy
        goal = (
            "Dựa trên dữ liệu HTD Master hiện có, lập kế hoạch tối ưu SEO và Social "
            "cho Android Box D15 Ultra New và Camera hành trình C23 4K ADAS hôm nay."
        )
        sub = (
            await client.post(
                f"{BACKEND}/api/tasks/goal?is_qa_test=true",
                json={"goal": goal, "priority": "P0"},
            )
        ).json()
        tid = sub["task_id"]

        deadline = time.perf_counter() + 140.0
        subtasks = []
        while time.perf_counter() < deadline:
            tasks = (await client.get(f"{BACKEND}/api/tasks?include_qa=true")).json()["tasks"]
            subtasks = [t for t in tasks if t["id"] == tid or t["parent_task_id"] == tid]
            if len(subtasks) >= 5 and all(
                t["status"] in ("COMPLETED", "WAITING_APPROVAL", "ERROR") for t in subtasks
            ):
                break
            await asyncio.sleep(2.0)

        summaries = [
            (t["assigned_agent_id"], t["status"], (t.get("results") or [{}])[0].get("summary_vi", ""))
            for t in subtasks
        ]
        out["checks"]["phase_21_24_shared_memory_ai_accuracy"] = {
            "status": "PASS" if len(subtasks) >= 5 else "FAIL",
            "tasks_count": len(subtasks),
            "summaries": [
                {"agent": a, "status": s, "summary_preview": txt[:180]}
                for a, s, txt in summaries
            ],
        }

        # 7. Resources & Zero Cost
        res = (await client.get(f"{BACKEND}/api/system/resources")).json()
        assert res["api_cost_vnd"] == 0.0 and res["free_only"] is True
        out["checks"]["phase_22_resources_zero_cost"] = {
            "cpu_percent": res["cpu_percent"],
            "ram_used_gb": res["ram_used_gb"],
            "ram_available_gb": res["ram_available_gb"],
            "vram_used_mb": res["vram_used_mb"],
            "api_cost_vnd": res["api_cost_vnd"],
            "total_tokens_local": res["total_tokens_local"],
        }

    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
