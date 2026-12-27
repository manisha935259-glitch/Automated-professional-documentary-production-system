"""Optional OpenAI-compatible provider with a safe offline fallback.

Credentials are read only from environment variables. Never commit API keys.
"""
from __future__ import annotations

import json
import os
from typing import Any

import httpx

from app.semantic_planner import HeuristicSemanticProvider


class PlannerProviderError(RuntimeError):
    """A configured remote planner could not produce a response."""


class OpenAICompatibleProvider:
    provider_id = "openai_compatible"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 45.0,
        max_input_chars: int = 50000,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key.strip() or not model.strip():
            raise ValueError("API key and model are required.")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_input_chars = max_input_chars
        self.client = client

    @property
    def provider_version(self) -> str:
        return self.model

    def plan(self, request: dict[str, Any]) -> dict[str, Any]:
        source = request["source_text"]
        if len(source) > self.max_input_chars:
            raise PlannerProviderError(
                "Script exceeds the configured AI planner input limit; use the offline planner or raise the limit."
            )

        system_prompt = (
            "You are a documentary scene planner. Return one JSON object only. "
            "Never rewrite, paraphrase, translate, reorder, shorten, or omit narration. "
            "Split the source into coherent visual scenes. Every narration_excerpt must be "
            "an exact contiguous substring of source_text. source_start and source_end are "
            "zero-based Python Unicode code-point offsets, start inclusive and end exclusive. "
            "All scene ranges, in order, must cover every source character exactly once, "
            "including all spaces and line breaks. If exact coverage is uncertain, return "
            "one scene covering the full source and add a warning. Choose visual_type only "
            "from footage, 3d, diagram, map, chart, archive, typography, mixed, unknown. "
            "Do not invent facts, dates, numbers, or sources. Visual suggestions are proposals "
            "and must include human review flags. Return fields: contract_version, project_id, "
            "script_id, script_sha256, planner_id, planner_version, status, scenes, warnings, "
            "unresolved_items. Each scene must include scene_id, order_index, source_start, "
            "source_end, narration_excerpt, visual_intent, visual_type, duration_seconds, "
            "duration_type, review_flags. Use status warning."
        )
        user_payload = {
            "contract_version": request["contract_version"],
            "project_id": request["project_id"],
            "script_id": request["script_id"],
            "script_sha256": request["script_sha256"],
            "language": request["language"],
            "target_duration_seconds": request["target_duration_seconds"],
            "timing_source": request["timing_source"],
            "timing_rate_wpm": request["timing_rate_wpm"],
            "source_text": source,
        }
        body = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        endpoint = f"{self.base_url}/chat/completions"
        try:
            if self.client is not None:
                response = self.client.post(
                    endpoint, headers=headers, json=body, timeout=self.timeout_seconds
                )
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    response = client.post(endpoint, headers=headers, json=body)
            response.raise_for_status()
            envelope = response.json()
            content = envelope["choices"][0]["message"]["content"]
            payload = json.loads(content)
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise PlannerProviderError(
                "The configured AI planner request failed or returned invalid JSON."
            ) from exc

        if not isinstance(payload, dict) or not isinstance(payload.get("scenes"), list):
            raise PlannerProviderError("The configured AI planner response has an invalid top-level shape.")

        # Identity and fingerprint are assigned by the application, never trusted to the model.
        payload["contract_version"] = "1.0"
        payload["project_id"] = request["project_id"]
        payload["script_id"] = request["script_id"]
        payload["script_sha256"] = request["script_sha256"]
        payload["planner_id"] = self.provider_id
        payload["planner_version"] = self.provider_version
        payload.setdefault("status", "warning")
        payload.setdefault("warnings", [])
        payload.setdefault("unresolved_items", [])
        return payload


class ResilientScenePlannerProvider:
    """Use remote AI when configured; otherwise or on transport failure use offline cues."""

    def __init__(self, remote: OpenAICompatibleProvider) -> None:
        self.remote = remote
        self.fallback = HeuristicSemanticProvider()

    def plan(self, request: dict[str, Any]) -> dict[str, Any]:
        try:
            return self.remote.plan(request)
        except PlannerProviderError as exc:
            proposal = self.fallback.plan(request)
            proposal["warnings"].append(
                f"Remote AI planner unavailable; offline heuristic fallback used. {exc}"
            )
            return proposal


def build_scene_planner_provider(environ: dict[str, str] | None = None):
    env = os.environ if environ is None else environ
    api_key = env.get("SCENE_PLANNER_API_KEY", "").strip()
    model = env.get("SCENE_PLANNER_MODEL", "").strip()
    if not api_key or not model:
        return HeuristicSemanticProvider()

    try:
        timeout = float(env.get("SCENE_PLANNER_TIMEOUT_SECONDS", "45"))
        max_chars = int(env.get("SCENE_PLANNER_MAX_INPUT_CHARS", "50000"))
    except ValueError as exc:
        raise ValueError("Scene planner timeout and input limit must be valid numbers.") from exc
    return ResilientScenePlannerProvider(
        OpenAICompatibleProvider(
            api_key=api_key,
            model=model,
            base_url=env.get("SCENE_PLANNER_API_BASE_URL", "https://api.openai.com/v1"),
            timeout_seconds=timeout,
            max_input_chars=max_chars,
        )
    )
