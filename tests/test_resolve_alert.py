"""Tests for resolve_alert idempotency and dual-trigger execution."""
from __future__ import annotations

import pytest


from haemologix_agentic.resolver import resolve_alert


@pytest.fixture()
def seeded():
    from scripts.cleanup_demo_data import cleanup
    from scripts.seed_demo_data import seed

    ids = seed()
    yield ids
    cleanup()


def test_resolve_alert_executes_once_and_is_idempotent(seeded):
    alert_id = seeded["alert_id"]

    res1 = resolve_alert(alert_id)
    assert res1["resolved"] is True
    assert res1["final_status"] in ("fulfilled_by_donor", "fulfilled_by_inventory", "unfulfilled")

    # Second invocation should be a safe no-op
    res2 = resolve_alert(alert_id)
    assert res2["resolved"] is False
    assert res2["reason"] == "already_resolved"
    assert res2["final_status"] == res1["final_status"]
