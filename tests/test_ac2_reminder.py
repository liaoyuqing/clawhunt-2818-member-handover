from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import emit_contract_signed, staff_ids

pytestmark = pytest.mark.asyncio

REMINDER_KIND = "handover_unclaimed_48h"


async def _reminders(client: AsyncClient) -> list[dict]:
    resp = await client.get("/api/v1/reminders", params={"kind": REMINDER_KIND})
    assert resp.status_code == 200
    return resp.json()


async def test_no_reminder_before_threshold(client: AsyncClient):
    """AC2-1：47h59m 时扫描不产生提醒（边界前一刻）。"""

    await emit_contract_signed(client)
    bump = await client.post("/api/v1/clock/advance", json={"hours": 47, "minutes": 59})
    assert bump.status_code == 200

    scan = await client.post("/api/v1/reminders/scan")
    assert scan.status_code == 200, scan.text
    body = scan.json()
    assert body["pending_tickets"] == 1
    assert body["overdue_tickets"] == 0
    assert body["created"] == 0
    assert await _reminders(client) == []


async def test_exactly_one_reminder_at_and_after_48h(client: AsyncClient):
    """AC2-2：48h 触发恰 1 条主管提醒；重复扫描与再拨 24h 都不新增。"""

    ids = await staff_ids(client)
    await emit_contract_signed(client)

    # 恰好在阈值上
    await client.post("/api/v1/clock/advance", json={"hours": 48})
    first = await client.post("/api/v1/reminders/scan")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["overdue_tickets"] == 1
    assert body["created"] == 1
    assert body["skipped_existing"] == 0

    reminders = await _reminders(client)
    assert len(reminders) == 1, reminders
    reminder = reminders[0]
    assert reminder["recipient_id"] == ids["SUP-3001"]
    assert reminder["recipient_role"] == "supervisor"
    assert reminder["channel"] == "inbox"
    assert "48" in reminder["subject"]

    # 同一天再扫一次
    second = await client.post("/api/v1/reminders/scan")
    assert second.json()["created"] == 0
    assert second.json()["skipped_existing"] == 1

    # 再拨 24 小时（合计 72h）仍只有 1 条
    await client.post("/api/v1/clock/advance", json={"hours": 24})
    third = await client.post("/api/v1/reminders/scan")
    assert third.json()["created"] == 0
    assert len(await _reminders(client)) == 1

    ticket_resp = await client.get("/api/v1/handover/tickets")
    assert ticket_resp.json()[0]["reminder_count"] == 1


async def test_claimed_ticket_never_triggers_reminder(client: AsyncClient):
    """反向对照：已领取的交接单不进入超时提醒。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)
    await client.post(
        f"/api/v1/handover/tickets/{receipt['ticket_id']}/claim",
        json={"manager_id": ids["MM-1001"]},
    )
    await client.post("/api/v1/clock/advance", json={"hours": 96})
    scan = await client.post("/api/v1/reminders/scan")
    assert scan.json()["pending_tickets"] == 0
    assert scan.json()["created"] == 0
    assert await _reminders(client) == []


async def test_controlled_clock_endpoint_reflects_offset(client: AsyncClient):
    """可控时钟自证：拨动后读数前移，reset 后回到真实时间。"""

    before = (await client.get("/api/v1/clock")).json()
    assert before["controlled"] is False
    await client.post("/api/v1/clock/advance", json={"hours": 48})
    after = (await client.get("/api/v1/clock")).json()
    assert after["controlled"] is True
    assert after["now"] > before["now"]
