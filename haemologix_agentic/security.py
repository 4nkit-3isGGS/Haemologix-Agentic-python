"""Security module for generating and validating cryptographically signed donor response tokens (HMAC-SHA256)."""
from __future__ import annotations

import base64
import hmac
import hashlib
import json
import time
from typing import Any

from haemologix_agentic.config import settings


def _urlsafe_b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _urlsafe_b64decode(data: str) -> bytes:
    padding = 4 - (len(data) % 4)
    if padding != 4:
        data += "=" * padding
    return base64.urlsafe_b64decode(data.encode("utf-8"))


def generate_response_token(
    alert_id: str,
    donor_id: str,
    action: str,
    expires_in_seconds: int = 86400,
    secret_key: str | None = None,
) -> str:
    """Generates a cryptographically signed URL-safe HMAC token for a donor response."""
    key = (secret_key or settings.secret_key).encode("utf-8")
    exp = int(time.time()) + expires_in_seconds
    payload = {
        "alert_id": alert_id,
        "donor_id": donor_id,
        "action": action.lower(),
        "exp": exp,
    }
    payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    payload_b64 = _urlsafe_b64encode(payload_json.encode("utf-8"))
    
    signature = hmac.new(key, payload_b64.encode("utf-8"), hashlib.sha256).digest()
    sig_b64 = _urlsafe_b64encode(signature)
    
    return f"{payload_b64}.{sig_b64}"


def verify_response_token(token: str, secret_key: str | None = None) -> dict[str, Any] | None:
    """Verifies a signed token's HMAC signature and expiration.
    
    Returns payload dict if valid, or None if invalid/expired/malformed.
    """
    if not token or "." not in token:
        return None
    
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        key = (secret_key or settings.secret_key).encode("utf-8")
        
        expected_sig = hmac.new(key, payload_b64.encode("utf-8"), hashlib.sha256).digest()
        provided_sig = _urlsafe_b64decode(sig_b64)
        
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        
        payload_bytes = _urlsafe_b64decode(payload_b64)
        payload = json.loads(payload_bytes.decode("utf-8"))
        
        # Check expiration
        exp = payload.get("exp")
        if exp is not None and time.time() > exp:
            return None
            
        return payload
    except Exception:
        return None
