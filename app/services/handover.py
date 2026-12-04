from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import constants as C
from app.clock import Clock
from app.errors import DomainError
from app.models import (
    Company,
    EventLog,
    HandoverRule,
    HandoverTask,
    HandoverTicket,
    Notification,
    Opportunity,
    SopInstance,
    Staff,
)
from app.schemas import ContractSignedEvent, TaskView, TicketView
from app.timeutil import as_utc


def _get_staff(session: Session, staff_id: str) -> Staff | None:
    return session.get(Staff, staff_id)


def _rule_for(session: Session, org_id: str, direction: str) -> HandoverRule:
    rule = session.scalars(
        select(HandoverRule).where(
            HandoverRule.org_id == org_id,
            HandoverRule.industry_direction == direction,
            HandoverRule.deleted_at.is_(None),
        )
    ).first()
    if rule is None:
        raise DomainError(
            422,
            "handover_rule_missing",
            "未配置该产业方向的交接规则，交接单未生成",
            {"industry_direction": direction},
        )
    return rule


def _next_ticket_code(session: Session, org_id: str) -> str:
    total = session.scalar(
        select(func.count(HandoverTicket.id)).where(HandoverTicket.org_id == org_id)
    )
    return f"HT-{int(total or 0) + 1:05d}"


def consume_contract_signed(
    session: Session,
    event: ContractSignedEvent,
    clock: Clock,
    org_id: str,
    site_id: str,
) -> tuple[str, str | None, str | None]:
    """消费 contract.signed：幂等建单、派单、置商机卡。返回 (result, ticket_id, status)。"""

    already = session.scalars(
        select(EventLog).where(
            EventLog.org_id == org_id,
            EventLog.event_type == event.event_type,
            EventLog.event_key == event.event_id,
        )
    ).first()
    if already is not None:
        ticket = session.get(HandoverTicket, already.ref_id) if already.ref_id else None
        return ("duplicate", ticket.id if ticket else None, ticket.status if ticket else None)

    payload = event.data
    rule = _rule_for(session, org_id, payload.industry_direction)

    company = session.get(Company, payload.company_id)
    if company is None:
        company = Company(
            id=payload.company_id,
            org_id=org_id,
            site_id=site_id,
            name=payload.company_name,
            industry_direction=payload.industry_direction,
            status=C.COMPANY_CONTRACT_SIGNED,
            renewal_owner_id=payload.sales_consultant_id,
            contract_signed_at=payload.contract_signed_at or clock.now(),
            created_by="contract.signed",
        )
        session.add(company)
    else:
        company.status = C.COMPANY_CONTRACT_SIGNED
        company.industry_direction = payload.industry_direction
        company.renewal_owner_id = payload.sales_consultant_id
        company.contract_signed_at = payload.contract_signed_at or clock.now()
    session.flush()

    opportunity = session.scalars(
        select(Opportunity).where(
            Opportunity.company_id == company.id,
            Opportunity.deleted_at.is_(None),
        )
    ).first()
    if opportunity is None:
        opportunity = Opportunity(
            org_id=org_id,
            site_id=site_id,
            company_id=company.id,
            stage="contract_signed",
            card_status=C.CARD_PENDING_MANAGER_CLAIM,
            owner_id=payload.sales_consultant_id,
            created_by="contract.signed",
        )
        session.add(opportunity)
    else:
        opportunity.stage = "contract_signed"
        opportunity.card_status = C.CARD_PENDING_MANAGER_CLAIM
    session.flush()

    ticket = HandoverTicket(
        org_id=org_id,
        site_id=site_id,
        code=_next_ticket_code(session, org_id),
        contract_id=payload.contract_id,
        company_id=company.id,
        ticket_type="member_onboarding",
        title="入会引导",
        status=C.TICKET_PENDING_CLAIM,
        industry_direction=payload.industry_direction,
        assigned_manager_id=rule.member_manager_id,
        supervisor_id=rule.supervisor_id,
        created_by_event=event.event_type,
        created_at=clock.now(),
        updated_at=clock.now(),
        created_by="event-consumer",
    )
    session.add(ticket)
    session.flush()

    for index, (kind, title) in enumerate(C.ONBOARDING_TASKS, start=1):
        session.add(
            HandoverTask(
                org_id=org_id,
                site_id=site_id,
                ticket_id=ticket.id,
                seq=index,
                kind=kind,
                title=title,
                status="pending",
                created_by="event-consumer",
            )
        )

    session.add(
        EventLog(
            org_id=org_id,
            site_id=site_id,
            event_type=event.event_type,
            event_key=event.event_id,
            payload=event.model_dump_json(),
            consumer="handover",
            consumed_at=clock.now(),
            result="created",
            ref_id=ticket.id,
            created_by="event-consumer",
        )
    )
    session.flush()
    return ("applied", ticket.id, ticket.status)


