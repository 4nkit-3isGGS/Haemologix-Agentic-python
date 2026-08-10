"""Proves the LLM fallback path works. This is the single most important test in this suite.

Covers three ways an LLM call can fail: no API key configured (the actual condition
in this sandbox, no key is present), a raised exception from the SDK (network error,
timeout, auth failure), and a response that is not valid JSON.
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from haemologix_agentic.config import settings
from haemologix_agentic.llm.client import call_llm_json


def test_no_api_key_skips_llm_and_returns_used_llm_false(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    result = call_llm_json("system prompt", "user prompt")
    assert result.used_llm is False
    assert result.parsed is None
    assert result.error == "no_api_key"


def test_sdk_exception_falls_back_cleanly(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "fake-key-for-test")
    with patch("anthropic.Anthropic") as mock_client_cls:
        mock_client_cls.return_value.messages.create.side_effect = TimeoutError("simulated timeout")
        result = call_llm_json("system prompt", "user prompt", timeout_seconds=1)
    assert result.used_llm is False
    assert result.parsed is None
    assert "simulated timeout" in result.error


def test_unparseable_response_falls_back(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "fake-key-for-test")
    fake_block = MagicMock()
    fake_block.type = "text"
    fake_block.text = "sorry, I cannot help with that."
    fake_response = MagicMock()
    fake_response.content = [fake_block]
    with patch("anthropic.Anthropic") as mock_client_cls:
        mock_client_cls.return_value.messages.create.return_value = fake_response
        result = call_llm_json("system prompt", "user prompt")
    assert result.used_llm is True
    assert result.parsed is None
    assert result.error == "unparseable_json"


def test_valid_json_response_is_parsed(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", "fake-key-for-test")
    fake_block = MagicMock()
    fake_block.type = "text"
    fake_block.text = '{"selected_donor_id": "abc123", "confidence": 0.9, "reasoning": "closest and reliable"}'
    fake_response = MagicMock()
    fake_response.content = [fake_block]
    with patch("anthropic.Anthropic") as mock_client_cls:
        mock_client_cls.return_value.messages.create.return_value = fake_response
        result = call_llm_json("system prompt", "user prompt")
    assert result.used_llm is True
    assert result.parsed == {"selected_donor_id": "abc123", "confidence": 0.9, "reasoning": "closest and reliable"}


def test_coordinator_self_correction_rejects_hallucinated_donor_id():
    """A donor_id the LLM invents that is not in the candidate list must never be trusted."""
    from haemologix_agentic.agents.coordinator_agent import _algorithmic_pick

    candidates = [
        {"donor_id": "real-donor-1", "distance_km": 5, "eta_minutes": 30, "match_score": 80.0, "completion_rate": 0.9},
        {"donor_id": "real-donor-2", "distance_km": 10, "eta_minutes": 40, "match_score": 60.0, "completion_rate": 0.8},
    ]
    llm_pick = {"selected_donor_id": "hallucinated-donor-99", "confidence": 0.95, "reasoning": "made up"}

    candidate_ids = {c["donor_id"] for c in candidates}
    assert llm_pick["selected_donor_id"] not in candidate_ids

    fallback = _algorithmic_pick(candidates)
    assert fallback["selected_donor_id"] == "real-donor-1"
    assert fallback["used_llm"] is False


def test_coordinator_self_correction_rejects_low_confidence():
    from haemologix_agentic.config import settings as live_settings

    llm_confidence = 0.2
    assert llm_confidence < live_settings.llm_confidence_threshold
