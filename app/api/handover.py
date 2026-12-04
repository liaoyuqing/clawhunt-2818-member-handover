from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import constants as C
from app.clock import Clock
from app.config import Settings
from app.deps import get_clock, get_session, get_settings
from app.errors import DomainError
from app.models import Company, Notification, Opportunity
from app.schemas import ClaimRequest, CompleteTaskRequest, ReminderScanResult, TicketView
from app.services.handover import (
    claim_ticket,
    complete_task,
    company_view,
    list_tickets,
    scan_reminders,
    ticket_view,
)

router = APIRouter(prefix="/api/v1", tags=["handover"])


@router.get("/handover/tickets", response_model=list[TicketView])
def get_tickets(
    status: str | None = Query(default=None),
    manager_id: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[TicketView]:
    """工作台 /handover 列表，可按状态与指派人过滤。"""

    return list_tickets(session, settings.org_id, status=status, manager_id=manager_id)


@router.get("/handover/tickets/{ticket_id}", response_model=TicketView)
def get_ticket(
    ticket_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> TicketView:
    from app.services.handover import _load_ticket  # 内部装载，带 404 语义

    ticket = _load_ticket(session, ticket_id, settings.org_id)
    return ticket_view(session, ticket)


@router.post("/handover/tickets/{ticket_id}/claim", response_model=TicketView)
def post_claim(
    ticket_id: str,
    body: ClaimRequest,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
    settings: Settings = Depends(get_settings),
) -> TicketView:
    ticket = claim_ticket(session, ticket_id, body.manager_id, clock, settings.org_id)
    session.refresh(ticket)
    return ticket_view(session, ticket)


@router.post("/handover/tickets/{ticket_id}/tasks/{task_kind}/complete", response_model=TicketView)
def post_complete_task(
    ticket_id: str,
    task_kind: str,
    body: CompleteTaskRequest,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
    settings: Settings = Depends(get_settings),
) -> TicketView:
    ticket = complete_task(
        session, ticket_id, task_kind, body.operator_id, clock, settings.org_id, body.note
    )
    session.refresh(ticket)
    return ticket_view(session, ticket)


@router.get("/handover/tickets/{ticket_id}/opportunity")
def get_opportunity_card(
    ticket_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    """商机卡视图：领取前文案「待会员经理领取」。"""

    from app.services.handover import _load_ticket

    ticket = _load_ticket(session, ticket_id, settings.org_id)
    card = session.scalars(
        select(Opportunity).where(
            Opportunity.company_id == ticket.company_id,
            Opportunity.deleted_at.is_(None),
        )
    ).first()
    if card is None:
        raise DomainError(404, "opportunity_not_found", "商机卡不存在", {})
    return {
        "id": card.id,
        "company_id": card.company_id,
        "stage": card.stage,
        "status": card.card_status,
        "label": C.CARD_STATUS_LABELS.get(card.card_status, card.card_status),
        "owner_id": card.owner_id,
        "claimed_by": card.claimed_by,
    }


@router.post("/reminders/scan", response_model=ReminderScanResult)
def post_reminder_scan(
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
    settings: Settings = Depends(get_settings),
) -> ReminderScanResult:
    """扫描超时未领取的交接单并提醒主管；重复扫描不会重复提醒。"""

    result = scan_reminders(session, clock, settings.org_id, settings.claim_window_hours)
    return ReminderScanResult(**result)


@router.get("/reminders")
def get_reminders(
    recipient_id: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[dict]:
    query = select(Notification).where(
        Notification.org_id == settings.org_id,
        Notification.deleted_at.is_(None),
    )
    if recipient_id:
        query = query.where(Notification.recipient_id == recipient_id)
    if kind:
        query = query.where(Notification.kind == kind)
    rows = session.scalars(query.order_by(Notification.fired_at)).all()
    return [
        {
            "id": row.id,
            "ticket_id": row.ticket_id,
            "kind": row.kind,
            "recipient_id": row.recipient_id,
            "recipient_role": row.recipient_role,
            "subject": row.subject,
            "body": row.body,
            "channel": row.channel,
            "fired_at": row.fired_at,
        }
        for row in rows
    ]


@router.get("/companies")
def get_companies(
    status: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[dict]:
    query = select(Company).where(
        Company.org_id == settings.org_id,
        Company.deleted_at.is_(None),
    )
    if status:
        query = query.where(Company.status == status)
    rows = session.scalars(query.order_by(Company.name)).all()
    return [company_view(session, row) for row in rows]


@router.get("/companies/{company_id}")
def get_company(
    company_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    company = session.get(Company, company_id)
    if company is None or company.org_id != settings.org_id or company.deleted_at is not None:
        raise DomainError(404, "company_not_found", "企业不存在", {"company_id": company_id})
    return company_view(session, company)