def claim_ticket(
    session: Session,
    ticket_id: str,
    manager_id: str,
    clock: Clock,
    org_id: str,
) -> HandoverTicket:
    """会员经理领取交接单：写入企业会员经理、转在籍会员、触发入会 SOP。"""

    ticket = _load_ticket(session, ticket_id, org_id)
    if ticket.status == C.TICKET_PENDING_CLAIM:
        pass
    elif ticket.status in (C.TICKET_CLAIMED, C.TICKET_COMPLETED):
        raise DomainError(
            409,
            "ticket_already_claimed",
            "交接单已被领取，不能重复领取",
            {"status": ticket.status},
        )
    else:
        raise DomainError(409, "ticket_state_invalid", "交接单状态不允许领取", {"status": ticket.status})

    if manager_id != ticket.assigned_manager_id:
        raise DomainError(
            403,
            "manager_mismatch",
            "只有被指派的会员经理可以领取该交接单",
            {"assigned_manager_id": ticket.assigned_manager_id},
        )

    now = clock.now()
    ticket.status = C.TICKET_CLAIMED
    ticket.claimed_at = now
    ticket.updated_at = now

    company = session.get(Company, ticket.company_id)
    if company is None:
        raise DomainError(409, "company_missing", "交接单关联企业不存在", {})
    company.member_manager_id = manager_id
    company.status = C.COMPANY_ACTIVE_MEMBER
    company.member_since = now
    company.updated_at = now

    opportunity = session.scalars(
        select(Opportunity).where(
            Opportunity.company_id == company.id,
            Opportunity.deleted_at.is_(None),
        )
    ).first()
    if opportunity is not None:
        opportunity.card_status = C.CARD_CLAIMED
        opportunity.claimed_by = manager_id
        opportunity.claimed_at = now
        opportunity.updated_at = now

    _ensure_sop_instance(session, ticket, now, org_id)
    session.flush()
    return ticket


def _ensure_sop_instance(
    session: Session, ticket: HandoverTicket, now: datetime, org_id: str
) -> SopInstance:
    """「新会员入会」SOP 实例：同企业同模板只允许 1 个（幂等）。"""

    existing = session.scalars(
        select(SopInstance).where(
            SopInstance.org_id == org_id,
            SopInstance.template_code == C.SOP_NEW_MEMBER_ONBOARDING,
            SopInstance.company_id == ticket.company_id,
        )
    ).first()
    if existing is not None:
        return existing
    instance = SopInstance(
        org_id=org_id,
        site_id=ticket.site_id,
        template_code=C.SOP_NEW_MEMBER_ONBOARDING,
        company_id=ticket.company_id,
        ticket_id=ticket.id,
        status="running",
        current_step="welcome_pack",
        started_at=now,
        created_by="handover.claim",
    )
    session.add(instance)
    session.flush()
    return instance


