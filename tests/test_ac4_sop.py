from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import emit_contract_signed, staff_ids

pytestmark = pytest.mark.asyncio


async def test_sop_instance_created_exactly_once(client: AsyncClient, fixture_ids):
    """AC4：领取时触发「新会员入会」SOP 实例，同企业实例数恰为 1。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)
    ticket_id = receipt["ticket_id"]
    company_id = fixture_ids["company_id"]

    before = await client.get(
        "/api/v1/sop/instances", params={"company_id": company_id, "template_code": "NEW_MEMBER_ONBOARDING"}
    )
    assert before.json() == []

    await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/claim",
        json={"manager_id": ids["MM-1001"]},
    )

    after = await client.get(
        "/api/v1/sop/instances", params={"company_id": company_id, "template_code": "NEW_MEMBER_ONBOARDING"}
    )
    instances = after.json()
    assert len(instances) == 1, instances
    instance = instances[0]
    assert instance["template_code"] == "NEW_MEMBER_ONBOARDING"
    assert instance["company_id"] == company_id
    assert instance["ticket_id"] == ticket_id
    assert instance["status"] == "running"
    assert instance["current_step"] == "welcome_pack"

    count = await client.get(
        "/api/v1/sop/instances/count", params={"company_id": company_id}
    )
    assert count.json()["count"] == 1


async def test_sop_instance_survives_task_progression(client: AsyncClient, fixture_ids):
    """AC4 补充：三项任务推进不新增实例，实例步进随任务前进。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)
    ticket_id = receipt["ticket_id"]

    await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/claim",
        json={"manager_id": ids["MM-1001"]},
    )
    await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/tasks/capability_card/complete",
        json={"operator_id": ids["MM-1001"]},
    )
    await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/tasks/welcome_pack/complete",
        json={"operator_id": ids["MM-1001"]},
    )
    third = await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/tasks/first_month_resource/complete",
        json={"operator_id": ids["MM-1001"]},
    )
    assert third.json()["status"] == "completed"

    instances = (
        await client.get(
            "/api/v1/sop/instances",
            params={"company_id": fixture_ids["company_id"], "template_code": "NEW_MEMBER_ONBOARDING"},
        )
    ).json()
    assert len(instances) == 1
    assert instances[0]["status"] == "completed"
    assert instances[0]["current_step"] == "completed"


async def test_no_sop_instance_before_claim(client: AsyncClient, fixture_ids):
    """反向对照：仅生成交接单、未领取时 SOP 实例数为 0。"""

    await emit_contract_signed(client)
    count = await client.get(
        "/api/v1/sop/instances/count", params={"company_id": fixture_ids["company_id"]}
    )
    assert count.json()["count"] == 0
