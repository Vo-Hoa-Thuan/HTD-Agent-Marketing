"""AI Model Router for HTD AI Marketing Office V1.0.
Strict ZERO ADDITIONAL COST (FREE_ONLY=True, PAID_API_ENABLED=False).
"""
import asyncio
import json
import re
import time
from typing import Any, Dict, Optional, Type

import httpx
from pydantic import BaseModel, ValidationError

from backend.config import settings
from backend.database import async_session_factory
from backend.models import ErrorLog, ModelUsage


class ModelRouterError(Exception):
    """Raised when the AI engine fails after retries."""


class ModelRouter:
    """Routes AI inference requests to Ollama Local (default), Gemini Free, or ChatGPT Manual Handoff."""

    def __init__(self) -> None:
        # Enforce max_concurrent_llm_workers = 1 so RTX 3050 4GB VRAM is never overloaded
        self._semaphore = asyncio.Semaphore(settings.OLLAMA_MAX_WORKERS)

    async def check_ollama_health(self) -> Dict[str, Any]:
        """Real health check against local Ollama server, distinguishing OFFLINE, MISSING_MODEL, and READY."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                models = [m.get("name") for m in data.get("models", [])]
                primary_ok = any(settings.OLLAMA_PRIMARY_MODEL in m for m in models)
                return {
                    "status": "CONNECTED" if primary_ok else "MISSING_MODEL",
                    "state_label": "Sẵn sàng" if primary_ok else f"Thiếu model {settings.OLLAMA_PRIMARY_MODEL}",
                    "base_url": settings.OLLAMA_BASE_URL,
                    "models": models,
                    "primary_available": primary_ok,
                }
        except Exception as exc:
            return {
                "status": "OFFLINE",
                "state_label": "Mất kết nối Ollama",
                "base_url": settings.OLLAMA_BASE_URL,
                "models": [],
                "primary_available": False,
                "error": str(exc),
            }

    @staticmethod
    def _extract_json(text: str) -> Dict[str, Any]:
        """Extract JSON object from LLM response, stripping markdown fences or <think> blocks."""
        cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
        fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
        if fence_match:
            cleaned = fence_match.group(1)
        else:
            brace_match = re.search(r"(\{.*\})", cleaned, re.DOTALL)
            if brace_match:
                cleaned = brace_match.group(1)
        return json.loads(cleaned)

    async def generate_ollama(
        self,
        prompt: str,
        system_prompt: str = "",
        agent_id: Optional[str] = None,
        task_id: Optional[str] = None,
        model: Optional[str] = None,
        json_schema: Optional[Type[BaseModel]] = None,
        cancel_event: Optional[asyncio.Event] = None,
    ) -> Dict[str, Any]:
        """Queue-based local Ollama inference with timeout, retry, cancellation, and usage logging."""
        if settings.PAID_API_ENABLED or not settings.FREE_ONLY:
            raise ModelRouterError("FREE_ONLY policy violation.")

        target_model = model or settings.OLLAMA_PRIMARY_MODEL
        last_error: Optional[str] = None

        async with self._semaphore:
            for attempt in range(1, settings.OLLAMA_MAX_RETRIES + 2):
                if cancel_event and cancel_event.is_set():
                    raise asyncio.CancelledError("Task cancelled before Ollama call.")

                t0 = time.perf_counter()
                messages = []
                if system_prompt:
                    messages.append({"role": "system", "content": system_prompt})
                messages.append({"role": "user", "content": prompt})

                payload: Dict[str, Any] = {
                    "model": target_model,
                    "messages": messages,
                    "stream": False,
                    "think": False,
                    "options": {
                        "num_ctx": settings.OLLAMA_NUM_CTX,
                        "temperature": 0.3,
                    },
                }
                if json_schema is not None:
                    payload["format"] = "json"

                try:
                    async with httpx.AsyncClient(
                        timeout=float(settings.OLLAMA_TIMEOUT_SECONDS)
                    ) as client:
                        resp = await client.post(
                            f"{settings.OLLAMA_BASE_URL}/api/chat", json=payload
                        )
                        resp.raise_for_status()
                        data = resp.json()

                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    raw_text = (data.get("message") or {}).get("content", "").strip()
                    prompt_tokens = int(data.get("prompt_eval_count") or 0)
                    completion_tokens = int(data.get("eval_count") or 0)

                    parsed: Optional[Dict[str, Any]] = None
                    if json_schema is not None:
                        raw_json = self._extract_json(raw_text)
                        validated = json_schema.model_validate(raw_json)
                        parsed = validated.model_dump()

                    await self._log_usage(
                        provider="ollama_local",
                        model_name=target_model,
                        agent_id=agent_id,
                        task_id=task_id,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        latency_ms=latency_ms,
                        status="SUCCESS",
                    )

                    return {
                        "provider": "ollama_local",
                        "model": target_model,
                        "text": raw_text,
                        "structured": parsed,
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "latency_ms": latency_ms,
                        "cost_vnd": 0.0,
                    }

                except (httpx.HTTPError, json.JSONDecodeError, ValidationError, ValueError) as exc:
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    last_error = f"Attempt {attempt} failed: {exc}"
                    await self._log_usage(
                        provider="ollama_local",
                        model_name=target_model,
                        agent_id=agent_id,
                        task_id=task_id,
                        prompt_tokens=0,
                        completion_tokens=0,
                        latency_ms=latency_ms,
                        status="ERROR",
                    )
                    if attempt <= settings.OLLAMA_MAX_RETRIES:
                        await asyncio.sleep(1.0 * attempt)

            await self._log_error(
                component="model_router.ollama",
                message=last_error or "Unknown Ollama error",
                task_id=task_id,
            )
            raise ModelRouterError(last_error or "Ollama inference failed.")

    @staticmethod
    def build_chatgpt_manual_handoff(
        task_title: str, prompt: str, context_summary: str
    ) -> Dict[str, Any]:
        """Creates a structured manual handoff packet for ChatGPT Business UI (no unofficial API)."""
        return {
            "provider": "chatgpt_manual",
            "status": "MANUAL_HANDOFF",
            "instructions": "Sao chép gói nhiệm vụ dưới đây vào giao diện ChatGPT chính thức và dán kết quả trả về.",
            "task_title": task_title,
            "handoff_prompt": f"[HTD AI MARKETING OFFICE - MANUAL HANDOFF]\nNhiệm vụ: {task_title}\n\nNgữ cảnh dữ liệu:\n{context_summary}\n\nYêu cầu:\n{prompt}",
            "cost_vnd": 0.0,
        }

    async def draft_public_with_a6_or_local(
        self,
        job_uuid_hex: Optional[str],
        task_type: str,
        product: str,
        public_specs: str,
        topic: str,
        approved_public: bool,
        local_fallback_text: str = "",
    ) -> Dict[str, Any]:
        """Routes public copy drafting through htd_a6.bridge.draft_or_local (OFF by default, falls back to local)."""
        from backend.router.a6_service import a6_service

        def _local_fn() -> Dict[str, Any]:
            return {
                "draft": local_fallback_text or f"[Bản nháp Local HTD] {product} — {topic}",
                "review": "Bản nháp tạo nội bộ (Local), cần kiểm tra trước khi duyệt.",
            }

        return await a6_service.draft_public_copy(
            job_uuid_hex=job_uuid_hex,
            task_type=task_type,
            product=product,
            public_specs=public_specs,
            topic=topic,
            approved_public=approved_public,
            local_fn=_local_fn,
        )

    @staticmethod
    async def _log_usage(**kwargs: Any) -> None:
        async with async_session_factory() as session:
            session.add(ModelUsage(**kwargs, cost_vnd=0.0))
            await session.commit()

    @staticmethod
    async def _log_error(component: str, message: str, task_id: Optional[str]) -> None:
        async with async_session_factory() as session:
            session.add(
                ErrorLog(
                    component=component,
                    severity="ERROR",
                    message=message,
                    task_id=task_id,
                    recovered=False,
                )
            )
            await session.commit()


model_router = ModelRouter()
