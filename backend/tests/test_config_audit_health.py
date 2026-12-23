"""Tests for runtime config masking/preservation, audit logs, dashboard overview, and health check."""

from __future__ import annotations

from httpx import AsyncClient
from tests.conftest import login_as

from app.core.database import AsyncSessionLocal
from app.services import config_service


async def test_config_secret_encryption_and_mask_preservation(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    save1 = await client.put(
        "/api/v1/agent/config",
        headers=hdr,
        json={"config": {"llm_api_key": "sk-live-secret-abcdef1234", "retrieval_mode": "hybrid"}},
    )
    assert save1.status_code == 200
    masked_key = save1.json()["config"]["llm_api_key"]
    assert "abcdef1234" not in masked_key or "•" in masked_key
    assert "•" in masked_key

    # Saving masked placeholder must NOT overwrite actual stored secret
    save2 = await client.put(
        "/api/v1/agent/config",
        headers=hdr,
        json={"config": {"llm_api_key": masked_key, "top_k": 8}},
    )
    assert save2.status_code == 200
    assert save2.json()["config"]["top_k"] == 8

    async with AsyncSessionLocal() as db:
        eff = await config_service.get_effective_config(db, use_cache=False)
        assert eff["llm_api_key"] == "sk-live-secret-abcdef1234"


async def test_health_and_audit_overview(client: AsyncClient) -> None:
    h = await client.get("/health")
    assert h.status_code == 200
    hdata = h.json()
    assert hdata["db_connected"] is True
    assert hdata["redis_connected"] is True
    assert all("Milvus" not in s["name"] for s in hdata["services"])

    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    logs = await client.get("/api/v1/audit/logs", headers=hdr)
    assert logs.status_code == 200
    assert logs.json()["total"] >= 1

    overview = await client.get("/api/v1/audit/overview", headers=hdr)
    assert overview.status_code == 200
    assert overview.json()["total_kbs"] == 1
    assert len(overview.json()["daily_usage"]) == 7
