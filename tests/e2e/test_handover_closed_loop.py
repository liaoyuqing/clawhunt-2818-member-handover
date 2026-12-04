"""端到端闭环用例：一条轨迹走完签约 → 交接单 → 领取 → 完成 → 企业归属 → SOP。

与 tests/test_ac1_state_flow.py、test_ac2_reminder.py、test_ac3_fields.py、test_ac4_sop.py 的分项
断言互补：这里四个验收点共用同一条轨迹（同一张交接单、同一家企业），用来证明四个 AC 在一次
真实业务流里同时成立，而不是各自在独立夹具里成立。

运行：python -m pytest -q tests/e2e/test_handover_closed_loop.py
（-k states / -k reminder / -k fields / -k sop 可只跑某个验收点）
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import emit_contract_signed, staff_ids

pytestmark = pytest.mark.asyncio

TASK_KINDS = ('welcome_pack', 'capability_card', 'first_month_resource')
REMINDER_KIND = 'handover_unclaimed_48h'
SOP_TEMPLATE = 'NEW_MEMBER_ONBOARDING'
COMPANY_ID = 'c0a80101-0000-4000-8000-0000000000a1'


async def _walk(client: AsyncClient) -> dict:
    """走完整条闭环，返回每一步的实测值，供四个验收点分别断言。"""

    ids = await staff_ids(client)
    receipt = await emit_contract_signed(client)
    ticket_id = receipt['ticket_id']
    observed = {'receipt': receipt, 'ids': ids, 'ticket_id': ticket_id, 'statuses': []}

    # 1) 未领取：pending_claim，商机卡待会员经理领取，SOP 实例尚未产生
    detail = (await client.get(f'/api/v1/handover/tickets/{ticket_id}')).json()
    observed['statuses'].append(detail['status'])
    observed['task_titles'] = [task['title'] for task in detail['tasks']]
    observed['card_before'] = (
        await client.get(f'/api/v1/handover/tickets/{ticket_id}/opportunity')
    ).json()['label']
    observed['company_before'] = (await client.get(f'/api/v1/companies/{COMPANY_ID}')).json()
    observed['sop_before'] = (
        await client.get('/api/v1/sop/instances/count', params={'company_id': COMPANY_ID})
    ).json()['count']
    observed['members_before'] = len(
        (await client.get('/api/v1/companies', params={'status': 'active_member'})).json()
    )

    # 2) 48 小时未领取提醒：47h59m 不提醒，再走 1 分钟恰好 1 条，重复扫不再新增
    await client.post('/api/v1/clock/advance', json={'hours': 47, 'minutes': 59})
    observed['scan_before'] = (await client.post('/api/v1/reminders/scan')).json()
    await client.post('/api/v1/clock/advance', json={'minutes': 1})
    observed['scan_at_48h'] = (await client.post('/api/v1/reminders/scan')).json()
    observed['scan_again'] = (await client.post('/api/v1/reminders/scan')).json()
    observed['reminders'] = (
        await client.get('/api/v1/reminders', params={'kind': REMINDER_KIND})
    ).json()

    # 3) 领取：claimed，企业写入会员经理并转在籍会员，SOP 实例出现
    claimed = (
        await client.post(
            f'/api/v1/handover/tickets/{ticket_id}/claim',
            json={'manager_id': ids['MM-1001']},
        )
    ).json()
    observed['statuses'].append(claimed['status'])
    observed['company_after'] = (await client.get(f'/api/v1/companies/{COMPANY_ID}')).json()
    observed['members_after'] = (
        await client.get('/api/v1/companies', params={'status': 'active_member'})
    ).json()
    observed['sop_after'] = (
        await client.get('/api/v1/sop/instances/count', params={'company_id': COMPANY_ID})
    ).json()['count']

    # 4) 完成三项任务：completed，商机卡交接已完成，SOP 实例仍为 1 条
    last = None
    for kind in TASK_KINDS:
        last = await client.post(
            f'/api/v1/handover/tickets/{ticket_id}/tasks/{kind}/complete',
            json={'operator_id': ids['MM-1001']},
        )
        assert last.status_code == 200, last.text
    assert last is not None
    observed['statuses'].append(last.json()['status'])
    observed['sop_final'] = (
        await client.get(
            '/api/v1/sop/instances',
            params={'company_id': COMPANY_ID, 'template_code': SOP_TEMPLATE},
        )
    ).json()
    return observed


@pytest.mark.parametrize('point', ['states', 'reminder', 'fields', 'sop'])
async def test_closed_loop(client: AsyncClient, point: str):
    """同一条闭环轨迹上分别断言四个验收点（-k states 等可单跑）。"""

    observed = await _walk(client)

    if point == 'states':
        assert observed['statuses'] == ['pending_claim', 'claimed', 'completed']
        assert observed['task_titles'] == ['欢迎礼包', '能力卡共建', '首月资源推荐']
        assert observed['card_before'] == '待会员经理领取'
        assert observed['receipt']['result'] == 'applied'

    elif point == 'reminder':
        assert observed['scan_before']['overdue_tickets'] == 0
        assert observed['scan_before']['created'] == 0
        assert observed['scan_at_48h']['overdue_tickets'] == 1
        assert observed['scan_at_48h']['created'] == 1
        assert observed['scan_again']['created'] == 0
        assert observed['scan_again']['skipped_existing'] == 1
        assert len(observed['reminders']) == 1
        assert observed['reminders'][0]['recipient_role'] == 'supervisor'

    elif point == 'fields':
        before, after = observed['company_before'], observed['company_after']
        assert before['member_manager_id'] is None
        assert after['member_manager_id'] == observed['ids']['MM-1001']
        assert after['renewal_owner_id'] == before['renewal_owner_id']
        assert after['member_manager_id'] != after['renewal_owner_id']
        assert after['status'] == 'active_member'
        assert after['visible_in_member_list'] is True
        assert observed['members_before'] == 0
        assert len(observed['members_after']) == 1
        assert observed['members_after'][0]['id'] == COMPANY_ID

    else:
        assert observed['sop_before'] == 0
        assert observed['sop_after'] == 1
        assert len(observed['sop_final']) == 1
        instance = observed['sop_final'][0]
        assert instance['template_code'] == SOP_TEMPLATE
        assert instance['company_id'] == COMPANY_ID
        assert instance['status'] == 'completed'