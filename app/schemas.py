from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ContractSignedPayload(BaseModel):
    """contract.signed 事件里的合同与签约企业快照。"""

    model_config = ConfigDict(extra="forbid")

    contract_id: str = Field(min_length=6, max_length=64)
    company_id: str = Field(min_length=6, max_length=64)
    company_name: str = Field(min_length=2, max_length=128)
    industry_direction: str = Field(min_length=2, max_length=32)
    sales_consultant_id: str = Field(min_length=6, max_length=64)
    contract_signed_at: datetime | None = None
    contract_amount_cents: int = Field(default=0, ge=0)


class ContractSignedEvent(BaseModel):
    """事件总线投递的领域事件信封。event_id 用于消费幂等。"""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=4, max_length=64)
    event_type: Literal["contract.signed"] = "contract.signed"
    occurred_at: datetime | None = None
    data: ContractSignedPayload


class TaskView(BaseModel):
    id: str
    seq: int
    kind: str
    title: str
    status: str
    done_at: datetime | None = None


class TicketView(BaseModel):
    """工作台 /handover 列表项，含商机卡文案与三项任务。"""

    id: str
    code: str
    title: str
    ticket_type: str
    status: str
    status_label: str
    company_id: str
    company_name: str | None = None
    industry_direction: str
    assigned_manager_id: str
    assigned_manager_name: str | None = None
    supervisor_id: str
    sales_consultant_id: str | None = None
    opportunity_card_status: str | None = None
    opportunity_card_label: str | None = None
    created_at: datetime
    claimed_at: datetime | None = None
    completed_at: datetime | None = None
    reminder_count: int = 0
    tasks: list[TaskView] = Field(default_factory=list)
    # 页面渲染用的派生标记，API 返回时也一并给出，便于用例断言按钮可用性
    can_claim: bool = False
    can_complete: bool = False


class EventReceipt(BaseModel):
    event_id: str
    result: Literal["applied", "duplicate"]
    ticket_id: str | None = None
    ticket_status: str | None = None


class ClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manager_id: str = Field(min_length=6, max_length=64)


class CompleteTaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operator_id: str = Field(min_length=6, max_length=64)
    note: str | None = Field(default=None, max_length=400)


class CompanyView(BaseModel):
    id: str
    name: str
    status: str
    status_label: str
    industry_direction: str
    member_manager_id: str | None = None
    member_manager_name: str | None = None
    renewal_owner_id: str | None = None
    renewal_owner_name: str | None = None
    member_since: datetime | None = None
    visible_in_member_list: bool = False


class ReminderScanResult(BaseModel):
    scanned_at: datetime
    pending_tickets: int
    overdue_tickets: int
    created: int
    skipped_existing: int


class ClockView(BaseModel):
    now: datetime
    controlled: bool


class ClockSetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    now: datetime


class ClockAdvanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: float = Field(default=0, ge=0, le=24 * 365)
    minutes: float = Field(default=0, ge=0, le=60 * 24 * 365)


class SopInstanceView(BaseModel):
    id: str
    template_code: str
    company_id: str
    ticket_id: str | None = None
    status: str
    current_step: str
    started_at: datetime

