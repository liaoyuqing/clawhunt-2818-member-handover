from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import emit_contract_signed, staff_ids

pytestmark = pytest.mark.asyncio


async def test_member_manager_and_renewal_owner_after_claim(client: AsyncClient, fixture_ids):
    """AC3：领取后 member_manager 写入该会员经理，招商顾问保留为续约负责人。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)
    ticket_id = receipt["ticket_id"]
    company_id = fixture_ids["company_id"]

    before = (await client.get(f"/api/v1/companies/{company_id}")).json()
    assert before["status"] == "contract_signed"
    assert before["member_manager_id"] is None
    assert before["renewal_owner_id"] == ids["SC-2001"]
    assert before["visible_in_member_list"] is False

    await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/claim",
        json={"manager_id": ids["MM-1001"]},
    )

    after = (await client.get(f"/api/v1/companies/{company_id}")).json()
    assert after["member_manager_id"] == ids["MM-1001"]
    assert after["member_manager_name"] == "示例会员经理甲"
    assert after["renewal_owner_id"] == ids["SC-2001"]
    assert after["renewal_owner_name"] == "示例招商顾问甲"
    assert after["member_manager_id"] != after["renewal_owner_id"]
    assert after["status"] == "active_member"
    assert after["status_label"] == "在籍会员"
    assert after["visible_in_member_list"] is True
    assert after["member_since"] is not None


async def test_member_list_shows_active_member_only(client: AsyncClient, fixture_ids):
    """AC3 补充：在籍会员列表可见；未领取的企业仍在候选口径内。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)

    listing_before = (await client.get("/api/v1/companies", params={"status": "active_member"})).json()
    assert listing_before == []

    await client.post(
        f"/api/v1/handover/tickets/{receipt['ticket_id']}/claim",
        json={"manager_id": ids["MM-1001"]},
    )
    listing_after = (await client.get("/api/v1/companies", params={"status": "active_member"})).json()
    assert len(listing_after) == 1
    assert listing_after[0]["id"] == fixture_ids["company_id"]
    assert listing_after[0]["visible_in_member_list"] is True


async def test_second_manager_cannot_overwrite_member_manager(client: AsyncClient, fixture_ids):
    """反向对照：别的会员经理领取被拒，企业字段不被改写。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)
    ticket_id = receipt["ticket_id"]

    denied = await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/claim",
        json={"manager_id": ids["MM-1002"]},
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "manager_mismatch"

    company = (await client.get(f"/api/v1/companies/{fixture_ids['company_id']}")).json()
    assert company["member_manager_id"] is None
    assert company["status"] == "contract_signed"


async def test_direction_routing_assigns_second_member_manager(client: AsyncClient):
    """AC3 规则侧：按产业方向分配会员经理，数字创意方向落到第二位会员经理。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(
        client,
        event_id="evt-2818-digital",
        company_id="c0a80101-0000-4000-8000-0000000000b2",
        company_name="示例创意文化（虚构）",
        direction="数字创意",
        contract_id="c0a80101-0000-4000-8000-00000000c002",
    )
    ticket = (await client.get(f"/api/v1/handover/tickets/{receipt['ticket_id']}")).json()
    assert ticket["assigned_manager_id"] == ids["MM-1002"]
    assert ticket["assigned_manager_name"] == "示例会员经理乙"

    claim = await client.post(
        f"/api/v1/handover/tickets/{receipt['ticket_id']}/claim",
        json={"manager_id": ids["MM-1002"]},
    )
    assert claim.status_code == 200
    company = (await client.get("/api/v1/companies/c0a80101-0000-4000-8000-0000000000b2")).json()
    assert company["member_manager_id"] == ids["MM-1002"]
    assert company["renewal_owner_id"] == ids["SC-2001"]