def complete_task(
    session: Session,
    ticket_id: str,
    task_kind: str,
    operator_id: str,
    clock: Clock,
    org_id: str,
    note: str | None = None,
) -> HandoverTicket:
    """完成交接单内的一项任务；三项全部完成时交接单转 completed。"""

    ticket = _load_ticket(session, ticket_id, org_id)
    if ticket.status == C.TICKET_PENDING_CLAIM:
        raise DomainError(
            409,
            "ticket_not_claimed",
            "交接单尚未领取，不能完成任务",
            {"status": ticket.status},
        )
    if ticket.status == C.TICKET_COMPLETED:
        raise DomainError(409, "ticket_already_completed", "交接单已完成", {"status": ticket.status})
    if operator_id != ticket.assigned_manager_id:
        raise DomainError(403, "manager_mismatch", "只有被指派的会员经理可以推进该交接单", {})

    task = next((item for item in ticket.tasks if item.kind == task_kind), None)
    if task is None:
        raise DomainError(404, "task_not_found", "交接单内没有该任务", {"kind": task_kind})
    if task.status == "done":
        raise DomainError(409, "task_already_done", "任务已完成", {"kind": task_kind})

    now = clock.now()
    task.status = "done"
    task.done_at = now
    task.done_by = operator_id
    task.updated_at = now

    sop = session.scalars(
        select(SopInstance).where(
            SopInstance.org_id == org_id,
            SopInstance.template_code == C.SOP_NEW_MEMBER_ONBOARDING,
            SopInstance.company_id == ticket.company_id,
        )
    ).first()
    if sop is not None:
        sop.current_step = task_kind

    remaining = [item for item in ticket.tasks if item.status != "done"]
    if not remaining:
        ticket.status = C.TICKET_COMPLETED
        ticket.completed_at = now
        ticket.updated_at = now
        opportunity = session.scalars(
            select(Opportunity).where(
                Opportunity.company_id == ticket.company_id,
                Opportunity.deleted_at.is_(None),
            )
        ).first()
        if opportunity is not None:
            opportunity.card_status = C.CARD_COMPLETED
            opportunity.updated_at = now
        if sop is not None:
            sop.status = "completed"
            sop.current_step = "completed"
    session.flush()
    return ticket


def scan_reminders(
    session: Session, clock: Clock, org_id: str, window_hours: int
) -> dict:
    """扫描超过领取时限仍为 pending_claim 的交接单，给主管发一次提醒（按单幂等）。"""

    now = clock.now()
    deadline_offset = timedelta(hours=window_hours)
    pending = session.scalars(
        select(HandoverTicket).where(
            HandoverTicket.org_id == org_id,
            HandoverTicket.status == C.TICKET_PENDING_CLAIM,
            HandoverTicket.deleted_at.is_(None),
        )
    ).all()

    overdue = [t for t in pending if (now - _aware(t.created_at)) >= deadline_offset]
    created = 0
    skipped = 0
    for ticket in overdue:
        exists = session.scalars(
            select(Notification).where(
                Notification.org_id == org_id,
                Notification.ticket_id == ticket.id,
                Notification.kind == C.REMINDER_KIND,
            )
        ).first()
        if exists is not None:
            skipped += 1
            continue
        company = session.get(Company, ticket.company_id)
        manager = _get_staff(session, ticket.assigned_manager_id)
        try:
            with session.begin_nested():
                session.add(
                    Notification(
                        org_id=org_id,
                        site_id=ticket.site_id,
                        ticket_id=ticket.id,
                        kind=C.REMINDER_KIND,
                        recipient_id=ticket.supervisor_id,
                        recipient_role=C.ROLE_SUPERVISOR,
                        subject=(
                            f"入会引导交接单超 {window_hours} 小时未领取："
                            f"{company.name if company else ticket.company_id}"
                        ),
                        body=(
                            f"交接单 {ticket.code} 已生成 {window_hours} 小时仍未领取，"
                            f"指派会员经理 {manager.display_name if manager else ticket.assigned_manager_id}，"
                            f"请跟进。"
                        ),
                        channel="inbox",
                        fired_at=now,
                        created_by="reminder-scan",
                    )
                )
                session.flush()
        except IntegrityError:
            skipped += 1
            continue
        ticket.reminder_count = (ticket.reminder_count or 0) + 1
        created += 1

    session.flush()
    return {
        "scanned_at": now,
        "pending_tickets": len(pending),
        "overdue_tickets": len(overdue),
        "created": created,
        "skipped_existing": skipped,
    }


