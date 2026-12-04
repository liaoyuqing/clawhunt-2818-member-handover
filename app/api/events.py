from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.clock import Clock
from app.config import Settings
from app.deps import get_clock, get_session, get_settings
from app.schemas import ContractSignedEvent, EventReceipt
from app.services.handover import consume_contract_signed

router = APIRouter(prefix="/api/v1/events", tags=["events"])


@router.post("/contract-signed", response_model=EventReceipt)
def post_contract_signed(
    event: ContractSignedEvent,
    session: Session = Depends(get_session),
    clock: Clock = Depends(get_clock),
    settings: Settings = Depends(get_settings),
) -> EventReceipt:
    """事件总线投递 contract.signed；同 event_id 重复投递只落一次。"""

    result, ticket_id, status = consume_contract_signed(
        session, event, clock, settings.org_id, settings.site_id
    )
    return EventReceipt(
        event_id=event.event_id,
        result=result,  # type: ignore[arg-type]
        ticket_id=ticket_id,
        ticket_status=status,
    )
