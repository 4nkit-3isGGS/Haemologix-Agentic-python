"""Thin wrapper around the Anthropic SDK used by every LLM-backed agent node.

Every call here is expected to fail safely: if there is no API key, or the
request errors, times out, or returns text that is not valid JSON, this
returns a result with used_llm reflecting whether the SDK call was attempted,
and parsed=None so the caller can fall back to its deterministic algorithm.
"""
from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel

from haemologix_agentic.config import settings

logger = logging.getLogger("haemologix_agentic.llm")


class LLMResult(BaseModel):
    used_llm: bool
    raw_text: str | None = None
    parsed: dict | None = None
    error: str | None = None


def _extract_json(text: str) -> dict | None:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return None


def call_llm_json(system_prompt: str, user_prompt: str, timeout_seconds: float | None = None) -> LLMResult:
    """Calls the Anthropic API and parses a JSON object out of the response text.

    Returns immediately with used_llm=False if ANTHROPIC_API_KEY is unset, this is
    the expected path in this sandbox and every agent node must handle it.
    """
    if not settings.anthropic_api_key:
        logger.warning("ANTHROPIC_API_KEY not set, skipping LLM call and using deterministic fallback")
        return LLMResult(used_llm=False, error="no_api_key")

    timeout = timeout_seconds or settings.llm_timeout_seconds
    try:
        import anthropic

        client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=timeout)
        response = client.messages.create(
            model=settings.llm_model,
            max_tokens=1024,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        text = "".join(block.text for block in response.content if getattr(block, "type", None) == "text")
        parsed = _extract_json(text)
        if parsed is None:
            logger.warning("LLM response was not parseable JSON, using deterministic fallback")
            return LLMResult(used_llm=True, raw_text=text, error="unparseable_json")
        return LLMResult(used_llm=True, raw_text=text, parsed=parsed)
    except Exception as exc:  # noqa: BLE001 - any SDK/network/timeout failure must fall through
        logger.warning("LLM call failed (%s), using deterministic fallback", exc)
        return LLMResult(used_llm=False, error=str(exc))
