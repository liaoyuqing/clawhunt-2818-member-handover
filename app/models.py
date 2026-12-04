from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def new_uuid() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class OrgScopedMixin:
    """统一业务表字段：id(UUID)、org_id、site_id、审计列、软删除。"""

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    org_id: Mapped[str] = mapped_column(String(36), index=True)
    site_id: Mapped[str] = mapped_column(String(36), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class Staff(OrgScopedMixin, Base):
    """会员经理 / 招商顾问 / 主管。虚构人员，仅用于联调用例。"""

    __tablename__ = "staff"

    code: Mapped[str] = mapped_column(String(32), unique=True)
    display_name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(24))  # member_manager / sales_consultant / supervisor
    industry_direction: Mapped[str | None] = mapped_column(String(32), default=None)


class HandoverRule(OrgScopedMixin, Base):
    """交接规则：按产业方向分配会员经理。"""

    __tablename__ = "handover_rule"
    __table_args__ = (UniqueConstraint("org_id", "industry_direction", name="uq_rule_industry"),)

    industry_direction: Mapped[str] = mapped_column(String(32))
    member_manager_id: Mapped[str] = mapped_column(String(36))
    supervisor_id: Mapped[str] = mapped_column(String(36))


class Company(OrgScopedMixin, Base):
    """CRM 企业主档。状态：prospect → contract_signed → active_member。"""

    __tablename__ = "company"

    name: Mapped[str] = mapped_column(String(128))
    industry_direction: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default="prospect")
    member_manager_id: Mapped[str | None] = mapped_column(String(36), default=None)
    renewal_owner_id: Mapped[str | None] = mapped_column(String(36), default=None)
    contract_signed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    member_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class Opportunity(OrgScopedMixin, Base):
    """招商商机卡（业务员工作台 S3-SALES）。领取前显示「待会员经理领取」。"""

    __tablename__ = "opportunity"

    company_id: Mapped[str] = mapped_column(String(36), index=True)
    stage: Mapped[str] = mapped_column(String(24), default="contract_signed")
    card_status: Mapped[str] = mapped_column(String(32), default="pending_member_manager_claim")
    owner_id: Mapped[str | None] = mapped_column(String(36), default=None)
    claimed_by: Mapped[str | None] = mapped_column(String(36), default=None)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


class HandoverTicket(OrgScopedMixin, Base):
    """入会引导交接单：pending_claim → claimed → completed。"""

    __tablename__ = "handover_ticket"
    __table_args__ = (UniqueConstraint("org_id", "contract_id", name="uq_ticket_contract"),)

    code: Mapped[str] = mapped_column(String(32), unique=True)
    contract_id: Mapped[str] = mapped_column(String(36), index=True)
    company_id: Mapped[str] = mapped_column(String(36), index=True)
    ticket_type: Mapped[str] = mapped_column(String(24), default="member_onboarding")
    title: Mapped[str] = mapped_column(String(128), default="入会引导")
    status: Mapped[str] = mapped_column(String(24), default="pending_claim", index=True)
    industry_direction: Mapped[str] = mapped_column(String(32))
    assigned_manager_id: Mapped[str] = mapped_column(String(36))
    supervisor_id: Mapped[str] = mapped_column(String(36))
    created_by_event: Mapped[str] = mapped_column(String(64), default="contract.signed")
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    reminder_count: Mapped[int] = mapped_column(Integer, default=0)

    tasks: Mapped[list["HandoverTask"]] = relationship(
        back_populates="ticket", lazy="selectin", order_by="HandoverTask.seq"
    )


class HandoverTask(OrgScopedMixin, Base):
    """交接单内的 3 项任务：欢迎礼包 / 能力卡共建 / 首月资源推荐。"""

    __tablename__ = "handover_task"

    ticket_id: Mapped[str] = mapped_column(ForeignKey("handover_ticket.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    done_by: Mapped[str | None] = mapped_column(String(36), default=None)

    ticket: Mapped[HandoverTicket] = relationship(back_populates="tasks")


class Notification(OrgScopedMixin, Base):
    """站内提醒。48 小时未领取 → 主管提醒，ticket 维度幂等。"""

    __tablename__ = "notification"
    __table_args__ = (
        UniqueConstraint("org_id", "ticket_id", "kind", name="uq_notification_ticket_kind"),
    )

    ticket_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(48))
    recipient_id: Mapped[str] = mapped_column(String(36), index=True)
    recipient_role: Mapped[str] = mapped_column(String(24), default="supervisor")
    subject: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    channel: Mapped[str] = mapped_column(String(24), default="inbox")
    fired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class SopInstance(OrgScopedMixin, Base):
    """SOP 引擎（S3-SOP）的实例记录；本单只断言「新会员入会」实例存在。"""

    __tablename__ = "sop_instance"
    __table_args__ = (
        UniqueConstraint("org_id", "template_code", "company_id", name="uq_sop_company"),
    )

    template_code: Mapped[str] = mapped_column(String(64), default="NEW_MEMBER_ONBOARDING")
    template_version: Mapped[str] = mapped_column(String(16), default="v1")
    company_id: Mapped[str] = mapped_column(String(36), index=True)
    ticket_id: Mapped[str | None] = mapped_column(String(36), default=None)
    status: Mapped[str] = mapped_column(String(24), default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    current_step: Mapped[str] = mapped_column(String(48), default="welcome_pack")


class EventLog(OrgScopedMixin, Base):
    """已消费的领域事件，按 (event_type, event_key) 幂等。"""

    __tablename__ = "event_log"
    __table_args__ = (
        UniqueConstraint("org_id", "event_type", "event_key", name="uq_event_once"),
    )

    event_type: Mapped[str] = mapped_column(String(64))
    event_key: Mapped[str] = mapped_column(String(64))
    payload: Mapped[str] = mapped_column(Text, default="{}")
    consumer: Mapped[str] = mapped_column(String(48), default="handover")
    consumed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    # result 只存结果枚举（applied/created/...），关联单据放 ref_id：
    # 早期版本把 "ticket_created:<uuid>" 塞进 result，32 位 UUID 会被 varchar 截断（PG 直接报错）。
    result: Mapped[str] = mapped_column(String(24), default="applied")
    ref_id: Mapped[str | None] = mapped_column(String(36), default=None)
