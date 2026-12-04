from __future__ import annotations

TICKET_PENDING_CLAIM = "pending_claim"
TICKET_CLAIMED = "claimed"
TICKET_COMPLETED = "completed"

TICKET_STATUS_LABELS = {
    TICKET_PENDING_CLAIM: "待领取",
    TICKET_CLAIMED: "已领取",
    TICKET_COMPLETED: "已完成",
}

COMPANY_CONTRACT_SIGNED = "contract_signed"
COMPANY_ACTIVE_MEMBER = "active_member"

COMPANY_STATUS_LABELS = {
    "prospect": "潜在客户",
    COMPANY_CONTRACT_SIGNED: "已签约待入会",
    COMPANY_ACTIVE_MEMBER: "在籍会员",
}

CARD_PENDING_MANAGER_CLAIM = "pending_member_manager_claim"
CARD_CLAIMED = "claimed_by_member_manager"
CARD_COMPLETED = "handover_completed"

CARD_STATUS_LABELS = {
    CARD_PENDING_MANAGER_CLAIM: "待会员经理领取",
    CARD_CLAIMED: "会员经理已领取",
    CARD_COMPLETED: "交接已完成",
}

TASK_WELCOME_PACK = "welcome_pack"
TASK_CAPABILITY_CARD = "capability_card"
TASK_FIRST_MONTH_RESOURCE = "first_month_resource"

# 交接单生成时固定三项任务（顺序即工作台展示顺序）
ONBOARDING_TASKS = (
    (TASK_WELCOME_PACK, "欢迎礼包"),
    (TASK_CAPABILITY_CARD, "能力卡共建"),
    (TASK_FIRST_MONTH_RESOURCE, "首月资源推荐"),
)

REMINDER_KIND = "handover_unclaimed_48h"
SOP_NEW_MEMBER_ONBOARDING = "NEW_MEMBER_ONBOARDING"

ROLE_MEMBER_MANAGER = "member_manager"
ROLE_SALES_CONSULTANT = "sales_consultant"
ROLE_SUPERVISOR = "supervisor"