def _aware(value: datetime | None) -> datetime:
    """SQLite 读出的时间没有时区，统一按 UTC 补齐后再比较。"""

    resolved = as_utc(value)
    if resolved is None:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    return resolved


def _load_ticket(session: Session, ticket_id: str, org_id: str) -> HandoverTicket:
    ticket = session.get(HandoverTicket, ticket_id)
    if ticket is None or ticket.org_id != org_id or ticket.deleted_at is not None:
        raise DomainError(404, "ticket_not_found", "交接单不存在", {"ticket_id": ticket_id})
    return ticket


def ticket_view(session: Session, ticket: HandoverTicket) -> TicketView:
    company = session.get(Company, ticket.company_id)
    manager = _get_staff(session, ticket.assigned_manager_id)
    opportunity = session.scalars(
        select(Opportunity).where(Opportunity.company_id == ticket.company_id)
    ).first()
    return TicketView(
        id=ticket.id,
        code=ticket.code,
        title=ticket.title,
        ticket_type=ticket.ticket_type,
        status=ticket.status,
        status_label=C.TICKET_STATUS_LABELS.get(ticket.status, ticket.status),
        company_id=ticket.company_id,
        company_name=company.name if company else None,
        industry_direction=ticket.industry_direction,
        assigned_manager_id=ticket.assigned_manager_id,
        assigned_manager_name=manager.display_name if manager else None,
        supervisor_id=ticket.supervisor_id,
        sales_consultant_id=(opportunity.owner_id if opportunity else None),
        opportunity_card_status=opportunity.card_status if opportunity else None,
        opportunity_card_label=(
            C.CARD_STATUS_LABELS.get(opportunity.card_status) if opportunity else None
        ),
        created_at=ticket.created_at,
        claimed_at=ticket.claimed_at,
        completed_at=ticket.completed_at,
        reminder_count=ticket.reminder_count or 0,
        tasks=[
            TaskView(
                id=item.id,
                seq=item.seq,
                kind=item.kind,
                title=item.title,
                status=item.status,
                done_at=item.done_at,
            )
            for item in ticket.tasks
        ],
    )


def list_tickets(
    session: Session,
    org_id: str,
    status: str | None = None,
    manager_id: str | None = None,
) -> list[TicketView]:
    query = select(HandoverTicket).where(
        HandoverTicket.org_id == org_id,
        HandoverTicket.deleted_at.is_(None),
    )
    if status:
        query = query.where(HandoverTicket.status == status)
    if manager_id:
        query = query.where(HandoverTicket.assigned_manager_id == manager_id)
    rows = session.scalars(query.order_by(HandoverTicket.created_at)).all()
    return [ticket_view(session, row) for row in rows]


def company_view(session: Session, company: Company) -> dict:
    manager = _get_staff(session, company.member_manager_id) if company.member_manager_id else None
    renewal = _get_staff(session, company.renewal_owner_id) if company.renewal_owner_id else None
    return {
        "id": company.id,
        "name": company.name,
        "status": company.status,
        "status_label": C.COMPANY_STATUS_LABELS.get(company.status, company.status),
        "industry_direction": company.industry_direction,
        "member_manager_id": company.member_manager_id,
        "member_manager_name": manager.display_name if manager else None,
        "renewal_owner_id": company.renewal_owner_id,
        "renewal_owner_name": renewal.display_name if renewal else None,
        "member_since": company.member_since,
        "visible_in_member_list": company.status == C.COMPANY_ACTIVE_MEMBER
        and company.deleted_at is None,
    }
