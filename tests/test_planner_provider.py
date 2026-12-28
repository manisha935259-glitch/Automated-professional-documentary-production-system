import json

import httpx
import pytest

from app.planner_provider import (
    OpenAICompatibleProvider,
    PlannerProviderError,
    ResilientScenePlannerProvider,
    build_scene_planner_provider,
)
from app.semantic_planner import HeuristicSemanticProvider


def request_for(source="Original narration."):
    import hashlib

    return {
        "contract_version": "1.0",
        "project_id": "project-1",
        "script_id": "script-1",
        "script_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "language": "hi-Latn",
        "target_duration_seconds": None,
        "timing_source": "estimated_reading_rate",
        "timing_rate_wpm": 150,
        "source_text": source,
    }


def valid_model_payload(source):
    return {
        "scenes": [{
            "scene_id": "scene-1",
            "order_index": 1,
            "source_start": 0,
            "source_end": len(source),
            "narration_excerpt": source,
            "visual_intent": "Use a relevant documentary visual.",
            "visual_type": "footage",
            "duration_seconds": 2.0,
            "duration_type": "estimated",
            "review_flags": ["human_visual_review_required"],
        }],
    }


def test_provider_is_offline_when_credentials_are_not_configured():
    provider = build_scene_planner_provider({})
    assert isinstance(provider, HeuristicSemanticProvider)


def test_remote_provider_sends_key_and_overrides_untrusted_identity():
    source = "Original narration."
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers["Authorization"]
        captured["body"] = json.loads(request.content)
        envelope = {"choices": [{"message": {"content": json.dumps(valid_model_payload(source))}}]}
        return httpx.Response(200, json=envelope)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        api_key="test-secret",
        model="test-model",
        base_url="https://provider.example/v1",
        client=client,
    )
    plan = provider.plan(request_for(source))

    assert captured["url"] == "https://provider.example/v1/chat/completions"
    assert captured["authorization"] == "Bearer test-secret"
    assert captured["body"]["model"] == "test-model"
    assert plan["planner_id"] == "openai_compatible"
    assert plan["planner_version"] == "test-model"
    assert plan["script_sha256"] == request_for(source)["script_sha256"]
    assert plan["scenes"][0]["narration_excerpt"] == source
    client.close()


def test_remote_transport_failure_uses_explicit_offline_fallback():
    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    remote = OpenAICompatibleProvider(
        api_key="test-secret",
        model="test-model",
        client=client,
    )
    provider = ResilientScenePlannerProvider(remote)
    plan = provider.plan(request_for("A galaxy in space."))

    assert plan["planner_id"] == "heuristic_semantic"
    assert any("offline heuristic fallback used" in warning for warning in plan["warnings"])
    client.close()


def test_remote_provider_rejects_scripts_above_configured_limit():
    provider = OpenAICompatibleProvider(
        api_key="test-secret",
        model="test-model",
        max_input_chars=5,
    )
    with pytest.raises(PlannerProviderError, match="input limit"):
        provider.plan(request_for("This is too long."))
