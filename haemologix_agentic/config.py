"""Environment-driven configuration. All values are read once at import time."""
from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Runtime configuration loaded from environment variables."""

    database_url: str = os.environ.get("DATABASE_URL", "")
    anthropic_api_key: str | None = os.environ.get("ANTHROPIC_API_KEY") or None
    llm_model: str = os.environ.get("LLM_MODEL", "claude-sonnet-4-6")
    llm_timeout_seconds: float = float(os.environ.get("LLM_TIMEOUT_SECONDS", "10"))
    llm_confidence_threshold: float = float(os.environ.get("LLM_CONFIDENCE_THRESHOLD", "0.5"))
    coordinator_timeout_seconds: float = float(os.environ.get("COORDINATOR_TIMEOUT_SECONDS", "30"))
    secret_key: str = os.environ.get("SECRET_KEY", "haemologix-secret-key-change-in-prod")
    demo_email_domain: str = "demo.haemologix.test"
    demo_name_prefix: str = "DEMO_"


settings = Settings()
