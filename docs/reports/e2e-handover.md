# 招商交接与入会引导 E2E 报告

本报告对应工单 2818 的四条验收标准，数据全部来自本仓真实运行（`python tools/run_checks.py`、
`python tools/ac_probe.py`），原始日志在 `docs/checks/`。企业、人员、合同均为虚构联调数据。

- 生成时间：见 `docs/RUN-REPORT.md`（每次运行覆盖）
- 用例总数：20（15 条接口用例 + 4 条闭环参数化用例 + 1 条 Playwright 页面用例）
- 逐 AC 机读对照：`docs/checks/ac-states.log`（21 行数据，末行统计 `rows=21 passed=21 failed=0`）

## states（AC1：交接单 3 个状态流转）

| 步骤 | 入口 | 预期 | 实测 |
| --- | --- | --- | --- |
| 事件消费 | `POST /api/v1/events/contract-signed`（`event_id=evt-2818-0001`） | 建 1 张交接单，`status=pending_claim`，3 项任务 | 一致 |
| 领取 | `POST /api/v1/handover/tickets/{id}/claim`（`manager_id=MM-1001`） | `status=claimed` | 一致 |
| 完成三项 | `POST .../tasks/{welcome_pack,capability_card,first_month_resource}/complete` | 第三项后 `status=completed` | 一致 |

状态序列实测：`['pending_claim', 'claimed', 'completed']`；任务标题序列实测：
`['欢迎礼包', '能力卡共建', '首月资源推荐']`。

反向对照（`tests/test_ac1_state_flow.py::test_state_machine_rejects_out_of_order_operations`）：
未领取就完成任务 → 409 `ticket_not_claimed`；重复领取 → 409 `ticket_already_claimed`；
非指派会员经理操作 → 403 `manager_mismatch`；不存在的单据 → 404 `ticket_not_found`。
事件重投同 `event_id` 返回 `result=duplicate`，交接单仍只有 1 张（`test_duplicate_event_delivery_is_idempotent`）。

页面侧三态见 `docs/checks/ui-e2e-steps.json`：`待领取` / `已领取` / `已完成`，截图在 `docs/screenshots/`。

## reminder（AC2：48 小时未领取提醒恰 1 条）

用可控时钟把时间拨到边界，逐点扫描（`POST /api/v1/reminders/scan`）：

| 时钟位置 | 预期新增 | 实测新增 | 实测统计字段 |
| --- | --- | --- | --- |
| +47h59m | 0 | 0 | `pending_tickets=1`、`overdue_tickets=0`、`created=0` |
| +48h00m | 1 | 1 | `overdue_tickets=1`、`created=1`、`skipped_existing=0` |
| 立即重扫 | 0 | 0 | `created=0`、`skipped_existing=1` |
| 再 +24h（合计 72h） | 0 | 0 | `created=0`，提醒总数仍为 1 |

提醒记录实测：`recipient_role=supervisor`、`recipient_id` 为主管 SUP-3001、`channel=inbox`、
主题含「48」；交接单 `reminder_count=1`。反向对照：已领取的交接单拨到 +96h 扫描，`pending_tickets=0`、
`created=0`、提醒列表为空（`test_claimed_ticket_never_triggers_reminder`）。

幂等实现：`notification` 表上有 `(org_id, ticket_id, kind)` 唯一键，插入包在 `session.begin_nested()` 中并捕获
`IntegrityError`，因此重复扫描只会计入 `skipped_existing`，不会新增记录。

## fields（AC3：member_manager 与续约负责人两个字段）

| 时点 | `member_manager_id` | `renewal_owner_id` | 企业状态 |
| --- | --- | --- | --- |
| 事件消费后、领取前 | 空 | 招商顾问 SC-2001 | `contract_signed` |
| 领取后 | MM-1001（示例会员经理甲） | 仍为 SC-2001（示例招商顾问甲） | `active_member` |

断言点（`tests/test_ac3_fields.py`）：两字段 id 不相等、`renewal_owner_id` 领取前后不变、
`status=active_member`、`visible_in_member_list=true`、`member_since` 非空；
`GET /api/v1/companies?status=active_member` 领取前 0 条、领取后 1 条且为该企业；
非指派会员经理（MM-1002）领取同一单返回 403 且企业字段未被改写；
换「数字创意」方向再投一单时按规则指派 MM-1002 并可成功领取。

## sop（AC4：入会 SOP 实例数为 1）

| 时点 | 实例数 | 实例状态 | `current_step` |
| --- | --- | --- | --- |
| 领取前 | 0 | - | - |
| 领取后 | 1 | `running` | `welcome_pack` |
| 三项任务全部完成后 | 1（未新增） | `completed` | `completed` |

实例字段实测：`template_code=NEW_MEMBER_ONBOARDING`、`company_id` 为该企业、`ticket_id` 为该交接单。
幂等键为 `(org_id, template_code, company_id)`，重复领取或任务推进都不会新增实例。

## 复跑

```bash
python -m pytest -q                       # 预期 20 passed
python tools/ac_probe.py                  # 预期 rows=21 passed=21 failed=0
python tools/run_checks.py                # 依赖自检 + 全量用例 + 逐 AC 探针，汇总写 docs/RUN-REPORT.md
```

页面用例产物：`docs/screenshots/01-handover-pending-claim.png`、`02-handover-claimed.png`、
`03-handover-completed.png`，每步文本状态与接口交叉核对写在 `docs/checks/ui-e2e-steps.json`。