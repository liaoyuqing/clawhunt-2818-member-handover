from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import emit_contract_signed, staff_ids

pytestmark = pytest.mark.asyncio


async def test_ticket_created_as_pending_claim_with_three_tasks(client: AsyncClient, fixture_ids):
    """AC1-1：事件消费后交接单处于 pending_claim，且固定三项入会任务。"""

    receipt = await emit_contract_signed(client)
    assert receipt["result"] == "applied"
    assert receipt["ticket_status"] == "pending_claim"

    detail = await client.get(f"/api/v1/handover/tickets/{receipt['ticket_id']}")
    assert detail.status_code == 200
    ticket = detail.json()
    assert ticket["status"] == "pending_claim"
    assert ticket["status_label"] == "待领取"
    assert ticket["title"] == "入会引导"
    assert ticket["ticket_type"] == "member_onboarding"
    assert [task["kind"] for task in ticket["tasks"]] == [
        "welcome_pack",
        "capability_card",
        "first_month_resource",
    ]
    assert [task["title"] for task in ticket["tasks"]] == [
        "欢迎礼包",
        "能力卡共建",
        "首月资源推荐",
    ]
    assert all(task["status"] == "pending" for task in ticket["tasks"])
    assert ticket["claimed_at"] is None
    assert ticket["completed_at"] is None


async def test_full_transition_pending_claim_to_claimed_to_completed(client: AsyncClient):
    """AC1-2/3：领取 → claimed，三项任务完成 → completed，状态序列严格 3 态。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)
    ticket_id = receipt["ticket_id"]
    observed = [receipt["ticket_status"]]

    claim = await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/claim",
        json={"manager_id": ids["MM-1001"]},
    )
    assert claim.status_code == 200, claim.text
    claimed = claim.json()
    assert claimed["status"] == "claimed"
    assert claimed["status_label"] == "已领取"
    assert claimed["claimed_at"] is not None
    assert claimed["completed_at"] is None
    observed.append(claimed["status"])

    for index, kind in enumerate(
        ["welcome_pack", "capability_card", "first_month_resource"], start=1
    ):
        resp = await client.post(
            f"/api/v1/handover/tickets/{ticket_id}/tasks/{kind}/complete",
            json={"operator_id": ids["MM-1001"], "note": f"第 {index} 项完成"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["tasks"][index - 1]["status"] == "done"
        if kind != "first_month_resource":
            assert body["status"] == "claimed"
    observed.append(body["status"])

    assert observed == ["pending_claim", "claimed", "completed"]
    assert body["status_label"] == "已完成"
    assert body["completed_at"] is not None
    assert all(task["status"] == "done" for task in body["tasks"])


async def test_state_machine_rejects_out_of_order_operations(client: AsyncClient):
    """反向对照：未领取不能完成任务、重复领取被拒、非法状态不会静默通过。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)
    ticket_id = receipt["ticket_id"]

    early = await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/tasks/capability_card/complete",
        json={"operator_id": ids["MM-1001"]},
    )
    assert early.status_code == 409
    assert early.json()["code"] == "ticket_not_claimed"

    await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/claim", json={"manager_id": ids["MM-1001"]}
    )
    again = await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/claim", json={"manager_id": ids["MM-1001"]}
    )
    assert again.status_code == 409
    assert again.json()["code"] == "ticket_already_claimed"

    wrong_person = await client.post(
        f"/api/v1/handover/tickets/{ticket_id}/tasks/welcome_pack/complete",
        json={"operator_id": ids["MM-1002"]},
    )
    assert wrong_person.status_code == 403
    assert wrong_person.json()["code"] == "manager_mismatch"

    missing = await client.get("/api/v1/handover/tickets/does-not-exist")
    assert missing.status_code == 404
    assert missing.json()["code"] == "ticket_not_found"


async def test_duplicate_event_delivery_is_idempotent(client: AsyncClient):
    """反向对照：同一 event_id 重复投递不生成第二张交接单。"""

    first = await emit_contract_signed(client, event_id="evt-2818-dup")
    second = await emit_contract_signed(client, event_id="evt-2818-dup")
    assert first["result"] == "applied"
    assert second["result"] == "duplicate"
    assert second["ticket_id"] == first["ticket_id"]

    listing = await client.get("/api/v1/handover/tickets")
    assert listing.status_code == 200
    assert len(listing.json()) == 1
